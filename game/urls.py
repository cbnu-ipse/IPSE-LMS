from django.urls import path
from django.conf import settings
from . import views
from .closed import closed_game, lock, unlock

urlpatterns = [
    path("", views.lobby_view, name="game_lobby"),
    path("closed/unlock/", unlock, name="playground_unlock"),
    path("closed/lock/", lock, name="playground_lock"),
    path("slot-machine/", closed_game(views.slot_machine_view), name="slot_machine"),
    path("slot/status/", closed_game(views.slot_status), name="slot_status"),
    path("slot/spin/", closed_game(views.slot_spin), name="slot_spin"),
    path("apple-game/", views.apple_game_view, name="apple_game"),
    path("apple-game/score/", views.save_apple_score, name="apple_game_score"),
    path("apple-game/ranking/", views.apple_game_ranking, name="apple_game_ranking"),
    path("memory-match/", views.memory_match_view, name="memory_match"),
    path("memory-match/score/", views.save_memory_match_score, name="memory_match_score"),
    path("memory-match/ranking/", views.memory_match_ranking, name="memory_match_ranking"),
    path("number-speed/", views.number_speed_view, name="number_speed"),
    path("number-speed/score/", views.save_number_speed_score, name="number_speed_score"),
    path("number-speed/ranking/", views.number_speed_ranking, name="number_speed_ranking"),
    path("pattern-recall/", views.pattern_recall_view, name="pattern_recall"),
    path("pattern-recall/score/", views.save_pattern_recall_score, name="pattern_recall_score"),
    path("pattern-recall/ranking/", views.pattern_recall_ranking, name="pattern_recall_ranking"),
    path("poker/", closed_game(views.poker_view), name="poker"),
    path("gostop/", closed_game(views.gostop_view), name="gostop"),
    path("yacht/", closed_game(views.yacht_view), name="yacht"),
    path("gomoku/", views.gomoku_view, name="gomoku"),
    path("janggi/", views.janggi_view, name="janggi"),
    path("cops/", views.untitled_view, name="cops_robbers"),
    path("invite/", views.game_invite, name="game_invite"),
    path("trick-or-treat/", views.trick_or_treat_view, name="trick_or_treat"),
    path("trick-or-treat/start/", views.trick_or_treat_start, name="trick_or_treat_start"),
    path("trick-or-treat/submit/", views.trick_or_treat_submit, name="trick_or_treat_submit"),
    path("trick-or-treat/exchange/", views.trick_or_treat_exchange, name="trick_or_treat_exchange"),
    path("highlow/", closed_game(views.highlow_view), name="highlow"),
    path("highlow/start/", closed_game(views.highlow_start), name="highlow_start"),
    path("highlow/guess/", closed_game(views.highlow_guess), name="highlow_guess"),
    path("highlow/cashout/", closed_game(views.highlow_cashout), name="highlow_cashout"),
    path("highlow/buy-chips/", closed_game(views.highlow_buy_chips), name="highlow_buy_chips"),
    path("highlow/cash-out-chips/", closed_game(views.highlow_cash_out_chips), name="highlow_cash_out_chips"),
    path("slot/ranking/", closed_game(views.slot_ranking), name="slot_ranking"),
    path("ranking/", views.game_ranking_view, name="game_ranking"),
    path("season-reward/dismiss/", views.dismiss_season_reward, name="season_reward_dismiss"),
]

if settings.DEBUG:
    urlpatterns += [
        path("slot/debug-spin/", closed_game(views.slot_debug_spin), name="slot_debug_spin"),
        path("season-reward/debug/", views.season_reward_debug, name="season_reward_debug"),
    ]
