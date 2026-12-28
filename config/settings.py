import os
import sys
import time
from decouple import config, Csv

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = config("SECRET_KEY")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = config("DEBUG", default=True, cast=bool)

# django.template.context_processors.debug 가 debug=True 를 주입하려면 INTERNAL_IPS 필요
if DEBUG:
    INTERNAL_IPS = ["127.0.0.1", "::1"]

# 어드민 페이지 경로 설정 (개발 환경: 'admin/', 배포 환경: .env의 ADMIN_PATH 또는 자동 생성)
if DEBUG:
    ADMIN_PATH = config("ADMIN_PATH", default="admin")
else:
    import secrets
    ADMIN_PATH = config("ADMIN_PATH", default=None)
    if not ADMIN_PATH:
        # 무작위 문자열 생성
        random_path = secrets.token_urlsafe(16)
        env_file_path = os.path.join(BASE_DIR, ".env")
        if os.path.exists(env_file_path):
            try:
                with open(env_file_path, "a") as f:
                    f.write(f"\n# Auto-generated Admin Path for Production\nADMIN_PATH={random_path}\n")
                ADMIN_PATH = random_path
            except Exception:
                ADMIN_PATH = random_path
        else:
            ADMIN_PATH = random_path

ADMIN_PATH = ADMIN_PATH.strip("/") + "/"

# .env에서 ALLOWED_HOSTS를 콤마(,) 단위로 읽어오도록 개선 (보안 및 유연성 향상)
ALLOWED_HOSTS = config(
    "ALLOWED_HOSTS", 
    default=".cbnu-ipse.co.kr, cbnu-ipse.co.kr, 10.255.81.163, 127.0.0.1, .localhost, localhost, 192.168.0.8, 192.168.206.128", 
    cast=Csv()
)

# 서브도메인(예: judge) 허용을 위해 ALLOWED_HOSTS 자동 확장
_raw_hosts = list(ALLOWED_HOSTS)
for host in _raw_hosts:
    host_stripped = host.strip()
    # IP 주소가 아니고 점(.)으로 시작하지 않는 도메인에 대해 와일드카드 서브도메인(.domain.com) 추가
    if host_stripped and not host_stripped.startswith('.'):
        # IP 주소인지 판별 (간단히 모든 글자가 숫자나 온점으로만 구성되지 않았는지 확인)
        is_ip = all(c.isdigit() or c == '.' for c in host_stripped)
        if not is_ip:
            dot_host = f".{host_stripped}"
            if dot_host not in ALLOWED_HOSTS:
                ALLOWED_HOSTS.append(dot_host)

CSRF_TRUSTED_ORIGINS = [
    # 프로덕션
    "https://cbnu-ipse.co.kr",
    "https://www.cbnu-ipse.co.kr",
    "https://game.cbnu-ipse.co.kr",
    "https://judge.cbnu-ipse.co.kr",
    # 로컬 개발
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://*.lvh.me:8000",
    "http://lvh.me:8000",
]


# change the default user models to our custom model
AUTH_USER_MODEL = "accounts.User"

# Application definition
# NOTE: daphne must be first in INSTALLED_APPS to override manage.py runserver
# with an ASGI-compatible server (required for WebSocket support in development).
# channels-redis is used in production; InMemoryChannelLayer is used locally.
DJANGO_APPS = [
    "daphne",  # ASGI server — must be first (channels 4.x 에서 WebSocket runserver 지원)
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "django_filters",
    "dbbackup",
    "channels",  # WebSocket / ASGI 채널 레이어
]

# Custom apps (IPSE LMS 핵심 모듈들)
PROJECT_APPS = [
    "core.apps.CoreConfig",
    "accounts.apps.AccountsConfig",
    "course.apps.CourseConfig",
    "quiz.apps.QuizConfig",
    "contest.apps.ContestConfig",
    "problems.apps.ProblemsConfig",
    "community.apps.CommunityConfig",
    "ranking.apps.RankingConfig",
    "compiler.apps.CompilerConfig",
    "schedules.apps.SchedulesConfig",
    "game.apps.GameConfig",
    "mypage.apps.MypageConfig",
    "assistant.apps.AssistantConfig",
]

