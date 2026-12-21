from django.db import migrations, models


def clear_latex_content_cache(apps, schema_editor):
    """LaTeXソースをコピーしていた Markdown キャッシュを消す。

    以前は検索用に latex_source を content へも入れていたため、
    本文欄にソースがそのまま出ていた。content は Markdown モード
    専用に戻す。検索は content_text / latex_source で効く。
    """
    Document = apps.get_model("documents", "Document")
    for document in Document.objects.filter(kind="latex"):
        if document.content == document.latex_source:
            document.content = ""
            document.save(update_fields=["content"])


class Migration(migrations.Migration):

    dependencies = [
        ("documents", "0006_shared_assets"),
    ]

    operations = [
        migrations.AddField(
            model_name="document",
            name="plain_text",
            field=models.TextField(
                blank=True, verbose_name="プレーンテキスト本文"
            ),
        ),
        migrations.AlterField(
            model_name="document",
            name="kind",
            field=models.CharField(
                choices=[
                    ("text", "プレーンテキスト"),
                    ("normal", "Markdown"),
                    ("latex", "LuaLaTeX"),
                ],
                default="normal",
                max_length=10,
                verbose_name="種類",
            ),
        ),
        migrations.RunPython(
            clear_latex_content_cache, migrations.RunPython.noop
        ),
    ]
