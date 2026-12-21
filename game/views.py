import json
import os
import random
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.db import transaction
from .models import (
    SlotPlayLog, LobbyChatMessage, AppleGameScore, GameSeason, MemoryMatchScore, NumberSpeedScore, PatternRecallScore,
    HighLowSession, HighLowPlayLog, HIGHLOW_MIN_BET, HIGHLOW_MAX_BET, HIGHLOW_RTP,
    PokerChipWallet, POKER_CHIPS_PER_LEAF, PokerTable, HouseBank, GomokuMatch, JanggiMatch,
)
from . import gostop_engine, gun_world, poker_engine, untitled_maps, untitled_world
from accounts.models import User
from core.ranking_utils import group_top_ranks

# ─────────────────────────────────────────────────────────────────────────────
# 실물 슬롯머신 릴 구성 (Virtual Reel / Strip)
#
# 심볼 ID:
#   0 = 🌱 새싹  1 = 🍃 잎새  2 = 💻 코딩
#   3 = ⚡ 번개  4 = 🎯 챌린지  5 = 🚀 잭팟
# RTP 목표: ~88%
# ─────────────────────────────────────────────────────────────────────────────

VIRTUAL_REEL_1 = [0]*12 + [1]*9 + [2]*7 + [3]*5 + [4]*3 + [5]*1
VIRTUAL_REEL_2 = [0]*11 + [1]*9 + [2]*7 + [3]*5 + [4]*3 + [5]*1
VIRTUAL_REEL_3 = [0]*10 + [1]*9 + [2]*7 + [3]*5 + [4]*3 + [5]*1

WIN_TABLE = {
    5: ("S", 100),
    4: ("A", 30),
    3: ("B", 15),
    2: ("C", 8),
    1: ("D", 4),
    0: ("E", 2),
}

# 사과게임 시즌 랭킹 보상 (순위 → 낙엽 수량)
SEASON_RANK_REWARDS = {1: 8, 2: 5, 3: 3}


def _spin_reels():
    idx1 = random.randrange(len(VIRTUAL_REEL_1))
    idx2 = random.randrange(len(VIRTUAL_REEL_2))
    idx3 = random.randrange(len(VIRTUAL_REEL_3))
    return VIRTUAL_REEL_1[idx1], VIRTUAL_REEL_2[idx2], VIRTUAL_REEL_3[idx3]


def _evaluate(s1, s2, s3):
    if s1 == s2 == s3:
        return WIN_TABLE.get(s1, ("F", 0))
    return "F", 0


# ── 랭킹 헬퍼 ────────────────────────────────────────────────────────────────

GRADE_ORDER = {"S": 6, "A": 5, "B": 4, "C": 3, "D": 2, "E": 1, "F": 0}
GRADE_DISPLAY = {
    "S": "🚀 잭팟",
    "A": "🎯 챌린지",
    "B": "⚡ 번개",
    "C": "💻 코딩",
    "D": "🍃 잎새",
    "E": "🌱 새싹",
}


def _assign_ranks(rows, key):
    """공동 순위 부여 (1,1,3,4... 방식)"""
    for i, row in enumerate(rows):
        if i == 0 or row[key] != rows[i - 1][key]:
            row["rank"] = i + 1
        else:
            row["rank"] = rows[i - 1]["rank"]
    return rows


def _wins_ranking(matches, side_fields, top_n, season):
    """사람끼리 둔 정상 대국(ranked)의 승 수 랭킹 (오목·장기 공용). side_fields = 두 대국자 필드 이름.
    같은 승 수면 승률이 높은 쪽이 앞선다. season 지정 시 해당 시즌 기간만 집계."""
    from django.db.models import Count

    base = matches.filter(ranked=True)
    if season is not None:
        base = base.filter(ended_at__date__gte=season.start_date, ended_at__date__lte=season.end_date)
    wins = {r["winner"]: r["n"] for r in base.filter(winner__isnull=False).values("winner").annotate(n=Count("id"))}
    games = {}
    for pair in base.values_list(*side_fields):
        for uid in pair:
            if uid:
                games[uid] = games.get(uid, 0) + 1
    users = User.objects.filter(pk__in=list(wins)).select_related("student")
    rows = []
    for u in users:
        n_games = games.get(u.pk, wins[u.pk])
        rows.append({"user": u, "score": wins[u.pk], "games": n_games,
                     "losses": max(0, n_games - wins[u.pk]), "win_rate": round(wins[u.pk] * 100 / n_games)})
    rows.sort(key=lambda r: (-r["score"], -r["win_rate"], r["user"].pk))
    result = rows if top_n is None else rows[:top_n]
    return _assign_ranks_by(result, ("score", "win_rate"))


def get_gomoku_ranking(top_n=10, season=None):
    """오목 승 수 랭킹 (사람끼리 둔 정상 대국만)."""
    return _wins_ranking(GomokuMatch.objects.all(), ("black_id", "white_id"), top_n, season)


def get_janggi_ranking(top_n=10, season=None):
    """장기 승 수 랭킹 (사람끼리 둔 정상 대국만)."""
    return _wins_ranking(JanggiMatch.objects.all(), ("cho_id", "han_id"), top_n, season)


