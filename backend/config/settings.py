import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    return int(value) if value else default


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or "dev-only-insecure-secret-key"
DEBUG = _env_bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "rest_framework",
    "health",
    "instagram",
]

MIDDLEWARE = [
    # Host を確かめる CommonMiddleware より前に置く（health/middleware.py）。
    "health.middleware.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "HOST": os.environ.get("MYSQL_HOST", "db"),
        "PORT": os.environ.get("MYSQL_PORT", "3306"),
        "NAME": os.environ.get("MYSQL_DATABASE", "insta_curator"),
        "USER": os.environ.get("MYSQL_USER", "insta_curator"),
        "PASSWORD": os.environ.get("MYSQL_PASSWORD", ""),
        "OPTIONS": {
            "charset": "utf8mb4",
            # Aurora Serverless v2 は 0 ACU で止まっていると、接続を受けてから再開する。再開には
            # ふつう約 15 秒、24 時間を超えて止まっていると 30 秒以上かかるので、それより長く待つ。
            "connect_timeout": _env_int("MYSQL_CONNECT_TIMEOUT_SECONDS", 60),
            # Aurora MySQL の既定の sql_mode は strict でなく、長すぎる値などが黙って切り詰められる。
            # 接続ごとに、ローカルの MySQL 8.4 の既定と同じ値にそろえる。
            "init_command": (
                "SET sql_mode='ONLY_FULL_GROUP_BY,STRICT_TRANS_TABLES,NO_ZERO_IN_DATE,"
                "NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION'"
            ),
        },
        # 接続はリクエストごとに閉じる（既定の 0 のまま）。開きっぱなしだと Aurora が止まらない。
        "CONN_MAX_AGE": 0,
    }
}

# Aurora MySQL 8.4 は TLS の接続しか受けない（require_secure_transport が既定で ON）。
# MYSQL_SSL_CA に CA の証明書を指定したとき（AWS の本番用イメージ）は TLS でつなぎ、サーバーの証明書と
# ホスト名を確かめる。指定しないとき（ローカルの compose とテスト）は今までどおり TLS を求めない。
MYSQL_SSL_CA = os.environ.get("MYSQL_SSL_CA", "").strip()
if MYSQL_SSL_CA:
    DATABASES["default"]["OPTIONS"].update(
        {"ssl_mode": "VERIFY_IDENTITY", "ssl": {"ca": MYSQL_SSL_CA}}
    )

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "ja"
TIME_ZONE = "Asia/Tokyo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

# ローカル専用の個人ツールのため、認証は持たない（compose で 127.0.0.1 にのみ公開する）。
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "UNAUTHENTICATED_USER": None,
}

# アプリのログ（抽出に使ったトークン数など）を INFO から標準エラーに出す。docker compose logs で見る。
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"instagram": {"handlers": ["console"], "level": "INFO"}},
}

# Instagram Graph API（Business Discovery）
IG_USER_ID = os.environ.get("IG_USER_ID", "").strip()
IG_ACCESS_TOKEN = os.environ.get("IG_ACCESS_TOKEN", "").strip()
IG_GRAPH_API_VERSION = os.environ.get("IG_GRAPH_API_VERSION", "").strip() or "v27.0"
IG_GRAPH_API_BASE_URL = "https://graph.facebook.com"
IG_MEDIA_LIMIT = _env_int("IG_MEDIA_LIMIT", 12)
IG_MIN_FETCH_INTERVAL_MINUTES = _env_int("IG_MIN_FETCH_INTERVAL_MINUTES", 30)
IG_HTTP_TIMEOUT_SECONDS = 15.0

# キャプションからの場所の抽出（Anthropic API）。キーが空のときはダミーの抽出（デモモード）で動く。
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
CAPTION_EXTRACTION_MODEL = "claude-haiku-5-5"
# 抽出の API は 1 回で最大 10 件を同期で抽出する。全件がタイムアウトしても、抽出中の行が拾い直される
# 10 分（caption_extractions.STALE_AFTER）より前に終わるようにする。SDK の自動のやり直しは
# 429 の retry-after で最大 60 秒待つことがあり上限が読めないので使わず、失敗した投稿は未抽出に戻して
# 次の機会にやり直す。
CAPTION_EXTRACTION_TIMEOUT_SECONDS = 30.0
CAPTION_EXTRACTION_MAX_RETRIES = 0

# 保存した投稿の画像の保存先。コードは Storage API（default_storage）を通して読み書きし、
# キーは「<保存の id>/<画像の名前>」にする。SAVED_IMAGES_BUCKET を指定したとき（AWS）は S3 に置き、
# 認証情報は ECS のタスクロールから得る。指定しないとき（ローカル）は SAVED_IMAGES_DIR に置く。
# Docker では名前付きボリュームに置き、コンテナを作り直しても残す。
SAVED_IMAGES_DIR = Path(os.environ.get("SAVED_IMAGES_DIR", "").strip() or BASE_DIR / "saved-images")
SAVED_IMAGES_BUCKET = os.environ.get("SAVED_IMAGES_BUCKET", "").strip()
if SAVED_IMAGES_BUCKET:
    _SAVED_IMAGES_STORAGE = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": SAVED_IMAGES_BUCKET,
            "region_name": os.environ.get("AWS_REGION", "").strip() or None,
            # 非公開のバケット。画像はバックエンドが読んで /api/saved/<id>/images/<name> から返す。
            "default_acl": None,
            "querystring_auth": False,
            "file_overwrite": True,
        },
    }
else:
    _SAVED_IMAGES_STORAGE = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        # 同じ名前で保存し直したときに、別の名前を付けず上書きする（S3 と同じ動きにする）。
        "OPTIONS": {"location": SAVED_IMAGES_DIR, "allow_overwrite": True},
    }
STORAGES = {
    "default": _SAVED_IMAGES_STORAGE,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
# これより大きい画像はダウンロードしない（失敗として扱う）。
SAVED_IMAGE_MAX_BYTES = 10 * 1024 * 1024
