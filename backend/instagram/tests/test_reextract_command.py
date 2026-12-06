from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.utils import timezone

from instagram.extraction import ExtractionFailedError, Place, Refused
from instagram.models import CaptionExtraction, Post, TrackedAccount
from instagram.tests.test_extraction_api import ExtractionApiTestCase, _RecordingExtractor


class _ModelExtractor(_RecordingExtractor):
    """モデル名と返す場所の名前を決められる、テスト用の抽出器。"""

    def __init__(self, model: str, label: str) -> None:
        super().__init__()
        self.model = model
        self.label = label

    def default_outcome(self, caption: str):
        return (Place(name=f"{self.label}:{caption}", area=None, category=None, confidence="high"),)


class ReextractCommandTestCase(ExtractionApiTestCase):
    """やり直しの management command のテスト。抽出器は build_extractor を差し替えて渡す。"""

    def _extract_with(self, model: str, *media_ids: str) -> None:
        """投稿を作り、画面からの抽出（API）で、指定したモデルの結果にする。"""
        for media_id in media_ids:
            self._create_post(media_id, caption=media_id, day=int(media_id[1:]))
        extractor = _ModelExtractor(model, label=model)
        with patch("instagram.views.build_extractor", return_value=extractor):
            self.assertEqual(self._run()["remaining"], 0)

    def _reextract(self, extractor: _RecordingExtractor, *args: str) -> str:
        stdout = StringIO()
        with patch(
            "instagram.management.commands.reextract_captions.build_extractor",
            return_value=extractor,
        ):
            call_command("reextract_captions", *args, stdout=stdout)
        return stdout.getvalue()

    def _place_names(self) -> dict[str, list[str]]:
        return {
            media_id: [place["name"] for place in extraction["places"]]
            for media_id, extraction in self._extractions().items()
        }


class ReextractTargetTests(ReextractCommandTestCase):
    """やり直す対象の選び方（すべて・モデル・プロンプトのバージョン）。"""

    # テストケース: ダミー（fake）の結果が 2 件、別のモデルの結果が 1 件ある状態で、--model fake でやり直す
    # 期待値: ダミーの 2 件だけが新しい順に抽出器へ渡って作り直され、別のモデルの結果は変わらない。
    #         作り直した件数 2・失敗した件数 0 が表示される
    def test_model_reextracts_only_that_models_results(self):
        self._extract_with("fake", "m1", "m3")
        self._extract_with("other-model", "m2")
        claude = _ModelExtractor("claude-haiku-5-5", label="claude")

        output = self._reextract(claude, "--model", "fake")

        self.assertEqual([caption for caption, _ in claude.calls], ["m3", "m1"])
        self.assertEqual(
            self._place_names(),
            {"m3": ["claude:m3"], "m2": ["other-model:m2"], "m1": ["claude:m1"]},
        )
        self.assertIn("作り直した件数: 2", output)
        self.assertIn("失敗した件数: 0", output)

    # テストケース: 場所ありのモデル A の結果、refusal のモデル B の結果、場所 0 件の結果がある状態で、--all でやり直す
    # 期待値: 3 件とも抽出器に渡って作り直され、作り直した件数 3 が表示される
    def test_all_reextracts_every_result(self):
        self._extract_with("model-a", "m1")
        refusing = _ModelExtractor("model-b", label="model-b")
        self._create_post("m2", caption="m2", day=2)
        refusing.outcomes = {"m2": Refused()}
        with patch("instagram.views.build_extractor", return_value=refusing):
            self._run()
        empty = _ModelExtractor("model-a", label="model-a")
        self._create_post("m3", caption="m3", day=3)
        empty.outcomes = {"m3": ()}
        with patch("instagram.views.build_extractor", return_value=empty):
            self._run()
        claude = _ModelExtractor("claude-haiku-5-5", label="claude")

        output = self._reextract(claude, "--all")

        self.assertEqual([caption for caption, _ in claude.calls], ["m3", "m2", "m1"])
        self.assertEqual(
            self._place_names(), {"m3": ["claude:m3"], "m2": ["claude:m2"], "m1": ["claude:m1"]}
        )
        self.assertEqual(self._extractions()["m2"]["status"], "ok")
        self.assertIn("作り直した件数: 3", output)

    # テストケース: プロンプトのバージョン 1・2・3 で抽出した結果がある状態で、--prompt-version-below 3 でやり直す
    # 期待値: バージョン 1 と 2 の結果だけが作り直され、3 の結果は変わらない。
    #         作り直した結果は今のバージョンで記録され、もう一度同じ指定でやり直しても対象にならない
    def test_prompt_version_below_reextracts_only_older_results(self):
        for version, media_id in [(1, "m1"), (2, "m2"), (3, "m3")]:
            with patch("instagram.caption_extractions.PROMPT_VERSION", version):
                self._extract_with("model-a", media_id)
        claude = _ModelExtractor("claude-haiku-5-5", label="claude")

        with patch("instagram.caption_extractions.PROMPT_VERSION", 3):
            output = self._reextract(claude, "--prompt-version-below", "3")
            self.assertIn("作り直した件数: 2", output)
            self.assertEqual(
                self._place_names(),
                {"m3": ["model-a:m3"], "m2": ["claude:m2"], "m1": ["claude:m1"]},
            )

            output = self._reextract(claude, "--prompt-version-below", "3")
        self.assertIn("作り直した件数: 0", output)
        self.assertEqual([caption for caption, _ in claude.calls], ["m2", "m1"])

    # テストケース: 対象を指定せずに実行する／2 つの対象を同時に指定する
    # 期待値: どちらもエラーになり、抽出器は呼ばれず、結果は変わらない
    def test_requires_exactly_one_target(self):
        self._extract_with("fake", "m1")
        claude = _ModelExtractor("claude-haiku-5-5", label="claude")

        for args in [(), ("--all", "--model", "fake")]:
            with self.subTest(args=args), self.assertRaises(CommandError):
                self._reextract(claude, *args)
        self.assertEqual(claude.calls, [])
        self.assertEqual(self._place_names(), {"m1": ["fake:m1"]})


