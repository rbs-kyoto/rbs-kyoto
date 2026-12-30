from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0036_festival_program_timetable"),
        ("video_archive", "0004_alter_video_thumbnail"),
    ]

    operations = [
        migrations.AddField(
            model_name="festivalwork",
            name="videos",
            field=models.ManyToManyField(
                blank=True,
                help_text=(
                    "Video Archiveの動画を複数選べます。"
                    "番組個別ページの動画の選択肢は、ログインした放送部員にだけ表示されます。"
                ),
                related_name="festival_works",
                to="video_archive.video",
                verbose_name="動画",
            ),
        ),
    ]
