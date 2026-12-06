from django.db import models


class Tab(models.Model):
    """投稿を見るジャンルのタブ（ご飯・ファッションなど）。アカウントは複数のタブに所属できる。"""

    name = models.CharField(max_length=30, unique=True)
    position = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self) -> str:
        return self.name


class TrackedAccount(models.Model):
    """情報を取得する対象の Instagram アカウント（ビジネス／クリエイターアカウント）。"""

    username = models.CharField(max_length=30, unique=True)
    memo = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    tabs = models.ManyToManyField(Tab, related_name="accounts", blank=True)

    # 取得時に Instagram から反映するプロフィール情報
    display_name = models.CharField(max_length=200, blank=True)
    profile_picture_url = models.TextField(blank=True)
    followers_count = models.PositiveIntegerField(null=True, blank=True)
    media_count = models.PositiveIntegerField(null=True, blank=True)

    last_fetched_at = models.DateTimeField(null=True, blank=True)
    last_fetch_error = models.CharField(max_length=500, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["username"]

    def __str__(self) -> str:
        return f"@{self.username}"


class Post(models.Model):
    """取得済みの投稿。media_id で重複を防ぐ。"""

    account = models.ForeignKey(TrackedAccount, on_delete=models.CASCADE, related_name="posts")
    media_id = models.CharField(max_length=64, unique=True)
    caption = models.TextField(blank=True)
    permalink = models.TextField(blank=True)
    media_type = models.CharField(max_length=32, blank=True)
    media_url = models.TextField(blank=True)
    thumbnail_url = models.TextField(blank=True)
    posted_at = models.DateTimeField()
    # カルーセルの子メディア。各要素は {media_id, media_type, media_url, thumbnail_url}。
    # 表示にしか使わないため、別テーブルにはしない。
    children = models.JSONField(default=list, blank=True)
    fetched_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-posted_at"]
        indexes = [models.Index(fields=["account", "-posted_at"])]

    def __str__(self) -> str:
        return f"{self.account.username}:{self.media_id}"

    def video_source_url(self, media_id: str) -> str:
        """この投稿か、その子メディアのうち media_id の動画の URL。動画でない・URL がなければ空文字。"""
        if media_id == self.media_id:
            return self.media_url if self.media_type == "VIDEO" else ""
        for child in self.children:
            if child.get("media_id") == media_id and child.get("media_type") == "VIDEO":
                return child.get("media_url") or ""
        return ""


class SavedPost(models.Model):
    """利用者があとで見返すために残した投稿（保存）。取得の対象から外れても消えない。

    表示に必要な情報は保存したときに写し取り（スナップショット）、元の投稿が消えたら
    そちらを使う。同じ media_id の投稿を取得し直したら、元の投稿に結び付け直す。
    """

    class Status(models.TextChoices):
        WANT = "want", "気になる"
        DONE = "done", "済み"

    post = models.OneToOneField(
        Post, null=True, blank=True, on_delete=models.SET_NULL, related_name="saved"
    )
    media_id = models.CharField(max_length=64, unique=True)
    # 保存したときに開いていたタブ。タブでの絞り込みに使う。
    tab = models.ForeignKey(
        Tab, null=True, blank=True, on_delete=models.SET_NULL, related_name="saved_posts"
    )

    # 保存したときのスナップショット
    username = models.CharField(max_length=30)
    caption = models.TextField(blank=True)
    permalink = models.TextField(blank=True)
    media_type = models.CharField(max_length=32, blank=True)
    posted_at = models.DateTimeField()
    # 子メディアの並び。各要素は {media_id, media_type}。
    children = models.JSONField(default=list, blank=True)
    # ダウンロードできた画像。各要素は {name, content_type}。name は位置を表す
    # （saved_posts.COVER_IMAGE_NAME と child_image_name を参照）。
    images = models.JSONField(default=list, blank=True)

    memo = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.WANT)
    saved_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-saved_at", "-id"]

    def __str__(self) -> str:
        return f"saved:{self.username}:{self.media_id}"
