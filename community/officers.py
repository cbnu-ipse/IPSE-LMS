"""임원진 전용 인수인계 게시판: 회장·부회장·임원진만 열람·작성한다.

일반 게시판과 섞이지 않게 **별도 테이블**(OfficerPost·OfficerComment)을 쓴다. 홈·인기글·검색·프로필·알림이 읽는 CommunityPost와 아예 다른 테이블이라
어느 화면에서든 실수로 섞여 나올 수 없고, 알림·점수·공개 첨부도 만들지 않는다.
접근 권한은 요청마다 사용자의 역할(회장·부회장·임원진)로 판단하므로 임기가 끝나 역할이 바뀌면 바로 열람 권한이 사라진다.
사이트 관리자(superuser)·강사·staff도 임원진이 아니면 볼 수 없다. 임원진이 아니면 '없는 페이지(404)'로 보여 게시판이 있다는 것도 드러나지 않는다.
"""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.views.decorators.cache import never_cache

from accounts.presidency import finalize_due_transfers


def is_officer(user):
    return bool(getattr(user, "is_authenticated", False) and (user.is_president or user.is_vice_president or user.is_executive))


def can_manage(user):
    """회장·부회장: 남의 글 삭제·상단 고정."""
    return bool(getattr(user, "is_authenticated", False) and (user.is_president or user.is_vice_president))


def officer_required(view):
    """로그인하지 않았으면 로그인으로, 로그인했지만 임원진이 아니면 404. 응답은 저장·색인되지 않게 한다."""
    @wraps(view)
    @never_cache
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if finalize_due_transfers():          # 유예기간이 끝난 전회장의 권한을 바로 거둔다
            request.user.refresh_from_db()
        if not is_officer(request.user):
            raise Http404("페이지를 찾을 수 없습니다.")
        response = view(request, *args, **kwargs)
        response["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response["Cache-Control"] = "private, no-store"
        return response
    return wrapper
