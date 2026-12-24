from django.urls import re_path
from . import consumers
from .closed import gated

websocket_urlpatterns = [
    re_path(r"^ws/lobby/chat/$", consumers.LobbyChatConsumer.as_asgi()),
    re_path(r"^ws/poker/$", gated(consumers.PokerConsumer)),
    re_path(r"^ws/gostop/$", gated(consumers.GostopConsumer)),
    re_path(r"^ws/yacht/$", gated(consumers.YachtConsumer)),
    re_path(r"^ws/gomoku/$", consumers.GomokuConsumer.as_asgi()),
    re_path(r"^ws/janggi/$", consumers.JanggiConsumer.as_asgi()),
    re_path(r"^ws/untitled/$", consumers.UntitledConsumer.as_asgi()),
]
