from datetime import UTC, datetime

import httpx
from django.test import SimpleTestCase

from instagram.gateway import (
    AccountNotFoundError,
    FakeGateway,
    FetchedChild,
    GraphApiGateway,
    InstagramGatewayError,
    RateLimitedError,
    TokenStatus,
)

SECRET_TOKEN = "secret-token-value"


def _gateway(handler) -> GraphApiGateway:
    return GraphApiGateway(
        ig_user_id="17840000000000000",
        access_token=SECRET_TOKEN,
        api_version="v24.0",
        base_url="https://graph.facebook.com",
        timeout_seconds=1.0,
        transport=httpx.MockTransport(handler),
    )


class GraphApiGatewayTests(SimpleTestCase):
    # テストケース: Business Discovery の正常応答を受け取る
    # 期待値: プロフィールと投稿を値オブジェクトへ変換し、リクエストに username と件数を含める
    def test_parses_business_discovery_response(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = request.url
            return httpx.Response(
                200,
                json={
                    "business_discovery": {
                        "username": "ramen_tokyo",
                        "name": "東京ラーメン日記",
                        "followers_count": 12345,
                        "media_count": 2,
                        "media": {
                            "data": [
                                {
                                    "id": "180001",
                                    "caption": "濃厚煮干し🍜",
                                    "permalink": "https://www.instagram.com/p/abc/",
                                    "media_type": "IMAGE",
                                    "media_url": "https://cdn.example/1.jpg",
                                    "timestamp": "2026-11-10T03:04:05+0000",
                                },
                                {"id": "180002", "media_type": "VIDEO"},
                            ]
                        },
                    },
                    "id": "17840000000000000",
                },
            )

        profile = _gateway(handler).fetch_profile("ramen_tokyo", 5, include_children=False)

        fields = captured["url"].params["fields"]
        self.assertIn("business_discovery.username(ramen_tokyo)", fields)
        self.assertIn("media.limit(5)", fields)
        self.assertNotIn("children", fields)
        self.assertEqual(captured["url"].path, "/v24.0/17840000000000000")
        self.assertEqual(profile.display_name, "東京ラーメン日記")
        self.assertEqual(profile.followers_count, 12345)
        self.assertEqual(len(profile.media), 2)
        self.assertEqual(profile.media[0].posted_at, datetime(2026, 11, 10, 3, 4, 5, tzinfo=UTC))
        self.assertEqual(profile.media[1].caption, "")
        self.assertEqual(profile.media[1].media_url, "")

    # テストケース: 個人アカウント等で「ユーザーが見つからない」エラーが返る
    # 期待値: AccountNotFoundError に変換する
    def test_translates_not_found_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={
                    "error": {"message": "Invalid user id", "code": 110, "error_subcode": 2207013}
                },
            )

        with self.assertRaises(AccountNotFoundError) as context:
            _gateway(handler).fetch_profile("someone", 5, include_children=True)
        self.assertIn("@someone", context.exception.message)

    # テストケース: 呼び出し上限エラー（code 4）が返る
    # 期待値: RateLimitedError に変換する
    def test_translates_rate_limit_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, json={"error": {"message": "limit", "code": 4}})

        with self.assertRaises(RateLimitedError):
            _gateway(handler).fetch_profile("someone", 5, include_children=True)

    # テストケース: 通信エラーが発生する
    # 期待値: アクセストークンを含まない汎用メッセージの例外になる
    def test_network_error_does_not_leak_token(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"failed for {request.url}", request=request)

        with self.assertRaises(InstagramGatewayError) as context:
            _gateway(handler).fetch_profile("someone", 5, include_children=True)
        self.assertNotIn(SECRET_TOKEN, context.exception.message)
        self.assertIsNone(context.exception.__cause__)


def _discovery_response(media: list[dict]) -> httpx.Response:
    return httpx.Response(
        200,
        json={"business_discovery": {"username": "ramen_tokyo", "media": {"data": media}}},
    )


