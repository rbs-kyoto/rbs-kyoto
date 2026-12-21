# フッターロゴDB管理化 (2026-12-22)

import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0019_visual_identity_db'),
    ]

    operations = [
        migrations.AddField(
            model_name='visualidentitypage',
            name='footer_logo_dark',
            field=models.FileField(blank=True, help_text='空欄の場合はライト用（未設定時は既存素材）を使います。', upload_to='vi/footer/', validators=[django.core.validators.FileExtensionValidator(['svg', 'png', 'jpg', 'jpeg', 'webp'])], verbose_name='フッターロゴ（ダーク用）'),
        ),
        migrations.AddField(
            model_name='visualidentitypage',
            name='footer_logo_light',
            field=models.FileField(blank=True, help_text='SVG可。全ページのフッターに表示されます。空欄の場合は既存の横組みロゴ素材を表示します。', upload_to='vi/footer/', validators=[django.core.validators.FileExtensionValidator(['svg', 'png', 'jpg', 'jpeg', 'webp'])], verbose_name='フッターロゴ（ライト用）'),
        ),
    ]
