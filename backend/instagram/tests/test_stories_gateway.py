from datetime import UTC, datetime

import httpx
from django.test import SimpleTestCase

from instagram.gateway import (
    AccountNotFoundError,
    FakeGateway,
    FetchedStory,
    InstagramGatewayError,
    RateLimitedError,
)
from instagram.tests.test_gateway import SECRET_TOKEN, _gateway


def _stories_response(discovery: dict) -> httpx.Response:
    return httpx.Response(
        200, json={"business_discovery": {"username": "ramen_tokyo", **discovery}}
    )


class FetchStoriesTests(SimpleTestCase):
    # テストケース: 画像と、キャプション付きの動画のストーリーが返る
    # 期待値: 応答の値をそのまま値オブジェクトにし、リクエストに username と stories を含め、投稿（media）は含めない
    def test_parses_stories(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["fields"] = request.url.params["fields"]
            return _stories_response(
                {
                    "stories": {
                        "data": [
                            {
                                "id": "s2",
                                "caption": "本日のスープ🍜",
                                "permalink": "https://www.instagram.com/stories/ramen_tokyo/2",
                                "media_type": "VIDEO",
                                "media_url": "https://cdn.example/s2.mp4",
                                "thumbnail_url": "https://cdn.example/s2.jpg",
                                "timestamp": "2026-12-22T03:04:05+0000",
                            },
                            {
                                "id": "s1",
                                "permalink": "https://www.instagram.com/stories/ramen_tokyo/1",
                                "media_type": "IMAGE",
                                "media_url": "https://cdn.example/s1.jpg",
                                "timestamp": "2026-12-22T01:00:00+0000",
                            },
                        ]
                    }
                }
            )

        stories = _gateway(handler).fetch_stories("ramen_tokyo")

        self.assertIn("business_discovery.username(ramen_tokyo)", captured["fields"])
        self.assertIn("stories", captured["fields"])
        self.assertNotIn("media.limit", captured["fields"])
        self.assertEqual(
            stories,
            (
                FetchedStory(
                    media_id="s2",
                    caption="本日のスープ🍜",
                    permalink="https://www.instagram.com/stories/ramen_tokyo/2",
                    media_type="VIDEO",
                    media_url="https://cdn.example/s2.mp4",
                    thumbnail_url="https://cdn.example/s2.jpg",
                    posted_at=datetime(2026, 12, 22, 3, 4, 5, tzinfo=UTC),
                ),
                FetchedStory(
                    media_id="s1",
                    caption="",
                    permalink="https://www.instagram.com/stories/ramen_tokyo/1",
                    media_type="IMAGE",
                    media_url="https://cdn.example/s1.jpg",
                    thumbnail_url="",
                    posted_at=datetime(2026, 12, 22, 1, 0, tzinfo=UTC),
                ),
            ),
        )

    # テストケース: 画像・動画の URL が無いストーリー、id が無い要素、辞書でない要素が混ざる
    # 期待値: URL が無いものは空文字で読み取り、id が無いものと辞書でないものだけを捨てる
    def test_missing_values(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return _stories_response(
                {
                    "stories": {
                        "data": [
                            {
                                "id": "s1",
                                "media_type": "VIDEO",
                                "timestamp": "2026-12-22T01:00:00+0000",
                            },
                            {"media_type": "IMAGE"},
                            "broken",
                        ]
                    }
                }
            )

        [story] = _gateway(handler).fetch_stories("ramen_tokyo")

        self.assertEqual(story.media_id, "s1")
        self.assertEqual((story.caption, story.media_url, story.thumbnail_url), ("", "", ""))

    # テストケース: 公開中のストーリーが無く、応答に stories の項目が無い
    # 期待値: エラーにせず 0 件にする
    def test_no_stories_key_means_zero(self):
        stories = _gateway(lambda request: _stories_response({})).fetch_stories("ramen_tokyo")
        self.assertEqual(stories, ())

    # テストケース: business_discovery が無い、stories の形が違う、JSON でない応答
    # 期待値: 0 件とは区別し、例外にする（0 件にすると、手元の公開中のストーリーを消してしまうため）
    def test_malformed_response_is_an_error(self):
        for response in (
            httpx.Response(200, json={"id": "17840000000000000"}),
            _stories_response({"stories": ["s1"]}),
            _stories_response({"stories": {"data": {"id": "s1"}}}),
            httpx.Response(200, text="<html></html>"),
        ):
            with self.subTest(response.text), self.assertRaises(InstagramGatewayError):
                _gateway(lambda request, response=response: response).fetch_stories("ramen_tokyo")

    # テストケース: 見つからない、呼び出し上限、使えない項目、通信エラー
    # 期待値: 投稿と同じ例外になり、メッセージにトークンを含まない
    def test_errors_do_not_leak_token(self):
        def api_error(error: dict):
            return lambda request: httpx.Response(400, json={"error": error})

        def broken(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"failed for {request.url}", request=request)

        for handler, expected in (
            (api_error({"message": "x", "code": 110}), AccountNotFoundError),
            (api_error({"message": "limit", "code": 4}), RateLimitedError),
            (api_error({"message": "nonexisting field", "code": 100}), InstagramGatewayError),
            (broken, InstagramGatewayError),
        ):
            with self.subTest(expected), self.assertRaises(expected) as context:
                _gateway(handler).fetch_stories("ramen_tokyo")
            self.assertNotIn(SECRET_TOKEN, context.exception.message)
            self.assertIsNone(context.exception.__cause__)

    # テストケース: 投稿を取得する
    # 期待値: ストーリーが塞がれても投稿を取れるように、投稿の呼び出しに stories を含めない
    def test_posts_request_does_not_include_stories(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["fields"] = request.url.params["fields"]
            return _stories_response({})

        _gateway(handler).fetch_profile("ramen_tokyo", 5, include_children=True)
        self.assertNotIn("stories", captured["fields"])


class FakeStoriesTests(SimpleTestCase):
    # テストケース: デモモードで、いくつかのアカウントのストーリーを 2 回ずつ取る
    # 期待値: 複数件・0 件のアカウントと、開けないものがあり、id は毎回同じになる。画像は外部に頼らない
    def test_demo_stories_cover_each_case(self):
        gateway = FakeGateway()
        by_account = {name: gateway.fetch_stories(name) for name in ("a", "b", "c")}

        counts = sorted(len(stories) for stories in by_account.values())
        self.assertEqual(counts[0], 0)
        self.assertGreater(counts[-1], 1)
        stories = [story for items in by_account.values() for story in items]
        self.assertTrue(any(story.media_url == "" for story in stories))
        for story in stories:
            self.assertTrue(story.media_url == "" or story.media_url.startswith("data:image/"))
        for name, items in by_account.items():
            again = gateway.fetch_stories(name)
            self.assertEqual([s.media_id for s in items], [s.media_id for s in again])

    # テストケース: デモモードで、見つからないアカウントのストーリーを取る
    # 期待値: 投稿と同じ例外になる
    def test_demo_missing_account(self):
        with self.assertRaises(AccountNotFoundError):
            FakeGateway().fetch_stories("missing_one")
