import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# En production, ces valeurs viennent de variables d'environnement (jamais écrites en dur)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "cle-de-dev-a-ne-pas-utiliser-en-prod")
DEBUG = os.environ.get("DJANGO_DEBUG", "false").lower() == "true"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = ["core"]
MIDDLEWARE = ["django.middleware.common.CommonMiddleware"]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}
}

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Douala"
USE_TZ = True
