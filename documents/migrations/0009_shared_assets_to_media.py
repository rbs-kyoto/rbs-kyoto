import shutil
from pathlib import Path

from django.conf import settings
from django.db import migrations, models

import documents.models


def _move_shared_asset_files(apps, schema_editor, *, to_media):
    """共通素材の実ファイルを private_media と media の間で移す。

    DBのファイル名（documents/shared_assets/...）は変えない。
    実ファイルが無いレコードはそのまま残す（コンパイル時は警告で
    飛ばす）。移行先に既に同名ファイルがあれば上書きしない。
    """
    SharedAsset = apps.get_model("documents", "SharedAsset")
    private_root = Path(settings.BASE_DIR) / "private_media"
    media_root = Path(settings.MEDIA_ROOT)
    source_root, dest_root = (
        (private_root, media_root) if to_media else (media_root, private_root)
    )
    for asset in SharedAsset.objects.all():
        if not asset.file:
            continue
        source = source_root / asset.file.name
        destination = dest_root / asset.file.name
        if not source.is_file() or destination.exists():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))


def move_to_media(apps, schema_editor):
    _move_shared_asset_files(apps, schema_editor, to_media=True)


def move_to_private_media(apps, schema_editor):
    _move_shared_asset_files(apps, schema_editor, to_media=False)


class Migration(migrations.Migration):
    dependencies = [
        ("documents", "0008_compile_jobs"),
    ]

    operations = [
        # 共通素材は media/documents/shared_assets/ に保存する
        # （既定ストレージ）。文書添付・本文画像・コンパイル済みPDFは
        # 文書の共有範囲で見える範囲を決めるため private_media のまま。
        migrations.AlterField(
            model_name="sharedasset",
            name="file",
            field=models.FileField(
                upload_to=documents.models.shared_asset_path,
                verbose_name="ファイル",
            ),
        ),
        migrations.RunPython(move_to_media, move_to_private_media),
    ]
