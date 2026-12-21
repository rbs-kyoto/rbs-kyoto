# 申請フォームURLを相対URLでも登録できるようにする (2026-12-22)
#
# URLField（絶対URLのみ）から CharField＋独自バリデータへ変更。
# https://… の絶対URLと /apply/ のような相対URLを許可し、
# javascript: 等のスキーム・空白入り・プロトコル相対は弾く。

from django.db import migrations, models

import main.vi_models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0024_logo_defaults"),
    ]

    operations = [
        migrations.AlterField(
            model_name="visualidentitypage",
            name="application_url",
            field=models.CharField(
                blank=True,
                help_text="https://… の絶対URLでも、/apply/ のような相対URLでも可。未設定時は表示しません。",
                max_length=500,
                validators=[main.vi_models.validate_application_url],
                verbose_name="申請フォームURL",
            ),
        ),
    ]
