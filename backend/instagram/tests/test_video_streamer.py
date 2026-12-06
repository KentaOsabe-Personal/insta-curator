import httpx
from django.test import SimpleTestCase

from instagram.video_streamer import HttpVideoStreamer, VideoStreamError


def _streamer(handler=None) -> HttpVideoStreamer:
    def fail(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"通信してはいけない: {request.url}")

    return HttpVideoStreamer(timeout_seconds=1.0, transport=httpx.MockTransport(handler or fail))


def _read(stream) -> bytes:
    try:
        return b"".join(stream.body)
    finally:
        stream.body.close()


class HttpVideoStreamerTests(SimpleTestCase):
    # テストケース: Range 付きで開くと、CDN が別ドメインへリダイレクトしてから 206 を返す
    # 期待値: リダイレクトをたどり、Range を転送し、Referer は送らず圧縮もさせない。
    #         206 と動画のヘッダー、本文を返す
    def test_follows_redirect_and_forwards_range(self):
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.url.host == "cdn.example":
                return httpx.Response(302, headers={"Location": "https://edge.example/v.mp4"})
            return httpx.Response(
                206,
                content=b"ab",
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Length": "2",
                    "Content-Range": "bytes 0-1/100",
                    "Accept-Ranges": "bytes",
                    "Set-Cookie": "x=1",
                },
            )

        stream = _streamer(handler).open("https://cdn.example/v.mp4?oe=1", "bytes=0-1")
        self.assertEqual(stream.status, 206)
        self.assertEqual(
            stream.headers,
            {
                "Content-Type": "video/mp4",
                "Content-Length": "2",
                "Content-Range": "bytes 0-1/100",
                "Accept-Ranges": "bytes",
            },
        )
        self.assertEqual(_read(stream), b"ab")
        self.assertEqual(
            [str(request.url) for request in requests],
            ["https://cdn.example/v.mp4?oe=1", "https://edge.example/v.mp4"],
        )
        for request in requests:
            self.assertEqual(request.headers.get("Range"), "bytes=0-1")
            self.assertNotIn("Referer", request.headers)
            self.assertEqual(request.headers.get("Accept-Encoding"), "identity")

    # テストケース: Range なしで開く
    # 期待値: Range を付けずに取り、200 をそのまま返す
    def test_opens_without_range(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertNotIn("Range", request.headers)
            return httpx.Response(200, content=b"video", headers={"Content-Type": "video/mp4"})

        stream = _streamer(handler).open("https://cdn.example/v.mp4", None)
        self.assertEqual(stream.status, 200)
        self.assertEqual(_read(stream), b"video")

    # テストケース: http(s) 以外の URL、空の URL
    # 期待値: 通信せずに VideoStreamError
    def test_rejects_other_schemes(self):
        for url in ("", "file:///etc/passwd", "data:video/mp4,abc", "ftp://cdn.example/v.mp4"):
            with self.subTest(url=url), self.assertRaises(VideoStreamError):
                _streamer().open(url, None)

    # テストケース: 期限切れ（403）、範囲外（416）、動画でない Content-Type、接続できないとき
    # 期待値: どれも VideoStreamError
    def test_rejects_failed_responses(self):
        def connect_error(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("down", request=request)

        handlers = {
            "403": lambda request: httpx.Response(403, content=b"expired"),
            "416": lambda request: httpx.Response(416, headers={"Content-Type": "video/mp4"}),
            "html": lambda request: httpx.Response(
                200, content=b"<script>", headers={"Content-Type": "text/html"}
            ),
            "connect": connect_error,
        }
        for name, handler in handlers.items():
            with self.subTest(name), self.assertRaises(VideoStreamError):
                _streamer(handler).open("https://cdn.example/v.mp4", None)
