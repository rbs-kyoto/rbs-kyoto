from django.urls import path
from . import views

app_name = "main"

urlpatterns = [
    path("", views.index, name="index"),
    path("about/", views.about, name="about"),
    path("vi/download/", views.vi_download_zip, name="vi_download"),
    path("vi/", views.vi, name="vi"),
    path("festival/", views.festival_latest, name="festival_latest"),
    path("festival/<int:year>/", views.festival_year, name="festival_year"),
    path(
        "festival/<int:year>/works/<slug:slug>/",
        views.festival_work,
        name="festival_work",
    ),
    path("special/", views.special_pages, name="special_pages"),
    path(
        "special/<slug:slug>/download/",
        views.special_page_download,
        name="special_page_download",
    ),
    path(
        "special/calendar/<int:year>/<int:month>/download/",
        views.calendar_pdf_download,
        name="calendar_pdf_download",
    ),
    path(
        "special/calendar/<int:year>/download/",
        views.calendar_year_download,
        name="calendar_year_download",
    ),
    path("special/<slug:slug>/", views.special_page_detail, name="special_page_detail"),
    path("information/<slug:slug>/", views.site_page, name="site_page"),
    path("news/", views.news_all, name="news_all"),
    path("news/create/", views.news_create, name="news_create"),
    path("news/<int:pk>/", views.news_detail, name="news_detail"),
    path("news/<int:pk>/edit/", views.news_edit, name="news_edit"),
]