class ReextractOutcomeTests(ReextractCommandTestCase):
    """やり直しの結果（一時的な失敗、抽出中の行、元の投稿が消えた保存、元の投稿がない結果）。"""

    # テストケース: ダミーの結果 2 件を --model fake でやり直し、1 件が一時的な失敗（タイムアウト）になる
    # 期待値: 作り直した件数 1・失敗した件数 1 が表示され、失敗した投稿は未抽出（pending）に戻る。
    #         そのあと画面からの抽出（API）で、その投稿が再び抽出器に渡って抽出される
    def test_temporary_failure_returns_to_pending_for_the_screen(self):
        self._extract_with("fake", "m1", "m2")
        claude = _ModelExtractor("claude-haiku-5-5", label="claude")
        claude.outcomes = {"m2": ExtractionFailedError("タイムアウトしました。")}

        with self.assertLogs("instagram.caption_extractions", level="WARNING"):
            output = self._reextract(claude, "--model", "fake")

        self.assertIn("作り直した件数: 1", output)
        self.assertIn("失敗した件数: 1", output)
        self.assertEqual(self._extractions()["m2"], {"status": "pending", "places": []})

        screen = _ModelExtractor("claude-haiku-5-5", label="screen")
        with patch("instagram.views.build_extractor", return_value=screen):
            self.assertEqual(self._run(), {"extracted": 1, "remaining": 0})
        self.assertEqual([caption for caption, _ in screen.calls], ["m2"])
        self.assertEqual(self._place_names(), {"m2": ["screen:m2"], "m1": ["claude:m1"]})

    # テストケース: 画面からの抽出が処理中（抽出中の行がある）の投稿があるときに、--all でやり直す
    # 期待値: 抽出中の投稿は消されず、抽出器にも渡らない（二重に費用をかけない）
    def test_leaves_extracting_rows_alone(self):
        self._extract_with("fake", "m1")
        self._create_post("m2", caption="m2", day=2)
        CaptionExtraction.objects.create(
            media_id="m2",
            status=CaptionExtraction.Status.EXTRACTING,
            model="fake",
            prompt_version=1,
            claimed_at=timezone.now(),
        )
        claude = _ModelExtractor("claude-haiku-5-5", label="claude")

        output = self._reextract(claude, "--all")

        self.assertIn("作り直した件数: 1", output)
        self.assertEqual([caption for caption, _ in claude.calls], ["m1"])
        self.assertTrue(
            CaptionExtraction.objects.filter(
                media_id="m2", status=CaptionExtraction.Status.EXTRACTING
            ).exists()
        )

    # テストケース: 元の投稿が消えた保存の、ダミーの結果を --model fake でやり直す
    # 期待値: 保存のスナップショットのキャプションとユーザー名で抽出し直され、保存一覧に新しい結果が付く
    def test_orphan_saved_post_is_reextracted_from_snapshot(self):
        self._create_post("m1", caption="神田の老舗居酒屋")
        self._save(Post.objects.get(media_id="m1"))
        with patch("instagram.views.build_extractor", return_value=_ModelExtractor("fake", "fake")):
            self._run()
        self.assertEqual(self.client.delete(f"/api/accounts/{self.account.id}").status_code, 204)
        claude = _ModelExtractor("claude-haiku-5-5", label="claude")

        output = self._reextract(claude, "--model", "fake")

        self.assertIn("作り直した件数: 1", output)
        self.assertEqual(claude.calls, [("神田の老舗居酒屋", "ramen_tokyo")])
        listed = self.client.get("/api/saved", {"status": "want"}).data
        self.assertEqual(
            listed[0]["post"]["extraction"]["places"][0]["name"], "claude:神田の老舗居酒屋"
        )

    # テストケース: アカウントを削除して、元の投稿も保存もなくなった投稿のダミーの結果を --model fake でやり直し、
    #             そのあとアカウントを登録し直して同じ投稿を取得する
    # 期待値: 結果は消されるが抽出器には渡らず、消しただけの件数 1 が表示される。
    #         登録し直したあと、画面からの抽出でその投稿が抽出される
    def test_result_without_source_is_only_deleted(self):
        self._extract_with("fake", "m1")
        self.assertEqual(self.client.delete(f"/api/accounts/{self.account.id}").status_code, 204)
        claude = _ModelExtractor("claude-haiku-5-5", label="claude")

        output = self._reextract(claude, "--model", "fake")

        self.assertEqual(claude.calls, [])
        self.assertIn("作り直した件数: 0", output)
        self.assertIn("消しただけの件数: 1", output)

        self.account = TrackedAccount.objects.create(username="ramen_tokyo")
        self.account.tabs.add(self.food)
        self._create_post("m1", caption="m1")
        with patch("instagram.views.build_extractor", return_value=claude):
            self.assertEqual(self._run(), {"extracted": 1, "remaining": 0})
        self.assertEqual(self._place_names(), {"m1": ["claude:m1"]})

    # テストケース: やり直しで結果を消したあと、作り直す前に、画面からの抽出が同じ投稿を先に確保した
    # 期待値: その投稿は抽出器に渡されず（二重に費用をかけない）、画面が先に処理した件数 1 が表示される
    def test_skips_post_claimed_by_the_screen_during_the_run(self):
        self._extract_with("fake", "m1", "m2")

        class ScreenClaimsSecond(_ModelExtractor):
            def extract(self, caption: str, username: str):
                if not self.calls:
                    # 1 件目を処理している間に、画面からの抽出が m1 を確保する。
                    CaptionExtraction.objects.create(
                        media_id="m1",
                        status=CaptionExtraction.Status.EXTRACTING,
                        model="claude-haiku-5-5",
                        prompt_version=1,
                        claimed_at=timezone.now(),
                    )
                return super().extract(caption, username)

        claude = ScreenClaimsSecond("claude-haiku-5-5", label="claude")

        output = self._reextract(claude, "--model", "fake")

        self.assertEqual([caption for caption, _ in claude.calls], ["m2"])
        self.assertIn("作り直した件数: 1", output)
        self.assertIn("画面からの抽出が先に処理した件数: 1", output)
