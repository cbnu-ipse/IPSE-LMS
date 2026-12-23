from django.test import TestCase
from django.urls import reverse

from accounts.models import LeafCode, User
from community.models import CommunityPost


def make(username, **flags):
    return User.objects.create_user(username=username, password="pw", **flags)


class PresidentManagementTests(TestCase):
    def setUp(self):
        self.president = make("pres", is_president=True)
        self.exec = make("exec", is_executive=True)
        self.staff = make("staff", is_staff=True)
        self.member = make("member", is_active=False, first_name="길동", last_name="홍")
        self.post = CommunityPost.objects.create(title="hello", content="c", author=self.exec)
        self.client.force_login(self.president)

    def test_non_presidents_get_404(self):
        self.client.force_login(self.exec)
        for name, args in (("president_members", []), ("president_member", [self.member.pk]),
                           ("president_codes", []), ("president_posts", [])):
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 404, name)
        for name, args in (("president_member_set", [self.member.pk]), ("president_member_grant", [self.member.pk]),
                           ("president_codes", []), ("president_post_action", [self.post.pk])):
            r = self.client.post(reverse(name, args=args), {"field": "is_active", "value": "1", "action": "delete"})
            self.assertEqual(r.status_code, 404, name)
        self.assertTrue(CommunityPost.objects.filter(pk=self.post.pk).exists())

    def test_list_search_and_filters(self):
        r = self.client.get(reverse("president_members"), {"q": "홍길동"})
        self.assertEqual([m.username for m in r.context["page"]], ["member"])
        r = self.client.get(reverse("president_members"), {"filter": "inactive"})
        self.assertEqual([m.username for m in r.context["page"]], ["member"])
        self.assertContains(self.client.get(reverse("president_member", args=[self.member.pk])), "member-toggles")

    def test_approve_and_verify_member(self):
        url = reverse("president_member_set", args=[self.member.pk])
        for field in ("is_active", "is_student", "is_verified", "is_graduate"):
            self.client.post(url, {"field": field, "value": "1"})
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active and self.member.is_student and self.member.is_graduate)
        self.assertTrue(self.member.student.is_verified)
        self.assertIsNotNone(self.member.graduated_at)

    def test_admin_fields_and_protected_accounts_cannot_be_changed(self):
        r = self.client.post(reverse("president_member_set", args=[self.member.pk]), {"field": "is_superuser", "value": "1"})
        self.assertEqual(r.status_code, 404)
        for target in (self.staff, self.president):
            self.client.post(reverse("president_member_set", args=[target.pk]), {"field": "is_active", "value": "0"})
            target.refresh_from_db()
            self.assertTrue(target.is_active, target.username)

    def test_president_grants_currency(self):
        self.client.post(reverse("president_member_grant", args=[self.exec.pk]), {"currency": "leaf", "amount": "5"})
        self.exec.refresh_from_db()
        self.assertEqual(self.exec.leaves, 5)

    def test_reward_codes(self):
        data = {"code": "HELLO", "reward_type": "leaf", "amount": "3"}
        self.client.post(reverse("president_codes"), data)
        self.client.post(reverse("president_codes"), {**data, "code": "hello"})
        self.client.post(reverse("president_codes"), {**data, "code": "BIG", "amount": "999999"})
        code = LeafCode.objects.get()
        self.client.post(reverse("president_code_toggle", args=[code.pk]))
        code.refresh_from_db()
        self.assertFalse(code.is_active)

    def test_post_management(self):
        url = reverse("president_post_action", args=[self.post.pk])
        self.client.post(url, {"action": "notice"})
        self.client.post(url, {"action": "pin"})
        self.post.refresh_from_db()
        self.assertTrue(self.post.is_notice and self.post.is_pinned)
        self.assertContains(self.client.get(reverse("president_posts")), "hello")
        self.client.post(url, {"action": "delete"})
        self.assertFalse(CommunityPost.objects.exists())

    def test_write_form_offers_every_board(self):
        r = self.client.get(reverse("post_create") + "?category=ai")
        self.assertContains(r, '<option value="ai" selected>')
        self.assertContains(r, 'value="algorithm"')
        self.assertContains(r, 'value="hackathon"')
