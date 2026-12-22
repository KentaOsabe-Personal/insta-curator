from django.urls import reverse
from rest_framework import serializers

from .gateway import TokenStatus
from .models import CaptionExtraction, Post, SavedPost, Story, Tab, TrackedAccount
from .saved_posts import COVER_IMAGE_NAME, child_image_name
from .services import AccountLookup, FetchResult
from .stories import StoryFetchResult
from .usernames import InvalidUsernameError, normalize_username


class TrackedAccountSerializer(serializers.ModelSerializer):
    # URL 形式の入力も受けるため、モデルの max_length / unique 検証より前に正規化する。
    username = serializers.CharField(max_length=300)
    displayName = serializers.CharField(source="display_name", read_only=True)
    profilePictureUrl = serializers.CharField(source="profile_picture_url", read_only=True)
    followersCount = serializers.IntegerField(source="followers_count", read_only=True)
    mediaCount = serializers.IntegerField(source="media_count", read_only=True)
    isActive = serializers.BooleanField(source="is_active", required=False)
    lastFetchedAt = serializers.DateTimeField(source="last_fetched_at", read_only=True)
    lastFetchError = serializers.CharField(source="last_fetch_error", read_only=True)
    postCount = serializers.SerializerMethodField()
    tabIds = serializers.SerializerMethodField()

    class Meta:
        model = TrackedAccount
        fields = [
            "id",
            "username",
            "memo",
            "isActive",
            "displayName",
            "profilePictureUrl",
            "followersCount",
            "mediaCount",
            "lastFetchedAt",
            "lastFetchError",
            "postCount",
            "tabIds",
        ]
        extra_kwargs = {"memo": {"required": False, "allow_blank": True}}

    def get_postCount(self, account: TrackedAccount) -> int:
        annotated = getattr(account, "post_count", None)
        return annotated if annotated is not None else account.posts.count()

    def get_tabIds(self, account: TrackedAccount) -> list[int]:
        # prefetch_related("tabs") 済みならクエリを増やさない
        return sorted(tab.id for tab in account.tabs.all())

    def validate_username(self, value: str) -> str:
        try:
            username = normalize_username(value)
        except InvalidUsernameError as error:
            raise serializers.ValidationError(str(error)) from None
        duplicates = TrackedAccount.objects.filter(username=username)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(f"@{username} は登録済みです。")
        return username


class AccountLookupQuerySerializer(serializers.Serializer):
    """登録前の確認の入力。ユーザー名は登録時と同じく正規化する。"""

    username = serializers.CharField(max_length=300)
    tabId = serializers.PrimaryKeyRelatedField(
        queryset=Tab.objects.all(),
        error_messages={"does_not_exist": "タブが見つかりません。"},
    )

    def validate_username(self, value: str) -> str:
        try:
            return normalize_username(value)
        except InvalidUsernameError as error:
            raise serializers.ValidationError(str(error)) from None


class AccountCreateSerializer(AccountLookupQuerySerializer):
    """タブへのアカウント登録の入力。既存アカウントならそのタブへの追加として扱う。"""

    memo = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class TabSerializer(serializers.ModelSerializer):
    # モデルの unique による自動検証（英語寄りの文言）ではなく、validate_name の文言で返す。
    name = serializers.CharField(max_length=30)
    accountCount = serializers.SerializerMethodField()

    class Meta:
        model = Tab
        fields = ["id", "name", "accountCount"]

    def get_accountCount(self, tab: Tab) -> int:
        annotated = getattr(tab, "account_count", None)
        return annotated if annotated is not None else tab.accounts.count()

    def validate_name(self, value: str) -> str:
        name = value.strip()
        if name == "":
            raise serializers.ValidationError("タブ名を入力してください。")
        duplicates = Tab.objects.filter(name=name)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(f"「{name}」タブは作成済みです。")
        return name


class TabOrderSerializer(serializers.Serializer):
    """タブの並び順。すべてのタブの id を、並べたい順に 1 回ずつ並べる。"""

    tabIds = serializers.ListField(
        child=serializers.IntegerField(),
        error_messages={"not_a_list": "タブの並び順の形式が正しくありません。"},
    )

    def validate_tabIds(self, value: list[int]) -> list[int]:
        # 並び替えの途中で別の画面からタブを増やした・消した場合も、一覧を読み込み直してもらう。
        if len(value) != len(set(value)) or set(value) != set(
            Tab.objects.values_list("id", flat=True)
        ):
            raise serializers.ValidationError(
                "タブの一覧が変わっています。画面を読み込み直してください。"
            )
        return value


