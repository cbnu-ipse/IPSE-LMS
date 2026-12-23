"""
회장 전용 페이지: 게시판 신설, 부회장·임원진 임명, 회장 직책 위임.

위임 규칙
  - 위임하는 즉시 차회장에게 회장 권한이 생기고, 14일 동안 전회장·차회장 둘 다 회장이다.
  - 위임하는 순간 부회장·임원진은 모두 해제된다. 유예기간에는 차회장만 임명할 수 있다.
  - 유예기간이 끝나면 전회장의 회장 권한이 사라진다 (cron `finalize_presidency` + 회장·임원 화면 접근 시 확인).
  - 유예기간에 전회장은 위임을 취소할 수 있고, 위임 직전의 부회장·임원진이 되돌아온다.

    GET  /accounts/president/                       회장 전용 페이지
    POST /accounts/president/boards/add/            게시판 신설
    POST /accounts/president/boards/<id>/delete/    글이 없는 게시판 삭제
    POST /accounts/president/officers/              부회장·임원진 임명/해제
    POST /accounts/president/transfer/              회장 위임 (비밀번호 + 확인 문구)
    POST /accounts/president/transfer/cancel/       위임 취소 (전회장)
"""
from datetime import timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.db.models import Q, Value
from django.db.models.functions import Concat
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from community.models import CommunityBoard, CommunityPost

from .models import PresidencyTransfer, User

TRANSITION_DAYS = 14
CONFIRM_TEXT = "회장 위임"
OFFICER_ROLES = ("vice", "executive", "")
SEARCH_LIMIT = 20


class PresidencyError(Exception):
    """A rule violation with a message that can be shown to the user."""


# ── rules ────────────────────────────────────────────────────────────────────

def active_transfer():
    return PresidencyTransfer.objects.filter(status="active").select_related("outgoing", "incoming").first()


def can_appoint(user, transfer):
    """Outside a handover any president appoints; during it only the incoming president does."""
    return bool(user.is_president) and (transfer is None or transfer.incoming_id == user.pk)


def start_transfer(president, successor_id):
    with transaction.atomic():
        president = User.objects.select_for_update().get(pk=president.pk)
        if not president.is_president:
            raise PresidencyError("회장만 위임할 수 있습니다.")
        if PresidencyTransfer.objects.select_for_update().filter(status="active").exists():
            raise PresidencyError("이미 위임 유예기간이 진행 중입니다.")
        successor = User.objects.select_for_update().filter(pk=successor_id, is_active=True, is_bot=False).first()
        if successor is None or successor.pk == president.pk or successor.is_president:
            raise PresidencyError("위임할 수 없는 회원입니다.")
        previous = {
            "vice": list(User.objects.filter(is_vice_president=True).values_list("pk", flat=True)),
            "executive": list(User.objects.filter(is_executive=True).values_list("pk", flat=True)),
        }
        User.objects.filter(Q(is_vice_president=True) | Q(is_executive=True)).update(
            is_vice_president=False, is_executive=False)
        User.objects.filter(pk=president.pk).update(president_handover="outgoing")
        User.objects.filter(pk=successor.pk).update(is_president=True, president_handover="incoming")
        return PresidencyTransfer.objects.create(
            outgoing=president, incoming=successor, previous_officers=previous,
            ends_at=timezone.now() + timedelta(days=TRANSITION_DAYS))


def cancel_transfer(user):
    with transaction.atomic():
        transfer = PresidencyTransfer.objects.select_for_update().filter(status="active").first()
        if transfer is None or transfer.outgoing_id != user.pk or transfer.ends_at <= timezone.now():
            raise PresidencyError("취소할 수 있는 위임이 없습니다.")
        User.objects.filter(Q(is_vice_president=True) | Q(is_executive=True)).update(
            is_vice_president=False, is_executive=False)
        User.objects.filter(pk=transfer.incoming_id).update(is_president=False, president_handover="")
        User.objects.filter(pk=transfer.outgoing_id).update(president_handover="")
        User.objects.filter(pk__in=transfer.previous_officers.get("vice", [])).update(is_vice_president=True)
        User.objects.filter(pk__in=transfer.previous_officers.get("executive", [])).update(is_executive=True)
        transfer.status = "cancelled"
        transfer.finished_at = timezone.now()
        transfer.save(update_fields=["status", "finished_at"])


def finalize_due_transfers():
    """End handovers whose grace period is over. Returns True if anything changed.
    If the incoming president is gone (withdrew or was removed), the outgoing president keeps the role."""
    now = timezone.now()
    if not PresidencyTransfer.objects.filter(status="active", ends_at__lte=now).exists():
        return False
    with transaction.atomic():
        for transfer in PresidencyTransfer.objects.select_for_update().filter(status="active", ends_at__lte=now):
            successor_ready = User.objects.filter(pk=transfer.incoming_id, is_active=True, is_president=True).exists()
            if successor_ready:
                User.objects.filter(pk=transfer.outgoing_id).update(is_president=False, president_handover="")
                transfer.status = "completed"
            else:
                User.objects.filter(pk=transfer.outgoing_id).update(president_handover="")
                transfer.status = "cancelled"
            User.objects.filter(pk=transfer.incoming_id).update(president_handover="")
            transfer.finished_at = now
            transfer.save(update_fields=["status", "finished_at"])
    return True


