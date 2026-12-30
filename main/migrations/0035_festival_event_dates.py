from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0034_festival_theme_image"),
    ]

    operations = [
        migrations.AddField(
            model_name="festivalyear",
            name="day1_date",
            field=models.DateField(
                blank=True,
                help_text="開催日を登録すると、終了後に「すでに終了したイベントの情報を表示しています」と表示します。",
                null=True,
                verbose_name="1日目の開催日",
            ),
        ),
        migrations.AddField(
            model_name="festivalyear",
            name="day2_date",
            field=models.DateField(
                blank=True,
                help_text="開催日を登録すると、終了後に「すでに終了したイベントの情報を表示しています」と表示します。",
                null=True,
                verbose_name="2日目の開催日",
            ),
        ),
    ]
