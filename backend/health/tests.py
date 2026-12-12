from django.test import SimpleTestCase, override_settings


@override_settings(ALLOWED_HOSTS=["d111111abcdef8.cloudfront.net"])
class HealthCheckTests(SimpleTestCase):
    # テストケース: ALB のヘルスチェックのように、Host がタスクの IP のリクエストを送る
    # 期待値: ALLOWED_HOSTS になくても 200 と status ok を返す
    def test_answers_any_host(self):
        response = self.client.get("/api/health", headers={"host": "10.0.1.23:8000"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    # テストケース: ALLOWED_HOSTS にある Host で送る
    # 期待値: 200 と status ok を返す
    def test_answers_allowed_host(self):
        response = self.client.get("/api/health", headers={"host": "d111111abcdef8.cloudfront.net"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    # テストケース: ヘルスチェック以外の API に、ALLOWED_HOSTS にない Host で送る
    # 期待値: 今までどおり 400 で弾く
    def test_other_paths_still_check_host(self):
        response = self.client.get("/api/tabs", headers={"host": "10.0.1.23:8000"})
        self.assertEqual(response.status_code, 400)
