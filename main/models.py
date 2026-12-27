from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django_ckeditor_5.fields import CKEditor5Field
from django.utils.html import strip_tags

from accounts.audience import Audience

from .sanitizers import sanitize_richtext


class Pickup(models.Model):
    title = models.CharField("タイトル", max_length=100)
    caption = models.CharField("キャッチコピー", max_length=100, blank=True)
    image = models.FileField("画像", upload_to="pickup/")
    url = models.CharField("リンク先", max_length=200, blank=True)
    order = models.PositiveIntegerField("表示順", default=0)
    is_active = models.BooleanField("公開", default=True)

    class Meta:
        ordering = ["order"]
        verbose_name = "Pickup"
        verbose_name_plural = "Pickup"

    def __str__(self):
        return self.title


class Category(models.Model):
    name = models.CharField("カテゴリ名", max_length=50, unique=True)
    order = models.PositiveIntegerField("表示順", default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "Category"
        verbose_name_plural = "Category"

    def __str__(self):
        return self.name


class SiteLogoSettings(models.Model):
    # ヘッダー／フッターの標準ロゴ（1件だけ使うシングルトン）

    header_image_light = models.FileField(
        "ヘッダーロゴ画像（標準・ライト用）",
        upload_to="header-logos/",
        blank=True,
        validators=[
            FileExtensionValidator(
                ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
            )
        ],
        help_text="SVG可。期間限定ヘッダーロゴが無い期間に表示します。空欄の場合は表示しません。",
    )
    header_image_dark = models.FileField(
        "ヘッダーロゴ画像（標準・ダーク用）",
        upload_to="header-logos/",
        blank=True,
        validators=[
            FileExtensionValidator(
                ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
            )
        ],
        help_text="空欄の場合はライト用を使います。ライト用が空欄でこちらだけ登録した場合は、こちらを両モードで使います。",
    )
    footer_image_light = models.FileField(
        "フッターロゴ画像（標準・ライト用）",
        upload_to="footer-logos/",
        blank=True,
        validators=[
            FileExtensionValidator(
                ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
            )
        ],
        help_text="SVG可。空欄の場合は表示しません。",
    )
    footer_image_dark = models.FileField(
        "フッターロゴ画像（標準・ダーク用）",
        upload_to="footer-logos/",
        blank=True,
        validators=[
            FileExtensionValidator(
                ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
            )
        ],
        help_text="空欄の場合はライト用を使います。ライト用が空欄でこちらだけ登録した場合は、こちらを両モードで使います。",
    )

    class Meta:
        verbose_name = "ヘッダー・フッター標準ロゴ"
        verbose_name_plural = "ヘッダー・フッター標準ロゴ"

    def __str__(self):
        return "ヘッダー・フッター標準ロゴ"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        return None


class HeaderLogoSchedule(models.Model):
    image = models.FileField(
        "ヘッダーロゴ画像（期間限定）",
        upload_to="header-logos/",
        help_text="SVG可。指定期間中だけ、標準ヘッダーロゴの代わりに表示します。",
        validators=[
            FileExtensionValidator(
                ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
            )
        ],
    )
    starts_on = models.DateField("開始日")
    ends_on = models.DateField("終了日")

    class Meta:
        ordering = ["starts_on", "pk"]
        verbose_name = "ヘッダーロゴ（期間限定）"
        verbose_name_plural = "ヘッダーロゴ（期間限定）"

    def __str__(self):
        return f"{self.starts_on:%Y/%m/%d}〜{self.ends_on:%Y/%m/%d}"

    def clean(self):
        super().clean()
        if self.starts_on and self.ends_on and self.starts_on > self.ends_on:
            raise ValidationError({"ends_on": "終了日は開始日以降の日付を指定してください。"})

        if not self.starts_on or not self.ends_on:
            return

        overlapping_schedules = type(self).objects.filter(
            starts_on__lte=self.ends_on,
            ends_on__gte=self.starts_on,
        )
        if self.pk:
            overlapping_schedules = overlapping_schedules.exclude(pk=self.pk)
        if overlapping_schedules.exists():
            raise ValidationError(
                {"starts_on": "既存のヘッダーロゴ設定と期間が重複しています。"}
            )


class News(models.Model):
    title = models.CharField(max_length=200)
    date = models.DateField()
    category = models.ForeignKey(
        Category,
        verbose_name="カテゴリ",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="news",
    )
    caption = CKEditor5Field("本文", config_name="extends")
    image = models.ImageField(upload_to="news/", blank=True, null=True)
    is_active = models.BooleanField(default=True)
    # 誰まで見せるか。判定は accounts.audience の共通関数で行う。
    visibility = models.CharField(
        "公開範囲",
        max_length=10,
        choices=[
            (Audience.PUBLIC.value, "校外まで(誰でも)"),
            (Audience.SCHOOL.value, "部外まで(ログインした人)"),
            (Audience.CLUB.value, "部内のみ(放送部員)"),
        ],
        default=Audience.PUBLIC.value,
    )

    class Meta:
        ordering = ["-date"]
        verbose_name = "News"
        verbose_name_plural = "News"

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        # 本文は news_detail.html で |safe を通すため、保存の時点で許可リストに
        # 落としておく。管理画面・サイト側フォーム・shell のどれを経由しても
        # 必ずここを通る。
        self.caption = sanitize_richtext(self.caption)
        super().save(*args, **kwargs)

    @property
    def is_public(self):
        """校外の人にも見えている状態か(公開中で、公開範囲が校外まで)。"""
        return self.is_active and self.visibility == Audience.PUBLIC

    @property
    def has_caption(self):
        if not self.caption:
            return False

        text = strip_tags(self.caption)
        text = text.replace("\xa0", "").strip()

        return bool(text)


class SitePage(models.Model):
    PAGE_CHOICES = [
        ("terms", "ご利用にあたって"),
        ("privacy", "プライバシーポリシー"),
        ("ethics", "技術者倫理方針"),
        ("sitemap", "サイトマップ"),
    ]

    slug = models.SlugField("ページ識別子", max_length=20, choices=PAGE_CHOICES, unique=True)
    title = models.CharField("ページタイトル", max_length=100)
    content = CKEditor5Field("本文", config_name="extends", blank=True)
    order = models.PositiveIntegerField("表示順", default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "固定ページ"
        verbose_name_plural = "固定ページ"

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        self.content = sanitize_richtext(self.content)
        super().save(*args, **kwargs)


class SpecialPage(models.Model):
    slug = models.SlugField("ページ識別子", max_length=100, unique=True)
    title = models.CharField("ページタイトル", max_length=100)
    summary = models.TextField("一覧用の説明", blank=True)
    content = CKEditor5Field("本文", config_name="extends", blank=True)
    pdf = models.FileField(
        "配布PDF",
        upload_to="special-pages/",
        blank=True,
        validators=[FileExtensionValidator(["pdf"])],
        help_text="この特設ページから配布するPDF。未登録の場合は配布リンクを表示しません。",
    )
    order = models.PositiveIntegerField("表示順", default=0)
    is_active = models.BooleanField("公開", default=True)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "特設ページ"
        verbose_name_plural = "特設ページ"

    def __str__(self):
        return self.title

    @property
    def pdf_filename(self):
        return self.pdf.name.rsplit("/", 1)[-1] if self.pdf else ""

    def save(self, *args, **kwargs):
        self.content = sanitize_richtext(self.content)
        super().save(*args, **kwargs)


class CalendarPDF(models.Model):
    MONTH_CHOICES = [(month, f"{month}月") for month in range(1, 13)]

    year = models.PositiveIntegerField("年", help_text="西暦を入力します。")
    month = models.PositiveSmallIntegerField("月", choices=MONTH_CHOICES)
    pdf = models.FileField(
        "カレンダーPDF",
        upload_to="special-pages/calendar/",
        validators=[FileExtensionValidator(["pdf"])],
    )

    class Meta:
        ordering = ["-year", "month"]
        verbose_name = "カレンダーPDF"
        verbose_name_plural = "カレンダーPDF"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(month__gte=1, month__lte=12),
                name="main_calendarpdf_month_in_range",
            ),
            models.UniqueConstraint(
                fields=["year", "month"],
                name="main_calendarpdf_unique_year_month",
            ),
        ]

    def __str__(self):
        return f"{self.year}年 {self.month}月"

    @property
    def pdf_filename(self):
        return self.pdf.name.rsplit("/", 1)[-1] if self.pdf else ""


