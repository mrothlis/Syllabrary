"""Settings for the test suite: debug defaults, so no secret key is needed."""

import os

os.environ.setdefault("DJANGO_DEBUG", "true")
# Tests never read an install's .env settings file.
os.environ.setdefault("SYLLABRARY_ENV_FILE", "")

from .settings import *  # noqa: E402,F401,F403
