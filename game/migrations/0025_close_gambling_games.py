"""Close the betting / chance-reward games (game/closed.py) and convert every user's chips to leaves.

Chips counted per (human) user: chip wallet + poker/blackjack seat stack + chips already bet in an unfinished
hand (contributed_total) + gostop seat stack + yacht stake held in an unfinished game's pot.
Leaves = ceil(chips / 1000). An unfinished high-low round refunds its leaf bet. Then all rooms, seats,
high-low sessions and wallets are removed.

Leaf changes go through User.adjust_leaves so the hash-chained LeafTransaction ledger stays valid; this
needs the real models (historical models skip the custom save), and is a no-op on an empty database.
"""
import math

from django.db import migrations

CHIPS_PER_LEAF = 1000


def convert(apps, schema_editor):
    Wallet = apps.get_model("game", "PokerChipWallet")
    PokerSeat = apps.get_model("game", "PokerSeat")
    PokerTable = apps.get_model("game", "PokerTable")
    GostopSeat = apps.get_model("game", "GostopSeat")
    GostopRoom = apps.get_model("game", "GostopRoom")
    YachtRoom = apps.get_model("game", "YachtRoom")
    HighLowSession = apps.get_model("game", "HighLowSession")

    chips, refunds = {}, {}

    def add(uid, n):
        if uid and n > 0:
            chips[uid] = chips.get(uid, 0) + n

    for uid, n in Wallet.objects.values_list("user_id", "chips"):
        add(uid, n)
    for uid, stack, bet in PokerSeat.objects.filter(user__isnull=False).values_list("user_id", "stack", "contributed_total"):
        add(uid, stack + bet)
    for uid, stack in GostopSeat.objects.values_list("user_id", "stack"):
        add(uid, stack)
    for room in YachtRoom.objects.filter(status="playing", pot__gt=0):
        for uid in room.seats.values_list("user_id", flat=True):
            add(uid, room.stake)
    for uid, bet in HighLowSession.objects.values_list("user_id", "bet"):
        if bet > 0:
            refunds[uid] = refunds.get(uid, 0) + bet

    if chips or refunds:
        from accounts.models import User   # real model: adjust_leaves keeps the ledger hash chain
        for user in User.objects.filter(id__in=set(chips) | set(refunds), is_bot=False):
            leaves = math.ceil(chips.get(user.id, 0) / CHIPS_PER_LEAF)
            if leaves:
                user.adjust_leaves(leaves, "CHIP_CLOSURE_EXCHANGE", f"사행성 게임 운영 중단: 칩 {chips[user.id]:,}개 낙엽 환전")
            if refunds.get(user.id):
                user.adjust_leaves(refunds[user.id], "HIGHLOW_CLOSURE_REFUND", "사행성 게임 운영 중단: 하이로우 진행 중 베팅 환불")

    HighLowSession.objects.all().delete()
    PokerTable.objects.all().delete()
    GostopRoom.objects.all().delete()
    YachtRoom.objects.all().delete()
    Wallet.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("game", "0024_janggi"),
        ("accounts", "0025_trust_and_doctype"),
    ]

    operations = [migrations.RunPython(convert, migrations.RunPython.noop)]
