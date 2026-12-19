from unittest import skip
import asyncio
import json
from datetime import timedelta
from unittest.mock import patch

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from . import consumers as game_consumers, poker_engine, views as game_views
from .models import HouseBank, PokerSeat, PokerTable, PokerChipWallet, HighLowSession, HighLowPlayLog
from .poker_engine import evaluate_best_of_7, _build_side_pots


class PokerHandEvaluatorTestCase(TestCase):
    """카드 평가 로직이 표준 포커 족보 순서를 지키는지 확인 (money path 핵심 로직)."""

    def test_category_ordering(self):
        royal_flush = evaluate_best_of_7(["AS", "KS", "QS", "JS", "TS", "2H", "3D"])
        straight_flush = evaluate_best_of_7(["9S", "8S", "7S", "6S", "5S", "2H", "3D"])
        four_kind = evaluate_best_of_7(["AS", "AH", "AD", "AC", "2H", "3D", "4C"])
        full_house = evaluate_best_of_7(["AS", "AH", "AD", "2C", "2H", "3D", "4C"])
        flush = evaluate_best_of_7(["AS", "KS", "9S", "5S", "2S", "2H", "3D"])
        straight = evaluate_best_of_7(["9S", "8H", "7D", "6C", "5S", "2H", "3D"])
        # 주의: 키커에 5-4-3-2를 함께 넣으면 A와 묶여 휠 스트레이트(A-2-3-4-5)가
        # 숨어버려 트리플/투페어/원페어보다 강하게 평가된다. 아래 키커들은 그런
        # 5연속 조합이 생기지 않도록 골랐다.
        trips = evaluate_best_of_7(["AS", "AH", "AD", "9C", "7H", "4D", "2C"])
        two_pair = evaluate_best_of_7(["AS", "AH", "5D", "5C", "9H", "7D", "2C"])
        one_pair = evaluate_best_of_7(["AS", "AH", "9D", "7C", "2H", "3D", "4C"])
        high_card = evaluate_best_of_7(["AS", "KH", "9D", "5C", "2H", "3D", "7C"])

        ordering = [
            high_card, one_pair, two_pair, trips, straight,
            flush, full_house, four_kind, straight_flush, royal_flush,
        ]
        for weaker, stronger in zip(ordering, ordering[1:]):
            self.assertLess(weaker, stronger)

    def test_wheel_straight_is_five_high(self):
        wheel = evaluate_best_of_7(["AS", "2H", "3D", "4C", "5S", "9H", "KD"])
        six_high = evaluate_best_of_7(["6S", "2H", "3D", "4C", "5S", "9H", "KD"])
        self.assertEqual(wheel[0], 4)   # 스트레이트 카테고리
        self.assertEqual(wheel[1], 5)   # 하이카드는 5 (A는 최하위 취급)
        self.assertLess(wheel, six_high)


class PokerSidePotTestCase(TestCase):
    """짧은 스택 올인이 섞였을 때 사이드팟이 정확히 나뉘는지 확인."""

    def test_uneven_all_ins_split_into_side_pots(self):
        # A: 50 올인, B: 150 올인, C: 150 콜 (전부 컨트리뷰션 == 최종 상태)
        a = PokerSeat(seat_number=0, contributed_total=50, status="all_in")
        b = PokerSeat(seat_number=1, contributed_total=150, status="all_in")
        c = PokerSeat(seat_number=2, contributed_total=150, status="active")

        pots = _build_side_pots([a, b, c])

        self.assertEqual(len(pots), 2)
        main_pot, side_pot = pots
        self.assertEqual(main_pot["amount"], 150)  # 50 * 3명
        self.assertEqual({s.seat_number for s in main_pot["eligible"]}, {0, 1, 2})
        self.assertEqual(side_pot["amount"], 200)  # (150-50) * 2명
        self.assertEqual({s.seat_number for s in side_pot["eligible"]}, {1, 2})

    def test_folded_contribution_stays_in_pot_but_not_eligible(self):
        a = PokerSeat(seat_number=0, contributed_total=100, status="folded")
        b = PokerSeat(seat_number=1, contributed_total=100, status="active")

        pots = _build_side_pots([a, b])

        self.assertEqual(len(pots), 1)
        self.assertEqual(pots[0]["amount"], 200)
        self.assertEqual({s.seat_number for s in pots[0]["eligible"]}, {1})


