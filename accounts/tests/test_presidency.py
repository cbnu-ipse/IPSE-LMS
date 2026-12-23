from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import PresidencyTransfer, User
from community.models import CommunityBoard, CommunityPost, OfficerPost


def make(username, **flags):
    return User.objects.create_user(username=username, password="pw", **flags)


def flags(user):
    user.refresh_from_db()
    return (user.is_president, user.is_vice_president, user.is_executive)


class PresidentPageTestCase(TestCase):
    databases = {"default", "beta_judge"}      # deleting a user also cleans the judge DB

    def setUp(self):
        self.president = make("pres", is_president=True)
        self.vice = make("vice", is_vice_president=True)
        self.exec = make("exec", is_executive=True)
        self.next = make("next", is_executive=True)
        self.member = make("member", is_student=True)
        self.admin = User.objects.create_superuser("root", "r@x.com", "pw")

    def as_(self, user):
        self.client.force_login(user)
        return self.client

    def delegate(self, password="pw", confirm="회장 위임", to=None):
        return self.as_(self.president).post(reverse("president_transfer_start"), {
            "user_id": (to or self.next).pk, "password": password, "confirm": confirm})

    def test_only_presidents_reach_the_page_and_its_actions(self):
        self.assertEqual(self.as_(self.president).get(reverse("president_page")).status_code, 200)
        for user in (self.vice, self.exec, self.member, self.admin):
            c = self.as_(user)
            self.assertEqual(c.get(reverse("president_page")).status_code, 404, user.username)
            for name in ("president_board_add", "president_officer_set", "president_transfer_start", "president_transfer_cancel"):
                self.assertEqual(c.post(reverse(name), {"name": "x", "user_id": user.pk, "role": "vice"}).status_code, 404, name)
        self.assertFalse(CommunityBoard.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(reverse("president_page")).status_code, 302)

    def test_menu_link_only_for_president(self):
        self.assertContains(self.as_(self.president).get(reverse("community_home")), "president-menu-pc")
        self.assertNotContains(self.as_(self.vice).get(reverse("community_home")), "president-menu")

    def test_new_board_can_be_written_and_listed(self):
        self.as_(self.president).post(reverse("president_board_add"), {"name": "  스터디   게시판 "})
        board = CommunityBoard.objects.get()
        self.assertEqual(board.name, "스터디 게시판")
        c = self.as_(self.member)
        self.assertContains(c.get(reverse("community_home")), "스터디 게시판")
        self.assertContains(c.get(reverse("post_create") + f"?category={board.key}"), f'<option value="{board.key}" selected>')
        c.post(reverse("post_create"), {"title": "첫 글", "content": "c", "category": board.key})
        post = CommunityPost.objects.get(title="첫 글")
        self.assertEqual(post.category, board.key)
        self.assertEqual(post.get_category_display(), "스터디 게시판")
        CommunityPost.objects.create(title="자유글", content="c", author=self.member)
        r = c.get(reverse("community_home") + f"?board={board.key}")
        self.assertEqual([p.title for p in r.context["posts"]], ["첫 글"])
        self.assertContains(c.get(reverse("post_detail", args=[post.pk])), "스터디 게시판")

    def test_board_name_rules_and_delete_only_when_empty(self):
        c = self.as_(self.president)
        for name in ("", "자유게시판", "공지사항", "가" * 21):
            c.post(reverse("president_board_add"), {"name": name})
        self.assertFalse(CommunityBoard.objects.exists())
        c.post(reverse("president_board_add"), {"name": "A"})
        c.post(reverse("president_board_add"), {"name": "a"})
        board = CommunityBoard.objects.get()
        post = CommunityPost.objects.create(title="t", content="c", author=self.member, category=board.key)
        c.post(reverse("president_board_delete", args=[board.pk]))
        self.assertTrue(CommunityBoard.objects.exists())
        post.delete()
        c.post(reverse("president_board_delete", args=[board.pk]))
        self.assertFalse(CommunityBoard.objects.exists())

    def test_president_appoints_and_removes_officers(self):
        c = self.as_(self.president)
        c.post(reverse("president_officer_set"), {"user_id": self.member.pk, "role": "vice"})
        self.assertEqual(flags(self.member), (False, True, False))
        c.post(reverse("president_officer_set"), {"user_id": self.member.pk, "role": "executive"})
        self.assertEqual(flags(self.member), (False, False, True))
        c.post(reverse("president_officer_set"), {"user_id": self.member.pk, "role": ""})
        self.assertEqual(flags(self.member), (False, False, False))
        c.post(reverse("president_officer_set"), {"user_id": self.member.pk, "role": "president"})
        c.post(reverse("president_officer_set"), {"user_id": self.president.pk, "role": "executive"})
        self.assertEqual(flags(self.member), (False, False, False))
        self.assertEqual(flags(self.president), (True, False, False))
        self.assertContains(c.get(reverse("president_page") + "?officer_q=memb"), "officer-results")

    def test_delegation_needs_password_and_confirm_text(self):
        self.delegate(password="no")
        self.delegate(confirm="위임")
        self.delegate(to=self.president)
        self.assertFalse(PresidencyTransfer.objects.exists())
        self.assertEqual(flags(self.vice), (False, True, False))

    def test_delegation_splits_president_and_resets_officers(self):
        self.delegate()
        self.assertEqual(flags(self.president), (True, False, False))
        self.assertEqual(flags(self.next), (True, False, False))
        self.assertEqual(flags(self.vice), (False, False, False))
        self.assertEqual(flags(self.exec), (False, False, False))
        self.assertEqual(self.president.role_badge_label, "전회장")
        self.assertEqual(self.next.get_user_role, "차회장")
        t = PresidencyTransfer.objects.get()
        self.assertAlmostEqual((t.ends_at - t.started_at).total_seconds(), 14 * 86400, delta=60)
        for user in (self.president, self.next):
            self.assertEqual(self.as_(user).get(reverse("president_page")).status_code, 200)
        # only the incoming president appoints during the grace period
        self.as_(self.president).post(reverse("president_officer_set"), {"user_id": self.member.pk, "role": "vice"})
        self.assertEqual(flags(self.member), (False, False, False))
        self.as_(self.next).post(reverse("president_officer_set"), {"user_id": self.member.pk, "role": "vice"})
        self.assertEqual(flags(self.member), (False, True, False))
        # no second delegation while one is running
        self.as_(self.next).post(reverse("president_transfer_start"), {"user_id": self.exec.pk, "password": "pw", "confirm": "회장 위임"})
        self.assertEqual(PresidencyTransfer.objects.count(), 1)

    def test_after_14_days_only_the_successor_is_president(self):
        self.delegate()
        call_command("finalize_presidency")
        self.assertEqual(flags(self.president), (True, False, False))
        PresidencyTransfer.objects.update(ends_at=timezone.now() - timedelta(seconds=1))
        call_command("finalize_presidency")
        self.assertEqual(flags(self.president), (False, False, False))
        self.assertEqual(flags(self.next), (True, False, False))
        self.assertEqual(self.next.role_badge_label, "회장")
        self.assertEqual(PresidencyTransfer.objects.get().status, "completed")

    def test_expired_handover_takes_effect_without_cron(self):
        post = OfficerPost.objects.create(title="t", content="c", author=self.president)
        self.delegate()
        PresidencyTransfer.objects.update(ends_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.as_(self.president).get(reverse("officer_detail", args=[post.pk])).status_code, 404)
        self.assertEqual(flags(self.president), (False, False, False))

    def test_outgoing_president_can_cancel_and_officers_come_back(self):
        self.delegate()
        self.as_(self.next).post(reverse("president_officer_set"), {"user_id": self.member.pk, "role": "executive"})
        self.as_(self.next).post(reverse("president_transfer_cancel"))
        self.assertEqual(PresidencyTransfer.objects.get().status, "active")
        self.as_(self.president).post(reverse("president_transfer_cancel"))
        self.assertEqual(PresidencyTransfer.objects.get().status, "cancelled")
        self.assertEqual(flags(self.president), (True, False, False))
        self.assertEqual(flags(self.next), (False, False, True))
        self.assertEqual(flags(self.vice), (False, True, False))
        self.assertEqual(flags(self.exec), (False, False, True))
        self.assertEqual(flags(self.member), (False, False, False))
        self.assertEqual(self.president.role_badge_label, "회장")

    def test_successor_leaving_keeps_the_outgoing_president(self):
        self.delegate()
        self.next.delete()
        PresidencyTransfer.objects.update(ends_at=timezone.now() - timedelta(seconds=1))
        call_command("finalize_presidency")
        self.assertEqual(flags(self.president), (True, False, False))
        self.assertEqual(PresidencyTransfer.objects.get().status, "cancelled")
