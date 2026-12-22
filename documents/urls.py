from django.urls import path
from . import views

app_name = "documents"

urlpatterns = [
    path("", views.document_list, name="document_list"),
    path("create/", views.document_create, name="document_create"),
    path("folders/create/", views.folder_create, name="folder_create"),
    path("folders/<int:pk>/manage/", views.folder_manage, name="folder_manage"),
    path("folders/<int:pk>/delete/", views.folder_delete, name="folder_delete"),
    path("assets/", views.shared_asset_manage, name="shared_asset_manage"),
    path(
        "assets/<int:pk>/delete/",
        views.shared_asset_delete,
        name="shared_asset_delete",
    ),
    path("images/upload/", views.image_upload, name="image_upload"),
    path("images/<int:pk>/", views.image_serve, name="image_serve"),
    path("<int:pk>/", views.document_detail, name="document_detail"),
    path("<int:pk>/edit/", views.document_edit, name="document_edit"),
    path("<int:pk>/delete/", views.document_delete, name="document_delete"),
    path("<int:pk>/share/", views.document_share, name="document_share"),
    path("<int:pk>/export/", views.document_export, name="document_export"),
    path("<int:pk>/compile/", views.document_compile, name="document_compile"),
    path(
        "<int:pk>/compile/status/",
        views.document_compile_status,
        name="document_compile_status",
    ),
    path(
        "<int:pk>/attachments/upload/",
        views.attachment_upload,
        name="attachment_upload",
    ),
    path(
        "<int:pk>/attachments/<int:attachment_pk>/delete/",
        views.attachment_delete,
        name="attachment_delete",
    ),
    path("<int:pk>/pdf/", views.document_pdf, name="document_pdf"),
    path("<int:pk>/preview/", views.document_preview, name="document_preview"),
    path("<int:pk>/print/", views.document_print, name="document_print"),
]
