from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from instagram.extraction import ExtractionFailedError, Place, Refused
from instagram.image_downloader import DownloadedImage, ImageDownloadError
from instagram.models import CaptionExtraction, Post, SavedPost, Tab, TrackedAccount


class _RecordingExtractor:
    """呼ばれた内容を記録し、キャプションごとに決めた結果を返すテスト用の抽出器。

    outcomes に書いていないキャプションには、キャプションをそのまま店名にした場所を 1 件返す。
    outcomes の値が例外なら、それを投げる（一時的な失敗の再現）。
    """

    model = "test-model"

    def __init__(self, outcomes: dict | None = None) -> None:
        self.outcomes = outcomes or {}
        self.calls: list[tuple[str, str]] = []

    def extract(self, caption: str, username: str):
        self.calls.append((caption, username))
        outcome = self.outcomes.get(caption)
        if isinstance(outcome, Exception):
            raise outcome
        if outcome is not None:
            return outcome
        return self.default_outcome(caption)

    def default_outcome(self, caption: str):
        return (Place(name=caption, area="恵比寿", category="ラーメン", confidence="high"),)


class _NoImageDownloader:
    """保存のときの画像のダウンロードを、通信せずにすべて失敗させる。"""

    def download(self, url: str) -> DownloadedImage:
        raise ImageDownloadError("not in test")


class ExtractionApiTestCase(APITestCase):
    """抽出の API テストの共通部分。抽出器は呼び出しを記録するものに差し替える。"""

    def setUp(self):
        self.extractor = _RecordingExtractor()
        extractor_patch = patch("instagram.views.build_extractor", return_value=self.extractor)
        extractor_patch.start()
        self.addCleanup(extractor_patch.stop)

        self.food = Tab.objects.get(name="ご飯")
        self.account = TrackedAccount.objects.create(username="ramen_tokyo")
        self.account.tabs.add(self.food)

    def _create_post(self, media_id: str, *, caption: str | None = None, day: int = 1) -> Post:
        return Post.objects.create(
            account=self.account,
            media_id=media_id,
            caption=f"caption {media_id}" if caption is None else caption,
            permalink=f"https://www.instagram.com/p/{media_id}/",
            media_type="IMAGE",
            posted_at=datetime(2026, 11, day, tzinfo=UTC),
        )

    def _save(self, post: Post, tab: Tab | None = None) -> dict:
        """投稿を保存する。画像のダウンロードは通信せずに失敗させる。"""
        with patch("instagram.views.build_image_downloader", return_value=_NoImageDownloader()):
            response = self.client.post(
                "/api/saved", {"postId": post.id, "tabId": (tab or self.food).id}, format="json"
            )
        self.assertEqual(response.status_code, 201)
        return response.data

    def _run(self) -> dict:
        response = self.client.post("/api/extractions/run")
        self.assertEqual(response.status_code, 200)
        return response.data

    def _extractions(self) -> dict[str, dict]:
        response = self.client.get("/api/posts", {"limit": 200})
        self.assertEqual(response.status_code, 200)
        return {post["mediaId"]: post["extraction"] for post in response.data["posts"]}