class PokerNextHandSchedulingTestCase(TestCase):
    """회귀 테스트: 핸드가 끝나도 table.status가 'playing'에 남아있으면
    next_deadline_at()/process_due_deadlines()가 next_hand_at을 절대 보지 않아
    "카운트다운은 뜨는데 다음 핸드가 시작을 안 함" 상태로 영원히 멈췄던 버그."""

    def _seat_two_active_players(self):
        table = PokerTable.create_with_seats("intermediate")
        u1 = User.objects.create_user(username="p1", password="x")
        u2 = User.objects.create_user(username="p2", password="x")
        seats = {s.seat_number: s for s in table.seats.all()}
        s0, s1 = seats[0], seats[1]
        s0.user, s0.stack, s0.status, s0.contributed_total = u1, 19000, "active", 1000
        s0.hole_cards = ["AS", "KS"]
        s1.user, s1.stack, s1.status, s1.contributed_total = u2, 19000, "active", 1000
        s1.hole_cards = ["2H", "3D"]
        s0.save()
        s1.save()
        table.status = "playing"
        table.round = "river"
        table.pot = 2000
        table.dealer_seat = 0
        table.community_cards = ["4C", "5C", "6C", "7H", "9D"]
        table.save()
        return table, {0: s0, 1: s1}

    def test_finish_hand_with_two_remaining_marks_table_waiting(self):
        table, seats_by_number = self._seat_two_active_players()

        poker_engine._finish_hand(table, seats_by_number)

        table.refresh_from_db()
        self.assertEqual(table.status, "waiting")
        self.assertIsNotNone(table.next_hand_at)

    def test_process_due_deadlines_deals_next_hand_once_due(self):
        table, seats_by_number = self._seat_two_active_players()
        poker_engine._finish_hand(table, seats_by_number)

        table.refresh_from_db()
        table.next_hand_at = timezone.now() - timedelta(seconds=1)
        table.save()

        poker_engine.process_due_deadlines()

        table.refresh_from_db()
        self.assertEqual(table.status, "playing")
        self.assertEqual(table.round, "preflop")
        self.assertEqual(table.hand_number, 1)

    def test_process_due_deadlines_recovers_when_turn_seat_is_no_longer_active(self):
        """회귀 테스트: 턴을 가진 좌석이 (관리자 조작 등으로) active가 아니게
        되면, 기존 코드는 아무 것도 하지 않아 turn_deadline만 과거에 남은 채
        게임이 영원히 멈췄다. 다음 액션 가능한 사람에게 턴이 넘어가야 한다."""
        table, seats_by_number = self._seat_two_active_players()
        s0, s1 = seats_by_number[0], seats_by_number[1]
        table.current_turn_seat = 0
        table.turn_deadline = timezone.now() - timedelta(seconds=1)
        table.save()
        s0.status = "empty"  # 좌석이 강제로 비워진 상황을 재현
        s0.user = None
        s0.save()

        poker_engine.process_due_deadlines()

        table.refresh_from_db()
        s1.refresh_from_db()
        # 액션 가능한 사람이 s1 하나뿐이므로 핸드가 그대로 종료되며 팟을 가져가야 한다
        self.assertEqual(table.pot, 0)
        self.assertGreater(s1.stack, 19000)
        self.assertIsNone(table.turn_deadline)


