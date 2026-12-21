from django.urls import re_path
from . import consumers
from .closed import ClosedGameConsumer

websocket_urlpatterns = [
    re_path(r"^ws/lobby/chat/$", consumers.LobbyChatConsumer.as_asgi()),
    re_path(r"^ws/poker/$", ClosedGameConsumer.as_asgi()),
    re_path(r"^ws/gostop/$", ClosedGameConsumer.as_asgi()),
    re_path(r"^ws/yacht/$", ClosedGameConsumer.as_asgi()),
    re_path(r"^ws/gomoku/$", consumers.GomokuConsumer.as_asgi()),
    re_path(r"^ws/janggi/$", consumers.JanggiConsumer.as_asgi()),
    re_path(r"^ws/untitled/$", consumers.UntitledConsumer.as_asgi()),
    re_path(r"^ws/gun/$", consumers.GunConsumer.as_asgi()),
]
