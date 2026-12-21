from django.contrib import admin
from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from urllib.parse import urljoin, urlsplit
from .models import (
    Category,
    FooterSocialLink,
    HeaderLogoSchedule,
    SiteLogoSettings,
    News,
    Pickup,
    SitePage,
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


@admin.register(FooterSocialLink)
class FooterSocialLinkAdmin(admin.ModelAdmin):
    list_display = ("label", "url", "order", "is_active")
    list_editable = ("order", "is_active")
    ordering = ("order",)


# VIページDB管理用admin（2026-12-21）
from . import vi_admin  # noqa: E402,F401
