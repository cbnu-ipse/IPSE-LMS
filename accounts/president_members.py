"""
회장 전용 페이지의 관리 화면: 관리자(admin) 페이지에서 자주 하는 일을 옮겨 왔다.
회원 조회·승인·인증, 재화 지급, 보상 코드, 게시글 관리. 모두 회장만 쓸 수 있다 (presidency.president_required).

일부러 뺀 것(관리자 페이지에서만): 관리자 권한(staff/superuser) 부여, 계정 삭제, 비밀번호 변경, 원장(낙엽·크레딧) 수정.
관리자 계정과 다른 회장의 상태는 여기서 바꿀 수 없다.
"""
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, Value
from django.db.models.functions import Concat
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from community.models import CommunityPost

from . import grants
from .models import CurrencyGrant, LeafCode, LeafTransaction, Student, User
from .presidency import president_required

PER_PAGE = 30
CODE_AMOUNT_MAX = 10_000
FILTERS = [
    ("all", "전체", Q()),
    ("student", "동아리원", Q(is_student=True)),
    ("officer", "회장·임원", Q(is_president=True) | Q(is_vice_president=True) | Q(is_executive=True)),
    ("lecturer", "강사", Q(is_lecturer=True)),
    ("graduate", "졸업생", Q(is_graduate=True)),
    ("unverified", "인증 대기", Q(student__is_verified=False, student__verification_document__gt="")),
    ("inactive", "승인 대기·비활성", Q(is_active=False)),
]
TOGGLES = {
    "is_active": "계정 승인",
    "is_verified": "동아리원 인증",
    "is_student": "동아리원",
    "is_lecturer": "강사",
    "is_graduate": "졸업생",
}


def _members():
    return User.objects.filter(is_bot=False)


def _page_of(request, queryset):
    return Paginator(queryset, PER_PAGE).get_page(request.GET.get("page"))


def is_locked(actor, member):
    """Admin accounts and presidents (including oneself) can't be changed from these screens."""
    return member.is_superuser or member.is_staff or member.is_president or member.pk == actor.pk


# ── members ──────────────────────────────────────────────────────────────────

@president_required
def member_list(request):
    query = request.GET.get("q", "").strip()
    current = request.GET.get("filter", "all")
    conditions = {key: q for key, _, q in FILTERS}
    if current not in conditions:
        current = "all"
    members = _members().filter(conditions[current]).select_related("student").order_by("username")
    if query:
        members = members.annotate(full_name=Concat("last_name", "first_name", Value(""))).filter(
            Q(username__icontains=query) | Q(full_name__icontains=query) | Q(student__nickname__icontains=query))
    return render(request, "accounts/president/members.html", {
        "title": "회원 관리",
        "page": _page_of(request, members),
        "query": query,
        "current": current,
        "tabs": [(key, label, _members().filter(q).count()) for key, label, q in FILTERS],
    })


@president_required
def member_detail(request, user_id):
    member = get_object_or_404(_members().select_related("student"), pk=user_id)
    student = getattr(member, "student", None)
    values = {key: getattr(member, key, False) for key in TOGGLES if key != "is_verified"}
    values["is_verified"] = bool(student and student.is_verified)
    return render(request, "accounts/president/member.html", {
        "title": "회원 정보",
        "member": member,
        "student": student,
        "locked": is_locked(request.user, member),
        "toggles": [(key, label, values[key]) for key, label in TOGGLES.items()],
        "transactions": LeafTransaction.objects.filter(user=member).order_by("-id")[:15],
        "currencies": CurrencyGrant.Currency.choices,
    })


