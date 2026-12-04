def currency_grants(request):
    """재화 지급 권한 여부(상단 '재화 지급' 버튼)와, 접속했을 때 한 번 보여 줄 받은 지급 내역."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    from . import grants
    return {"can_grant_currency": grants.can_grant(user), "pending_currency_grants": grants.pending_for(user)}


def treat_event(request):
    """할로윈 사탕 이벤트 진행 여부와 마감 시각 (상단 바 사탕 표시, 할로윈 테마·배너용)."""
    from .treats import TREAT_EVENT_END, event_active
    return {"treat_event_active": event_active(), "treat_event_end": TREAT_EVENT_END}


def winter_theme(request):
    """겨울(크리스마스) 테마 기간 여부와 배너 문구 (base.html이 winter.css·배너·눈 내림을 켜고 끄는 데 쓴다). 기간은 accounts/seasons.py."""
    from .seasons import winter_active, winter_banner
    from .snowman import crew
    active = winter_active()
    user = getattr(request, "user", None)
    return {"winter_theme_active": active, "winter_banner_text": winter_banner() if active else "",
            "snowman_crew": crew(bool(user and user.is_authenticated)) if active else []}