# Combine all apps
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + PROJECT_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
PARENT_HOST = config("PARENT_HOST", default="lvh.me:8000" if DEBUG else "cbnu-ipse.co.kr")

# 서브도메인(judge, game 등)에서도 세션/CSRF 쿠키를 공유하기 위해 쿠키 도메인을 루트 도메인으로 설정
_cookie_domain_host = PARENT_HOST.split(":")[0]  # 포트 제거
CSRF_COOKIE_DOMAIN = f".{_cookie_domain_host}"
SESSION_COOKIE_DOMAIN = f".{_cookie_domain_host}"

# Nginx / Cloudflare 뒤에서 HTTPS 식별을 위한 설정
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

LOGIN_URL = "/accounts/login/"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [os.path.join(BASE_DIR, "templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.active_recruitments",
                "core.context_processors.vapid_settings",
                "core.context_processors.site_section",
                "core.context_processors.ai_cost",
                "core.context_processors.ai_usage",
                "game.context_processors.pending_season_reward",
                "game.context_processors.static_version",
                "accounts.context_processors.treat_event",
                "accounts.context_processors.winter_theme",
                "accounts.context_processors.currency_grants",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Django Channels — 채널 레이어 설정
# 프로덕션: REDIS_URL 환경변수 설정 시 Redis 사용 (멀티 프로세스 브로드캐스트)
# 로컬 개발: REDIS_URL 미설정 시 InMemoryChannelLayer 폴백 (단일 프로세스 테스트용)
_redis_url = config("REDIS_URL", default="")
if _redis_url:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [{
                    "address": _redis_url,
                    "health_check_interval": 20,
                    # Must exceed channels_redis brpop_timeout (5s): each consumer blocks
                    # on BZPOPMIN for up to 5s, so an equal socket timeout kills idle sockets.
                    "socket_timeout": 15,
                    "socket_connect_timeout": 5,
                    "retry_on_timeout": True,
                }],
            },
        }
    }
else:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        }
    }

# Database
# DATABASE_URL 환경변수가 있으면 PostgreSQL, 없으면 로컬 SQLite 사용
def _db_config(url_env_var, sqlite_filename):
    url = config(url_env_var, default="")
    if url:
        import urllib.parse
        u = urllib.parse.urlparse(url)
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": u.path.lstrip("/"),
            "USER": u.username,
            "PASSWORD": u.password,
            "HOST": u.hostname,
            "PORT": u.port or 5432,
        }
    return {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.path.join(BASE_DIR, sqlite_filename),
    }


