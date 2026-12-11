"""SQLite test settings for geography services that do not require PostGIS."""
SECRET_KEY = "test-only-not-a-secret"
DEBUG = False
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "apps.geography",
]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
MIGRATION_MODULES = {"geography": None}
ROOT_URLCONF = "apps.geography.urls"
USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
