from django.test import SimpleTestCase

from instagram.usernames import InvalidUsernameError, normalize_username


class NormalizeUsernameTests(SimpleTestCase):
    # テストケース: @付き・大文字混じりのユーザー名を渡す
    # 期待値: @を除いた小文字のユーザー名になる
    def test_strips_at_mark_and_lowercases(self):
        self.assertEqual(normalize_username("  @Ramen.Tokyo_ "), "ramen.tokyo_")

    # テストケース: プロフィール URL（クエリ付き・スキームなし）を渡す
    # 期待値: パス先頭のユーザー名だけを取り出す
    def test_extracts_username_from_profile_url(self):
        self.assertEqual(
            normalize_username("https://www.instagram.com/izakaya_lover/?igsh=abc"),
            "izakaya_lover",
        )
        self.assertEqual(normalize_username("instagram.com/izakaya_lover"), "izakaya_lover")

    # テストケース: Graph API の fields 式を壊す文字や長すぎる値を渡す
    # 期待値: InvalidUsernameError で拒否する
    def test_rejects_unsafe_or_invalid_values(self):
        for value in ["", "@", "name){id}", "a b", "x" * 31, "日本語"]:
            with self.subTest(value=value), self.assertRaises(InvalidUsernameError):
                normalize_username(value)

    # テストケース: サブドメイン付き・大文字混じりの Instagram の URL を渡す
    # 期待値: Instagram の URL と見なし、ユーザー名を取り出す
    def test_accepts_instagram_host_variants(self):
        for value in ["https://m.instagram.com/nasa/", "https://WWW.Instagram.com/nasa"]:
            with self.subTest(value=value):
                self.assertEqual(normalize_username(value), "nasa")

    # テストケース: instagram.com の文字を含むが、ホストは別のサイトの URL を渡す
    # 期待値: ユーザー名を取り出さず、InvalidUsernameError で拒否する
    def test_rejects_urls_of_other_hosts(self):
        for value in [
            "https://instagram.com.evil.example/nasa",
            "https://evilinstagram.com/nasa",
            "https://evil.example/instagram.com",
            "https://evil.example/nasa?x=instagram.com",
            "https://instagram.com@evil.example/nasa",
        ]:
            with self.subTest(value=value), self.assertRaises(InvalidUsernameError):
                normalize_username(value)

    # テストケース: ユーザー名のない Instagram の URL や、URL として解釈できない値を渡す
    # 期待値: どちらも InvalidUsernameError で拒否する
    def test_rejects_urls_without_username_or_malformed(self):
        for value in ["instagram.com", "https://www.instagram.com/", "https://[instagram.com/nasa"]:
            with self.subTest(value=value), self.assertRaises(InvalidUsernameError):
                normalize_username(value)
