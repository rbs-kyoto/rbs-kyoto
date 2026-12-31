from datetime import date, datetime, time as dt_time
from zoneinfo import ZoneInfo

from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.core.cache import cache
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django_ckeditor_5.fields import CKEditor5Field
from django.utils.html import strip_tags

from accounts.audience import Audience
from webp_images.fields import WebPFileField, WebPImageField

from .sanitizers import sanitize_richtext


class Pickup(models.Model):
    title = models.CharField("タイトル", max_length=100)
    caption = models.CharField("キャッチコピー", max_length=100, blank=True)
    image = WebPFileField("画像", upload_to="pickup/")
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
    image = WebPImageField(upload_to="news/", blank=True, null=True)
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


# 文化祭特設ページ（2026-12-30）。年度・番組・タイムテーブル・写真・Q&Aを
# 全部DB（admin）で登録する。ヒーローはタイトル込みの1枚画像。
class FestivalYear(models.Model):
    year = models.PositiveIntegerField("年度", unique=True)
    title = models.CharField(
        "タイトル", max_length=100, help_text="例: 2026年度 文化祭特設ページ"
    )
    hero_image = WebPImageField(
        "ヒーロー画像",
        upload_to="festival/hero/",
        blank=True,
        help_text="タイトルも含めた1枚画像。未登録の場合は年度カラーの面に年度とタイトルを表示します。",
    )
    hero_alt = models.CharField("ヒーロー画像の代替テキスト", max_length=200, blank=True)
    color = models.CharField(
        "年度カラー", max_length=7, default="#819b37", help_text="#rrggbb 形式。"
    )
    theme_title = models.CharField("展示テーマ", max_length=100, blank=True)
    theme_body = models.TextField("展示テーマの説明", blank=True)
    theme_image = WebPImageField(
        "展示テーマ画像",
        upload_to="festival/theme/",
        blank=True,
        webp_quality=90,
        help_text="透過画像を登録すると、テーマの文字の代わりに画像を表示します。",
    )
    theme_image_alt = models.CharField(
        "展示テーマ画像の代替テキスト", max_length=200, blank=True
    )
    festival_site_url = models.URLField("文化祭ホームページURL", blank=True)
    guide_text = models.CharField(
        "文化祭ホームページへの誘導文",
        max_length=200,
        blank=True,
        help_text="空欄の場合は既定の誘導文を表示します。",
    )
    day1_date = models.DateField(
        "1日目の開催日",
        null=True,
        blank=True,
        help_text="開催日を登録すると、終了後に「すでに終了したイベントの情報を表示しています」と表示します。",
    )
    day1_label = models.CharField(
        "1日目の日付ラベル",
        max_length=50,
        blank=True,
        help_text="例: 11月14日（土）。空欄の場合は「1日目」だけを表示します。",
    )
    day2_date = models.DateField(
        "2日目の開催日",
        null=True,
        blank=True,
        help_text="開催日を登録すると、終了後に「すでに終了したイベントの情報を表示しています」と表示します。",
    )
    day2_label = models.CharField(
        "2日目の日付ラベル",
        max_length=50,
        blank=True,
        help_text="例: 11月15日（日）。空欄の場合は「2日目」だけを表示します。",
    )
    day1_start_time = models.TimeField(
        "1日目の開催開始時刻",
        null=True,
        blank=True,
        help_text="開催時刻を登録すると、その範囲のタイムテーブルを表示します。開始と終了の両方を入力してください。",
    )
    day1_end_time = models.TimeField("1日目の開催終了時刻", null=True, blank=True)
    day2_start_time = models.TimeField(
        "2日目の開催開始時刻",
        null=True,
        blank=True,
        help_text="開催時刻を登録すると、その範囲のタイムテーブルを表示します。開始と終了の両方を入力してください。",
    )
    day2_end_time = models.TimeField("2日目の開催終了時刻", null=True, blank=True)
    is_published = models.BooleanField("公開", default=False)
    order = models.PositiveIntegerField("表示順", default=0)

    class Meta:
        ordering = ["-year"]
        verbose_name = "文化祭（年度）"
        verbose_name_plural = "文化祭（年度）"

    def clean(self):
        super().clean()
        errors = {}
        for day in (1, 2):
            start = getattr(self, f"day{day}_start_time")
            end = getattr(self, f"day{day}_end_time")
            if bool(start) != bool(end):
                missing = f"day{day}_end_time" if start else f"day{day}_start_time"
                errors[missing] = (
                    f"{day}日目の開催時刻は開始と終了の両方を入力してください。"
                )
            elif start and end and end <= start:
                errors[f"day{day}_end_time"] = (
                    "開催終了時刻は開催開始時刻より後の時刻を指定してください。"
                )
        if errors:
            raise ValidationError(errors)

    def event_hours(self, day):
        """その日の開催時刻 (開始, 終了)。未登録・不正な場合は None。"""
        start = getattr(self, f"day{day}_start_time", None)
        end = getattr(self, f"day{day}_end_time", None)
        if start and end and end > start:
            return start, end
        return None

    def is_finished(self, now=None):
        """開催日時を過ぎているか。2日目（無ければ1日目）の終了で判定する。"""
        day = 2 if self.day2_date else 1
        event_date = getattr(self, f"day{day}_date", None)
        if event_date is None:
            return False
        hours = self.event_hours(day)
        end_time = hours[1] if hours else dt_time(23, 59)
        ends_at = datetime.combine(
            event_date, end_time, tzinfo=ZoneInfo("Asia/Tokyo")
        )
        if now is None:
            now = timezone.now()
        elif timezone.is_naive(now):
            now = now.replace(tzinfo=ZoneInfo("Asia/Tokyo"))
        return now > ends_at

    def __str__(self):
        return f"{self.year}年度 {self.title}"


