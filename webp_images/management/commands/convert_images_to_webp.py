"""既存画像を一括でWebP化する管理コマンド。

対象は settings.WEBP_IMAGE_FIELDS で指定する:
    WEBP_IMAGE_FIELDS = [
        # (モデル, フィールド名) または (モデル, フィールド名, オプション辞書)
        ("main.FestivalYear", "hero_image"),
        ("main.FestivalWork", "thumbnail", {"max_long_edge": 1280}),
    ]

例:
    python manage.py convert_images_to_webp --dry-run
    python manage.py convert_images_to_webp --limit 20 --sleep 0.5
    python manage.py convert_images_to_webp --delete-original

- SVG / GIF / すでにWebP（上限以内）はスキップする。
- DBのパスはQuerySet.updateで直接書き換える（シグナル・saveを経由しない）。
- 元ファイルは既定で残す。--delete-original で変換成功後に消す。
"""
import gc
import os
import time

from django.apps import apps
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from webp_images.convert import (
    DEFAULT_MAX_LONG_EDGE,
    DEFAULT_QUALITY,
    convert_to_webp,
)


class Command(BaseCommand):
    help = "既存の画像フィールドを一括でWebPへ変換する"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="変換せず、対象と容量だけ表示する")
        parser.add_argument("--delete-original", action="store_true",
                            help="変換成功後に元ファイルを削除する")
        parser.add_argument("--limit", type=int, default=0,
                            help="1回の実行で変換する上限件数（0=無制限）")
        parser.add_argument("--sleep", type=float, default=0,
                            help="1件ごとの待ち時間（秒）。本番の負荷対策")
        parser.add_argument("--quality", type=int, default=None,
                            help="WebP品質（既定82、フィールド別指定が優先）")
        parser.add_argument("--max-long-edge", type=int, default=None,
                            help="長辺上限px（既定1920、フィールド別指定が優先）")

    def handle(self, *args, **options):
        targets = getattr(settings, "WEBP_IMAGE_FIELDS", None)
        if not targets:
            raise CommandError(
                "settings.WEBP_IMAGE_FIELDS が未設定です。READMEを参照してください。")

        converted = skipped = failed = 0
        saved_bytes = 0

        for entry in targets:
            label, field_name = entry[0], entry[1]
            opts = entry[2] if len(entry) > 2 else {}
            quality = opts.get("webp_quality",
                               options["quality"] or DEFAULT_QUALITY)
            max_edge = opts.get("max_long_edge",
                                options["max_long_edge"] or DEFAULT_MAX_LONG_EDGE)
            model = apps.get_model(label)
            field = model._meta.get_field(field_name)
            storage = field.storage

            qs = model.objects.exclude(**{field_name: ""}).exclude(
                **{field_name + "__isnull": True})
            for obj in qs.iterator():
                if options["limit"] and converted >= options["limit"]:
                    self.stdout.write("上限件数に達したため終了")
                    return self._summary(converted, skipped, failed,
                                         saved_bytes, options)
                old_name = getattr(obj, field_name).name
                if not old_name:
                    continue
                if os.path.splitext(old_name)[1].lower() in (".svg", ".gif",
                                                             ".webp"):
                    # webpでも上限超えは変換対象になるため、拡張子だけでは
                    # 弾かずconvert側に任せる。svg/gifはここで確定スキップ。
                    if os.path.splitext(old_name)[1].lower() != ".webp":
                        skipped += 1
                        continue
                try:
                    if not storage.exists(old_name):
                        self.stderr.write(f"ファイルなし: {old_name}")
                        failed += 1
                        continue
                    old_size = storage.size(old_name)
                    with storage.open(old_name, "rb") as f:
                        result = convert_to_webp(f, name=old_name,
                                                 quality=quality,
                                                 max_long_edge=max_edge)
                except Exception as exc:  # 1件の失敗で全体を止めない
                    self.stderr.write(f"失敗: {old_name} ({exc})")
                    failed += 1
                    continue

                if result is None:
                    skipped += 1
                    continue
                buf, _ = result
                new_size = buf.getbuffer().nbytes
                new_name = os.path.splitext(old_name)[0] + ".webp"

                if options["dry-run"]:
                    self.stdout.write(
                        f"[dry-run] {old_name} {old_size:,} -> {new_size:,} bytes")
                else:
                    # 同名が既にあればstorageが別名を付ける
                    saved_name = storage.save(new_name,
                                              ContentFile(buf.read()))
                    model.objects.filter(pk=obj.pk).update(
                        **{field_name: saved_name})
                    if options["delete_original"] and saved_name != old_name:
                        storage.delete(old_name)
                    self.stdout.write(
                        f"{old_name} -> {saved_name} "
                        f"{old_size:,} -> {new_size:,} bytes")
                converted += 1
                saved_bytes += old_size - new_size
                del buf
                gc.collect()
                if options["sleep"]:
                    time.sleep(options["sleep"])

        self._summary(converted, skipped, failed, saved_bytes, options)

    def _summary(self, converted, skipped, failed, saved_bytes, options):
        prefix = "[dry-run] " if options["dry-run"] else ""
        self.stdout.write(self.style.SUCCESS(
            f"{prefix}変換 {converted}件 / スキップ {skipped}件 / "
            f"失敗 {failed}件 / 削減 {saved_bytes:,} bytes"))
