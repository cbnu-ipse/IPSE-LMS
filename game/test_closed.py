import importlib

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.apps import apps as global_apps
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from accounts.models import LeafTransaction, User
from config.asgi import application
from game.models import (GostopRoom, GostopSeat, HighLowSession, PokerChipWallet, PokerSeat, PokerTable,
                         YachtRoom, YachtSeat)

migration = importlib.import_module("game.migrations.0025_close_gambling_games")


class ClosedGamesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="pw", is_student=True)
        self.client.force_login(self.user)

    def test_pages_and_apis_refuse(self):
        for name in ("slot_machine", "poker", "gostop", "yacht", "highlow", "slot_status"):
            r = self.client.get(reverse(name), HTTP_ACCEPT="text/html")
            self.assertEqual(r.status_code, 403, name)
        for name in ("slot_spin", "highlow_start", "highlow_guess", "highlow_cashout", "highlow_buy_chips", "highlow_cash_out_chips"):
            r = self.client.post(reverse(name), HTTP_ACCEPT="application/json")
            self.assertEqual(r.status_code, 403, name)
            self.assertEqual(r.json()["status"], "error")
        self.assertEqual(self.user.leaves, User.objects.get(pk=self.user.pk).leaves)

    def test_lobby_shows_tab_three_with_closed_cards_and_no_links(self):
        r = self.client.get(reverse("game_lobby"))
        body = r.content.decode()
        self.assertIn('data-gen-pane="3"', body)
        self.assertEqual(body.count("class=\"game-card game-card--closed\""), 5)
        for name in ("slot_machine", "poker", "gostop", "yacht", "highlow"):
            self.assertNotIn(f'href="{reverse(name)}"', body, name)
        self.assertIn(f'href="{reverse("gomoku")}"', body)

    def test_ranking_has_no_slot_board(self):
        r = self.client.get(reverse("game_ranking"), {"board": "slot_game"})
        self.assertEqual(r.context["board"], "apple_game")


class ClosedSocketTests(TransactionTestCase):
    async def test_sockets_are_refused(self):
        for path in ("/ws/poker/", "/ws/gostop/", "/ws/yacht/"):
            comm = WebsocketCommunicator(application, path)
            connected, _ = await comm.connect()
            self.assertFalse(connected, path)
            await comm.disconnect()


class ChipConversionMigrationTests(TestCase):
    def test_converts_all_chip_holdings_rounding_up(self):
        a = User.objects.create_user("a", password="pw")
        b = User.objects.create_user("b", password="pw")
        c = User.objects.create_user("c", password="pw")
        bot = User.objects.create_user("AI-1", password="pw", is_bot=True)
        PokerChipWallet.objects.create(user=a, chips=2500)                 # a: 2500
        table = PokerTable.create_with_seats("beginner", 2)
        PokerSeat.objects.filter(table=table, seat_number=0).update(user=a, stack=400, contributed_total=100)  # a: +500 -> 3000
        PokerSeat.objects.filter(table=table, seat_number=1).update(user=bot, stack=9000)
        room = GostopRoom.objects.create()
        GostopSeat.objects.create(room=room, user=b, seat=0, stack=1)        # b: 1 -> 1 leaf
        yacht = YachtRoom.objects.create(stake=5000, status="playing", pot=10000)
        YachtSeat.objects.create(room=yacht, user=c, seat=0)                # c: 5000 -> 5
        HighLowSession.objects.create(user=c, bet=30, current_rank=5)       # c: +30 refund
        before = {u.pk: User.objects.get(pk=u.pk).leaves for u in (a, b, c, bot)}

        migration.convert(global_apps, None)

        after = {u.pk: User.objects.get(pk=u.pk).leaves for u in (a, b, c, bot)}
        self.assertEqual(after[a.pk] - before[a.pk], 3)
        self.assertEqual(after[b.pk] - before[b.pk], 1)
        self.assertEqual(after[c.pk] - before[c.pk], 35)
        self.assertEqual(after[bot.pk], before[bot.pk])
        self.assertFalse(PokerChipWallet.objects.exists() or PokerTable.objects.exists() or GostopRoom.objects.exists()
                         or YachtRoom.objects.exists() or HighLowSession.objects.exists())
        self.assertEqual(LeafTransaction.objects.filter(transaction_type="CHIP_CLOSURE_EXCHANGE").count(), 3)
        tx = LeafTransaction.objects.filter(user=a).last()
        self.assertEqual(tx.hash, tx.calculate_hash())

    def test_no_chips_is_noop(self):
        migration.convert(global_apps, None)
        self.assertFalse(LeafTransaction.objects.exists())


@override_settings(PLAYGROUND_SECRET_CODE="open-sesame")
class UnlockTests(TestCase):
    def setUp(self):
        cache.clear()
        self.boss = User.objects.create_user("boss", password="pw", is_president=True)
        self.member = User.objects.create_user("m", password="pw", is_student=True)
        self.client.force_login(self.boss)

    def unlock(self, code="open-sesame"):
        return self.client.post(reverse("playground_unlock"), {"code": code})

    def test_right_code_opens_games_and_lock_closes_them(self):
        self.assertEqual(self.client.get(reverse("poker")).status_code, 403)
        self.unlock()
        for name in ("poker", "gostop", "yacht", "highlow", "slot_machine"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        body = self.client.get(reverse("game_lobby")).content.decode()
        self.assertIn(f'href="{reverse("poker")}"', body)
        self.client.post(reverse("playground_lock"))
        self.assertEqual(self.client.get(reverse("poker")).status_code, 403)

    def test_wrong_code_and_too_many_tries(self):
        for _ in range(5):
            self.unlock("nope")
        self.unlock()
        self.assertEqual(self.client.get(reverse("poker")).status_code, 403)

    def test_any_member_with_the_code_can_unlock_and_no_input_is_shown(self):
        self.client.force_login(self.member)
        body = self.client.get(reverse("game_lobby")).content.decode()
        self.assertNotIn('type="password"', body)
        self.assertIn('<input type="hidden" name="code">', body)
        self.unlock()
        self.assertEqual(self.client.get(reverse("poker")).status_code, 200)

    def test_changing_the_code_or_deactivation_closes_again(self):
        self.unlock()
        with self.settings(PLAYGROUND_SECRET_CODE="new-code"):
            self.assertEqual(self.client.get(reverse("poker")).status_code, 403)
        User.objects.filter(pk=self.boss.pk).update(is_active=False)
        self.assertIn(self.client.get(reverse("poker")).status_code, (302, 403))

    @override_settings(PLAYGROUND_SECRET_CODE="")
    def test_disabled_without_a_code(self):
        self.assertEqual(self.unlock("").status_code, 404)


@override_settings(PLAYGROUND_SECRET_CODE="open-sesame")
class UnlockedSocketTests(TransactionTestCase):
    def setUp(self):
        cache.clear()   # failed-attempt counters are keyed by user pk and would carry over

    async def test_unlocked_session_reaches_the_game_socket(self):
        boss = await database_sync_to_async(User.objects.create_user)("boss", password="pw", is_president=True)
        await database_sync_to_async(self.client.force_login)(boss)
        await database_sync_to_async(self.client.post)(reverse("playground_unlock"), {"code": "open-sesame"})
        cookie = f"sessionid={self.client.cookies['sessionid'].value}".encode()
        comm = WebsocketCommunicator(application, "/ws/poker/", headers=[(b"cookie", cookie), (b"origin", b"http://testserver")])
        connected, _ = await comm.connect()
        self.assertTrue(connected)
        await comm.disconnect()