@skip("closed for legal reasons: game/closed.py")
class HighLowGameTestCase(TestCase):
    """회귀 테스트: 하이로우 베팅/정산이 (포커와 공유하는) 칩 지갑 잔액과 어긋나지 않는지 확인 (money path 핵심 로직)."""

    def setUp(self):
        self.user = User.objects.create_user(username="hl1", password="x")
        self.wallet = PokerChipWallet.objects.create(user=self.user, chips=1000)
        self.client.force_login(self.user)

    def _post(self, path, payload=None):
        return self.client.post(
            f"/game/highlow/{path}/",
            data=json.dumps(payload or {}),
            content_type="application/json",
        )

    def test_multiplier_is_none_for_impossible_direction(self):
        self.assertIsNone(game_views._highlow_multiplier(2, "C", "lower"))    # 2♣보다 낮은 카드는 없음
        self.assertIsNone(game_views._highlow_multiplier(14, "S", "higher"))  # A♠보다 높은 카드는 없음
        self.assertIsNotNone(game_views._highlow_multiplier(14, "H", "higher"))  # A♥ 위에는 A♠, A◆가 있다
        self.assertIsNotNone(game_views._highlow_multiplier(8, "S", "higher"))

    def test_suit_breaks_ties_and_same_card_never_drawn(self):
        idx = game_views._highlow_card_index
        self.assertGreater(idx(7, "S"), idx(7, "D"))
        self.assertGreater(idx(7, "D"), idx(7, "H"))
        self.assertGreater(idx(7, "H"), idx(7, "C"))
        self.assertGreater(idx(8, "C"), idx(7, "S"))
        self.assertEqual((idx(2, "C"), idx(14, "S")), (0, 51))
        for _ in range(300):
            self.assertNotEqual(game_views._highlow_draw_card((7, "H")), (7, "H"))
        # 배당: 51장 중 맞는 장수 기준 (7♥ 위 카드 = 51 - 21 = 30장)
        self.assertEqual(game_views._highlow_multiplier(7, "H", "higher"), round(0.92 / (30 / 51), 4))

    def test_same_rank_higher_suit_wins_higher_guess(self):
        self.client.force_login(self.user)
        with patch.object(game_views, "_highlow_draw_card", return_value=(9, "H")):
            self.client.post("/game/highlow/start/", data='{"bet": 10}', content_type="application/json")
        with patch.object(game_views, "_highlow_draw_card", return_value=(9, "S")):
            res = self.client.post("/game/highlow/guess/", data='{"guess": "higher"}', content_type="application/json").json()
        self.assertEqual((res["result"], res["rank"], res["suit"]), ("continue", 9, "S"))
        with patch.object(game_views, "_highlow_draw_card", return_value=(9, "C")):
            res = self.client.post("/game/highlow/guess/", data='{"guess": "higher"}', content_type="application/json").json()
        self.assertEqual((res["result"], res["next_suit"]), ("bust", "C"))

    def test_start_rejected_when_chip_wallet_insufficient(self):
        self.wallet.chips = 3  # 최소 베팅(5)보다 적은 칩만 보유
        self.wallet.save()
        res = self._post("start", {"bet": 5})
        self.assertEqual(res.status_code, 400)
        self.assertFalse(HighLowSession.objects.filter(user=self.user).exists())

    def test_start_deducts_bet_and_creates_session(self):
        with patch.object(game_views, "_highlow_draw_card", return_value=(8, "H")):
            res = self._post("start", {"bet": 10})
        self.assertEqual(res.status_code, 200)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.chips, 990)
        self.assertTrue(HighLowSession.objects.filter(user=self.user).exists())

    def test_correct_guess_increases_streak_and_payout(self):
        with patch.object(game_views, "_highlow_draw_card", return_value=(8, "H")):
            self._post("start", {"bet": 10})
        with patch.object(game_views, "_highlow_draw_card", return_value=(12, "H")):
            res = self._post("guess", {"guess": "higher"})
        data = res.json()
        self.assertEqual(data["result"], "continue")
        session = HighLowSession.objects.get(user=self.user)
        self.assertEqual(session.streak, 1)
        self.assertEqual(session.current_rank, 12)
        self.assertGreater(session.potential_payout, 10)  # 베팅액보다 커야 정상 배당

    def test_correct_guess_at_min_bet_still_grows_payout(self):
        # 회귀 테스트: int()로 소수점을 버리면 최소 베팅 시 배당이 반올림 전까지
        # 그대로 남아 배수가 적용 안 되는 것처럼 보였던 버그 (round()로 수정).
        with patch.object(game_views, "_highlow_draw_card", return_value=(8, "H")):
            self._post("start", {"bet": game_views.HIGHLOW_MIN_BET})
        with patch.object(game_views, "_highlow_draw_card", return_value=(12, "H")):
            res = self._post("guess", {"guess": "higher"})
        data = res.json()
        self.assertEqual(data["result"], "continue")
        session = HighLowSession.objects.get(user=self.user)
        self.assertGreater(session.potential_payout, game_views.HIGHLOW_MIN_BET)

    def test_wrong_guess_busts_and_forfeits_bet(self):
        house_before = HouseBank.objects.get_or_create(pk=1)[0].chips
        with patch.object(game_views, "_highlow_draw_card", return_value=(8, "H")):
            self._post("start", {"bet": 10})
        with patch.object(game_views, "_highlow_draw_card", return_value=(3, "H")):
            res = self._post("guess", {"guess": "higher"})
        data = res.json()
        self.assertEqual(data["result"], "bust")
        self.assertFalse(HighLowSession.objects.filter(user=self.user).exists())
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.chips, 990)  # 베팅액은 시작 시점에 이미 차감, 환불 없음
        self.assertEqual(HouseBank.objects.get(pk=1).chips, house_before + 10)  # 잃은 베팅액은 하우스로
        log = HighLowPlayLog.objects.get(user=self.user)
        self.assertEqual(log.result, "busted")
        self.assertEqual(log.payout, 0)

    def test_cashout_pays_out_and_clears_session(self):
        with patch.object(game_views, "_highlow_draw_card", return_value=(8, "H")):
            self._post("start", {"bet": 10})
        with patch.object(game_views, "_highlow_draw_card", return_value=(12, "H")):
            self._post("guess", {"guess": "higher"})
        expected_payout = HighLowSession.objects.get(user=self.user).potential_payout

        res = self._post("cashout")
        data = res.json()

        self.assertEqual(data["payout"], expected_payout)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.chips, 990 + expected_payout)
        self.assertFalse(HighLowSession.objects.filter(user=self.user).exists())
        log = HighLowPlayLog.objects.get(user=self.user, result="cashed_out")
        self.assertEqual(log.streak, 1)

    def test_cashout_is_paid_from_house_and_can_go_negative(self):
        HouseBank.objects.update_or_create(pk=1, defaults={"chips": 0})
        with patch.object(game_views, "_highlow_draw_card", return_value=(8, "H")):
            self._post("start", {"bet": 10})
        with patch.object(game_views, "_highlow_draw_card", return_value=(12, "H")):
            self._post("guess", {"guess": "higher"})
        payout = self._post("cashout").json()["payout"]
        self.assertEqual(HouseBank.objects.get(pk=1).chips, -payout)  # 잔액이 없어도 지급하고 음수로

    def test_cashout_without_any_correct_guess_is_rejected(self):
        with patch.object(game_views, "_highlow_draw_card", return_value=(8, "H")):
            self._post("start", {"bet": 10})
        res = self._post("cashout")
        self.assertEqual(res.status_code, 400)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.chips, 990)  # 거부됐으니 잔액 변화 없어야 함

    def test_buy_chips_converts_leaves_to_shared_poker_wallet(self):
        self.user.leaves = 5
        self.user.save()
        res = self._post("buy-chips", {"leaves": 2})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["leaves"], 3)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.chips, 1000 + 2 * 1000)

    def test_cash_out_chips_converts_shared_poker_wallet_to_leaves(self):
        res = self._post("cash-out-chips", {"chips": 1000})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["leaves"], 1)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.chips, 0)