def _assign_ranks_by(rows, keys):
    """여러 값이 모두 같을 때만 공동 순위."""
    for i, row in enumerate(rows):
        same = i > 0 and all(row[k] == rows[i - 1][k] for k in keys)
        row["rank"] = rows[i - 1]["rank"] if same else i + 1
    return rows


def get_slot_ranking(top_n=10):
    """슬롯머신 전체 기간 최고 등급 랭킹 (시즌 없음)."""
    logs = (
        SlotPlayLog.objects
        .filter(result_grade__in=list(GRADE_ORDER.keys()))
        .exclude(result_grade="F")
        .select_related("user", "user__student")
        .order_by("played_date")
    )
    user_best = {}
    for log in logs:
        uid = log.user_id
        gv = GRADE_ORDER.get(log.result_grade, 0)
        if uid not in user_best or gv > user_best[uid]["grade_val"]:
            user_best[uid] = {
                "user": log.user,
                "grade": log.result_grade,
                "grade_val": gv,
                "grade_display": GRADE_DISPLAY.get(log.result_grade, log.result_grade),
                "score": gv,
            }
    rows = sorted(user_best.values(), key=lambda r: -r["grade_val"])
    result = rows if top_n is None else rows[:top_n]
    return _assign_ranks(result, "grade_val")


def get_apple_ranking(top_n=10, season=None):
    """사과게임 최고 점수 랭킹. season 지정 시 해당 시즌 기간만 집계."""
    from django.db.models import Max
    qs = AppleGameScore.objects.values("user")
    if season is not None:
        qs = qs.filter(
            played_at__date__gte=season.start_date,
            played_at__date__lte=season.end_date,
        )
    qs = qs.annotate(best=Max("score")).filter(best__gt=0).order_by("-best")

    user_ids = [entry["user"] for entry in qs]
    score_map = {entry["user"]: entry["best"] for entry in qs}
    users = User.objects.filter(pk__in=user_ids).select_related("student")
    rows = [{"user": u, "score": score_map[u.pk]} for u in users]
    rows.sort(key=lambda r: -r["score"])
    result = rows if top_n is None else rows[:top_n]
    return _assign_ranks(result, "score")


def get_memory_match_ranking(top_n=10, season=None):
    """카드 매칭 최고 점수 랭킹. season 지정 시 해당 시즌 기간만 집계."""
    from django.db.models import Max
    qs = MemoryMatchScore.objects.values("user")
    if season is not None:
        qs = qs.filter(
            played_at__date__gte=season.start_date,
            played_at__date__lte=season.end_date,
        )
    qs = qs.annotate(best=Max("score")).filter(best__gt=0).order_by("-best")

    user_ids = [entry["user"] for entry in qs]
    score_map = {entry["user"]: entry["best"] for entry in qs}
    users = User.objects.filter(pk__in=user_ids).select_related("student")
    rows = [{"user": u, "score": score_map[u.pk]} for u in users]
    rows.sort(key=lambda r: -r["score"])
    result = rows if top_n is None else rows[:top_n]
    return _assign_ranks(result, "score")


def get_number_speed_ranking(top_n=10, season=None):
    """넘버 스피드 최고 점수 랭킹. season 지정 시 해당 시즌 기간만 집계."""
    from django.db.models import Max
    qs = NumberSpeedScore.objects.values("user")
    if season is not None:
        qs = qs.filter(
            played_at__date__gte=season.start_date,
            played_at__date__lte=season.end_date,
        )
    qs = qs.annotate(best=Max("score")).filter(best__gt=0).order_by("-best")

    user_ids = [entry["user"] for entry in qs]
    score_map = {entry["user"]: entry["best"] for entry in qs}
    users = User.objects.filter(pk__in=user_ids).select_related("student")
    rows = [{"user": u, "score": score_map[u.pk]} for u in users]
    rows.sort(key=lambda r: -r["score"])
    result = rows if top_n is None else rows[:top_n]
    return _assign_ranks(result, "score")


def get_pattern_recall_ranking(top_n=10, season=None):
    """패턴 리콜 최고 점수 랭킹. season 지정 시 해당 시즌 기간만 집계."""
    from django.db.models import Max
    qs = PatternRecallScore.objects.values("user")
    if season is not None:
        qs = qs.filter(
            played_at__date__gte=season.start_date,
            played_at__date__lte=season.end_date,
        )
    qs = qs.annotate(best=Max("score")).filter(best__gt=0).order_by("-best")

    user_ids = [entry["user"] for entry in qs]
    score_map = {entry["user"]: entry["best"] for entry in qs}
    users = User.objects.filter(pk__in=user_ids).select_related("student")
    rows = [{"user": u, "score": score_map[u.pk]} for u in users]
    rows.sort(key=lambda r: -r["score"])
    result = rows if top_n is None else rows[:top_n]
    return _assign_ranks(result, "score")


NUMBER_SPEED_TIME_LIMIT_MS = 25000
NUMBER_SPEED_MISTAKE_PENALTY_MS = 500
NUMBER_SPEED_SCORE_MAX = 1000


