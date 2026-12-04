"""Winter theme crew selector ordered by member attendance/login ranking.

- Only authenticated users see real member nicknames and profile photos.
  Logged-out visitors see nameless pixel characters only.
- Uses Student.nickname only (never username / student number).
- Filters to active, non-bot, verified club members who logged in recently,
  ordered by attendance count descending then most recent login.
"""
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count
from django.utils import timezone

CREW_SIZE = 4
POOL_SIZE = 60
ACTIVE_WITHIN = timedelta(days=45)
POOL_TTL = 600
CACHE_KEY = "snowman:pool"
NAME_CHARS = 12


def _load_pool():
    from .models import User

    rows = (
        User.objects.filter(
            is_active=True,
            is_bot=False,
            last_login__gte=timezone.now() - ACTIVE_WITHIN,
            student__is_verified=True,
        )
        .exclude(student__nickname="")
        .select_related("student")
        .annotate(attendance_count=Count("attendances"))
        .order_by("-attendance_count", "-last_login")[:POOL_SIZE]
    )
    pool = []
    for user in rows:
        has_photo = bool(user.picture) and user.picture.name and not user.picture.name.endswith("default.png")
        pool.append({
            "name": user.student.nickname.strip()[:NAME_CHARS],
            "photo": user.get_picture() if has_photo else "",
        })
    return [p for p in pool if p["name"]]


def pool():
    return cache.get_or_set(CACHE_KEY, _load_pool, POOL_TTL)


def crew(authenticated, count=CREW_SIZE):
    """Return top-ranked `count` crew entries [{name, photo}], padded with nameless entries."""
    kids = list(pool()[:count]) if authenticated else []
    return kids + [{"name": "", "photo": ""} for _ in range(count - len(kids))]