class FestivalVenue(models.Model):
    """文化祭の展示場所（年度に紐づけない共通マスタ）。"""

    name = models.CharField("場所名", max_length=100)
    location = models.CharField(
        "建物・階", max_length=100, blank=True, help_text="例: 本館4F"
    )
    order = models.PositiveIntegerField("表示順", default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "文化祭の展示場所"
        verbose_name_plural = "文化祭の展示場所"
        constraints = [
            models.UniqueConstraint(
                fields=["name", "location"],
                name="main_festivalvenue_unique_name_location",
            )
        ]

    @property
    def display_name(self):
        return f"{self.name}（{self.location}）" if self.location else self.name

    def __str__(self):
        return self.display_name


class FestivalWork(models.Model):
    festival = models.ForeignKey(
        FestivalYear, verbose_name="年度", on_delete=models.CASCADE, related_name="works"
    )
    slug = models.SlugField("ページ識別子", max_length=100)
    title = models.CharField("番組タイトル", max_length=100)
    genre = models.CharField("ジャンル", max_length=50, blank=True)
    thumbnail = WebPImageField(
        "サムネイル・メイン画像",
        upload_to="festival/works/",
        blank=True,
        max_long_edge=1280,
    )
    synopsis = models.TextField("あらすじ・紹介文", blank=True)
    screening_time = models.CharField("上映時間", max_length=100, blank=True)
    venue = models.ForeignKey(
        FestivalVenue,
        verbose_name="会場",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="works",
    )
    staff = models.CharField("制作", max_length=200, blank=True)
    runtime = models.CharField("尺", max_length=50, blank=True)
    videos = models.ManyToManyField(
        "video_archive.Video",
        verbose_name="動画",
        blank=True,
        related_name="festival_works",
        help_text=(
            "Video Archiveの動画を複数選べます。"
            "番組個別ページの動画の選択肢は、ログインした放送部員にだけ表示されます。"
        ),
    )
    order = models.PositiveIntegerField("表示順", default=0)
    is_published = models.BooleanField("公開", default=True)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "文化祭の番組"
        verbose_name_plural = "文化祭の番組"
        constraints = [
            models.UniqueConstraint(
                fields=["festival", "slug"], name="main_festivalwork_unique_year_slug"
            )
        ]

    def __str__(self):
        return self.title


class FestivalTimetableItem(models.Model):
    DAY_CHOICES = [(1, "1日目"), (2, "2日目")]

    festival = models.ForeignKey(
        FestivalYear,
        verbose_name="年度",
        on_delete=models.CASCADE,
        related_name="timetable_items",
    )
    venue = models.ForeignKey(
        FestivalVenue,
        verbose_name="場所",
        on_delete=models.PROTECT,
        related_name="timetable_items",
    )
    day = models.PositiveSmallIntegerField("日", choices=DAY_CHOICES, default=1)
    start_time = models.TimeField("開始時刻")
    end_time = models.TimeField("終了時刻")
    program = models.ForeignKey(
        FestivalWork,
        verbose_name="番組",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="timetable_items",
        help_text="番組を選ぶと、その番組の個別ページへリンクします。",
    )
    title = models.CharField(
        "その他",
        max_length=100,
        blank=True,
        help_text="番組以外の内容や、表示名を変えたい場合に入力します。番組を選ばない場合は必須です。入力した場合はこちらを表示します。",
    )
    order = models.PositiveIntegerField("表示順", default=0)

    class Meta:
        ordering = ["venue__order", "day", "start_time", "order", "pk"]
        verbose_name = "文化祭タイムテーブル"
        verbose_name_plural = "文化祭タイムテーブル"

    @property
    def display_title(self):
        """表示名。「その他」の入力があればそちらを優先し、無ければ番組名。"""
        if self.title:
            return self.title
        if self.program_id:
            return self.program.title
        return ""

    def clean(self):
        super().clean()
        errors = {}
        if not self.program_id and not (self.title or "").strip():
            errors["title"] = "番組を選ぶか、「その他」に内容を入力してください。"
        if (
            self.program_id
            and self.festival_id
            and self.program.festival_id != self.festival_id
        ):
            errors["program"] = "同じ年度の番組を選んでください。"
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            errors["end_time"] = "終了時刻は開始時刻より後の時刻を指定してください。"
        # その日の開催時刻が登録されていれば、開催時刻の範囲外は入力できない
        hours = None
        if self.festival_id:
            hours = self.festival.event_hours(self.day)
        if hours and self.start_time and self.end_time:
            open_time, close_time = hours
            label = f"{self.day}日目の開催時刻（{open_time:%H:%M}–{close_time:%H:%M}）"
            if self.start_time < open_time:
                errors["start_time"] = (
                    f"{label}より前に開始できません。"
                    "開催時刻の範囲内で入力してください。"
                )
            if self.end_time > close_time:
                errors["end_time"] = (
                    f"{label}より後に終了できません。"
                    "開催時刻の範囲内で入力してください。"
                )
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.start_time:%H:%M}–{self.end_time:%H:%M} {self.display_title}"


