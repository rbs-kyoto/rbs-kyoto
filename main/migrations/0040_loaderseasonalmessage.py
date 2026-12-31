# Generated manually on 2026-12-31

import django.core.validators
import webp_images.fields
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0039_alter_pickup_image"),
    ]

    operations = [
        migrations.CreateModel(
            name="LoaderSeasonalMessage",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("title", models.CharField(max_length=100, verbose_name="名前")),
                (
                    "image",
                    webp_images.fields.WebPFileField(
                        help_text="SVG可。PNG/JPEG等のラスター画像はWebPへ自動変換されます。",
                        upload_to="loader-seasonal/",
                        validators=[
                            django.core.validators.FileExtensionValidator(
                                ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
                            )
                        ],
                        verbose_name="画像",
                    ),
                ),
                (
                    "alt",
                    models.CharField(
                        blank=True, max_length=200, verbose_name="代替テキスト"
                    ),
                ),
                (
                    "start_month",
                    models.PositiveSmallIntegerField(
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(12),
                        ],
                        verbose_name="表示開始（月）",
                    ),
                ),
                (
                    "start_day",
                    models.PositiveSmallIntegerField(
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(31),
                        ],
                        verbose_name="表示開始（日）",
                    ),
                ),
                (
                    "end_month",
                    models.PositiveSmallIntegerField(
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(12),
                        ],
                        verbose_name="表示終了（月）",
                    ),
                ),
                (
                    "end_day",
                    models.PositiveSmallIntegerField(
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(31),
                        ],
                        verbose_name="表示終了（日）",
                    ),
                ),
                ("is_active", models.BooleanField(default=True, verbose_name="有効")),
                (
                    "order",
                    models.PositiveIntegerField(default=0, verbose_name="表示順"),
                ),
            ],
            options={
                "verbose_name": "読み込み画面の季節画像",
                "verbose_name_plural": "読み込み画面の季節画像",
                "ordering": ["order", "pk"],
            },
        ),
    ]
