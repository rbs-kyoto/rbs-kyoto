# VIダウンロードファイル名指定 (2026-12-22)

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0021_vi_no_fallback_help_text'),
    ]

    operations = [
        migrations.AddField(
            model_name='visualidentitylogotype',
            name='download_name',
            field=models.CharField(blank=True, help_text='例: Logotype_a。-light/-darkと拡張子は自動で付きます。空欄は表示順の番号。', max_length=100, validators=[django.core.validators.RegexValidator('^[^/\\\\<>:"|?*\\x00-\\x1f]*$', 'ファイル名に使えない文字（/ \\ < > : " | ? *）は入れられません。')], verbose_name='ダウンロードファイル名（拡張子なし）'),
        ),
        migrations.AddField(
            model_name='visualidentitypage',
            name='footer_download_name',
            field=models.CharField(blank=True, help_text='例: Logotype_footer。-light/-darkと拡張子は自動で付きます。空欄は logo。', max_length=100, validators=[django.core.validators.RegexValidator('^[^/\\\\<>:"|?*\\x00-\\x1f]*$', 'ファイル名に使えない文字（/ \\ < > : " | ? *）は入れられません。')], verbose_name='ダウンロードファイル名（拡張子なし）'),
        ),
        migrations.AddField(
            model_name='visualidentitypage',
            name='guideline_download_name',
            field=models.CharField(blank=True, help_text='例: rbs-vi-guideline。拡張子は自動で付きます。空欄は guideline。', max_length=100, validators=[django.core.validators.RegexValidator('^[^/\\\\<>:"|?*\\x00-\\x1f]*$', 'ファイル名に使えない文字（/ \\ < > : " | ? *）は入れられません。')], verbose_name='ダウンロードファイル名（拡張子なし）'),
        ),
        migrations.AddField(
            model_name='visualidentitypage',
            name='hero_download_name',
            field=models.CharField(blank=True, help_text='例: Logotype_main。-light/-darkと拡張子は自動で付きます。空欄は logo。', max_length=100, validators=[django.core.validators.RegexValidator('^[^/\\\\<>:"|?*\\x00-\\x1f]*$', 'ファイル名に使えない文字（/ \\ < > : " | ? *）は入れられません。')], verbose_name='ダウンロードファイル名（拡張子なし）'),
        ),
    ]
