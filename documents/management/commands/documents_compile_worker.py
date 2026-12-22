"""LaTeXコンパイルジョブを実行するワーカー。

使い方:
    python manage.py documents_compile_worker            # 常駐ループ
    python manage.py documents_compile_worker --once     # 1件だけ実行
    python manage.py documents_compile_worker --warm-only
        # luaotfload のフォントDBを事前生成して終了（導入時に一度だけ）
    python manage.py documents_compile_worker --warm-font-cache
        # フォントDBを事前生成してから常駐ループへ入る

同時実行は1件まで。ファイルロックでワーカーの二重起動も防ぐ。
"""

import fcntl
import os
import time

from django.core.management.base import BaseCommand

from documents.jobs import run_next_job
from documents.tex import tex_cache_dir, warm_font_cache


class Command(BaseCommand):
    help = "DocumentsのLaTeXコンパイルジョブを実行する"

    def add_arguments(self, parser):
        parser.add_argument(
            "--once", action="store_true", help="ジョブを1件だけ実行して終了する"
        )
        parser.add_argument(
            "--interval",
            type=float,
            default=2.0,
            help="ジョブが無いときの待ち時間（秒）",
        )
        parser.add_argument(
            "--warm-font-cache",
            action="store_true",
            help="開始前にluaotfloadのフォントDBを事前生成する",
        )
        parser.add_argument(
            "--warm-only",
            action="store_true",
            help="フォントDBの事前生成だけして終了する",
        )

    def handle(self, *args, **options):
        if options["warm_font_cache"] or options["warm_only"]:
            self.stdout.write("フォントDBを生成しています…")
            ok, log = warm_font_cache()
            if log:
                self.stdout.write(log)
            if not ok:
                self.stderr.write("フォントDBの生成に失敗しました。")
                if options["warm_only"]:
                    return
            else:
                self.stdout.write("フォントDBの生成が終わりました。")
            if options["warm_only"]:
                return

        lock_path = os.path.join(tex_cache_dir(), "worker.lock")
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        lock_file = open(lock_path, "w")
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.stderr.write("別のワーカーが実行中です。終了します。")
            return

        try:
            while True:
                job = run_next_job()
                if job is not None:
                    self.stdout.write(
                        f"job {job.pk} document {job.document_id}: {job.status}"
                    )
                if options["once"]:
                    return
                if job is None:
                    time.sleep(max(options["interval"], 0.2))
        except KeyboardInterrupt:
            self.stdout.write("終了します。")
        finally:
            lock_file.close()
