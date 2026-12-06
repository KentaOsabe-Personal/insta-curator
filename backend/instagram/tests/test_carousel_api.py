from datetime import UTC, datetime
from unittest.mock import patch

from rest_framework.test import APITestCase

from instagram.gateway import FakeGateway, FetchedChild, FetchedMedia, FetchedProfile
from instagram.models import Tab, TrackedAccount


def _child(media_id: str, media_type: str = "IMAGE", media_url: str = "") -> FetchedChild:
    return FetchedChild(
        media_id=media_id,
        media_type=media_type,
        media_url=media_url,
        thumbnail_url=f"https://cdn.example/{media_id}_thumb.jpg" if media_type == "VIDEO" else "",
    )


class _ScriptedGateway:
    """呼ばれるたびに、用意したカルーセルの子メディアを順に返すテスト用の gateway。

    受け取った include_children を記録する。
    """

    mode = "graph"

    def __init__(self, *children_per_call: tuple[FetchedChild, ...]) -> None:
        self._children_per_call = list(children_per_call)
        self.include_children_calls: list[bool] = []

    def fetch_profile(
        self, username: str, media_limit: int, *, include_children: bool
    ) -> FetchedProfile:
        self.include_children_calls.append(include_children)
        posted_at = datetime(2026, 12, 1, tzinfo=UTC)
        return FetchedProfile(
            username=username,
            display_name="",
            profile_picture_url="",
            followers_count=None,
            media_count=2,
            media=(
                FetchedMedia(
                    media_id="carousel",
                    caption="",
                    permalink="",
                    media_type="CAROUSEL_ALBUM",
                    media_url="https://cdn.example/cover.jpg",
                    thumbnail_url="",
                    posted_at=posted_at,
                    children=self._children_per_call.pop(0),
                ),
                FetchedMedia(
                    media_id="single",
                    caption="",
                    permalink="",
                    media_type="IMAGE",
                    media_url="https://cdn.example/single.jpg",
                    thumbnail_url="",
                    posted_at=posted_at.replace(day=2),
                ),
            ),
        )

    def fetch_token_status(self) -> None:
        return None


class _RecordingFakeGateway(FakeGateway):
    """デモ用の gateway の応答をそのまま返し、受け取った include_children を記録する。"""

    def __init__(self) -> None:
        self.include_children_calls: list[bool] = []

    def fetch_profile(
        self, username: str, media_limit: int, *, include_children: bool
    ) -> FetchedProfile:
        self.include_children_calls.append(include_children)
        return super().fetch_profile(username, media_limit, include_children=include_children)


class CarouselChildrenApiTests(APITestCase):
    def setUp(self):
        self.food = Tab.objects.get(name="ご飯")
        self.account = TrackedAccount.objects.create(username="ramen_tokyo")
        self.account.tabs.add(self.food)

    def _posts_by_media_id(self) -> dict[str, dict]:
        response = self.client.get("/api/posts")
        self.assertEqual(response.status_code, 200)
        return {post["mediaId"]: post for post in response.data["posts"]}

    # テストケース: 画像と動画の子メディアを持つカルーセルと、カルーセル以外の投稿を同期する
    # 期待値: 同期はゲートウェイに子メディアを取るよう指定し、/api/posts のカルーセルに
    #         子メディアが順序どおり camelCase で出る。カルーセル以外は空の配列になる
    def test_synced_children_appear_in_posts_api(self):
        gateway = _ScriptedGateway(
            (_child("c1", media_url="https://cdn.example/c1.jpg"), _child("c2", "VIDEO"))
        )
        with patch("instagram.views.build_gateway", return_value=gateway):
            response = self.client.post(f"/api/accounts/{self.account.id}/fetch")
        self.assertEqual(response.data["results"][0]["status"], "ok")
        self.assertEqual(gateway.include_children_calls, [True])

        posts = self._posts_by_media_id()
        self.assertEqual(
            posts["carousel"]["children"],
            [
                {
                    "mediaId": "c1",
                    "mediaType": "IMAGE",
                    "mediaUrl": "https://cdn.example/c1.jpg",
                    "thumbnailUrl": "",
                    "videoUrl": "",
                },
                {
                    "mediaId": "c2",
                    "mediaType": "VIDEO",
                    "mediaUrl": "",
                    "thumbnailUrl": "https://cdn.example/c2_thumb.jpg",
                    # 動画の URL が返らなかった子メディアは、中継もできない。
                    "videoUrl": "",
                },
            ],
        )
        self.assertEqual(posts["single"]["children"], [])

    # テストケース: 子メディア3件のカルーセルを、1件・0件に減った応答で再同期する
    # 期待値: /api/posts の子メディアが毎回最新の応答に置き換わる
    def test_resync_replaces_children(self):
        gateway = _ScriptedGateway(
            (_child("c1"), _child("c2"), _child("c3")),
            (_child("c2"),),
            (),
        )
        with patch("instagram.views.build_gateway", return_value=gateway):
            self.client.post(f"/api/accounts/{self.account.id}/fetch")
            self.assertEqual(
                [c["mediaId"] for c in self._posts_by_media_id()["carousel"]["children"]],
                ["c1", "c2", "c3"],
            )

            self.client.post(f"/api/accounts/{self.account.id}/fetch")
            self.assertEqual(
                [c["mediaId"] for c in self._posts_by_media_id()["carousel"]["children"]],
                ["c2"],
            )

            self.client.post("/api/fetch", {"force": True}, format="json")
            self.assertEqual(self._posts_by_media_id()["carousel"]["children"], [])

        self.assertEqual(gateway.include_children_calls, [True, True, True])

    # テストケース: 未登録のアカウントを登録前に確認する
    # 期待値: 確認ダイアログはゲートウェイに子メディアを取らないよう指定し、応答に children を含めない
    def test_lookup_does_not_request_children(self):
        gateway = _RecordingFakeGateway()
        with patch("instagram.views.build_gateway", return_value=gateway):
            response = self.client.get(
                "/api/accounts/lookup", {"username": "new_shop", "tabId": self.food.id}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(gateway.include_children_calls, [False])
        for post in response.data["posts"]:
            self.assertNotIn("children", post)

    # テストケース: デモモードでカルーセルを含むアカウントを同期する
    # 期待値: カルーセルに子メディアが3件付き、2件は data: URI の画像、1件は URL が空になる。
    #         カルーセル以外の投稿は空の配列になる
    def test_demo_carousel_has_three_children(self):
        response = self.client.post(f"/api/accounts/{self.account.id}/fetch")
        self.assertEqual(response.data["results"][0]["status"], "ok")

        posts = self._posts_by_media_id().values()
        carousels = [post for post in posts if post["mediaType"] == "CAROUSEL_ALBUM"]
        self.assertGreater(len(carousels), 0)
        for carousel in carousels:
            children = carousel["children"]
            self.assertEqual(len(children), 3)
            urls = [child["mediaUrl"] for child in children]
            self.assertEqual(sum(url.startswith("data:image/svg+xml,") for url in urls), 2)
            self.assertEqual(urls.count(""), 1)
        for post in posts:
            if post["mediaType"] != "CAROUSEL_ALBUM":
                self.assertEqual(post["children"], [])
