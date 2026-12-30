import io
import zipfile

from django.shortcuts import render, get_object_or_404, redirect
from django.core.paginator import Paginator

from django.http import FileResponse, Http404
from django.urls import reverse
from accounts.audience import can_view, is_club_editor, is_club_member, visible_audiences
from accounts.decorators import club_editor_required
from .forms import NewsForm
from .models import CalendarPDF, FestivalYear, Pickup, News, SitePage, SpecialPage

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
    festival = (
        FestivalYear.objects.filter(is_published=True).order_by("-year").first()
    )
    return render(
        request, "main/special_pages.html", {"pages": pages, "festival": festival}
    )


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


# 文化祭特設ページ（2026-12-30）。年度・番組・タイムテーブル・写真・Q&Aを
# 全部DB（admin）で登録する。公開中の年度だけを表示し、未登録セクションは出さない。
def _published_festivals():
    return FestivalYear.objects.filter(is_published=True)


def _minutes(value):
    return value.hour * 60 + value.minute


def _clock(value):
    return f"{value.hour}:{value.minute:02d}"


def _timetable_venues(festival):
    """場所ごとに1日目・2日目の時間軸ブロックを組み立てる。

    時間軸の範囲は、日ごとに登録された開催時刻（両日分）と場所内の全項目を
    合わせて決め、1時間単位に切り上げる。開催時刻が登録されていれば、
    項目が1件も無くてもその範囲のタイムテーブルを表示する。
    各日の列では、その日の開催時間外の部分を網掛けで示す。
    重なる項目は列（lane）に分けて横並びにする。
    """
    items = list(
        festival.timetable_items.select_related("venue", "program").order_by(
            "venue__order", "venue__pk", "day", "start_time", "order", "pk"
        )
    )
    event_hours = {day: festival.event_hours(day) for day in (1, 2)}
    venues = []
    for item in items:
        if not venues or venues[-1]["venue"].pk != item.venue_id:
            venues.append({"venue": item.venue, "items": []})
        venues[-1]["items"].append(item)
    if not venues:
        if not any(event_hours.values()):
            return []
        # 項目は無いが開催時刻がある場合は、場所なしで1枚だけ表示する
        venues = [{"venue": None, "items": []}]

    scale = 0.11  # rem / 分（1時間 = 6.6rem）
    for group in venues:
        starts = [_minutes(item.start_time) for item in group["items"]]
        ends = [_minutes(item.end_time) for item in group["items"]]
        for hours in event_hours.values():
            if hours:
                starts.append(_minutes(hours[0]))
                ends.append(_minutes(hours[1]))
        range_start = min(starts) // 60 * 60
        range_end = -(-max(ends) // 60) * 60
        if range_end <= range_start:
            range_end = range_start + 60
        group["height"] = f"{(range_end - range_start) * scale:.2f}rem"
        group["hours"] = [
            {
                "label": f"{minute // 60}:00",
                "top": f"{(minute - range_start) * scale:.2f}rem",
            }
            for minute in range(range_start, range_end + 1, 60)
        ]
        days = []
        for day, label, date_label in (
            (1, "1日目", festival.day1_label),
            (2, "2日目", festival.day2_label),
        ):
            day_items = [item for item in group["items"] if item.day == day]
            hours = event_hours[day]
            if not day_items and not hours:
                continue
            # 重なりを列に分ける（区間スケジューリング）
            lane_ends = []
            placed = []
            for item in day_items:
                start, end = _minutes(item.start_time), _minutes(item.end_time)
                lane = next(
                    (i for i, lane_end in enumerate(lane_ends) if lane_end <= start),
                    None,
                )
                if lane is None:
                    lane = len(lane_ends)
                    lane_ends.append(end)
                else:
                    lane_ends[lane] = end
                placed.append([item, start, end, lane, 1])
            # 重なりの塊ごとに列数を数え、幅を決める
            cluster = []
            cluster_end = None
            for entry in placed + [None]:
                if entry is not None and cluster and entry[1] < cluster_end:
                    cluster.append(entry)
                    cluster_end = max(cluster_end, entry[2])
                    continue
                if cluster:
                    lane_count = max(e[3] for e in cluster) + 1
                    for e in cluster:
                        e[4] = lane_count
                cluster = [entry] if entry is not None else []
                cluster_end = entry[2] if entry is not None else None
            blocks = []
            for item, start, end, lane, lane_count in placed:
                width = 100 / lane_count
                blocks.append(
                    {
                        "item": item,
                        "time_label": (
                            f"{item.start_time:%H:%M}–{item.end_time:%H:%M}"
                        ),
                        "top": f"{(start - range_start) * scale:.2f}rem",
                        "height": f"{max((end - start) * scale, 0):.2f}rem",
                        "left": f"{lane * width:.2f}%",
                        "width": f"{width:.2f}%",
                    }
                )
            # その日の開催時間外（軸のうち開催時刻の前後）を網掛けにする
            off_hours = []
            if hours:
                event_start, event_end = _minutes(hours[0]), _minutes(hours[1])
                for seg_start, seg_end in (
                    (range_start, event_start),
                    (event_end, range_end),
                ):
                    if seg_end > seg_start:
                        off_hours.append(
                            {
                                "top": f"{(seg_start - range_start) * scale:.2f}rem",
                                "height": f"{(seg_end - seg_start) * scale:.2f}rem",
                            }
                        )
            days.append(
                {
                    "day": day,
                    "label": label,
                    "date_label": date_label,
                    "event_label": (
                        f"{_clock(hours[0])}–{_clock(hours[1])}" if hours else ""
                    ),
                    "off_hours": off_hours,
                    "blocks": blocks,
                }
            )
        group["days"] = days
        del group["items"]
    return venues


def festival_latest(request):
    festival = _published_festivals().order_by("-year").first()
    if festival is None:
        raise Http404
    return redirect("main:festival_year", year=festival.year)


def festival_year(request, year):
    festival = get_object_or_404(_published_festivals(), year=year)
    return render(
        request,
        "main/festival/year.html",
        {
            "festival": festival,
            "works": festival.works.filter(is_published=True).select_related("venue"),
            "timetable_venues": _timetable_venues(festival),
            "photos": festival.photos.all(),
            "qa_items": festival.qa_items.all(),
            "festival_years": _published_festivals().order_by("-year"),
        },
    )


def festival_work(request, year, slug):
    festival = get_object_or_404(_published_festivals(), year=year)
    work = get_object_or_404(
        festival.works.filter(is_published=True).select_related("venue"), slug=slug
    )
    # 動画の選択肢はログインした放送部員にだけ出す。Video Archive自体が
    # 部内のみ閲覧可のため、ログインした部外の人にも出さない。
    # 公開（is_active）でない動画は、編集担当（スーパーユーザー）以外には出さない。
    videos = []
    if is_club_member(request.user):
        videos = work.videos.select_related("group")
        if not is_club_editor(request.user):
            videos = videos.filter(is_active=True)
        videos = list(videos)
    return render(
        request,
        "main/festival/work.html",
        {"festival": festival, "work": work, "videos": videos},
    )


# VIページはDB管理版ビューを使う（2026-12-21）
from .vi_views import vi, vi_download_zip  # noqa: E402,F401,F811