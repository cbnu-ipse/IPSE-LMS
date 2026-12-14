import os
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from community.models import CommunityPost, OfficerAttachment, OfficerComment, OfficerPost


def make(username, **flags):
    return User.objects.create_user(username=username, password="pw", **flags)


class OfficerBoardTests(TestCase):
    def setUp(self):
        self.president = make("pres", is_president=True)
        self.vice = make("vice", is_vice_president=True)
        self.exec = make("exec", is_executive=True)
        self.exec2 = make("exec2", is_executive=True)
        self.student = make("stu", is_student=True)
        self.lecturer = make("lec", is_lecturer=True, is_staff=True)
        self.admin = User.objects.create_superuser("root", "r@x.com", "pw")
        self.post = OfficerPost.objects.create(title="SECRET-HANDOVER", content="body", author=self.exec)

    def login(self, user):
        self.client.force_login(user)

    def test_officers_can_open_every_page(self):
        for u in (self.president, self.vice, self.exec):
            self.login(u)
            for name, args in (("officer_list", []), ("officer_create", []), ("officer_detail", [self.post.pk])):
                r = self.client.get(reverse(name, args=args))
                self.assertEqual(r.status_code, 200, (u.username, name))
                self.assertEqual(r["X-Robots-Tag"], "noindex, nofollow, noarchive")
                self.assertIn("no-store", r["Cache-Control"])

    def test_everyone_else_gets_404_everywhere(self):
        urls = [
            ("get", reverse("officer_list")), ("get", reverse("officer_create")),
            ("get", reverse("officer_detail", args=[self.post.pk])),
            ("get", reverse("officer_edit", args=[self.post.pk])),
            ("post", reverse("officer_create")), ("post", reverse("officer_delete", args=[self.post.pk])),
            ("post", reverse("officer_comment_add", args=[self.post.pk])),
        ]
        for u in (self.student, self.lecturer, self.admin):
            self.login(u)
            for method, url in urls:
                r = getattr(self.client, method)(url, {"title": "x", "content": "y"})
                self.assertEqual(r.status_code, 404, (u.username, url))
        self.assertTrue(OfficerPost.objects.filter(pk=self.post.pk).exists())

    def test_anonymous_redirects_to_login(self):
        r = self.client.get(reverse("officer_list"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r["Location"])

    def test_menu_only_for_officers(self):
        self.login(self.student)
        self.assertNotContains(self.client.get("/community/", follow=True), "officer-menu-")
        self.login(self.exec)
        self.assertContains(self.client.get("/community/", follow=True), "officer-menu-pc")

    def test_never_leaks_into_general_lists(self):
        self.login(self.exec)
        for url in ("/community/", "/community/?q=SECRET-HANDOVER"):
            self.assertNotContains(self.client.get(url, follow=True), "SECRET-HANDOVER")
        self.assertEqual(CommunityPost.objects.filter(title__contains="SECRET").count(), 0)

    def test_create_edit_delete_rules(self):
        self.login(self.exec2)
        r = self.client.post(reverse("officer_create"), {"title": "T", "content": "C", "term": "2026 임원진", "is_pinned": "on"})
        p = OfficerPost.objects.get(title="T")
        self.assertRedirects(r, reverse("officer_detail", args=[p.pk]))
        self.assertFalse(p.is_pinned)  # plain executives cannot pin
        # other executive cannot edit or delete
        self.login(self.exec)
        self.assertEqual(self.client.get(reverse("officer_edit", args=[p.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("officer_delete", args=[p.pk])).status_code, 404)
        # president can delete and pin
        self.login(self.president)
        self.client.post(reverse("officer_delete", args=[p.pk]))
        self.assertFalse(OfficerPost.objects.filter(pk=p.pk).exists())
        self.client.post(reverse("officer_create"), {"title": "P", "content": "C", "is_pinned": "on"})
        self.assertTrue(OfficerPost.objects.get(title="P").is_pinned)

    def test_comments_and_html_is_escaped(self):
        self.login(self.vice)
        self.client.post(reverse("officer_comment_add", args=[self.post.pk]), {"content": "<script>x</script>"})
        c = OfficerComment.objects.get()
        r = self.client.get(reverse("officer_detail", args=[self.post.pk]))
        self.assertNotContains(r, "<script>x</script>")
        self.login(self.exec2)
        self.client.post(reverse("officer_comment_delete", args=[self.post.pk, c.pk]))
        self.assertTrue(OfficerComment.objects.filter(pk=c.pk).exists())
        self.login(self.president)
        self.client.post(reverse("officer_comment_delete", args=[self.post.pk, c.pk]))
        self.assertFalse(OfficerComment.objects.filter(pk=c.pk).exists())

    def test_term_filter_and_search(self):
        OfficerPost.objects.create(title="old", content="zzz", term="2025 임원진", author=self.exec)
        self.login(self.exec)
        r = self.client.get(reverse("officer_list"), {"term": "2025 임원진"})
        self.assertContains(r, "old")
        self.assertNotContains(r, "SECRET-HANDOVER")
        self.assertContains(self.client.get(reverse("officer_list"), {"q": "zzz"}), "old")


class OfficerAttachmentTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.tmp)
        self.override.enable()
        self.exec = make("exec", is_executive=True)
        self.other = make("exec2", is_executive=True)
        self.president = make("pres", is_president=True)
        self.student = make("stu", is_student=True)
        self.client.force_login(self.exec)
        self.client.post(reverse("officer_create"), {
            "title": "T", "content": "C",
            "files": [SimpleUploadedFile("../../인수인계.pdf", b"TOP-SECRET-BYTES"), SimpleUploadedFile("b.txt", b"x")],
        })
        self.post = OfficerPost.objects.get()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_stored_encrypted_and_name_sanitized(self):
        att = OfficerAttachment.objects.get(name="인수인계.pdf")
        raw = open(os.path.join(self.tmp, "officer_private", att.stored), "rb").read()
        self.assertNotIn(b"TOP-SECRET-BYTES", raw)
        self.assertEqual(OfficerAttachment.objects.count(), 2)

    def test_officer_downloads_original_bytes_as_attachment(self):
        att = OfficerAttachment.objects.get(name="인수인계.pdf")
        r = self.client.get(reverse("officer_attachment_download", args=[self.post.pk, att.pk]))
        self.assertEqual(b"".join(r.streaming_content), b"TOP-SECRET-BYTES")
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_non_officers_cannot_download_or_delete(self):
        att = OfficerAttachment.objects.first()
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("officer_attachment_download", args=[self.post.pk, att.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("officer_attachment_delete", args=[self.post.pk, att.pk])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("officer_attachment_download", args=[self.post.pk, att.pk])).status_code, 302)

    def test_delete_permissions_and_file_cleanup(self):
        att = OfficerAttachment.objects.first()
        path = os.path.join(self.tmp, "officer_private", att.stored)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("officer_attachment_delete", args=[self.post.pk, att.pk])).status_code, 404)
        self.client.force_login(self.president)
        self.client.post(reverse("officer_attachment_delete", args=[self.post.pk, att.pk]))
        self.assertFalse(os.path.exists(path))
        self.client.post(reverse("officer_delete", args=[self.post.pk]))
        self.assertEqual(os.listdir(os.path.join(self.tmp, "officer_private")), [])

    def test_limits(self):
        files = [SimpleUploadedFile(f"f{i}.txt", b"x") for i in range(12)]
        self.client.post(reverse("officer_edit", args=[self.post.pk]), {"title": "T", "content": "C", "files": files})
        self.assertEqual(self.post.attachments.count(), 10)


