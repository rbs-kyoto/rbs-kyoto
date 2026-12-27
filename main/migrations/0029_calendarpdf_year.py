from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("main", "0028_calendarpdf_main_calendarpdf_month_in_range"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="calendarpdf",
            name="main_calendarpdf_unique_year_month",
        ),
        migrations.RenameField(
            model_name="calendarpdf",
            old_name="academic_year",
            new_name="year",
        ),
        migrations.AlterField(
            model_name="calendarpdf",
            name="year",
            field=models.PositiveIntegerField(
                help_text="西暦を入力します。",
                verbose_name="年",
            ),
        ),
        migrations.AlterModelOptions(
            name="calendarpdf",
            options={
                "ordering": ["-year", "month"],
                "verbose_name": "カレンダーPDF",
                "verbose_name_plural": "カレンダーPDF",
            },
        ),
        migrations.AddConstraint(
            model_name="calendarpdf",
            constraint=models.UniqueConstraint(
                fields=("year", "month"),
                name="main_calendarpdf_unique_year_month",
            ),
        ),
    ]
