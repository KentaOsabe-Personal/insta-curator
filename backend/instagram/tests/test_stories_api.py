from dataclasses import replace
from datetime import datetime, timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from instagram.gateway import (
    FetchedMedia,
    FetchedProfile,
    FetchedStory,
    InstagramGatewayError,
    RateLimitedError,
)
from instagram.models import Tab, TrackedAccount
from instagram.tests.test_video_api import _FakeStreamer


def _story(media_id: str, posted_at: datetime, **fields) -> FetchedStory:
    return replace(
        FetchedStory(
            media_id=media_id,
            caption="",
            permalink=f"https://www.instagram.com/stories/x/{media_id}",
            media_type="IMAGE",
            media_url=f"https://cdn.example/{media_id}.jpg",
            thumbnail_url="",
            posted_at=posted_at,
        ),
        **fields,
    )


class _StubGateway:
    """ユーザー名ごとに、用意したストーリーか例外を返す。ストーリーを取ったユーザー名を記録する。"""

    mode = "graph"

    def __init__(self) -> None:
        self.stories: dict[str, list[FetchedStory] | InstagramGatewayError] = {}
        self.requested: list[str] = []

    def fetch_stories(self, username: str) -> tuple[FetchedStory, ...]:
        self.requested.append(username)
        result = self.stories.get(username, [])
        if isinstance(result, InstagramGatewayError):
            raise result
        return tuple(result)

    def fetch_profile(self, username, media_limit, *, include_children) -> FetchedProfile:
        media = FetchedMedia(f"post_{username}", "投稿", "", "IMAGE", "", "", timezone.now())
        return FetchedProfile(username, "", "", None, None, (media,))


@override_settings(IG_MIN_FETCH_INTERVAL_MINUTES=30)
class StoriesApiTestCase(APITestCase):
    def setUp(self):
        # 時計を止め、_later で進めたときだけ動かす。
        self.now = timezone.now().replace(microsecond=0)
        clock_patch = self._later()
        clock_patch.start()
        self.addCleanup(clock_patch.stop)
        self.food = Tab.objects.get(name="ご飯")
        self.date = Tab.objects.create(name="デート", position=1)
        self.ramen = self._account("ramen", self.food)
        self.bistro = self._account("bistro", self.date)
        self.gateway = _StubGateway()
        self.streamer = _FakeStreamer()
        for name, value in (
            ("build_gateway", self.gateway),
            ("build_video_streamer", self.streamer),
        ):
            view_patch = patch(f"instagram.views.{name}", return_value=value)
            view_patch.start()
            self.addCleanup(view_patch.stop)

    def _account(self, username: str, tab: Tab, **fields) -> TrackedAccount:
        account = TrackedAccount.objects.create(username=username, **fields)
        account.tabs.add(tab)
        return account

    def _ago(self, **delta) -> datetime:
        return self.now - timedelta(**delta)

    def _fetch(self, body: dict | None = None) -> dict[str, str]:
        """ストーリーを取得し、ユーザー名ごとの結果を返す。"""
        response = self.client.post("/api/stories/fetch", body or {}, format="json")
        self.assertEqual(response.status_code, 200)
        return {result["username"]: result["status"] for result in response.data["results"]}

    def _list(self, **params) -> dict[str, list[str]]:
        """ユーザー名ごとの、ストーリーの mediaId の並び。"""
        response = self.client.get("/api/stories", params)
        self.assertEqual(response.status_code, 200)
        return {
            account["username"]: [story["mediaId"] for story in account["stories"]]
            for account in response.data
        }

    def _video_path(self, media_id: str) -> str:
        """一覧に出ている動画のストーリーの、中継 API のパス。"""
        for account in self.client.get("/api/stories").data:
            for story in account["stories"]:
                if story["mediaId"] == media_id:
                    return story["videoUrl"]
        raise AssertionError(f"{media_id} が一覧にありません。")

    def _later(self, **delta):
        """時計を、テストを始めた時刻からこれだけ進める。"""
        return patch("django.utils.timezone.now", return_value=self.now + timedelta(**delta))


