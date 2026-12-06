import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APITestCase

from instagram.gateway import FetchedMedia, FetchedProfile
from instagram.image_downloader import DownloadedImage, ImageDownloadError
from instagram.models import Post, Tab, TrackedAccount


class _FakeDownloader:
    """用意した URL の画像だけを返し、それ以外は失敗にするテスト用のダウンロードの部品。

    受け取った URL を記録する。
    """

    def __init__(self, images: dict[str, DownloadedImage] | None = None) -> None:
        self.images = images or {}
        self.requested: list[str] = []

    def download(self, url: str) -> DownloadedImage:
        self.requested.append(url)
        if url not in self.images:
            raise ImageDownloadError("forbidden")
        return self.images[url]


class SavedApiTestCase(APITestCase):
    """保存の API テストの共通部分。

    画像の保存先はテストごとに一時ディレクトリにし、ダウンロードの部品は通信しないものに差し替える。
    """

    def setUp(self):
        self.images_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.images_dir, ignore_errors=True)
        settings_override = override_settings(SAVED_IMAGES_DIR=self.images_dir)
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.downloader = _FakeDownloader()
        downloader_patch = patch(
            "instagram.views.build_image_downloader", return_value=self.downloader
        )
        downloader_patch.start()
        self.addCleanup(downloader_patch.stop)

        self.food = Tab.objects.get(name="ご飯")
        self.account = TrackedAccount.objects.create(username="ramen_tokyo")
        self.account.tabs.add(self.food)
        self.post = self._create_post("m1", caption="濃厚煮干し #ラーメン", day=1)

    def _create_post(self, media_id: str, *, caption: str = "", day: int = 1, **fields) -> Post:
        return Post.objects.create(
            account=fields.pop("account", self.account),
            media_id=media_id,
            caption=caption,
            permalink=f"https://www.instagram.com/p/{media_id}/",
            media_type=fields.pop("media_type", "IMAGE"),
            posted_at=datetime(2026, 12, day, tzinfo=UTC),
            **fields,
        )

    def _save(self, post: Post, tab: Tab | None = None):
        return self.client.post(
            "/api/saved", {"postId": post.id, "tabId": (tab or self.food).id}, format="json"
        )

    def _list(self, **params) -> list[dict]:
        response = self.client.get("/api/saved", params)
        self.assertEqual(response.status_code, 200)
        return response.data

    def _feed_saved_marks(self) -> dict[str, dict | None]:
        response = self.client.get("/api/posts")
        self.assertEqual(response.status_code, 200)
        return {post["mediaId"]: post["saved"] for post in response.data["posts"]}


