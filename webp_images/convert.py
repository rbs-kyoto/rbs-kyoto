"""画像をWebPへ変換する共通ユーティリティ。

方針:
- SVG / GIF / すでにWebP（上限以内のもの）は変換しない（Noneを返す）。
- JPEG / PNG / BMP / TIFF などPillowで読めるラスター画像をWebP化する。
- 長辺が上限を超えるものは縮小する。EXIFの向きは反映し、メタデータは落とす。
- 変換結果が元より大きい場合はNoneを返し、元のまま保存させる。
- 失敗時は例外を投げずNoneを返す（アップロード自体を失敗させない）。
"""
import io
import logging
import os

from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

DEFAULT_QUALITY = 82
DEFAULT_MAX_LONG_EDGE = 1920

# 変換対象のPillowフォーマット名
CONVERTIBLE_FORMATS = {"JPEG", "PNG", "BMP", "TIFF", "PPM", "TGA"}
# 拡張子で先に弾くもの（中身を開かずに済む）
SKIP_EXTENSIONS = {".svg", ".gif"}
# これを超える画素数はメモリ保護のため変換しない（t3.micro対策）
MAX_PIXELS = 50_000_000  # 50MP


def _has_alpha(image):
    if image.mode in ("RGBA", "LA"):
        return True
    if image.mode == "P" and "transparency" in image.info:
        return True
    return False


def convert_to_webp(fileobj, name="", quality=DEFAULT_QUALITY,
                    max_long_edge=DEFAULT_MAX_LONG_EDGE):
    """fileobj（バイナリ読み取り可能）をWebP化する。

    戻り値: (BytesIO, 新しいファイル名) または None（変換しない／失敗）。
    fileobjの読み取り位置は元に戻す。
    """
    ext = os.path.splitext(name or "")[1].lower()
    if ext in SKIP_EXTENSIONS:
        return None

    try:
        pos = fileobj.tell()
    except Exception:
        pos = None
    try:
        data = fileobj.read()
    except Exception:
        logger.exception("webp: 画像の読み取りに失敗")
        return None
    finally:
        if pos is not None:
            try:
                fileobj.seek(pos)
            except Exception:
                pass
    if not data:
        return None

    try:
        with Image.open(io.BytesIO(data)) as image:
            fmt = (image.format or "").upper()
            if fmt == "GIF" or getattr(image, "is_animated", False):
                return None
            if fmt == "WEBP":
                # すでにWebP。長辺が上限以内ならそのまま。
                if max(image.size) <= max_long_edge:
                    return None
            elif fmt not in CONVERTIBLE_FORMATS:
                return None
            if image.width * image.height > MAX_PIXELS:
                logger.warning("webp: 画素数が大きすぎるため変換しない %s", name)
                return None

            image = ImageOps.exif_transpose(image)
            icc = image.info.get("icc_profile")

            if max(image.size) > max_long_edge:
                image.thumbnail((max_long_edge, max_long_edge),
                                Image.LANCZOS)

            if _has_alpha(image):
                image = image.convert("RGBA")
            elif image.mode != "RGB":
                image = image.convert("RGB")

            out = io.BytesIO()
            save_kwargs = {
                "format": "WEBP",
                "quality": quality,
                "method": 4,  # 6は遅い。4が速度と容量のバランス
            }
            if image.mode == "RGBA":
                save_kwargs["alpha_quality"] = 90
            if icc:
                save_kwargs["icc_profile"] = icc
            image.save(out, **save_kwargs)
    except Exception:
        logger.exception("webp: 変換に失敗したため元のまま保存する %s", name)
        return None

    # 元より大きくなるなら変換しない（小さいPNGアイコン等）
    if out.tell() >= len(data):
        return None
    out.seek(0)
    base = os.path.splitext(os.path.basename(name or "image"))[0] or "image"
    return out, base + ".webp"
