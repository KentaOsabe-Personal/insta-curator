"""キャプションからの場所の抽出のユースケース（未抽出の投稿の抽出、抽出結果の読み込み、やり直し）。

抽出は投稿（media_id）ごとに一度だけ行う。成功（0 件を含む）と refusal は二度と自動では対象にせず、
一時的な失敗だけを未抽出に戻す。そのため、画面から何度呼ばれても費用は未抽出の件数分が上限になる。
抽出し直すのは、利用者が management command（reextract_captions）で明示的にやり直したときだけ。
"""

import enum
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Prefetch, Q, QuerySet
from django.utils import timezone

from .extraction import PROMPT_VERSION, CaptionExtractor, ExtractionFailedError, Place, Refused
from .models import CaptionExtraction, ExtractedPlace, Post, SavedPost

logger = logging.getLogger(__name__)

# 抽出中のまま、これを過ぎた行は、サーバーが途中で止まったものとみなして拾い直す。
STALE_AFTER = timedelta(minutes=10)
# 1 回の呼び出しで抽出する最大件数。
BATCH_SIZE = 10

_PLACE_FIELD_MAX_LENGTH = 200


@dataclass(frozen=True)
class RunResult:
    # 今回の呼び出しで抽出を終えた（ok か refused になった）件数。
    # refused も「二度と対象にならない」という意味で進んだので数える。0 なら画面は繰り返しをやめる。
    extracted: int
    # 残りの未抽出の件数。
    remaining: int


class _Outcome(enum.Enum):
    # 抽出を終えた（ok か refused になった）。
    FINISHED = enum.auto()
    # 一時的な失敗。未抽出に戻した。
    FAILED = enum.auto()
    # 別のリクエストが確保していたので、抽出器を呼ばずに（または結果を任せて）飛ばした。
    SKIPPED = enum.auto()


@dataclass(frozen=True)
class _Target:
    media_id: str
    caption: str
    username: str
    posted_at: datetime


def run_extractions(extractor: CaptionExtractor) -> RunResult:
    """未抽出の投稿を新しい順に最大 BATCH_SIZE 件抽出する。"""
    extracted = 0
    for target in _pending_targets(BATCH_SIZE):
        if _extract(target, extractor) is _Outcome.FINISHED:
            extracted += 1
    return RunResult(extracted=extracted, remaining=_count_pending())


@dataclass(frozen=True)
class ReextractResult:
    # 作り直した（ok か refused になった）件数。
    reextracted: int
    # 一時的な失敗で未抽出に戻した件数。画面からの抽出で再び対象になる。
    failed: int
    # 消したあと、作り直す前に別のリクエスト（画面からの抽出）が確保した件数。結果はそちらに任せる。
    skipped: int
    # 元の投稿も、元の投稿が消えた保存もないため、消しただけの件数。
    # アカウントを登録し直して取得すれば、画面からの抽出で対象になる。
    without_source: int


def reextract(
    extractor: CaptionExtractor,
    *,
    model: str | None = None,
    prompt_version_below: int | None = None,
) -> ReextractResult:
    """抽出を終えた結果を消してから、同期で抽出し直す（やり直しの management command 用）。

    対象は、model を指定すればそのモデルの結果、prompt_version_below を指定すればそれより古い
    プロンプトのバージョンの結果、どちらも指定しなければすべての結果。抽出中の行は対象にしない
    （別のリクエストが処理中なので、消すと二重に費用がかかる）。
    """
    selected = CaptionExtraction.objects.exclude(status=CaptionExtraction.Status.EXTRACTING)
    if model is not None:
        selected = selected.filter(model=model)
    if prompt_version_below is not None:
        selected = selected.filter(prompt_version__lt=prompt_version_below)
    media_ids = list(selected.values_list("media_id", flat=True))
    # 消すのは、いま選んだ media_id に限る（選んだあとに画面からの抽出で終わった行は消さない）。
    # 場所の行は CASCADE で消える。
    selected.filter(media_id__in=media_ids).delete()

    targets = _targets(
        _ordered_posts(Post.objects.filter(media_id__in=media_ids)),
        _ordered_saved_posts(SavedPost.objects.filter(post__isnull=True, media_id__in=media_ids)),
    )
    outcomes = [_extract(target, extractor) for target in targets]
    return ReextractResult(
        reextracted=outcomes.count(_Outcome.FINISHED),
        failed=outcomes.count(_Outcome.FAILED),
        skipped=outcomes.count(_Outcome.SKIPPED),
        without_source=len(media_ids) - len(targets),
    )


def extractions_by_media_id(media_ids: Iterable[str]) -> dict[str, CaptionExtraction]:
    """media_id ごとの抽出結果を、場所の行とまとめて読み込む（一覧で N+1 にしないため）。

    行のない media_id は含めない。
    """
    return {
        extraction.media_id: extraction
        for extraction in CaptionExtraction.objects.filter(
            media_id__in=set(media_ids)
        ).prefetch_related(Prefetch("places", queryset=ExtractedPlace.objects.order_by("position")))
    }


def place_matches(query: str) -> Exists:
    """media_id が同じ抽出結果の場所のうち、名前・エリア・ジャンルのどれかが query を含むものがあるか。

    media_id を持つ一覧（投稿・保存）の絞り込みに使う。Exists なので、複数の場所が当たっても
    投稿が重複しない。
    """
    return Exists(
        ExtractedPlace.objects.filter(extraction__media_id=OuterRef("media_id")).filter(
            Q(name__icontains=query) | Q(area__icontains=query) | Q(category__icontains=query)
        )
    )


