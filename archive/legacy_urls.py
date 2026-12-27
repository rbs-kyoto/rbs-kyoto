from django.urls import path
from django.views.generic.base import RedirectView

urlpatterns = [
    path(
        "",
        RedirectView.as_view(
            url="/videos/",
            permanent=True,
            query_string=True,
        ),
    ),
    path(
        "year/<int:year>/",
        RedirectView.as_view(
            url="/videos/year/%(year)d/",
            permanent=True,
            query_string=True,
        ),
    ),
    path(
        "<int:pk>/",
        RedirectView.as_view(
            url="/videos/%(pk)d/",
            permanent=True,
            query_string=True,
        ),
    ),
]
