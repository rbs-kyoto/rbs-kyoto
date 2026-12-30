#!/usr/bin/env python3
"""collectstatic 後の静的ファイルを事前圧縮する（依存なし）。

- CSS/JS/HTML/SVG/JSON の .gz を作る（nginx gzip_static で配れる）
- CSSは安全な範囲で圧縮する（コメント除去・空白圧縮）。
  文字列や url() の中身は壊さないよう保守的に行う。
- JSの圧縮は依存なしでは事故りやすいため行わない。
  やるなら rjsmin（要依存追加: pip install rjsmin）か、
  gzip事前圧縮だけで十分効く（実測はREADME参照）。

使い方（本番EC2、collectstaticの後）:
    .venv315/bin/python precompress.py staticfiles/
切り戻し: 生成された .gz と .min.css を消すだけ。元ファイルは触らない。
"""
import gzip
import os
import re
import sys

TEXT_EXTS = {".css", ".js", ".html", ".svg", ".json", ".txt", ".xml"}


def minify_css(css):
    # コメント除去（/*! で始まるライセンス表記は残す）
    css = re.sub(r"/\*(?!!).*?\*/", "", css, flags=re.S)
    # 空白圧縮（文字列リテラル内は触らない簡易版: 引用符で分割）
    parts = re.split(r'("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')', css)
    out = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            out.append(part)
            continue
        part = re.sub(r"\s+", " ", part)
        part = re.sub(r"\s*([{}:;,>~+])\s*", r"\1", part)
        part = part.replace(";}", "}")
        out.append(part)
    return "".join(out).strip()


def precompress(root):
    total_before = total_after = 0
    count = 0
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            ext = os.path.splitext(name)[1].lower()
            if ext not in TEXT_EXTS:
                continue
            path = os.path.join(dirpath, name)
            with open(path, "rb") as fh:
                data = fh.read()
            if ext == ".css" and not name.endswith(".min.css"):
                try:
                    minified = minify_css(data.decode("utf-8")).encode()
                    if len(minified) < len(data):
                        with open(path[:-4] + ".min.css", "wb") as fh:
                            fh.write(minified)
                except Exception:
                    pass
            gz = gzip.compress(data, compresslevel=9, mtime=0)
            if len(gz) < len(data):
                with open(path + ".gz", "wb") as fh:
                    fh.write(gz)
                total_before += len(data)
                total_after += len(gz)
                count += 1
    print(f"{count} files: {total_before} -> {total_after} bytes "
          f"({(total_after / total_before * 100 if total_before else 0):.0f}%)")


if __name__ == "__main__":
    precompress(sys.argv[1] if len(sys.argv) > 1 else "staticfiles")