class PostSerializer(serializers.ModelSerializer):
    accountId = serializers.IntegerField(source="account_id", read_only=True)
    username = serializers.CharField(source="account.username", read_only=True)
    mediaId = serializers.CharField(source="media_id", read_only=True)
    mediaType = serializers.CharField(source="media_type", read_only=True)
    mediaUrl = serializers.CharField(source="media_url", read_only=True)
    thumbnailUrl = serializers.CharField(source="thumbnail_url", read_only=True)
    videoUrl = serializers.SerializerMethodField()
    postedAt = serializers.DateTimeField(source="posted_at", read_only=True)
    children = serializers.SerializerMethodField()
    saved = serializers.SerializerMethodField()
    extraction = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            "id",
            "accountId",
            "username",
            "mediaId",
            "caption",
            "permalink",
            "mediaType",
            "mediaUrl",
            "thumbnailUrl",
            "videoUrl",
            "postedAt",
            "children",
            "saved",
            "extraction",
        ]

    def get_videoUrl(self, post: Post) -> str:
        return post_video_url(post, post.media_id)

    def get_children(self, post: Post) -> list[dict]:
        return [
            {
                "mediaId": child.get("media_id") or "",
                "mediaType": child.get("media_type") or "",
                "mediaUrl": child.get("media_url") or "",
                "thumbnailUrl": child.get("thumbnail_url") or "",
                "videoUrl": post_video_url(post, child.get("media_id") or ""),
            }
            for child in post.children
        ]

    def get_saved(self, post: Post) -> dict | None:
        # select_related("saved") 済みなら、保存がなくてもクエリを増やさない。
        try:
            saved = post.saved
        except SavedPost.DoesNotExist:
            return None
        return {"id": saved.id, "hasMemo": saved.memo != ""}

    def get_extraction(self, post: Post) -> dict:
        # 一覧の投稿の抽出結果は、view が extractions_by_media_id でまとめて読み込んで渡す。
        return serialize_extraction(self.context["extractions"].get(post.media_id))


class SavedCreateSerializer(serializers.Serializer):
    postId = serializers.PrimaryKeyRelatedField(
        queryset=Post.objects.select_related("account"),
        error_messages={"does_not_exist": "投稿が見つかりません。一覧を読み込み直してください。"},
    )
    tabId = serializers.PrimaryKeyRelatedField(
        queryset=Tab.objects.all(),
        error_messages={"does_not_exist": "タブが見つかりません。"},
    )


class SavedUpdateSerializer(serializers.Serializer):
    memo = serializers.CharField(
        max_length=200,
        required=False,
        allow_blank=True,
        trim_whitespace=False,
        error_messages={"max_length": "メモは200文字以内で入力してください。"},
    )
    status = serializers.ChoiceField(
        choices=SavedPost.Status.choices,
        required=False,
        error_messages={"invalid_choice": "status は want か done で指定してください。"},
    )


def post_video_url(post: Post | None, media_id: str) -> str:
    """動画を中継する API のパス。元の投稿がない、動画でない、動画の URL がないときは空文字。"""
    if post is None or not post.video_source_url(media_id):
        return ""
    return reverse("post-video", kwargs={"pk": post.pk, "media_id": media_id})


def saved_image_url(saved: SavedPost, name: str) -> str:
    return reverse("saved-image", kwargs={"pk": saved.pk, "name": name})


def serialize_extraction(extraction: CaptionExtraction | None) -> dict:
    """投稿の抽出結果。pending は未抽出と抽出中の両方を表す。場所はキャプションに出てくる順。"""
    if extraction is None or extraction.status == CaptionExtraction.Status.EXTRACTING:
        return {"status": "pending", "places": []}
    return {
        "status": extraction.status,
        # prefetch 済みの places を使う（extractions_by_media_id が position 順に読み込む）。
        "places": [
            {
                "name": place.name,
                "area": place.area,
                "category": place.category,
            }
            for place in extraction.places.all()
        ],
    }


def serialize_saved_post(saved: SavedPost, extraction: CaptionExtraction | None) -> dict:
    """保存 1 件。post は投稿一覧の投稿と同じ形（id と accountId は持たない）にする。

    extraction は extractions_by_media_id で読み込んだ、その保存の media_id の抽出結果。
    """
    to_datetime = serializers.DateTimeField().to_representation
    return {
        "id": saved.id,
        "postId": saved.post_id,
        "tabId": saved.tab_id,
        "status": saved.status,
        "memo": saved.memo,
        "savedAt": to_datetime(saved.saved_at),
        "updatedAt": to_datetime(saved.updated_at),
        "post": {**_saved_post_content(saved), "extraction": serialize_extraction(extraction)},
    }


