import json

import httpx2
from django.conf import settings
from django.test import SimpleTestCase, override_settings

from instagram.caption_extractions import BATCH_SIZE, STALE_AFTER
from instagram.extraction import (
    ClaudeExtractor,
    ExtractionFailedError,
    FakeExtractor,
    Place,
    Refused,
    build_extractor,
)

SECRET_KEY = "sk-ant-secret-key-value"


# anthropic の SDK は httpx2 の上で動くので、Instagram の gateway のテスト（httpx.MockTransport）と
# 同じ形で、httpx2.MockTransport を渡して外部 API を差し替える。
def _extractor(handler) -> ClaudeExtractor:
    return ClaudeExtractor(
        api_key=SECRET_KEY,
        model="claude-haiku-5-5",
        timeout_seconds=1.0,
        max_retries=0,
        transport=httpx2.MockTransport(handler),
    )


def _message(content: list[dict], *, stop_reason: str = "end_turn") -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "msg_01",
            "type": "message",
            "role": "assistant",
            "model": "claude-haiku-5-5",
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1234, "output_tokens": 56},
        },
    )


def _places_message(places: list[dict]) -> httpx2.Response:
    return _message(
        [
            # Haiku 5.5 は思考が既定で有効なので、応答の先頭に思考のブロックが付く。
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": json.dumps({"places": places}, ensure_ascii=False)},
        ]
    )


