"""ヘルスチェック（/api/health）に、Host を確かめる前に答えるミドルウェア。

AWS の ALB のヘルスチェックは、Host にタスクの IP アドレスを入れて送ってくる。IP はタスクを
起動するたびに変わり、ALLOWED_HOSTS には書けない。CommonMiddleware が Host を確かめる
（合わなければ 400 を返す）より前にここで答え、ほかのパスは今までどおり Host を確かめる。
ヘルスチェックは DB に触らず、Host も使わないので、どの Host にも答えてよい。
"""

from collections.abc import Callable

from django.http import HttpRequest, HttpResponse, JsonResponse

HEALTH_PATH = "/api/health"


class HealthCheckMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path == HEALTH_PATH and request.method in {"GET", "HEAD"}:
            return JsonResponse({"status": "ok"})
        return self.get_response(request)
