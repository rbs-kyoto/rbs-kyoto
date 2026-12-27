from django.urls import path
from django.views.generic.base import RedirectView

urlpatterns = [
    path(
        "",
        RedirectView.as_view(
            url="/archive/",
            permanent=True,
            query_string=True,
        ),
    ),
    path(
        "year/<int:year>/",
        RedirectView.as_view(
            url="/archive/year/%(year)d/",
            permanent=True,
            query_string=True,
        ),
    ),
    path(
        "<int:pk>/",
        RedirectView.as_view(
            url="/archive/%(pk)d/",
            permanent=True,
            query_string=True,
        ),
    ),
]