DATABASES = {
    "default": _db_config("DATABASE_URL", "db.sqlite3"),
    "beta_judge": _db_config("JUDGE_DATABASE_URL", "judge.sqlite3"),
}
DATABASE_ROUTERS = ["config.db_router.JudgeRouter"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ko-kr"
TIME_ZONE = "Asia/Seoul"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [os.path.join(BASE_DIR, "static")]
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"
# 정적 파일 이름에 해시가 붙지 않아(아래 STORAGES가 일반 StaticFilesStorage) 배포 후에도 브라우저가
# 예전 JS를 캐시해 쓰는 일이 있다. 서버가 시작될 때마다 바뀌는 값을 ?v=로 붙여 새로 받게 한다.
STATIC_VERSION = str(int(time.time()))

MEDIA_URL = "/media/"
MEDIA_ROOT = os.path.join(BASE_DIR, "media")

EMAIL_BACKEND = config("EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = config("EMAIL_HOST", default="smtp.gmail.com")
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=True, cast=bool)
EMAIL_USE_SSL = config("EMAIL_USE_SSL", default=False, cast=bool)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_FROM_ADDRESS = config("EMAIL_FROM_ADDRESS", default="noreply@ipse.ac.kr")
EMAIL_TIMEOUT = config("EMAIL_TIMEOUT", default=30, cast=int)
DEFAULT_FROM_EMAIL = EMAIL_FROM_ADDRESS

# 채점 실행기 (judge_runner 컨테이너). 비어 있으면 채점 작업은 실행기가 생길 때까지 대기열에 남는다.
JUDGE_RUNNER_URL = config("JUDGE_RUNNER_URL", default="")
JUDGE_TIME_LIMIT_MS = config("JUDGE_TIME_LIMIT_MS", default=2000, cast=int)
JUDGE_MEMORY_MB = config("JUDGE_MEMORY_MB", default=256, cast=int)

# ── AI (core/ai.py) ─────────────────────────────────────────────────────
OPENAI_API_KEY = config("OPENAI_API_KEY", default="")
# 예전 설정 이름 — 아래 작업별 모델의 기본값으로만 쓴다
MYPAGE_CHAT_MODEL = config("MYPAGE_CHAT_MODEL", default="gpt-5.5")
ASSISTANT_CHAT_MODEL = config("ASSISTANT_CHAT_MODEL", default="gpt-5.5")
# 공급자: 키가 있는 곳만 쓴다. Gemini·Claude는 OpenAI SDK와 호환되는 주소로 부르므로 새 패키지가 필요 없다.
# 작업에 지정된 공급자의 키가 없으면 OpenAI(MYPAGE_CHAT_MODEL)로 대신 부른다 — 키를 넣기 전까지는 예전과 똑같이 동작.
# 테스트는 로컬 .env의 키와 무관하게 늘 같은 경로(OpenAI 대체)를 타도록 Gemini·Claude 키를 비운다
_TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"
GEMINI_API_KEY = "" if _TESTING else config("GEMINI_API_KEY", default="")
ANTHROPIC_API_KEY = "" if _TESTING else config("ANTHROPIC_API_KEY", default="")
AI_PROVIDERS = {
    "openai": {"key": OPENAI_API_KEY, "base_url": None},
    # GEMINI_BACKEND=studio(기본): Gemini API (AI Studio 키)의 OpenAI 호환 주소. 스트리밍·생각 여유분·잘림 재시도는 core/ai.py가 처리한다.
    # vertex: Google Cloud Agent Platform 네이티브 API (Agent Platform 전용 키, core/vertex.py). 예전 방식이며 키 종류에 맞춰 고른다.
    "gemini": ({"key": GEMINI_API_KEY, "base_url": None, "native": "vertex"}
               if config("GEMINI_BACKEND", default="studio").strip().lower() == "vertex" else
               {"key": GEMINI_API_KEY, "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/"}),
    "anthropic": {"key": ANTHROPIC_API_KEY, "base_url": "https://api.anthropic.com/v1/"},
}
# 작업별 (공급자, 모델). 환경변수로 하나씩 바꿀 수 있다: AI_PROVIDER_<작업>, AI_MODEL_<작업>
#   기본은 모두 Gemini (gemini-3.5-flash-lite). 작업별로 환경변수로 openai·anthropic으로 바꿀 수 있다
_AI_TASK_DEFAULTS = {
    "chat": ("gemini", "gemini-3.5-flash-lite"),                 # 챗봇 답변 (도구 호출)
    "chat_compact": ("gemini", "gemini-3.5-flash-lite"),         # 긴 대화 압축
    "summary": ("gemini", "gemini-3.5-flash-lite"),              # 자료 요약
    "ocr": ("gemini", "gemini-3.5-flash-lite"),  # 이미지 자료 글자 읽기
    "question": ("gemini", "gemini-3.5-flash-lite"),  # 복습 문제 생성
    "grading": ("gemini", "gemini-3.5-flash-lite"),  # 단답·서술형 채점
    "classify": ("gemini", "gemini-3.5-flash-lite"),        # 자료 주제 분류
    "course_readiness": ("gemini", "gemini-3.5-flash-lite"),  # (더 이상 쓰지 않음)
    "course_outline": ("gemini", "gemini-3.5-flash-lite"),  # 강의 목차
    "course_chapter": ("gemini", "gemini-3.5-flash-lite"),  # 강의 챕터 본문
    "exam_style": ("gemini", "gemini-3.5-flash-lite"),      # 족보에서 교수 출제 스타일 뽑기
    "mock_exam": ("gemini", "gemini-3.5-flash-lite"),       # 모의 출제
    "concepts": ("gemini", "gemini-3.5-flash-lite"),        # 수업 자료 요약의 개념 태그
    "exam_analysis": ("gemini", "gemini-3.5-flash-lite"),   # 족보를 문제 단위로 분석(유형·개념)
    "cram_note": ("gemini", "gemini-3.5-flash-lite"),       # 요약 노트 내용
    "doctype_rules": ("gemini", "gemini-3.5-flash-lite"),   # 자료 구분(족보/수업 자료) 판단 규칙값 정리 (mypage/doctype.py)
    "scope": ("gemini", "gemini-3.5-flash-lite"),            # 추가 요청이 정한 범위에 맞는 소제목 고르기 (mypage/scope.py)
    "assignment": ("gemini", "gemini-3.6-flash"),            # 과제 풀이 (mypage/ai.py generate_solution) — 풀이 품질이 중요해 lite보다 큰 모델을 쓴다. AI_MODEL_ASSIGNMENT로 바꾼다
    "answer_scan": ("gemini", "gemini-3.5-flash-lite"),      # 손으로 푼 답안 사진 읽기 (mypage/answer_scan.py) — 손글씨가 잘 안 읽히면 AI_MODEL_ANSWER_SCAN으로 상위 모델 지정
}
AI_TASK_DEFAULTS = _AI_TASK_DEFAULTS


def _env_or_default(name, default):
    """환경변수가 없거나 `AI_MODEL_X=`처럼 비어 있으면 기본값 (빈 값이 모델 이름으로 쓰이는 것을 막는다)."""
    return (config(name, default="") or "").strip() or default


AI_TASK_PROVIDERS = {t: _env_or_default(f"AI_PROVIDER_{t.upper()}", d[0]) for t, d in _AI_TASK_DEFAULTS.items()}
AI_MODELS = {t: _env_or_default(f"AI_MODEL_{t.upper()}", d[1]) for t, d in _AI_TASK_DEFAULTS.items()}
# AI를 한 번 쓸 때 드는 크레딧(User.credits, accounts/credits.py). 강의자만 크레딧 없이 쓴다.
# 요약은 조각(AI_LIMIT_SUMMARY_CHUNK_CHARS 글자)마다 받는다. 0이면 무료. 환경변수 AI_COST_<작업>으로 바꾼다
AI_CREDIT_COSTS = {
    "chat": config("AI_COST_CHAT", default=2, cast=int),
    "summary": config("AI_COST_SUMMARY", default=1, cast=int),
    "question": config("AI_COST_QUESTION", default=7, cast=int),
    "grading": config("AI_COST_GRADING", default=3, cast=int),
    "ocr": config("AI_COST_OCR_PER_MB", default=1, cast=int),      # 이미지 글자 읽기: 파일 크기 1MB(올림)당
    "mock_exam": config("AI_COST_MOCK_EXAM", default=25, cast=int),  # 모의 출제 1회 (고른 수업 자료 요약 + 문항 10개)
    "cram_note": config("AI_COST_CRAM_NOTE", default=3, cast=int),
    "assignment": config("AI_COST_ASSIGNMENT", default=15, cast=int),   # 과제 풀이 1회 (자료 한 개)
    "answer_scan": config("AI_COST_ANSWER_SCAN", default=5, cast=int),   # 손으로 푼 답안 사진 한 장을 읽는 예상 사용량  # 요약 노트 1장(고른 자료 수와 무관)
}
if _TESTING:   # 테스트의 일반 사용자는 크레딧이 0이다 — 크레딧을 보는 테스트가 override_settings로 비용을 직접 정한다
    AI_CREDIT_COSTS = {task: 0 for task in AI_CREDIT_COSTS}
# 동시에 몰리는 업로드 대비 상한 (core/concurrency.py): AI 백그라운드 작업 / 파일 글자 뽑기 / 한 사람이 동시에 처리 중일 수 있는 자료 수
BACKGROUND_AI_CONCURRENCY = config("BACKGROUND_AI_CONCURRENCY", default=4, cast=int)
EXTRACT_CONCURRENCY = config("EXTRACT_CONCURRENCY", default=2, cast=int)
MAX_PROCESSING_PER_USER = config("MAX_PROCESSING_PER_USER", default=5, cast=int)
# 한 번에 지급할 수 있는 재화 상한 (오입력 방지, 지급 권한자·관리자 모두 적용)
# Secret code that opens the closed games for one session, for testing. Empty = disabled (game/closed.py)
PLAYGROUND_SECRET_CODE = config("PLAYGROUND_SECRET_CODE", default="")

CURRENCY_GRANT_MAX = {
    "leaf": config("CURRENCY_GRANT_MAX_LEAF", default=1000, cast=int),
    "credit": config("CURRENCY_GRANT_MAX_CREDIT", default=500, cast=int),
}
AI_LIMIT_SUMMARY_CHUNK_CHARS = config("AI_LIMIT_SUMMARY_CHUNK_CHARS", default=4000, cast=int)   # 요약 크레딧 단위: 이 글자 수마다 AI_COST_SUMMARY (작을수록 비용이 세밀하게 늘어난다)
AI_LIMIT_SUMMARY_WINDOW_CHARS = config("AI_LIMIT_SUMMARY_WINDOW_CHARS", default=12000, cast=int)  # 요약을 한 번에 부르는 글자 수 (클수록 문맥이 이어지고 중복이 줄지만 덜 자세해진다)
# 테스트 실행 중에는 실제 AI API를 절대 부르지 않는다 (core.ai._client가 막는다 — 테스트는 _client를 가짜로 바꿔 쓴다)
# AI 주간 사용 한도 (core/usage.py): 매주 월요일 0시(KST)에 초기화. 사용량은 호출 토큰을 모델 단가로 환산한 점수(1점 = AI_POINT_USD달러)로 센다
AI_WEEKLY_LIMIT_POINTS = config("AI_WEEKLY_LIMIT_POINTS", default=300, cast=int)
AI_POINT_USD = config("AI_POINT_USD", default=0.00177, cast=float)
AI_MODEL_PRICES = {                 # (입력, 출력, 캐시 입력) 100만 토큰당 달러
    "gemini-3.6-flash": (1.50, 7.50, 0.15),
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.03),
}
AI_DEFAULT_PRICE = (1.50, 7.50, 0.15)
AI_THINKING_ALLOWANCE = config("AI_THINKING_ALLOWANCE", default=2000, cast=int)   # Gemini가 '생각'에 쓸 토큰 여유 (출력 상한에 포함되므로 작업별 상한에 더한다)
AI_BLOCK_NETWORK = len(sys.argv) > 1 and sys.argv[1] == "test"
SERVER_EMAIL = EMAIL_FROM_ADDRESS

