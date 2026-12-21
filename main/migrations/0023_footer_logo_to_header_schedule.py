# フッターロゴをVIページからヘッダーロゴ設定へ移す (2026-12-22)
#
# ヘッダー画像は HeaderLogoSchedule（admin「ヘッダーロゴ」、期間指定）で
# 変更できる。フッター画像も同じ画面で変更できるよう、同じモデルへ
# footer_image_light / footer_image_dark を足し、VIページ側の
# footer_logo_* は廃止する。VI一括ZIPにもフッターは含めない。
# 既にVIページへ登録済みのフッター画像があれば、既存の全期間設定へ
# 空欄分だけ引き継ぐ。

import django.core.validators
from django.db import migrations, models
from django.utils import timezone

LOGO_VALIDATORS = [
    django.core.validators.FileExtensionValidator(
        ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
    )
]


def copy_footer_to_header_schedule(apps, schema_editor):
    VisualIdentityPage = apps.get_model("main", "VisualIdentityPage")
    HeaderLogoSchedule = apps.get_model("main", "HeaderLogoSchedule")
    page = VisualIdentityPage.objects.filter(pk=1).first()
    if not page or not (page.footer_logo_light or page.footer_logo_dark):
        return
    for schedule in HeaderLogoSchedule.objects.all():
        changed = []
        if not schedule.footer_image_light and page.footer_logo_light:
            schedule.footer_image_light = page.footer_logo_light.name
            changed.append("footer_image_light")
        if not schedule.footer_image_dark and page.footer_logo_dark:
            schedule.footer_image_dark = page.footer_logo_dark.name
            changed.append("footer_image_dark")
        if changed:
            schedule.save(update_fields=changed)


def copy_footer_back_to_vi_page(apps, schema_editor):
    VisualIdentityPage = apps.get_model("main", "VisualIdentityPage")
    HeaderLogoSchedule = apps.get_model("main", "HeaderLogoSchedule")
    schedule = (
        HeaderLogoSchedule.objects.exclude(footer_image_light="")
        .order_by("-starts_on", "-pk")
        .first()
        or HeaderLogoSchedule.objects.exclude(footer_image_dark="")
        .order_by("-starts_on", "-pk")
        .first()
    )
    if not schedule:
        return
    page = VisualIdentityPage.objects.filter(pk=1).first()
    if page is None:
        page = VisualIdentityPage(pk=1, updated_at=timezone.now())
    page.footer_logo_light = schedule.footer_image_light.name
    page.footer_logo_dark = schedule.footer_image_dark.name
    page.save()


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0022_download_names"),
    ]

    operations = [
        migrations.AddField(
            model_name="headerlogoschedule",
            name="footer_image_dark",
            field=models.FileField(
                blank=True,
                help_text="空欄の場合はライト用を使います。ライト用が空欄でこちらだけ登録した場合は、こちらを両モードで使います。期間設定が無い・空欄の場合は標準のフッター画像を表示します。",
                upload_to="footer-logos/",
                validators=LOGO_VALIDATORS,
                verbose_name="フッターロゴ画像（ダーク用）",
            ),
        ),
        migrations.AddField(
            model_name="headerlogoschedule",
            name="footer_image_light",
            field=models.FileField(
                blank=True,
                help_text="SVG可。ヘッダーロゴと同じ期間でフッターに表示されます。空欄の場合は標準のフッター画像を表示します。",
                upload_to="footer-logos/",
                validators=LOGO_VALIDATORS,
                verbose_name="フッターロゴ画像（ライト用）",
            ),
        ),
        migrations.AlterField(
            model_name="headerlogoschedule",
            name="image",
            field=models.FileField(
                upload_to="header-logos/",
                validators=LOGO_VALIDATORS,
                verbose_name="ヘッダーロゴ画像",
            ),
        ),
        migrations.RunPython(
            copy_footer_to_header_schedule,
            copy_footer_back_to_vi_page,
        ),
        migrations.RemoveField(
            model_name="visualidentitypage",
            name="footer_download_name",
        ),
        migrations.RemoveField(
            model_name="visualidentitypage",
            name="footer_logo_dark",
        ),
        migrations.RemoveField(
            model_name="visualidentitypage",
            name="footer_logo_light",
        ),
    ]