class PokerRoomTestCase(TestCase):
    """포커 방: 만들기/입장/AI 추가/퇴장, 단계별 바이인 범위와 블라인드."""

    def _wallet_user(self, username, chips=10000):
        user = User.objects.create_user(username=username, password="x")
        PokerChipWallet.objects.create(user=user, chips=chips)
        return user

    def test_capacity_choice(self):
        a = self._wallet_user("cap")
        self.assertFalse(poker_engine.create_table(a, "intermediate", 5)[0])  # 2/4/6만
        ok, table_id = poker_engine.create_table(a, "intermediate", 2)
        self.assertTrue(ok)
        self.assertEqual(PokerTable.objects.get(pk=table_id).seats.count(), 2)
        self.assertEqual(poker_engine.get_state_for(a)["table"]["capacity"], 2)

    def test_create_join_and_last_human_leaving_closes_room(self):
        a, b = self._wallet_user("p1"), self._wallet_user("p2")
        ok, table_id = poker_engine.create_table(a, "intermediate")
        self.assertTrue(ok, table_id)
        self.assertEqual(poker_engine.join_table(b, table_id), (True, table_id))
        self.assertEqual(sorted(PokerSeat.objects.filter(user__isnull=False).values_list("seat_number", flat=True)), [0, 1])
        self.assertIsNotNone(PokerTable.objects.get().next_hand_at)  # 두 명이 모이면 첫 핸드 예약
        poker_engine.stand_up(b)
        poker_engine.stand_up(a)
        self.assertFalse(PokerTable.objects.exists())  # 사람이 모두 나가면 방이 지워진다
        self.assertEqual(PokerChipWallet.objects.get(user=a).chips, 10000)

    def test_player_action_when_not_seated_fails_gracefully(self):
        user = self._wallet_user("p3")
        ok, err = poker_engine.player_action(user, "check", 0)
        self.assertFalse(ok)
        self.assertIsInstance(err, str)

    def test_tier_buy_in_range(self):
        rich = self._wallet_user("rich", 150000)
        poor = self._wallet_user("poor", 999)
        self.assertFalse(poker_engine.create_table(poor, "beginner")[0])  # 초보 최소 1,000
        self.assertEqual(PokerChipWallet.objects.get(user=poor).chips, 999)
        poker_engine.create_table(rich, "beginner")
        self.assertEqual(PokerSeat.objects.get(user=rich).stack, 9999)  # 초보 최대 9,999까지만 들고 앉음
        self.assertEqual(PokerChipWallet.objects.get(user=rich).chips, 150000 - 9999)
        poker_engine.stand_up(rich)
        poker_engine.create_table(rich, "expert")
        self.assertEqual(PokerSeat.objects.get(user=rich).stack, 150000)  # 고수는 무제한

    def test_blinds_follow_tier(self):
        table = PokerTable.create_with_seats("beginner")
        self.assertEqual(poker_engine.blinds(table), (10, 20))
        self.assertEqual(poker_engine.blinds(PokerTable.create_with_seats("expert")), (1000, 2000))

    def test_add_bot_uses_house_chips_and_yields_seat(self):
        from .models import HouseBank
        HouseBank.objects.create(pk=1, chips=10 ** 6)
        a = self._wallet_user("host", 20000)
        ok, table_id = poker_engine.create_table(a, "intermediate", 4)
        for _ in range(3):
            self.assertTrue(poker_engine.add_bot(a)[0])
        self.assertFalse(poker_engine.add_bot(a)[0])  # 4석 가득
        bot_stacks = list(PokerSeat.objects.filter(user__is_bot=True).values_list("stack", flat=True))
        self.assertEqual(bot_stacks, [20000] * 3)  # 방에서 가장 큰 사람 스택만큼
        self.assertEqual(HouseBank.objects.get(pk=1).chips, 10 ** 6 - 20000 * 3)
        b = self._wallet_user("guest")
        self.assertTrue(poker_engine.join_table(b, table_id)[0])  # 대기 중이면 AI가 바로 비켜줌
        self.assertEqual(PokerSeat.objects.filter(user__is_bot=True).count(), 2)
        poker_engine.stand_up(b)
        poker_engine.stand_up(a)
        self.assertFalse(PokerSeat.objects.filter(user__isnull=False).exists())
        self.assertEqual(HouseBank.objects.get(pk=1).chips, 10 ** 6)  # AI 칩은 모두 하우스로


