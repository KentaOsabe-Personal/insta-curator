"""Instagram Graph API（Business Discovery）との境界。

外部 API の型・例外・アクセストークンはこのモジュールの外へ出さない。
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from urllib.parse import quote

import httpx
from django.conf import settings
from django.utils import timezone


@dataclass(frozen=True)
class FetchedChild:
    """カルーセルの子メディア（1 枚ずつの画像または動画）。"""

    media_id: str
    media_type: str
    media_url: str
    thumbnail_url: str


@dataclass(frozen=True)
class FetchedMedia:
    media_id: str
    caption: str
    permalink: str
    media_type: str
    media_url: str
    thumbnail_url: str
    posted_at: datetime
    # カルーセルの子メディア。子メディアを取らない取得や、カルーセル以外の投稿では空。
    children: tuple[FetchedChild, ...] = ()


@dataclass(frozen=True)
class FetchedStory:
    """公開中のストーリー 1 件。caption と URL は、無ければ空文字。"""

    media_id: str
    caption: str
    permalink: str
    media_type: str
    media_url: str
    thumbnail_url: str
    posted_at: datetime


@dataclass(frozen=True)
class FetchedProfile:
    username: str
    display_name: str
    profile_picture_url: str
    followers_count: int | None
    media_count: int | None
    media: tuple[FetchedMedia, ...]


@dataclass(frozen=True)
class TokenStatus:
    """アクセストークンの状態。expires_at が None のトークンは期限がない（または不明）。"""

    is_valid: bool
    expires_at: datetime | None


class InstagramGatewayError(Exception):
    """利用者へそのまま表示してよい、秘密情報を含まないメッセージを持つ例外。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AccountNotFoundError(InstagramGatewayError):
    pass


class RateLimitedError(InstagramGatewayError):
    pass


class InstagramGateway(Protocol):
    mode: str

    def fetch_profile(
        self, username: str, media_limit: int, *, include_children: bool
    ) -> FetchedProfile:
        """プロフィールと最新の投稿を取得する。

        include_children=True のときは、カルーセルの子メディアも同じ 1 回の呼び出しで取得する。
        """
        ...

    def fetch_stories(self, username: str) -> tuple[FetchedStory, ...]:
        """公開中のストーリーをすべて取得する。1 件も無ければ空。並び順は決まっていない。"""
        ...

    def fetch_token_status(self) -> TokenStatus | None:
        """トークンの状態を返す。トークンを使わないゲートウェイは None を返す。"""
        ...


_RATE_LIMIT_CODES = {4, 17, 32, 613, 80002}
_TOKEN_ERROR_CODE = 190
_NOT_FOUND_SUBCODE = 2207013
# ストーリーの応答はページに分かれる。取り残すと公開中のものを手元から消してしまうので、
# 1 回で全件を受け取れるように、多めの件数を指定する。
_STORIES_LIMIT = 100


