"""VIページのビュー。DBに登録されたものだけを表示する。

未登録の項目・セクションは出さない（静的素材・仮置き文の
フォールバックなし）。テーブル未作成（migrate前）でも500にせず、
未登録として何も表示しない。
"""

import io
import zipfile

from django.db import DatabaseError
from django.http import Http404, HttpResponse
from django.shortcuts import render

from .vi_models import (
    VisualIdentityLogotype,
    VisualIdentityPage,
    VisualIdentityRule,
    download_filename,
    normalize_download_base,
)


def _page():
    try:
        return VisualIdentityPage.objects.filter(pk=1).first()
    except DatabaseError:
        return None


def _visible_logotypes():
    try:
        return list(VisualIdentityLogotype.objects.filter(is_visible=True))
    except DatabaseError:
        return []


def _visible_rules():
    try:
        return list(
            VisualIdentityRule.objects.filter(is_visible=True).values_list(
                "text", flat=True
            )
        )
    except DatabaseError:
        return []


def _file_url(field):
    return field.url if field else None


def _pair(light_field, dark_field):
    """ライト／ダークのどちらかだけ登録なら、登録分を両方で使う。"""
    light = _file_url(light_field)
    dark = _file_url(dark_field)
    return light or dark, dark or light


def _has_zip_assets(page, logotypes):
    return bool(
        logotypes
        or (
            page
            and (
                page.guideline_pdf
                or page.hero_logo_light
                or page.hero_logo_dark
            )
        )
    )


def vi(request):
    page = _page()
    hero_light, hero_dark = (
        _pair(page.hero_logo_light, page.hero_logo_dark) if page else (None, None)
    )
    logotypes = [
        {
            "name": item.name,
            "note": item.note,
            "light_url": item.image_light.url,
            "dark_url": item.image_dark.url if item.image_dark else item.image_light.url,
        }
        for item in _visible_logotypes()
    ]
    rules = _visible_rules()
    has_zip = _has_zip_assets(page, logotypes)

    intro = page.intro_text if page else ""
    guideline_pdf_url = _file_url(page.guideline_pdf) if page else None
    guideline_pdf_download_name = (
        download_filename(
            page.guideline_download_name, page.guideline_pdf.name, default="guideline"
        )
        if page and page.guideline_pdf and normalize_download_base(page.guideline_download_name)
        else None
    )
    guideline_text = page.guideline_text if page else ""
    application_url = page.application_url if page else ""
    application_text = page.application_text if page else ""

    # 中身のあるセクションだけに、欠けのない番号を振る
    sections = []
    if guideline_text or guideline_pdf_url or has_zip:
        sections.append("guidelines")
    if logotypes:
        sections.append("logotype")
    if rules:
        sections.append("rules")
    if application_text or application_url:
        sections.append("application")
    numbers = {name: f"{index:02d}" for index, name in enumerate(sections, start=1)}

    context = {
        "vi_intro": intro,
        "vi_hero_light_url": hero_light,
        "vi_hero_dark_url": hero_dark,
        "vi_has_hero": bool(intro or hero_light),
        "vi_guideline_pdf_url": guideline_pdf_url,
        "vi_guideline_pdf_download_name": guideline_pdf_download_name,
        "vi_guideline_text": guideline_text,
        "vi_has_zip": has_zip,
        "vi_application_url": application_url,
        "vi_application_text": application_text,
        "vi_logotypes": logotypes,
        "vi_rules": rules,
        "vi_section_numbers": numbers,
    }
    return render(request, "main/vi.html", context)


def _zip_entries():
    """ZIPに入れる (アーカイブ内パス, 読み出し関数) の一覧。DB登録分だけ。

    ファイル名は admin の「ダウンロードファイル名（拡張子なし）」指定を
    基底にし、-light/-dark と拡張子を自動で付ける。未指定は固定形式名。
    ダーク用が未登録（ライト用で代用）の場合は重複させない。
    非表示のロゴタイプは入れない。同名が衝突したら -2, -3… を付ける。
    """
    page = _page()
    entries = []
    used = set()

    def add_field(arcname, field):
        if not field:
            return
        if arcname in used:
            stem, dot, ext = arcname.rpartition(".")
            number = 2
            while f"{stem}-{number}.{ext}" in used:
                number += 1
            arcname = f"{stem}-{number}.{ext}" if dot else f"{arcname}-{number}"
        used.add(arcname)
        entries.append((arcname, lambda f=field: f.open("rb").read()))

    if page and page.guideline_pdf:
        name = download_filename(
            page.guideline_download_name, page.guideline_pdf.name, default="guideline"
        )
        add_field(f"rbs-vi/guidelines/{name}", page.guideline_pdf)

    if page and page.hero_logo_light:
        name = download_filename(
            page.hero_download_name, page.hero_logo_light.name, "light", default="logo"
        )
        add_field(f"rbs-vi/hero/{name}", page.hero_logo_light)
    if page and page.hero_logo_dark:
        name = download_filename(
            page.hero_download_name, page.hero_logo_dark.name, "dark", default="logo"
        )
        add_field(f"rbs-vi/hero/{name}", page.hero_logo_dark)

    for index, item in enumerate(_visible_logotypes(), start=1):
        name = download_filename(
            item.download_name, item.image_light.name, "light", default=f"{index:02d}"
        )
        add_field(f"rbs-vi/logotypes/{name}", item.image_light)
        if item.image_dark:
            name = download_filename(
                item.download_name, item.image_dark.name, "dark", default=f"{index:02d}"
            )
            add_field(f"rbs-vi/logotypes/{name}", item.image_dark)
    return entries


def vi_download_zip(request):
    """DB登録済みのVI素材一式をその場でZIPにまとめて配る。

    入れる素材が無ければ空ZIPを配らず404にする。
    """
    files = []
    for arcname, read in _zip_entries():
        try:
            files.append((arcname, read()))
        except (FileNotFoundError, OSError):
            continue
    if not files:
        raise Http404("ダウンロードできるVI素材が登録されていません。")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for arcname, data in files:
            archive.writestr(arcname, data)
    response = HttpResponse(buffer.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = 'attachment; filename="rbs-vi.zip"'
    return response