class LobbyPresenceTestCase(TestCase):
    """실시간 접속자 목록: 같은 유저의 여러 탭은 한 명으로 세고, 마지막 탭이
    닫힐 때만 목록에서 빠져야 한다. presence=1 로 연결한 소켓만 목록을 받는다."""

    def tearDown(self):
        game_consumers._online_users.clear()
        game_consumers._activity_lock = None

    async def _connect(self, user, presence=True):
        comm = WebsocketCommunicator(
            game_consumers.LobbyChatConsumer.as_asgi(),
            "/ws/lobby/chat/" + ("?presence=1" if presence else ""),
        )
        comm.scope["user"] = user
        connected, _ = await comm.connect()
        self.assertTrue(connected)
        return comm

    async def test_presence_counts_tabs_per_user(self):
        u1 = await database_sync_to_async(User.objects.create_user)(username="on1", password="x")
        u2 = await database_sync_to_async(User.objects.create_user)(username="on2", password="x")

        watcher = await self._connect(u1)
        msg = await watcher.receive_json_from()
        self.assertEqual([u["user_id"] for u in msg["users"]], [u1.id])

        other = await self._connect(u2, presence=False)  # 목록은 안 받는 게임 페이지
        msg = await watcher.receive_json_from()
        self.assertEqual({u["user_id"] for u in msg["users"]}, {u1.id, u2.id})

        second_tab = await self._connect(u2, presence=False)
        await second_tab.disconnect()  # 탭 하나 닫아도 아직 접속 중
        self.assertTrue(await watcher.receive_nothing())

        await other.disconnect()
        msg = await watcher.receive_json_from()
        self.assertEqual([u["user_id"] for u in msg["users"]], [u1.id])
        self.assertTrue(await other.receive_nothing())
        await watcher.disconnect()

    async def test_live_chat_time_is_korean_time(self):
        """회귀 테스트: 실시간 채팅 시각이 UTC로 나가 9시간 이르게 찍혔다 (이전 기록은 한국 시간)."""
        u = await database_sync_to_async(User.objects.create_user)(username="chat1", password="x")
        comm = await self._connect(u, presence=False)
        await comm.send_json_to({"message": "안녕"})
        msg = await comm.receive_json_from()
        saved = await database_sync_to_async(lambda: __import__("game.models", fromlist=["x"]).LobbyChatMessage.objects.get())()
        self.assertEqual(msg["created_at"], timezone.localtime(saved.created_at).strftime("%H:%M"))
        self.assertNotEqual(timezone.localtime(saved.created_at).utcoffset(), timedelta(0))  # 서버 시간대가 KST
        await comm.disconnect()