class SaveAndUnsaveTests(SavedApiTestCase):
    # テストケース: 投稿を保存し、一覧と投稿一覧で確かめてから解除する
    # 期待値: 保存は 201 で「気になる」・メモ空になり、保存一覧に出る。投稿一覧の saved は
    #         保存前 null → 保存後 { id, hasMemo: false } → 解除（204）後 null に戻る
    def test_save_list_and_unsave(self):
        self.assertEqual(self._feed_saved_marks(), {"m1": None})

        response = self._save(self.post)
        self.assertEqual(response.status_code, 201)
        saved = response.data
        self.assertEqual(saved["postId"], self.post.id)
        self.assertEqual(saved["tabId"], self.food.id)
        self.assertEqual(saved["status"], "want")
        self.assertEqual(saved["memo"], "")
        self.assertEqual(saved["post"]["username"], "ramen_tokyo")
        self.assertEqual(saved["post"]["caption"], "濃厚煮干し #ラーメン")
        self.assertEqual(saved["post"]["permalink"], "https://www.instagram.com/p/m1/")
        self.assertEqual(saved["post"]["mediaId"], "m1")
        self.assertEqual(saved["post"]["mediaType"], "IMAGE")
        self.assertEqual(saved["post"]["children"], [])

        self.assertEqual([item["id"] for item in self._list()], [saved["id"]])
        self.assertEqual(self._feed_saved_marks(), {"m1": {"id": saved["id"], "hasMemo": False}})

        deleted = self.client.delete(f"/api/saved/{saved['id']}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self._list(), [])
        self.assertEqual(self._feed_saved_marks(), {"m1": None})
        self.assertEqual(self.client.delete(f"/api/saved/{saved['id']}").status_code, 404)

    # テストケース: 保存済みの投稿をもう一度保存する。存在しない投稿・タブ、指定なしで保存する
    # 期待値: どれも 400 で、保存は 1 件のまま増えない
    def test_save_rejects_duplicates_and_unknown_targets(self):
        self.assertEqual(self._save(self.post).status_code, 201)

        duplicate = self._save(self.post)
        self.assertEqual(duplicate.status_code, 400)
        unknown_post = self.client.post(
            "/api/saved", {"postId": 9999, "tabId": self.food.id}, format="json"
        )
        self.assertEqual(unknown_post.status_code, 400)
        other = self._create_post("m2", day=2)
        unknown_tab = self.client.post(
            "/api/saved", {"postId": other.id, "tabId": 9999}, format="json"
        )
        self.assertEqual(unknown_tab.status_code, 400)
        self.assertEqual(self.client.post("/api/saved", {}, format="json").status_code, 400)

        self.assertEqual(len(self._list()), 1)


class MemoAndStatusTests(SavedApiTestCase):
    # テストケース: メモを書き、状態を「済み」にしてから「気になる」に戻す
    # 期待値: どれも 200 で更新後の保存を返し、投稿一覧の hasMemo がメモの有無に合わせて変わる
    def test_update_memo_and_status(self):
        saved_id = self._save(self.post).data["id"]

        memo = self.client.patch(f"/api/saved/{saved_id}", {"memo": "金曜に行く"}, format="json")
        self.assertEqual(memo.status_code, 200)
        self.assertEqual(memo.data["memo"], "金曜に行く")
        self.assertEqual(memo.data["status"], "want")
        self.assertEqual(self._feed_saved_marks(), {"m1": {"id": saved_id, "hasMemo": True}})

        done = self.client.patch(f"/api/saved/{saved_id}", {"status": "done"}, format="json")
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.data["status"], "done")
        self.assertEqual(done.data["memo"], "金曜に行く")

        back = self.client.patch(
            f"/api/saved/{saved_id}", {"status": "want", "memo": ""}, format="json"
        )
        self.assertEqual(back.data["status"], "want")
        self.assertEqual(back.data["memo"], "")
        self.assertEqual(self._feed_saved_marks(), {"m1": {"id": saved_id, "hasMemo": False}})

    # テストケース: 201 文字のメモ、不正な状態で更新する。存在しない保存を更新する
    # 期待値: 400（存在しない保存は 404）で、保存は変わらない
    def test_update_rejects_invalid_values(self):
        saved_id = self._save(self.post).data["id"]

        too_long = self.client.patch(f"/api/saved/{saved_id}", {"memo": "あ" * 201}, format="json")
        self.assertEqual(too_long.status_code, 400)
        bad_status = self.client.patch(
            f"/api/saved/{saved_id}", {"status": "visited"}, format="json"
        )
        self.assertEqual(bad_status.status_code, 400)
        missing = self.client.patch("/api/saved/9999", {"memo": "x"}, format="json")
        self.assertEqual(missing.status_code, 404)

        [saved] = self._list()
        self.assertEqual((saved["memo"], saved["status"]), ("", "want"))
        self.assertEqual(
            self.client.patch(
                f"/api/saved/{saved_id}", {"memo": "あ" * 200}, format="json"
            ).status_code,
            200,
        )


