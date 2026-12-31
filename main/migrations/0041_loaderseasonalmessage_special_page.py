# Generated manually on 2026-12-31

import django.core.validators
import webp_images.fields
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0040_loaderseasonalmessage"),
    ]

    operations = [
        migrations.AddField(
            model_name="loaderseasonalmessage",
            name="show_special_page",
            field=models.BooleanField(
                default=False,
                help_text="有効にすると、表示期間中の初回アクセス時だけ、サイト表示前に画像と閉じるボタンだけの全画面ページを出します。閉じると同じ期間中は再表示されません。",
                verbose_name="初回アクセス時の特別ページを表示する",
            ),
        ),
        migrations.AddField(
            model_name="loaderseasonalmessage",
            name="special_page_image",
            field=webp_images.fields.WebPFileField(
                blank=True,
                help_text="SVG可。空欄の場合は上の季節画像をそのまま使います。PNG/JPEG等のラスター画像はWebPへ自動変換されます。",
                upload_to="loader-seasonal-special/",
                validators=[
                    django.core.validators.FileExtensionValidator(
                        ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
                    )
                ],
                verbose_name="特別ページ用画像",
            ),
        ),
        migrations.AddField(
            model_name="loaderseasonalmessage",
            name="special_page_alt",
            field=models.CharField(
                blank=True,
                help_text="空欄の場合は上の代替テキストを使います。",
                max_length=200,
                verbose_name="特別ページ用代替テキスト",
            ),
        ),
    ]
