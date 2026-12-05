import base64
from urllib.parse import quote

import httpx
from django.test import SimpleTestCase

from instagram.image_downloader import HttpImageDownloader, ImageDownloadError

_MAX_BYTES = 1000


def _downloader(handler=None) -> HttpImageDownloader:
    def fail(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"通信してはいけない: {request.url}")

    return HttpImageDownloader(
        timeout_seconds=1.0,
        max_bytes=_MAX_BYTES,
        transport=httpx.MockTransport(handler or fail),
    )


class DataUrlTests(SimpleTestCase):
    # テストケース: パーセントエンコードした SVG の data: URL（デモモードの子メディアと同じ形）
    # 期待値: 通信せずに、デコードした中身と Content-Type を返す
    def test_decodes_percent_encoded_data_url(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg"><rect fill="#ffd8a8"/></svg>'
        image = _downloader().download("data:image/svg+xml," + quote(svg))
        self.assertEqual(image.content, svg.encode())
        self.assertEqual(image.content_type, "image/svg+xml")

    # テストケース: base64 の data: URL
    # 期待値: デコードした中身と Content-Type を返す
    def test_decodes_base64_data_url(self):
        payload = b"\x89PNG\r\n\x1a\nbinary"
        url = "data:image/png;base64," + base64.b64encode(payload).decode()
        image = _downloader().download(url)
        self.assertEqual(image.content, payload)
        self.assertEqual(image.content_type, "image/png")

    # テストケース: 画像でない data: URL、壊れた base64、大きすぎる data: URL
    # 期待値: ImageDownloadError
    def test_rejects_invalid_data_urls(self):
        for url in (
            "data:text/html,<script>alert(1)</script>",
            "data:,plain",
            "data:image/png;base64,@@@",
            "data:image/svg+xml," + "a" * (_MAX_BYTES + 1),
        ):
            with self.subTest(url=url[:40]), self.assertRaises(ImageDownloadError):
                _downloader().download(url)


class HttpUrlTests(SimpleTestCase):
    # テストケース: http(s) と data: 以外の URL、空の URL
    # 期待値: 通信せずに ImageDownloadError
    def test_rejects_other_schemes(self):
        for url in ("", "file:///etc/passwd", "ftp://cdn.example/a.jpg", "javascript:alert(1)"):
            with self.subTest(url=url), self.assertRaises(ImageDownloadError):
                _downloader().download(url)

    # テストケース: 画像を返す CDN の URL
    # 期待値: 中身と、パラメータを除いた Content-Type を返す
    def test_downloads_image(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(str(request.url), "https://cdn.example/a.jpg?oe=6750")
            return httpx.Response(
                200, content=b"jpeg-bytes", headers={"Content-Type": "image/jpeg; charset=binary"}
            )

        image = _downloader(handler).download("https://cdn.example/a.jpg?oe=6750")
        self.assertEqual(image.content, b"jpeg-bytes")
        self.assertEqual(image.content_type, "image/jpeg")

    # テストケース: 期限切れ（403）、画像でない Content-Type、Content-Length のない大きすぎる応答、
    #             Content-Length が大きすぎる応答、接続できないとき
    # 期待値: どれも ImageDownloadError
    def test_rejects_failed_responses(self):
        def oversized_stream():
            yield b"a" * 600
            yield b"a" * 600

        handlers = {
            "expired": lambda request: httpx.Response(403, content=b"URL signature expired"),
            "not image": lambda request: httpx.Response(
                200, content=b"<html>", headers={"Content-Type": "text/html"}
            ),
            "too large stream": lambda request: httpx.Response(
                200, content=oversized_stream(), headers={"Content-Type": "image/jpeg"}
            ),
            "too large header": lambda request: httpx.Response(
                200,
                content=b"small",
                headers={"Content-Type": "image/jpeg", "Content-Length": str(_MAX_BYTES + 1)},
            ),
        }

        def unreachable(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        handlers["unreachable"] = unreachable
        for name, handler in handlers.items():
            with self.subTest(name), self.assertRaises(ImageDownloadError):
                _downloader(handler).download("https://cdn.example/a.jpg")
