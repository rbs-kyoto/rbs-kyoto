"""アップロード時に自動でWebP化する画像フィールド。

使い方（モデル側の変更はこれだけ）:
    from webp_images.fields import WebPFileField, WebPImageField
    hero_image = WebPImageField(upload_to="festival/hero/")
    thumbnail = WebPImageField(upload_to="festival/works/",
                               max_long_edge=1280)
    theme_image = WebPImageField(upload_to="festival/theme/",
                                 webp_quality=90)
    # SVGも登録できる場所（Pickup等）はFileField版を使う。
    # SVG・GIFはそのまま、PNG/JPEG等のラスターだけWebP化される。
    image = WebPFileField("画像", upload_to="pickup/")

DBのスキーマは通常のImageField / FileFieldと同じ（varchar）。
makemigrationsではAlterFieldが生成されるが、テーブル変更は実質ない。
"""
from django.core.files.base import ContentFile
from django.db import models

from .convert import DEFAULT_MAX_LONG_EDGE, DEFAULT_QUALITY, convert_to_webp


class WebPConversionMixin:
    """pre_saveで新規アップロード分だけWebP化する共通ロジック。"""

    def __init__(self, *args, webp_quality=DEFAULT_QUALITY,
                 max_long_edge=DEFAULT_MAX_LONG_EDGE, **kwargs):
        self.webp_quality = webp_quality
        self.max_long_edge = max_long_edge
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        if self.webp_quality != DEFAULT_QUALITY:
            kwargs["webp_quality"] = self.webp_quality
        if self.max_long_edge != DEFAULT_MAX_LONG_EDGE:
            kwargs["max_long_edge"] = self.max_long_edge
        return name, path, args, kwargs

    def pre_save(self, model_instance, add):
        file = getattr(model_instance, self.attname)
        # 新しくアップロードされたファイルだけ変換する（既存ファイルは触らない）
        if file and not getattr(file, "_committed", True):
            result = convert_to_webp(
                file.file,
                name=file.name or "",
                quality=self.webp_quality,
                max_long_edge=self.max_long_edge,
            )
            if result is not None:
                buf, new_name = result
                # upload_toのサブフォルダはFileField側が付けるので名前だけ差し替える
                file.save(new_name, ContentFile(buf.read()), save=False)
        return super().pre_save(model_instance, add)


class WebPImageField(WebPConversionMixin, models.ImageField):
    pass


class WebPFileField(WebPConversionMixin, models.FileField):
    """SVG登録可の場所用。ラスター画像だけWebP化し、SVGはそのまま保存する。"""

    pass