def _compute_number_speed_score(time_ms, mistakes):
    effective_ms = time_ms + mistakes * NUMBER_SPEED_MISTAKE_PENALTY_MS
    if effective_ms >= NUMBER_SPEED_TIME_LIMIT_MS:
        return 0
    remaining_ms = NUMBER_SPEED_TIME_LIMIT_MS - effective_ms
    return round(NUMBER_SPEED_SCORE_MAX * remaining_ms / NUMBER_SPEED_TIME_LIMIT_MS)


# ─────────────────────────────────────────────────────────────────────────────

@login_required
def apple_game_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    chat_messages = list(latest)[::-1]
    return render(request, "game/apple_game.html", {"title": "사과게임", "chat_messages": chat_messages})


@login_required
@require_POST
def save_apple_score(request):
    try:
        score = int(request.POST.get("score", 0))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "invalid score"}, status=400)
    if score < 0:
        return JsonResponse({"ok": False, "error": "invalid score"}, status=400)
    AppleGameScore.objects.create(user=request.user, score=score)
    return JsonResponse({"ok": True})


@login_required
def apple_game_ranking(request):
    """사과게임 TOP 10 랭킹 JSON (현재 시즌 기준)."""
    season = GameSeason.get_or_create_current()
    rows = get_apple_ranking(10, season=season)
    data = [
        {
            "rank": r["rank"],
            "name": r["user"].display_name,
            "picture": r["user"].get_picture(),
            "score": r["score"],
            "is_me": r["user"].id == request.user.id,
        }
        for r in rows
    ]
    return JsonResponse({"ranking": data, "season": season.number})


@login_required
def memory_match_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    chat_messages = list(latest)[::-1]
    return render(request, "game/memory_match.html", {"title": "카드 매칭", "chat_messages": chat_messages})


@login_required
@require_POST
def save_memory_match_score(request):
    try:
        score = int(request.POST.get("score", 0))
        moves = int(request.POST.get("moves", 0))
        time_seconds = int(request.POST.get("time_seconds", 0))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "invalid payload"}, status=400)
    if score < 0 or moves < 0 or time_seconds < 0:
        return JsonResponse({"ok": False, "error": "invalid payload"}, status=400)
    MemoryMatchScore.objects.create(user=request.user, score=score, moves=moves, time_seconds=time_seconds)
    return JsonResponse({"ok": True})


@login_required
def memory_match_ranking(request):
    """카드 매칭 TOP 10 랭킹 JSON (현재 시즌 기준)."""
    season = GameSeason.get_or_create_current()
    rows = get_memory_match_ranking(10, season=season)
    data = [
        {
            "rank": r["rank"],
            "name": r["user"].display_name,
            "picture": r["user"].get_picture(),
            "score": r["score"],
            "is_me": r["user"].id == request.user.id,
        }
        for r in rows
    ]
    return JsonResponse({"ranking": data, "season": season.number})


@login_required
def number_speed_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    chat_messages = list(latest)[::-1]
    return render(request, "game/number_speed.html", {"title": "넘버 스피드", "chat_messages": chat_messages})


@login_required
@require_POST
def save_number_speed_score(request):
    try:
        mistakes = int(request.POST.get("mistakes", 0))
        time_ms = int(request.POST.get("time_ms", 0))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "invalid payload"}, status=400)
    if mistakes < 0 or time_ms <= 0:
        return JsonResponse({"ok": False, "error": "invalid payload"}, status=400)
    score = _compute_number_speed_score(time_ms, mistakes)
    NumberSpeedScore.objects.create(user=request.user, score=score, mistakes=mistakes, time_ms=time_ms)
    return JsonResponse({"ok": True, "score": score})


@login_required
def number_speed_ranking(request):
    """넘버 스피드 TOP 10 랭킹 JSON (현재 시즌 기준)."""
    season = GameSeason.get_or_create_current()
    rows = get_number_speed_ranking(10, season=season)
    data = [
        {
            "rank": r["rank"],
            "name": r["user"].display_name,
            "picture": r["user"].get_picture(),
            "score": r["score"],
            "is_me": r["user"].id == request.user.id,
        }
        for r in rows
    ]
    return JsonResponse({"ranking": data, "season": season.number})


@login_required
def pattern_recall_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    chat_messages = list(latest)[::-1]
    return render(request, "game/pattern_recall.html", {"title": "패턴 리콜", "chat_messages": chat_messages})


@login_required
@require_POST
def save_pattern_recall_score(request):
    try:
        score = int(request.POST.get("score", 0))
        level = int(request.POST.get("level", 0))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "invalid payload"}, status=400)
    if score < 0 or level < 0:
        return JsonResponse({"ok": False, "error": "invalid payload"}, status=400)
    PatternRecallScore.objects.create(user=request.user, score=score, level=level)
    return JsonResponse({"ok": True})