class RunExtractionsTests(ExtractionApiTestCase):
    # テストケース: 未抽出の投稿が 12 件ある状態で、抽出の API を 2 回呼ぶ
    # 期待値: 1 回目は新しい順に 10 件を抽出して { extracted: 10, remaining: 2 }、
    #         2 回目は残りの 2 件を抽出して { extracted: 2, remaining: 0 } を返す
    def test_extracts_newest_first_in_batches(self):
        for day in range(1, 13):
            self._create_post(f"m{day}", day=day)

        self.assertEqual(self._run(), {"extracted": 10, "remaining": 2})
        self.assertEqual(
            [caption for caption, _ in self.extractor.calls],
            [f"caption m{day}" for day in range(12, 2, -1)],
        )

        self.assertEqual(self._run(), {"extracted": 2, "remaining": 0})
        self.assertEqual(
            [caption for caption, _ in self.extractor.calls[10:]], ["caption m2", "caption m1"]
        )

    # テストケース: 場所あり・場所 0 件・refusal になる投稿を抽出してから、もう一度 API を呼ぶ
    # 期待値: 1 回目は 3 件とも抽出を終えて { extracted: 3, remaining: 0 }（refusal も数える）。
    #         2 回目は抽出器が呼ばれず { extracted: 0, remaining: 0 }
    def test_finished_posts_are_never_sent_again(self):
        self._create_post("m1", caption="場所あり", day=3)
        self._create_post("m2", caption="レシピ", day=2)
        self._create_post("m3", caption="拒否される", day=1)
        self.extractor.outcomes = {"レシピ": (), "拒否される": Refused()}

        self.assertEqual(self._run(), {"extracted": 3, "remaining": 0})
        self.assertEqual(self._run(), {"extracted": 0, "remaining": 0})
        self.assertEqual(
            [caption for caption, _ in self.extractor.calls], ["場所あり", "レシピ", "拒否される"]
        )

    # テストケース: 1 回目は抽出器が一時的な失敗（タイムアウト）になり、2 回目は成功する
    # 期待値: 1 回目は { extracted: 0, remaining: 1 } で理由をログに出し、
    #         2 回目に同じ投稿が再び抽出器に渡されて { extracted: 1, remaining: 0 } になる
    def test_temporary_failure_returns_to_pending(self):
        self._create_post("m1", caption="濃厚煮干し")
        self.extractor.outcomes = {"濃厚煮干し": ExtractionFailedError("タイムアウトしました。")}

        with self.assertLogs("instagram.caption_extractions", level="WARNING") as logs:
            self.assertEqual(self._run(), {"extracted": 0, "remaining": 1})
        self.assertIn("タイムアウトしました。", logs.output[0])

        self.extractor.outcomes = {}
        self.assertEqual(self._run(), {"extracted": 1, "remaining": 0})
        self.assertEqual(
            self.extractor.calls,
            [("濃厚煮干し", "ramen_tokyo"), ("濃厚煮干し", "ramen_tokyo")],
        )

    # テストケース: キャプションが空（空白だけ）の投稿を抽出する
    # 期待値: 抽出器は呼ばれず、抽出を終えた 1 件として数えられ、場所 0 件の成功になる
    def test_empty_caption_skips_extractor(self):
        self._create_post("m1", caption="  \n ")

        self.assertEqual(self._run(), {"extracted": 1, "remaining": 0})
        self.assertEqual(self.extractor.calls, [])
        self.assertEqual(self._extractions(), {"m1": {"status": "ok", "places": []}})


class ClaimTests(ExtractionApiTestCase):
    """LLM を呼ぶ前の確保（二重実行の防止）と、止まった抽出の拾い直し。"""

    def _claim_by_another_request(self, media_id: str, *, minutes_ago: int) -> None:
        # 別のリクエストが処理中（または途中で止まった）状態を作る。
        CaptionExtraction.objects.create(
            media_id=media_id,
            status=CaptionExtraction.Status.EXTRACTING,
            model="test-model",
            prompt_version=1,
            claimed_at=timezone.now() - timedelta(minutes=minutes_ago),
        )

    # テストケース: 別のリクエストが 9 分前に確保した投稿と、15 分前に確保したまま止まった投稿がある
    # 期待値: 9 分前の投稿は飛ばして pending のまま（残りにも数えない）、
    #         15 分前の投稿は拾い直して抽出し、{ extracted: 1, remaining: 0 } を返す
    def test_skips_claimed_and_reclaims_stale(self):
        self._create_post("busy", caption="処理中", day=2)
        self._create_post("stale", caption="止まった", day=1)
        self._claim_by_another_request("busy", minutes_ago=9)
        self._claim_by_another_request("stale", minutes_ago=15)

        self.assertEqual(self._run(), {"extracted": 1, "remaining": 0})
        self.assertEqual([caption for caption, _ in self.extractor.calls], ["止まった"])
        extractions = self._extractions()
        self.assertEqual(extractions["busy"], {"status": "pending", "places": []})
        self.assertEqual(extractions["stale"]["status"], "ok")

    # テストケース: 抽出の途中で、別のリクエストが同じ投稿を先に確保していた（一意制約にかかる）
    # 期待値: その投稿は抽出器に渡されず、ほかの投稿の抽出は続く
    def test_skips_post_claimed_during_the_run(self):
        self._create_post("m2", caption="先に確保される", day=2)
        self._create_post("m1", caption="ふつう", day=1)
        claim = self._claim_by_another_request

        class ClaimingFirstExtractor(_RecordingExtractor):
            def extract(self, caption: str, username: str):
                if not self.calls:
                    # 1 件目を処理している間に、別のリクエストが m1 を確保する。
                    claim("m1", minutes_ago=0)
                return super().extract(caption, username)

        self.extractor = ClaimingFirstExtractor()
        with patch("instagram.views.build_extractor", return_value=self.extractor):
            self.assertEqual(self._run(), {"extracted": 1, "remaining": 0})
        self.assertEqual([caption for caption, _ in self.extractor.calls], ["先に確保される"])


