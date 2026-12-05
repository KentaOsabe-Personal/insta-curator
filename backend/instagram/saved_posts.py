"""保存のユースケース（保存、解除、保存した画像の読み出し）。

「保存」は利用者があとで見返すために投稿を手元に残すことで、DB への書き込み（取得）とは呼び分ける。
"""

import shutil
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, transaction

from .image_downloader import DownloadedImage, ImageDownloader, ImageDownloadError
from .models import Post, SavedPost, Tab


class SaveError(Exception):
    """利用者へそのまま表示してよいメッセージを持つ、保存の失敗。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


_ALREADY_SAVED = "この投稿は保存済みです。"

# ダウンロードした画像の名前（SavedPost.images の name）。位置を表す。
COVER_IMAGE_NAME = "cover"


def child_image_name(index: int) -> str:
    """子メディアの画像の名前。index はスナップショットの children の並びの 0 始まりの番号。"""
    return f"child-{index}"


def save_post(post: Post, tab: Tab, downloader: ImageDownloader) -> SavedPost:
    """投稿を保存する。

    表示に必要な情報を写し取り、画像（1 枚目と子メディア全部）をダウンロードしておく。
    元の投稿が消えても、画像 URL の期限が切れても見返せるようにするため。
    ダウンロードできなかった画像は「なし」として扱い、保存自体は成功させる。
    """
    if SavedPost.objects.filter(media_id=post.media_id).exists():
        raise SaveError(_ALREADY_SAVED)
    images = _download_images(post, downloader)
    try:
        with transaction.atomic():
            saved = SavedPost.objects.create(
                post=post,
                media_id=post.media_id,
                tab=tab,
                username=post.account.username,
                caption=post.caption,
                permalink=post.permalink,
                media_type=post.media_type,
                posted_at=post.posted_at,
                children=[
                    {
                        "media_id": child.get("media_id") or "",
                        "media_type": child.get("media_type") or "",
                    }
                    for child in post.children
                ],
                images=[
                    {"name": name, "content_type": image.content_type} for name, image in images
                ],
            )
            _write_images(saved, images)
    except IntegrityError:
        # 同時に保存した場合も、一意制約で二重保存を防ぐ。
        raise SaveError(_ALREADY_SAVED) from None
    return saved


def unsave(saved: SavedPost) -> None:
    """保存を解除し、ダウンロードした画像も消す。"""
    directory = _images_dir(saved)
    saved.delete()
    shutil.rmtree(directory, ignore_errors=True)


def saved_image(saved: SavedPost, name: str) -> tuple[bytes, str] | None:
    """保存した画像の中身と Content-Type。記録にない名前やファイルがないときは None。"""
    # URL の name をそのままパスにつながず、記録した名前だけを読む（パストラバーサルを防ぐ）。
    image = next((image for image in saved.images if image["name"] == name), None)
    if image is None:
        return None
    try:
        return (_images_dir(saved) / image["name"]).read_bytes(), image["content_type"]
    except FileNotFoundError:
        return None


def _download_images(post: Post, downloader: ImageDownloader) -> list[tuple[str, DownloadedImage]]:
    """カードに表示する画像（1 枚目と子メディア）を順にダウンロードする。"""
    targets = [
        (COVER_IMAGE_NAME, _preview_url(post.media_type, post.media_url, post.thumbnail_url))
    ]
    targets += [
        (
            child_image_name(index),
            _preview_url(
                child.get("media_type") or "",
                child.get("media_url") or "",
                child.get("thumbnail_url") or "",
            ),
        )
        for index, child in enumerate(post.children)
    ]
    images = []
    for name, url in targets:
        if not url:
            continue
        try:
            images.append((name, downloader.download(url)))
        except ImageDownloadError:
            # 期限切れ（403）などは、取得し直してまで取りに行かない。
            continue
    return images


def _preview_url(media_type: str, media_url: str, thumbnail_url: str) -> str:
    """カードに表示する画像の URL。動画はサムネイルにする（画面の previewImageUrl と同じ規則）。"""
    if media_type == "VIDEO":
        return thumbnail_url
    return media_url or thumbnail_url


def _images_dir(saved: SavedPost) -> Path:
    return Path(settings.SAVED_IMAGES_DIR) / str(saved.pk)


def _write_images(saved: SavedPost, images: list[tuple[str, DownloadedImage]]) -> None:
    directory = _images_dir(saved)
    # 同じ id の古いファイルが残っていても混ざらないよう、作り直す。
    shutil.rmtree(directory, ignore_errors=True)
    if not images:
        return
    try:
        directory.mkdir(parents=True)
        for name, image in images:
            (directory / name).write_bytes(image.content)
    except OSError:
        shutil.rmtree(directory, ignore_errors=True)
        raise