@login_required
def pattern_recall_ranking(request):
    """패턴 리콜 TOP 10 랭킹 JSON (현재 시즌 기준)."""
    season = GameSeason.get_or_create_current()
    rows = get_pattern_recall_ranking(10, season=season)
    data = [
        {
            "rank": r["rank"],
            "name": r["user"].display_name,
            "picture": r["user"].get_picture(),
            "score": r["score"],
            "is_me": r["user"].id == request.user.id,
        }
        for r in rows
    ]
    return JsonResponse({"ranking": data, "season": season.number})


@login_required
def slot_ranking(request):
    """슬롯머신 TOP 10 랭킹 JSON (전체 기간)."""
    rows = get_slot_ranking(10)
    data = [
        {
            "rank": r["rank"],
            "name": r["user"].display_name,
            "picture": r["user"].get_picture(),
            "grade": r["grade"],
            "grade_display": r["grade_display"],
            "is_me": r["user"].id == request.user.id,
        }
        for r in rows
    ]
    return JsonResponse({"ranking": data})


@login_required
def poker_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    chat_messages = list(latest)[::-1]
    return render(request, "game/poker.html", {"title": "포커", "chat_messages": chat_messages})


@login_required
def gostop_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    return render(request, "game/gostop.html", {
        "title": "고스톱",
        "chat_messages": list(latest)[::-1],
        "gostop_cards": gostop_engine.CARDS,
    })


@login_required
def gomoku_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    return render(request, "game/gomoku.html", {"title": "오목", "chat_messages": list(latest)[::-1]})


def _bundle_version(path):
    """정적 JS 파일이 바뀔 때마다 달라지는 값 (?v=): 브라우저가 예전 3D 모듈을 캐시해 새 맵 데이터와 어긋나지 않게."""
    from django.contrib.staticfiles import finders
    found = finders.find(path)
    return str(int(os.path.getmtime(found))) if found else "0"


@login_required
def untitled_view(request):
    return render(request, "game/untitled.html", {
        "title": "경찰과 도둑", "bundle_version": _bundle_version("game/untitled3d/untitled3d.js"),
        "world_json": {"maps": untitled_world.maps_list(), "worlds": untitled_world.worlds_view(), "default": untitled_maps.DEFAULT_MAP},
    })


@login_required
def gun_view(request):
    return render(request, "game/gun.html", {
        "title": "총게임", "bundle_version": _bundle_version("game/untitled3d/untitled3d.js"),
        "world_json": {"maps": untitled_world.maps_list(), "worlds": gun_world.worlds_view(), "default": untitled_maps.DEFAULT_MAP},
    })


@login_required
def janggi_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    return render(request, "game/janggi.html", {"title": "장기", "chat_messages": list(latest)[::-1]})


@login_required
def yacht_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    return render(request, "game/yacht.html", {"title": "요트 다이스", "chat_messages": list(latest)[::-1]})


@login_required
def game_ranking_view(request):
    """게임 서브도메인 전용 랭킹 페이지."""
    board = request.GET.get("board", "apple_game").strip()
    season_number = request.GET.get("season", "").strip()

    # slot machine is closed (game/closed.py), so its board is no longer offered
    if board not in {"apple_game", "memory_match", "number_speed", "pattern_recall", "gomoku", "janggi"}:
        board = "apple_game"

    BOARD_LABELS = {
        "slot_game": "슬롯머신 랭킹",
        "apple_game": "마지막 잎새 랭킹",
        "memory_match": "카드 매칭 랭킹",
        "number_speed": "넘버 스피드 랭킹",
        "pattern_recall": "패턴 리콜 랭킹",
        "gomoku": "오목 승 수 랭킹",
        "janggi": "장기 승 수 랭킹",
    }
    board_label = BOARD_LABELS[board]

    is_all_seasons = False

    # 슬롯머신은 전체 기간 / 시즌 없음. 그 외 게임은 사과게임과 동일한 시즌(GameSeason)을 공유.
    if board == "slot_game":
        ranking_rows = get_slot_ranking(top_n=None)
        current_season = None
        selected_season = None
        all_seasons = []
    else:
        current_season = GameSeason.get_or_create_current()

        if season_number == "all":
            selected_season = None
            is_all_seasons = True
        elif season_number.isdigit():
            try:
                selected_season = GameSeason.objects.get(number=int(season_number))
            except GameSeason.DoesNotExist:
                selected_season = current_season
        else:
            selected_season = current_season

        if board == "memory_match":
            ranking_rows = get_memory_match_ranking(top_n=None, season=selected_season)
        elif board == "number_speed":
            ranking_rows = get_number_speed_ranking(top_n=None, season=selected_season)
        elif board == "pattern_recall":
            ranking_rows = get_pattern_recall_ranking(top_n=None, season=selected_season)
        elif board == "gomoku":
            ranking_rows = get_gomoku_ranking(top_n=None, season=selected_season)
        elif board == "janggi":
            ranking_rows = get_janggi_ranking(top_n=None, season=selected_season)
        else:
            ranking_rows = get_apple_ranking(top_n=None, season=selected_season)
        all_seasons = list(GameSeason.objects.order_by("-number"))

    return render(request, "game/ranking.html", {
        "title": "게임 랭킹",
        "board": board,
        "board_label": board_label,
        "ranking_rows": ranking_rows,
        "top_rows": group_top_ranks(ranking_rows, top_n=3),
        "current_season": current_season,
        "selected_season": selected_season,
        "all_seasons": all_seasons,
        "is_all_seasons": is_all_seasons,
        "season_rank_rewards": SEASON_RANK_REWARDS,
    })


