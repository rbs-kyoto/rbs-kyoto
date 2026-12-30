"""srcset テンプレートタグ。

    {% load responsive_images %}
    <img src="{{ photo.image.url }}" srcset="{% srcset photo.image %}"
         sizes="(max-width: 768px) 100vw, 1200px" loading="lazy">

バリアント生成（make_variants）済みの画像にだけ使う。
"""
from django import template

from responsive_images.variants import srcset_for_url

register = template.Library()


@register.simple_tag
def srcset(image_field):
    if not image_field:
        return ""
    width = None
    try:
        width = image_field.width
    except Exception:
        pass
    return srcset_for_url(image_field.url, original_width=width)
