"""読み込み画面の季節画像（DB登録）のテスト。

DB登録され期間内のものだけ表示し、未登録・期間外・無効では
何も表示しない。年またぎ期間（12月25日〜1月3日等）にも対応する。
"""

from datetime import date
from unittest.mock import patch

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings

from .context_processors import _loader_seasonal_message, footer_content
from .models import LoaderSeasonalMessage

SVG = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"


def svg_file(name="seasonal.svg"):
    return SimpleUploadedFile(name, SVG, content_type="image/svg+xml")


def make_message(**kwargs):
    defaults = {
        "title": "お正月",
        "image": svg_file(),
        "alt": "明けましておめでとうございます",
        "start_month": 1,
        "start_day": 1,
        "end_month": 1,
        "end_day": 3,
    }
    defaults.update(kwargs)
    return LoaderSeasonalMessage.objects.create(**defaults)


@override_settings(MEDIA_ROOT="/tmp/rbs-loader-seasonal-test-media")
class LoaderSeasonalMessageTests(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_shown_during_period(self):
        message = make_message()
        self.assertEqual(
            LoaderSeasonalMessage.current(date(2027, 1, 1)), message
        )
        self.assertEqual(
            LoaderSeasonalMessage.current(date(2027, 1, 3)), message
        )
        result = _loader_seasonal_message(date(2027, 1, 2))
        self.assertEqual(result["image_url"], message.image.url)
        self.assertEqual(result["alt"], "明けましておめでとうございます")

    def test_hidden_outside_period(self):
        make_message()
        self.assertIsNone(LoaderSeasonalMessage.current(date(2026, 12, 31)))
        self.assertIsNone(LoaderSeasonalMessage.current(date(2027, 1, 4)))
        self.assertIsNone(_loader_seasonal_message(date(2027, 1, 4)))

    def test_year_crossing_period(self):
        message = make_message(
            title="年末年始",
            start_month=12,
            start_day=25,
            end_month=1,
            end_day=3,
        )
        self.assertEqual(
            LoaderSeasonalMessage.current(date(2026, 12, 25)), message
        )
        self.assertEqual(
            LoaderSeasonalMessage.current(date(2026, 12, 31)), message
        )
        self.assertEqual(
            LoaderSeasonalMessage.current(date(2027, 1, 3)), message
        )
        self.assertIsNone(LoaderSeasonalMessage.current(date(2026, 12, 24)))
        self.assertIsNone(LoaderSeasonalMessage.current(date(2027, 1, 4)))
        self.assertIsNone(LoaderSeasonalMessage.current(date(2027, 6, 1)))

    def test_inactive_is_hidden(self):
        make_message(is_active=False)
        self.assertIsNone(LoaderSeasonalMessage.current(date(2027, 1, 1)))
        self.assertIsNone(_loader_seasonal_message(date(2027, 1, 1)))

    def test_nothing_when_unregistered(self):
        self.assertIsNone(LoaderSeasonalMessage.current(date(2027, 1, 1)))
        self.assertIsNone(_loader_seasonal_message(date(2027, 1, 1)))

    def test_first_by_order_wins(self):
        make_message(title="後", image=svg_file("b.svg"), order=2)
        first = make_message(title="先", image=svg_file("a.svg"), order=1)
        self.assertEqual(
            LoaderSeasonalMessage.current(date(2027, 1, 1)), first
        )

    def test_invalid_month_day_rejected(self):
        message = LoaderSeasonalMessage(
            title="不正",
            image=svg_file(),
            start_month=2,
            start_day=30,
            end_month=3,
            end_day=1,
        )
        with self.assertRaises(ValidationError):
            message.full_clean()

    def test_context_processor_uses_japan_date(self):
        message = make_message()
        request = RequestFactory().get("/")
        with patch(
            "main.context_processors.timezone.localdate",
            return_value=date(2027, 1, 1),
        ):
            context = footer_content(request)
        self.assertEqual(
            context["loader_seasonal_message"]["image_url"],
            message.image.url,
        )


@override_settings(MEDIA_ROOT="/tmp/rbs-loader-seasonal-test-media")
class SeasonalSpecialPageTests(TestCase):
    """期間中初回アクセスのみの特別ページ（試験実装）。"""

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def context_on(self, day, cookies=None):
        request = RequestFactory().get("/")
        request.COOKIES = cookies or {}
        with patch(
            "main.context_processors.timezone.localdate", return_value=day
        ):
            return footer_content(request)

    def test_shown_on_first_access_in_period(self):
        message = make_message(
            show_special_page=True,
            special_page_image=svg_file("special.svg"),
            special_page_alt="特別ページ",
        )
        context = self.context_on(date(2027, 1, 1))
        special = context["seasonal_special_page"]
        self.assertIsNotNone(special)
        self.assertEqual(special["image_url"], message.special_page_image.url)
        self.assertEqual(special["alt"], "特別ページ")
        self.assertGreater(special["cookie_max_age"], 0)

    def test_not_shown_after_close_cookie(self):
        make_message(show_special_page=True)
        first = self.context_on(date(2027, 1, 1))["seasonal_special_page"]
        second = self.context_on(
            date(2027, 1, 2),
            cookies={"rbs-seasonal-special": first["cookie_key"]},
        )
        self.assertIsNone(second["seasonal_special_page"])
        # ローダーの季節画像自体は期間中そのまま出る
        self.assertIsNotNone(second["loader_seasonal_message"])

    def test_fallback_to_seasonal_image(self):
        message = make_message(show_special_page=True)
        special = self.context_on(date(2027, 1, 1))["seasonal_special_page"]
        self.assertEqual(special["image_url"], message.image.url)
        self.assertEqual(special["alt"], message.alt)

    def test_hidden_when_special_page_disabled(self):
        make_message(show_special_page=False)
        context = self.context_on(date(2027, 1, 1))
        self.assertIsNone(context["seasonal_special_page"])
        self.assertIsNotNone(context["loader_seasonal_message"])

    def test_hidden_outside_period_and_when_inactive(self):
        make_message(show_special_page=True)
        self.assertIsNone(
            self.context_on(date(2027, 1, 4))["seasonal_special_page"]
        )
        cache.clear()
        LoaderSeasonalMessage.objects.update(is_active=False)
        self.assertIsNone(
            self.context_on(date(2027, 1, 1))["seasonal_special_page"]
        )

    def test_cookie_key_changes_with_period_occurrence(self):
        message = make_message(
            show_special_page=True,
            start_month=12,
            start_day=25,
            end_month=1,
            end_day=3,
        )
        # 年またぎの同じ期間では同じキー（閉じたら再表示されない）
        self.assertEqual(
            message.special_cookie_key(date(2026, 12, 31)),
            message.special_cookie_key(date(2027, 1, 2)),
        )
        # 次の期間（翌年）ではキーが変わり、また表示される
        self.assertNotEqual(
            message.special_cookie_key(date(2026, 12, 31)),
            message.special_cookie_key(date(2027, 12, 31)),
        )
