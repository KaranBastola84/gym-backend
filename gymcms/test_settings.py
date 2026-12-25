import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv

# Load the local .env first so its database settings are used;
# setdefault only fills values that are still missing (for example in CI).
load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)

os.environ.setdefault("DJANGO_SECRET_KEY", "test-secret-key")
os.environ.setdefault("DB_NAME", "test")
os.environ.setdefault("DB_USER", "test")
os.environ.setdefault("DB_PASSWORD", "test")
os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "5432")
os.environ["DJANGO_DEBUG"] = "1"

from .settings import *  # noqa: E402

DATABASES["default"]["TEST"] = {
    "NAME": os.environ.get("TEST_DB_NAME", "test_gymcms"),
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

MEDIA_ROOT = tempfile.mkdtemp(prefix="gymcms-test-media-")

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.dummy.DummyCache",
    }
}
