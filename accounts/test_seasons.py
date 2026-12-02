from datetime import datetime
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from . import seasons
from .seasons import KST, winter_active, winter_banner


def at(*args):
    return datetime(*args, tzinfo=KST)


class WinterPeriodTests(SimpleTestCase):
    def test_active_only_between_dec_1_and_jan_2_kst(self):
        self.assertFalse(winter_active(at(2026, 11, 30, 23, 59)))
        self.assertTrue(winter_active(at(2026, 12, 1, 0, 0)))
        self.assertTrue(winter_active(at(2026, 12, 25, 12, 0)))
        self.assertTrue(winter_active(at(2027, 1, 2, 23, 59)))
        self.assertFalse(winter_active(at(2027, 1, 3, 0, 0)))                 # 이 시각부터 예전 기본 초록으로 돌아간다
        self.assertFalse(winter_active(at(2027, 6, 1)))

    def test_period_constants_are_what_the_docs_say(self):
        self.assertEqual(seasons.WINTER_THEME_END, at(2027, 1, 3, 0, 0))

    def test_banner_counts_down_then_greets(self):
        self.assertIn("D-23", winter_banner(at(2026, 12, 2, 10)))
        self.assertIn("D-1!", winter_banner(at(2026, 12, 24, 23, 59)))
        self.assertIn("메리 크리스마스", winter_banner(at(2026, 12, 25, 0, 0)))
        self.assertIn("새해 복", winter_banner(at(2026, 12, 26, 0, 0)))
        self.assertIn("새해 복", winter_banner(at(2027, 1, 2, 12, 0)))


class WinterThemePageTests(TestCase):
    def page(self, now):
        with patch("accounts.seasons.timezone.now", return_value=now):
            return self.client.get("/introduce/").content.decode()

    def test_during_winter_the_page_has_the_winter_css_banner_and_snow_but_not_the_old_orange_theme(self):
        html = self.page(at(2026, 12, 10, 12))
        self.assertIn("css/winter.css", html)
        self.assertNotIn("css/theme.css", html)                                # 주황 테마는 더 이상 불러오지 않는다
        self.assertIn('class="wt-banner"', html)
        self.assertIn("크리스마스까지 D-15", html)
        self.assertIn('class="wt-snow"', html)
        self.assertIn('name="theme-color" content="#15803d"', html)

    def test_after_winter_everything_is_gone_and_the_original_green_returns(self):
        html = self.page(at(2027, 1, 3, 0, 1))
        for gone in ("css/winter.css", "css/theme.css", "wt-banner", "wt-snow"):
            self.assertNotIn(gone, html)
        self.assertIn('name="theme-color" content="#059669"', html)

    def test_before_winter_it_is_the_original_green_too(self):
        self.assertNotIn("css/winter.css", self.page(at(2026, 11, 20, 12)))


class WinterStylesheetTests(SimpleTestCase):
    def css(self):
        from pathlib import Path

        from django.conf import settings
        return (Path(settings.BASE_DIR) / "static" / "css" / "winter.css").read_text(encoding="utf-8")

    def test_snow_never_blocks_clicks_and_respects_reduced_motion(self):
        css = self.css()
        self.assertIn("pointer-events: none", css)
        self.assertIn("prefers-reduced-motion: reduce", css)

    def test_green_stays_green_so_correct_and_wrong_answers_stay_distinguishable(self):
        css = self.css()
        self.assertIn("--color-emerald-600: #16a34a", css)                     # 에메랄드(정답·성공·주요 버튼)는 초록 계열
        self.assertIn("--color-teal-600: #dc2626", css)                        # 빨강은 보조색(그라데이션 끝)으로
