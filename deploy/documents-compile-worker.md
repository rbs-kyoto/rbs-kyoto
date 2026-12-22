# Documents LaTeXコンパイルワーカー

コンパイルはWebのリクエスト内では行わず、別ワーカープロセスが
ジョブを1件ずつ実行する。重い文書でもサイト本体を塞がないため。

## 前提

- LuaLaTeX（TeX Live）がサーバーに入っていること（必須）。
- マイグレーション適用済みであること。
- ワーカーはWeb（Django/Daphne）と同じユーザーで動かすこと。
  フォントDBキャッシュ（既定 `private_media/tex-cache`、
  `settings.DOCUMENTS_TEX_CACHE_DIR` で変更可）を共有するため。

## フォントDBの事前生成（導入時に一度だけ）

luaotfload のフォント名データベースは初回生成に数分かかる。
初回コンパイルで生成させるとタイムアウトするため、先に作る。

```bash
cd /srv/rbs-kyoto && .venv/bin/python manage.py documents_compile_worker --warm-only
```

TeX Liveやシステムフォントを更新したときも再実行する。

## 本番（systemd）

```bash
sudo cp deploy/rbs-documents-compile-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rbs-documents-compile-worker
sudo systemctl status rbs-documents-compile-worker
```

unit内の `User` と `WorkingDirectory` / `ExecStart` のパスは
本番に合わせて変更する。`MemoryMax` / `CPUQuota` / `Nice` は
コンパイルがサイト本体を圧迫しないための上限。

## ローカル

```bash
python3.12 manage.py documents_compile_worker
```

1件だけ実行する場合は `--once`。ワーカーが動いていない間、
ジョブは「待機中」のまま残る。
