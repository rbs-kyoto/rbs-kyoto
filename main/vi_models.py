"""VI（ビジュアルアイデンティティ）ページのDB管理用モデル。

/vi/ ページの導入文・ロゴ・ガイドラインPDF・ロゴタイプ・使用規定・
申請フォームURLを Django admin から差し替えられるようにするためのモデル。
DBに登録されていない項目は表示しない（フォールバックなし）。
"""

import re
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, RegexValidator, URLValidator
from django.db import models

LOGO_EXTENSIONS = ["svg", "png", "jpg", "jpeg", "webp"]

# ダウンロードファイル名に使えない文字（パス区切り等）
DOWNLOAD_NAME_VALIDATOR = RegexValidator(
    r'^[^/\\<>:"|?*\x00-\x1f]*$',
    "ファイル名に使えない文字（/ \\ < > : \" | ? *）は入れられません。",
)

_KNOWN_EXTENSIONS = {"svg", "png", "jpg", "jpeg", "webp", "pdf"}

_ABSOLUTE_URL_VALIDATOR = URLValidator(schemes=["http", "https"])
_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*):")


def validate_application_url(value):
    """申請フォームURLの検証。絶対URL（http/https）と相対URLを許可する。

    相対URLは /apply/ のようなサイト内パス（apply/ や ../apply/ も可）。
    javascript: 等のスキーム、空白入り、プロトコル相対（//example.com）は弾く。
    """
    if not value:
        return
    if any(char.isspace() or ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise ValidationError("URLに空白は入れられません。")
    if "\\" in value:
        raise ValidationError("URLにバックスラッシュは入れられません。")
    if value.startswith("//"):
        raise ValidationError(
            "プロトコル相対URL（//example.com）は使えません。"
            "https:// から書くか、/apply/ のような相対パスにしてください。"
        )
    scheme_match = _SCHEME_RE.match(value)
    if scheme_match:
        if scheme_match.group(1).lower() not in ("http", "https"):
            raise ValidationError(
                "http://・https:// の絶対URLか、/apply/ のような相対URLにしてください。"
            )
        _ABSOLUTE_URL_VALIDATOR(value)


def normalize_download_base(value):
    """指定名を「拡張子なし・-light/-darkなし」の基底名に正規化する。

    例: "Logotype_a-light.svg" -> "Logotype_a"。パス区切りや
    使えない文字が混ざっていても、保存名として安全な形に落とす
    （admin入力はバリデータで弾く）。
    """
    if not value:
        return ""
    name = str(value).strip().replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "", name)
    while True:
        lower = name.lower()
        stripped = False
        for suffix in ("-light", "-dark"):
            if lower.endswith(suffix) and len(name) > len(suffix):
                name = name[: -len(suffix)]
                stripped = True
                break
        if stripped:
            continue
        stem, dot, ext = name.rpartition(".")
        if dot and stem and ext.lower() in _KNOWN_EXTENSIONS:
            name = stem
            continue
        break
    return name.strip(" .")


def download_filename(base, file_name, variant=None, default="logo"):
    """ダウンロード時の保存名。-light/-dark と拡張子を自動で付ける。"""
    stem = normalize_download_base(base) or default
    ext = Path(file_name).suffix.lower() if file_name else ""
    if variant:
        return f"{stem}-{variant}{ext}"
    return f"{stem}{ext}"


def _download_name_field(help_text):
    return models.CharField(
        "ダウンロードファイル名（拡張子なし）",
        max_length=100,
        blank=True,
        validators=[DOWNLOAD_NAME_VALIDATOR],
        help_text=help_text,
    )


