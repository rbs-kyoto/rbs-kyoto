from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from main.models import FestivalYear


class WebPImageFieldTests(TestCase):
    def test_uploaded_festival_hero_is_converted_and_resized(self):
        image_buffer = BytesIO()
        Image.new("RGB", (2400, 1200), color="red").save(
            image_buffer, format="PNG"
        )
        upload = SimpleUploadedFile(
            "festival-hero.png",
            image_buffer.getvalue(),
            content_type="image/png",
        )

        with TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root
        ):
            festival = FestivalYear.objects.create(
                year=2080,
                title="テスト",
                hero_image=upload,
            )

            self.assertTrue(festival.hero_image.name.endswith(".webp"))
            with Image.open(festival.hero_image.path) as saved_image:
                self.assertEqual(saved_image.format, "WEBP")
                self.assertEqual(saved_image.size, (1920, 960))
