# ヘッダー／フッター標準ロゴをDB設定にし、期間限定はヘッダーだけにする
# (2026-12-22)
#
# SiteLogoSettings（シングルトン）にヘッダー標準・フッター標準の
# ライト／ダーク画像を持つ。HeaderLogoSchedule は期間限定ヘッダー専用にし、
# フッター欄は外す。既存の期間設定にフッター画像が登録済みなら、
# 現在表示中のものを優先してフッター標準へ引き継ぐ。
# 静的標準画像へのフォールバックは用意しない。

import django.core.validators
from django.db import migrations, models
from django.utils import timezone

LOGO_VALIDATORS = [
    django.core.validators.FileExtensionValidator(
        ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
    )
]


def copy_footer_to_defaults(apps, schema_editor):
    SiteLogoSettings = apps.get_model("main", "SiteLogoSettings")
    HeaderLogoSchedule = apps.get_model("main", "HeaderLogoSchedule")
    candidates = [
        schedule
        for schedule in HeaderLogoSchedule.objects.all()
        if schedule.footer_image_light or schedule.footer_image_dark
    ]
    if not candidates:
        return
    today = timezone.localdate()
    candidates.sort(
        key=lambda schedule: (
            schedule.starts_on <= today <= schedule.ends_on,
            schedule.starts_on,
            schedule.pk,
        ),
        reverse=True,
    )
    source = candidates[0]
    settings = SiteLogoSettings.objects.filter(pk=1).first()
    if settings is None:
        settings = SiteLogoSettings(pk=1)
    if not settings.footer_image_light and source.footer_image_light:
        settings.footer_image_light = source.footer_image_light.name
    if not settings.footer_image_dark and source.footer_image_dark:
        settings.footer_image_dark = source.footer_image_dark.name
    settings.save()


def copy_footer_back_to_schedules(apps, schema_editor):
    SiteLogoSettings = apps.get_model("main", "SiteLogoSettings")
    HeaderLogoSchedule = apps.get_model("main", "HeaderLogoSchedule")
    settings = SiteLogoSettings.objects.filter(pk=1).first()
    if not settings or not (
        settings.footer_image_light or settings.footer_image_dark
    ):
        return
    for schedule in HeaderLogoSchedule.objects.all():
        changed = []
        if not schedule.footer_image_light and settings.footer_image_light:
            schedule.footer_image_light = settings.footer_image_light.name
            changed.append("footer_image_light")
        if not schedule.footer_image_dark and settings.footer_image_dark:
            schedule.footer_image_dark = settings.footer_image_dark.name
            changed.append("footer_image_dark")
        if changed:
            schedule.save(update_fields=changed)


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0023_footer_logo_to_header_schedule"),
    ]

    operations = [
        migrations.CreateModel(
            name="SiteLogoSettings",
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
                    "header_image_light",
                    models.FileField(
                        blank=True,
                        help_text="SVG可。期間限定ヘッダーロゴが無い期間に表示します。空欄の場合は表示しません。",
                        upload_to="header-logos/",
                        validators=LOGO_VALIDATORS,
                        verbose_name="ヘッダーロゴ画像（標準・ライト用）",
                    ),
                ),
                (
                    "header_image_dark",
                    models.FileField(
                        blank=True,
                        help_text="空欄の場合はライト用を使います。ライト用が空欄でこちらだけ登録した場合は、こちらを両モードで使います。",
                        upload_to="header-logos/",
                        validators=LOGO_VALIDATORS,
                        verbose_name="ヘッダーロゴ画像（標準・ダーク用）",
                    ),
                ),
                (
                    "footer_image_light",
                    models.FileField(
                        blank=True,
                        help_text="SVG可。空欄の場合は表示しません。",
                        upload_to="footer-logos/",
                        validators=LOGO_VALIDATORS,
                        verbose_name="フッターロゴ画像（標準・ライト用）",
                    ),
                ),
                (
                    "footer_image_dark",
                    models.FileField(
                        blank=True,
                        help_text="空欄の場合はライト用を使います。ライト用が空欄でこちらだけ登録した場合は、こちらを両モードで使います。",
                        upload_to="footer-logos/",
                        validators=LOGO_VALIDATORS,
                        verbose_name="フッターロゴ画像（標準・ダーク用）",
                    ),
                ),
            ],
            options={
                "verbose_name": "ヘッダー・フッター標準ロゴ",
                "verbose_name_plural": "ヘッダー・フッター標準ロゴ",
            },
        ),
        migrations.RunPython(
            copy_footer_to_defaults,
            copy_footer_back_to_schedules,
        ),
        migrations.RemoveField(
            model_name="headerlogoschedule",
            name="footer_image_dark",
        ),
        migrations.RemoveField(
            model_name="headerlogoschedule",
            name="footer_image_light",
        ),
        migrations.AlterModelOptions(
            name="headerlogoschedule",
            options={
                "ordering": ["starts_on", "pk"],
                "verbose_name": "ヘッダーロゴ（期間限定）",
                "verbose_name_plural": "ヘッダーロゴ（期間限定）",
            },
        ),
        migrations.AlterField(
            model_name="headerlogoschedule",
            name="image",
            field=models.FileField(
                help_text="SVG可。指定期間中だけ、標準ヘッダーロゴの代わりに表示します。",
                upload_to="header-logos/",
                validators=LOGO_VALIDATORS,
                verbose_name="ヘッダーロゴ画像（期間限定）",
            ),
        ),
    ]
