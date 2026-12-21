# Generated for VIページDB管理化 (2026-12-21)
# 0018_news_visibility は apply.py が既存の最新マイグレーション名に置き換える。

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0018_news_visibility"),
    ]

    operations = [
        migrations.CreateModel(
            name="VisualIdentityLogotype",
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
                ("name", models.CharField(help_text="例: ロゴタイプ A", max_length=100, verbose_name="名前")),
                (
                    "note",
                    models.CharField(
                        blank=True,
                        help_text="例: 基本形",
                        max_length=200,
                        verbose_name="キャプション",
                    ),
                ),
                (
                    "image_light",
                    models.FileField(
                        help_text="SVG可。",
                        upload_to="vi/logotypes/",
                        validators=[
                            django.core.validators.FileExtensionValidator(
                                ["svg", "png", "jpg", "jpeg", "webp"]
                            )
                        ],
                        verbose_name="画像（ライト用）",
                    ),
                ),
                (
                    "image_dark",
                    models.FileField(
                        blank=True,
                        help_text="空欄の場合はライト用を使います。",
                        upload_to="vi/logotypes/",
                        validators=[
                            django.core.validators.FileExtensionValidator(
                                ["svg", "png", "jpg", "jpeg", "webp"]
                            )
                        ],
                        verbose_name="画像（ダーク用）",
                    ),
                ),
                ("order", models.PositiveIntegerField(default=0, verbose_name="表示順")),
                ("is_visible", models.BooleanField(default=True, verbose_name="表示する")),
            ],
            options={
                "verbose_name": "VIロゴタイプ",
                "verbose_name_plural": "VIロゴタイプ",
                "ordering": ["order", "id"],
            },
        ),
        migrations.CreateModel(
            name="VisualIdentityPage",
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
                (
                    "intro_text",
                    models.TextField(
                        blank=True,
                        help_text="空欄の場合は既定の導入文を表示します。改行はそのまま表示されます。",
                        verbose_name="導入文",
                    ),
                ),
                (
                    "hero_logo_light",
                    models.FileField(
                        blank=True,
                        help_text="SVG可。空欄の場合は既存のロゴ素材を表示します。",
                        upload_to="vi/hero/",
                        validators=[
                            django.core.validators.FileExtensionValidator(
                                ["svg", "png", "jpg", "jpeg", "webp"]
                            )
                        ],
                        verbose_name="大きなロゴ（ライト用）",
                    ),
                ),
                (
                    "hero_logo_dark",
                    models.FileField(
                        blank=True,
                        help_text="空欄の場合はライト用（未設定時は既存素材）を使います。",
                        upload_to="vi/hero/",
                        validators=[
                            django.core.validators.FileExtensionValidator(
                                ["svg", "png", "jpg", "jpeg", "webp"]
                            )
                        ],
                        verbose_name="大きなロゴ（ダーク用）",
                    ),
                ),
                (
                    "guideline_pdf",
                    models.FileField(
                        blank=True,
                        help_text="登録すると「PDFをダウンロード」がこのファイルに繋がります。未登録時は枠表示のままです。",
                        upload_to="vi/guidelines/",
                        validators=[
                            django.core.validators.FileExtensionValidator(["pdf"])
                        ],
                        verbose_name="ガイドラインPDF",
                    ),
                ),
                (
                    "guideline_text",
                    models.TextField(
                        blank=True,
                        help_text="空欄の場合は既定の説明文を表示します。",
                        verbose_name="ガイドライン説明文",
                    ),
                ),
                (
                    "application_url",
                    models.URLField(
                        blank=True,
                        help_text="未設定時は枠表示のままです。",
                        verbose_name="申請フォームURL",
                    ),
                ),
                (
                    "application_text",
                    models.TextField(
                        blank=True,
                        help_text="空欄の場合は既定の説明文を表示します。",
                        verbose_name="使用申請説明文",
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="更新日時"),
                ),
            ],
            options={
                "verbose_name": "VIページ",
                "verbose_name_plural": "VIページ",
            },
        ),
        migrations.CreateModel(
            name="VisualIdentityRule",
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
                ("text", models.TextField(verbose_name="規定文")),
                ("order", models.PositiveIntegerField(default=0, verbose_name="表示順")),
                ("is_visible", models.BooleanField(default=True, verbose_name="表示する")),
            ],
            options={
                "verbose_name": "VI使用規定",
                "verbose_name_plural": "VI使用規定",
                "ordering": ["order", "id"],
            },
        ),
    ]
