from django.contrib import admin

from .models import (
    CompileJob,
    Document,
    DocumentAttachment,
    DocumentImage,
    DocumentShare,
    Folder,
    FolderShare,
    SharedAsset,
    Tag,
)


class DocumentShareInline(admin.TabularInline):
    model = DocumentShare
    extra = 0


class FolderShareInline(admin.TabularInline):
    model = FolderShare
    extra = 0


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "owner", "folder", "club_permission", "updated_at")
    list_filter = ("kind", "club_permission", "folder")
    search_fields = ("title", "content", "content_text", "plain_text", "latex_source")
    readonly_fields = ("created_at", "updated_at", "compiled_at", "compile_log")
    inlines = [DocumentShareInline]


@admin.register(Folder)
class FolderAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "club_permission", "updated_at")
    list_filter = ("club_permission",)
    search_fields = ("name",)
    readonly_fields = ("created_at", "updated_at")
    inlines = [FolderShareInline]


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "created_at")
    search_fields = ("name",)


@admin.register(DocumentImage)
class DocumentImageAdmin(admin.ModelAdmin):
    list_display = ("original_name", "document", "uploader", "created_at")
    readonly_fields = ("created_at",)


@admin.register(DocumentAttachment)
class DocumentAttachmentAdmin(admin.ModelAdmin):
    list_display = ("original_name", "document", "uploader", "size_bytes", "updated_at")
    readonly_fields = ("created_at", "updated_at", "sha256")



@admin.register(SharedAsset)
class SharedAssetAdmin(admin.ModelAdmin):
    # 全LaTeX文書で共通して使える png / svg。ファイル名が空なら
    # アップロードしたファイル名をそのまま使う（モデルの clean）。
    list_display = ("name", "uploader", "size_bytes", "updated_at")
    search_fields = ("name",)
    readonly_fields = ("size_bytes", "sha256", "created_at", "updated_at")

    def save_model(self, request, obj, form, change):
        if not obj.uploader_id:
            obj.uploader = request.user
        super().save_model(request, obj, form, change)


@admin.register(CompileJob)
class CompileJobAdmin(admin.ModelAdmin):
    list_display = ("document", "status", "requested_by", "created_at", "finished_at")
    list_filter = ("status",)
    readonly_fields = (
        "document", "requested_by", "status", "source_snapshot",
        "source_hash", "attachments_hash", "error",
        "created_at", "started_at", "finished_at",
    )

    def has_add_permission(self, request):
        return False