PASSWORD_RESET_TIMEOUT = config("PASSWORD_RESET_TIMEOUT", default=86400, cast=int)

X_FRAME_OPTIONS = "SAMEORIGIN"

LOGIN_REDIRECT_URL = "/introduce/"
LOGOUT_REDIRECT_URL = "/"

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {"format": "%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s"}
    },
    "handlers": {
        "console": {"level": "INFO", "class": "logging.StreamHandler", "formatter": "verbose"}
    },
    "root": {"level": "INFO", "handlers": ["console"]},
}

STUDENT_ID_PREFIX = config("STUDENT_ID_PREFIX", default="ugr")
LECTURER_ID_PREFIX = config("LECTURER_ID_PREFIX", default="lec")

# 🔔 VAPID (Web Push) 설정 및 자동 생성 로직
VAPID_PUBLIC_KEY = config("VAPID_PUBLIC_KEY", default="")
VAPID_PRIVATE_KEY = config("VAPID_PRIVATE_KEY", default="")
VAPID_CLAIM_EMAIL = config("EMAIL_FROM_ADDRESS", default="mailto:admin@cbnu-ipse.co.kr")
if VAPID_CLAIM_EMAIL and not VAPID_CLAIM_EMAIL.startswith("mailto:"):
    VAPID_CLAIM_EMAIL = f"mailto:{VAPID_CLAIM_EMAIL}"

