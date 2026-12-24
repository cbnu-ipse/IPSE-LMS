"""Games closed for legal reasons (betting/payout or chance-based rewards may be judged gambling imitation
under the Game Industry Promotion Act). Their pages, APIs and sockets refuse every request; the lobby
shows them greyed out in tab III. Chips were converted to leaves by migration 0025_close_gambling_games.

For management and testing, an admin or the president can open them for their own session by entering
PLAYGROUND_SECRET_CODE (env var; unlocking is disabled when it is empty). Everyone else stays blocked."""
import hashlib
import time
from functools import wraps

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.utils.crypto import constant_time_compare
from django.views.decorators.http import require_POST

CLOSED_MESSAGE = "운영이 중단된 게임입니다. 보유하던 칩은 낙엽으로 환전되었어요."
SESSION_KEY = "playground_unlock"
UNLOCK_SECONDS = 2 * 60 * 60
MAX_FAILURES = 5
FAILURE_WINDOW = 10 * 60


def can_unlock(user):
    return bool(settings.PLAYGROUND_SECRET_CODE and user and user.is_authenticated and user.is_active
                and (user.is_superuser or user.is_staff or user.is_president))


def _digest():
    """Stored in the session, so changing the code closes every unlocked session."""
    return hashlib.sha256(f"{settings.SECRET_KEY}:{settings.PLAYGROUND_SECRET_CODE}".encode()).hexdigest()


def is_unlocked(user, session):
    if session is None or not can_unlock(user):
        return False
    state = session.get(SESSION_KEY) or {}
    return state.get("until", 0) > time.time() and constant_time_compare(state.get("code", ""), _digest())


def closed_game(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if is_unlocked(request.user, request.session):
            return view(request, *args, **kwargs)
        if request.method == "GET" and "text/html" in request.headers.get("Accept", "text/html"):
            return render(request, "game/closed.html", {"message": CLOSED_MESSAGE}, status=403)
        return JsonResponse({"status": "error", "message": CLOSED_MESSAGE}, status=403)
    return wrapper


@login_required
@require_POST
def unlock(request):
    if not can_unlock(request.user):
        raise Http404("페이지를 찾을 수 없습니다.")
    key = f"playground_unlock_fail:{request.user.pk}"
    if cache.get(key, 0) >= MAX_FAILURES:
        messages.error(request, "코드를 여러 번 틀렸습니다. 10분 뒤에 다시 시도해주세요.")
    elif constant_time_compare(request.POST.get("code", ""), settings.PLAYGROUND_SECRET_CODE):
        cache.delete(key)
        request.session[SESSION_KEY] = {"code": _digest(), "until": time.time() + UNLOCK_SECONDS}
        messages.success(request, "놀이터 III을 2시간 동안 열었습니다.")
    else:
        cache.set(key, cache.get(key, 0) + 1, FAILURE_WINDOW)
        messages.error(request, "코드가 올바르지 않습니다.")
    return redirect("game_lobby")


@login_required
@require_POST
def lock(request):
    request.session.pop(SESSION_KEY, None)
    messages.success(request, "놀이터 III을 다시 잠갔습니다.")
    return redirect("game_lobby")


class ClosedGameConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        await self.close(code=4403)


def gated(consumer_class):
    """ASGI app that reaches the real game consumer only for an unlocked session."""
    open_app = consumer_class.as_asgi()
    closed_app = ClosedGameConsumer.as_asgi()

    async def app(scope, receive, send):
        allowed = await database_sync_to_async(is_unlocked)(scope.get("user"), scope.get("session"))
        return await (open_app if allowed else closed_app)(scope, receive, send)

    return app
