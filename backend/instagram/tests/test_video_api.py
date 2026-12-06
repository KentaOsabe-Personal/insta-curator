from unittest.mock import patch

from instagram.tests.test_saved_api import SavedApiTestCase
from instagram.video_streamer import VideoStream, VideoStreamError


class _Body:
    """閉じられたかを記録する、テスト用の動画の本文。"""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.closed = False

    def __iter__(self):
        return iter(self._chunks)

    def close(self) -> None:
        self.closed = True


class _FakeStreamer:
    """用意した URL の動画だけを返し、それ以外は失敗にするテスト用の中継の部品。

    受け取った URL と Range を記録する。
    """

    def __init__(self) -> None:
        self.videos: dict[str, bytes] = {}
        self.requested: list[tuple[str, str | None]] = []
        self.bodies: list[_Body] = []

    def open(self, url: str, range_header: str | None) -> VideoStream:
        self.requested.append((url, range_header))
        if url not in self.videos:
            raise VideoStreamError("forbidden")
        body = _Body([self.videos[url]])
        self.bodies.append(body)
        return VideoStream(
            status=206,
            headers={
                "Content-Type": "video/mp4",
                "Content-Length": str(len(self.videos[url])),
                "Content-Range": f"bytes 0-{len(self.videos[url]) - 1}/1000",
                "Accept-Ranges": "bytes",
            },
            body=body,
        )


class VideoApiTestCase(SavedApiTestCase):
    def setUp(self):
        super().setUp()
        self.streamer = _FakeStreamer()
        streamer_patch = patch("instagram.views.build_video_streamer", return_value=self.streamer)
        streamer_patch.start()
        self.addCleanup(streamer_patch.stop)

        self.video = self._create_post(
            "video",
            day=2,
            media_type="VIDEO",
            media_url="https://cdn.example/v.mp4",
            thumbnail_url="https://cdn.example/v_thumb.jpg",
        )
        self.carousel = self._create_post(
            "carousel",
            day=3,
            media_type="CAROUSEL_ALBUM",
            media_url="https://cdn.example/cover.jpg",
            children=[
                {
                    "media_id": "c1",
                    "media_type": "IMAGE",
                    "media_url": "https://cdn.example/c1.jpg",
                    "thumbnail_url": "",
                },
                {
                    "media_id": "c2",
                    "media_type": "VIDEO",
                    "media_url": "https://cdn.example/c2.mp4",
                    "thumbnail_url": "https://cdn.example/c2_thumb.jpg",
                },
            ],
        )

    def _posts(self) -> dict[str, dict]:
        response = self.client.get("/api/posts")
        self.assertEqual(response.status_code, 200)
        return {post["mediaId"]: post for post in response.data["posts"]}


class VideoUrlTests(VideoApiTestCase):
    # テストケース: 画像・動画・media_url のない動画・動画を含むカルーセルの投稿一覧
    # 期待値: videoUrl は動画の URL があるメディアだけに中継 API のパスが入り、それ以外は空文字
    def test_post_list_has_video_urls(self):
        self._create_post("no_url", day=4, media_type="VIDEO", media_url="")
        posts = self._posts()
        self.assertEqual(posts["m1"]["videoUrl"], "")
        self.assertEqual(posts["video"]["videoUrl"], f"/api/posts/{self.video.id}/videos/video")
        self.assertEqual(posts["no_url"]["videoUrl"], "")
        self.assertEqual(posts["carousel"]["videoUrl"], "")
        self.assertEqual(
            [child["videoUrl"] for child in posts["carousel"]["children"]],
            ["", f"/api/posts/{self.carousel.id}/videos/c2"],
        )

    # テストケース: 動画と、動画を含むカルーセルを保存し、そのあとアカウントを削除する
    # 期待値: 保存一覧の videoUrl は元の投稿の中継 API のパスになり、元の投稿が消えると空文字になる
    def test_saved_list_has_video_urls(self):
        self._save(self.video)
        self._save(self.carousel)
        saved = {item["post"]["mediaId"]: item["post"] for item in self._list()}
        self.assertEqual(saved["video"]["videoUrl"], f"/api/posts/{self.video.id}/videos/video")
        self.assertEqual(
            [child["videoUrl"] for child in saved["carousel"]["children"]],
            ["", f"/api/posts/{self.carousel.id}/videos/c2"],
        )

        self.client.delete(f"/api/accounts/{self.account.id}")
        saved = {item["post"]["mediaId"]: item["post"] for item in self._list()}
        self.assertEqual(saved["video"]["videoUrl"], "")
        self.assertEqual([child["videoUrl"] for child in saved["carousel"]["children"]], ["", ""])


class VideoStreamApiTests(VideoApiTestCase):
    # テストケース: 動画の投稿と、カルーセルの動画の子メディアを Range 付きで取る
    # 期待値: DB にある動画の URL と Range で中継の部品を呼び、206 と動画のヘッダー、本文を返す。
    #         同じオリジンから返すため、スクリプトが動かないようにする
    def test_streams_video_with_range(self):
        self.streamer.videos = {
            "https://cdn.example/v.mp4": b"parent",
            "https://cdn.example/c2.mp4": b"child",
        }
        for path, body in (
            (f"/api/posts/{self.video.id}/videos/video", b"parent"),
            (f"/api/posts/{self.carousel.id}/videos/c2", b"child"),
        ):
            with self.subTest(path):
                response = self.client.get(path, headers={"Range": "bytes=0-"})
                self.assertEqual(response.status_code, 206)
                # 本文を読み切ると、テストクライアントが response.close() を呼ぶ。テストから呼び直すと
                # request_finished で DB 接続が閉じられ、MySQL ではテストのトランザクションが切れる。
                self.assertEqual(b"".join(response.streaming_content), body)
                self.assertEqual(response["Content-Type"], "video/mp4")
                self.assertEqual(response["Content-Length"], str(len(body)))
                self.assertEqual(response["Content-Range"], f"bytes 0-{len(body) - 1}/1000")
                self.assertEqual(response["Accept-Ranges"], "bytes")
                self.assertIn("sandbox", response["Content-Security-Policy"])
        self.assertEqual(
            self.streamer.requested,
            [("https://cdn.example/v.mp4", "bytes=0-"), ("https://cdn.example/c2.mp4", "bytes=0-")],
        )
        self.assertTrue(all(body.closed for body in self.streamer.bodies))

    # テストケース: 存在しない投稿、存在しないメディア、画像のメディア、media_url のない動画
    # 期待値: どれも中継の部品を呼ばずに 404
    def test_not_found(self):
        no_url = self._create_post("no_url", day=4, media_type="VIDEO", media_url="")
        for path in (
            "/api/posts/999999/videos/video",
            f"/api/posts/{self.video.id}/videos/other",
            f"/api/posts/{self.post.id}/videos/m1",
            f"/api/posts/{self.carousel.id}/videos/carousel",
            f"/api/posts/{self.carousel.id}/videos/c1",
            f"/api/posts/{no_url.id}/videos/no_url",
        ):
            with self.subTest(path):
                self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.streamer.requested, [])

    # テストケース: 動画の URL の期限が切れていて、中継の部品が失敗する
    # 期待値: 502 と { detail }
    def test_upstream_error(self):
        response = self.client.get(f"/api/posts/{self.video.id}/videos/video")
        self.assertEqual(response.status_code, 502)
        self.assertIn("detail", response.json())
