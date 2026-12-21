from django.urls import path
from . import views

app_name = "main"

urlpatterns = [
    path("", views.index, name="index"),
    path("about/", views.about, name="about"),
    path("vi/download/", views.vi_download_zip, name="vi_download"),
    path("vi/", views.vi, name="vi"),
    path("information/<slug:slug>/", views.site_page, name="site_page"),
    path("news/", views.news_all, name="news_all"),
    path("news/create/", views.news_create, name="news_create"),
    path("news/<int:pk>/", views.news_detail, name="news_detail"),
    path("news/<int:pk>/edit/", views.news_edit, name="news_edit"),
]