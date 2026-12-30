from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0033_festival_event_hours"),
    ]

    operations = [
        migrations.AddField(
            model_name="festivalyear",
            name="theme_image",
            field=models.ImageField(
                blank=True,
                help_text="透過画像を登録すると、テーマの文字の代わりに画像を表示します。",
                upload_to="festival/theme/",
                verbose_name="展示テーマ画像",
            ),
        ),
        migrations.AddField(
            model_name="festivalyear",
            name="theme_image_alt",
            field=models.CharField(
                blank=True, max_length=200, verbose_name="展示テーマ画像の代替テキスト"
            ),
        ),
    ]
