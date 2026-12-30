"""表示サイズ別バリアント（srcset用）の生成。

WebPパッケージ（webp_images.convert）の拡張として、元画像から
複数幅のWebPを「元ファイル名-幅w.webp」として同じフォルダへ作る。
元画像より大きい幅は作らない。失敗時は空リスト（元のsrcだけ使う）。

使い方（アップロード時や一括コマンドから）:
    from responsive_images.variants import make_variants, srcset_for_url
    paths = make_variants("/path/to/media/festival/hero/hero.webp")
    # -> [(".../hero-480w.webp", 480), (".../hero-800w.webp", 800), ...]
"""
import io
import logging
import os

from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

DEFAULT_WIDTHS = (480, 800, 1200, 1920)
QUALITY = 82
MAX_PIXELS = 50_000_000


def variant_path(original_path, width):
    base, _ext = os.path.splitext(original_path)
    return f"{base}-{width}w.webp"


def make_variants(original_path, widths=DEFAULT_WIDTHS, quality=QUALITY):
    """元画像から幅別WebPを作り [(パス, 幅), ...] を返す。"""
    if os.path.splitext(original_path)[1].lower() in (".svg", ".gif"):
        return []
    try:
        with Image.open(original_path) as image:
            if getattr(image, "is_animated", False):
                return []
            if image.width * image.height > MAX_PIXELS:
                return []
            image = ImageOps.exif_transpose(image)
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert(
                    "RGBA" if "transparency" in image.info else "RGB"
                )
            made = []
            for width in sorted(set(widths)):
                if width >= image.width:
                    continue  # 拡大はしない
                out_path = variant_path(original_path, width)
                height = round(image.height * width / image.width)
                resized = image.resize((width, height), Image.LANCZOS)
                buf = io.BytesIO()
                resized.save(buf, format="WEBP", quality=quality, method=4)
                with open(out_path, "wb") as fh:
                    fh.write(buf.getvalue())
                made.append((out_path, width))
            return made
    except Exception:
        logger.exception("variants: 生成に失敗 %s", original_path)
        return []


def srcset_for_url(url, widths=DEFAULT_WIDTHS, original_width=None):
    """URLからsrcset文字列を組み立てる（存在確認はしない軽量版）。

    バリアントが実在する前提。生成していない画像に使うと404になるため、
    make_variants 済みのフィールドにだけ使うこと。
    """
    if not url or url.lower().endswith((".svg", ".gif")):
        return ""
    base, _ext = os.path.splitext(url)
    parts = []
    for width in sorted(set(widths)):
        if original_width and width >= original_width:
            continue
        parts.append(f"{base}-{width}w.webp {width}w")
    if original_width:
        parts.append(f"{url} {original_width}w")
    return ", ".join(parts)