if not VAPID_PUBLIC_KEY or not VAPID_PRIVATE_KEY:
    try:
        from cryptography.hazmat.primitives.asymmetric import ec
        import base64
        
        # ECDSA secp256r1 (prime256v1) 키 생성
        private_key = ec.generate_private_key(ec.SECP256R1())
        
        # Private key 바이트 변환
        private_num = private_key.private_numbers().private_value
        private_bytes = private_num.to_bytes(32, byteorder='big')
        
        # Public key 바이트 변환 (uncompressed format: \x04 접두사 + X좌표 + Y좌표)
        public_numbers = private_key.public_key().public_numbers()
        x_bytes = public_numbers.x.to_bytes(32, byteorder='big')
        y_bytes = public_numbers.y.to_bytes(32, byteorder='big')
        public_bytes = b'\x04' + x_bytes + y_bytes
        
        # URL-safe Base64 인코딩 (패딩 문자 '=' 제거)
        vapid_private = base64.urlsafe_b64encode(private_bytes).decode('utf-8').rstrip('=')
        vapid_public = base64.urlsafe_b64encode(public_bytes).decode('utf-8').rstrip('=')
        
        # .env 파일에 저장하여 다음 구동 시 재사용하도록 처리
        env_file_path = os.path.join(BASE_DIR, ".env")
        if os.path.exists(env_file_path):
            try:
                with open(env_file_path, "a") as f:
                    f.write(f"\n# Auto-generated VAPID Keys for Web Push\nVAPID_PUBLIC_KEY={vapid_public}\nVAPID_PRIVATE_KEY={vapid_private}\n")
            except Exception:
                pass
                
        VAPID_PUBLIC_KEY = vapid_public
        VAPID_PRIVATE_KEY = vapid_private
    except Exception:
        pass

