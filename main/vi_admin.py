"""VIページ用モデルの admin 登録。main/admin.py から import して有効化する。"""

from django.contrib import admin

from .vi_models import (
    VisualIdentityLogotype,
    VisualIdentityPage,
    VisualIdentityRule,
)


@admin.register(VisualIdentityPage)
class VisualIdentityPageAdmin(admin.ModelAdmin):
    fieldsets = [
        (
            "導入",
            {
                "fields": [
                    "intro_text",
                    "hero_logo_light",
                    "hero_logo_dark",
                    "hero_download_name",
                ]
            },
        ),
        (
            "ガイドライン",
            {
                "fields": [
                    "guideline_pdf",
                    "guideline_download_name",
                    "guideline_text",
                ]
            },
        ),
        ("使用申請", {"fields": ["application_url", "application_text"]}),
    ]
    readonly_fields = ["updated_at"]

    def has_add_permission(self, request):
        # シングルトン: 既に1件あれば追加させない
        if VisualIdentityPage.objects.exists():
            return False
        return super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(VisualIdentityLogotype)
class VisualIdentityLogotypeAdmin(admin.ModelAdmin):
    list_display = ["name", "note", "download_name", "order", "is_visible"]
    list_editable = ["order", "is_visible"]
    ordering = ["order", "id"]


@admin.register(VisualIdentityRule)
class VisualIdentityRuleAdmin(admin.ModelAdmin):
    list_display = ["__str__", "order", "is_visible"]
    list_editable = ["order", "is_visible"]
    ordering = ["order", "id"]
