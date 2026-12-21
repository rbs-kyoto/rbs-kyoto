# VIフォールバック廃止に伴うhelp_text変更 (2026-12-22)

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0020_footer_logo'),
    ]

    operations = [
        migrations.AlterField(
            model_name='visualidentitypage',
            name='application_text',
            field=models.TextField(blank=True, help_text='空欄の場合は表示しません。', verbose_name='使用申請説明文'),
        ),
        migrations.AlterField(
            model_name='visualidentitypage',
            name='application_url',
            field=models.URLField(blank=True, help_text='未設定時は表示しません。', verbose_name='申請フォームURL'),
        ),
        migrations.AlterField(
            model_name='visualidentitypage',
            name='footer_logo_dark',
            field=models.FileField(blank=True, help_text='空欄の場合はライト用を使います。ライト用が空欄でこちらだけ登録した場合は、こちらを両モードで使います。', upload_to='vi/footer/', validators=[django.core.validators.FileExtensionValidator(['svg', 'png', 'jpg', 'jpeg', 'webp'])], verbose_name='フッターロゴ（ダーク用）'),
        ),
        migrations.AlterField(
            model_name='visualidentitypage',
            name='footer_logo_light',
            field=models.FileField(blank=True, help_text='SVG可。全ページのフッターに表示されます。空欄の場合はフッター画像を表示しません。', upload_to='vi/footer/', validators=[django.core.validators.FileExtensionValidator(['svg', 'png', 'jpg', 'jpeg', 'webp'])], verbose_name='フッターロゴ（ライト用）'),
        ),
        migrations.AlterField(
            model_name='visualidentitypage',
            name='guideline_pdf',
            field=models.FileField(blank=True, help_text='登録すると「PDFをダウンロード」がこのファイルに繋がります。未登録時は表示しません。', upload_to='vi/guidelines/', validators=[django.core.validators.FileExtensionValidator(['pdf'])], verbose_name='ガイドラインPDF'),
        ),
        migrations.AlterField(
            model_name='visualidentitypage',
            name='guideline_text',
            field=models.TextField(blank=True, help_text='空欄の場合は表示しません。', verbose_name='ガイドライン説明文'),
        ),
        migrations.AlterField(
            model_name='visualidentitypage',
            name='hero_logo_dark',
            field=models.FileField(blank=True, help_text='空欄の場合はライト用を使います。ライト用が空欄でこちらだけ登録した場合は、こちらを両モードで使います。', upload_to='vi/hero/', validators=[django.core.validators.FileExtensionValidator(['svg', 'png', 'jpg', 'jpeg', 'webp'])], verbose_name='大きなロゴ（ダーク用）'),
        ),
        migrations.AlterField(
            model_name='visualidentitypage',
            name='hero_logo_light',
            field=models.FileField(blank=True, help_text='SVG可。空欄の場合は表示しません。', upload_to='vi/hero/', validators=[django.core.validators.FileExtensionValidator(['svg', 'png', 'jpg', 'jpeg', 'webp'])], verbose_name='大きなロゴ（ライト用）'),
        ),
        migrations.AlterField(
            model_name='visualidentitypage',
            name='intro_text',
            field=models.TextField(blank=True, help_text='空欄の場合は表示しません。改行はそのまま表示されます。', verbose_name='導入文'),
        ),
    ]
