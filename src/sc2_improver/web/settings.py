from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SC2_IMPROVER_DATA_DIR = Path(os.environ.get("SC2_IMPROVER_DATA_DIR", ".sc2-improver-data")).resolve()
SECRET_KEY = "local-only-sc2-improver"
DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]
ROOT_URLCONF = "sc2_improver.web.urls"
MIDDLEWARE = [
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
]
INSTALLED_APPS = []
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": False,
        "OPTIONS": {
            "context_processors": ["django.template.context_processors.request"],
            "builtins": ["sc2_improver.web.template_helpers"],
        },
    }
]
DATABASES = {}
USE_TZ = True
