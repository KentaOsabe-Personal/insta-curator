from unittest.mock import patch

from instagram.extraction import Place
from instagram.models import Post, Tab
from instagram.tests.test_extraction_api import ExtractionApiTestCase, _NoImageDownloader


class PlaceSearchTests(ExtractionApiTestCase):
    """検索語が、キャプションに加えて抽出した場所の名前・エリア・ジャンルに当たること。"""

    def _search_posts(self, query: str) -> list[str]:
        response = self.client.get("/api/posts", {"q": query})
        self.assertEqual(response.status_code, 200)
        return [post["mediaId"] for post in response.data["posts"]]

    # テストケース: 場所を 2 件持つ投稿・場所を 1 件持つ投稿・未抽出の投稿を、場所の語とキャプションの語で検索する
    # 期待値: ジャンル・エリア（部分一致）・店名に当たる投稿が出る。複数の場所や、キャプションと場所の両方に
    #         当たっても重複しない。未抽出の投稿はキャプションには当たり、場所の語では当たらない
    def test_post_list_matches_place_terms(self):
        self._create_post("two", caption="今日のハシゴ酒 麺屋Aから", day=4)
        self._create_post("one", caption="週末のおでかけ", day=3)
        self.extractor.outcomes = {
            "今日のハシゴ酒 麺屋Aから": (
                Place(name="麺屋A", area="新潟市中央区", category="ラーメン", confidence="high"),
                Place(name="中華そばB", area="新潟市中央区", category="ラーメン", confidence="low"),
            ),
            "週末のおでかけ": (
                Place(name="珈琲店C", area="恵比寿", category="カフェ", confidence="high"),
            ),
        }
        self._run()
        self._create_post("pending", caption="ラーメン食べたい 恵比寿", day=2)

        self.assertEqual(self._search_posts("ラーメン"), ["two", "pending"])
        self.assertEqual(self._search_posts("中央区"), ["two"])
        self.assertEqual(self._search_posts("中華そば"), ["two"])
        self.assertEqual(self._search_posts("珈琲店"), ["one"])
        self.assertEqual(self._search_posts("カフェ"), ["one"])
        self.assertEqual(self._search_posts("恵比寿"), ["one", "pending"])
        self.assertEqual(self._search_posts("麺屋"), ["two"])

    def _save(self, post: Post, tab: Tab) -> int:
        with patch("instagram.views.build_image_downloader", return_value=_NoImageDownloader()):
            response = self.client.post(
                "/api/saved", {"postId": post.id, "tabId": tab.id}, format="json"
            )
        self.assertEqual(response.status_code, 201)
        return response.data["id"]

    def _search_saved(self, query: str, **params) -> list[str]:
        response = self.client.get("/api/saved", {"q": query, **params})
        self.assertEqual(response.status_code, 200)
        return [saved["post"]["mediaId"] for saved in response.data]

    # テストケース: 保存したあとに元の投稿のキャプションが変わった保存、元の投稿が消えた保存、
    #               場所を持つ保存を、キャプションの語と場所の語で検索する
    # 期待値: 元の投稿が残る保存は今のキャプション（保存したときの文だけでは当たらない）、元の投稿が
    #         消えた保存はスナップショットのキャプションに当たる。場所の語にも当たる
    def test_saved_list_matches_shown_caption_and_place_terms(self):
        edited = self._create_post("edited", caption="旧メニューの紹介", day=3)
        orphan = self._create_post("orphan", caption="閉店した喫茶店", day=2)
        place = self._create_post("place", caption="週末のおでかけ", day=1)
        self.extractor.outcomes = {
            "旧メニューの紹介": (),
            "閉店した喫茶店": (),
            "週末のおでかけ": (
                Place(name="珈琲店C", area="新潟市中央区", category="カフェ", confidence="high"),
            ),
        }
        for post in (edited, orphan, place):
            self._save(post, self.food)
        self._run()
        edited.caption = "新メニューの紹介"
        edited.save()
        orphan.delete()

        self.assertEqual(self._search_saved("新メニュー"), ["edited"])
        self.assertEqual(self._search_saved("旧メニュー"), [])
        self.assertEqual(self._search_saved("喫茶店"), ["orphan"])
        self.assertEqual(self._search_saved("中央区"), ["place"])
        self.assertEqual(self._search_saved("カフェ"), ["place"])
        self.assertEqual(self._search_saved("  "), ["place", "orphan", "edited"])

    # テストケース: タブと状態の違う保存を、検索語とタブ・状態の絞り込みを組み合わせて読み込む
    # 期待値: 検索語・タブ・状態のすべてに当たる保存だけが返る
    def test_saved_search_combines_with_tab_and_status(self):
        date = Tab.objects.create(name="デート", position=1)
        food_want = self._create_post("food_want", caption="ラーメン 気になる", day=4)
        food_done = self._create_post("food_done", caption="ラーメン 行った", day=3)
        date_want = self._create_post("date_want", caption="ラーメン デート", day=2)
        other = self._create_post("other", caption="パスタ", day=1)
        self._save(food_want, self.food)
        done_id = self._save(food_done, self.food)
        self._save(date_want, date)
        self._save(other, self.food)
        self.client.patch(f"/api/saved/{done_id}", {"status": "done"}, format="json")

        self.assertEqual(
            self._search_saved("ラーメン", tab=self.food.id, status="want"), ["food_want"]
        )
        self.assertEqual(self._search_saved("ラーメン", status="done"), ["food_done"])
        self.assertEqual(self._search_saved("ラーメン", tab=date.id), ["date_want"])
