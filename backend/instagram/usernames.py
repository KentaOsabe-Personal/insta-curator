import re
from urllib.parse import urlparse

# Instagram のユーザー名: 英数字・ピリオド・アンダースコア、30文字以内
_USERNAME_PATTERN = re.compile(r"^[a-z0-9._]{1,30}$")


class InvalidUsernameError(ValueError):
    pass


def _instagram_url_path(value: str) -> str | None:
    """Instagram の URL ならパスを返し、それ以外（ユーザー名や別のサイトの URL）なら None を返す。"""
    try:
        parsed = urlparse(value if "://" in value else f"https://{value}")
    except ValueError:
        return None
    host = parsed.hostname or ""
    if host == "instagram.com" or host.endswith(".instagram.com"):
        return parsed.path
    return None


def normalize_username(raw: str) -> str:
    """`@name`、`name`、プロフィール URL のいずれからもユーザー名を取り出して正規化する。

    取り出した値は Graph API の fields 式へ埋め込むため、許可文字以外は必ず拒否する。
    """
    value = raw.strip()
    url_path = _instagram_url_path(value)
    if url_path is not None:
        segments = [segment for segment in url_path.split("/") if segment]
        value = segments[0] if segments else ""
    value = value.removeprefix("@").lower()

    if not _USERNAME_PATTERN.fullmatch(value):
        raise InvalidUsernameError(
            "ユーザー名は英数字・ピリオド・アンダースコアの30文字以内で入力してください。"
        )
    return value
