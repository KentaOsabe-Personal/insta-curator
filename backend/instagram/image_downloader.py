"""保存した投稿の画像をダウンロードする部品。

Instagram との境界（gateway）とは分け、テストではこの部品だけを差し替える。
ダウンロードする URL は DB に取得済みの投稿の値だけを使い、クライアントから受け取らない（SSRF を防ぐため）。
"""

import base64
import binascii
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import unquote_to_bytes, urlsplit

import httpx
from django.conf import settings


@dataclass(frozen=True)
class DownloadedImage:
    content: bytes
    content_type: str


class ImageDownloadError(Exception):
    """画像を取れなかったことを表す。保存自体は止めず、その画像を「なし」として扱う。"""


class ImageDownloader(Protocol):
    def download(self, url: str) -> DownloadedImage:
        """URL の画像を返す。取れなければ ImageDownloadError を投げる。"""
        ...


class HttpImageDownloader:
    """http(s) は httpx で取り、data: URL は通信せずにその場でデコードする。"""

    def __init__(
        self,
        *,
        timeout_seconds: float,
        max_bytes: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._timeout = timeout_seconds
        self._max_bytes = max_bytes
        self._transport = transport

    def download(self, url: str) -> DownloadedImage:
        scheme = urlsplit(url).scheme.lower()
        if scheme == "data":
            return self._decode_data_url(url)
        if scheme in {"http", "https"}:
            return self._fetch(url)
        raise ImageDownloadError("http(s) と data: 以外の URL は扱いません。")

    def _fetch(self, url: str) -> DownloadedImage:
        try:
            with httpx.Client(
                timeout=self._timeout, transport=self._transport, follow_redirects=True
            ) as client:
                with client.stream("GET", url) as response:
                    if response.status_code != 200:
                        # 期限切れの URL は 403 になる。取得し直してまで取りに行かない。
                        raise ImageDownloadError(f"HTTP {response.status_code}")
                    content_type = _media_type(response.headers.get("Content-Type", ""))
                    self._check_image_type(content_type)
                    declared = response.headers.get("Content-Length", "")
                    if declared.isdigit() and int(declared) > self._max_bytes:
                        raise ImageDownloadError("画像が大きすぎます。")
                    # Content-Length がない応答もあるため、読みながら大きさを数える。
                    chunks: list[bytes] = []
                    size = 0
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > self._max_bytes:
                            raise ImageDownloadError("画像が大きすぎます。")
                        chunks.append(chunk)
        except httpx.HTTPError:
            raise ImageDownloadError("画像に接続できませんでした。") from None
        return DownloadedImage(content=b"".join(chunks), content_type=content_type)

    def _decode_data_url(self, url: str) -> DownloadedImage:
        header, separator, data = url.partition(",")
        if not separator:
            raise ImageDownloadError("data: URL の形式が不正です。")
        # header は "data:<media type>[;<parameter>...][;base64]"
        params = header[len("data:") :].split(";")
        content_type = _media_type(params[0])
        self._check_image_type(content_type)
        if "base64" in (param.strip().lower() for param in params[1:]):
            try:
                content = base64.b64decode(data, validate=True)
            except binascii.Error:
                raise ImageDownloadError("data: URL の base64 が不正です。") from None
        else:
            content = unquote_to_bytes(data)
        if len(content) > self._max_bytes:
            raise ImageDownloadError("画像が大きすぎます。")
        return DownloadedImage(content=content, content_type=content_type)

    @staticmethod
    def _check_image_type(content_type: str) -> None:
        if not content_type.startswith("image/"):
            raise ImageDownloadError("画像ではありません。")


def _media_type(value: str) -> str:
    return value.split(";", 1)[0].strip().lower()


def build_image_downloader() -> ImageDownloader:
    return HttpImageDownloader(
        timeout_seconds=settings.IG_HTTP_TIMEOUT_SECONDS,
        max_bytes=settings.SAVED_IMAGE_MAX_BYTES,
    )
