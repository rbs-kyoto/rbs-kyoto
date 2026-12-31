import re

from django.contrib import admin
from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from urllib.parse import urljoin, urlsplit
from .models import (
    Category,
    CalendarPDF,
    FestivalPhoto,
    FestivalQA,
    FestivalTimetableItem,
    FestivalVenue,
    FestivalWork,
    FestivalYear,
    FooterSocialLink,
    HeaderLogoSchedule,
    LoaderSeasonalMessage,
    SiteLogoSettings,
    News,
    Pickup,
    SitePage,
    SpecialPage,
)


class PickupAdminForm(forms.ModelForm):
    url = forms.CharField(
        label="リンク先",
        required=False,
        max_length=200,
        help_text="サイト内は /about/ のようなパス、外部サイトは https:// から入力してください。",
    )

    class Meta:
        model = Pickup
        fields = "__all__"

    def clean_url(self):
        value = self.cleaned_data["url"].strip()
        if not value:
            return ""

        parsed_url = urlsplit(value)
        if parsed_url.scheme or parsed_url.netloc:
            URLValidator()(value)
            return value

        if value.startswith("//") or "\\" in value:
            raise ValidationError("リンク先にはサイト内のパスか、有効なURLを入力してください。")

        return urljoin("/", value)


@admin.register(Pickup)
class PickupAdmin(admin.ModelAdmin):
    form = PickupAdminForm
    list_display = ("title", "caption", "order", "is_active")
    list_editable = ("order", "is_active")
    ordering = ("order",)

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "order")
    list_editable = ("order",)
    ordering = ("order", "name")


@admin.register(SiteLogoSettings)
class SiteLogoSettingsAdmin(admin.ModelAdmin):
    fieldsets = [
        ("ヘッダー標準", {"fields": ["header_image_light", "header_image_dark"]}),
        ("フッター標準", {"fields": ["footer_image_light", "footer_image_dark"]}),
    ]

    def has_add_permission(self, request):
        if SiteLogoSettings.objects.exists():
            return False
        return super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(HeaderLogoSchedule)
class HeaderLogoScheduleAdmin(admin.ModelAdmin):
    list_display = ("starts_on", "ends_on", "image")
    list_filter = ("starts_on", "ends_on")
    ordering = ("starts_on",)
    fields = ("starts_on", "ends_on", "image")


@admin.register(News)
class NewsAdmin(admin.ModelAdmin):
    list_display = ("title", "date", "category", "is_active", "visibility")
    list_filter = ("category", "is_active", "visibility")
    list_editable = ("is_active",)
    ordering = ("-date",)


@admin.register(SitePage)
class SitePageAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "order")
    list_editable = ("order",)
    ordering = ("order",)
    fields = ("slug", "title", "content", "order")


@admin.register(SpecialPage)
class SpecialPageAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "order", "is_active", "pdf")
    list_editable = ("order", "is_active")
    list_filter = ("is_active",)
    search_fields = ("title", "summary", "content")
    ordering = ("order", "pk")
    fields = ("slug", "title", "summary", "content", "pdf", "order", "is_active")


@admin.register(CalendarPDF)
class CalendarPDFAdmin(admin.ModelAdmin):
    list_display = ("year", "month", "pdf")
    list_filter = ("year", "month")
    ordering = ("-year", "month")
    fields = ("year", "month", "pdf")


@admin.register(FooterSocialLink)
class FooterSocialLinkAdmin(admin.ModelAdmin):
    list_display = ("label", "url", "order", "is_active")
    list_editable = ("order", "is_active")
    ordering = ("order",)


@admin.register(LoaderSeasonalMessage)
class LoaderSeasonalMessageAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "period",
        "show_special_page",
        "is_active",
        "order",
    )
    list_editable = ("show_special_page", "is_active", "order")
    list_filter = ("is_active", "show_special_page")
    ordering = ("order", "pk")
    fields = (
        "title",
        "image",
        "alt",
        "show_special_page",
        "special_page_image",
        "special_page_alt",
        ("start_month", "start_day"),
        ("end_month", "end_day"),
        "is_active",
        "order",
    )

    @admin.display(description="表示期間（毎年）")
    def period(self, obj):
        return (
            f"{obj.start_month}月{obj.start_day}日"
            f"〜{obj.end_month}月{obj.end_day}日"
        )



# 文化祭特設ページ（2026-12-30）。年度1件の編集画面から番組・
# タイムテーブル・写真・Q&Aまで全部登録できる形にする。
class FestivalWorkInline(admin.StackedInline):
    model = FestivalWork
    extra = 0


class FestivalTimetableItemInline(admin.TabularInline):
    model = FestivalTimetableItem
    extra = 0
    fields = ("venue", "day", "start_time", "end_time", "program", "title", "order")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "program":
            # 番組の選択肢は編集中の年度のものだけに絞る。
            # 年度の新規作成時は番組がまだ無いので選択肢は空になる
            # （番組を保存してから選び直す）。
            match = re.search(r"/festivalyear/(\d+)/change/", request.path)
            kwargs["queryset"] = FestivalWork.objects.filter(
                festival_id=match.group(1) if match else None
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class FestivalPhotoInline(admin.TabularInline):
    model = FestivalPhoto
    extra = 0


class FestivalQAInline(admin.StackedInline):
    model = FestivalQA
    extra = 0


@admin.register(FestivalYear)
class FestivalYearAdmin(admin.ModelAdmin):
    list_display = ("year", "title", "is_published", "order")
    list_editable = ("is_published", "order")
    ordering = ("-year",)
    fieldsets = [
        ("基本", {"fields": ["year", "title", "is_published", "order"]}),
        ("ヒーロー", {"fields": ["hero_image", "hero_alt", "color"]}),
        ("展示テーマ", {"fields": ["theme_title", "theme_body", "theme_image", "theme_image_alt"]}),
        (
            "タイムテーブル",
            {
                "fields": [
                    ("day1_date", "day1_label"),
                    ("day1_start_time", "day1_end_time"),
                    ("day2_date", "day2_label"),
                    ("day2_start_time", "day2_end_time"),
                ]
            },
        ),
        (
            "文化祭ホームページへの誘導",
            {"fields": ["festival_site_url", "guide_text"]},
        ),
    ]
    inlines = [
        FestivalWorkInline,
        FestivalTimetableItemInline,
        FestivalPhotoInline,
        FestivalQAInline,
    ]


@admin.register(FestivalWork)
class FestivalWorkAdmin(admin.ModelAdmin):
    """番組の個別編集画面。動画の紐づけはここで複数選択しやすい形にする。

    年度の編集画面の番組インラインでも動画は選べるが、こちらは
    filter_horizontalで検索しながら複数選べる。
    """

    list_display = ("title", "festival", "venue", "is_published", "order")
    list_filter = ("festival", "is_published")
    search_fields = ("title", "slug")
    ordering = ("festival__year", "order", "pk")
    filter_horizontal = ("videos",)
    fields = (
        "festival",
        "slug",
        "title",
        "genre",
        "thumbnail",
        "synopsis",
        "screening_time",
        "venue",
        "staff",
        "runtime",
        "videos",
        "order",
        "is_published",
    )


@admin.register(FestivalVenue)
class FestivalVenueAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "order")
    list_editable = ("order",)
    ordering = ("order", "pk")
    fields = ("name", "location", "order")


# VIページDB管理用admin（2026-12-21）
from . import vi_admin  # noqa: E402,F401