class CarouselChildrenTests(SimpleTestCase):
    # テストケース: 子メディアを取る指定で取得する
    # 期待値: リクエストの fields に media{...} の中にネストした children{...} が入る
    def test_requests_children_only_when_included(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["fields"] = request.url.params["fields"]
            return _discovery_response([])

        _gateway(handler).fetch_profile("ramen_tokyo", 5, include_children=True)

        self.assertIn(
            "media.limit(5){id,caption,permalink,media_type,media_url,thumbnail_url,timestamp,"
            "children{id,media_type,media_url,thumbnail_url}}",
            captured["fields"],
        )

    # テストケース: 画像・動画・未知の種類の子メディアを持つカルーセルと、子のない投稿を受け取る
    # 期待値: 子メディアを応答の順にパースし、画像の子の thumbnail_url は空文字、
    #         未知の media_type はそのまま持ち、子のない投稿の子メディアは空になる
    def test_parses_children_in_order(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return _discovery_response(
                [
                    {
                        "id": "180001",
                        "media_type": "CAROUSEL_ALBUM",
                        "media_url": "https://cdn.example/cover.jpg",
                        "children": {
                            "data": [
                                {
                                    "id": "c1",
                                    "media_type": "IMAGE",
                                    "media_url": "https://cdn.example/c1.jpg",
                                },
                                {
                                    "id": "c2",
                                    "media_type": "VIDEO",
                                    "media_url": "https://cdn.example/c2.mp4",
                                    "thumbnail_url": "https://cdn.example/c2.jpg",
                                },
                                {"id": "c3", "media_type": "NEW_KIND"},
                            ]
                        },
                    },
                    {"id": "180002", "media_type": "IMAGE"},
                ]
            )

        profile = _gateway(handler).fetch_profile("ramen_tokyo", 5, include_children=True)

        carousel, single = profile.media
        self.assertEqual(
            carousel.children,
            (
                FetchedChild(
                    media_id="c1",
                    media_type="IMAGE",
                    media_url="https://cdn.example/c1.jpg",
                    thumbnail_url="",
                ),
                FetchedChild(
                    media_id="c2",
                    media_type="VIDEO",
                    media_url="https://cdn.example/c2.mp4",
                    thumbnail_url="https://cdn.example/c2.jpg",
                ),
                FetchedChild(media_id="c3", media_type="NEW_KIND", media_url="", thumbnail_url=""),
            ),
        )
        self.assertEqual(single.children, ())

    # テストケース: id のない子メディアや、辞書でない子メディアを含む応答
    # 期待値: その子メディアだけを捨て、ほかの子メディアは残す
    def test_drops_children_without_id(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return _discovery_response(
                [
                    {
                        "id": "180001",
                        "media_type": "CAROUSEL_ALBUM",
                        "children": {
                            "data": [
                                {"media_type": "IMAGE", "media_url": "https://cdn.example/x.jpg"},
                                "broken",
                                {"id": "c2", "media_type": "IMAGE"},
                            ]
                        },
                    }
                ]
            )

        profile = _gateway(handler).fetch_profile("ramen_tokyo", 5, include_children=True)

        self.assertEqual([child.media_id for child in profile.media[0].children], ["c2"])

    # テストケース: children が辞書でない、または data が配列でない応答
    # 期待値: 親の投稿はいつもどおり取得し、子メディアは空になる
    def test_malformed_children_are_treated_as_empty(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return _discovery_response(
                [
                    {"id": "a", "media_type": "CAROUSEL_ALBUM", "children": ["c1"]},
                    {"id": "b", "media_type": "CAROUSEL_ALBUM", "children": {"data": {"id": "c"}}},
                    {"id": "c", "media_type": "CAROUSEL_ALBUM", "children": None},
                ]
            )

        profile = _gateway(handler).fetch_profile("ramen_tokyo", 5, include_children=True)

        self.assertEqual([media.media_id for media in profile.media], ["a", "b", "c"])
        self.assertEqual([media.children for media in profile.media], [(), (), ()])


class TokenStatusTests(SimpleTestCase):
    # テストケース: debug_token が有効期限つきの有効なトークンを返す
    # 期待値: debug_token にトークンを渡し、有効・期限日時を値オブジェクトで返す
    def test_parses_debug_token_response(self):
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = request.url
            return httpx.Response(200, json={"data": {"is_valid": True, "expires_at": 1798761600}})

        token = _gateway(handler).fetch_token_status()

        self.assertEqual(captured["url"].path, "/v24.0/debug_token")
        self.assertEqual(captured["url"].params["input_token"], SECRET_TOKEN)
        self.assertEqual(
            token, TokenStatus(is_valid=True, expires_at=datetime(2027, 1, 1, tzinfo=UTC))
        )

    # テストケース: debug_token が expires_at=0（無期限）を返す
    # 期待値: 期限なし（None）として扱う
    def test_zero_expiry_means_no_expiry(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"data": {"is_valid": True, "expires_at": 0}})

        self.assertEqual(
            _gateway(handler).fetch_token_status(), TokenStatus(is_valid=True, expires_at=None)
        )

    # テストケース: debug_token が is_valid=false を返す
    # 期待値: 無効なトークンとして返す
    def test_reports_invalid_token(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"data": {"is_valid": False, "expires_at": 1700000000}})

        self.assertFalse(_gateway(handler).fetch_token_status().is_valid)

    # テストケース: 期限切れトークンで debug_token 自体がトークンエラー（code 190）になる
    # 期待値: 例外ではなく、無効なトークンとして返す
    def test_token_error_means_invalid_token(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, json={"error": {"message": "expired", "code": 190}})

        self.assertEqual(
            _gateway(handler).fetch_token_status(), TokenStatus(is_valid=False, expires_at=None)
        )

    # テストケース: debug_token が呼び出し上限エラーや通信エラーになる
    # 期待値: アクセストークンを含まない InstagramGatewayError になる
    def test_other_errors_raise_without_token(self):
        def limited(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, json={"error": {"message": "limit", "code": 4}})

        def broken(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"failed for {request.url}", request=request)

        with self.assertRaises(RateLimitedError):
            _gateway(limited).fetch_token_status()
        with self.assertRaises(InstagramGatewayError) as context:
            _gateway(broken).fetch_token_status()
        self.assertNotIn(SECRET_TOKEN, context.exception.message)

    # テストケース: デモモードでトークンの状態を確認する
    # 期待値: トークンを使わないので None を返す
    def test_fake_gateway_has_no_token(self):
        self.assertIsNone(FakeGateway().fetch_token_status())