class FooterSocialLink(models.Model):
    label = models.CharField("アクセシビリティ用名称", max_length=50)
    url = models.URLField("リンク先")
    light_icon = models.FileField(
        "ライトモード用SVG",
        upload_to="footer/social-icons/",
        blank=True,
        validators=[FileExtensionValidator(["svg"])],
    )
    dark_icon = models.FileField(
        "ダークモード用SVG",
        upload_to="footer/social-icons/",
        blank=True,
        validators=[FileExtensionValidator(["svg"])],
    )
    hover_icon = models.FileField(
        "ホバー用SVG",
        upload_to="footer/social-icons/",
        blank=True,
        validators=[FileExtensionValidator(["svg"])],
    )
    order = models.PositiveIntegerField("表示順", default=0)
    is_active = models.BooleanField("表示", default=True)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "フッターSNSリンク"
        verbose_name_plural = "フッターSNSリンク"

    def __str__(self):
        return self.label

    def _icon_url(self, preferred_icon):
        icon = (
            getattr(self, preferred_icon)
            or self.light_icon
            or self.dark_icon
            or self.hover_icon
        )
        return icon.url if icon else ""

    @property
    def light_icon_url(self):
        return self._icon_url("light_icon")

    @property
    def dark_icon_url(self):
        return self._icon_url("dark_icon")

    @property
    def hover_icon_url(self):
        return self.hover_icon.url if self.hover_icon else ""

    @property
    def has_hover_icon(self):
        return bool(self.hover_icon)


# VIページDB管理用モデル（2026-12-21）
from .vi_models import (  # noqa: E402,F401
    VisualIdentityLogotype,
    VisualIdentityPage,
    VisualIdentityRule,
)