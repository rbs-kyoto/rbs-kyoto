from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('video_archive', '0003_video_has_subtitles_video_subtitle_language_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='video',
            name='thumbnail',
            field=models.ImageField(blank=True, upload_to='videos/thumbnails/', verbose_name='サムネイル画像'),
        ),
    ]
