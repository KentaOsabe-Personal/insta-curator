import os
import tempfile
from pathlib import Path

# テストでは実トークンを持ち込まず、外部 API を呼ばない。
os.environ["IG_USER_ID"] = ""
os.environ["IG_ACCESS_TOKEN"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""

from .settings import *  # noqa: F403
from .settings import DATABASES, STORAGES

# テストも本番と同じ MySQL で動かす。テストは開発用 DB とは別の test_ から始まる DB を作って使い、
# 終わったら消す。文字コードと照合順序は、MySQL のイメージが作る開発用 DB に合わせる。
_TEST_DATABASE_NAME = f"test_{DATABASES['default']['NAME']}"
DATABASES = {
    "default": {
        **DATABASES["default"],
        "TEST": {
            "NAME": _TEST_DATABASE_NAME,
            "CHARSET": "utf8mb4",
            "COLLATION": "utf8mb4_0900_ai_ci",
        },
    }
}

# テストが作業ツリーに画像を書かず、S3 にもつながないようにする。保存のテストは、さらにテストごとに
# 一時ディレクトリへ差し替える。
SAVED_IMAGES_DIR = Path(tempfile.gettempdir()) / "insta-curator-test-saved-images"
STORAGES = {
    **STORAGES,
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": SAVED_IMAGES_DIR, "allow_overwrite": True},
    },
}
