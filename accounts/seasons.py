"""사이트 계절 테마: 겨울(크리스마스) 테마의 기간과 배너 문구.
기간 안에는 base.html이 static/css/winter.css(색·눈 내림·배너)를 불러오고, 기간이 지나면 코드 수정 없이 예전 기본 초록(Tailwind 에메랄드)으로 돌아간다.
기간을 바꾸려면 아래 두 상수만 고친다."""
from datetime import datetime
from zoneinfo import ZoneInfo

from django.utils import timezone

KST = ZoneInfo("Asia/Seoul")
WINTER_THEME_START = datetime(2026, 12, 1, 0, 0, tzinfo=KST)
WINTER_THEME_END = datetime(2027, 1, 3, 0, 0, tzinfo=KST)     # 이 시각부터는 겨울 테마를 쓰지 않는다 (1월 2일까지)


def winter_active(now=None):
    return WINTER_THEME_START <= (now or timezone.now()) < WINTER_THEME_END


def winter_banner(now=None):
    """배너 문구: 크리스마스 전에는 D-day, 당일, 그 뒤에는 새해 인사."""
    local = timezone.localtime(now or timezone.now(), KST)
    today, christmas = local.date(), datetime(local.year, 12, 25).date()
    if today.month == 1:                      # 1월(겨울 테마의 마지막 이틀)은 연도가 바뀌어 '올해 크리스마스'로 계산하면 D-357이 나온다
        return "🎍 새해 복 많이 받으세요! 올해도 IPSE와 함께해요 ✨"
    if today < christmas:
        days = (christmas - today).days
        return f"🎄 크리스마스까지 D-{days}! 즐거운 연말 보내세요 ❄️"
    if today == christmas:
        return "🎅 메리 크리스마스! IPSE 모든 분들, 따뜻한 하루 보내세요 🎁"
    return "🎍 새해 복 많이 받으세요! 올해도 IPSE와 함께해요 ✨"
