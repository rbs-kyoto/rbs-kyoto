# 文化祭の展示場所マスタと、タイムテーブルの開始・終了時刻化（2026-12-30）
#
# 既存行が壊れないよう、新規フィールドは一旦 null 可で追加し、
# データ移行（場所2件の登録・既存の自由入力からの割り当て・時刻の解析）を
# 挟んでから必須化する。自由入力の place / time_label は最後に削除する。

import re
from datetime import time

from django.db import migrations, models
import django.db.models.deletion


VENUES = [
    ("視聴覚教室", "本館4F", 1),
    ("ウッドデッキ", "本館1F", 2),
]


def _match_venue(text, venues):
    text = (text or "").strip()
    if not text:
        return None
    for venue in venues:
        display = f"{venue.name}（{venue.location}）" if venue.location else venue.name
        if text in (venue.name, display) or venue.name in text:
            return venue
    return None


def _parse_times(label):
    found = re.findall(r"(\d{1,2}):(\d{2})", label or "")
    times = []
    for hour, minute in found[:2]:
        hour, minute = int(hour), int(minute)
        if hour <= 23 and minute <= 59:
            times.append(time(hour, minute))
    if len(times) == 2 and times[1] > times[0]:
        return times[0], times[1]
    if len(times) == 1:
        start = times[0]
        end_minutes = min(start.hour * 60 + start.minute + 30, 23 * 60 + 59)
        return start, time(end_minutes // 60, end_minutes % 60)
    return time(9, 0), time(9, 30)


def forwards(apps, schema_editor):
    FestivalVenue = apps.get_model("main", "FestivalVenue")
    FestivalWork = apps.get_model("main", "FestivalWork")
    FestivalTimetableItem = apps.get_model("main", "FestivalTimetableItem")

    venues = []
    for name, location, order in VENUES:
        venue, _ = FestivalVenue.objects.get_or_create(
            name=name, location=location, defaults={"order": order}
        )
        venues.append(venue)

    for item in FestivalTimetableItem.objects.all():
        item.venue = _match_venue(item.place, venues) or venues[0]
        item.start_time, item.end_time = _parse_times(item.time_label)
        item.save(update_fields=["venue", "start_time", "end_time"])

    for work in FestivalWork.objects.exclude(place=""):
        venue = _match_venue(work.place, venues)
        if venue is not None:
            work.venue = venue
            work.save(update_fields=["venue"])


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0031_festival_timetable_day"),
    ]

    operations = [
        migrations.CreateModel(
            name="FestivalVenue",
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
                ("name", models.CharField(max_length=100, verbose_name="場所名")),
                (
                    "location",
                    models.CharField(
                        blank=True,
                        help_text="例: 本館4F",
                        max_length=100,
                        verbose_name="建物・階",
                    ),
                ),
                (
                    "order",
                    models.PositiveIntegerField(default=0, verbose_name="表示順"),
                ),
            ],
            options={
                "verbose_name": "文化祭の展示場所",
                "verbose_name_plural": "文化祭の展示場所",
                "ordering": ["order", "pk"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("name", "location"),
                        name="main_festivalvenue_unique_name_location",
                    )
                ],
            },
        ),
        migrations.AddField(
            model_name="festivalwork",
            name="venue",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="works",
                to="main.festivalvenue",
                verbose_name="会場",
            ),
        ),
        migrations.AddField(
            model_name="festivaltimetableitem",
            name="venue",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="timetable_items",
                to="main.festivalvenue",
                verbose_name="場所",
            ),
        ),
        migrations.AddField(
            model_name="festivaltimetableitem",
            name="start_time",
            field=models.TimeField(blank=True, null=True, verbose_name="開始時刻"),
        ),
        migrations.AddField(
            model_name="festivaltimetableitem",
            name="end_time",
            field=models.TimeField(blank=True, null=True, verbose_name="終了時刻"),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="festivaltimetableitem",
            name="venue",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="timetable_items",
                to="main.festivalvenue",
                verbose_name="場所",
            ),
        ),
        migrations.AlterField(
            model_name="festivaltimetableitem",
            name="start_time",
            field=models.TimeField(verbose_name="開始時刻"),
        ),
        migrations.AlterField(
            model_name="festivaltimetableitem",
            name="end_time",
            field=models.TimeField(verbose_name="終了時刻"),
        ),
        migrations.AlterModelOptions(
            name="festivaltimetableitem",
            options={
                "ordering": ["venue__order", "day", "start_time", "order", "pk"],
                "verbose_name": "文化祭タイムテーブル",
                "verbose_name_plural": "文化祭タイムテーブル",
            },
        ),
        migrations.RemoveField(model_name="festivaltimetableitem", name="time_label"),
        migrations.RemoveField(model_name="festivaltimetableitem", name="place"),
        migrations.RemoveField(model_name="festivalwork", name="place"),
    ]