class StoryListTests(StoriesApiTestCase):
    # テストケース: 画像と動画のストーリーを取得して、一覧を見る
    # 期待値: アカウントごとにまとまり、古い順に並ぶ。動画だけに中継 API のパスが入り、0 件のアカウントは含まない
    def test_fetch_then_list(self):
        self.ramen.profile_picture_url = "https://cdn.example/ramen.jpg"
        self.ramen.save()
        self.gateway.stories["ramen"] = [
            _story(
                "s2",
                self._ago(hours=1),
                caption="限定麺",
                media_type="VIDEO",
                media_url="https://cdn.example/s2.mp4",
                thumbnail_url="https://cdn.example/s2.jpg",
            ),
            _story("s1", self._ago(hours=5)),
        ]
        self.assertEqual(self._fetch(), {"bistro": "ok", "ramen": "ok"})

        response = self.client.get("/api/stories")
        [account] = response.data
        self.assertEqual(account["accountId"], self.ramen.id)
        self.assertEqual(account["username"], "ramen")
        self.assertEqual(account["profilePictureUrl"], "https://cdn.example/ramen.jpg")
        old, new = account["stories"]
        self.assertEqual((old["mediaId"], old["mediaType"], old["videoUrl"]), ("s1", "IMAGE", ""))
        self.assertEqual(old["mediaUrl"], "https://cdn.example/s1.jpg")
        self.assertEqual(datetime.fromisoformat(old["postedAt"]), self._ago(hours=5))
        self.assertEqual((new["mediaId"], new["caption"]), ("s2", "限定麺"))
        self.assertEqual(new["thumbnailUrl"], "https://cdn.example/s2.jpg")
        self.assertEqual(new["permalink"], "https://www.instagram.com/stories/x/s2")
        self.assertTrue(new["videoUrl"].startswith("/api/stories/"))

    # テストケース: タブとアカウントで絞り込む。数値でない値を渡す
    # 期待値: 当てはまるアカウントだけを返す。数値でなければ 400
    def test_filters(self):
        self.gateway.stories = {
            "ramen": [_story("r1", self._ago(hours=1))],
            "bistro": [_story("b1", self._ago(hours=1))],
        }
        self._fetch()
        self.assertEqual(self._list(), {"ramen": ["r1"], "bistro": ["b1"]})
        self.assertEqual(self._list(tab=self.food.id), {"ramen": ["r1"]})
        self.assertEqual(self._list(account=self.bistro.id), {"bistro": ["b1"]})
        self.assertEqual(self._list(tab=self.food.id, account=self.bistro.id), {})
        self.assertEqual(self.client.get("/api/stories?tab=x").status_code, 400)
        self.assertEqual(self.client.get("/api/stories?account=x").status_code, 400)

    # テストケース: 取得したあと、取得し直さないまま 24 時間が過ぎる
    # 期待値: 過ぎたストーリーだけが出なくなる
    def test_expired_stories_are_hidden_without_fetching(self):
        self.gateway.stories["ramen"] = [
            _story("old", self._ago(hours=23)),
            _story("new", self._ago(hours=1)),
        ]
        self._fetch()
        with self._later(minutes=59):
            self.assertEqual(self._list(), {"ramen": ["old", "new"]})
        with self._later(hours=1):
            self.assertEqual(self._list(), {"ramen": ["new"]})
        with self._later(hours=23):
            self.assertEqual(self._list(), {})

    # テストケース: 取得したあとでアカウントの取得を止める、アカウントを削除する
    # 期待値: どちらもストーリーが出なくなる
    def test_paused_and_deleted_accounts_are_hidden(self):
        self.gateway.stories = {
            "ramen": [_story("r1", self._ago(hours=1))],
            "bistro": [_story("b1", self._ago(hours=1))],
        }
        self._fetch()
        self.client.patch(f"/api/accounts/{self.ramen.id}", {"isActive": False}, format="json")
        self.assertEqual(self._list(), {"bistro": ["b1"]})
        self.client.delete(f"/api/accounts/{self.bistro.id}")
        self.assertEqual(self._list(), {})

    # テストケース: ストーリーを取得したあとの、投稿の一覧と検索
    # 期待値: ストーリーは出ない
    def test_stories_are_not_posts(self):
        self.gateway.stories["ramen"] = [_story("r1", self._ago(hours=1), caption="限定麺")]
        self._fetch()
        self.assertEqual(self.client.get("/api/posts").data["posts"], [])
        self.assertEqual(self.client.get("/api/posts?q=限定麺").data["posts"], [])


