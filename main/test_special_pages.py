import io
import zipfile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import CalendarPDF, SpecialPage


@override_settings(MEDIA_ROOT="/tmp/rbs-special-pages-test-media")
class SpecialPagesTests(TestCase):
    def setUp(self):
        self.calendar = SpecialPage.objects.get(slug="calendar")

    def test_collection_and_calendar_page_are_public(self):
        home_response = self.client.get(reverse("main:index"))
        header = home_response.content.decode().split("</header>", 1)[0]
        self.assertNotIn(reverse("main:special_pages"), header)

        response = self.client.get(reverse("main:special_pages"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.calendar.title)
        self.assertContains(
            response, reverse("main:special_page_detail", args=["calendar"])
        )

        response = self.client.get(
            reverse("main:special_page_detail", args=["calendar"])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "現在、公開中のカレンダーはありません。")

    def test_pdf_is_downloaded_as_an_attachment(self):
        page = SpecialPage.objects.create(
            slug="brochure",
            title="案内",
            pdf=SimpleUploadedFile(
                "brochure.pdf",
                b"%PDF-1.4 calendar",
                content_type="application/pdf",
            ),
        )
        self.addCleanup(page.pdf.delete, save=False)

        response = self.client.get(
            reverse("main:special_page_download", args=["brochure"])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn(
            'attachment; filename="brochure.pdf"',
            response["Content-Disposition"],
        )
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 calendar")

    def test_calendar_pdfs_are_grouped_by_year_and_month(self):
        entries = [
            (2025, 12, "2025-december.pdf"),
            (2025, 1, "2025-january.pdf"),
            (2026, 4, "2026-april.pdf"),
        ]
        for year, month, filename in entries:
            calendar_pdf = CalendarPDF.objects.create(
                year=year,
                month=month,
                pdf=SimpleUploadedFile(filename, b"%PDF-1.4 calendar"),
            )
            self.addCleanup(calendar_pdf.pdf.delete, save=False)

        response = self.client.get(
            reverse("main:special_page_detail", args=["calendar"])
        )

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        positions = [
            content.index("2026年"),
            content.index("2026-april.pdf"),
            content.index("2025年"),
            content.index("2025-january.pdf"),
            content.index("2025-december.pdf"),
        ]
        self.assertEqual(positions, sorted(positions))
        for year, month, _filename in entries:
            self.assertContains(
                response,
                reverse("main:calendar_pdf_download", args=[year, month]),
            )
        self.assertContains(
            response, reverse("main:calendar_year_download", args=[2026])
        )

    def test_calendar_pdf_is_downloaded_by_year_and_month(self):
        calendar_pdf = CalendarPDF.objects.create(
            year=2026,
            month=4,
            pdf=SimpleUploadedFile("april.pdf", b"%PDF-1.4 april"),
        )
        self.addCleanup(calendar_pdf.pdf.delete, save=False)

        response = self.client.get(
            reverse("main:calendar_pdf_download", args=[2026, 4])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn('filename="april.pdf"', response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 april")

    def test_calendar_year_download_contains_available_months(self):
        entries = [
            (7, "july.pdf", b"%PDF-1.4 july"),
            (1, "january.pdf", b"%PDF-1.4 january"),
        ]
        for month, filename, content in entries:
            calendar_pdf = CalendarPDF.objects.create(
                year=2026,
                month=month,
                pdf=SimpleUploadedFile(filename, content),
            )
            self.addCleanup(calendar_pdf.pdf.delete, save=False)

        response = self.client.get(
            reverse("main:calendar_year_download", args=[2026])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        self.assertIn('filename="calendar-2026.zip"', response["Content-Disposition"])
        archive = zipfile.ZipFile(io.BytesIO(b"".join(response.streaming_content)))
        self.assertEqual(archive.namelist(), ["01-january.pdf", "07-july.pdf"])
        self.assertEqual(archive.read("07-july.pdf"), b"%PDF-1.4 july")

    def test_calendar_month_is_unique_per_year(self):
        calendar_pdf = CalendarPDF.objects.create(
            year=2026,
            month=4,
            pdf=SimpleUploadedFile("april.pdf", b"%PDF-1.4 april"),
        )
        self.addCleanup(calendar_pdf.pdf.delete, save=False)

        duplicate = CalendarPDF(
            year=2026,
            month=4,
            pdf=SimpleUploadedFile("duplicate.pdf", b"%PDF-1.4 duplicate"),
        )
        with self.assertRaises(ValidationError):
            duplicate.full_clean()

    def test_unpublished_page_and_missing_pdf_are_not_downloadable(self):
        inactive_page = SpecialPage.objects.create(
            slug="hidden",
            title="非公開",
            is_active=False,
        )

        self.assertEqual(
            self.client.get(
                reverse("main:special_page_detail", args=[inactive_page.slug])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("main:special_page_download", args=[self.calendar.slug])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("main:calendar_year_download", args=[2026])
            ).status_code,
            404,
        )

    def test_pdf_field_rejects_non_pdf_extension(self):
        self.calendar.pdf = SimpleUploadedFile(
            "calendar.txt", b"not a pdf", content_type="text/plain"
        )

        with self.assertRaises(ValidationError):
            self.calendar.full_clean()
