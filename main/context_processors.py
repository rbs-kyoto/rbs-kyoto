from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError
from django.templatetags.static import static
from django.utils import timezone

from .models import (
    FooterSocialLink,
    HeaderLogoSchedule,
    LoaderSeasonalMessage,
    SiteLogoSettings,
    SitePage,
)


def _loader_seasonal_message(today):
    """読み込み画面の季節画像（当日分をキャッシュ）。

    DB未登録・期間外・migrate前（テーブル未作成）は None を返し、
    ローダーには何も表示しない。登録・変更・削除時はモデル側で
    当日キャッシュを消すため、その日のうちに反映される。
    """
    cache_key = f"loader-seasonal:{today:%Y-%m-%d}"
    try:
        cached = cache.get(cache_key)
    except Exception:
        cached = None
    if cached is not None:
        return cached or None
    try:
        message = LoaderSeasonalMessage.current(today)
    except DatabaseError:
        return None
    result = None
    if message is not None:
        result = {"image_url": message.image.url, "alt": message.alt}
        if message.show_special_page and message.special_image:
            # 特別ページ（期間中初回のみ）。cookie判定はリクエストごとに
            # footer_content側で行うため、ここでは候補だけをキャッシュする
            end = message.period_end_date(today)
            result["special"] = {
                "image_url": message.special_image.url,
                "alt": message.special_alt,
                "cookie_key": message.special_cookie_key(today),
                # 期間終了日の翌日0時（日本時間）までの秒数
                "cookie_max_age": max(
                    (end - today).days * 86400 + 86400, 3600
                ),
            }
    try:
        # 翌日0時（日本時間）までの秒数。日付が変われば自然に切り替わる
        now = timezone.localtime()
        seconds = 86400 - (now.hour * 3600 + now.minute * 60 + now.second)
        cache.set(cache_key, result or "", timeout=max(seconds, 60))
    except Exception:
        pass
    return result



def footer_content(request):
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
    seasonal = _loader_seasonal_message(today)
    special_page = None
    if seasonal and seasonal.get("special"):
        cookies = getattr(request, "COOKIES", {}) or {}
        if cookies.get("rbs-seasonal-special") != seasonal["special"]["cookie_key"]:
            special_page = seasonal["special"]
    return {
        "footer_site_pages": SitePage.objects.all(),
        "footer_social_links": FooterSocialLink.objects.filter(is_active=True),
        "header_logo_url": header_light_url or header_dark_url,
        "header_logo_dark_url": header_dark_url or header_light_url,
        "footer_logo_url": footer_light_url or footer_dark_url,
        "footer_logo_dark_url": footer_dark_url or footer_light_url,
        "loader_seasonal_message": seasonal,
        "seasonal_special_page": special_page,
        "pwa_icon_180_url": static(
            f"main/img/pwa-icon{environment_suffix}-180.png"
        ),
    }