class VisualIdentityPage(models.Model):
    """VIページ本体（1件だけ使うシングルトン）。"""

    intro_text = models.TextField(
        "導入文",
        blank=True,
        help_text="空欄の場合は表示しません。改行はそのまま表示されます。",
    )
    hero_logo_light = models.FileField(
        "大きなロゴ（ライト用）",
        upload_to="vi/hero/",
        blank=True,
        validators=[FileExtensionValidator(LOGO_EXTENSIONS)],
        help_text="SVG可。空欄の場合は表示しません。",
    )
    hero_logo_dark = models.FileField(
        "大きなロゴ（ダーク用）",
        upload_to="vi/hero/",
        blank=True,
        validators=[FileExtensionValidator(LOGO_EXTENSIONS)],
        help_text="空欄の場合はライト用を使います。ライト用が空欄でこちらだけ登録した場合は、こちらを両モードで使います。",
    )
    hero_download_name = _download_name_field(
        "例: Logotype_main。-light/-darkと拡張子は自動で付きます。空欄は logo。"
    )
    guideline_pdf = models.FileField(
        "ガイドラインPDF",
        upload_to="vi/guidelines/",
        blank=True,
        validators=[FileExtensionValidator(["pdf"])],
        help_text="登録すると「PDFをダウンロード」がこのファイルに繋がります。未登録時は表示しません。",
    )
    guideline_download_name = _download_name_field(
        "例: rbs-vi-guideline。拡張子は自動で付きます。空欄は guideline。"
    )
    guideline_text = models.TextField(
        "ガイドライン説明文",
        blank=True,
        help_text="空欄の場合は表示しません。",
    )
    application_url = models.CharField(
        "申請フォームURL",
        max_length=500,
        blank=True,
        validators=[validate_application_url],
        help_text="https://… の絶対URLでも、/apply/ のような相対URLでも可。未設定時は表示しません。",
    )
    application_text = models.TextField(
        "使用申請説明文",
        blank=True,
        help_text="空欄の場合は表示しません。",
    )
    updated_at = models.DateTimeField("更新日時", auto_now=True)

    class Meta:
        verbose_name = "VIページ"
        verbose_name_plural = "VIページ"

    def __str__(self):
        return "ビジュアルアイデンティティ"

    def clean(self):
        super().clean()
        self.application_url = (self.application_url or "").strip()
        for field in (
            "hero_download_name",
            "guideline_download_name",
        ):
            setattr(self, field, normalize_download_base(getattr(self, field)))

    def save(self, *args, **kwargs):
        # シングルトン: 常に pk=1 の1件だけにする
        self.pk = 1
        super().save(*args, **kwargs)


class VisualIdentityLogotype(models.Model):
    """ロゴタイプ（A/B/C…）。増減・並び替え可。"""

    name = models.CharField("名前", max_length=100, help_text="例: ロゴタイプ A")
    note = models.CharField(
        "キャプション", max_length=200, blank=True, help_text="例: 基本形"
    )
    download_name = _download_name_field(
        "例: Logotype_a。-light/-darkと拡張子は自動で付きます。空欄は表示順の番号。"
    )
    image_light = models.FileField(
        "画像（ライト用）",
        upload_to="vi/logotypes/",
        validators=[FileExtensionValidator(LOGO_EXTENSIONS)],
        help_text="SVG可。",
    )
    image_dark = models.FileField(
        "画像（ダーク用）",
        upload_to="vi/logotypes/",
        blank=True,
        validators=[FileExtensionValidator(LOGO_EXTENSIONS)],
        help_text="空欄の場合はライト用を使います。",
    )
    order = models.PositiveIntegerField("表示順", default=0)
    is_visible = models.BooleanField("表示する", default=True)

    def clean(self):
        super().clean()
        self.download_name = normalize_download_base(self.download_name)

    class Meta:
        verbose_name = "VIロゴタイプ"
        verbose_name_plural = "VIロゴタイプ"
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class VisualIdentityRule(models.Model):
    """使用規定の項目。増減・並び替え可。"""

    text = models.TextField("規定文")
    order = models.PositiveIntegerField("表示順", default=0)
    is_visible = models.BooleanField("表示する", default=True)

    class Meta:
        verbose_name = "VI使用規定"
        verbose_name_plural = "VI使用規定"
        ordering = ["order", "id"]

    def __str__(self):
        return self.text[:40]