class GraphApiGateway:
    mode = "graph"

    def __init__(
        self,
        *,
        ig_user_id: str,
        access_token: str,
        api_version: str,
        base_url: str,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._ig_user_id = ig_user_id
        self._access_token = access_token
        self._api_base = f"{base_url.rstrip('/')}/{api_version}"
        self._endpoint = f"{self._api_base}/{ig_user_id}"
        self._timeout = timeout_seconds
        self._transport = transport

    def fetch_profile(
        self, username: str, media_limit: int, *, include_children: bool
    ) -> FetchedProfile:
        # username は normalize_username で検証済み（英数字・._ のみ）であることが前提。
        media_fields = "id,caption,permalink,media_type,media_url,thumbnail_url,timestamp"
        if include_children:
            # 子メディアの一覧に paging は付かず、全件が 1 回で返る。
            media_fields += ",children{id,media_type,media_url,thumbnail_url}"
        fields = (
            f"business_discovery.username({username})"
            "{username,name,profile_picture_url,followers_count,media_count,"
            f"media.limit({media_limit}){{{media_fields}}}}}"
        )
        return _parse_profile(self._discover(username, fields), username)

    def fetch_stories(self, username: str) -> tuple[FetchedStory, ...]:
        # 投稿と 1 回にまとめず、別の呼び出しで取る。理由は 2 つ。
        # - Business Discovery でストーリーを取れることは公式資料に書かれておらず、予告なく塞がれうる
        #   （2026-12-22 に Graph API v27.0 で取れることを確かめた）。
        # - 使えない項目が 1 つでも混ざると応答全体がエラーになる。まとめると、ストーリーが塞がれたときに
        #   投稿も取れなくなる。
        fields = (
            f"business_discovery.username({username})"
            f"{{username,stories.limit({_STORIES_LIMIT})"
            "{id,caption,permalink,media_type,media_url,thumbnail_url,timestamp}}"
        )
        return _parse_stories(self._discover(username, fields))

    def _discover(self, username: str, fields: str) -> dict:
        """Business Discovery を呼び、応答の business_discovery を返す。"""
        response = self._get(self._endpoint, {"fields": fields})
        payload = _json_or_empty(response)
        if response.status_code != 200 or "error" in payload:
            raise _translate_error(payload, username)
        discovery = payload.get("business_discovery")
        if not isinstance(discovery, dict):
            raise InstagramGatewayError("Instagram API の応答を解釈できませんでした。")
        return discovery

    def fetch_token_status(self) -> TokenStatus:
        response = self._get(f"{self._api_base}/debug_token", {"input_token": self._access_token})
        payload = _json_or_empty(response)
        if response.status_code != 200 or "error" in payload:
            error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
            # 期限切れ・失効したトークンでは debug_token 自体がトークンエラーになる。
            if error.get("code") == _TOKEN_ERROR_CODE:
                return TokenStatus(is_valid=False, expires_at=None)
            raise _translate_error(payload, "")

        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("is_valid"), bool):
            raise InstagramGatewayError("Instagram API の応答を解釈できませんでした。")
        expires_at = data.get("expires_at")
        return TokenStatus(
            is_valid=data["is_valid"],
            # 0 は期限のないトークンを表す。
            expires_at=(
                datetime.fromtimestamp(expires_at, tz=UTC)
                if isinstance(expires_at, int) and expires_at > 0
                else None
            ),
        )

    def _get(self, url: str, params: dict[str, str]) -> httpx.Response:
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                return client.get(url, params={**params, "access_token": self._access_token})
        except httpx.HTTPError:
            # 例外メッセージには access_token を含む URL が入りうるため、外へ出さない。
            raise InstagramGatewayError("Instagram API に接続できませんでした。") from None


def _json_or_empty(response: httpx.Response) -> dict:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _translate_error(payload: dict, username: str) -> InstagramGatewayError:
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    code = error.get("code")
    subcode = error.get("error_subcode")
    if subcode == _NOT_FOUND_SUBCODE or code == 110:
        return AccountNotFoundError(
            f"@{username} が見つかりません。"
            "ビジネス／クリエイターアカウントではない可能性があります。"
        )
    if code in _RATE_LIMIT_CODES:
        return RateLimitedError(
            "Instagram API の呼び出し上限に達しました。しばらく待ってから再取得してください。"
        )
    if code == _TOKEN_ERROR_CODE:
        return InstagramGatewayError(
            "アクセストークンが無効か期限切れです。"
            "IG_ACCESS_TOKEN（ローカルは .env、AWS は SSM Parameter Store）を更新してください。"
        )
    message = error.get("message")
    if isinstance(message, str) and message:
        return InstagramGatewayError(f"Instagram API エラー: {message[:300]}")
    return InstagramGatewayError("Instagram API から予期しない応答が返りました。")


def _parse_profile(discovery: dict, requested_username: str) -> FetchedProfile:
    media_items = discovery.get("media", {}).get("data", [])
    media = tuple(
        _parse_media(item) for item in media_items if isinstance(item, dict) and item.get("id")
    )
    return FetchedProfile(
        username=str(discovery.get("username") or requested_username),
        display_name=str(discovery.get("name") or ""),
        profile_picture_url=str(discovery.get("profile_picture_url") or ""),
        followers_count=_int_or_none(discovery.get("followers_count")),
        media_count=_int_or_none(discovery.get("media_count")),
        media=media,
    )