@login_required
def lobby_view(request):
    latest_messages = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    chat_messages = list(latest_messages)[::-1]
    return render(request, "game/lobby.html", {
        "title": "IPSE 놀이터",
        "chat_messages": chat_messages,
    })


@login_required
def slot_machine_view(request):
    from accounts.models import Attendance
    today = timezone.localdate()
    played_today_count = SlotPlayLog.objects.filter(user=request.user, played_date=today).count()
    checked_in_today = Attendance.objects.filter(user=request.user, date=today).exists()
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    return render(request, "game/slot_machine.html", {
        "title": "낙엽 슬롯머신",
        "played_today_count": played_today_count,
        "checked_in_today": checked_in_today,
        "chat_messages": list(latest)[::-1],
    })


@login_required
def slot_status(request):
    from accounts.models import Attendance
    today = timezone.localdate()
    played_today_count = SlotPlayLog.objects.filter(user=request.user, played_date=today).count()
    checked_in_today = Attendance.objects.filter(user=request.user, date=today).exists()
    return JsonResponse({
        "played_today": played_today_count,
        "checked_in_today": checked_in_today,
        "leaves": request.user.leaves,
    })


@login_required
@require_POST
def slot_spin(request):
    """슬롯머신 스핀 API (일일 1회 제한, 무료 제공)."""
    user = request.user
    today = timezone.localdate()

    with transaction.atomic():
        user_db = User.objects.select_for_update().get(id=user.id)
        played_today_count = SlotPlayLog.objects.filter(user=user_db, played_date=today).count()

        from accounts.models import Attendance
        checked_in_today = Attendance.objects.filter(user=user_db, date=today).exists()
        if not checked_in_today:
            return JsonResponse(
                {"status": "error", "message": "오늘 방명록을 작성해야 슬롯머신에 참여할 수 있습니다!"},
                status=403
            )

        if played_today_count >= 1:
            return JsonResponse(
                {"status": "error", "message": "오늘은 이미 무료 캡슐 뽑기를 진행하셨습니다. 내일 다시 참여해 주세요!"},
                status=400
            )

        s1, s2, s3 = _spin_reels()
        grade, reward = _evaluate(s1, s2, s3)

        description_map = {
            "S": "슬롯머신 💎 잭팟 (S등급)",
            "A": "슬롯머신 ⭐ 당첨 (A등급)",
            "B": "슬롯머신 🔔 당첨 (B등급)",
            "C": "슬롯머신 🍊 당첨 (C등급)",
            "D": "슬롯머신 🍋 당첨 (D등급)",
            "E": "슬롯머신 🍒 당첨 (E등급)",
            "F": "슬롯머신 꽝",
        }

        if reward > 0:
            user_db.adjust_leaves(reward, "SLOT_MACHINE_REWARD", description_map.get(grade, "슬롯머신 당첨"))

        SlotPlayLog.objects.create(user=user_db, result_grade=grade, result_reward=reward)
        user_db.refresh_from_db()

        return JsonResponse({
            "status": "success",
            "grade": grade,
            "reward": reward,
            "reels": [s1, s2, s3],
            "leaves": user_db.leaves,
            "played_today": played_today_count + 1,
        })


@login_required
@require_POST
def slot_debug_spin(request):
    from django.conf import settings
    if not settings.DEBUG:
        return JsonResponse({"error": "forbidden"}, status=403)

    grade = request.POST.get("grade", "S").upper()
    if grade not in ("S", "A", "B", "C", "D", "E", "F"):
        return JsonResponse({"error": "invalid grade"}, status=400)

    today = timezone.localdate()
    reward = {"S": 100, "A": 30, "B": 15, "C": 8, "D": 4, "E": 2, "F": 0}.get(grade, 0)
    symbol_map = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1, "E": 0, "F": 0}
    sym = symbol_map[grade]
    s1, s2, s3 = (sym, sym, sym) if grade != "F" else (0, 1, 2)

    with transaction.atomic():
        user_db = User.objects.select_for_update().get(id=request.user.id)
        SlotPlayLog.objects.filter(user=user_db, played_date=today).delete()

        if reward > 0:
            user_db.adjust_leaves(reward, "SLOT_MACHINE_REWARD", f"[DEBUG] 슬롯머신 {grade}등급")

        SlotPlayLog.objects.create(user=user_db, result_grade=grade, result_reward=reward)
        user_db.refresh_from_db()

    return JsonResponse({
        "status": "success",
        "grade": grade,
        "reward": reward,
        "reels": [s1, s2, s3],
        "leaves": user_db.leaves,
        "played_today": 1,
    })

