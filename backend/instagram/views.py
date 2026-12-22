from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, QuerySet
from django.http import Http404, HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .caption_extractions import extractions_by_media_id, place_matches, run_extractions
from .extraction import build_extractor
from .gateway import AccountNotFoundError, InstagramGatewayError, build_gateway
from .image_downloader import build_image_downloader
from .models import Post, SavedPost, Story, Tab, TrackedAccount
from .saved_posts import SaveError, save_post, saved_image, unsave
from .serializers import (
    AccountCreateSerializer,
    AccountLookupQuerySerializer,
    PostSerializer,
    SavedCreateSerializer,
    SavedUpdateSerializer,
    TabOrderSerializer,
    TabSerializer,
    TrackedAccountSerializer,
    serialize_account_lookup,
    serialize_fetch_result,
    serialize_saved_post,
    serialize_story_account,
    serialize_story_fetch_result,
    serialize_token_status,
)
from .services import fetch_account, fetch_active_accounts, lookup_account
from .stories import accounts_with_stories, fetch_stories
from .video_streamer import VideoStreamError, build_video_streamer

_MAX_POST_LIMIT = 200
_MAX_QUERY_LENGTH = 100


class InvalidQueryParam(ValueError):
    pass


def _read_id_param(request: Request, name: str) -> int | None:
    value = request.query_params.get(name)
    if not value:
        return None
    if not value.isdigit():
        raise InvalidQueryParam(f"{name} は数値で指定してください。")
    return int(value)


def _read_body_id(request: Request, name: str) -> int | None:
    value = request.data.get(name)
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise InvalidQueryParam(f"{name} は数値で指定してください。")
    return value


def _read_query(request: Request) -> str:
    """検索語。前後の空白を除き、長すぎる分は切り捨てる。空なら絞り込まない。"""
    return request.query_params.get("q", "").strip()[:_MAX_QUERY_LENGTH]


def _bad_request(message: str) -> Response:
    return Response({"detail": message}, status=status.HTTP_400_BAD_REQUEST)


def _accounts_queryset() -> QuerySet[TrackedAccount]:
    return TrackedAccount.objects.annotate(
        post_count=Count("posts", distinct=True)
    ).prefetch_related("tabs")


class StatusView(APIView):
    def get(self, request: Request) -> Response:
        gateway = build_gateway()
        try:
            token = gateway.fetch_token_status()
        except InstagramGatewayError:
            # トークンの確認は補助的な情報なので、失敗しても状態の取得は止めない。
            token = None
        return Response(
            {
                "mode": gateway.mode,
                "token": serialize_token_status(token),
                "minFetchIntervalMinutes": settings.IG_MIN_FETCH_INTERVAL_MINUTES,
                "mediaLimit": settings.IG_MEDIA_LIMIT,
            }
        )


def _tabs_queryset() -> QuerySet[Tab]:
    # 集計（annotate）を付けたクエリでは Meta.ordering が使われないため、並び順を明示する。
    return Tab.objects.annotate(account_count=Count("accounts", distinct=True)).order_by(
        "position", "id"
    )


class TabListCreateView(generics.ListCreateAPIView):
    serializer_class = TabSerializer
    pagination_class = None

    def get_queryset(self):
        return _tabs_queryset()

    def perform_create(self, serializer: TabSerializer) -> None:
        last = Tab.objects.order_by("-position").first()
        serializer.save(position=(last.position + 1) if last else 0)


class TabOrderView(APIView):
    """タブを並べ替える。受け取った順に position を振り直し、並べ替えたあとのタブ一覧を返す。"""

    def put(self, request: Request) -> Response:
        input_serializer = TabOrderSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        tab_ids = input_serializer.validated_data["tabIds"]
        with transaction.atomic():
            tabs = Tab.objects.select_for_update().in_bulk(tab_ids)
            for position, tab_id in enumerate(tab_ids):
                tabs[tab_id].position = position
            Tab.objects.bulk_update(tabs.values(), ["position"])
        return Response(TabSerializer(_tabs_queryset(), many=True).data)


class TabDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TabSerializer
    http_method_names = ["get", "patch", "delete"]

    def get_queryset(self):
        return _tabs_queryset()

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        tab = self.get_object()
        if tab.accounts.exists():
            return _bad_request(
                "アカウントが登録されているタブは削除できません。先にアカウントを外してください。"
            )
        if Tab.objects.count() <= 1:
            return _bad_request("最後のタブは削除できません。")
        tab.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TabAccountDetailView(APIView):
    """タブからアカウントを外す。どのタブにも属さなくなったアカウントは投稿ごと削除する。"""

    def delete(self, request: Request, tab_id: int, account_id: int) -> Response:
        tab = get_object_or_404(Tab, pk=tab_id)
        account = get_object_or_404(TrackedAccount, pk=account_id, tabs=tab)
        with transaction.atomic():
            account.tabs.remove(tab)
            if not account.tabs.exists():
                account.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccountListCreateView(generics.ListAPIView):
    serializer_class = TrackedAccountSerializer
    pagination_class = None

    def list(self, request: Request, *args, **kwargs) -> Response:
        try:
            tab_id = _read_id_param(request, "tab")
        except InvalidQueryParam as error:
            return _bad_request(str(error))
        accounts = _accounts_queryset()
        if tab_id is not None:
            accounts = accounts.filter(tabs=tab_id)
        serializer = self.get_serializer(accounts.order_by("username"), many=True)
        return Response(serializer.data)

    def post(self, request: Request) -> Response:
        """タブにアカウントを登録する。

        未登録なら作成（201）、他のタブに登録済みならこのタブへ追加（200）、
        このタブに登録済みならエラー（400）。
        """
        input_serializer = AccountCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        username: str = input_serializer.validated_data["username"]
        memo: str = input_serializer.validated_data["memo"]
        tab: Tab = input_serializer.validated_data["tabId"]

        with transaction.atomic():
            account, created = TrackedAccount.objects.get_or_create(
                username=username, defaults={"memo": memo}
            )
            if not created and account.tabs.filter(pk=tab.pk).exists():
                return Response(
                    {"username": [f"@{username} はこのタブに登録済みです。"]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not created and memo and not account.memo:
                account.memo = memo
                account.save(update_fields=["memo", "updated_at"])
            account.tabs.add(tab)

        output = TrackedAccountSerializer(_accounts_queryset().get(pk=account.pk))
        return Response(
            output.data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )


class AccountLookupView(APIView):
    """登録前にアカウントを確認する。DB には書き込まない。"""

    def get(self, request: Request) -> Response:
        query = AccountLookupQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        try:
            lookup = lookup_account(
                query.validated_data["username"], query.validated_data["tabId"], build_gateway()
            )
        except AccountNotFoundError as error:
            # Business Discovery は「存在しない」と「個人アカウント」を同じエラーで返すため区別しない。
            return Response(
                {"detail": error.message, "kind": "not_found"}, status=status.HTTP_404_NOT_FOUND
            )
        except InstagramGatewayError as error:
            return Response(
                {"detail": error.message, "kind": "api_error"}, status=status.HTTP_502_BAD_GATEWAY
            )
        return Response(serialize_account_lookup(lookup))


class AccountDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TrackedAccountSerializer
    http_method_names = ["get", "patch", "delete"]

    def get_queryset(self):
        return _accounts_queryset()


class AccountFetchView(APIView):
    """1アカウントを手動で取得する（間隔制限なし）。"""

    def post(self, request: Request, pk: int) -> Response:
        account = get_object_or_404(TrackedAccount, pk=pk)
        result = fetch_account(account, build_gateway(), media_limit=settings.IG_MEDIA_LIMIT)
        return Response({"results": [serialize_fetch_result(result)]})


class FetchAllView(APIView):
    """有効な全アカウントを取得する。force=false では最近取得したアカウントをスキップする。"""

    def post(self, request: Request) -> Response:
        force = request.data.get("force") is True
        try:
            tab_id = _read_body_id(request, "tabId")
        except InvalidQueryParam as error:
            return _bad_request(str(error))
        results = fetch_active_accounts(
            build_gateway(),
            force=force,
            media_limit=settings.IG_MEDIA_LIMIT,
            min_interval=timedelta(minutes=settings.IG_MIN_FETCH_INTERVAL_MINUTES),
            tab_id=tab_id,
        )
        return Response(
            {"results": [serialize_fetch_result(result) for result in results]},
            status=status.HTTP_200_OK,
        )


class PostListView(APIView):
    def get(self, request: Request) -> Response:
        posts = Post.objects.select_related("account", "saved").filter(account__is_active=True)

        try:
            tab_id = _read_id_param(request, "tab")
            account_id = _read_id_param(request, "account")
        except InvalidQueryParam as error:
            return _bad_request(str(error))
        if tab_id is not None:
            posts = posts.filter(account__tabs=tab_id)
        if account_id is not None:
            posts = posts.filter(account_id=account_id)

        query = _read_query(request)
        if query:
            posts = posts.filter(Q(caption__icontains=query) | place_matches(query))

        before = request.query_params.get("before")
        if before:
            try:
                posted_at, post_id = _decode_cursor(before)
            except InvalidQueryParam as error:
                return _bad_request(str(error))
            posts = posts.filter(
                Q(posted_at__lt=posted_at) | Q(posted_at=posted_at, id__lt=post_id)
            )

        limit_param = request.query_params.get("limit", "60")
        limit = int(limit_param) if limit_param.isdigit() else 60
        limit = max(1, min(limit, _MAX_POST_LIMIT))

        # 1件多く読み、続きがあるかを判定する。同じ投稿日時の並びは id で固定する。
        page = list(posts.order_by("-posted_at", "-id")[: limit + 1])
        has_more = len(page) > limit
        page = page[:limit]
        return Response(
            {
                "posts": PostSerializer(
                    page,
                    many=True,
                    context={
                        "extractions": extractions_by_media_id(post.media_id for post in page)
                    },
                ).data,
                "nextCursor": _encode_cursor(page[-1]) if has_more else None,
            }
        )


class PostVideoView(APIView):
    def get(self, request: Request, pk: int, media_id: str) -> HttpResponse:
        """投稿（またはその子メディア）の動画を CDN から中継する。Range はそのまま CDN に渡す。"""
        post = get_object_or_404(Post, pk=pk)
        return _relay_video(request, post.video_source_url(media_id))


def _relay_video(request: Request, url: str) -> HttpResponse:
    """DB に取得済みの動画の URL を CDN から中継する。空文字なら 404 にする。"""
    if not url:
        raise Http404
    try:
        stream = build_video_streamer().open(url, request.headers.get("Range"))
    except VideoStreamError:
        return Response(
            {"detail": "動画を取得できませんでした。取得し直すか、Instagram で見てください。"},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    response = StreamingHttpResponse(stream.body, status=stream.status)
    for name, value in stream.headers.items():
        response[name] = value
    # 同じオリジンから返すため、直接開いてもスクリプトが動かないようにする。
    response["Content-Security-Policy"] = "default-src 'none'; media-src 'self'; sandbox"
    return response


class StoryListView(APIView):
    def get(self, request: Request) -> Response:
        """公開中のストーリーを、アカウントごとに古い順で返す。0 件のアカウントは含めない。"""
        try:
            tab_id = _read_id_param(request, "tab")
            account_id = _read_id_param(request, "account")
        except InvalidQueryParam as error:
            return _bad_request(str(error))
        accounts = accounts_with_stories(tab_id=tab_id, account_id=account_id)
        return Response([serialize_story_account(account) for account in accounts])


class StoryFetchView(APIView):
    def post(self, request: Request) -> Response:
        """ストーリーを取得する。範囲の指定が無ければ、取得を止めていない全アカウントを対象にする。"""
        try:
            tab_id = _read_body_id(request, "tabId")
            account_id = _read_body_id(request, "accountId")
        except InvalidQueryParam as error:
            return _bad_request(str(error))
        results = fetch_stories(
            build_gateway(),
            min_interval=timedelta(minutes=settings.IG_MIN_FETCH_INTERVAL_MINUTES),
            tab_id=tab_id,
            account_id=account_id,
        )
        return Response({"results": [serialize_story_fetch_result(result) for result in results]})


class StoryVideoView(APIView):
    def get(self, request: Request, pk: int) -> HttpResponse:
        """動画のストーリーを CDN から中継する。"""
        return _relay_video(request, get_object_or_404(Story, pk=pk).video_source_url())


class ExtractionRunView(APIView):
    def post(self, request: Request) -> Response:
        """未抽出の投稿を新しい順に少しずつ抽出する。画面は取得のあとに、これを繰り返し呼ぶ。"""
        result = run_extractions(build_extractor())
        return Response({"extracted": result.extracted, "remaining": result.remaining})


def _saved_queryset() -> QuerySet[SavedPost]:
    return SavedPost.objects.select_related("post__account")


def _serialize_one_saved_post(saved: SavedPost) -> dict:
    return serialize_saved_post(
        saved, extractions_by_media_id([saved.media_id]).get(saved.media_id)
    )


def _get_saved_or_error(pk: str) -> SavedPost | Response:
    """パスの id の保存。数値でなければ { detail } の 400 を返し、見つからなければ 404 にする。"""
    if not pk.isdigit():
        return _bad_request("id は数値で指定してください。")
    return get_object_or_404(_saved_queryset(), pk=int(pk))


class SavedListCreateView(APIView):
    def get(self, request: Request) -> Response:
        """保存の一覧。保存した順（新しい順）で、ページ分けはしない。タブ・状態・検索語で絞り込める。"""
        try:
            tab_id = _read_id_param(request, "tab")
        except InvalidQueryParam as error:
            return _bad_request(str(error))
        saved_posts = _saved_queryset()
        if tab_id is not None:
            saved_posts = saved_posts.filter(tab_id=tab_id)
        status_param = request.query_params.get("status")
        if status_param:
            if status_param not in SavedPost.Status.values:
                return _bad_request("status は want か done で指定してください。")
            saved_posts = saved_posts.filter(status=status_param)
        query = _read_query(request)
        if query:
            # キャプションは、カードに表示しているもの（元の投稿が残っていればその投稿の、
            # 消えていればスナップショットの）を対象にする。
            saved_posts = saved_posts.filter(
                Q(post__isnull=False, post__caption__icontains=query)
                | Q(post__isnull=True, caption__icontains=query)
                | place_matches(query)
            )
        saved_posts = list(saved_posts.order_by("-saved_at", "-id"))
        extractions = extractions_by_media_id(saved.media_id for saved in saved_posts)
        return Response(
            [serialize_saved_post(saved, extractions.get(saved.media_id)) for saved in saved_posts]
        )

    def post(self, request: Request) -> Response:
        """投稿を保存する。画像のダウンロードが終わってから応答する。"""
        input_serializer = SavedCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        try:
            saved = save_post(
                input_serializer.validated_data["postId"],
                input_serializer.validated_data["tabId"],
                build_image_downloader(),
            )
        except SaveError as error:
            return _bad_request(error.message)
        return Response(
            _serialize_one_saved_post(_saved_queryset().get(pk=saved.pk)),
            status=status.HTTP_201_CREATED,
        )


class SavedDetailView(APIView):
    def patch(self, request: Request, pk: str) -> Response:
        """メモと状態を更新する。"""
        saved = _get_saved_or_error(pk)
        if isinstance(saved, Response):
            return saved
        input_serializer = SavedUpdateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        for field, value in input_serializer.validated_data.items():
            setattr(saved, field, value)
        saved.save()
        return Response(_serialize_one_saved_post(saved))

    def delete(self, request: Request, pk: str) -> Response:
        """保存を解除する。"""
        saved = _get_saved_or_error(pk)
        if isinstance(saved, Response):
            return saved
        unsave(saved)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SavedImageView(APIView):
    def get(self, request: Request, pk: str, name: str) -> HttpResponse:
        """保存したときにダウンロードした画像を、そのときの Content-Type で返す。"""
        saved = _get_saved_or_error(pk)
        if isinstance(saved, Response):
            return saved
        found = saved_image(saved, name)
        if found is None:
            raise Http404
        content, content_type = found
        response = HttpResponse(content, content_type=content_type)
        # SVG なども同じオリジンから返すため、画像を直接開いてもスクリプトが動かないようにする。
        response["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; sandbox"
        )
        return response


def _encode_cursor(post: Post) -> str:
    """続きの読み込み位置。最後に返した投稿の (投稿日時, id) を表す。"""
    return f"{post.posted_at.astimezone(UTC).isoformat()}|{post.id}"


def _decode_cursor(value: str) -> tuple[datetime, int]:
    posted_at_text, _, post_id_text = value.partition("|")
    try:
        posted_at = datetime.fromisoformat(posted_at_text)
    except ValueError:
        posted_at = None
    if posted_at is None or posted_at.tzinfo is None or not post_id_text.isdigit():
        raise InvalidQueryParam("before の形式が不正です。一覧を読み込み直してください。")
    return posted_at, int(post_id_text)
