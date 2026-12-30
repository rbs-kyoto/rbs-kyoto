from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from archive.models import Video
from roll.models import RosterEntry

from .models import (
    FestivalQA,
    FestivalTimetableItem,
    FestivalVenue,
    FestivalWork,
    FestivalYear,
)


class FestivalTests(TestCase):
    def setUp(self):
        self.festival = FestivalYear.objects.create(
            year=2026,
            title="2026年度 文化祭特設ページ",
            hero_image="festival/hero/2026.png",
            hero_alt="2026年度 文化祭",
            theme_title="展示テーマ（仮）",
            festival_site_url="https://example.com/festival/",
            is_published=True,
        )
        self.work = FestivalWork.objects.create(
            festival=self.festival, slug="work-1", title="番組タイトル（仮）"
        )
        self.venue_a = FestivalVenue.objects.get(name="視聴覚教室")
        self.venue_b = FestivalVenue.objects.get(name="ウッドデッキ")

    def _item(self, venue, day=1, start=time(10, 0), end=time(10, 30), title="上映（仮）", program=None):
        return FestivalTimetableItem.objects.create(
            festival=self.festival,
            venue=venue,
            day=day,
            start_time=start,
            end_time=end,
            title=title,
            program=program,
        )

    def test_latest_redirects_to_newest_published_year(self):
        FestivalYear.objects.create(
            year=2027, title="2027年度", is_published=False
        )
        response = self.client.get(reverse("main:festival_latest"))
        self.assertRedirects(
            response, reverse("main:festival_year", kwargs={"year": 2026})
        )

    def test_latest_404_when_no_published_year(self):
        self.festival.is_published = False
        self.festival.save()
        response = self.client.get(reverse("main:festival_latest"))
        self.assertEqual(response.status_code, 404)

    def test_year_page_shows_hero_theme_and_guide(self):
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "festival/hero/2026.png")
        self.assertContains(response, "Exhibition Theme")
        self.assertContains(response, "展示テーマ（仮）")
        self.assertContains(response, "https://example.com/festival/")
        # 未登録セクションは見出しごと出さない
        self.assertNotContains(response, 'id="timetable"')
        self.assertNotContains(response, 'id="qa"')

    def test_theme_image_replaces_theme_text(self):
        self.festival.theme_image = "festival/theme/theme.png"
        self.festival.theme_image_alt = "展示テーマ画像（仮）"
        self.festival.theme_body = "説明文（仮）"
        self.festival.save()
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertContains(response, "Exhibition Theme")
        self.assertContains(response, "festival/theme/theme.png")
        self.assertContains(response, 'alt="展示テーマ画像（仮）"')
        # 画像がある間はテーマの文字・説明は出さない
        self.assertNotContains(response, "展示テーマ（仮）")
        self.assertNotContains(response, "説明文（仮）")

    def test_theme_image_alt_falls_back_to_theme_title(self):
        self.festival.theme_image = "festival/theme/theme.png"
        self.festival.save()
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertContains(response, 'alt="展示テーマ（仮）"')

    def test_theme_section_hidden_without_text_or_image(self):
        self.festival.theme_title = ""
        self.festival.theme_body = ""
        self.festival.save()
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertNotContains(response, 'id="theme"')

    def test_year_page_shows_registered_sections(self):
        self._item(self.venue_a)
        FestivalQA.objects.create(
            festival=self.festival, question="質問（仮）", answer="回答（仮）"
        )
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertContains(response, 'id="timetable"')
        self.assertContains(response, 'id="qa"')

    def test_timetable_split_by_day_with_labels(self):
        self.festival.day1_label = "11月14日（土）"
        self.festival.save()
        self._item(self.venue_a, day=1, title="1日目プログラム（仮）")
        self._item(self.venue_a, day=2, title="2日目プログラム（仮）")
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertContains(response, 'data-day="1"')
        self.assertContains(response, 'data-day="2"')
        self.assertContains(response, "1日目")
        self.assertContains(response, "11月14日（土）")
        self.assertContains(response, "2日目")
        self.assertContains(response, "1日目プログラム（仮）")
        self.assertContains(response, "2日目プログラム（仮）")
        # 1日目・2日目は表示上統合し、共通の時間軸は1本だけ
        html = response.content.decode()
        self.assertEqual(html.count('class="festival-timetable-chart"'), 1)
        self.assertEqual(html.count('class="festival-timetable-columns"'), 1)

    def test_timetable_single_day_has_no_empty_column(self):
        self._item(self.venue_a, day=2, title="2日目だけ（仮）")
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertContains(response, 'data-day="2"')
        self.assertNotContains(response, 'data-day="1"')

    def test_unpublished_and_unknown_year_404(self):
        FestivalYear.objects.create(
            year=2025, title="2025年度", is_published=False
        )
        for year in (2025, 1999):
            response = self.client.get(
                reverse("main:festival_year", kwargs={"year": year})
            )
            self.assertEqual(response.status_code, 404)

    def test_work_page(self):
        response = self.client.get(
            reverse(
                "main:festival_work", kwargs={"year": 2026, "slug": "work-1"}
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "番組タイトル（仮）")
        self.assertContains(response, "番組一覧へ戻る")

    def test_unpublished_and_unknown_work_404(self):
        FestivalWork.objects.create(
            festival=self.festival,
            slug="draft",
            title="下書き（仮）",
            is_published=False,
        )
        for slug in ("draft", "nope"):
            response = self.client.get(
                reverse(
                    "main:festival_work", kwargs={"year": 2026, "slug": slug}
                )
            )
            self.assertEqual(response.status_code, 404)

    def test_special_pages_card_only_when_published(self):
        response = self.client.get(reverse("main:special_pages"))
        self.assertContains(response, "文化祭特設ページ")
        self.festival.is_published = False
        self.festival.save()
        response = self.client.get(reverse("main:special_pages"))
        self.assertNotContains(response, "文化祭特設ページ")


    def test_venues_seeded_by_migration(self):
        self.assertEqual(
            list(FestivalVenue.objects.values_list("name", "location")),
            [("視聴覚教室", "本館4F"), ("ウッドデッキ", "本館1F")],
        )
        self.assertEqual(self.venue_a.display_name, "視聴覚教室（本館4F）")
        self.assertEqual(self.venue_b.display_name, "ウッドデッキ（本館1F）")

    def test_timetable_venue_switch_and_time_axis_blocks(self):
        self._item(self.venue_a, day=1, start=time(9, 30), end=time(10, 0), title="A1（仮）")
        self._item(self.venue_a, day=1, start=time(9, 45), end=time(11, 0), title="A重なり（仮）")
        self._item(self.venue_b, day=2, start=time(13, 0), end=time(13, 20), title="B2（仮）")
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        # 切替ボタンは項目のある場所だけ
        self.assertContains(response, "data-festival-venue-button")
        # 切替でずれないようパネルは重ね表示用の入れ物に入る
        self.assertContains(response, "festival-venue-panels")
        self.assertContains(response, "視聴覚教室（本館4F）")
        self.assertContains(response, "ウッドデッキ（本館1F）")
        # 開始・終了時刻のブロックと時間軸の目盛り
        self.assertContains(response, "festival-timetable-block")
        self.assertContains(response, "09:30–10:00")
        self.assertContains(response, "09:45–11:00")
        self.assertContains(response, "13:00–13:20")
        self.assertContains(response, "9:00")
        # 重なった項目は横に分かれる（左位置がずれる）
        self.assertContains(response, "left: calc(50.00%")

    def test_timetable_single_venue_has_no_switch(self):
        self._item(self.venue_b, day=1, title="デッキだけ（仮）")
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertNotContains(response, "data-festival-venue-button")
        self.assertContains(response, "ウッドデッキ（本館1F）")
        self.assertNotContains(response, "視聴覚教室（本館4F）")

    def test_timetable_end_must_be_after_start(self):
        item = FestivalTimetableItem(
            festival=self.festival,
            venue=self.venue_a,
            day=1,
            start_time=time(10, 0),
            end_time=time(10, 0),
            title="不正（仮）",
        )
        with self.assertRaises(ValidationError):
            item.full_clean()

    def test_work_venue_shown_on_card_and_page(self):
        self.work.venue = self.venue_b
        self.work.save()
        response = self.client.get(
            reverse("main:festival_year", kwargs={"year": 2026})
        )
        self.assertContains(response, "ウッドデッキ（本館1F）")
        response = self.client.get(
            reverse(
                "main:festival_work", kwargs={"year": 2026, "slug": "work-1"}
            )
        )
        self.assertContains(response, "ウッドデッキ（本館1F）")

    def _set_event_hours(self, day1=None, day2=None):
        if day1:
            self.festival.day1_start_time, self.festival.day1_end_time = day1
        if day2:
            self.festival.day2_start_time, self.festival.day2_end_time = day2
        self.festival.save()

    def test_event_hours_define_axis_range_and_heading(self):
        self._set_event_hours(day1=(time(9, 0), time(16, 0)), day2=(time(9, 0), time(16, 0)))
        self._item(self.venue_a, day=1, start=time(10, 0), end=time(10, 30))
        response = self.client.get(reverse("main:festival_year", kwargs={"year": 2026}))
        # 開催時刻が列見出しに出る
        self.assertContains(response, "festival-timetable-day__hours")
        self.assertContains(response, "9:00–16:00", count=2)
        # 軸は開催時刻分（9:00〜16:00の8目盛り）で、項目だけの範囲より広い
        html = response.content.decode()
        self.assertEqual(html.count('class="festival-timetable-hour"'), 8)
        self.assertContains(response, "<span>9:00</span>")
        self.assertContains(response, "<span>16:00</span>")
        # 両日とも開催時刻があるので、項目の無い2日目も列が出る
        self.assertContains(response, 'data-day="2"')

    def test_event_hours_differ_by_day_off_hours_shaded(self):
        self._set_event_hours(day1=(time(9, 0), time(16, 0)), day2=(time(9, 30), time(15, 0)))
        self._item(self.venue_a, day=1, start=time(10, 0), end=time(10, 30))
        self._item(self.venue_a, day=2, start=time(10, 0), end=time(10, 30))
        response = self.client.get(reverse("main:festival_year", kwargs={"year": 2026}))
        self.assertContains(response, "9:00–16:00")
        self.assertContains(response, "9:30–15:00")
        # 共有軸は早い方の開始〜遅い方の終了（9:00〜16:00）
        html = response.content.decode()
        self.assertEqual(html.count('class="festival-timetable-hour"'), 8)
        # 2日目は開始前（9:00–9:30）と終了後（15:00–16:00）の2区間が網掛け
        self.assertEqual(html.count("festival-timetable-offhours"), 2)

    def test_item_outside_event_hours_widens_axis(self):
        self._set_event_hours(day1=(time(10, 0), time(12, 0)))
        self._item(self.venue_a, day=1, start=time(9, 0), end=time(9, 30), title="早朝（仮）")
        response = self.client.get(reverse("main:festival_year", kwargs={"year": 2026}))
        # 項目が開催時刻の外でもブロックが切れないよう軸が広がる
        self.assertContains(response, "<span>9:00</span>")
        self.assertContains(response, "<span>12:00</span>")
        self.assertContains(response, "早朝（仮）")

    def test_timetable_shown_with_event_hours_even_without_items(self):
        self._set_event_hours(day1=(time(9, 0), time(16, 0)), day2=(time(9, 30), time(15, 0)))
        response = self.client.get(reverse("main:festival_year", kwargs={"year": 2026}))
        self.assertContains(response, 'id="timetable"')
        self.assertContains(response, 'data-day="1"')
        self.assertContains(response, 'data-day="2"')
        self.assertContains(response, "9:00–16:00")
        self.assertContains(response, "9:30–15:00")
        # 項目のある場所が無いので切替ボタンも場所名も出ない
        self.assertNotContains(response, "data-festival-venue-button")
        self.assertNotContains(response, "視聴覚教室（本館4F）")
        self.assertNotContains(response, "ウッドデッキ（本館1F）")

    def test_event_hours_validation(self):
        # 片方だけ入力は弾く
        self.festival.day1_start_time = time(9, 0)
        with self.assertRaises(ValidationError):
            self.festival.full_clean()
        # 終了が開始以前も弾く
        self.festival.day1_start_time = time(16, 0)
        self.festival.day1_end_time = time(9, 0)
        with self.assertRaises(ValidationError):
            self.festival.full_clean()
        self.festival.day1_end_time = time(16, 0)
        with self.assertRaises(ValidationError):
            self.festival.full_clean()
        # 両方そろって終了が後なら通る
        self.festival.day1_end_time = time(17, 0)
        self.festival.full_clean()


    def test_timetable_item_outside_event_hours_is_rejected(self):
        self._set_event_hours(day1=(time(9, 0), time(16, 0)))

        def make(day, start, end):
            return FestivalTimetableItem(festival=self.festival, venue=self.venue_a, day=day, start_time=start, end_time=end, title='範囲確認（仮）')

        with self.assertRaises(ValidationError) as ctx:
            make(1, time(8, 30), time(9, 30)).full_clean()
        self.assertIn('start_time', ctx.exception.message_dict)
        self.assertIn('09:00–16:00', str(ctx.exception))
        with self.assertRaises(ValidationError) as ctx:
            make(1, time(15, 30), time(16, 30)).full_clean()
        self.assertIn('end_time', ctx.exception.message_dict)
        make(1, time(9, 0), time(16, 0)).full_clean()
        make(2, time(8, 0), time(20, 0)).full_clean()
    def test_finished_banner_after_event_end(self):
        self.festival.day1_date = date(2026, 11, 14)
        self.festival.day2_date = date(2026, 11, 15)
        self.festival.day1_start_time = time(9, 0)
        self.festival.day1_end_time = time(16, 0)
        self.festival.day2_start_time = time(9, 30)
        self.festival.day2_end_time = time(15, 0)
        self.festival.save()
        tz = ZoneInfo("Asia/Tokyo")
        # 開催前・開催中（2日目の途中）は終了扱いにしない
        self.assertFalse(self.festival.is_finished(datetime(2026, 11, 13, 12, 0, tzinfo=tz)))
        self.assertFalse(self.festival.is_finished(datetime(2026, 11, 14, 17, 0, tzinfo=tz)))
        self.assertFalse(self.festival.is_finished(datetime(2026, 11, 15, 14, 0, tzinfo=tz)))
        # 2日目の開催終了時刻を過ぎたら終了
        self.assertTrue(self.festival.is_finished(datetime(2026, 11, 15, 15, 1, tzinfo=tz)))

    def test_finished_banner_shown_on_year_and_work_pages(self):
        self.festival.day2_date = date(2000, 1, 1)
        self.festival.save()
        banner = "すでに終了したイベントの情報を表示しています"
        self.assertContains(self.client.get("/festival/2026/"), banner)
        self.assertContains(self.client.get("/festival/2026/works/work-1/"), banner)

    def test_no_finished_banner_before_event_or_without_date(self):
        banner = "すでに終了したイベントの情報を表示しています"
        # 日付未登録では出ない
        self.assertFalse(self.festival.is_finished())
        self.assertNotContains(self.client.get("/festival/2026/"), banner)
        # 開催前（未来の日付）でも出ない
        self.festival.day1_date = date(2999, 1, 1)
        self.festival.day2_date = date(2999, 1, 2)
        self.festival.save()
        self.assertNotContains(self.client.get("/festival/2026/"), banner)
        self.assertNotContains(self.client.get("/festival/2026/works/work-1/"), banner)

    def test_finished_falls_back_to_day1_and_end_of_day(self):
        tz = ZoneInfo("Asia/Tokyo")
        # 2日目の日付が無ければ1日目で判定し、開催時刻未登録ならその日の終わりまで
        self.festival.day1_date = date(2026, 11, 14)
        self.assertFalse(self.festival.is_finished(datetime(2026, 11, 14, 23, 0, tzinfo=tz)))
        self.assertTrue(self.festival.is_finished(datetime(2026, 11, 15, 0, 1, tzinfo=tz)))

    def test_programs_heading(self):
        response = self.client.get(reverse("main:festival_year", kwargs={"year": 2026}))
        self.assertContains(response, ">Programs</h2>")
        self.assertNotContains(response, ">Works</h2>")

    def test_timetable_program_shows_name_and_link(self):
        self._item(self.venue_a, title="", program=self.work)
        response = self.client.get(reverse("main:festival_year", kwargs={"year": 2026}))
        html = response.content.decode()
        # 番組名がブロックに出て、番組個別ページへのリンクになる
        self.assertIn('class="festival-timetable-block is-link"', html)
        self.assertIn('href="/festival/2026/works/work-1/"', html)
        self.assertContains(response, "番組タイトル（仮）")

    def test_timetable_other_title_without_program(self):
        self._item(self.venue_a, title="開場（仮）")
        response = self.client.get(reverse("main:festival_year", kwargs={"year": 2026}))
        self.assertContains(response, "開場（仮）")
        self.assertNotContains(response, "festival-timetable-block is-link")

    def test_timetable_title_takes_priority_over_program_name(self):
        item = self._item(self.venue_a, title="表示名（仮）", program=self.work)
        self.assertEqual(item.display_title, "表示名（仮）")
        response = self.client.get(reverse("main:festival_year", kwargs={"year": 2026}))
        self.assertContains(response, "表示名（仮）")
        # リンク先は番組ページのまま
        self.assertContains(response, 'href="/festival/2026/works/work-1/"')

    def test_timetable_requires_program_or_other(self):
        item = FestivalTimetableItem(
            festival=self.festival,
            venue=self.venue_a,
            day=1,
            start_time=time(10, 0),
            end_time=time(10, 30),
            title="",
        )
        with self.assertRaises(ValidationError) as ctx:
            item.full_clean()
        self.assertIn("title", ctx.exception.message_dict)
        # 番組だけでも、その他だけでも通る
        item.program = self.work
        item.full_clean()
        item.program = None
        item.title = "その他（仮）"
        item.full_clean()

    def test_timetable_program_must_be_same_year(self):
        other_year = FestivalYear.objects.create(year=2025, title="2025年度")
        other_program = FestivalWork.objects.create(
            festival=other_year, slug="old", title="昨年度の番組（仮）"
        )
        item = FestivalTimetableItem(
            festival=self.festival,
            venue=self.venue_a,
            day=1,
            start_time=time(10, 0),
            end_time=time(10, 30),
            program=other_program,
        )
        with self.assertRaises(ValidationError) as ctx:
            item.full_clean()
        self.assertIn("program", ctx.exception.message_dict)


    def _attach_videos(self):
        videos = [
            Video.objects.create(
                title=f"動画{i}（仮）",
                url=f"https://www.youtube.com/watch?v={'a' * 10}{i}",
                order=i,
            )
            for i in (1, 2)
        ]
        self.work.videos.add(*videos)
        return videos

    def test_work_videos_hidden_from_anonymous_and_non_member(self):
        videos = self._attach_videos()
        url = "/festival/2026/works/work-1/"
        # 未ログインでは見出しごと出ない
        response = self.client.get(url)
        self.assertNotContains(response, ">Videos</h2>")
        for video in videos:
            self.assertNotContains(response, video.title)
        # ログインしていても放送部員でなければ出ない
        # （Video Archive自体が部内のみ閲覧可のため）
        get_user_model().objects.create_user(username="school-user")
        self.client.force_login(get_user_model().objects.get(username="school-user"))
        response = self.client.get(url)
        self.assertNotContains(response, ">Videos</h2>")
        for video in videos:
            self.assertNotContains(response, video.title)

    def test_work_videos_shown_to_club_member(self):
        videos = self._attach_videos()
        hidden = Video.objects.create(
            title="非公開の動画（仮）",
            url="https://www.youtube.com/watch?v=bbbbbbbbbb3",
            is_active=False,
        )
        self.work.videos.add(hidden)
        user = get_user_model().objects.create_user(username="club-user")
        RosterEntry.objects.create(name="部員（仮）", is_member=True, account=user)
        self.client.force_login(user)
        response = self.client.get("/festival/2026/works/work-1/")
        self.assertContains(response, ">Videos</h2>")
        for video in videos:
            self.assertContains(response, video.title)
            self.assertContains(response, f'href="/videos/{video.pk}/"')
        # 公開でない動画は編集担当以外には出ない
        self.assertNotContains(response, hidden.title)

    def test_work_without_videos_has_no_video_section(self):
        user = get_user_model().objects.create_superuser(username="editor-user")
        self.client.force_login(user)
        response = self.client.get("/festival/2026/works/work-1/")
        self.assertNotContains(response, ">Videos</h2>")
