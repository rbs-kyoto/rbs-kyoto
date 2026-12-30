# 文化祭の開催時刻を日ごとに登録できるようにする（2026-12-30）
# 登録された開催時刻分のタイムテーブルを表示する。

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0032_festival_venue_timetable"),
    ]

    operations = [
        migrations.AddField(
            model_name="festivalyear",
            name="day1_end_time",
            field=models.TimeField(blank=True, null=True, verbose_name="1日目の開催終了時刻"),
        ),
        migrations.AddField(
            model_name="festivalyear",
            name="day1_start_time",
            field=models.TimeField(blank=True, help_text="開催時刻を登録すると、その範囲のタイムテーブルを表示します。開始と終了の両方を入力してください。", null=True, verbose_name="1日目の開催開始時刻"),
        ),
        migrations.AddField(
            model_name="festivalyear",
            name="day2_end_time",
            field=models.TimeField(blank=True, null=True, verbose_name="2日目の開催終了時刻"),
        ),
        migrations.AddField(
            model_name="festivalyear",
            name="day2_start_time",
            field=models.TimeField(blank=True, help_text="開催時刻を登録すると、その範囲のタイムテーブルを表示します。開始と終了の両方を入力してください。", null=True, verbose_name="2日目の開催開始時刻"),
        ),
    ]
