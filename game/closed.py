"""Games closed for legal reasons (betting/payout or chance-based rewards may be judged gambling imitation
under the Game Industry Promotion Act). Their pages, APIs and sockets refuse every request; the lobby
shows them greyed out in tab III. Chips were converted to leaves by migration 0025_close_gambling_games."""
from functools import wraps

from channels.generic.websocket import AsyncWebsocketConsumer
from django.http import JsonResponse
from django.shortcuts import render

CLOSED_MESSAGE = "운영이 중단된 게임입니다. 보유하던 칩은 낙엽으로 환전되었어요."


def closed_game(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.method == "GET" and "text/html" in request.headers.get("Accept", "text/html"):
            return render(request, "game/closed.html", {"message": CLOSED_MESSAGE}, status=403)
        return JsonResponse({"status": "error", "message": CLOSED_MESSAGE}, status=403)
    return wrapper


class ClosedGameConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        await self.close(code=4403)