class LobbyFriendActivityTestCase(TestCase):
    """접속자 목록에서 친구가 무엇을 하는 중인지 보인다 (친구에게만). 안 하면 '로비'."""

    databases = {"default", "beta_judge"}

    def tearDown(self):
        game_consumers._online_users.clear()
        game_consumers._activity_lock = None

    async def _connect(self, user, game="lobby", presence=True):
        comm = WebsocketCommunicator(game_consumers.LobbyChatConsumer.as_asgi(),
                                     f"/ws/lobby/chat/?{'presence=1&' if presence else ''}game={game}")
        comm.scope["user"] = user
        connected, _ = await comm.connect()
        self.assertTrue(connected)
        return comm

    async def _latest(self, comm):
        """지금까지 도착한 접속자 목록 중 마지막 것."""
        last = None
        while not await comm.receive_nothing(timeout=0.2):
            msg = await comm.receive_json_from()
            if msg.get("type") == "presence":
                last = msg
        return last

    async def _setup(self):
        from accounts.models import Friendship
        make = database_sync_to_async(User.objects.create_user)
        self.a, self.b, self.c = await make(username="fa", password="x"), await make(username="fb", password="x"), \
            await make(username="fc", password="x")
        await database_sync_to_async(Friendship.objects.create)(from_user=self.a, to_user=self.b, status="accepted")

    async def test_friend_sees_arcade_activity_and_stranger_does_not(self):
        await self._setup()
        watcher = await self._connect(self.a)
        stranger = await self._connect(self.c)
        b_tab = await self._connect(self.b, game="slot_machine", presence=False)   # 참조를 잡아 둬야 연결이 유지된다
        a_view = await self._latest(watcher)
        by_id = {u["user_id"]: u for u in a_view["users"]}
        self.assertEqual(by_id[self.b.id]["activity"], "학점 캡슐 슬롯머신")      # 친구: 플레이 중인 게임
        c_view = await self._latest(stranger)
        self.assertNotIn("activity", {u["user_id"]: u for u in c_view["users"]}[self.b.id])   # 친구 아님: 안 보임
        await b_tab.disconnect()
        await watcher.disconnect()
        await stranger.disconnect()

    async def test_room_game_counts_only_when_seated_otherwise_lobby(self):
        await self._setup()
        await database_sync_to_async(PokerChipWallet.objects.create)(user=self.b, chips=10000)
        watcher = await self._connect(self.a)
        b_tab = await self._connect(self.b, game="poker", presence=False)       # 포커 화면만 연 상태 = 로비
        view = await self._latest(watcher)
        self.assertEqual({u["user_id"]: u for u in view["users"]}[self.b.id]["activity"], "로비")

        ok, _ = await database_sync_to_async(poker_engine.create_table)(self.b, "intermediate")
        self.assertTrue(ok)
        await game_consumers._refresh_activity(force=True)
        view = await self._latest(watcher)
        self.assertEqual({u["user_id"]: u for u in view["users"]}[self.b.id]["activity"], "포커")

        await database_sync_to_async(poker_engine.stand_up)(self.b)      # 일어나면 다시 로비
        await game_consumers._refresh_activity(force=True)
        view = await self._latest(watcher)
        self.assertEqual({u["user_id"]: u for u in view["users"]}[self.b.id]["activity"], "로비")
        await b_tab.disconnect()
        await watcher.disconnect()

    def test_seated_games_label_blackjack_and_unknown_page_is_lobby(self):
        from .models import PokerTable
        user = User.objects.create_user(username="bj", password="x")
        table = PokerTable.create_with_seats("intermediate", capacity=2, game_type="blackjack")
        seat = table.seats.first()
        seat.user = user
        seat.save()
        self.assertEqual(game_consumers._seated_games([user.id]), {user.id: "블랙잭"})
        self.assertEqual(game_consumers._page_slug(b"presence=1&game=nope"), "lobby")
        self.assertEqual(game_consumers._page_slug(b"presence=1&game=yacht"), "yacht")


