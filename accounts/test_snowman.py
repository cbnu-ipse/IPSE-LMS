import re
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from . import snowman
from .models import Attendance, Student
from .seasons import KST

User = get_user_model()
WINTER = datetime(2026, 12, 10, 12, 0, tzinfo=KST)


def member(username, nickname, days_ago=1, verified=True, bot=False, active=True, **kw):
    user = User.objects.create_user(username=username, password="pw", is_active=active, is_bot=bot, last_login=timezone.now() - timedelta(days=days_ago), **kw)
    Student.objects.update_or_create(student=user, defaults={"nickname": nickname, "is_verified": verified})     # 사용자를 만들면 Student가 같이 생긴다
    return user


class CrewPoolTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def names(self):
        return sorted(p["name"] for p in snowman._load_pool())

    def test_only_active_verified_recent_members_with_a_nickname_appear(self):
        member("20230001", "지민")
        member("20230002", "하늘")
        member("20230003", "", days_ago=1)                       # 닉네임 없음: display_name은 학번을 돌려주므로 쓰지 않는다
        member("20230004", "오래전", days_ago=snowman.ACTIVE_WITHIN.days + 1)
        member("20230005", "미인증", verified=False)
        member("20230006", "봇", bot=True)
        member("20230007", "탈퇴", active=False)
        self.assertEqual(self.names(), ["지민", "하늘"])

    def test_student_numbers_never_reach_the_scene(self):
        member("20231234", "")
        member("20239999", "닉")
        pool = snowman._load_pool()
        self.assertEqual([p["name"] for p in pool], ["닉"])
        self.assertNotIn("2023", repr(pool))

    def test_default_picture_means_no_photo_so_the_scene_shows_an_emoji_face(self):
        member("20230010", "기본사진")
        self.assertEqual(snowman._load_pool()[0]["photo"], "")

    def test_long_nicknames_are_cut(self):
        member("20230011", "가" * 40)
        self.assertEqual(len(snowman._load_pool()[0]["name"]), snowman.NAME_CHARS)

    def test_the_pool_is_cached_so_pages_do_not_hit_the_database_each_time(self):
        member("20230012", "캐시")
        snowman.pool()
        with self.assertNumQueries(0):
            snowman.pool()


class CrewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_logged_out_visitors_get_nameless_characters_only(self):
        member("20230020", "지민")
        kids = snowman.crew(False)
        self.assertEqual(len(kids), snowman.CREW_SIZE)
        self.assertTrue(all(k == {"name": "", "photo": ""} for k in kids))

    def test_logged_in_members_see_real_nicknames_and_the_rest_is_filled_with_nameless_characters(self):
        member("20230021", "지민")
        member("20230022", "하늘")
        kids = snowman.crew(True)
        self.assertEqual(len(kids), snowman.CREW_SIZE)
        self.assertEqual(sorted(k["name"] for k in kids if k["name"]), ["지민", "하늘"])
        self.assertEqual(len(set(k["name"] for k in snowman.crew(True, 2))), 2)

    def test_nobody_is_picked_twice(self):
        for n in range(8):
            member(f"2023003{n}", f"부원{n}")
        names = [k["name"] for k in snowman.crew(True)]
        self.assertEqual(len(names), len(set(names)))

    def test_the_most_recently_active_members_come_first(self):
        member("20230050", "어제", days_ago=1)
        member("20230051", "오늘", days_ago=0)
        member("20230052", "3일전", days_ago=3)
        member("20230053", "열흘전", days_ago=10)
        self.assertEqual([k["name"] for k in snowman.crew(True, count=4)], ["오늘", "어제", "3일전", "열흘전"])

    def test_attendance_count_does_not_beat_recency(self):
        """출석을 많이 한 부원이 최근 접속한 부원보다 앞에 오던 문제."""
        from datetime import date
        veteran = member("20230060", "출석왕", days_ago=30)
        for day in range(1, 20):
            Attendance.objects.create(user=veteran, date=date(2026, 11, day))
        Attendance.objects.filter(user=veteran).update(created_at=timezone.now() - timedelta(days=20))
        member("20230061", "방금접속", days_ago=0)
        self.assertEqual([k["name"] for k in snowman.crew(True, count=2)], ["방금접속", "출석왕"])

    def test_a_recent_attendance_check_counts_even_when_the_login_is_old(self):
        """세션이 유지돼 오래 로그인하지 않았어도 오늘 출석했다면 최근에 접속한 부원이다."""
        from datetime import date
        stale = member("20230070", "세션유지", days_ago=40)
        member("20230071", "로그인함", days_ago=2)
        Attendance.objects.create(user=stale, date=date(2026, 12, 8))
        self.assertEqual([k["name"] for k in snowman.crew(True, count=2)], ["세션유지", "로그인함"])

    def test_a_member_who_only_checked_in_long_ago_is_not_active(self):
        from datetime import date
        old = member("20230080", "오래전출석", days_ago=100)
        Attendance.objects.create(user=old, date=date(2026, 8, 1))
        Attendance.objects.filter(user=old).update(created_at=timezone.now() - timedelta(days=90))
        self.assertEqual(snowman._load_pool(), [])


class SnowmanPageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        member("20230040", "지민")
        member("20230041", "<b>하늘</b>")

    def page(self, url="/introduce/", now=WINTER, login=False):
        if login:
            self.client.force_login(User.objects.create_user(username="viewer", password="pw"))
        with patch("accounts.seasons.timezone.now", return_value=now):
            return self.client.get(url).content.decode()

    def test_footer_does_not_contain_snowman_strip(self):
        html = self.page()
        footer = html[html.index("<footer"):html.index("</footer>")]
        self.assertNotIn("wt-snowman", footer)
        self.assertNotIn("wt-pixel-canvas", footer)

    def test_logged_out_page_loads_pixel_engine_without_member_names(self):
        html = self.page()
        self.assertIn("js/winter-pixel.js", html)
        self.assertIn('id="wt-crew-data"', html)
        crew_json = html[html.index('id="wt-crew-data"'):html.index("</script>", html.index('id="wt-crew-data"'))]
        self.assertNotIn("지민", crew_json)
        self.assertNotRegex(html, r"2023004\d")

    def test_logged_in_page_shows_escaped_member_nicknames_in_crew_data(self):
        import json
        html = self.page("/community/home/", login=True)
        start = html.index('>', html.index('id="wt-crew-data"')) + 1
        end = html.index("</script>", start)
        raw_json = html[start:end]
        crew_data = json.loads(raw_json)
        names = [item["name"] for item in crew_data if item["name"]]
        self.assertEqual(sorted(names), ["<b>하늘</b>", "지민"])
        self.assertIn(r"\u003Cb\u003E", raw_json)
        self.assertNotIn("<b>하늘</b>", html)
        self.assertNotRegex(html, r"2023004\d")

    def test_empty_states_get_a_pixel_scene(self):
        html = self.page("/community/home/", login=True)
        self.assertIn("wt-snowman-mini", html)
        self.assertIn("wt-pixel-canvas", html)

    def test_nothing_appears_outside_the_winter_period(self):
        html = self.page(now=datetime(2027, 1, 3, 0, 1, tzinfo=KST), login=True)
        self.assertNotIn("wt-snowman", html)
        self.assertNotIn("wt-crew-data", html)
        self.assertNotIn("winter-pixel.js", html)


class SnowmanStyleTests(SimpleTestCase):
    def css(self):
        return (Path(settings.BASE_DIR) / "static" / "css" / "winter.css").read_text(encoding="utf-8")

    def test_pixel_stages_never_block_clicks_and_use_pixelated_rendering(self):
        css = self.css()
        self.assertRegex(css, r"\.wt-snowman \{[^}]*pointer-events: none")
        self.assertRegex(css, r"\.wt-pixel-gutter \{[^}]*pointer-events: none")
        self.assertRegex(css, r"\.wt-pixel-bottom \{[^}]*pointer-events: none")
        self.assertIn("image-rendering: pixelated", css)
        self.assertIn("border-top: 3px solid #ffffff", css)
        block = css[css.index("prefers-reduced-motion: reduce) {"):]
        self.assertIn("animation: none !important", block)
