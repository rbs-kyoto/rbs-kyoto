from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0035_festival_event_dates"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="festivalwork",
            options={
                "ordering": ["order", "pk"],
                "verbose_name": "文化祭の番組",
                "verbose_name_plural": "文化祭の番組",
            },
        ),
        migrations.AddField(
            model_name="festivaltimetableitem",
            name="program",
            field=models.ForeignKey(
                blank=True,
                help_text="番組を選ぶと、その番組の個別ページへリンクします。",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="timetable_items",
                to="main.festivalwork",
                verbose_name="番組",
            ),
        ),
        migrations.AlterField(
            model_name="festivaltimetableitem",
            name="title",
            field=models.CharField(
                blank=True,
                help_text="番組以外の内容や、表示名を変えたい場合に入力します。番組を選ばない場合は必須です。入力した場合はこちらを表示します。",
                max_length=100,
                verbose_name="その他",
            ),
        ),
        migrations.AlterField(
            model_name="festivalwork",
            name="title",
            field=models.CharField(max_length=100, verbose_name="番組タイトル"),
        ),
    ]