class PokerDisconnectGraceTestCase(TestCase):
    """회귀 테스트: 앉은 채로 연결만 끊고 다시는 접속하지 않으면(새로고침이 아닌
    이탈) 유예시간 뒤에 자리에서 자동으로 내려가야 한다 — 그렇지 않으면
    2명 미만이라 핸드가 돌지 않는 한 자리를 영원히 차지하는 버그가 난다."""

    def setUp(self):
        self.user = User.objects.create_user(username="afk1", password="x")
        PokerChipWallet.objects.create(user=self.user, chips=10000)
        ok, _ = poker_engine.create_table(self.user, "intermediate")
        self.assertTrue(ok)

    def tearDown(self):
        game_consumers._disconnect_grace_tasks.clear()

    async def test_disconnect_grace_vacates_seat_after_timeout(self):
        with patch.object(game_consumers, "POKER_DISCONNECT_GRACE_SECONDS", 0):
            await game_consumers._schedule_disconnect_grace(self.user)
        seated = await database_sync_to_async(PokerSeat.objects.filter(user=self.user).exists)()
        self.assertFalse(seated)

    async def test_reconnect_cancels_pending_grace_vacate(self):
        task = asyncio.create_task(game_consumers._schedule_disconnect_grace(self.user))
        game_consumers._disconnect_grace_tasks[self.user.id] = task
        await asyncio.sleep(0)  # 태스크가 asyncio.sleep()에 들어갈 때까지 양보
        game_consumers._cancel_disconnect_grace(self.user.id)
        await asyncio.sleep(0)  # 취소가 반영될 시간을 준다
        seated = await database_sync_to_async(PokerSeat.objects.filter(user=self.user).exists)()
        self.assertTrue(seated)  # 취소됐으니 자리 유지


class PokerWatchdogResilienceTestCase(TransactionTestCase):
    """회귀 테스트: 워치독 루프가 한 틱에서 예외를 만나면 조용히 죽어버려서,
    누군가 새 WS 메시지를 보내 다시 살리기 전까지 턴 진행/다음 핸드 시작이
    영원히 멈추는 사고가 있었다. 예외를 삼키고 계속 재시도해야 한다.
    워치독은 별도 스레드(다른 DB 연결)에서 돌므로 데이터가 커밋되는 TransactionTestCase를 쓴다."""

    def setUp(self):
        u1 = User.objects.create_user(username="w1", password="x")
        u2 = User.objects.create_user(username="w2", password="x")
        PokerChipWallet.objects.bulk_create([
            PokerChipWallet(user=u1, chips=10000),
            PokerChipWallet(user=u2, chips=10000),
        ])
        ok, table_id = poker_engine.create_table(u1, "intermediate")
        self.assertTrue(ok)
        self.assertTrue(poker_engine.join_table(u2, table_id)[0])
        self.table = PokerTable.objects.get(pk=table_id)
        self.table.next_hand_at = timezone.now() - timedelta(seconds=1)
        self.table.save()

    async def test_watchdog_retries_after_a_failing_tick(self):
        real_process_due_deadlines = poker_engine.process_due_deadlines
        call_count = {"n": 0}

        def flaky_process_due_deadlines():
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("simulated failure")
            return real_process_due_deadlines()

        with patch.object(poker_engine, "process_due_deadlines", side_effect=flaky_process_due_deadlines), \
             patch.object(game_consumers, "POKER_WATCHDOG_ERROR_RETRY_SECONDS", 0):
            task = asyncio.create_task(game_consumers._poker_watchdog_loop())
            for _ in range(100):
                await asyncio.sleep(0.01)
                if call_count["n"] >= 2:
                    break
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        self.assertGreaterEqual(call_count["n"], 2)  # 첫 실패 후 재시도가 실제로 일어났다
        await database_sync_to_async(self.table.refresh_from_db)()
        self.assertEqual(self.table.hand_number, 1)  # 재시도에서 다음 핸드가 정상적으로 시작됐다