class ExtractionTargetTests(ExtractionApiTestCase):
    """抽出の対象（アカウントの削除・登録し直し、元の投稿が消えた保存）と、抽出器に渡す内容。"""

    # テストケース: 抽出したあとにアカウントを削除し、登録し直して同じ投稿を取得する
    # 期待値: 抽出器は二度と呼ばれず、取得し直した投稿に前の抽出結果が付く
    def test_reregistered_account_is_not_extracted_again(self):
        self._create_post("m1", caption="濃厚煮干し")
        self.assertEqual(self._run(), {"extracted": 1, "remaining": 0})

        self.assertEqual(self.client.delete(f"/api/accounts/{self.account.id}").status_code, 204)
        self.account = TrackedAccount.objects.create(username="ramen_tokyo")
        self.account.tabs.add(self.food)
        self._create_post("m1", caption="濃厚煮干し（キャプションを編集）")

        self.assertEqual(self._run(), {"extracted": 0, "remaining": 0})
        self.assertEqual(len(self.extractor.calls), 1)
        self.assertEqual(self._extractions()["m1"]["places"][0]["name"], "濃厚煮干し")

    # テストケース: メモを書いて保存した投稿の、元の投稿（アカウントごと）が消えてから抽出する
    # 期待値: スナップショットのキャプションとユーザー名だけが抽出器に渡り（メモ・タブ名は渡らない）、
    #         保存一覧の投稿に抽出結果が付く
    def test_orphan_saved_post_uses_snapshot(self):
        post = self._create_post("m1", caption="神田の老舗居酒屋")
        downloader = patch(
            "instagram.views.build_image_downloader", return_value=_NoImageDownloader()
        )
        with downloader:
            saved = self.client.post(
                "/api/saved", {"postId": post.id, "tabId": self.food.id}, format="json"
            ).data
        self.client.patch(f"/api/saved/{saved['id']}", {"memo": "金曜に行く"}, format="json")
        self.assertEqual(self.client.delete(f"/api/accounts/{self.account.id}").status_code, 204)

        self.assertEqual(self._run(), {"extracted": 1, "remaining": 0})
        self.assertEqual(self.extractor.calls, [("神田の老舗居酒屋", "ramen_tokyo")])
        listed = self.client.get("/api/saved", {"status": "want"}).data
        self.assertEqual(
            listed[0]["post"]["extraction"],
            {
                "status": "ok",
                "places": [
                    {
                        "name": "神田の老舗居酒屋",
                        "area": "恵比寿",
                        "category": "ラーメン",
                        "confidence": "high",
                    }
                ],
            },
        )

    # テストケース: 投稿 2 件の間の日時に、元の投稿が消えた保存が 1 件ある
    # 期待値: 投稿と保存を合わせて、投稿日時の新しい順に抽出器へ渡る
    def test_mixes_posts_and_orphan_saved_posts_newest_first(self):
        self._create_post("new", caption="新しい投稿", day=3)
        SavedPost.objects.create(
            media_id="orphan",
            username="gone_account",
            caption="消えた投稿",
            posted_at=datetime(2026, 11, 2, tzinfo=UTC),
        )
        self._create_post("old", caption="古い投稿", day=1)

        self.assertEqual(self._run(), {"extracted": 3, "remaining": 0})
        self.assertEqual(
            self.extractor.calls,
            [
                ("新しい投稿", "ramen_tokyo"),
                ("消えた投稿", "gone_account"),
                ("古い投稿", "ramen_tokyo"),
            ],
        )