@login_required
@require_POST
def dismiss_season_reward(request):
    """월말정산 모달 확인 처리 — 미확인 클레임 중 가장 오래된 것을 shown=True 로 변경."""
    from .models import SeasonRewardClaim
    SeasonRewardClaim.objects.filter(user=request.user, shown=False).update(shown=True)
    return JsonResponse({"ok": True})

@login_required
def season_reward_debug(request):
    from django.conf import settings as django_settings
    if not django_settings.DEBUG:
        return JsonResponse({"error": "forbidden"}, status=403)
    from .models import SeasonRewardClaim
    rank = int(request.GET.get("rank", 1))
    reward = {1: 100, 2: 50, 3: 5}.get(rank, 100)
    SeasonRewardClaim.objects.create(
        user=request.user,
        season_label="2026년 06월",
        rank=rank,
        reward=reward,
    )
    from django.shortcuts import redirect
    from django.utils.http import url_has_allowed_host_and_scheme
    next_url = request.GET.get("next", "/")
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        next_url = "/"
    return redirect(next_url)


# ─────────────────────────────────────────────────────────────────────────────
# 하이로우 (Hi-Lo)
# ─────────────────────────────────────────────────────────────────────────────

# 카드 52장의 높낮이: 숫자(2~14, A가 가장 높음) → 같은 숫자면 문양 ♠ > ◆ > ♥ > ♣
HIGHLOW_SUITS = "CHDS"  # 낮은 문양부터


def _highlow_card_index(rank, suit):
    """0(2♣) ~ 51(A♠). 클수록 높은 카드."""
    return (rank - 2) * 4 + HIGHLOW_SUITS.index(suit)


def _highlow_draw_card(current=None):
    """다음 카드 (rank, suit). 현재 카드를 뺀 나머지 51장에서 뽑으므로 완전히 같은 카드(동점)는 나오지 않는다."""
    cards = [(r, s) for r in range(2, 15) for s in HIGHLOW_SUITS if (r, s) != current]
    return random.choice(cards)


def _highlow_multiplier(rank, suit, guess):
    """`guess`(higher/lower)가 맞았을 때 배당 배수 (남은 51장 중 맞는 카드 비율로). 나올 수 없는 방향이면 None."""
    index = _highlow_card_index(rank, suit)
    favorable = (51 - index) if guess == "higher" else index
    if favorable <= 0:
        return None
    return round(HIGHLOW_RTP / (favorable / 51), 4)


def _highlow_state(session):
    """현재 상태 + 다음 선택지별 배당을 함께 내려준다 (프론트에서 버튼 활성/배당 표시용)."""
    return {
        "active": True,
        "bet": session.bet,
        "rank": session.current_rank,
        "suit": session.current_suit,
        "streak": session.streak,
        "potential_payout": session.potential_payout,
        "higher_multiplier": _highlow_multiplier(session.current_rank, session.current_suit, "higher"),
        "lower_multiplier": _highlow_multiplier(session.current_rank, session.current_suit, "lower"),
    }


@login_required
def highlow_view(request):
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    session = HighLowSession.objects.filter(user=request.user).first()
    wallet = PokerChipWallet.objects.filter(user=request.user).first()
    return render(request, "game/highlow.html", {
        "title": "하이로우",
        "chat_messages": list(latest)[::-1],
        "session_state_json": json.dumps(_highlow_state(session) if session else None),
        "min_bet": HIGHLOW_MIN_BET,
        "max_bet": HIGHLOW_MAX_BET,
        "chips": wallet.chips if wallet else 0,
        "chips_per_leaf": POKER_CHIPS_PER_LEAF,
    })


@login_required
@require_POST
def highlow_start(request):
    user = request.user

    if HighLowSession.objects.filter(user=user).exists():
        return JsonResponse({"status": "error", "message": "이미 진행 중인 판이 있습니다."}, status=400)

    try:
        bet = int(json.loads(request.body or "{}").get("bet"))
    except (ValueError, TypeError):
        return JsonResponse({"status": "error", "message": "베팅 금액이 올바르지 않습니다."}, status=400)

    if not (HIGHLOW_MIN_BET <= bet <= HIGHLOW_MAX_BET):
        return JsonResponse(
            {"status": "error", "message": f"베팅은 {HIGHLOW_MIN_BET}~{HIGHLOW_MAX_BET} 칩 사이여야 합니다."},
            status=400,
        )

    with transaction.atomic():
        wallet, _ = PokerChipWallet.objects.select_for_update().get_or_create(user=user)
        if wallet.chips < bet:
            return JsonResponse({"status": "error", "message": "칩이 부족합니다. 먼저 낙엽을 칩으로 충전해주세요."}, status=400)
        wallet.chips -= bet
        wallet.save(update_fields=["chips"])

        rank, suit = _highlow_draw_card()
        session = HighLowSession.objects.create(
            user=user, bet=bet, current_rank=rank, current_suit=suit, streak=0, potential_payout=0,
        )

    return JsonResponse({"status": "success", "chips": wallet.chips, **_highlow_state(session)})