def _parse_media(item: dict) -> FetchedMedia:
    return FetchedMedia(
        media_id=str(item["id"]),
        caption=str(item.get("caption") or ""),
        permalink=str(item.get("permalink") or ""),
        media_type=str(item.get("media_type") or ""),
        # 2026-09 以降、ダウンロード設定や著作権チェックで media_url が返らない場合がある。
        media_url=str(item.get("media_url") or ""),
        thumbnail_url=str(item.get("thumbnail_url") or ""),
        posted_at=_parse_timestamp(item.get("timestamp")),
        children=_parse_children(item.get("children")),
    )


def _parse_children(value: object) -> tuple[FetchedChild, ...]:
    # 子メディアの応答が壊れていても、親の投稿は取得できるように空として扱う。
    if not isinstance(value, dict) or not isinstance(value.get("data"), list):
        return ()
    return tuple(
        FetchedChild(
            media_id=str(item["id"]),
            media_type=str(item.get("media_type") or ""),
            media_url=str(item.get("media_url") or ""),
            # 画像の子メディアには thumbnail_url のキー自体がない。
            thumbnail_url=str(item.get("thumbnail_url") or ""),
        )
        for item in value["data"]
        if isinstance(item, dict) and item.get("id")
    )


def _parse_stories(discovery: dict) -> tuple[FetchedStory, ...]:
    # 公開中のストーリーが無いときは、項目ごと応答から消える。
    if "stories" not in discovery:
        return ()
    stories = discovery["stories"]
    # 子メディアと違い、壊れた応答を空として扱わない。空は「手元のストーリーを全部消す」を意味する。
    if not isinstance(stories, dict) or not isinstance(stories.get("data"), list):
        raise InstagramGatewayError("Instagram API の応答を解釈できませんでした。")
    return tuple(
        FetchedStory(
            media_id=str(item["id"]),
            caption=str(item.get("caption") or ""),
            permalink=str(item.get("permalink") or ""),
            media_type=str(item.get("media_type") or ""),
            media_url=str(item.get("media_url") or ""),
            thumbnail_url=str(item.get("thumbnail_url") or ""),
            posted_at=_parse_timestamp(item.get("timestamp")),
        )
        for item in stories["data"]
        if isinstance(item, dict) and item.get("id")
    )


def _parse_timestamp(value: object) -> datetime:
    if isinstance(value, str):
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            pass
    return timezone.now()


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) else None


