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
    # ストーリーの取得に最後に成功した時刻。失敗が投稿の側の表示に出ないように、投稿とは分けて持つ。
    last_stories_fetched_at = models.DateTimeField(null=True, blank=True)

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


class Story(models.Model):
    """取得済みのストーリー。公開から 24 時間で消えるため、投稿とは別のテーブルに置く。"""

    account = models.ForeignKey(TrackedAccount, on_delete=models.CASCADE, related_name="stories")
    media_id = models.CharField(max_length=64)
    caption = models.TextField(blank=True)
    permalink = models.TextField(blank=True)
    media_type = models.CharField(max_length=32, blank=True)
    media_url = models.TextField(blank=True)
    thumbnail_url = models.TextField(blank=True)
    posted_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["account", "media_id"], name="unique_story_media")
        ]

    def __str__(self) -> str:
        return f"story:{self.account_id}:{self.media_id}"

    def video_source_url(self) -> str:
        """動画の URL。動画でない・URL がなければ空文字。"""
        return self.media_url if self.media_type == "VIDEO" else ""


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


class CaptionExtraction(models.Model):
    """投稿 1 件の、キャプションからの場所の抽出結果。

    media_id で投稿・保存とつなぎ、FK にはしない。アカウントを削除しても消えず、
    登録し直したときや、元の投稿が消えた保存からも参照できるようにするため。
    行のない投稿が「未抽出」。抽出中のまま 10 分を過ぎた行も未抽出として扱う（caption_extractions.STALE_AFTER）。
    """

    class Status(models.TextChoices):
        EXTRACTING = "extracting", "抽出中"
        OK = "ok", "成功"
        REFUSED = "refused", "読み取れなかった"

    media_id = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    # やり直しの対象を選ぶのに使う。ダミーの結果は model で見分ける。
    model = models.CharField(max_length=100)
    prompt_version = models.PositiveIntegerField()
    claimed_at = models.DateTimeField()
    extracted_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"extraction:{self.media_id}:{self.status}"


class ExtractedPlace(models.Model):
    """抽出した場所 1 件。キャプションの本文に書かれた店や施設だけで、推測は含まない。分からない項目は null。"""

    extraction = models.ForeignKey(
        CaptionExtraction, on_delete=models.CASCADE, related_name="places"
    )
    # キャプションに出てくる順（0 始まり）
    position = models.PositiveIntegerField()
    # 分からない項目は、API の応答と同じく null で持つ。空文字は入れない（抽出のときに None にする）ので、
    # 「空」の表し方が 2 つになることはない。
    name = models.CharField(max_length=200, null=True, blank=True)  # noqa: DJ001
    area = models.CharField(max_length=200, null=True, blank=True)  # noqa: DJ001
    category = models.CharField(max_length=200, null=True, blank=True)  # noqa: DJ001

    class Meta:
        ordering = ["extraction", "position"]
        constraints = [
            models.UniqueConstraint(
                fields=["extraction", "position"], name="unique_extracted_place_position"
            )
        ]

    def __str__(self) -> str:
        return f"place:{self.extraction_id}:{self.position}"
