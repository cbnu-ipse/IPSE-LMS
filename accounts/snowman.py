"""Winter theme crew selector: the most recently active members come first.

- Only authenticated users see real member nicknames and profile photos.
  Logged-out visitors see nameless pixel characters only.
- Uses Student.nickname only (never username / student number).
- Filters to active, non-bot, verified club members with a nickname who were seen within ACTIVE_WITHIN,
  ordered by their most recent activity, newest first.
- "Recent activity" is the later of the last login and the last attendance check-in. last_login alone is not enough:
  it only changes when someone actually logs in, so a member whose session simply stays valid can be online today
  with a login date from weeks ago (Django does not store a per-visit "last seen").
"""
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Max
from django.utils import timezone

CREW_SIZE = 4
POOL_SIZE = 60
ACTIVE_WITHIN = timedelta(days=45)
POOL_TTL = 120
CACHE_KEY = "snowman:pool"
NAME_CHARS = 12


def _load_pool():
    from .models import User

    rows = (
        User.objects.filter(is_active=True, is_bot=False, student__is_verified=True)
        .exclude(student__nickname="")
        .select_related("student")
        .annotate(last_checkin=Max("attendances__created_at"))
    )
    cutoff = timezone.now() - ACTIVE_WITHIN
    seen = []
    for user in rows:               # 후보는 동아리원 수 정도라 파이썬에서 '로그인과 출석 중 더 최근 시각'으로 정렬한다 (DB마다 NULL 처리가 달라 Greatest를 쓰지 않는다)
        moments = [t for t in (user.last_login, user.last_checkin) if t]
        if moments and max(moments) >= cutoff:
            seen.append((max(moments), user))
    seen.sort(key=lambda pair: pair[0], reverse=True)
    pool = []
    for _, user in seen[:POOL_SIZE]:
        has_photo = bool(user.picture) and user.picture.name and not user.picture.name.endswith("default.png")
        pool.append({
            "name": user.student.nickname.strip()[:NAME_CHARS],
            "photo": user.get_picture() if has_photo else "",
        })
    return [p for p in pool if p["name"]]


def pool():
    return cache.get_or_set(CACHE_KEY, _load_pool, POOL_TTL)


def crew(authenticated, count=CREW_SIZE):
    """Return the `count` most recently active members [{name, photo}], newest first, padded with nameless entries."""
    kids = list(pool()[:count]) if authenticated else []
    return kids + [{"name": "", "photo": ""} for _ in range(count - len(kids))]
