"""겨울 테마의 '부원들이 눈사람을 만든다' 장면에 등장할 부원 뽑기 (templates/includes/snowman.html).

- 로그인한 사용자에게만 실제 부원(닉네임·프로필 사진)이 나온다. 로그인 전 공개 화면에는 이름 없는 캐릭터만 나온다.
- 닉네임이 있는 부원만 쓴다. display_name은 닉네임이 없으면 학번(username)을 돌려주므로 쓰지 않는다 (학번이 화면에 나오면 안 된다).
- 동아리원 인증을 마치고(Student.is_verified) 최근 접속한 활성 계정만, AI 봇은 제외한다. 후보는 잠깐 캐시해 페이지마다 DB를 읽지 않는다.
"""
import random
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

CREW_SIZE = 4
POOL_SIZE = 60
ACTIVE_WITHIN = timedelta(days=45)
POOL_TTL = 600
CACHE_KEY = "snowman:pool"
NAME_CHARS = 12


def _load_pool():
    from .models import User

    rows = (User.objects.filter(is_active=True, is_bot=False, last_login__gte=timezone.now() - ACTIVE_WITHIN, student__is_verified=True)
            .exclude(student__nickname="").select_related("student").order_by("-last_login")[:POOL_SIZE])
    pool = []
    for user in rows:
        has_photo = bool(user.picture) and user.picture.name and not user.picture.name.endswith("default.png")
        pool.append({"name": user.student.nickname.strip()[:NAME_CHARS], "photo": user.get_picture() if has_photo else ""})
    return [p for p in pool if p["name"]]


def pool():
    return cache.get_or_set(CACHE_KEY, _load_pool, POOL_TTL)


def crew(authenticated, count=CREW_SIZE):
    """장면에 나올 캐릭터 count명 [{name, photo}]. 후보가 모자라거나 로그인하지 않았으면 이름 없는 캐릭터로 채운다."""
    kids = random.sample(pool(), min(count, len(pool()))) if authenticated else []
    return kids + [{"name": "", "photo": ""} for _ in range(count - len(kids))]