@president_required
@require_POST
def member_set(request, user_id):
    member = get_object_or_404(_members(), pk=user_id)
    field = request.POST.get("field", "")
    on = request.POST.get("value") == "1"
    if field not in TOGGLES:
        raise Http404("페이지를 찾을 수 없습니다.")
    if is_locked(request.user, member):
        messages.error(request, "관리자·회장 계정은 여기서 바꿀 수 없습니다.")
    else:
        if field == "is_verified":
            Student.objects.filter(student=member).update(is_verified=on)
        elif field == "is_graduate":
            User.objects.filter(pk=member.pk).update(is_graduate=on, graduated_at=timezone.now() if on else None)
        else:
            User.objects.filter(pk=member.pk).update(**{field: on})
        messages.success(request, f"{member.display_author}: {TOGGLES[field]} {'설정' if on else '해제'}했습니다.")
    return redirect("president_member", user_id=member.pk)


@president_required
@require_POST
def member_grant(request, user_id):
    member = get_object_or_404(_members(), pk=user_id)
    try:
        grants.grant_currency(request.user, member, request.POST.get("currency", ""),
                              request.POST.get("amount"), request.POST.get("reason", ""))
    except grants.GrantError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, f"{member.display_author}님에게 지급했습니다.")
    return redirect("president_member", user_id=member.pk)


# ── reward codes ─────────────────────────────────────────────────────────────

@president_required
def code_list(request):
    if request.method == "POST":
        code = request.POST.get("code", "").strip()
        reward = request.POST.get("reward_type", "")
        amount = request.POST.get("amount", "")
        if not code or len(code) > 50:
            messages.error(request, "코드는 1~50자로 입력해주세요.")
        elif reward not in LeafCode.RewardType.values:
            messages.error(request, "지급 재화를 선택해주세요.")
        elif not amount.isdecimal() or not 1 <= int(amount) <= CODE_AMOUNT_MAX:
            messages.error(request, f"수량은 1~{CODE_AMOUNT_MAX:,}개까지입니다.")
        elif LeafCode.objects.filter(code__iexact=code).exists():
            messages.error(request, "이미 있는 코드입니다.")
        else:
            LeafCode.objects.create(code=code, reward_type=reward, amount=int(amount))
            messages.success(request, f"보상 코드 '{code}'를 만들었습니다.")
        return redirect("president_codes")
    codes = list(LeafCode.objects.order_by("-created_at"))
    for item in codes:
        item.used = item.usages.count()
    return render(request, "accounts/president/codes.html", {
        "title": "보상 코드", "codes": codes, "rewards": LeafCode.RewardType.choices, "amount_max": CODE_AMOUNT_MAX})


@president_required
@require_POST
def code_toggle(request, code_id):
    code = get_object_or_404(LeafCode, pk=code_id)
    code.is_active = not code.is_active
    code.save(update_fields=["is_active"])
    messages.success(request, f"'{code.code}' 코드를 {'켰' if code.is_active else '껐'}습니다.")
    return redirect("president_codes")


# ── community posts ──────────────────────────────────────────────────────────

@president_required
def post_list(request):
    query = request.GET.get("q", "").strip()
    posts = CommunityPost.objects.select_related("author", "author__student").order_by("-created_at", "-pk")
    if query:
        posts = posts.filter(Q(title__icontains=query) | Q(content__icontains=query))
    return render(request, "accounts/president/posts.html", {
        "title": "게시글 관리", "page": _page_of(request, posts), "query": query})


@president_required
@require_POST
def post_action(request, post_id):
    post = get_object_or_404(CommunityPost, pk=post_id)
    action = request.POST.get("action", "")
    if action == "delete":
        post.delete()
        messages.success(request, "게시글을 삭제했습니다.")
    elif action == "notice":
        post.is_notice = not post.is_notice
        post.is_pinned = post.is_pinned and post.is_notice
        post.save(update_fields=["is_notice", "is_pinned"])
        messages.success(request, "공지 설정을 바꿨습니다.")
    elif action == "pin" and post.is_notice:
        post.is_pinned = not post.is_pinned
        post.save(update_fields=["is_pinned"])
        messages.success(request, "고정 설정을 바꿨습니다.")
    else:
        raise Http404("페이지를 찾을 수 없습니다.")
    return redirect("president_posts")