def _blocking_extractions() -> QuerySet[CaptionExtraction]:
    """投稿を抽出の対象から外す行。抽出中のまま STALE_AFTER を過ぎた行は含めない。"""
    return CaptionExtraction.objects.exclude(
        status=CaptionExtraction.Status.EXTRACTING,
        claimed_at__lt=timezone.now() - STALE_AFTER,
    )


def _pending_posts() -> QuerySet[Post]:
    blocking = _blocking_extractions().filter(media_id=OuterRef("media_id"))
    return Post.objects.filter(~Exists(blocking))


def _pending_orphan_saved_posts() -> QuerySet[SavedPost]:
    """元の投稿が消えた保存のうち、未抽出のもの。元の投稿が残る保存は、投稿の方で抽出する。"""
    blocking = _blocking_extractions().filter(media_id=OuterRef("media_id"))
    return SavedPost.objects.filter(post__isnull=True).filter(~Exists(blocking))


def _pending_targets(limit: int) -> list[_Target]:
    return _targets(
        _ordered_posts(_pending_posts())[:limit],
        _ordered_saved_posts(_pending_orphan_saved_posts())[:limit],
    )[:limit]


def _ordered_posts(posts: QuerySet[Post]) -> QuerySet[Post]:
    return posts.select_related("account").order_by("-posted_at", "-id")


def _ordered_saved_posts(saved_posts: QuerySet[SavedPost]) -> QuerySet[SavedPost]:
    return saved_posts.order_by("-posted_at", "-id")


def _targets(posts: Iterable[Post], orphan_saved_posts: Iterable[SavedPost]) -> list[_Target]:
    """投稿と、元の投稿が消えた保存を、投稿日時の新しい順に並べた抽出の対象にする。"""
    targets = [
        _Target(post.media_id, post.caption, post.account.username, post.posted_at)
        for post in posts
    ]
    # 元の投稿が消えた保存は、スナップショットのキャプションとユーザー名で抽出する。
    targets += [
        _Target(saved.media_id, saved.caption, saved.username, saved.posted_at)
        for saved in orphan_saved_posts
    ]
    targets.sort(key=lambda target: target.posted_at, reverse=True)
    unique: dict[str, _Target] = {}
    for target in targets:
        unique.setdefault(target.media_id, target)
    return list(unique.values())


def _count_pending() -> int:
    return _pending_posts().count() + _pending_orphan_saved_posts().count()


def _extract(target: _Target, extractor: CaptionExtractor) -> _Outcome:
    """1 件を抽出する。"""
    claimed_at = _claim(target.media_id, extractor)
    if claimed_at is None:
        return _Outcome.SKIPPED
    if not target.caption.strip():
        # 抽出できるものがないので、LLM を呼ばずに場所 0 件の成功にする。
        return _finish(target.media_id, claimed_at, CaptionExtraction.Status.OK, ())
    try:
        outcome = extractor.extract(target.caption, target.username)
    except ExtractionFailedError as error:
        logger.warning("場所の抽出に失敗しました（media_id=%s）: %s", target.media_id, error)
        # 未抽出に戻し、次の呼び出しでやり直す。
        _own_claim(target.media_id, claimed_at).delete()
        return _Outcome.FAILED
    if isinstance(outcome, Refused):
        return _finish(target.media_id, claimed_at, CaptionExtraction.Status.REFUSED, ())
    return _finish(target.media_id, claimed_at, CaptionExtraction.Status.OK, outcome)


def _claim(media_id: str, extractor: CaptionExtractor) -> datetime | None:
    """LLM を呼ぶ前に、抽出中の行を作って投稿を確保する。確保できなければ None。

    media_id の一意制約で、別のリクエストが処理中の投稿を二重に抽出しない。
    抽出中のまま STALE_AFTER を過ぎた行は、確保し直す。
    """
    now = timezone.now()
    fields = {
        "status": CaptionExtraction.Status.EXTRACTING,
        "model": extractor.model,
        "prompt_version": PROMPT_VERSION,
        "claimed_at": now,
        "extracted_at": None,
    }
    try:
        with transaction.atomic():
            CaptionExtraction.objects.create(media_id=media_id, **fields)
    except IntegrityError:
        reclaimed = CaptionExtraction.objects.filter(
            media_id=media_id,
            status=CaptionExtraction.Status.EXTRACTING,
            claimed_at__lt=now - STALE_AFTER,
        ).update(**fields)
        if not reclaimed:
            return None
    return now


def _own_claim(media_id: str, claimed_at: datetime) -> QuerySet[CaptionExtraction]:
    """自分が確保した抽出中の行。時間がかかって別のリクエストに拾い直されていたら空になる。"""
    return CaptionExtraction.objects.filter(
        media_id=media_id, status=CaptionExtraction.Status.EXTRACTING, claimed_at=claimed_at
    )


def _finish(
    media_id: str,
    claimed_at: datetime,
    status: CaptionExtraction.Status,
    places: tuple[Place, ...],
) -> _Outcome:
    with transaction.atomic():
        if not _own_claim(media_id, claimed_at).update(status=status, extracted_at=timezone.now()):
            # 別のリクエストが拾い直して処理している。結果はそちらに任せる。
            return _Outcome.SKIPPED
        extraction = CaptionExtraction.objects.get(media_id=media_id)
        ExtractedPlace.objects.bulk_create(
            ExtractedPlace(
                extraction=extraction,
                position=position,
                name=_normalize_place_field(place.name),
                area=_normalize_place_field(place.area),
                category=_normalize_place_field(place.category),
                confidence=place.confidence,
            )
            for position, place in enumerate(places)
        )
    return _Outcome.FINISHED


def _normalize_place_field(value: str | None) -> str | None:
    """前後の空白を除き、空なら「分からない」として None にし、列に入らない長さは切り詰める。"""
    if value is None:
        return None
    value = value.strip()
    return value[:_PLACE_FIELD_MAX_LENGTH] or None