class SavedListTests(SavedApiTestCase):
    def setUp(self):
        super().setUp()
        self.clothes = Tab.objects.create(name="服", position=1)
        # 投稿日時の順ではなく、保存した順に並ぶことを確かめるため、古い投稿をあとで保存する。
        self.new_post = self._create_post("m2", day=5)
        self.ids = {
            "food_want": self._save(self.new_post).data["id"],
            "clothes_done": self._save(self._create_post("m3", day=4), self.clothes).data["id"],
            "food_done": self._save(self.post).data["id"],
        }
        for key in ("clothes_done", "food_done"):
            self.client.patch(f"/api/saved/{self.ids[key]}", {"status": "done"}, format="json")

    def _ids(self, **params) -> list[int]:
        return [item["id"] for item in self._list(**params)]

    # テストケース: 絞り込みなし、タブ、状態、タブと状態の両方で一覧を取る
    # 期待値: 保存した順（新しい順）に並び、条件に合う保存だけが返る
    def test_lists_in_saved_order_with_filters(self):
        ids = self.ids
        self.assertEqual(self._ids(), [ids["food_done"], ids["clothes_done"], ids["food_want"]])
        self.assertEqual(self._ids(tab=self.food.id), [ids["food_done"], ids["food_want"]])
        self.assertEqual(self._ids(status="want"), [ids["food_want"]])
        self.assertEqual(self._ids(status="done"), [ids["food_done"], ids["clothes_done"]])
        self.assertEqual(self._ids(tab=self.clothes.id, status="done"), [ids["clothes_done"]])
        self.assertEqual(self._ids(tab=self.clothes.id, status="want"), [])

    # テストケース: id が数値でない保存を更新・解除し、その画像を取る
    # 期待値: どれも { detail } の 400
    def test_rejects_non_numeric_ids(self):
        for response in (
            self.client.patch("/api/saved/abc", {"memo": "x"}, format="json"),
            self.client.delete("/api/saved/abc"),
            self.client.get("/api/saved/abc/images/cover"),
        ):
            self.assertEqual(response.status_code, 400)
            self.assertIn("detail", response.json())

    # テストケース: tab が数値でない、status が want / done 以外
    # 期待値: どちらも { detail } の 400
    def test_rejects_invalid_filters(self):
        for params in ({"tab": "abc"}, {"status": "visited"}):
            response = self.client.get("/api/saved", params)
            self.assertEqual(response.status_code, 400)
            self.assertIn("detail", response.data)


class _SingleMediaGateway:
    """保存済みの投稿と同じ media_id の投稿を 1 件だけ返す、取得のテスト用の gateway。"""

    mode = "graph"

    def fetch_profile(
        self, username: str, media_limit: int, *, include_children: bool
    ) -> FetchedProfile:
        return FetchedProfile(
            username=username,
            display_name="",
            profile_picture_url="",
            followers_count=None,
            media_count=1,
            media=(
                FetchedMedia(
                    media_id="m1",
                    caption="取得し直したキャプション",
                    permalink="https://www.instagram.com/p/m1/",
                    media_type="IMAGE",
                    media_url="https://cdn.example/m1-new.jpg",
                    thumbnail_url="",
                    posted_at=datetime(2026, 12, 1, tzinfo=UTC),
                ),
            ),
        )

    def fetch_token_status(self) -> None:
        return None


class OutlivesAccountTests(SavedApiTestCase):
    def setUp(self):
        super().setUp()
        self.post.children = [
            {"media_id": "c1", "media_type": "IMAGE", "media_url": "", "thumbnail_url": ""},
            {"media_id": "c2", "media_type": "VIDEO", "media_url": "", "thumbnail_url": ""},
        ]
        self.post.media_type = "CAROUSEL_ALBUM"
        self.post.save()
        self.saved_id = self._save(self.post).data["id"]
        self.client.patch(f"/api/saved/{self.saved_id}", {"memo": "行きたい"}, format="json")

    def _assert_shown_from_snapshot(self):
        [saved] = self._list()
        self.assertEqual(saved["id"], self.saved_id)
        self.assertIsNone(saved["postId"])
        self.assertEqual(saved["memo"], "行きたい")
        post = saved["post"]
        self.assertEqual(post["username"], "ramen_tokyo")
        self.assertEqual(post["caption"], "濃厚煮干し #ラーメン")
        self.assertEqual(post["permalink"], "https://www.instagram.com/p/m1/")
        self.assertEqual(post["mediaType"], "CAROUSEL_ALBUM")
        self.assertEqual(post["postedAt"], "2026-12-01T09:00:00+09:00")
        self.assertEqual(
            [(child["mediaId"], child["mediaType"]) for child in post["children"]],
            [("c1", "IMAGE"), ("c2", "VIDEO")],
        )

    # テストケース: 保存した投稿のアカウントを削除する
    # 期待値: 保存は残り、postId が null になって、スナップショットで表示される
    def test_survives_account_delete(self):
        self.assertEqual(self.client.delete(f"/api/accounts/{self.account.id}").status_code, 204)
        self._assert_shown_from_snapshot()

    # テストケース: 保存した投稿のアカウントを、属している唯一のタブから外す
    # 期待値: アカウントと投稿は消えるが、保存は残ってスナップショットで表示される
    def test_survives_removal_from_last_tab(self):
        response = self.client.delete(f"/api/tabs/{self.food.id}/accounts/{self.account.id}")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(TrackedAccount.objects.exists())
        self._assert_shown_from_snapshot()

    # テストケース: アカウントを削除したあと、登録し直して同じ投稿を取得する
    # 期待値: 保存が取得し直した投稿に結び付き直り、文字の情報は取得し直した投稿の値になる。
    #         投稿一覧でもその投稿が保存済み（メモあり）になる
    def test_relinks_when_post_is_fetched_again(self):
        self.client.delete(f"/api/accounts/{self.account.id}")
        created = self.client.post(
            "/api/accounts", {"username": "ramen_tokyo", "tabId": self.food.id}, format="json"
        )
        with patch("instagram.views.build_gateway", return_value=_SingleMediaGateway()):
            fetched = self.client.post(f"/api/accounts/{created.data['id']}/fetch")
        self.assertEqual(fetched.data["results"][0]["status"], "ok")

        new_post = Post.objects.get(media_id="m1")
        [saved] = self._list()
        self.assertEqual(saved["postId"], new_post.id)
        self.assertEqual(saved["post"]["caption"], "取得し直したキャプション")
        self.assertEqual(self._feed_saved_marks(), {"m1": {"id": self.saved_id, "hasMemo": True}})

    # テストケース: 停止中のアカウントの投稿を保存する
    # 期待値: 投稿一覧には出ないが、保存一覧には出る
    def test_inactive_account_saves_are_listed(self):
        self.client.patch(f"/api/accounts/{self.account.id}", {"isActive": False}, format="json")
        self.assertEqual(self._feed_saved_marks(), {})
        [saved] = self._list()
        self.assertEqual(saved["postId"], self.post.id)

    # テストケース: 保存したときのタブを削除する
    # 期待値: 保存は残り、tabId が null になって、絞り込みなしの一覧にだけ出る
    def test_survives_tab_delete(self):
        clothes = Tab.objects.create(name="服", position=1)
        other = self._create_post("m2", day=2)
        other_id = self._save(other, clothes).data["id"]

        self.assertEqual(self.client.delete(f"/api/tabs/{clothes.id}").status_code, 204)
        listed = {item["id"]: item for item in self._list()}
        self.assertIsNone(listed[other_id]["tabId"])
        self.assertEqual(listed[other_id]["postId"], other.id)
        self.assertEqual([item["id"] for item in self._list(tab=self.food.id)], [self.saved_id])


