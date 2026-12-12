from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APITestCase

from instagram.gateway import FakeGateway, InstagramGatewayError, TokenStatus
from instagram.models import Post, Tab, TrackedAccount


class AccountApiTests(APITestCase):
    def setUp(self):
        # マイグレーションで作成される「ご飯」タブ
        self.food = Tab.objects.get(name="ご飯")

    # テストケース: プロフィール URL でアカウントをタブに登録する
    # 期待値: 201 で正規化済みユーザー名が保存され、同じタブへの二重登録は 400 になる
    def test_create_normalizes_and_rejects_duplicates(self):
        response = self.client.post(
            "/api/accounts",
            {
                "username": "https://www.instagram.com/Ramen_Tokyo/",
                "memo": "ラーメン",
                "tabId": self.food.id,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["username"], "ramen_tokyo")
        self.assertEqual(response.data["memo"], "ラーメン")
        self.assertTrue(response.data["isActive"])
        self.assertEqual(response.data["postCount"], 0)
        self.assertEqual(response.data["tabIds"], [self.food.id])

        duplicate = self.client.post(
            "/api/accounts", {"username": "@ramen_tokyo", "tabId": self.food.id}, format="json"
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("username", duplicate.data)

    # テストケース: 不正な文字を含むユーザー名、またはタブ未指定・存在しないタブで登録する
    # 期待値: 400 でエラーメッセージを返し、保存しない
    def test_create_rejects_invalid_input(self):
        invalid = self.client.post(
            "/api/accounts", {"username": "bad name!", "tabId": self.food.id}, format="json"
        )
        self.assertEqual(invalid.status_code, 400)
        no_tab = self.client.post("/api/accounts", {"username": "ramen"}, format="json")
        self.assertEqual(no_tab.status_code, 400)
        self.assertIn("tabId", no_tab.data)
        unknown_tab = self.client.post(
            "/api/accounts", {"username": "ramen", "tabId": 9999}, format="json"
        )
        self.assertEqual(unknown_tab.status_code, 400)
        self.assertFalse(TrackedAccount.objects.exists())

    # テストケース: 「ご飯」に登録済みのアカウントを「デート」タブにも登録し、タブで絞り込む
    # 期待値: 200 で同じアカウントに2つのタブが付き、タブ指定の一覧にはそのタブのアカウントだけが返る
    def test_create_existing_account_adds_to_another_tab(self):
        date = Tab.objects.create(name="デート", position=1)
        account = TrackedAccount.objects.create(username="bistro")
        account.tabs.add(self.food)
        TrackedAccount.objects.create(username="ramen").tabs.add(self.food)
        Post.objects.create(account=account, media_id="m1", posted_at=timezone.now())

        response = self.client.post(
            "/api/accounts",
            {"username": "@bistro", "memo": "記念日", "tabId": date.id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], account.id)
        self.assertEqual(response.data["tabIds"], sorted([self.food.id, date.id]))
        self.assertEqual(response.data["memo"], "記念日")
        self.assertEqual(response.data["postCount"], 1)
        self.assertEqual(TrackedAccount.objects.count(), 2)

        listed = self.client.get(f"/api/accounts?tab={date.id}")
        self.assertEqual([item["username"] for item in listed.data], ["bistro"])
        self.assertEqual(listed.data[0]["postCount"], 1)
        all_accounts = self.client.get("/api/accounts")
        self.assertEqual([item["username"] for item in all_accounts.data], ["bistro", "ramen"])
        invalid = self.client.get("/api/accounts?tab=abc")
        self.assertEqual(invalid.status_code, 400)

    # テストケース: 2つのタブに属するアカウントを片方のタブから外し、続けて残りのタブからも外す
    # 期待値: 1回目はタブの所属だけが外れ投稿は残り、2回目でアカウントと投稿が削除される
    def test_remove_from_tab_deletes_account_only_when_last_tab(self):
        date = Tab.objects.create(name="デート", position=1)
        account = TrackedAccount.objects.create(username="bistro")
        account.tabs.add(self.food, date)
        Post.objects.create(account=account, media_id="m1", posted_at=timezone.now())

        first = self.client.delete(f"/api/tabs/{date.id}/accounts/{account.id}")
        self.assertEqual(first.status_code, 204)
        account.refresh_from_db()
        self.assertEqual(list(account.tabs.all()), [self.food])
        self.assertTrue(Post.objects.exists())

        again = self.client.delete(f"/api/tabs/{date.id}/accounts/{account.id}")
        self.assertEqual(again.status_code, 404)

        last = self.client.delete(f"/api/tabs/{self.food.id}/accounts/{account.id}")
        self.assertEqual(last.status_code, 204)
        self.assertFalse(TrackedAccount.objects.exists())
        self.assertFalse(Post.objects.exists())

    # テストケース: メモと有効状態を PATCH し、その後 DELETE する
    # 期待値: 更新内容が返り、削除後は投稿も含めて消える
    def test_update_and_delete(self):
        account = TrackedAccount.objects.create(username="izakaya")
        Post.objects.create(account=account, media_id="m1", posted_at=timezone.now())

        response = self.client.patch(
            f"/api/accounts/{account.id}", {"memo": "居酒屋", "isActive": False}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["memo"], "居酒屋")
        self.assertFalse(response.data["isActive"])
        self.assertEqual(response.data["postCount"], 1)

        deleted = self.client.delete(f"/api/accounts/{account.id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(Post.objects.exists())


class FetchApiTests(APITestCase):
    # テストケース: fake モードで1アカウントを手動取得し、もう一度取得する
    # 期待値: 初回は新着として保存され、2回目は重複保存せず新着0件になる
    def test_fetch_single_account_is_idempotent(self):
        account = TrackedAccount.objects.create(username="ramen_tokyo")

        first = self.client.post(f"/api/accounts/{account.id}/fetch")
        self.assertEqual(first.status_code, 200)
        result = first.data["results"][0]
        self.assertEqual(result["status"], "ok")
        self.assertGreater(result["newPosts"], 0)
        saved = Post.objects.count()

        second = self.client.post(f"/api/accounts/{account.id}/fetch")
        self.assertEqual(second.data["results"][0]["newPosts"], 0)
        self.assertEqual(Post.objects.count(), saved)

        account.refresh_from_db()
        self.assertIsNotNone(account.last_fetched_at)
        self.assertEqual(account.display_name, "ramen_tokyo（デモ）")

    # テストケース: 見つからないアカウント（fake の missing*）を取得する
    # 期待値: status=error とメッセージを返し、アカウントにエラーを記録する
    def test_fetch_records_error(self):
        account = TrackedAccount.objects.create(username="missing_shop")

        response = self.client.post(f"/api/accounts/{account.id}/fetch")
        result = response.data["results"][0]
        self.assertEqual(result["status"], "error")
        self.assertIn("見つかりません", result["error"])
        account.refresh_from_db()
        self.assertIn("見つかりません", account.last_fetch_error)

    # テストケース: 直近取得済み・未取得・無効の3アカウントで起動時取得（force=false）と手動（force=true）を行う
    # 期待値: 自動取得は直近取得済みをスキップし無効は対象外、手動取得は全有効アカウントを取得する
    def test_fetch_all_respects_interval_unless_forced(self):
        recent = TrackedAccount.objects.create(
            username="recent", last_fetched_at=timezone.now() - timedelta(minutes=5)
        )
        stale = TrackedAccount.objects.create(username="stale")
        TrackedAccount.objects.create(username="inactive", is_active=False)

        auto = self.client.post("/api/fetch", {"force": False}, format="json")
        statuses = {item["username"]: item["status"] for item in auto.data["results"]}
        self.assertEqual(statuses, {"recent": "skipped", "stale": "ok"})

        manual = self.client.post("/api/fetch", {"force": True}, format="json")
        statuses = {item["username"]: item["status"] for item in manual.data["results"]}
        self.assertEqual(statuses, {"recent": "ok", "stale": "ok"})
        self.assertTrue(Post.objects.filter(account=recent).exists())
        self.assertTrue(Post.objects.filter(account=stale).exists())

    # テストケース: 「ご飯」と「服」に1アカウントずつある状態で、tabId を指定して全件取得する
    # 期待値: 指定したタブのアカウントだけを取得し、不正な tabId は 400 になる
    def test_fetch_all_limited_to_tab(self):
        food = Tab.objects.get(name="ご飯")
        fashion = Tab.objects.create(name="服", position=1)
        TrackedAccount.objects.create(username="ramen").tabs.add(food)
        TrackedAccount.objects.create(username="vintage").tabs.add(fashion)

        response = self.client.post(
            "/api/fetch", {"force": True, "tabId": fashion.id}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["username"] for item in response.data["results"]], ["vintage"])
        self.assertFalse(Post.objects.filter(account__username="ramen").exists())

        invalid = self.client.post("/api/fetch", {"force": True, "tabId": "1"}, format="json")
        self.assertEqual(invalid.status_code, 400)


class PostApiTests(APITestCase):
    # テストケース: 2アカウント分の投稿と無効アカウントの投稿がある状態で一覧を取得する
    # 期待値: 有効アカウントの投稿だけが新しい順で返り、account 指定で絞り込める
    def test_lists_posts_newest_first_with_filter(self):
        now = timezone.now()
        first = TrackedAccount.objects.create(username="first")
        second = TrackedAccount.objects.create(username="second")
        hidden = TrackedAccount.objects.create(username="hidden", is_active=False)
        Post.objects.create(account=first, media_id="a", posted_at=now - timedelta(hours=2))
        Post.objects.create(account=second, media_id="b", posted_at=now - timedelta(hours=1))
        Post.objects.create(account=hidden, media_id="c", posted_at=now)

        response = self.client.get("/api/posts")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([post["mediaId"] for post in response.data["posts"]], ["b", "a"])
        self.assertEqual(response.data["posts"][0]["username"], "second")

        filtered = self.client.get(f"/api/posts?account={first.id}")
        self.assertEqual([post["mediaId"] for post in filtered.data["posts"]], ["a"])

        invalid = self.client.get("/api/posts?account=abc")
        self.assertEqual(invalid.status_code, 400)

    # テストケース: 同じ投稿日時を含む5件を2件ずつ、nextCursor をたどって取得する
    # 期待値: 重複・取りこぼしなく新しい順に返り、最後のページの nextCursor は null になる
    def test_paginates_with_cursor(self):
        account = TrackedAccount.objects.create(username="pager")
        base = timezone.now().replace(microsecond=0)
        for index, hours in enumerate([0, 1, 1, 1, 2]):
            Post.objects.create(
                account=account, media_id=f"m{index}", posted_at=base - timedelta(hours=hours)
            )

        seen: list[str] = []
        cursor = None
        pages = 0
        while True:
            params = {"limit": 2} if cursor is None else {"limit": 2, "before": cursor}
            response = self.client.get("/api/posts", params)
            self.assertEqual(response.status_code, 200)
            seen += [post["mediaId"] for post in response.data["posts"]]
            cursor = response.data["nextCursor"]
            pages += 1
            if cursor is None:
                break

        self.assertEqual(pages, 3)
        self.assertEqual(seen[0], "m0")
        self.assertEqual(seen[-1], "m4")
        self.assertEqual(sorted(seen), ["m0", "m1", "m2", "m3", "m4"])

        exact = self.client.get("/api/posts", {"limit": 5})
        self.assertIsNone(exact.data["nextCursor"])

        invalid = self.client.get("/api/posts", {"before": "broken"})
        self.assertEqual(invalid.status_code, 400)

    # テストケース: キャプションの一部・ハッシュタグ・大文字小文字違いで検索する
    # 期待値: キャプションに含む投稿だけが新しい順（同時刻は id の降順）で返り、
    #         タブ・カーソルと組み合わせられる。空白だけの q は指定なしと同じ
    def test_searches_caption(self):
        now = timezone.now()
        food = Tab.objects.get(name="ご飯")
        fashion = Tab.objects.create(name="服", position=1)
        ramen = TrackedAccount.objects.create(username="ramen")
        ramen.tabs.add(food)
        vintage = TrackedAccount.objects.create(username="vintage")
        vintage.tabs.add(fashion)
        Post.objects.create(
            account=ramen, media_id="r1", caption="西荻窪の町中華 #町中華", posted_at=now
        )
        Post.objects.create(
            account=ramen,
            media_id="r2",
            caption="Ramen と餃子 #町中華",
            posted_at=now - timedelta(hours=1),
        )
        Post.objects.create(account=ramen, media_id="r3", caption="つけ麺", posted_at=now)
        Post.objects.create(
            account=vintage, media_id="v1", caption="古着屋の町中華Tシャツ", posted_at=now
        )

        def media_ids(params: dict) -> list[str]:
            return [post["mediaId"] for post in self.client.get("/api/posts", params).data["posts"]]

        self.assertEqual(media_ids({"tab": food.id, "q": "#町中華"}), ["r1", "r2"])
        self.assertEqual(media_ids({"q": "町中華"}), ["v1", "r1", "r2"])
        self.assertEqual(media_ids({"q": "ramen"}), ["r2"])
        self.assertEqual(media_ids({"tab": food.id, "q": "  "}), ["r3", "r1", "r2"])

        first = self.client.get("/api/posts", {"tab": food.id, "q": "#町中華", "limit": 1})
        self.assertEqual(
            media_ids(
                {"tab": food.id, "q": "#町中華", "limit": 1, "before": first.data["nextCursor"]}
            ),
            ["r2"],
        )

    # テストケース: 2つのタブに属するアカウントと片方だけのアカウントの投稿を、タブ指定で取得する
    # 期待値: そのタブのアカウントの投稿だけが重複なく返る
    def test_lists_posts_by_tab(self):
        now = timezone.now()
        food = Tab.objects.get(name="ご飯")
        date = Tab.objects.create(name="デート", position=1)
        both = TrackedAccount.objects.create(username="both")
        both.tabs.add(food, date)
        food_only = TrackedAccount.objects.create(username="food_only")
        food_only.tabs.add(food)
        Post.objects.create(account=both, media_id="a", posted_at=now - timedelta(hours=1))
        Post.objects.create(account=food_only, media_id="b", posted_at=now)

        food_posts = self.client.get(f"/api/posts?tab={food.id}")
        self.assertEqual([post["mediaId"] for post in food_posts.data["posts"]], ["b", "a"])
        date_posts = self.client.get(f"/api/posts?tab={date.id}")
        self.assertEqual([post["mediaId"] for post in date_posts.data["posts"]], ["a"])

    # テストケース: 動作モードを取得する
    # 期待値: トークン未設定のテスト環境では fake を返す
    def test_status_reports_fake_mode(self):
        response = self.client.get("/api/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["mode"], "fake")
        self.assertIsNone(response.data["token"])

    # テストケース: 実データモードでトークンの状態を取得する
    # 期待値: 有効かどうかと期限を返し、確認に失敗したときは token=null で 200 を返す
    def test_status_reports_token_status(self):
        class StubGateway(FakeGateway):
            mode = "graph"

            def __init__(self, token):
                self._token = token

            def fetch_token_status(self):
                if isinstance(self._token, Exception):
                    raise self._token
                return self._token

        expires = datetime(2027, 1, 1, tzinfo=UTC)
        with patch(
            "instagram.views.build_gateway",
            return_value=StubGateway(TokenStatus(is_valid=True, expires_at=expires)),
        ):
            response = self.client.get("/api/status")
        self.assertEqual(response.data["mode"], "graph")
        self.assertEqual(
            response.data["token"], {"isValid": True, "expiresAt": "2027-01-01T09:00:00+09:00"}
        )

        with patch(
            "instagram.views.build_gateway",
            return_value=StubGateway(TokenStatus(is_valid=False, expires_at=None)),
        ):
            response = self.client.get("/api/status")
        self.assertEqual(response.data["token"], {"isValid": False, "expiresAt": None})

        with patch(
            "instagram.views.build_gateway",
            return_value=StubGateway(InstagramGatewayError("接続できませんでした。")),
        ):
            response = self.client.get("/api/status")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["token"])


class TabApiTests(APITestCase):
    # テストケース: 初期状態のタブ一覧を取得し、新しいタブを作成・名前変更する
    # 期待値: 「ご飯」が最初にあり、新しいタブは末尾に追加され、空や重複の名前は 400 になる
    def test_list_create_and_rename(self):
        initial = self.client.get("/api/tabs")
        self.assertEqual(initial.status_code, 200)
        self.assertEqual([tab["name"] for tab in initial.data], ["ご飯"])

        created = self.client.post("/api/tabs", {"name": " ファッション "}, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["name"], "ファッション")
        self.assertEqual(created.data["accountCount"], 0)

        duplicate = self.client.post("/api/tabs", {"name": "ご飯"}, format="json")
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(duplicate.data["name"], ["「ご飯」タブは作成済みです。"])
        blank = self.client.post("/api/tabs", {"name": "  "}, format="json")
        self.assertEqual(blank.status_code, 400)

        renamed = self.client.patch(
            f"/api/tabs/{created.data['id']}", {"name": "服"}, format="json"
        )
        self.assertEqual(renamed.status_code, 200)
        listed = self.client.get("/api/tabs")
        self.assertEqual([tab["name"] for tab in listed.data], ["ご飯", "服"])

        rename_duplicate = self.client.patch(
            f"/api/tabs/{created.data['id']}", {"name": "ご飯"}, format="json"
        )
        self.assertEqual(rename_duplicate.status_code, 400)
        self.assertEqual(rename_duplicate.data["name"], ["「ご飯」タブは作成済みです。"])

    # テストケース: アカウントのあるタブ、空のタブ、最後の1つのタブを順に削除する
    # 期待値: アカウントのあるタブと最後のタブは 400 で残り、空のタブだけ削除される
    def test_delete_only_empty_and_not_last(self):
        food = Tab.objects.get(name="ご飯")
        TrackedAccount.objects.create(username="ramen").tabs.add(food)
        empty = Tab.objects.create(name="空", position=1)

        not_empty = self.client.delete(f"/api/tabs/{food.id}")
        self.assertEqual(not_empty.status_code, 400)

        deleted = self.client.delete(f"/api/tabs/{empty.id}")
        self.assertEqual(deleted.status_code, 204)

        TrackedAccount.objects.all().delete()
        last = self.client.delete(f"/api/tabs/{food.id}")
        self.assertEqual(last.status_code, 400)
        self.assertTrue(Tab.objects.filter(pk=food.pk).exists())

    # テストケース: 3 つのタブを並べ替え、続けて一部のタブだけ・重複・存在しない id を送る
    # 期待値: 並べ替えた順で一覧が返り、次の一覧も同じ順になる。全タブがそろわない並び順は 400 で変わらない
    def test_reorder(self):
        food = Tab.objects.get(name="ご飯")
        fashion = Tab.objects.create(name="服", position=1)
        cafe = Tab.objects.create(name="カフェ", position=2)

        reordered = self.client.put(
            "/api/tabs/order", {"tabIds": [cafe.id, food.id, fashion.id]}, format="json"
        )
        self.assertEqual(reordered.status_code, 200)
        self.assertEqual([tab["name"] for tab in reordered.data], ["カフェ", "ご飯", "服"])
        listed = self.client.get("/api/tabs")
        self.assertEqual([tab["name"] for tab in listed.data], ["カフェ", "ご飯", "服"])

        for tab_ids in (
            [food.id, fashion.id],
            [cafe.id, food.id, food.id],
            [cafe.id, food.id, 9999],
        ):
            invalid = self.client.put("/api/tabs/order", {"tabIds": tab_ids}, format="json")
            self.assertEqual(invalid.status_code, 400)
            self.assertEqual(
                invalid.data["tabIds"],
                ["タブの一覧が変わっています。画面を読み込み直してください。"],
            )
        not_list = self.client.put("/api/tabs/order", {"tabIds": "1,2"}, format="json")
        self.assertEqual(not_list.status_code, 400)
        listed = self.client.get("/api/tabs")
        self.assertEqual([tab["name"] for tab in listed.data], ["カフェ", "ご飯", "服"])