class ExtractionInListsTests(ExtractionApiTestCase):
    """投稿一覧と保存一覧の各投稿に付く extraction。"""

    # テストケース: 場所 2 件・場所 0 件・refusal・未抽出の投稿を投稿一覧で読み込む
    # 期待値: それぞれ ok（場所はキャプションに出てくる順、分からない項目は null）、ok（空）、
    #         refused（空）、pending（空）になる
    def test_post_list_shows_each_status(self):
        self._create_post("two", caption="ハシゴ酒", day=4)
        self._create_post("none", caption="レシピ", day=3)
        self._create_post("refused", caption="拒否", day=2)
        self.extractor.outcomes = {
            "ハシゴ酒": (
                Place(name="大衆酒場A", area="三軒茶屋", category="居酒屋", confidence="high"),
                Place(name="立ち飲みB", area=None, category=None, confidence="low"),
            ),
            "レシピ": (),
            "拒否": Refused(),
        }
        self._run()
        self._create_post("pending", caption="まだ", day=1)

        self.assertEqual(
            self._extractions(),
            {
                "two": {
                    "status": "ok",
                    "places": [
                        {
                            "name": "大衆酒場A",
                            "area": "三軒茶屋",
                            "category": "居酒屋",
                            "confidence": "high",
                        },
                        {"name": "立ち飲みB", "area": None, "category": None, "confidence": "low"},
                    ],
                },
                "none": {"status": "ok", "places": []},
                "refused": {"status": "refused", "places": []},
                "pending": {"status": "pending", "places": []},
            },
        )

    # テストケース: 投稿を保存し、抽出してからメモを更新する
    # 期待値: 保存した直後の応答は pending、メモの更新と保存一覧の応答は ok の extraction を持つ
    def test_saved_responses_include_extraction(self):
        post = self._create_post("m1", caption="濃厚煮干し")
        created = self._save(post)
        self.assertEqual(created["post"]["extraction"], {"status": "pending", "places": []})

        self._run()
        updated = self.client.patch(
            f"/api/saved/{created['id']}", {"memo": "金曜"}, format="json"
        ).data
        listed = self.client.get("/api/saved").data
        for item in (updated, listed[0]):
            self.assertEqual(item["post"]["extraction"]["status"], "ok")
            self.assertEqual(item["post"]["extraction"]["places"][0]["name"], "濃厚煮干し")

    def _count_list_queries(self, path: str, posts: int) -> int:
        SavedPost.objects.all().delete()
        Post.objects.all().delete()
        CaptionExtraction.objects.all().delete()
        for day in range(1, posts + 1):
            post = self._create_post(f"m{day}", day=day)
            self._save(post)
        self._run()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return len(queries)

    # テストケース: 場所のある投稿が 1 件のときと 3 件のときで、一覧の読み込みのクエリ数を比べる
    # 期待値: 投稿一覧も保存一覧も、件数が増えてもクエリ数が変わらない（N+1 にならない）
    def test_lists_do_not_query_per_post(self):
        for path in ("/api/posts", "/api/saved"):
            with self.subTest(path=path):
                self.assertEqual(
                    self._count_list_queries(path, 1), self._count_list_queries(path, 3)
                )


class DemoModeTests(APITestCase):
    """API キーがないとき（デモモード）は、抽出器を差し替えなくてもダミーの場所が付く。"""

    # テストケース: 抽出器を差し替えずに、ハッシュタグ付きの投稿を抽出する
    # 期待値: ダミーの場所が 2 件付く（ユーザー名から作った店は明記、最初のタグの店は推測）
    def test_fake_extractor_returns_dummy_places(self):
        account = TrackedAccount.objects.create(username="machi_chuka")
        account.tabs.add(Tab.objects.get(name="ご飯"))
        Post.objects.create(
            account=account,
            media_id="m1",
            caption="西荻窪の町中華。#町中華 #餃子",
            posted_at=datetime(2026, 11, 1, tzinfo=UTC),
        )

        response = self.client.post("/api/extractions/run")
        self.assertEqual(response.data, {"extracted": 1, "remaining": 0})
        posts = self.client.get("/api/posts").data["posts"]
        self.assertEqual(
            posts[0]["extraction"],
            {
                "status": "ok",
                "places": [
                    {
                        "name": "machi_chuka のデモ店",
                        "area": "デモエリア",
                        "category": "デモ",
                        "confidence": "high",
                    },
                    {"name": "町中華", "area": None, "category": None, "confidence": "low"},
                ],
            },
        )