_JPEG = DownloadedImage(content=b"jpeg-cover", content_type="image/jpeg")
_PNG = DownloadedImage(content=b"png-child", content_type="image/png")
_THUMB = DownloadedImage(content=b"jpeg-thumb", content_type="image/jpeg")


class SavedImageTests(SavedApiTestCase):
    def setUp(self):
        super().setUp()
        self.carousel = self._create_post(
            "carousel",
            day=3,
            media_type="CAROUSEL_ALBUM",
            media_url="https://cdn.example/cover.jpg",
            children=[
                {
                    "media_id": "c1",
                    "media_type": "IMAGE",
                    "media_url": "https://cdn.example/c1.png",
                    "thumbnail_url": "",
                },
                {
                    "media_id": "c2",
                    "media_type": "VIDEO",
                    "media_url": "https://cdn.example/c2.mp4",
                    "thumbnail_url": "https://cdn.example/c2_thumb.jpg",
                },
                {"media_id": "c3", "media_type": "IMAGE", "media_url": "", "thumbnail_url": ""},
            ],
        )

    def _image(self, url: str):
        response = self.client.get(url)
        return response.status_code, response.content, response.get("Content-Type")

    # テストケース: 1 枚目と、画像・動画・URL なしの子メディアを持つカルーセルを保存する
    # 期待値: 1 枚目と子メディア（動画はサムネイル、URL なしは除く）を順にダウンロードし、
    #         画像 API で同じ中身と Content-Type が返る。動画の本体はダウンロードせず、
    #         mediaUrl には元の投稿の動画の URL が入る
    def test_downloads_cover_and_children(self):
        self.downloader.images = {
            "https://cdn.example/cover.jpg": _JPEG,
            "https://cdn.example/c1.png": _PNG,
            "https://cdn.example/c2_thumb.jpg": _THUMB,
        }
        response = self._save(self.carousel)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            self.downloader.requested,
            [
                "https://cdn.example/cover.jpg",
                "https://cdn.example/c1.png",
                "https://cdn.example/c2_thumb.jpg",
            ],
        )

        post = response.data["post"]
        base = f"/api/saved/{response.data['id']}/images"
        self.assertEqual((post["mediaUrl"], post["thumbnailUrl"]), (f"{base}/cover", ""))
        self.assertEqual(
            [(child["mediaUrl"], child["thumbnailUrl"]) for child in post["children"]],
            [
                (f"{base}/child-0", ""),
                ("https://cdn.example/c2.mp4", f"{base}/child-1"),
                ("", ""),
            ],
        )
        self.assertEqual(self._image(f"{base}/cover"), (200, b"jpeg-cover", "image/jpeg"))
        self.assertEqual(self._image(f"{base}/child-0"), (200, b"png-child", "image/png"))
        self.assertEqual(self._image(f"{base}/child-1"), (200, b"jpeg-thumb", "image/jpeg"))
        self.assertEqual(self._image(f"{base}/child-2")[0], 404)
        self.assertEqual(self._image(f"{base}/..%2F..%2Fsecret")[0], 404)

    # テストケース: 一部の画像のダウンロードに失敗する（期限切れなど）。そのあとアカウントを削除する
    # 期待値: 保存は 201。失敗した画像は元の投稿の URL になり、元の投稿が消えると空文字になる。
    #         ダウンロードできた画像は、元の投稿が消えても見られる
    def test_failed_images_fall_back_to_live_url(self):
        self.downloader.images = {"https://cdn.example/c1.png": _PNG}
        response = self._save(self.carousel)
        self.assertEqual(response.status_code, 201)
        base = f"/api/saved/{response.data['id']}/images"

        post = response.data["post"]
        self.assertEqual(post["mediaUrl"], "https://cdn.example/cover.jpg")
        self.assertEqual(
            [(child["mediaUrl"], child["thumbnailUrl"]) for child in post["children"]],
            [
                (f"{base}/child-0", ""),
                ("https://cdn.example/c2.mp4", "https://cdn.example/c2_thumb.jpg"),
                ("", ""),
            ],
        )

        self.client.delete(f"/api/accounts/{self.account.id}")
        [saved] = self._list()
        self.assertEqual((saved["post"]["mediaUrl"], saved["post"]["thumbnailUrl"]), ("", ""))
        self.assertEqual(
            [(child["mediaUrl"], child["thumbnailUrl"]) for child in saved["post"]["children"]],
            [(f"{base}/child-0", ""), ("", ""), ("", "")],
        )
        self.assertEqual(self._image(f"{base}/child-0"), (200, b"png-child", "image/png"))

    # テストケース: 動画の投稿を保存する。そのあとアカウントを削除する
    # 期待値: サムネイルだけをダウンロードし、thumbnailUrl に画像 API の URL、mediaUrl に
    #         元の投稿の動画の URL が入る。元の投稿が消えると mediaUrl だけ空文字になる
    def test_downloads_video_thumbnail(self):
        video = self._create_post(
            "video",
            day=4,
            media_type="VIDEO",
            media_url="https://cdn.example/v.mp4",
            thumbnail_url="https://cdn.example/v_thumb.jpg",
        )
        self.downloader.images = {"https://cdn.example/v_thumb.jpg": _THUMB}
        response = self._save(video)
        self.assertEqual(self.downloader.requested, ["https://cdn.example/v_thumb.jpg"])
        post = response.data["post"]
        thumbnail = f"/api/saved/{response.data['id']}/images/cover"
        self.assertEqual(
            (post["mediaUrl"], post["thumbnailUrl"]), ("https://cdn.example/v.mp4", thumbnail)
        )

        self.client.delete(f"/api/accounts/{self.account.id}")
        [saved] = self._list()
        self.assertEqual(
            (saved["post"]["mediaUrl"], saved["post"]["thumbnailUrl"]), ("", thumbnail)
        )

    # テストケース: 画像をダウンロードした保存を解除する
    # 期待値: 画像 API が 404 を返し、画像のファイルも残らない
    def test_unsave_removes_images(self):
        self.downloader.images = {"https://cdn.example/cover.jpg": _JPEG}
        saved_id = self._save(self.carousel).data["id"]
        url = f"/api/saved/{saved_id}/images/cover"
        self.assertEqual(self._image(url)[0], 200)
        self.assertNotEqual(list(self.images_dir.iterdir()), [])

        self.assertEqual(self.client.delete(f"/api/saved/{saved_id}").status_code, 204)
        self.assertEqual(self._image(url)[0], 404)
        self.assertEqual(list(self.images_dir.iterdir()), [])