class FestivalPhoto(models.Model):
    festival = models.ForeignKey(
        FestivalYear, verbose_name="年度", on_delete=models.CASCADE, related_name="photos"
    )
    image = WebPImageField("写真", upload_to="festival/photos/")
    caption = models.CharField("キャプション", max_length=200, blank=True)
    order = models.PositiveIntegerField("表示順", default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "文化祭の写真"
        verbose_name_plural = "文化祭の写真"

    def __str__(self):
        return self.caption or self.image.name


class FestivalQA(models.Model):
    festival = models.ForeignKey(
        FestivalYear, verbose_name="年度", on_delete=models.CASCADE, related_name="qa_items"
    )
    question = models.CharField("質問", max_length=200)
    answer = models.TextField("回答")
    order = models.PositiveIntegerField("表示順", default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "文化祭Q&A"
        verbose_name_plural = "文化祭Q&A"

    def __str__(self):
        return self.question


class LoaderSeasonalMessage(models.Model):
    """読み込み画面のパーセント表示の下に出す季節画像（DB登録）。

    毎年繰り返す月日で期間を指定する。開始が終了より後の場合は
    年またぎ（例: 12月25日〜1月3日）として扱う。未登録・期間外・
    無効のときは何も表示しない（仮置き画像は用意しない）。
    """

    title = models.CharField("名前", max_length=100)
    image = WebPFileField(
        "画像",
        upload_to="loader-seasonal/",
        validators=[
            FileExtensionValidator(
                ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
            )
        ],
        help_text="SVG可。PNG/JPEG等のラスター画像はWebPへ自動変換されます。",
    )
    alt = models.CharField("代替テキスト", max_length=200, blank=True)
    show_special_page = models.BooleanField(
        "初回アクセス時の特別ページを表示する",
        default=False,
        help_text=(
            "有効にすると、表示期間中の初回アクセス時だけ、"
            "サイト表示前に画像と閉じるボタンだけの全画面ページを"
            "出します。閉じると同じ期間中は再表示されません。"
        ),
    )
    special_page_image = WebPFileField(
        "特別ページ用画像",
        upload_to="loader-seasonal-special/",
        blank=True,
        validators=[
            FileExtensionValidator(
                ["svg", "png", "apng", "gif", "webp", "jpg", "jpeg"]
            )
        ],
        help_text=(
            "SVG可。空欄の場合は上の季節画像をそのまま使います。"
            "PNG/JPEG等のラスター画像はWebPへ自動変換されます。"
        ),
    )
    special_page_alt = models.CharField(
        "特別ページ用代替テキスト",
        max_length=200,
        blank=True,
        help_text="空欄の場合は上の代替テキストを使います。",
    )
    start_month = models.PositiveSmallIntegerField(
        "表示開始（月）",
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    start_day = models.PositiveSmallIntegerField(
        "表示開始（日）",
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    end_month = models.PositiveSmallIntegerField(
        "表示終了（月）",
        validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    end_day = models.PositiveSmallIntegerField(
        "表示終了（日）",
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    is_active = models.BooleanField("有効", default=True)
    order = models.PositiveIntegerField("表示順", default=0)

    class Meta:
        ordering = ["order", "pk"]
        verbose_name = "読み込み画面の季節画像"
        verbose_name_plural = "読み込み画面の季節画像"

    def __str__(self):
        return (
            f"{self.title}（{self.start_month}/{self.start_day}"
            f"〜{self.end_month}/{self.end_day}）"
        )

    def clean(self):
        super().clean()
        errors = {}
        # うるう年で検証し、2月29日指定も登録できるようにする
        # （うるう年でない年はその日が来ないため表示されない）。
        for prefix, label in (("start", "表示開始"), ("end", "表示終了")):
            month = getattr(self, f"{prefix}_month")
            day = getattr(self, f"{prefix}_day")
            if month and day:
                try:
                    date(2024, month, day)
                except ValueError:
                    errors[f"{prefix}_day"] = (
                        f"{label}の月日が実在しません。"
                        "正しい月日を指定してください。"
                    )
        if errors:
            raise ValidationError(errors)

    def contains(self, month, day):
        """月日が表示期間内かどうか。年またぎ期間にも対応する。"""
        start = (self.start_month, self.start_day)
        end = (self.end_month, self.end_day)
        current = (month, day)
        if start <= end:
            return start <= current <= end
        return current >= start or current <= end

    @property
    def special_image(self):
        """特別ページ用画像。未登録なら季節画像そのもの。"""
        return self.special_page_image or self.image

    @property
    def special_alt(self):
        return self.special_page_alt or self.alt

    def period_start_date(self, today):
        """todayを含む今回の表示期間の開始日（年またぎ対応）。"""
        start = (self.start_month, self.start_day)
        end = (self.end_month, self.end_day)
        year = today.year
        if start > end and (today.month, today.day) <= end:
            year -= 1
        try:
            return date(year, self.start_month, self.start_day)
        except ValueError:
            # 2月29日開始でうるう年でない場合など
            return date(year, self.start_month, 28)

    def period_end_date(self, today):
        """todayを含む今回の表示期間の終了日（年またぎ対応）。"""
        start = self.period_start_date(today)
        year = start.year + (
            1
            if (self.end_month, self.end_day)
            < (self.start_month, self.start_day)
            else 0
        )
        try:
            return date(year, self.end_month, self.end_day)
        except ValueError:
            return date(year, self.end_month, 28)

    def special_cookie_key(self, today):
        """期間ごとに変わるcookie値。期間・画像が変われば再表示される。"""
        import hashlib

        image_name = self.special_image.name if self.special_image else ""
        digest = hashlib.sha1(image_name.encode()).hexdigest()[:8]
        return (
            f"{self.pk}-{self.period_start_date(today):%Y%m%d}"
            f"-{self.start_month:02d}{self.start_day:02d}"
            f"-{self.end_month:02d}{self.end_day:02d}-{digest}"
        )

    def is_current(self, today=None):
        today = today or timezone.localdate()
        return self.is_active and self.contains(today.month, today.day)

    @classmethod
    def current(cls, today=None):
        """今日（日本時間）表示する1件。複数該当時は表示順の先頭。"""
        today = today or timezone.localdate()
        for message in cls.objects.filter(is_active=True).order_by("order", "pk"):
            if message.image and message.contains(today.month, today.day):
                return message
        return None

    @staticmethod
    def _clear_cache():
        # context processor側の当日キャッシュを消し、登録・変更・削除を
        # その日のうちに反映させる
        try:
            cache.delete(f"loader-seasonal:{timezone.localdate():%Y-%m-%d}")
        except Exception:
            pass

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self._clear_cache()

    def delete(self, *args, **kwargs):
        result = super().delete(*args, **kwargs)
        self._clear_cache()
        return result



# VIページDB管理用モデル（2026-12-21）
from .vi_models import (  # noqa: E402,F401
    VisualIdentityLogotype,
    VisualIdentityPage,
    VisualIdentityRule,
)