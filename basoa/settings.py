import os

DEBUG = os.environ.get("DJANGO_DEBUG") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("Set DJANGO_SECRET_KEY or enable DJANGO_DEBUG for local development.")
    SECRET_KEY = "local-development-only-basoa"

def env_list(name, default=""):
    return [value.strip() for value in os.environ.get(name, default).split(",") if value.strip()]


ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
# Render supplies the actual hostname, which can differ from the service name.
if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
ROOT_URLCONF = "basoa.urls"
WSGI_APPLICATION = "basoa.wsgi.application"
INSTALLED_APPS = [
    "basoa.admin.BasoaAdminConfig", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "django.contrib.gis",
    "rest_framework", "drf_spectacular", "trails", "basoa.catalogue",
    "django_otp", "django_otp.plugins.otp_totp", "django_otp.plugins.otp_static",
]
TRUST_INGRESS_CLIENT_IP = bool(os.environ.get("RENDER_EXTERNAL_HOSTNAME"))

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "trails.api.rate_limit.PublicApiRateLimit",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
DATABASES = {"default": {
    "ENGINE": "django.contrib.gis.db.backends.postgis",
    # Existing local databases retain their name; hosted names come from PGDATABASE.
    "NAME": os.environ.get("PGDATABASE", "weekend_hikes"),
    "USER": os.environ.get("PGUSER", ""),
    "PASSWORD": os.environ.get("PGPASSWORD", ""),
    "HOST": os.environ.get("PGHOST", "localhost"),
    "PORT": os.environ.get("PGPORT", "5432"),
}}
if os.environ.get("PGSSLMODE"):
    DATABASES["default"]["OPTIONS"] = {"sslmode": os.environ["PGSSLMODE"]}

for setting in ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH"):
    if setting in os.environ:
        globals()[setting] = os.environ[setting]
OTP_TOTP_ISSUER = "Basoa"

TIME_ZONE = "Europe/Madrid"
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = os.environ.get("DJANGO_STATIC_ROOT", "staticfiles")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

OPEN_METEO_ENABLED = os.environ.get("OPEN_METEO_ENABLED", "1") == "1"

REST_FRAMEWORK = {"DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema"}
SPECTACULAR_SETTINGS = {"TITLE": "Basoa API", "VERSION": "1.0.0"}

CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:4321,http://127.0.0.1:4321" if DEBUG else "")

# Enable only behind the trusted HTTPS ingress used by the deployment.
if os.environ.get("DJANGO_TRUST_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
