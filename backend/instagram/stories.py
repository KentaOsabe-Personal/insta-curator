"""公開中のストーリーの取得と読み出し。

投稿とは独立させ、ここで何が失敗しても投稿の取得と表示に影響しないようにする。
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from django.db import transaction
from django.db.models import Prefetch, QuerySet
from django.utils import timezone

from .gateway import FetchedStory, InstagramGateway, InstagramGatewayError, RateLimitedError
from .models import Story, TrackedAccount

logger = logging.getLogger(__name__)

# ストーリーが公開されている時間。
STORY_LIFETIME = timedelta(hours=24)


@dataclass(frozen=True)
class StoryFetchResult:
    account_id: int
    username: str
    status: Literal["ok", "skipped", "error"]


def _active_accounts(tab_id: int | None, account_id: int | None) -> QuerySet[TrackedAccount]:
    """取得を止めていないアカウントを、タブとアカウントで絞り込む。"""
    accounts = TrackedAccount.objects.filter(is_active=True)
    if tab_id is not None:
        accounts = accounts.filter(tabs=tab_id)
    if account_id is not None:
        accounts = accounts.filter(pk=account_id)
    return accounts.order_by("username")


def accounts_with_stories(*, tab_id: int | None, account_id: int | None) -> list[TrackedAccount]:
    """公開中のストーリーがあるアカウント。各アカウントの stories.all() は、公開中のものだけを古い順に返す。"""
    # 取得が続けて失敗していても期限切れを出さないように、読み出すときにも除く。
    published = Story.objects.filter(posted_at__gt=timezone.now() - STORY_LIFETIME)
    accounts = _active_accounts(tab_id, account_id).prefetch_related(
        Prefetch("stories", queryset=published.order_by("posted_at", "id"))
    )
    return [account for account in accounts if account.stories.all()]


def fetch_stories(
    gateway: InstagramGateway,
    *,
    min_interval: timedelta,
    tab_id: int | None,
    account_id: int | None,
) -> list[StoryFetchResult]:
    """有効なアカウントのストーリーをまとめて取得する。

    前回の取得から min_interval 以内のアカウントは飛ばす。投稿と違って、手動の取得でも飛ばす
    （ストーリーのために、投稿と共通の呼び出し回数の上限を使い切らないため）。
    """
    now = timezone.now()
    Story.objects.filter(posted_at__lte=now - STORY_LIFETIME).delete()

    results: list[StoryFetchResult] = []
    for account in _active_accounts(tab_id, account_id):
        fetched_at = account.last_stories_fetched_at
        if fetched_at is not None and now - fetched_at < min_interval:
            results.append(StoryFetchResult(account.id, account.username, "skipped"))
            continue
        try:
            stories = gateway.fetch_stories(account.username)
        except InstagramGatewayError as error:
            # 画面には出さず、ログにだけ残す。message は秘密情報を含まない。
            logger.warning(
                "@%s のストーリーを取得できませんでした: %s", account.username, error.message
            )
            results.append(StoryFetchResult(account.id, account.username, "error"))
            if isinstance(error, RateLimitedError):
                # 上限は投稿と共通なので、続けると投稿の取得にも響く。残りは次の機会に取る。
                break
            continue
        _replace_stories(account, stories, now)
        results.append(StoryFetchResult(account.id, account.username, "ok"))
    return results


def _replace_stories(
    account: TrackedAccount, stories: tuple[FetchedStory, ...], now: datetime
) -> None:
    """アカウントのストーリーを応答の内容で入れ替える。投稿者が消したものは、手元からも消える。"""
    with transaction.atomic():
        # 同じアカウントの入れ替えが重ならないようにする。取得を待つ間に削除されていたら何もしない。
        if not TrackedAccount.objects.select_for_update().filter(pk=account.pk).exists():
            return
        # 全部を消して作り直すと id が変わり、見ている途中の動画（パスに id が入る）が 404 になる。
        # 残っているものは行を保ったまま更新する。
        for story in stories:
            Story.objects.update_or_create(
                account=account,
                media_id=story.media_id,
                defaults={
                    "caption": story.caption,
                    "permalink": story.permalink,
                    "media_type": story.media_type,
                    "media_url": story.media_url,
                    "thumbnail_url": story.thumbnail_url,
                    "posted_at": story.posted_at,
                },
            )
        account.stories.exclude(media_id__in=[story.media_id for story in stories]).delete()
        TrackedAccount.objects.filter(pk=account.pk).update(last_stories_fetched_at=now)