def _saved_post_content(saved: SavedPost) -> dict:
    """保存の表示内容。

    - 文字の情報は、元の投稿が残っていればその値、消えていればスナップショットを使う。
    - 画像の並び（メディアの種類と子メディア）は、ダウンロードした画像と揃えるためスナップショットを使う。
    - 画像はダウンロードしたものを優先し、なければ元の投稿の URL、それもなければ空文字にする。
    - 動画はダウンロードしないため、元の投稿が残っていればその中継 API のパス、なければ空文字にする。
    """
    live = saved.post
    downloaded = {image["name"]: saved_image_url(saved, image["name"]) for image in saved.images}
    live_children = {child.get("media_id"): child for child in live.children} if live else {}

    children = []
    for index, child in enumerate(saved.children):
        live_child = live_children.get(child["media_id"], {})
        children.append(
            {
                "mediaId": child["media_id"],
                "mediaType": child["media_type"],
                **_image_fields(
                    child["media_type"],
                    downloaded.get(child_image_name(index)),
                    live_child.get("media_url") or "",
                    live_child.get("thumbnail_url") or "",
                ),
                "videoUrl": post_video_url(live, child["media_id"]),
            }
        )

    return {
        "username": live.account.username if live else saved.username,
        "mediaId": saved.media_id,
        "caption": live.caption if live else saved.caption,
        "permalink": live.permalink if live else saved.permalink,
        "mediaType": saved.media_type,
        **_image_fields(
            saved.media_type,
            downloaded.get(COVER_IMAGE_NAME),
            live.media_url if live else "",
            live.thumbnail_url if live else "",
        ),
        "videoUrl": post_video_url(live, saved.media_id),
        "postedAt": serializers.DateTimeField().to_representation(
            live.posted_at if live else saved.posted_at
        ),
        "children": children,
    }


def _image_fields(
    media_type: str, downloaded_url: str | None, live_media_url: str, live_thumbnail_url: str
) -> dict:
    """画面が読む方の項目に画像の URL を入れる（動画はサムネイル、それ以外はメディア URL）。"""
    if downloaded_url is None:
        return {"mediaUrl": live_media_url, "thumbnailUrl": live_thumbnail_url}
    if media_type == "VIDEO":
        return {"mediaUrl": "", "thumbnailUrl": downloaded_url}
    return {"mediaUrl": downloaded_url, "thumbnailUrl": ""}


def serialize_account_lookup(lookup: AccountLookup) -> dict:
    profile = lookup.profile
    return {
        "username": profile.username,
        "displayName": profile.display_name,
        "profilePictureUrl": profile.profile_picture_url,
        "followersCount": profile.followers_count,
        "mediaCount": profile.media_count,
        "posts": [
            {
                "mediaId": media.media_id,
                "permalink": media.permalink,
                "mediaType": media.media_type,
                "mediaUrl": media.media_url,
                "thumbnailUrl": media.thumbnail_url,
                "postedAt": media.posted_at.isoformat(),
            }
            for media in profile.media
        ],
        "registration": lookup.registration,
    }


def serialize_fetch_result(result: FetchResult) -> dict:
    return {
        "accountId": result.account_id,
        "username": result.username,
        "status": result.status,
        "newPosts": result.new_posts,
        "error": result.error,
    }


def serialize_story_account(account: TrackedAccount) -> dict:
    """ストーリーがあるアカウント 1 件。accounts_with_stories で読み込んだものを渡す。"""
    return {
        "accountId": account.id,
        "username": account.username,
        "profilePictureUrl": account.profile_picture_url,
        "stories": [_serialize_story(story) for story in account.stories.all()],
    }


def _serialize_story(story: Story) -> dict:
    return {
        "id": story.id,
        "mediaId": story.media_id,
        "caption": story.caption,
        "permalink": story.permalink,
        "mediaType": story.media_type,
        "mediaUrl": story.media_url,
        "thumbnailUrl": story.thumbnail_url,
        "videoUrl": (
            reverse("story-video", kwargs={"pk": story.pk}) if story.video_source_url() else ""
        ),
        "postedAt": serializers.DateTimeField().to_representation(story.posted_at),
    }


def serialize_story_fetch_result(result: StoryFetchResult) -> dict:
    return {
        "accountId": result.account_id,
        "username": result.username,
        "status": result.status,
    }


def serialize_token_status(token: TokenStatus | None) -> dict | None:
    if token is None:
        return None
    return {
        "isValid": token.is_valid,
        "expiresAt": (
            serializers.DateTimeField().to_representation(token.expires_at)
            if token.expires_at
            else None
        ),
    }
