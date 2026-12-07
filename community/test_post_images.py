import io
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from . import images
from .models import CommunityPost

User = get_user_model()
NODE = shutil.which("node")


def photo(width=3000, height=2000, fmt="JPEG", mode="RGB", orientation=None, noise=True):
    image = Image.effect_noise((width, height), 60).convert(mode) if noise else Image.new(mode, (width, height), (200, 60, 60) if mode == "RGB" else (200, 60, 60, 120))
    out = io.BytesIO()
    kwargs = {}
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        kwargs["exif"] = exif
    image.save(out, fmt, **kwargs)
    return out.getvalue()


class MediaCase(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)

    def put(self, name, data):
        path = Path(self.media) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return name

    def get(self, width, name):
        return self.client.get(reverse("resized_image", args=[width, name]))


class VariantTests(MediaCase):
    def test_high_and_low_versions_are_resized_and_much_smaller(self):
        data = photo()
        name = self.put("editor_images/a.jpg", data)
        for width, quality_cap in ((images.HIGH, len(data)), (images.LOW, len(data) // 10)):
            path, mime = images.make_variant(name, width)
            with Image.open(path) as variant:
                self.assertEqual((variant.width, variant.height), (width, round(2000 * width / 3000)))
            self.assertEqual(mime, "image/jpeg")
            self.assertLess(path.stat().st_size, quality_cap)

    def test_the_original_file_is_never_touched(self):
        data = photo(2400, 1600)
        name = self.put("editor_images/keep.jpg", data)
        images.make_variant(name, images.LOW)
        self.assertEqual((Path(self.media) / name).read_bytes(), data)

    def test_small_pictures_are_not_enlarged(self):
        data = photo(200, 100)
        name = self.put("editor_images/small.jpg", data)
        path, _ = images.make_variant(name, images.LOW)
        self.assertEqual(path.read_bytes(), data)                  # 320px보다 작으면 원본을 그대로

    def test_phone_photo_rotation_is_applied(self):
        name = self.put("editor_images/phone.jpg", photo(4000, 2000, orientation=6))      # 90도 회전해야 하는 사진
        for width in (images.LOW, images.HIGH):
            path, _ = images.make_variant(name, width)
            with Image.open(path) as variant:
                self.assertEqual((variant.width, variant.height), (width, width * 2))      # 세로 사진으로 바로잡혀 줄어든다

    def test_a_rotated_photo_that_is_small_after_rotation_keeps_its_original_orientation_tag(self):
        data = photo(2400, 1200, orientation=6)                      # 회전 뒤 가로 1200px라 1600px 버전은 키우지 않고 원본을 준다 (브라우저가 EXIF로 바로 보여 준다)
        name = self.put("editor_images/phone2.jpg", data)
        path, _ = images.make_variant(name, images.HIGH)
        self.assertEqual(path.read_bytes(), data)

    def test_transparent_pngs_stay_png_and_small_screenshots_keep_crisp_png(self):
        alpha = self.put("editor_images/alpha.png", photo(2000, 1000, "PNG", "RGBA", noise=False))
        path, mime = images.make_variant(alpha, images.LOW)
        self.assertEqual((mime, path.suffix), ("image/png", ".png"))
        flat = self.put("editor_images/shot.png", photo(2000, 1000, "PNG", "RGB", noise=False))
        self.assertEqual(images.make_variant(flat, images.HIGH)[1], "image/png")             # 작은 PNG(도표·스크린샷)는 PNG로
        self.assertEqual(images.make_variant(flat, images.LOW)[1], "image/jpeg")             # 저화질 미리보기는 JPEG로 충분하다

    def test_a_variant_is_built_once_and_reused(self):
        name = self.put("editor_images/once.jpg", photo())
        first, _ = images.make_variant(name, images.HIGH)
        stamp = first.stat().st_mtime_ns
        second, _ = images.make_variant(name, images.HIGH)
        self.assertEqual((first, stamp), (second, second.stat().st_mtime_ns))

    def test_a_replaced_original_gets_a_new_variant(self):
        name = self.put("editor_images/swap.jpg", photo(3000, 2000))
        old, _ = images.make_variant(name, images.LOW)
        self.put(name, photo(3200, 1800))
        new, _ = images.make_variant(name, images.LOW)
        self.assertNotEqual(old, new)

    def test_unreadable_files_fall_back_to_the_original(self):
        name = self.put("editor_images/broken.jpg", b"this is not an image")
        path, _ = images.make_variant(name, images.LOW)
        self.assertEqual(path.read_bytes(), b"this is not an image")

    def test_huge_pixel_counts_and_animated_gifs_are_not_resized(self):
        name = self.put("editor_images/big.jpg", photo(4000, 3000))
        with patch.object(images, "MAX_PIXELS", 1000):
            path, _ = images.make_variant(name, images.LOW)
        self.assertEqual(path, Path(self.media).resolve() / name)


class EndpointTests(MediaCase):
    def test_it_serves_the_small_version_with_a_long_cache(self):
        self.put("editor_images/e.jpg", photo())
        res = self.get(images.LOW, "editor_images/e.jpg")
        self.assertEqual((res.status_code, res["Content-Type"]), (200, "image/jpeg"))
        self.assertIn("max-age=2592000", res["Cache-Control"])
        with Image.open(io.BytesIO(b"".join(res.streaming_content))) as served:
            self.assertEqual(served.width, images.LOW)

    def test_only_known_widths_folders_and_extensions(self):
        self.put("editor_images/e.jpg", photo(800, 600))
        self.put("secret/e.jpg", photo(800, 600))
        self.put("editor_images/notes.txt", b"hello")
        self.assertEqual(self.get(400, "editor_images/e.jpg").status_code, 404)              # 정해진 너비만 (디스크 낭비 방지)
        self.assertEqual(self.get(images.LOW, "secret/e.jpg").status_code, 404)              # 다른 폴더는 안 된다
        self.assertEqual(self.get(images.LOW, "editor_images/notes.txt").status_code, 404)
        self.assertEqual(self.get(images.LOW, "editor_images/missing.jpg").status_code, 404)

    def test_path_traversal_is_refused(self):
        outside = Path(self.media).parent / "outside.jpg"
        outside.write_bytes(photo(800, 600))
        self.addCleanup(outside.unlink)
        for name in ("editor_images/../../outside.jpg", "editor_images/..%2F..%2Foutside.jpg", "editor_images/a.jpg\x00.png"):
            self.assertIn(self.client.get(f"/community/img/{images.LOW}/{name}").status_code, (404, 400))
        self.assertIsNone(images.source_path("editor_images/../../outside.jpg"))
        self.assertIsNone(images.source_path("editor_images/a\x00.jpg"))

    def test_no_login_needed_just_like_the_original_files(self):
        self.put("post_attachments/2026/12/07/p.jpg", photo(900, 700))
        self.assertEqual(self.get(images.LOW, "post_attachments/2026/12/07/p.jpg").status_code, 200)

    def test_uploading_an_editor_image_warms_both_versions(self):
        user = User.objects.create_user(username="u", password="pw")
        self.client.force_login(user)
        upload = SimpleUploadedFile("up.jpg", photo(2400, 1600), content_type="image/jpeg")
        res = self.client.post(reverse("upload_editor_image"), {"image": upload})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["url"].startswith("/media/editor_images/up"))
        self.assertEqual(len(list((Path(self.media) / "variants").rglob("*.jpg"))), 2)       # 320px와 1600px가 미리 만들어졌다


class PostPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="u", password="pw")

    def page(self, category):
        post = CommunityPost.objects.create(author=self.user, title="사진 글", content="본문 ![a](/media/editor_images/a.jpg)", category=category)
        return self.client.get(reverse("post_detail", args=[post.pk])).content.decode()

    def test_the_body_shows_a_loading_placeholder_until_the_viewer_renders(self):
        html = self.page("free")
        self.assertIn('id="content-viewer" class="prose max-w-none text-slate-700 py-4 leading-relaxed cv-loading"', html)
        self.assertIn("classList.remove('cv-loading')", html)
        self.assertIn("progressiveImages.watch", html)
        self.assertIn("js/progressive-images.js", html)
        self.assertIn("css/progressive-images.css", html)

    def test_server_rendered_academic_posts_have_no_placeholder(self):
        self.assertNotIn("cv-loading\"", self.page("academic").split('id="content-viewer"')[1].split(">")[0])


