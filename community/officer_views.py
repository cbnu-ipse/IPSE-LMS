"""임원진 인수인계 게시판 화면 (권한·보안 설명은 community/officers.py). 알림·점수·좋아요는 만들지 않는다. 첨부는 암호화해 비공개 폴더에 저장."""
from datetime import date

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

import io

from . import officer_files
from .models import OfficerAttachment, OfficerComment, OfficerPost
from .officers import can_manage, officer_required

PER_PAGE = 20
TITLE_MAX = 500
TERM_MAX = 75
CONTENT_MAX = 125_000
COMMENT_MAX = 5_000


def default_term():
    return f"{date.today().year} 임원진"


def visible_posts(user):
    """Posts this officer may open: everything for president/vice, otherwise 'all' posts plus their own."""
    posts = OfficerPost.objects.all()
    if can_manage(user):
        return posts
    return posts.filter(Q(visibility=OfficerPost.VISIBILITY_ALL) | Q(author=user))


def _ctx(request, **extra):
    return {"can_manage": can_manage(request.user), **extra}


@officer_required
def officer_list(request):
    posts = visible_posts(request.user).select_related("author")
    term = request.GET.get("term", "").strip()
    query = request.GET.get("q", "").strip()
    if term:
        posts = posts.filter(term=term)
    if query:
        posts = posts.filter(Q(title__icontains=query) | Q(content__icontains=query))
    terms = list(visible_posts(request.user).exclude(term="").order_by("-term").values_list("term", flat=True).distinct())
    page = Paginator(posts, PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "community/officers/list.html", _ctx(request, page=page, terms=terms, current_term=term, query=query))


def _clean_form(request, post=None):
    title = request.POST.get("title", "").strip()
    content = request.POST.get("content", "").strip()
    term = request.POST.get("term", "").strip()[:TERM_MAX]
    errors = []
    if not title or len(title) > TITLE_MAX:
        errors.append(f"제목은 1~{TITLE_MAX}자로 입력해주세요.")
    if not content:
        errors.append("내용을 입력해주세요.")
    elif len(content) > CONTENT_MAX:
        errors.append(f"내용은 {CONTENT_MAX:,}자까지 쓸 수 있어요.")
    visibility = request.POST.get("visibility", OfficerPost.VISIBILITY_ALL)
    if visibility not in dict(OfficerPost.VISIBILITY_CHOICES):
        visibility = OfficerPost.VISIBILITY_ALL
    return {"title": title, "content": content, "term": term or default_term(), "visibility": visibility}, errors


def _save_files(request, post):
    """Attach uploaded files (encrypted). Returns a list of error strings; valid files are still saved."""
    errors = []
    room = officer_files.MAX_FILES_PER_POST - post.attachments.count()
    for f in request.FILES.getlist("files"):
        if room <= 0:
            errors.append(f"첨부는 글당 {officer_files.MAX_FILES_PER_POST}개까지입니다.")
            break
        if f.size > officer_files.MAX_FILE_BYTES:
            errors.append(f"'{officer_files.clean_name(f.name)}'은(는) 50MB를 넘어 올리지 못했어요.")
            continue
        OfficerAttachment.objects.create(post=post, uploader=request.user, name=officer_files.clean_name(f.name),
                                         stored=officer_files.save_encrypted(f), size=f.size)
        room -= 1
    return errors


@officer_required
def officer_create(request):
    values = {"title": "", "content": "", "term": default_term(), "visibility": OfficerPost.VISIBILITY_ALL}
    if request.method == "POST":
        values, errors = _clean_form(request)
        if not errors:
            post = OfficerPost.objects.create(author=request.user, is_pinned=can_manage(request.user) and request.POST.get("is_pinned") == "on", **values)
            for error in _save_files(request, post):
                messages.error(request, error)
            messages.success(request, "인수인계 글을 올렸습니다.")
            return redirect("officer_detail", post_id=post.pk)
        for error in errors:
            messages.error(request, error)
    return render(request, "community/officers/form.html", _ctx(request, values=values, post=None))