class StoryFetchTests(StoriesApiTestCase):
    # テストケース: タブ、アカウント、取得を止めたアカウントを指定して取得する。数値でない値を渡す
    # 期待値: 指定した範囲だけを取り、止めたアカウントは指定されても取らない。数値でなければ 400
    def test_scope(self):
        paused = self._account("paused", self.food, is_active=False)
        self.assertEqual(self._fetch({"tabId": self.food.id}), {"ramen": "ok"})
        self.assertEqual(self._fetch({"accountId": self.bistro.id}), {"bistro": "ok"})
        self.assertEqual(self._fetch({"accountId": paused.id}), {})
        self.assertEqual(self.gateway.requested, ["ramen", "bistro"])
        for body in ({"tabId": "1"}, {"accountId": "1"}, {"accountId": True}):
            response = self.client.post("/api/stories/fetch", body, format="json")
            self.assertEqual(response.status_code, 400)

    # テストケース: 取得した 29 分後と 30 分後に、もう一度取得する
    # 期待値: 30 分以内は API を呼ばずに飛ばし、30 分たったら取り直す
    def test_recently_fetched_accounts_are_skipped(self):
        self._fetch({"accountId": self.ramen.id})
        with self._later(minutes=29):
            self.assertEqual(self._fetch({"accountId": self.ramen.id}), {"ramen": "skipped"})
        self.assertEqual(self.gateway.requested, ["ramen"])
        with self._later(minutes=30):
            self.assertEqual(self._fetch({"accountId": self.ramen.id}), {"ramen": "ok"})

    # テストケース: ストーリーを取得したあとで、投稿を手動で取得する
    # 期待値: 投稿の取得はストーリーを取った時刻に影響せず、次のストーリーの取得は飛ばす
    def test_post_fetch_keeps_the_interval(self):
        self._fetch()
        self.client.post("/api/fetch", {"force": True}, format="json")
        self.assertEqual(self._fetch(), {"bistro": "skipped", "ramen": "skipped"})

    # テストケース: 投稿の取得の途中で、別の呼び出しがストーリーの取得を終える
    # 期待値: 投稿の取得が終わっても、ストーリーを取った時刻は巻き戻らない
    def test_overlapping_post_fetch_keeps_the_interval(self):
        fetch_profile = self.gateway.fetch_profile

        def fetch_stories_meanwhile(username, media_limit, *, include_children):
            self._fetch({"accountId": self.ramen.id})
            return fetch_profile(username, media_limit, include_children=include_children)

        with patch.object(self.gateway, "fetch_profile", fetch_stories_meanwhile):
            self.client.post(f"/api/accounts/{self.ramen.id}/fetch")
        self.assertEqual(self._fetch({"accountId": self.ramen.id}), {"ramen": "skipped"})

    # テストケース: 取得し直したら、1 件が応答から消え、1 件の URL が変わり、1 件が増えていた
    # 期待値: 応答の内容に入れ替わる。残ったストーリーの動画は、見ている途中でも前と同じパスで再生できる
    def test_refetch_replaces_stories(self):
        video = _story("kept", self._ago(hours=2), media_type="VIDEO", media_url="https://c/1.mp4")
        self.gateway.stories["ramen"] = [_story("gone", self._ago(hours=3)), video]
        self._fetch()
        path = self._video_path("kept")

        self.gateway.stories["ramen"] = [
            replace(video, media_url="https://c/2.mp4"),
            _story("added", self._ago(minutes=1)),
        ]
        with self._later(minutes=30):
            self._fetch()
            self.assertEqual(self._list(), {"ramen": ["kept", "added"]})
            self.assertEqual(self._video_path("kept"), path)
        self.streamer.videos = {"https://c/2.mp4": b"new"}
        response = self.client.get(path)
        self.assertEqual(b"".join(response.streaming_content), b"new")

    # テストケース: 取得し直したら 0 件になっていた
    # 期待値: 成功として扱い、一覧から消える
    def test_refetch_with_no_stories(self):
        self.gateway.stories["ramen"] = [_story("r1", self._ago(hours=1))]
        self._fetch()
        self.gateway.stories["ramen"] = []
        with self._later(minutes=30):
            self.assertEqual(self._fetch()["ramen"], "ok")
            self.assertEqual(self._list(), {})

    # テストケース: 1 件目のアカウントだけ失敗する
    # 期待値: 残りは取得でき、失敗したアカウントは前のストーリーが残り、30 分を待たずに取り直せる。
    #         ログに URL とトークンを書かない
    def test_failure_keeps_previous_stories(self):
        self.gateway.stories["bistro"] = [_story("b1", self._ago(hours=1))]
        self._fetch({"accountId": self.bistro.id})
        self.gateway.stories = {
            "bistro": InstagramGatewayError("Instagram API に接続できませんでした。"),
            "ramen": [_story("r1", self._ago(hours=1))],
        }
        with self._later(minutes=30):
            with self.assertLogs("instagram", "WARNING") as logs:
                self.assertEqual(self._fetch(), {"bistro": "error", "ramen": "ok"})
            self.assertEqual(self._list(), {"bistro": ["b1"], "ramen": ["r1"]})
            self.assertIn("bistro", logs.output[0])
            self.gateway.stories["bistro"] = [_story("b2", self._ago(minutes=5))]
            self.assertEqual(self._fetch(), {"bistro": "ok", "ramen": "skipped"})
            self.assertEqual(self._list(), {"bistro": ["b2"], "ramen": ["r1"]})

    # テストケース: 1 件目のアカウントで、呼び出し回数の上限に達する
    # 期待値: 残りのアカウントは API を呼ばずにやめる
    def test_rate_limit_stops_fetching(self):
        self.gateway.stories["bistro"] = RateLimitedError("上限に達しました。")
        with self.assertLogs("instagram", "WARNING"):
            self.assertEqual(self._fetch(), {"bistro": "error"})
        self.assertEqual(self.gateway.requested, ["bistro"])

    # テストケース: ストーリーの取得が失敗したあとの、投稿の取得、投稿の一覧、アカウントの一覧
    # 期待値: 投稿はいつもどおり取得でき、アカウントのエラーと取得した時刻はストーリーの失敗で変わらない
    def test_failure_does_not_affect_posts(self):
        self.client.post("/api/fetch", {"force": True}, format="json")
        accounts = self.client.get("/api/accounts").data
        posts = self.client.get("/api/posts").data
        self.assertEqual(len(posts["posts"]), 2)
        self.gateway.stories = {
            "bistro": InstagramGatewayError("使えない項目です。"),
            "ramen": InstagramGatewayError("使えない項目です。"),
        }
        with self.assertLogs("instagram", "WARNING"):
            self._fetch()
        self.assertEqual(self.client.get("/api/accounts").data, accounts)
        self.assertEqual(self.client.get("/api/posts").data, posts)
        again = self.client.post("/api/fetch", {"force": True}, format="json")
        self.assertEqual([result["status"] for result in again.data["results"]], ["ok", "ok"])


