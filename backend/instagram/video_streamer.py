"""取得済みの投稿の動画を、Instagram の CDN からそのまま中継する部品。

ブラウザから CDN の動画を直接読むと、CDN が別ドメインへリダイレクトし、そのリダイレクトの応答の
Cross-Origin-Resource-Policy: same-origin でブラウザ（iOS Safari など）が読み込みを止める。
そこでサーバーがリダイレクトをたどって取り、同じオリジンから返す。

Instagram との境界（gateway）とは分け、テストではこの部品だけを差し替える。
中継する URL は DB に取得済みの投稿の値だけを使い、クライアントから受け取らない（SSRF を防ぐため）。
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx
from django.conf import settings

# シークや途中からの再生のため、ブラウザの Range をそのまま CDN に渡し、範囲の応答のヘッダーを返す。
_FORWARDED_HEADERS = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")
_CHUNK_SIZE = 64 * 1024


class VideoBody(Protocol):
    """動画の本文。読み終わったら、または途中でやめたら close で CDN との接続を閉じる。"""

    def __iter__(self) -> Iterator[bytes]: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class VideoStream:
    status: int
    headers: dict[str, str]
    body: VideoBody


class VideoStreamError(Exception):
    """動画を取れなかったことを表す（URL の期限切れ、接続できないなど）。"""


class VideoStreamer(Protocol):
    def open(self, url: str, range_header: str | None) -> VideoStream:
        """URL の動画を開く。取れなければ VideoStreamError を投げる。"""
        ...


class _UpstreamBody:
    """httpx の応答を少しずつ読み、close で応答と接続を閉じる。

    Django は応答を返し終えると本文の close を呼ぶ。ジェネレーターだと、読み始める前に
    閉じられたとき finally が動かないため、close を持つ入れ物にする。
    """

    def __init__(self, client: httpx.Client, response: httpx.Response) -> None:
        self._client = client
        self._response = response

    def __iter__(self) -> Iterator[bytes]:
        try:
            yield from self._response.iter_bytes(_CHUNK_SIZE)
        except httpx.HTTPError:
            # 途中で切れたときは、そこまでで打ち切る（ブラウザが Range で取り直す）。
            return

    def close(self) -> None:
        self._response.close()
        self._client.close()


class HttpVideoStreamer:
    def __init__(
        self, *, timeout_seconds: float, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._timeout = timeout_seconds
        self._transport = transport

    def open(self, url: str, range_header: str | None) -> VideoStream:
        if urlsplit(url).scheme.lower() not in {"http", "https"}:
            raise VideoStreamError("http(s) 以外の URL は扱いません。")
        client = httpx.Client(
            timeout=self._timeout, transport=self._transport, follow_redirects=True
        )
        try:
            # 圧縮されると、転送する Content-Length と展開した本文の長さが食い違うため、圧縮させない。
            headers = {"Accept-Encoding": "identity"}
            if range_header:
                headers["Range"] = range_header
            response = client.send(client.build_request("GET", url, headers=headers), stream=True)
        except httpx.HTTPError:
            client.close()
            raise VideoStreamError("動画に接続できませんでした。") from None

        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if response.status_code not in {200, 206} or not content_type.startswith("video/"):
            # 期限切れの URL は 403 になる。動画以外は同じオリジンから返さない。
            response.close()
            client.close()
            raise VideoStreamError(f"HTTP {response.status_code} {content_type}")

        return VideoStream(
            status=response.status_code,
            headers={
                name: response.headers[name]
                for name in _FORWARDED_HEADERS
                if name in response.headers
            },
            body=_UpstreamBody(client, response),
        )


def build_video_streamer() -> VideoStreamer:
    return HttpVideoStreamer(timeout_seconds=settings.IG_HTTP_TIMEOUT_SECONDS)
