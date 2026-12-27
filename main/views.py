import io
import zipfile

from django.shortcuts import render, get_object_or_404, redirect
from django.core.paginator import Paginator

from django.http import FileResponse, Http404
from django.urls import reverse
from accounts.audience import can_view, is_club_editor, is_club_member, visible_audiences
from accounts.decorators import club_editor_required
from .forms import NewsForm
from .models import CalendarPDF, Pickup, News, SitePage, SpecialPage

APPS = [
    {
        "title": "Manual",
        "description": "部内向けの手順書・資料",
        "url_name": "manuals:manual_list",
    },
    {
        "title": "Video Archive",
        "description": "過去の動画アーカイブ",
        "url_name": "archive:video_list",
    },
    {
        "title": "Schedule",
        "description": "部活の予定・担当・出欠",
        "url_name": "schedule:calendar",
    },
    {
        "title": "Equipment",
        "description": "機材・備品の管理",
        "url_name": "equipment:dashboard",
    },
    {
        "title": "Revise",
        "description": "原稿の投稿と添削",
        "url_name": "revise:index",
    },
    {
        "title": "Documents",
        "description": "文書の作成・共有",
        "url_name": "documents:document_list",
    },
    {
        "title": "Places",
        "description": "場所マスターの管理(予定・機材の保管場所)",
        "url_name": "places:list",
        "editor_only": True,
    },
    {
        "title": "Roll",
        "description": "校内名簿・部員・役職の管理",
        "url_name": "roll:list",
        "editor_only": True,
    },
]


def _visible_news(user):
    """user の立場(校外・部外・部内)で見てよいお知らせ。非公開のものは編集担当だけに見せる。"""
    news = News.objects.filter(visibility__in=visible_audiences(user))
    if not is_club_editor(user):
        news = news.filter(is_active=True)
    return news


def index(request):
    pickups = Pickup.objects.filter(is_active=True)
    news = _visible_news(request.user).order_by("-date")[:5]
    apps = _visible_apps(request.user)
    return render(
        request,
        "main/index.html",
        {
            "pickups": pickups,
            "news": news,
            "apps": apps,
        },
    )


def _visible_apps(user):
    # Apps はどれも部内専用。部員にだけ並べ、管理系は編集担当にだけ見せる。
    return [
        {**app, "url": reverse(app["url_name"])}
        for app in APPS
        if is_club_member(user)
        and (not app.get("editor_only") or is_club_editor(user))
    ]


def about(request):
    return render(request, "main/about.html", {"apps": _visible_apps(request.user)})


def vi(request):
    return render(request, "main/vi.html")


def site_page(request, slug):
    page = get_object_or_404(SitePage, slug=slug)
    return render(request, "main/site_page.html", {"page": page})


def special_pages(request):
    pages = SpecialPage.objects.filter(is_active=True)
    return render(request, "main/special_pages.html", {"pages": pages})


def special_page_detail(request, slug):
    page = get_object_or_404(SpecialPage, slug=slug, is_active=True)
    calendar_years = []
    if page.slug == "calendar":
        calendar_pdfs = CalendarPDF.objects.order_by("-year", "month")
        for calendar_pdf in calendar_pdfs:
            if not calendar_years or calendar_years[-1]["year"] != calendar_pdf.year:
                calendar_years.append({"year": calendar_pdf.year, "pdfs": []})
            calendar_years[-1]["pdfs"].append(calendar_pdf)
    return render(
        request,
        "main/special_page_detail.html",
        {"page": page, "calendar_years": calendar_years},
    )


def special_page_download(request, slug):
    if slug == "calendar":
        raise Http404
    page = get_object_or_404(
        SpecialPage.objects.exclude(pdf=""), slug=slug, is_active=True
    )
    return FileResponse(
        page.pdf.open("rb"),
        as_attachment=True,
        filename=page.pdf_filename,
        content_type="application/pdf",
    )


def calendar_pdf_download(request, year, month):
    get_object_or_404(SpecialPage, slug="calendar", is_active=True)
    calendar_pdf = get_object_or_404(
        CalendarPDF, year=year, month=month
    )
    return FileResponse(
        calendar_pdf.pdf.open("rb"),
        as_attachment=True,
        filename=calendar_pdf.pdf_filename,
        content_type="application/pdf",
    )


def calendar_year_download(request, year):
    get_object_or_404(SpecialPage, slug="calendar", is_active=True)
    calendar_pdfs = CalendarPDF.objects.filter(year=year).order_by("month")
    if not calendar_pdfs.exists():
        raise Http404

    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for calendar_pdf in calendar_pdfs:
            with calendar_pdf.pdf.open("rb") as pdf_file:
                archive.writestr(
                    f"{calendar_pdf.month:02d}-{calendar_pdf.pdf_filename}",
                    pdf_file.read(),
                )
    archive_buffer.seek(0)
    return FileResponse(
        archive_buffer,
        as_attachment=True,
        filename=f"calendar-{year}.zip",
        content_type="application/zip",
    )


def news_all(request):
    news_list = _visible_news(request.user).order_by("-date")
    paginator = Paginator(news_list, 20)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    return render(
        request,
        "main/news_all.html",
        {
            "news_list": page_obj,
            "page_obj": page_obj,
        },
    )


def news_detail(request, pk):
    news = get_object_or_404(News, pk=pk)
    if not news.is_active and not is_club_editor(request.user):
        raise Http404
    if not can_view(request.user, news.visibility):
        # 未ログインならログインを促す。ログイン済みで見られない(部外の人が部内向けを
        # 開いた)場合は、記事があること自体を伏せる。
        if not request.user.is_authenticated:
            return redirect("accounts:login")
        raise Http404
    return render(
        request,
        "main/news_detail.html",
        {
            "news": news,
        },
    )


@club_editor_required
def news_create(request):
    if request.method == "POST":
        form = NewsForm(request.POST, request.FILES)
        if form.is_valid():
            news = form.save()
            return redirect("main:news_detail", pk=news.pk)
    else:
        form = NewsForm()

    return render(request, "main/news_form.html", {"form": form, "news": None})


@club_editor_required
def news_edit(request, pk):
    news = get_object_or_404(News, pk=pk)

    if request.method == "POST":
        form = NewsForm(request.POST, request.FILES, instance=news)
        if form.is_valid():
            form.save()
            return redirect("main:news_detail", pk=news.pk)
    else:
        form = NewsForm(instance=news)

    return render(request, "main/news_form.html", {"form": form, "news": news})


# VIページはDB管理版ビューを使う（2026-12-21）
from .vi_views import vi, vi_download_zip  # noqa: E402,F401,F811