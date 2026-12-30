# 文化祭タイムテーブルを1日目・2日目に分ける（2026-12-30）

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0030_festival'),
    ]

    operations = [
        migrations.AddField(
            model_name='festivalyear',
            name='day1_label',
            field=models.CharField(blank=True, help_text='例: 11月14日（土）。空欄の場合は「1日目」だけを表示します。', max_length=50, verbose_name='1日目の日付ラベル'),
        ),
        migrations.AddField(
            model_name='festivalyear',
            name='day2_label',
            field=models.CharField(blank=True, help_text='例: 11月15日（日）。空欄の場合は「2日目」だけを表示します。', max_length=50, verbose_name='2日目の日付ラベル'),
        ),
        migrations.AddField(
            model_name='festivaltimetableitem',
            name='day',
            field=models.PositiveSmallIntegerField(choices=[(1, '1日目'), (2, '2日目')], default=1, verbose_name='日'),
        ),
        migrations.AlterModelOptions(
            name='festivaltimetableitem',
            options={'ordering': ['day', 'order', 'pk'], 'verbose_name': '文化祭タイムテーブル', 'verbose_name_plural': '文化祭タイムテーブル'},
        ),
    ]