class ClaudeExtractorTests(SimpleTestCase):
    # テストケース: 場所を 2 件含む正常な応答を受け取る
    # 期待値: 応答に出てくる順の場所の一覧になり、分からない項目は None になる
    def test_returns_places_in_order(self):
        def handler(request: httpx2.Request) -> httpx2.Response:
            return _places_message(
                [
                    {
                        "name": "煮干し亭",
                        "area": "恵比寿",
                        "category": "ラーメン",
                        "confidence": "high",
                    },
                    {"name": None, "area": "中目黒", "category": None, "confidence": "low"},
                ]
            )

        outcome = _extractor(handler).extract("濃厚煮干し🍜 #中目黒", "ramen_tokyo")

        self.assertEqual(
            outcome,
            (
                Place(name="煮干し亭", area="恵比寿", category="ラーメン", confidence="high"),
                Place(name=None, area="中目黒", category=None, confidence="low"),
            ),
        )

    # テストケース: 抽出のリクエストを送る
    # 期待値: モデルは claude-haiku-5-5、effort は low、応答は JSON スキーマで縛られ、
    #         送る利用者のデータはキャプションとユーザー名だけ（ADR 0001）
    def test_request_contains_only_caption_and_username(self):
        captured: dict = {}

        def handler(request: httpx2.Request) -> httpx2.Response:
            captured["body"] = json.loads(request.content)
            return _places_message([])

        _extractor(handler).extract("濃厚煮干し🍜 恵比寿駅徒歩5分", "ramen_tokyo")

        body = captured["body"]
        self.assertEqual(body["model"], "claude-haiku-5-5")
        self.assertEqual(body["output_config"]["effort"], "low")
        self.assertEqual(body["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(len(body["messages"]), 1)
        user_message = body["messages"][0]
        self.assertEqual(user_message["role"], "user")
        self.assertEqual(
            user_message["content"],
            "ユーザー名：@ramen_tokyo\n\nキャプション：\n<caption>\n濃厚煮干し🍜 恵比寿駅徒歩5分\n</caption>",
        )
        self.assertEqual(
            set(body) - {"model", "max_tokens", "system", "messages", "output_config"}, set()
        )

    # テストケース: モデルが出力の前に応答を拒否する（refusal、内容は空）
    # 期待値: Refused を返す
    def test_refusal_without_output_is_refused(self):
        def handler(request: httpx2.Request) -> httpx2.Response:
            return _message([], stop_reason="refusal")

        self.assertEqual(_extractor(handler).extract("キャプション", "someone"), Refused())

    # テストケース: モデルが出力の途中で応答を拒否する（refusal、JSON になっていない文が返る）
    # 期待値: 応答を解釈できない一時的な失敗ではなく、Refused を返す
    def test_refusal_with_partial_output_is_refused(self):
        def handler(request: httpx2.Request) -> httpx2.Response:
            return _message([{"type": "text", "text": '{"places": [{"na'}], stop_reason="refusal")

        self.assertEqual(_extractor(handler).extract("キャプション", "someone"), Refused())

    def _assert_fails_without_leaking(self, handler) -> None:
        with self.assertRaises(ExtractionFailedError) as context:
            _extractor(handler).extract("キャプション", "someone")
        self.assertNotIn(SECRET_KEY, str(context.exception))
        # SDK の例外（リクエストやヘッダーを持つ）を原因としてつなげない。
        self.assertIsNone(context.exception.__cause__)
        self.assertTrue(context.exception.__suppress_context__)

    # テストケース: API がエラーを返す（キーを含むメッセージの 401）
    # 期待値: キーや SDK の詳細を含まない ExtractionFailedError になる
    def test_api_error_does_not_leak_key(self):
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(
                401,
                json={
                    "type": "error",
                    "error": {"type": "authentication_error", "message": f"invalid {SECRET_KEY}"},
                },
            )

        self._assert_fails_without_leaking(handler)

    # テストケース: API が混雑している（529）
    # 期待値: ExtractionFailedError になる（未抽出に戻し、次の機会にやり直す）
    def test_overloaded_error_fails(self):
        def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(
                529, json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}}
            )

        self._assert_fails_without_leaking(handler)

    # テストケース: API の応答がタイムアウトする
    # 期待値: キーを含まない ExtractionFailedError になる
    def test_timeout_does_not_leak_key(self):
        def handler(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ReadTimeout(f"timed out {request.headers}", request=request)

        self._assert_fails_without_leaking(handler)

    # テストケース: 出力が max_tokens で途中で切れ、JSON が壊れている
    # 期待値: ExtractionFailedError になる（未抽出に戻し、次の機会にやり直す）
    def test_truncated_output_fails(self):
        def handler(request: httpx2.Request) -> httpx2.Response:
            return _message(
                [{"type": "text", "text": '{"places": [{"name": "煮干'}], stop_reason="max_tokens"
            )

        self._assert_fails_without_leaking(handler)

    # テストケース: 抽出の呼び出しが応答を返す（成功と refusal）
    # 期待値: モデル名と、使った入力・出力のトークン数をログに出す（費用の見張り）
    def test_logs_token_usage(self):
        responses = iter([_places_message([]), _message([], stop_reason="refusal")])

        def handler(request: httpx2.Request) -> httpx2.Response:
            return next(responses)

        extractor = _extractor(handler)
        with self.assertLogs("instagram.extraction", level="INFO") as logs:
            extractor.extract("キャプション", "someone")
            extractor.extract("キャプション", "someone")

        self.assertEqual(len(logs.records), 2)
        for record, stop_reason in zip(logs.records, ["end_turn", "refusal"], strict=True):
            message = record.getMessage()
            self.assertIn("claude-haiku-5-5", message)
            self.assertIn("1234", message)
            self.assertIn("56", message)
            self.assertIn(stop_reason, message)


class BuildExtractorTests(SimpleTestCase):
    # テストケース: ANTHROPIC_API_KEY が設定されている
    # 期待値: ClaudeExtractor を使い、抽出結果に記録するモデル名は claude-haiku-5-5
    @override_settings(ANTHROPIC_API_KEY=SECRET_KEY)
    def test_uses_claude_when_key_is_set(self):
        extractor = build_extractor()

        self.assertIsInstance(extractor, ClaudeExtractor)
        self.assertEqual(extractor.model, "claude-haiku-5-5")

    # テストケース: ANTHROPIC_API_KEY が空
    # 期待値: 外部に何も送らない FakeExtractor（デモモード）を使う
    @override_settings(ANTHROPIC_API_KEY="")
    def test_uses_fake_when_key_is_empty(self):
        self.assertIsInstance(build_extractor(), FakeExtractor)

    # テストケース: 1 回の抽出の API で、全件がタイムアウトする
    # 期待値: 抽出中の行が別のリクエストに拾い直される（STALE_AFTER）より前に終わる（二重に抽出しない）
    def test_worst_case_batch_finishes_before_claims_go_stale(self):
        attempts = settings.CAPTION_EXTRACTION_MAX_RETRIES + 1
        worst_seconds = settings.CAPTION_EXTRACTION_TIMEOUT_SECONDS * attempts * BATCH_SIZE

        self.assertLess(worst_seconds, STALE_AFTER.total_seconds())