class FakeGateway:
    """IG_USER_ID / IG_ACCESS_TOKEN 未設定時に使う、デモ用の決定的なダミーデータ。

    `missing` で始まるユーザー名は「見つからない」エラーを再現する。
    """

    mode = "fake"

    _SAMPLES = (
        ("IMAGE", "【新店】中目黒の路地裏に大衆酒場がオープン🍶 名物はレモンサワーと煮込み。"),
        ("CAROUSEL_ALBUM", "濃厚煮干しラーメン🍜 恵比寿駅徒歩5分。平日でも30分待ち。"),
        ("IMAGE", "神田の老舗居酒屋。刺し盛りがこのボリュームで1,500円は破格🐟"),
        ("VIDEO", "三軒茶屋でハシゴ酒するならここ！せんべろ3軒まとめ🍻"),
        ("IMAGE", "西荻窪の町中華。チャーハンと餃子で900円。#町中華"),
        ("IMAGE", "渋谷・宇田川町のつけ麺。〆の雑炊まで最高でした。"),
    )

    def fetch_profile(
        self, username: str, media_limit: int, *, include_children: bool
    ) -> FetchedProfile:
        self._require_existing(username)
        now = timezone.now().replace(minute=0, second=0, microsecond=0)
        offset = sum(ord(char) for char in username) % len(self._SAMPLES)
        media = tuple(
            self._media(username, index, offset, now, include_children=include_children)
            for index in range(min(media_limit, 4))
        )
        return FetchedProfile(
            username=username,
            display_name=f"{username}（デモ）",
            profile_picture_url="",
            followers_count=1000 + offset * 137,
            media_count=len(media),
            media=media,
        )

    def fetch_stories(self, username: str) -> tuple[FetchedStory, ...]:
        """ユーザー名によって、3 件（真ん中は開けない動画）、1 件、0 件のどれかになる。"""
        self._require_existing(username)
        now = timezone.now().replace(minute=0, second=0, microsecond=0)
        offset = sum(ord(char) for char in username)
        kinds = (("IMAGE", "VIDEO", "IMAGE"), ("IMAGE",), ())[offset % 3]
        return tuple(
            FetchedStory(
                media_id=f"fake_{username}_story_{number}",
                caption="本日のおすすめです🍶 18時から開けています。" if number == 1 else "",
                permalink=f"https://www.instagram.com/{username}/",
                media_type=media_type,
                media_url=(
                    _numbered_svg(number, height=711, fill="#a5d8ff")
                    if media_type == "IMAGE"
                    else ""
                ),
                thumbnail_url="",
                posted_at=now - timedelta(hours=offset % 5 + (len(kinds) - number) * 4),
            )
            for number, media_type in enumerate(kinds, start=1)
        )

    def fetch_token_status(self) -> None:
        return None

    @staticmethod
    def _require_existing(username: str) -> None:
        if username.startswith("missing"):
            raise AccountNotFoundError(
                f"@{username} が見つかりません。"
                "ビジネス／クリエイターアカウントではない可能性があります。"
            )

    def _media(
        self, username: str, index: int, offset: int, now: datetime, *, include_children: bool
    ) -> FetchedMedia:
        media_id = f"fake_{username}_{index}"
        media_type, caption = self._SAMPLES[(offset + index) % len(self._SAMPLES)]
        return FetchedMedia(
            media_id=media_id,
            caption=caption,
            permalink=f"https://www.instagram.com/{username}/",
            media_type=media_type,
            media_url="",
            thumbnail_url="",
            posted_at=now - timedelta(hours=offset * 3 + index * 19),
            children=(
                self._carousel_children(media_id)
                if include_children and media_type == "CAROUSEL_ALBUM"
                else ()
            ),
        )

    @staticmethod
    def _carousel_children(media_id: str) -> tuple[FetchedChild, ...]:
        """番号入りの画像 2 件と、URL が空（プレースホルダー確認用）の 1 件。

        外部の画像サービスに頼らず、オフラインでも表示できるように data: URI の SVG を使う。
        """
        return (
            FetchedChild(f"{media_id}_child_1", "IMAGE", _numbered_svg(1), ""),
            FetchedChild(f"{media_id}_child_2", "IMAGE", "", ""),
            FetchedChild(f"{media_id}_child_3", "IMAGE", _numbered_svg(3), ""),
        )


def _numbered_svg(number: int, *, height: int = 400, fill: str = "#ffd8a8") -> str:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 {height}">'
        f'<rect width="400" height="{height}" fill="{fill}"/>'
        f'<text x="200" y="{height // 2}" font-size="160" font-family="sans-serif" font-weight="bold" '
        f'fill="#d9480f" text-anchor="middle" dominant-baseline="central">{number}</text>'
        "</svg>"
    )
    # 色の # などで URI が途切れないように、パーセントエンコードする。
    return "data:image/svg+xml," + quote(svg)


def build_gateway() -> InstagramGateway:
    if settings.IG_USER_ID and settings.IG_ACCESS_TOKEN:
        return GraphApiGateway(
            ig_user_id=settings.IG_USER_ID,
            access_token=settings.IG_ACCESS_TOKEN,
            api_version=settings.IG_GRAPH_API_VERSION,
            base_url=settings.IG_GRAPH_API_BASE_URL,
            timeout_seconds=settings.IG_HTTP_TIMEOUT_SECONDS,
        )
    return FakeGateway()
