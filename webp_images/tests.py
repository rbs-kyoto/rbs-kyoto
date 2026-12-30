from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from main.models import FestivalYear, Pickup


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


class WebPFileFieldPickupTests(TestCase):
    def test_uploaded_pickup_png_is_converted_to_webp(self):
        image_buffer = BytesIO()
        # Pickup表示は1440x600。単色PNGはWebPの方が大きくなる場合があるため
        # グラデーションで実画像らしくする
        image = Image.linear_gradient("L").resize((1440, 600)).convert("RGB")
        image.save(image_buffer, format="PNG")
        upload = SimpleUploadedFile(
            "pickup.png",
            image_buffer.getvalue(),
            content_type="image/png",
        )

        with TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root
        ):
            pickup = Pickup.objects.create(title="テスト", image=upload)

            self.assertTrue(pickup.image.name.endswith(".webp"))
            with Image.open(pickup.image.path) as saved_image:
                self.assertEqual(saved_image.format, "WEBP")
                self.assertEqual(saved_image.size, (1440, 600))

    def test_uploaded_pickup_svg_is_saved_as_is(self):
        svg = (
            b'<svg xmlns="http://www.w3.org/2000/svg" '
            b'viewBox="0 0 1440 600"><rect width="1440" height="600" '
            b'fill="#819b37"/></svg>'
        )
        upload = SimpleUploadedFile(
            "pickup.svg", svg, content_type="image/svg+xml"
        )

        with TemporaryDirectory() as media_root, override_settings(
            MEDIA_ROOT=media_root
        ):
            pickup = Pickup.objects.create(title="テスト", image=upload)

            self.assertTrue(pickup.image.name.endswith(".svg"))
            with open(pickup.image.path, "rb") as saved_file:
                self.assertEqual(saved_file.read(), svg)