class PokerEightSeatsAndHiddenCardsTestCase(TestCase):
    def test_new_table_has_chosen_seat_count(self):
        for cap in (3, 4, 5):
            table = PokerTable.create_with_seats("beginner", cap)
            self.assertEqual(list(table.seats.values_list("seat_number", flat=True)), list(range(cap)))

    def _two_players_in_hand(self, other_status="active"):
        table = PokerTable.create_with_seats("intermediate")
        me = User.objects.create_user(username="me", password="x")
        other = User.objects.create_user(username="other", password="x")
        for n, u, cards, status in ((0, me, ["AS", "AH"], "active"), (4, other, ["2H", "7D"], other_status)):
            PokerSeat.objects.filter(table=table, seat_number=n).update(
                user=u, status=status, stack=100, hole_cards=cards, contributed_total=10)
        table.status, table.round, table.hand_number = "playing", "river", 1
        table.community_cards = ["KC", "QD", "9S", "4C", "3H"]
        table.save()
        return table, me, other

    def _finish(self, table):
        from django.db import transaction
        with transaction.atomic():
            seats = {s.seat_number: s for s in PokerSeat.objects.filter(table=table).select_related("user")}
            poker_engine._finish_hand(table, seats)

    def _cards_seen_by(self, user):
        state = poker_engine.get_state_for(user)
        return {s["seat_number"]: s.get("hole_cards") for s in state["seats"] if not s["empty"]}, state

    def test_other_players_cards_are_not_sent_during_hand(self):
        table, me, other = self._two_players_in_hand()
        seen, _ = self._cards_seen_by(me)
        self.assertEqual(seen, {0: ["AS", "AH"], 4: []})

    def test_showdown_reveals_remaining_hands(self):
        table, me, other = self._two_players_in_hand()
        self._finish(table)
        seen, state = self._cards_seen_by(other)
        self.assertEqual(seen[0], ["AS", "AH"])
        self.assertFalse(state["can_reveal"])

    def test_fold_winner_chooses_to_reveal(self):
        table, me, other = self._two_players_in_hand(other_status="folded")
        self._finish(table)
        seen, _ = self._cards_seen_by(other)
        self.assertEqual(seen[0], [])  # 혼자 이긴 승자 패는 기본 비공개
        _, my_state = self._cards_seen_by(me)
        self.assertTrue(my_state["can_reveal"])
        self.assertFalse(poker_engine.reveal_hand(other)[0])  # 패자는 공개 불가

        self.assertEqual(poker_engine.reveal_hand(me), (True, None))
        seen, _ = self._cards_seen_by(other)
        self.assertEqual(seen[0], ["AS", "AH"])
        self.assertFalse(self._cards_seen_by(me)[1]["can_reveal"])


class PokerHandDescPerStreetTestCase(TestCase):
    def test_hand_desc_for_each_revealed_count(self):
        """공동 카드를 한 장씩 뒤집어 보여주므로, 장수별 족보를 같이 보낸다 (아직 안 보이는 카드로 만든 족보 금지)."""
        table = PokerTable.create_with_seats("intermediate", 2)
        me = User.objects.create_user(username="hd", password="x")
        PokerSeat.objects.filter(table=table, seat_number=0).update(
            user=me, status="active", stack=100, hole_cards=["AH", "KH"])
        table.status, table.round, table.hand_number = "playing", "river", 1
        table.community_cards = ["2H", "7C", "9H", "AS", "5H"]  # 플랍엔 하이카드, 턴에 원페어, 리버에 플러시
        table.save()
        descs = poker_engine.get_state_for(me)["my_hand_descs"]
        self.assertEqual(descs, {"0": "하이카드", "3": "하이카드", "4": "원페어", "5": "플러시"})


class PokerHandDescTestCase(TestCase):
    def test_hand_desc(self):
        self.assertEqual(poker_engine.hand_desc(["AS", "AH"], []), "원페어")
        self.assertEqual(poker_engine.hand_desc(["AS", "KH"], []), "하이카드")
        self.assertEqual(poker_engine.hand_desc(["AS", "KH"], ["AD", "KC", "2S"]), "투페어")
        self.assertEqual(poker_engine.hand_desc(["AS", "KS"], ["QS", "JS", "TS", "2H"]), "스트레이트 플러시")