@login_required
@require_POST
def highlow_guess(request):
    user = request.user
    try:
        guess = json.loads(request.body or "{}").get("guess")
    except ValueError:
        guess = None
    if guess not in ("higher", "lower"):
        return JsonResponse({"status": "error", "message": "잘못된 요청입니다."}, status=400)

    with transaction.atomic():
        session = HighLowSession.objects.select_for_update().filter(user=user).first()
        if not session:
            return JsonResponse({"status": "error", "message": "진행 중인 판이 없습니다."}, status=400)

        multiplier = _highlow_multiplier(session.current_rank, session.current_suit, guess)
        if multiplier is None:
            return JsonResponse({"status": "error", "message": "그 카드에서는 선택할 수 없는 방향입니다."}, status=400)

        current = (session.current_rank, session.current_suit)
        next_rank, next_suit = _highlow_draw_card(current)
        # 숫자가 같으면 문양으로 가린다 (같은 카드는 나오지 않으므로 동점이 없다)
        higher = _highlow_card_index(next_rank, next_suit) > _highlow_card_index(*current)
        correct = higher if guess == "higher" else not higher

        if not correct:
            HighLowPlayLog.objects.create(
                user=user, bet=session.bet, streak=session.streak, payout=0, result="busted",
            )
            # 잃은 베팅액은 하우스 계좌로 들어간다
            house = HouseBank.locked()
            house.chips += session.bet
            house.save(update_fields=["chips"])
            prev_rank, prev_suit = current
            session.delete()
            return JsonResponse({
                "status": "success", "result": "bust",
                "prev_rank": prev_rank, "prev_suit": prev_suit, "next_rank": next_rank, "next_suit": next_suit,
                "streak": 0,
            })

        base = session.potential_payout if session.streak > 0 else session.bet
        session.potential_payout = round(base * multiplier)
        session.streak += 1
        session.current_rank, session.current_suit = next_rank, next_suit
        session.save()

    return JsonResponse({"status": "success", "result": "continue", **_highlow_state(session)})


@login_required
@require_POST
def highlow_cashout(request):
    user = request.user
    with transaction.atomic():
        session = HighLowSession.objects.select_for_update().filter(user=user).first()
        if not session or session.streak == 0:
            return JsonResponse({"status": "error", "message": "캐시아웃할 수 있는 판이 없습니다."}, status=400)

        wallet, _ = PokerChipWallet.objects.select_for_update().get_or_create(user=user)
        wallet.chips += session.potential_payout
        wallet.save(update_fields=["chips"])
        # 지급액은 하우스 계좌에서 나간다 (잔액이 모자라면 음수로 내려간다)
        house = HouseBank.locked()
        house.chips -= session.potential_payout
        house.save(update_fields=["chips"])
        HighLowPlayLog.objects.create(
            user=user, bet=session.bet, streak=session.streak, payout=session.potential_payout, result="cashed_out",
        )
        payout, streak = session.potential_payout, session.streak
        session.delete()

    return JsonResponse({"status": "success", "payout": payout, "streak": streak, "chips": wallet.chips})


@login_required
@require_POST
def highlow_buy_chips(request):
    """낙엽 → 칩 충전. 포커 칩 지갑을 그대로 공유하므로 로직은 poker_engine.buy_chips를 재사용."""
    try:
        leaves_amount = int(json.loads(request.body or "{}").get("leaves"))
    except (ValueError, TypeError):
        return JsonResponse({"status": "error", "message": "충전할 낙엽 수가 올바르지 않습니다."}, status=400)

    ok, message = poker_engine.buy_chips(request.user, leaves_amount)
    if not ok:
        return JsonResponse({"status": "error", "message": message}, status=400)

    wallet = PokerChipWallet.objects.get(user=request.user)
    request.user.refresh_from_db()
    return JsonResponse({"status": "success", "chips": wallet.chips, "leaves": request.user.leaves})


@login_required
@require_POST
def highlow_cash_out_chips(request):
    """칩 → 낙엽 환전. 포커 칩 지갑을 그대로 공유하므로 로직은 poker_engine.cash_out_chips를 재사용."""
    try:
        chips_amount = int(json.loads(request.body or "{}").get("chips"))
    except (ValueError, TypeError):
        return JsonResponse({"status": "error", "message": "환전할 칩 수가 올바르지 않습니다."}, status=400)

    ok, message = poker_engine.cash_out_chips(request.user, chips_amount)
    if not ok:
        return JsonResponse({"status": "error", "message": message}, status=400)

    wallet = PokerChipWallet.objects.get(user=request.user)
    request.user.refresh_from_db()
    return JsonResponse({"status": "success", "chips": wallet.chips, "leaves": request.user.leaves})


# ─────────────────────────────────────────────────────────────────────────────
# 친구를 내가 있는 게임 방으로 초대 (사이트 알림 + 웹 푸시)
# ─────────────────────────────────────────────────────────────────────────────

GAME_INVITE_COOLDOWN_SECONDS = 30  # 같은 친구에게 연달아 초대 알림이 쌓이지 않게