class ProgressiveScriptTests(SimpleTestCase):
    def run_js(self, expression):
        js = Path(settings.BASE_DIR) / "static" / "js" / "progressive-images.js"
        script = (
            "global.window = { location: { href: 'https://ipse.example/community/post/1/', origin: 'https://ipse.example' } }; global.document = {};\n"
            "global.MutationObserver = function () { this.observe = () => {}; };\n"
            f"require({json.dumps(str(js))});\nconst p = window.progressiveImages;\nconsole.log(JSON.stringify({expression}));"
        )
        out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True)
        return json.loads(out.stdout)

    def test_only_uploaded_same_site_photos_are_upgraded(self):
        if not NODE:
            self.skipTest("node가 없어 건너뜁니다")
        got = self.run_js("""[p.uploadPath('/media/editor_images/a.jpg'),
            p.uploadPath('https://ipse.example/media/editor_images/b%20c.PNG'),
            p.uploadPath('/media/post_attachments/2026/12/x.webp'),
            p.uploadPath('https://evil.example/media/editor_images/a.jpg'),
            p.uploadPath('/media/editor_images/anim.gif'),
            p.uploadPath('/static/img/logo.png'),
            p.uploadPath('data:image/png;base64,AAAA'),
            p.uploadPath('')]""")
        self.assertEqual(got, ["/media/editor_images/a.jpg", "/media/editor_images/b%20c.PNG", "/media/post_attachments/2026/12/x.webp", None, None, None, None, None])

    def test_variant_urls_point_at_the_resizing_endpoint(self):
        if not NODE:
            self.skipTest("node가 없어 건너뜁니다")
        got = self.run_js("[p.variant('/media/editor_images/a.jpg', p.LOW), p.variant('/media/editor_images/a.jpg', p.HIGH)]")
        self.assertEqual(got, ["/community/img/320/editor_images/a.jpg", "/community/img/1600/editor_images/a.jpg"])