@officer_required
def officer_detail(request, post_id):
    post = get_object_or_404(visible_posts(request.user).select_related("author"), pk=post_id)
    comments = post.comments.select_related("author")
    attachments = post.attachments.all()
    return render(request, "community/officers/detail.html", _ctx(
        request, post=post, comments=comments, attachments=attachments, attachment_room=officer_files.MAX_FILES_PER_POST - len(attachments), can_edit=post.author_id == request.user.pk,
        can_delete=post.author_id == request.user.pk or can_manage(request.user), comment_max=COMMENT_MAX))


@officer_required
def officer_edit(request, post_id):
    post = get_object_or_404(visible_posts(request.user), pk=post_id)
    if post.author_id != request.user.pk:
        raise Http404("페이지를 찾을 수 없습니다.")                       # 남의 글은 수정할 수 없다 (삭제는 회장·부회장 가능)
    values = {"title": post.title, "content": post.content, "term": post.term, "visibility": post.visibility}
    if request.method == "POST":
        values, errors = _clean_form(request, post)
        if not errors:
            post.title, post.content, post.term, post.visibility = values["title"], values["content"], values["term"], values["visibility"]
            if can_manage(request.user):
                post.is_pinned = request.POST.get("is_pinned") == "on"
            post.save()
            for error in _save_files(request, post):
                messages.error(request, error)
            messages.success(request, "수정했습니다.")
            return redirect("officer_detail", post_id=post.pk)
        for error in errors:
            messages.error(request, error)
    return render(request, "community/officers/form.html", _ctx(request, values=values, post=post))


@officer_required
@require_POST
def officer_delete(request, post_id):
    post = get_object_or_404(visible_posts(request.user), pk=post_id)
    if post.author_id != request.user.pk and not can_manage(request.user):
        raise Http404("페이지를 찾을 수 없습니다.")
    for stored in list(post.attachments.values_list("stored", flat=True)):
        officer_files.remove(stored)
    post.delete()
    messages.success(request, "삭제했습니다.")
    return redirect("officer_list")


@officer_required
@require_POST
def officer_comment_add(request, post_id):
    post = get_object_or_404(visible_posts(request.user), pk=post_id)
    content = request.POST.get("content", "").strip()
    if not content or len(content) > COMMENT_MAX:
        messages.error(request, f"댓글은 1~{COMMENT_MAX:,}자로 입력해주세요.")
    else:
        OfficerComment.objects.create(post=post, author=request.user, content=content)
    return redirect("officer_detail", post_id=post.pk)


@officer_required
@require_POST
def officer_comment_delete(request, post_id, comment_id):
    comment = get_object_or_404(OfficerComment, pk=comment_id, post__in=visible_posts(request.user), post_id=post_id)
    if comment.author_id != request.user.pk and not can_manage(request.user):
        raise Http404("페이지를 찾을 수 없습니다.")
    comment.delete()
    return redirect("officer_detail", post_id=post_id)


@officer_required
def officer_attachment_download(request, post_id, file_id):
    att = get_object_or_404(OfficerAttachment, pk=file_id, post__in=visible_posts(request.user), post_id=post_id)
    try:
        data = officer_files.read_decrypted(att.stored)
    except Exception:
        raise Http404("파일을 찾을 수 없습니다.")
    response = FileResponse(io.BytesIO(data), as_attachment=True, filename=att.name, content_type="application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@officer_required
@require_POST
def officer_attachment_delete(request, post_id, file_id):
    att = get_object_or_404(OfficerAttachment, pk=file_id, post__in=visible_posts(request.user), post_id=post_id)
    if att.uploader_id != request.user.pk and not can_manage(request.user):
        raise Http404("페이지를 찾을 수 없습니다.")
    officer_files.remove(att.stored)
    att.delete()
    messages.success(request, "첨부를 삭제했습니다.")
    return redirect("officer_detail", post_id=post_id)