# Trigger reload to pick up ALLOWED_HOSTS update (with .lvh.me) in .env

# 🗄️ 데이터베이스 및 미디어 백업 설정 (django-dbbackup)
# django-dbbackup 5.x+ version uses STORAGES setting format
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
    "dbbackup": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": os.path.join(BASE_DIR, "backups"),
        },
    },
}
# 이 신뢰도(0~100) 미만인 사용자의 족보는 출제 스타일·통계 학습에 쓰지 않는다 (accounts/trust.py). 강의자는 항상 100
TRUST_MIN_TO_LEARN = config("TRUST_MIN_TO_LEARN", default=40, cast=int)

# 족보에서 뽑는 출제 스타일 지시문(ExamStyle.guidelines)의 최대 글자 수. 길수록 문제 출제 프롬프트마다 토큰이 늘어난다 (mypage/exam.py)
AI_EXAM_ORIGINAL_CHARS = config("AI_EXAM_ORIGINAL_CHARS", default=24000, cast=int)   # 모의 출제: 고른 자료의 원문 합이 이 글자 수 안이면 요약 대신 원문으로 출제 (0이면 항상 요약, 클수록 정확하지만 토큰이 더 든다)
# 요약 노트 본문 글꼴 파일 (이서윤체). OFL이 아니라 저장소에는 없고 서버에 둔다 — 파일이 없으면 나눔명조로 그린다 (mypage/notefont.py)
NOTE_FONT_PATH = config("NOTE_FONT_PATH", default=os.path.join(str(BASE_DIR), "private_fonts", "LeeSeoyun.ttf"))
AI_STYLE_MAX_CHARS = config("AI_STYLE_MAX_CHARS", default=6000, cast=int)