class OfficerVisibilityTests(TestCase):
    def setUp(self):
        self.president = make("pres", is_president=True)
        self.vice = make("vice", is_vice_president=True)
        self.exec = make("exec", is_executive=True)
        self.author = make("author", is_executive=True)
        self.top = OfficerPost.objects.create(title="TOP-ONLY", content="zzsecretword", author=self.author, visibility="top")
        self.open = OfficerPost.objects.create(title="OPEN-POST", content="c", author=self.author)
        self.comment = OfficerComment.objects.create(post=self.top, author=self.author, content="hi")
        self.att = OfficerAttachment.objects.create(post=self.top, uploader=self.author, name="a.txt", stored="deadbeef", size=1)

    def test_plain_executive_cannot_reach_top_post_anywhere(self):
        self.client.force_login(self.exec)
        self.assertNotContains(self.client.get(reverse("officer_list")), "TOP-ONLY")
        self.assertContains(self.client.get(reverse("officer_list")), "OPEN-POST")
        self.assertNotContains(self.client.get(reverse("officer_list"), {"q": "zzsecretword"}), "TOP-ONLY")
        for method, url in (
            ("get", reverse("officer_detail", args=[self.top.pk])),
            ("get", reverse("officer_attachment_download", args=[self.top.pk, self.att.pk])),
            ("post", reverse("officer_comment_add", args=[self.top.pk])),
            ("post", reverse("officer_comment_delete", args=[self.top.pk, self.comment.pk])),
            ("post", reverse("officer_attachment_delete", args=[self.top.pk, self.att.pk])),
            ("post", reverse("officer_delete", args=[self.top.pk])),
        ):
            self.assertEqual(getattr(self.client, method)(url).status_code, 404, url)
        self.assertEqual(OfficerComment.objects.filter(post=self.top).count(), 1)

    def test_president_vice_and_author_can_open_it(self):
        for u in (self.president, self.vice, self.author):
            self.client.force_login(u)
            self.assertEqual(self.client.get(reverse("officer_detail", args=[self.top.pk])).status_code, 200, u.username)
            self.assertContains(self.client.get(reverse("officer_list")), "TOP-ONLY")

    def test_author_sets_visibility_and_bad_value_falls_back(self):
        self.client.force_login(self.author)
        self.client.post(reverse("officer_create"), {"title": "N", "content": "c", "visibility": "top"})
        self.assertEqual(OfficerPost.objects.get(title="N").visibility, "top")
        self.client.post(reverse("officer_create"), {"title": "M", "content": "c", "visibility": "bogus"})
        self.assertEqual(OfficerPost.objects.get(title="M").visibility, "all")
        self.client.post(reverse("officer_edit", args=[self.open.pk]), {"title": "OPEN-POST", "content": "c", "visibility": "top"})
        self.open.refresh_from_db()
        self.assertEqual(self.open.visibility, "top")