def _my_game_spot(user, game):
    """초대할 위치 (이름, 이동 경로). 그 게임에 앉아 있지 않으면 None."""
    from .models import GomokuSeat, GostopSeat, JanggiSeat, PokerSeat, YachtSeat
    if game == "gostop":
        seat = GostopSeat.objects.filter(user=user).select_related("room").first()
        if seat:
            label = "맞고" if seat.room.mode == "matgo" else "고스톱"
            return f"{label} {seat.room_id}번 방", f"/game/gostop/?room={seat.room_id}"
    elif game == "yacht":
        seat = YachtSeat.objects.filter(user=user).first()
        if seat:
            return f"요트 다이스 {seat.room_id}번 방", f"/game/yacht/?room={seat.room_id}"
    elif game == "janggi":
        seat = JanggiSeat.objects.filter(user=user).first()
        if seat:
            return f"장기 {seat.room_id}번 방", f"/game/janggi/?room={seat.room_id}"
    elif game == "gomoku":
        seat = GomokuSeat.objects.filter(user=user).first()
        if seat:
            return f"오목 {seat.room_id}번 방", f"/game/gomoku/?room={seat.room_id}"
    elif game == "poker":
        if PokerSeat.objects.filter(user=user).exists():
            return "포커 테이블", "/game/poker/"
    return None


@login_required
@require_POST
def game_invite(request):
    from datetime import timedelta
    from accounts.friends import are_friends, notify
    from accounts.models import Notification
    me = request.user
    try:
        data = json.loads(request.body or "{}")
        friend = User.objects.filter(pk=int(data.get("user_id")), is_active=True).first()
    except (TypeError, ValueError):
        friend = None
    if not friend or not are_friends(me, friend):
        return JsonResponse({"ok": False, "message": "친구에게만 초대를 보낼 수 있습니다."}, status=400)
    spot = _my_game_spot(me, data.get("game"))
    if not spot:
        return JsonResponse({"ok": False, "message": "방에 들어가 있을 때 초대할 수 있습니다."}, status=400)
    recent = Notification.objects.filter(
        recipient=friend, sender=me, notification_type="game_invite",
        created_at__gte=timezone.now() - timedelta(seconds=GAME_INVITE_COOLDOWN_SECONDS),
    ).exists()
    if recent:
        return JsonResponse({"ok": False, "message": "방금 초대했어요. 잠시 후 다시 보낼 수 있습니다."}, status=400)
    name, link = spot
    notify(friend, me, "game_invite", f"{me.display_chat_name}님이 {name}에 초대했어요.", link)
    return JsonResponse({"ok": True})


# ─────────────────────────────────────────────────────────────────────────────
# 트릭 오어 트릿: 사탕 골목 지도 (할로윈 이벤트 사탕) — 로직은 game/trick_or_treat.py, 사탕은 accounts/treats.py
# ─────────────────────────────────────────────────────────────────────────────

def _treat_ranking_view(user):
    from accounts import treats
    rows = treats.ranking()
    top = [{"rank": r["rank"], "user_id": r["user"].pk, "name": r["user"].display_chat_name,
            "picture": r["user"].get_picture(), "treats": r["treats"], "is_me": r["user"].pk == user.pk}
           for r in rows[:treats.TREAT_RANKING_SIZE]]
    mine = next((r for r in rows if r["user"].pk == user.pk), None)
    return {"top": top, "my_rank": mine["rank"] if mine else None, "my_total": mine["treats"] if mine else 0}


def _trick_or_treat_payload(user):
    from accounts import treats
    from . import trick_or_treat
    return dict(trick_or_treat.state_for(user), ranking=_treat_ranking_view(user),
                event_end=treats.TREAT_EVENT_END.isoformat(), exchange_rate=treats.TREAT_TO_LEAF_RATE)


@login_required
def trick_or_treat_view(request):
    from accounts import treats
    latest = LobbyChatMessage.objects.select_related("user").order_by("-created_at")[:50]
    return render(request, "game/trick_or_treat.html", {
        "title": "트릭 오어 트릿",
        "chat_messages": list(latest)[::-1],
        "state": _trick_or_treat_payload(request.user),
        "event_end": treats.TREAT_EVENT_END,
    })


def _tot_response(request, ok, result):
    if not ok:
        return JsonResponse({"ok": False, "message": result}, status=400)
    return JsonResponse({"ok": True, "result": result, "state": _trick_or_treat_payload(request.user)})


@login_required
@require_POST
def trick_or_treat_start(request):
    from . import trick_or_treat
    return _tot_response(request, *trick_or_treat.start(request.user))


@login_required
@require_POST
def trick_or_treat_submit(request):
    from . import trick_or_treat
    try:
        route = json.loads(request.body or "{}").get("route")
    except ValueError:
        route = None
    return _tot_response(request, *trick_or_treat.submit(request.user, route))


@login_required
@require_POST
def trick_or_treat_exchange(request):
    from accounts import treats
    try:
        amount = json.loads(request.body or "{}").get("amount")
    except ValueError:
        amount = None
    ok, message = treats.exchange_to_leaves(request.user, amount)
    if not ok:
        return JsonResponse({"ok": False, "message": message}, status=400)
    return JsonResponse({"ok": True, "message": message, "state": _trick_or_treat_payload(request.user)})
