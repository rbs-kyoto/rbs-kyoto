"""VIページDB管理化のテスト。DB登録分だけ表示し、未登録分は出さない。"""

from django.core.files.uploadedfile import SimpleUploadedFile
from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone
from django.urls import reverse

from .models import HeaderLogoSchedule, SiteLogoSettings
from .vi_models import (
    VisualIdentityLogotype,
    VisualIdentityPage,
    VisualIdentityRule,
)

SVG = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"


def svg_file(name):
    return SimpleUploadedFile(name, SVG, content_type="image/svg+xml")


@override_settings(MEDIA_ROOT="/tmp/rbs-vi-test-media")
class VisualIdentityDbTests(TestCase):
    def test_nothing_shown_when_db_empty(self):
        response = self.client.get(reverse("main:vi"))
        self.assertEqual(response.status_code, 200)
        # 見出しだけのセクションも、仮置き文・静的素材も出ない
        for text in [
            "ビジュアルアイデンティティ</h1>",
            "Visual Identity Guidelines",
            "Rules for Using the Logotype",
            "Applying to Use the Logotype",
            "使用規定",
            "使用申請",
            "ロゴタイプ A",
            "定められた基本形のまま",
            "PDFをダウンロード",
            "一括ダウンロード（ZIP）",
            "申請フォームへ",
            'aria-disabled="true"',
            "ロゴの変遷",
            "問い合わせ先",
        ]:
            self.assertNotContains(response, text)
        # ヘッダー／フッター標準ロゴも未登録なら表示しない
        self.assertNotContains(response, "global-header-logo")
        self.assertNotContains(response, "footer__logo")
        self.assertNotContains(response, "main/img/rbs.svg")
        self.assertNotContains(response, "main/img/rbs_long.svg")

    def test_only_registered_items_shown(self):
        page = VisualIdentityPage.objects.create(
            intro_text="DBの導入文",
            guideline_pdf=SimpleUploadedFile(
                "guideline.pdf", b"%PDF-1.4 test", content_type="application/pdf"
            ),
            guideline_text="ガイドライン説明",
            application_text="申請説明",
            application_url="https://example.com/apply",
        )
        VisualIdentityLogotype.objects.create(
            name="ロゴタイプ X", note="DB登録", image_light=svg_file("x.svg"), order=1
        )
        VisualIdentityRule.objects.create(text="DBの規定", order=1)

        response = self.client.get(reverse("main:vi"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "DBの導入文")
        self.assertContains(response, page.guideline_pdf.url)
        self.assertContains(response, "https://example.com/apply")
        self.assertContains(response, "ロゴタイプ X")
        self.assertContains(response, "DBの規定")
        for title in [
            "Visual Identity</h1>",
            "Visual Identity Guidelines",
            "Guidelines</h3>",
            "Logotype</h2>",
            "Rules for Using the Logotype",
            "Applying to Use the Logotype",
            "How to Apply",
        ]:
            self.assertContains(response, title)
        self.assertContains(response, "一括ダウンロード（ZIP）")
        # 未登録分（説明文・大きなロゴ）は出ない
        self.assertNotContains(response, "ロゴの基本形、色、余白")
        self.assertNotContains(response, "申請フォームからお申し込みください")
        self.assertNotContains(response, "vi-hero__logo")
        self.assertNotContains(response, "main/img/rbs_long.svg")
        self.assertNotContains(response, "ロゴタイプ A")

    def test_application_url_accepts_relative_and_absolute(self):
        from django.core.exceptions import ValidationError

        for url in ["/apply/", "apply/", "../apply/", "https://example.com/apply"]:
            page = VisualIdentityPage(application_url=url)
            page.full_clean()  # 例外が出なければ保存可

        VisualIdentityPage.objects.create(application_url="/apply/")
        response = self.client.get(reverse("main:vi"))
        self.assertContains(response, 'href="/apply/"')

        for url in [
            "javascript:alert(1)",
            "data:text/html,hi",
            "//example.com/apply",
            "/apply form/",
            "https://exa mple.com/apply",
        ]:
            with self.assertRaises(ValidationError, msg=url):
                VisualIdentityPage(application_url=url).full_clean()

    def test_section_numbers_have_no_gaps(self):
        # 使用規定だけ登録したら、それが 01 になる
        VisualIdentityRule.objects.create(text="DBの規定", order=1)
        response = self.client.get(reverse("main:vi"))
        self.assertContains(response, "01 / RULES")
        self.assertNotContains(response, "GUIDELINES")
        self.assertNotContains(response, "LOGOTYPE")

    def test_zip_hidden_and_404_when_no_assets(self):
        page = self.client.get(reverse("main:vi"))
        self.assertNotContains(page, "一括ダウンロード（ZIP）")
        response = self.client.get(reverse("main:vi_download"))
        self.assertEqual(response.status_code, 404)

    def test_zip_contains_only_db_assets_and_rules(self):
        import io
        import zipfile

        VisualIdentityPage.objects.create(
            guideline_pdf=SimpleUploadedFile(
                "guideline.pdf", b"%PDF-1.4 zip", content_type="application/pdf"
            ),
            hero_logo_light=svg_file("hero.svg"),
        )
        VisualIdentityLogotype.objects.create(
            name="ロゴタイプ X",
            image_light=svg_file("x-light.svg"),
            image_dark=svg_file("x-dark.svg"),
            order=1,
        )
        VisualIdentityLogotype.objects.create(
            name="非表示", image_light=svg_file("hidden.svg"), order=2, is_visible=False
        )
        # 使用規定もDBから変更できる（表示順・表示切替・増減）
        VisualIdentityRule.objects.create(text="規定その2", order=2)
        VisualIdentityRule.objects.create(text="規定その1", order=1)
        VisualIdentityRule.objects.create(text="非表示の規定", order=3, is_visible=False)

        response = self.client.get(reverse("main:vi_download"))
        self.assertEqual(response.status_code, 200)
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        names = archive.namelist()
        self.assertEqual(
            sorted(names),
            [
                "rbs-vi/guidelines/guideline.pdf",
                "rbs-vi/hero/logo-light.svg",
                "rbs-vi/logotypes/01-dark.svg",
                "rbs-vi/logotypes/01-light.svg",
            ],
        )
        self.assertEqual(
            archive.read("rbs-vi/guidelines/guideline.pdf"), b"%PDF-1.4 zip"
        )

        page = self.client.get(reverse("main:vi"))
        self.assertContains(page, "規定その1")
        self.assertContains(page, "規定その2")
        self.assertNotContains(page, "非表示の規定")
        content = page.content.decode()
        self.assertLess(content.index("規定その1"), content.index("規定その2"))

    def _schedule(self, **kwargs):
        today = timezone.localdate()
        defaults = {
            "image": svg_file("header.svg"),
            "starts_on": today - timedelta(days=1),
            "ends_on": today + timedelta(days=1),
        }
        defaults.update(kwargs)
        return HeaderLogoSchedule.objects.create(**defaults)

    def _defaults(self, **kwargs):
        return SiteLogoSettings.objects.create(**kwargs)

    def test_standard_logos_shown_without_schedule(self):
        defaults = self._defaults(
            header_image_light=svg_file("header-light.svg"),
            header_image_dark=svg_file("header-dark.svg"),
            footer_image_light=svg_file("footer-light.svg"),
            footer_image_dark=svg_file("footer-dark.svg"),
        )
        response = self.client.get(reverse("main:vi"))
        self.assertContains(response, f'src="{defaults.header_image_light.url}"')
        self.assertContains(response, defaults.header_image_dark.url)
        self.assertContains(response, f'src="{defaults.footer_image_light.url}"')
        self.assertContains(response, defaults.footer_image_dark.url)
        self.assertNotContains(response, "main/img/rbs.svg")
        self.assertNotContains(response, "main/img/rbs_long.svg")

    def test_period_header_overrides_only_header(self):
        defaults = self._defaults(
            header_image_light=svg_file("header-standard.svg"),
            footer_image_light=svg_file("footer-standard.svg"),
        )
        schedule = self._schedule(image=svg_file("header-period.svg"))
        response = self.client.get(reverse("main:vi"))
        self.assertContains(response, schedule.image.url)
        self.assertNotContains(response, defaults.header_image_light.url)
        self.assertContains(response, defaults.footer_image_light.url)

    def test_outside_period_returns_to_standard_header(self):
        defaults = self._defaults(
            header_image_light=svg_file("header-standard.svg"),
            footer_image_light=svg_file("footer-standard.svg"),
        )
        today = timezone.localdate()
        schedule = self._schedule(
            image=svg_file("header-period.svg"),
            starts_on=today + timedelta(days=1),
            ends_on=today + timedelta(days=2),
        )
        response = self.client.get(reverse("main:vi"))
        self.assertContains(response, defaults.header_image_light.url)
        self.assertContains(response, defaults.footer_image_light.url)
        self.assertNotContains(response, schedule.image.url)

    def test_standard_logo_single_side_used_for_both_modes(self):
        defaults = self._defaults(
            header_image_dark=svg_file("header-dark.svg"),
            footer_image_light=svg_file("footer-light.svg"),
        )
        response = self.client.get(reverse("main:vi"))
        self.assertContains(
            response, f'src="{defaults.header_image_dark.url}"'
        )
        self.assertContains(
            response, f'data-theme-dark-src="{defaults.footer_image_light.url}"'
        )

    def test_logo_admin_screens(self):
        from django.contrib import admin

        from .admin import HeaderLogoScheduleAdmin, SiteLogoSettingsAdmin
        from .vi_admin import VisualIdentityPageAdmin

        self.assertIn(SiteLogoSettings, admin.site._registry)
        self.assertIn(HeaderLogoSchedule, admin.site._registry)
        default_fields = [
            field
            for _title, options in SiteLogoSettingsAdmin.fieldsets
            for field in options["fields"]
        ]
        self.assertEqual(
            default_fields,
            [
                "header_image_light",
                "header_image_dark",
                "footer_image_light",
                "footer_image_dark",
            ],
        )
        self.assertEqual(
            HeaderLogoScheduleAdmin.fields, ("starts_on", "ends_on", "image")
        )
        vi_fields = [
            field
            for _title, options in VisualIdentityPageAdmin.fieldsets
            for field in options["fields"]
        ]
        self.assertFalse(any("footer" in field for field in vi_fields))

    def test_missing_table_shows_nothing_and_does_not_500(self):
        # migrate前（テーブル未作成）でも500にせず、未登録として何も出さない
        from unittest.mock import patch

        from django.db import OperationalError

        from .context_processors import footer_content

        with patch(
            "main.context_processors.SiteLogoSettings.objects.filter",
            side_effect=OperationalError("no such table"),
        ), patch(
            "main.context_processors.HeaderLogoSchedule.objects.filter",
            side_effect=OperationalError("no such table"),
        ):
            context = footer_content(None)
        self.assertIsNone(context["header_logo_url"])
        self.assertIsNone(context["header_logo_dark_url"])
        self.assertIsNone(context["footer_logo_url"])
        self.assertIsNone(context["footer_logo_dark_url"])

        with patch(
            "main.vi_views.VisualIdentityPage.objects.filter",
            side_effect=OperationalError("no such table"),
        ), patch(
            "main.vi_views.VisualIdentityLogotype.objects.filter",
            side_effect=OperationalError("no such table"),
        ), patch(
            "main.vi_views.VisualIdentityRule.objects.filter",
            side_effect=OperationalError("no such table"),
        ):
            response = self.client.get(reverse("main:vi"))
            zip_response = self.client.get(reverse("main:vi_download"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "main/img/rbs_long.svg")
        self.assertEqual(zip_response.status_code, 404)

    def test_zip_uses_specified_download_names(self):
        import io
        import zipfile

        VisualIdentityPage.objects.create(
            guideline_pdf=SimpleUploadedFile(
                "guideline.pdf", b"%PDF-1.4 named", content_type="application/pdf"
            ),
            guideline_download_name="rbs-vi-guideline",
            hero_logo_light=svg_file("hero.svg"),
            hero_logo_dark=svg_file("hero-dark.svg"),
            hero_download_name="Logotype_main",
        )
        VisualIdentityLogotype.objects.create(
            name="ロゴタイプ A",
            download_name="Logotype_a",
            image_light=svg_file("a-light.svg"),
            image_dark=svg_file("a-dark.svg"),
            order=1,
        )
        # フッター標準ロゴはVI ZIPに入らない
        self._defaults(footer_image_light=svg_file("footer.svg"))
        # 未指定は現行の固定形式名
        VisualIdentityLogotype.objects.create(
            name="ロゴタイプ B", image_light=svg_file("b.svg"), order=2
        )

        response = self.client.get(reverse("main:vi_download"))
        self.assertEqual(response.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        self.assertEqual(
            sorted(names),
            [
                "rbs-vi/guidelines/rbs-vi-guideline.pdf",
                "rbs-vi/hero/Logotype_main-dark.svg",
                "rbs-vi/hero/Logotype_main-light.svg",
                "rbs-vi/logotypes/02-light.svg",
                "rbs-vi/logotypes/Logotype_a-dark.svg",
                "rbs-vi/logotypes/Logotype_a-light.svg",
            ],
        )
        # ガイドラインPDFの個別ダウンロード保存名も指定名になる
        page = self.client.get(reverse("main:vi"))
        self.assertContains(page, 'download="rbs-vi-guideline.pdf"')

    def test_download_name_normalization_and_collision(self):
        import io
        import zipfile

        from django.core.exceptions import ValidationError

        from .vi_models import normalize_download_base

        self.assertEqual(normalize_download_base("Logotype_a"), "Logotype_a")
        self.assertEqual(normalize_download_base("Logotype_a-light.svg"), "Logotype_a")
        self.assertEqual(normalize_download_base("Logotype_a-dark"), "Logotype_a")
        self.assertEqual(normalize_download_base("Logotype_a.PNG"), "Logotype_a")
        self.assertEqual(normalize_download_base(""), "")
        # パス区切り等は admin 入力（full_clean）で弾く
        with self.assertRaises(ValidationError):
            VisualIdentityLogotype(
                name="x", download_name="a/b", image_light="vi/logotypes/x.svg"
            ).full_clean()

        # 拡張子・-light 付きで指定しても二重にならず、同名衝突は -2 が付く
        VisualIdentityLogotype.objects.create(
            name="A",
            download_name="Logotype_a-light.svg",
            image_light=svg_file("a1.svg"),
            order=1,
        )
        VisualIdentityLogotype.objects.create(
            name="A2",
            download_name="Logotype_a",
            image_light=svg_file("a2.svg"),
            order=2,
        )
        response = self.client.get(reverse("main:vi_download"))
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        self.assertEqual(
            sorted(names),
            [
                "rbs-vi/logotypes/Logotype_a-light-2.svg",
                "rbs-vi/logotypes/Logotype_a-light.svg",
            ],
        )
