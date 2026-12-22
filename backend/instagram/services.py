from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Literal

from django.db import transaction
from django.utils import timezone

from .gateway import FetchedMedia, FetchedProfile, InstagramGateway, InstagramGatewayError
from .models import Post, SavedPost, Tab, TrackedAccount

FetchStatus = Literal["ok", "skipped", "error"]
Registration = Literal["this_tab", "other_tab", "none"]

# 登録前の確認で見せる最新投稿の件数
LOOKUP_MEDIA_LIMIT = 3


@dataclass(frozen=True)
class AccountLookup:
    profile: FetchedProfile
    registration: Registration


def lookup_account(username: str, tab: Tab, gateway: InstagramGateway) -> AccountLookup:
    """登録前にアカウントを確認する。DB には書き込まない。

    登録済みのアカウントは、API の呼び出し上限を節約するため取得済みの情報を返す。
    ただし一度も取得に成功していないアカウント（確認機能より前に誤って登録された行など）は、
    取得済みの情報が当てにならないため API で確認する。
    """
    account = TrackedAccount.objects.filter(username=username).first()
    if account is None:
        return AccountLookup(_lookup_from_api(username, gateway), "none")

    registration: Registration = (
        "this_tab" if account.tabs.filter(pk=tab.pk).exists() else "other_tab"
    )
    if account.last_fetched_at is None:
        return AccountLookup(_lookup_from_api(username, gateway), registration)
    return AccountLookup(_saved_profile(account), registration)


def _lookup_from_api(username: str, gateway: InstagramGateway) -> FetchedProfile:
    # 確認には 1 枚目で十分なので、API の消費を増やさないよう子メディアは取らない。
    return gateway.fetch_profile(username, LOOKUP_MEDIA_LIMIT, include_children=False)


def _saved_profile(account: TrackedAccount) -> FetchedProfile:
    posts = account.posts.order_by("-posted_at")[:LOOKUP_MEDIA_LIMIT]
    return FetchedProfile(
        username=account.username,
        display_name=account.display_name,
        profile_picture_url=account.profile_picture_url,
        followers_count=account.followers_count,
        media_count=account.media_count,
        media=tuple(
            FetchedMedia(
                media_id=post.media_id,
                caption=post.caption,
                permalink=post.permalink,
                media_type=post.media_type,
                media_url=post.media_url,
                thumbnail_url=post.thumbnail_url,
                posted_at=post.posted_at,
            )
            for post in posts
        ),
    )


@dataclass(frozen=True)
class FetchResult:
    account_id: int
    username: str
    status: FetchStatus
    new_posts: int = 0
    error: str = ""


def fetch_account(
    account: TrackedAccount,
    gateway: InstagramGateway,
    *,
    media_limit: int,
    now: datetime | None = None,
) -> FetchResult:
    """1アカウント分の最新投稿を取得し、プロフィールと投稿を DB に反映する。"""
    now = now or timezone.now()
    try:
        profile = gateway.fetch_profile(account.username, media_limit, include_children=True)
    except InstagramGatewayError as error:
        account.last_fetch_error = error.message[:500]
        account.save(update_fields=["last_fetch_error", "updated_at"])
        return FetchResult(account.id, account.username, "error", error=account.last_fetch_error)

    with transaction.atomic():
        existing_ids = set(
            Post.objects.filter(
                media_id__in=[media.media_id for media in profile.media]
            ).values_list("media_id", flat=True)
        )
        for media in profile.media:
            Post.objects.update_or_create(
                media_id=media.media_id,
                defaults={
                    "account": account,
                    "caption": media.caption,
                    "permalink": media.permalink,
                    "media_type": media.media_type,
                    "media_url": media.media_url,
                    "thumbnail_url": media.thumbnail_url,
                    "posted_at": media.posted_at,
                    # 減った場合や空になった場合も、毎回最新の応答で上書きする。
                    "children": [asdict(child) for child in media.children],
                },
            )
        _relink_saved_posts([media.media_id for media in profile.media])

        account.display_name = profile.display_name[:200]
        account.profile_picture_url = profile.profile_picture_url
        account.followers_count = profile.followers_count
        account.media_count = profile.media_count
        account.last_fetched_at = now
        account.last_fetch_error = ""
        # ほかの項目は書かない。待つ間に進んだストーリーの取得の時刻などを、読み込んだときの値に戻さないため。
        account.save(
            update_fields=[
                "display_name",
                "profile_picture_url",
                "followers_count",
                "media_count",
                "last_fetched_at",
                "last_fetch_error",
                "updated_at",
            ]
        )

    new_posts = sum(1 for media in profile.media if media.media_id not in existing_ids)
    return FetchResult(account.id, account.username, "ok", new_posts=new_posts)


def _relink_saved_posts(media_ids: list[str]) -> None:
    """元の投稿が消えた保存を、同じ media_id で取得し直した投稿に結び付け直す。"""
    orphans = SavedPost.objects.filter(post__isnull=True, media_id__in=media_ids)
    for saved in orphans:
        saved.post = Post.objects.get(media_id=saved.media_id)
        # 更新日時はメモと状態の更新を表すため、結び付け直しでは変えない。
        saved.save(update_fields=["post"])


def fetch_active_accounts(
    gateway: InstagramGateway,
    *,
    force: bool,
    media_limit: int,
    min_interval: timedelta,
    tab_id: int | None = None,
    now: datetime | None = None,
) -> list[FetchResult]:
    """有効なアカウントをまとめて取得する。tab_id を指定するとそのタブのアカウントだけを取得する。

    force=False（起動時の自動取得）では、前回取得から min_interval 以内のアカウントを
    スキップして API の呼び出し上限を節約する。
    """
    now = now or timezone.now()
    accounts = TrackedAccount.objects.filter(is_active=True)
    if tab_id is not None:
        accounts = accounts.filter(tabs=tab_id)
    results: list[FetchResult] = []
    for account in accounts.order_by("username"):
        recently_fetched = (
            account.last_fetched_at is not None and now - account.last_fetched_at < min_interval
        )
        if not force and recently_fetched:
            results.append(FetchResult(account.id, account.username, "skipped"))
            continue
        results.append(fetch_account(account, gateway, media_limit=media_limit, now=now))
    return results
