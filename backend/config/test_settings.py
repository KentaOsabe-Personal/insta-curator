import os
import tempfile
from pathlib import Path

# テストでは実トークンを持ち込まず、外部 API を呼ばない。
os.environ["IG_USER_ID"] = ""
os.environ["IG_ACCESS_TOKEN"] = ""

from .settings import *  # noqa: E402,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# テストが作業ツリーに画像を書かないようにする。保存のテストは、さらにテストごとに一時ディレクトリへ差し替える。
SAVED_IMAGES_DIR = Path(tempfile.gettempdir()) / "insta-curator-test-saved-images"
