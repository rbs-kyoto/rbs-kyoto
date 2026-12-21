from django.conf import settings
from django.db import DatabaseError
from django.templatetags.static import static
from django.utils import timezone

from .models import (
    FooterSocialLink,
    HeaderLogoSchedule,
    SiteLogoSettings,
    SitePage,
)


def footer_content(_request):
    today = timezone.localdate()
    try:
        logo_settings = SiteLogoSettings.objects.filter(pk=1).first()
    except DatabaseError:
        # migrate前など。未登録として表示しない
        logo_settings = None
    try:
        header_logo = (
            HeaderLogoSchedule.objects.filter(
                starts_on__lte=today, ends_on__gte=today
            )
            .order_by("-starts_on", "-pk")
            .first()
        )
    except DatabaseError:
        header_logo = None
    if header_logo and header_logo.image:
        header_light_url = header_dark_url = header_logo.image.url
    else:
        header_light_url = (
            logo_settings.header_image_light.url
            if logo_settings and logo_settings.header_image_light
            else None
        )
        header_dark_url = (
            logo_settings.header_image_dark.url
            if logo_settings and logo_settings.header_image_dark
            else None
        )
    footer_light_url = (
        logo_settings.footer_image_light.url
        if logo_settings and logo_settings.footer_image_light
        else None
    )
    footer_dark_url = (
        logo_settings.footer_image_dark.url
        if logo_settings and logo_settings.footer_image_dark
        else None
    )
    environment_suffix = "-dev" if settings.DEBUG else ""
    return {
        "footer_site_pages": SitePage.objects.all(),
        "footer_social_links": FooterSocialLink.objects.filter(is_active=True),
        "header_logo_url": header_light_url or header_dark_url,
        "header_logo_dark_url": header_dark_url or header_light_url,
        "footer_logo_url": footer_light_url or footer_dark_url,
        "footer_logo_dark_url": footer_dark_url or footer_light_url,
        "pwa_icon_180_url": static(
            f"main/img/pwa-icon{environment_suffix}-180.png"
        ),
    }