def set_officer_role(actor, target_id, role):
    if role not in OFFICER_ROLES:
        raise PresidencyError("알 수 없는 직책입니다.")
    with transaction.atomic():
        actor = User.objects.select_for_update().get(pk=actor.pk)
        if not can_appoint(actor, active_transfer()):
            raise PresidencyError("위임 유예기간에는 차회장만 임원진을 임명할 수 있습니다.")
        target = User.objects.select_for_update().filter(pk=target_id, is_active=True, is_bot=False).first()
        if target is None or target.is_president:
            raise PresidencyError("직책을 바꿀 수 없는 회원입니다.")
        User.objects.filter(pk=target.pk).update(is_vice_president=role == "vice", is_executive=role == "executive")
        return target


# ── views ────────────────────────────────────────────────────────────────────

def president_required(view):
    """Login required; everyone who is not a president gets 404 (same as the officers board)."""

    @wraps(view)
    @never_cache
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if finalize_due_transfers():
            request.user.refresh_from_db()
        if not request.user.is_president:
            raise Http404("페이지를 찾을 수 없습니다.")
        return view(request, *args, **kwargs)

    return wrapper


def _search(query):
    """Members who can receive a role: active, human, not already a president."""
    if not query:
        return []
    return list(
        User.objects.filter(is_active=True, is_bot=False, is_president=False)
        .annotate(full_name=Concat("last_name", "first_name", Value("")))
        .filter(Q(username__icontains=query) | Q(full_name__icontains=query) | Q(student__nickname__icontains=query))
        .select_related("student").order_by("username")[:SEARCH_LIMIT]
    )


def _back(request):
    return redirect("president_page")


def _post_id(request, name="user_id"):
    value = request.POST.get(name, "")
    return int(value) if value.isdecimal() else 0


@president_required
def president_page(request):
    transfer = active_transfer()
    officer_query = request.GET.get("officer_q", "").strip()
    successor_query = request.GET.get("successor_q", "").strip()
    boards = list(CommunityBoard.objects.all())
    for board in boards:
        board.post_count = CommunityPost.objects.filter(category=board.key).count()
    officers = User.objects.filter(Q(is_vice_president=True) | Q(is_executive=True), is_president=False) \
        .select_related("student").order_by("-is_vice_president", "username")
    return render(request, "accounts/president.html", {
        "title": "회장 전용",
        "transfer": transfer,
        "can_appoint": can_appoint(request.user, transfer),
        "can_cancel": bool(transfer and transfer.outgoing_id == request.user.pk),
        "officers": officers,
        "officer_query": officer_query,
        "officer_results": _search(officer_query),
        "successor_query": successor_query,
        "successor_results": [] if transfer else _search(successor_query),
        "boards": boards,
        "board_name_max": CommunityBoard.NAME_MAX,
        "confirm_text": CONFIRM_TEXT,
        "transition_days": TRANSITION_DAYS,
    })


@president_required
@require_POST
def board_add(request):
    name = " ".join(request.POST.get("name", "").split())
    builtin = {label for _, label in CommunityPost._meta.get_field("category").choices} | {"공지사항", "방명록"}
    if not name or len(name) > CommunityBoard.NAME_MAX:
        messages.error(request, f"게시판 이름은 1~{CommunityBoard.NAME_MAX}자로 입력해주세요.")
    elif name in builtin or CommunityBoard.objects.filter(name__iexact=name).exists():
        messages.error(request, "이미 있는 게시판 이름입니다.")
    else:
        CommunityBoard.objects.create(name=name, created_by=request.user)
        messages.success(request, f"'{name}' 게시판을 만들었습니다. 커뮤니티 메뉴에서 볼 수 있어요.")
    return _back(request)


@president_required
@require_POST
def board_delete(request, board_id):
    board = get_object_or_404(CommunityBoard, pk=board_id)
    if CommunityPost.objects.filter(category=board.key).exists():
        messages.error(request, "글이 있는 게시판은 삭제할 수 없습니다.")
    else:
        board.delete()
        messages.success(request, "게시판을 삭제했습니다.")
    return _back(request)


@president_required
@require_POST
def officer_set(request):
    try:
        target = set_officer_role(request.user, _post_id(request), request.POST.get("role", ""))
    except PresidencyError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"{target.display_author}님의 직책을 변경했습니다.")
    return _back(request)


@president_required
@require_POST
def transfer_start(request):
    if not request.user.check_password(request.POST.get("password", "")):
        messages.error(request, "비밀번호가 올바르지 않습니다.")
    elif request.POST.get("confirm", "").strip() != CONFIRM_TEXT:
        messages.error(request, f"확인 문구 '{CONFIRM_TEXT}'를 정확히 입력해주세요.")
    else:
        try:
            transfer = start_transfer(request.user, _post_id(request))
        except PresidencyError as e:
            messages.error(request, str(e))
        else:
            messages.success(request, f"{transfer.incoming.display_author}님에게 회장직 위임을 시작했습니다.")
    return _back(request)


@president_required
@require_POST
def transfer_cancel(request):
    try:
        cancel_transfer(request.user)
    except PresidencyError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, "위임을 취소하고 이전 부회장·임원진을 되돌렸습니다.")
    return _back(request)