class StoryVideoTests(StoriesApiTestCase):
    def setUp(self):
        super().setUp()
        self.gateway.stories["ramen"] = [
            _story("image", self._ago(hours=3)),
            _story("no_url", self._ago(hours=2), media_type="VIDEO", media_url=""),
            _story("video", self._ago(hours=1), media_type="VIDEO", media_url="https://c/v.mp4"),
        ]
        self._fetch()

    # テストケース: 動画のストーリーを Range 付きで取る
    # 期待値: DB にある URL と Range で中継し、投稿の動画と同じヘッダーを返す
    def test_streams_video(self):
        self.streamer.videos = {"https://c/v.mp4": b"story"}
        response = self.client.get(self._video_path("video"), headers={"Range": "bytes=0-"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(b"".join(response.streaming_content), b"story")
        self.assertEqual(response["Content-Type"], "video/mp4")
        self.assertEqual(response["Content-Range"], "bytes 0-4/1000")
        self.assertIn("sandbox", response["Content-Security-Policy"])
        self.assertEqual(self.streamer.requested, [("https://c/v.mp4", "bytes=0-")])

    # テストケース: 画像、URL の無い動画、存在しないストーリー
    # 期待値: videoUrl は空文字で、直接呼んでも中継せずに 404
    def test_not_found(self):
        stories = {
            story["mediaId"]: story for story in self.client.get("/api/stories").data[0]["stories"]
        }
        self.assertEqual(stories["image"]["videoUrl"], "")
        self.assertEqual(stories["no_url"]["videoUrl"], "")
        for story_id in (stories["image"]["id"], stories["no_url"]["id"], 999999):
            response = self.client.get(f"/api/stories/{story_id}/video")
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.streamer.requested, [])

    # テストケース: CDN から動画を取れない
    # 期待値: 502 と { detail }
    def test_upstream_error(self):
        response = self.client.get(self._video_path("video"))
        self.assertEqual(response.status_code, 502)
        self.assertIn("detail", response.json())
