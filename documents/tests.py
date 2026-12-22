import io
import json

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.testing import make_member

from .content import document_to_markdown, markdown_to_document
from .models import (
    CompileJob,
    Document,
    DocumentAttachment,
    DocumentImage,
    DocumentShare,
    Folder,
    FolderShare,
    Permission,
    SharedAsset,
)

User = get_user_model()


def body_json(*paragraphs):
    return json.dumps(
        {
            "type": "doc",
            "content": [
                {
                    "type": "paragraph",
                    "content": [{"type": "text", "text": text}],
                }
                for text in paragraphs
            ],
        }
    )


class DocumentPhase1Tests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner")
        self.viewer = User.objects.create_user(username="viewer")
        self.editor = User.objects.create_user(username="editor")
        self.other = User.objects.create_user(username="other")
        for user in (self.owner, self.viewer, self.editor, self.other):
            make_member(user)
        self.private_doc = Document.objects.create(
            title="下書き", owner=self.owner, content="秘密のメモ"
        )
        self.club_view_doc = Document.objects.create(
            title="議事録",
            owner=self.owner,
            club_permission=Permission.VIEW,
        )
        self.club_edit_doc = Document.objects.create(
            title="当番表",
            owner=self.owner,
            club_permission=Permission.EDIT,
        )

    def test_list_shows_own_and_club_documents(self):
        self.client.force_login(self.other)
        response = self.client.get(reverse("documents:document_list"))
        self.assertContains(response, "議事録")
        self.assertContains(response, "当番表")
        self.assertNotContains(response, "下書き")

    def test_private_document_is_hidden_from_others(self):
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("documents:document_detail", args=[self.private_doc.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_club_view_document_is_not_editable(self):
        self.client.force_login(self.other)
        response = self.client.post(
            reverse("documents:document_edit", args=[self.club_view_doc.pk]),
            {"title": "改ざん", "content": "本文"},
        )
        self.assertEqual(response.status_code, 404)
        self.club_view_doc.refresh_from_db()
        self.assertEqual(self.club_view_doc.title, "議事録")

    def test_club_edit_document_is_editable_by_members(self):
        self.client.force_login(self.other)
        response = self.client.post(
            reverse("documents:document_edit", args=[self.club_edit_doc.pk]),
            {"title": "当番表（改）", "content_json": body_json("新しい本文")},
        )
        self.assertEqual(response.status_code, 302)
        self.club_edit_doc.refresh_from_db()
        self.assertEqual(self.club_edit_doc.title, "当番表（改）")
        self.assertEqual(self.club_edit_doc.last_editor, self.other)
        self.assertIn("新しい本文", self.club_edit_doc.content)
        self.assertEqual(
            self.club_edit_doc.content_json["content"][0]["type"], "paragraph"
        )

    def test_direct_share_view_and_edit(self):
        DocumentShare.objects.create(
            document=self.private_doc,
            user=self.viewer,
            permission=Permission.VIEW,
        )
        DocumentShare.objects.create(
            document=self.private_doc,
            user=self.editor,
            permission=Permission.EDIT,
        )
        self.client.force_login(self.viewer)
        response = self.client.get(
            reverse("documents:document_detail", args=[self.private_doc.pk])
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("documents:document_edit", args=[self.private_doc.pk]),
            {"title": "改ざん", "content": "x"},
        )
        self.assertEqual(response.status_code, 404)

        self.client.force_login(self.editor)
        response = self.client.post(
            reverse("documents:document_edit", args=[self.private_doc.pk]),
            {"title": "下書き（改）", "content_json": body_json("編集した")},
        )
        self.assertEqual(response.status_code, 302)

    def test_only_owner_can_share_and_delete(self):
        DocumentShare.objects.create(
            document=self.private_doc,
            user=self.editor,
            permission=Permission.EDIT,
        )
        self.client.force_login(self.editor)
        for name in ("documents:document_share", "documents:document_delete"):
            response = self.client.post(
                reverse(name, args=[self.private_doc.pk])
            )
            self.assertEqual(response.status_code, 404, name)
        self.assertTrue(Document.objects.filter(pk=self.private_doc.pk).exists())

    def test_share_screen_saves_permissions(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("documents:document_share", args=[self.private_doc.pk]),
            {
                "club_permission": "view",
                f"permission_{self.viewer.pk}": "edit",
                f"permission_{self.other.pk}": "none",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.private_doc.refresh_from_db()
        self.assertEqual(self.private_doc.club_permission, Permission.VIEW)
        self.assertEqual(
            self.private_doc.effective_permission(self.viewer), Permission.EDIT
        )
        self.assertEqual(
            self.private_doc.effective_permission(self.other), Permission.VIEW
        )

    def test_folder_share_is_inherited_and_direct_share_survives(self):
        folder = Folder.objects.create(name="体育祭", owner=self.owner)
        self.private_doc.folder = folder
        self.private_doc.save()
        FolderShare.objects.create(
            folder=folder, user=self.viewer, permission=Permission.VIEW
        )
        DocumentShare.objects.create(
            document=self.private_doc,
            user=self.viewer,
            permission=Permission.EDIT,
        )
        # フォルダ継承だけでも見える
        self.client.force_login(self.viewer)
        response = self.client.get(
            reverse("documents:document_detail", args=[self.private_doc.pk])
        )
        self.assertEqual(response.status_code, 200)
        # フォルダ共有を外しても直接共有（編集）が残る
        FolderShare.objects.all().delete()
        self.private_doc.refresh_from_db()
        self.assertEqual(
            self.private_doc.effective_permission(self.viewer), Permission.EDIT
        )
        # 直接共有も外すと見えなくなる
        DocumentShare.objects.all().delete()
        self.assertIsNone(self.private_doc.effective_permission(self.viewer))

    def test_folder_club_permission_and_filter(self):
        folder = Folder.objects.create(
            name="共有フォルダ",
            owner=self.owner,
            club_permission=Permission.VIEW,
        )
        Document.objects.create(title="フォルダ内文書", owner=self.owner, folder=folder)
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("documents:document_list") + f"?folder={folder.pk}"
        )
        self.assertContains(response, "フォルダ内文書")
        self.assertNotContains(response, "議事録")

    def test_create_defaults_to_private_with_tags(self):
        self.client.force_login(self.owner)
        self.client.post(
            reverse("documents:document_create"),
            {
                "title": "新規",
                "content_json": body_json("メモ本文"),
                "tags": "議事録, 体育祭",
            },
        )
        document = Document.objects.get(title="新規")
        self.assertEqual(document.club_permission, Permission.NONE)
        self.assertEqual(document.owner, self.owner)
        self.assertEqual(
            sorted(tag.name for tag in document.tags.all()), ["体育祭", "議事録"]
        )
        # タグと本文で検索できる
        response = self.client.get(reverse("documents:document_list") + "?q=体育祭")
        self.assertContains(response, "新規")
        response = self.client.get(reverse("documents:document_list") + "?q=メモ本文")
        self.assertContains(response, "新規")

    def test_cannot_place_document_in_uneditable_folder(self):
        folder = Folder.objects.create(name="他人のフォルダ", owner=self.other)
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("documents:document_create"),
            {"title": "新規", "content_json": body_json("x"), "folder": folder.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Document.objects.filter(title="新規").exists())

    def test_export_and_print(self):
        document = Document.objects.create(
            title="書き出し",
            owner=self.owner,
            club_permission=Permission.VIEW,
            content_json=markdown_to_document("# 見出し\n\n**太字**の本文"),
        )
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("documents:document_export", args=[document.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertContains(response, "# 書き出し")
        self.assertContains(response, "**太字**の本文")
        response = self.client.get(
            reverse("documents:document_print", args=[document.pk])
        )
        self.assertContains(response, "<strong>太字</strong>")

    def test_legacy_markdown_is_rendered(self):
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("documents:document_detail", args=[self.private_doc.pk])
        )
        self.assertContains(response, "秘密のメモ")


@override_settings()
class DocumentImageTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner")
        self.other = User.objects.create_user(username="other")
        make_member(self.owner)
        make_member(self.other)
        self.document = Document.objects.create(title="画像入り", owner=self.owner)

    def _png(self):
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), "red").save(buffer, format="PNG")
        return SimpleUploadedFile(
            "photo.png", buffer.getvalue(), content_type="image/png"
        )

    def test_image_upload_and_permission(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("documents:image_upload"),
            {"image": self._png(), "document_id": self.document.pk},
        )
        self.assertEqual(response.status_code, 200)
        image_id = response.json()["id"]
        image = DocumentImage.objects.get(pk=image_id)
        self.assertEqual(image.document, self.document)
        self.addCleanup(image.image.delete, save=False)

        # 作成者は見える
        response = self.client.get(reverse("documents:image_serve", args=[image_id]))
        self.assertEqual(response.status_code, 200)
        b"".join(response.streaming_content)

        # 共有されていない部員には見えない
        self.client.force_login(self.other)
        response = self.client.get(reverse("documents:image_serve", args=[image_id]))
        self.assertEqual(response.status_code, 404)

        # 閲覧共有すると見える
        DocumentShare.objects.create(
            document=self.document, user=self.other, permission=Permission.VIEW
        )
        response = self.client.get(reverse("documents:image_serve", args=[image_id]))
        self.assertEqual(response.status_code, 200)
        b"".join(response.streaming_content)

    def test_image_upload_rejects_non_image(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("documents:image_upload"),
            {
                "image": SimpleUploadedFile(
                    "evil.png", b"not an image", content_type="image/png"
                ),
                "document_id": self.document.pk,
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_orphan_image_attaches_on_save(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("documents:image_upload"), {"image": self._png()}
        )
        image_id = response.json()["id"]
        image = DocumentImage.objects.get(pk=image_id)
        self.addCleanup(image.image.delete, save=False)
        self.assertIsNone(image.document)

        body = json.dumps(
            {
                "type": "doc",
                "content": [
                    {
                        "type": "image",
                        "attrs": {
                            "src": f"/documents/images/{image_id}/",
                            "alt": "",
                        },
                    }
                ],
            }
        )
        self.client.post(
            reverse("documents:document_create"),
            {"title": "新規画像文書", "content_json": body},
        )
        image.refresh_from_db()
        self.assertEqual(image.document.title, "新規画像文書")


class ContentConversionTests(TestCase):
    def test_markdown_round_trip(self):
        markdown = (
            "# 見出し\n\n"
            "**太字**と*斜体*と`コード`\n\n"
            "- 項目1\n- 項目2\n\n"
            "| 列1 | 列2 |\n| --- | --- |\n| あ | い |\n"
        )
        document = markdown_to_document(markdown)
        exported = document_to_markdown(document)
        self.assertIn("# 見出し", exported)
        self.assertIn("**太字**と*斜体*と`コード`", exported)
        self.assertIn("- 項目1", exported)
        self.assertIn("| 列1 | 列2 |", exported)
        self.assertIn("| あ | い |", exported)


class LatexDocumentTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="tex-owner")
        self.viewer = User.objects.create_user(username="tex-viewer")
        self.other = User.objects.create_user(username="tex-other")
        for user in (self.owner, self.viewer, self.other):
            make_member(user)
        self.source = (
            "\\documentclass{article}\n"
            "\\usepackage{xeCJK}\n"
            "\\begin{document}\n日本語の本文\n\\end{document}\n"
        )

    def _create_latex(self, **extra):
        data = {
            "title": "TeX文書",
            "kind": "latex",
            "latex_source": self.source,
            "tags": "tex",
        }
        data.update(extra)
        self.client.force_login(self.owner)
        response = self.client.post(reverse("documents:document_create"), data)
        self.assertEqual(response.status_code, 302)
        return Document.objects.get(title="TeX文書")

    def test_create_latex_document_is_private_and_searchable(self):
        document = self._create_latex()
        self.assertTrue(document.is_latex)
        self.assertEqual(document.latex_source, self.source)
        self.assertEqual(document.club_permission, Permission.NONE)
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("documents:document_detail", args=[document.pk])
        )
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("documents:document_list"), {"q": "日本語の本文"})
        self.assertContains(response, "TeX文書")

    def test_create_page_offers_kind_choice(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("documents:document_create"))
        self.assertContains(response, "プレーンテキスト")
        self.assertContains(response, "Markdown")
        self.assertContains(response, "LuaLaTeX")
        self.assertNotContains(response, " disabled")

    def test_edit_latex_source(self):
        document = self._create_latex()
        new_source = self.source.replace("日本語の本文", "書き換えた本文")
        response = self.client.post(
            reverse("documents:document_edit", args=[document.pk]),
            {"title": "TeX文書", "kind": "latex", "latex_source": new_source},
        )
        self.assertEqual(response.status_code, 302)
        document.refresh_from_db()
        self.assertTrue(document.is_latex)
        self.assertIn("書き換えた本文", document.latex_source)
        # TeXソースは Markdown 本文へコピーされない。
        self.assertEqual(document.content, "")
        self.assertEqual(document.content_json, {})
        self.assertNotIn("書き換えた本文", document.markdown_html)

    def test_edit_inherits_mode_and_ignores_posted_kind(self):
        document = self._create_latex()
        # 編集時に kind を送っても形式は変わらず、LuaLaTeX として保存される。
        response = self.client.post(
            reverse("documents:document_edit", args=[document.pk]),
            {"title": "TeX文書", "kind": "text", "plain_text": "ただのメモ",
             "latex_source": self.source},
        )
        self.assertEqual(response.status_code, 302)
        document.refresh_from_db()
        self.assertTrue(document.is_latex)
        self.assertEqual(document.latex_source, self.source)
        self.assertEqual(document.plain_text, "")
        # 編集画面では継承モード以外が disabled、継承モードが選択中。
        response = self.client.get(
            reverse("documents:document_edit", args=[document.pk])
        )
        html = response.content.decode()
        self.assertIn('data-mode="text" disabled', html)
        self.assertIn('data-mode="normal" disabled', html)
        self.assertIn('data-mode="latex" aria-pressed="true"', html)
        self.assertNotIn('data-mode="latex" disabled', html)

    def test_create_plain_text_document(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("documents:document_create"),
            {"title": "メモ文書", "kind": "text", "plain_text": "ただのメモ"},
        )
        self.assertEqual(response.status_code, 302)
        document = Document.objects.get(title="メモ文書")
        self.assertTrue(document.is_plain_text)
        response = self.client.get(
            reverse("documents:document_detail", args=[document.pk])
        )
        self.assertContains(response, "ただのメモ")
        self.assertContains(response, "テキスト書き出し")
        response = self.client.get(
            reverse("documents:document_export", args=[document.pk])
        )
        self.assertContains(response, "ただのメモ")
        self.assertIn(".txt", response["Content-Disposition"])
        response = self.client.get(
            reverse("documents:document_print", args=[document.pk])
        )
        self.assertContains(response, "ただのメモ")

    def test_edit_page_opens_in_current_mode_without_duplication(self):
        document = self._create_latex()
        response = self.client.get(
            reverse("documents:document_edit", args=[document.pk])
        )
        self.assertContains(response, 'value="latex"')
        self.assertContains(response, 'data-mode-field="latex"')
        # Markdown欄にTeXソースが複製されていない
        # （ソースは LuaLaTeX 欄に1回だけ出る）。
        self.assertEqual(
            response.content.decode().count("日本語の本文"), 1
        )

    def test_compile_success_saves_pdf_and_serves_by_permission(self):
        from unittest import mock

        from .tex import CompileResult

        document = self._create_latex()
        DocumentShare.objects.create(
            document=document, user=self.viewer, permission=Permission.VIEW
        )
        fake = CompileResult(
            ok=True, pdf=b"%PDF-1.4 fake", log="ok", engine="tectonic"
        )
        with mock.patch("documents.jobs.compile_latex", return_value=fake):
            response = self.client.post(
                reverse("documents:document_compile", args=[document.pk])
            )
            # 投入直後はまだコンパイルされていない（別ワーカー実行）。
            document.refresh_from_db()
            self.assertNotEqual(document.compile_status, "success")
            from .jobs import run_next_job

            run_next_job()
        self.assertEqual(response.status_code, 302)
        document.refresh_from_db()
        self.assertEqual(document.compile_status, "success")
        self.assertTrue(document.compiled_pdf)
        self.assertFalse(document.pdf_is_stale)

        self.client.force_login(self.viewer)
        response = self.client.get(
            reverse("documents:document_pdf", args=[document.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(
            response["Content-Disposition"].startswith("inline;")
        )
        self.assertEqual(response["X-Frame-Options"], "SAMEORIGIN")
        # ダウンロード指定では attachment になる。
        response = self.client.get(
            reverse("documents:document_pdf", args=[document.pk])
            + "?download=1"
        )
        self.assertTrue(
            response["Content-Disposition"].startswith("attachment;")
        )
        # 詳細画面は PDF.js 描画（canvas）＋キャッシュバスター付きで出す。
        # ブラウザ標準ビューワーのUIを出さないため object/iframe は使わない。
        response = self.client.get(
            reverse("documents:document_detail", args=[document.pk])
        )
        self.assertContains(response, "data-pdf-preview")
        self.assertContains(response, "documents_pdf_preview.js")
        self.assertNotContains(response, "<object")
        self.assertNotContains(response, "<iframe")
        self.assertContains(
            response,
            reverse("documents:document_pdf", args=[document.pk]) + "?v=",
        )
        self.assertContains(response, "PDFだけ表示")
        # PDFだけ表示の専用ページ（サイトのUIなし）も閲覧者が開ける。
        response = self.client.get(
            reverse("documents:document_preview", args=[document.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-pdf-preview")
        self.assertContains(
            response,
            reverse("documents:document_pdf", args=[document.pk]) + "?v=",
        )
        # 閲覧だけの人はコンパイルできない。
        response = self.client.post(
            reverse("documents:document_compile", args=[document.pk])
        )
        self.assertEqual(response.status_code, 404)

        self.client.force_login(self.other)
        response = self.client.get(
            reverse("documents:document_pdf", args=[document.pk])
        )
        self.assertEqual(response.status_code, 404)
        response = self.client.get(
            reverse("documents:document_preview", args=[document.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_preview_page_before_compile(self):
        document = self._create_latex()
        response = self.client.get(
            reverse("documents:document_preview", args=[document.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "まだコンパイルされていません")
        # 通常文書にはプレビュー専用ページはない。
        normal_doc = Document.objects.create(title="メモ", owner=self.owner)
        response = self.client.get(
            reverse("documents:document_preview", args=[normal_doc.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_compile_failure_records_log(self):
        from unittest import mock

        from .tex import CompileResult

        document = self._create_latex()
        fake = CompileResult(
            ok=False, log="! Undefined control sequence.", engine="tectonic",
            error="コンパイルに失敗しました。",
        )
        with mock.patch("documents.jobs.compile_latex", return_value=fake):
            self.client.post(reverse("documents:document_compile", args=[document.pk]))
            from .jobs import run_next_job

            run_next_job()
        document.refresh_from_db()
        self.assertEqual(document.compile_status, "error")
        self.assertIn("Undefined control sequence", document.compile_log)
        response = self.client.get(
            reverse("documents:document_detail", args=[document.pk])
        )
        self.assertContains(response, "コンパイルに失敗しました")

    def test_export_latex_source(self):
        document = self._create_latex()
        response = self.client.get(
            reverse("documents:document_export", args=[document.pk])
        )
        self.assertContains(response, "日本語の本文")
        self.assertIn(".tex", response["Content-Disposition"])

    def test_engine_compatibility(self):
        from . import tex

        self.assertEqual(
            tex._compatible_engines(self.source), ("tectonic", "xelatex")
        )
        self.assertEqual(
            tex._compatible_engines("\\documentclass{ltjsarticle}"),
            ("lualatex",),
        )
        self.assertEqual(
            tex._compatible_engines("\\documentclass{jsarticle}"), ()
        )
        result = tex.compile_latex("\\documentclass{jsarticle}\n")
        self.assertFalse(result.ok)
        self.assertIn("対応していません", result.error)


class DocumentAttachmentTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="font-owner")
        self.viewer = User.objects.create_user(username="font-viewer")
        self.editor = User.objects.create_user(username="font-editor")
        for user in (self.owner, self.viewer, self.editor):
            make_member(user)
        self.document = Document.objects.create(
            title="フォント文書",
            kind="latex",
            latex_source="\\documentclass{ltjsarticle}\n",
            owner=self.owner,
        )
        DocumentShare.objects.create(
            document=self.document, user=self.viewer, permission=Permission.VIEW
        )
        DocumentShare.objects.create(
            document=self.document, user=self.editor, permission=Permission.EDIT
        )

    def _font_file(self, name="MyFont.otf", payload=b"OTTO-fake-font-data"):
        return SimpleUploadedFile(name, payload, content_type="font/otf")

    def _upload(self, *files, user=None):
        self.client.force_login(user or self.owner)
        return self.client.post(
            reverse("documents:attachment_upload", args=[self.document.pk]),
            {"attachments": list(files)},
        )

    def test_upload_multiple_fonts_and_list_on_detail(self):
        response = self._upload(
            self._font_file("Mincho.otf"),
            self._font_file("Gothic.ttf", b"\x00\x01\x00\x00fake"),
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.document.attachments.count(), 2)
        font = self.document.attachments.get(original_name="Mincho.otf")
        self.assertTrue(font.file.storage.exists(font.file.name))
        self.assertIn("documents/attachments/", font.file.name)
        self.assertTrue(font.sha256)

        response = self.client.get(
            reverse("documents:document_detail", args=[self.document.pk])
        )
        self.assertContains(response, "添付ファイル")
        self.assertContains(response, "Mincho.otf")
        self.assertContains(response, "Gothic.ttf")
        self.assertNotContains(response, "\\setmainjfont{ファイル名.otf}")

    def test_viewer_cannot_upload_or_delete_but_editor_can(self):
        self._upload(self._font_file())
        font = self.document.attachments.get()

        response = self._upload(self._font_file("Other.otf"), user=self.viewer)
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.viewer)
        response = self.client.post(
            reverse(
                "documents:attachment_delete", args=[self.document.pk, font.pk]
            )
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.document.attachments.count(), 1)
        # 閲覧者は名前は見えるが、添付・削除の操作は出ない。
        response = self.client.get(
            reverse("documents:document_detail", args=[self.document.pk])
        )
        self.assertContains(response, "MyFont.otf")
        self.assertNotContains(response, "添付する")

        response = self._upload(self._font_file("Editor.otf"), user=self.editor)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.document.attachments.count(), 2)

    def test_rejects_non_font_and_wrong_extension(self):
        response = self._upload(self._font_file("evil.otf", b"MZ-not-a-font"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("attachment_error=", response["Location"])
        self.assertEqual(self.document.attachments.count(), 0)

        response = self._upload(self._font_file("font.zip", b"OTTO-fake"))
        self.assertIn("attachment_error=", response["Location"])
        self.assertEqual(self.document.attachments.count(), 0)

    def test_same_name_overwrites(self):
        self._upload(self._font_file(payload=b"OTTO-first"))
        first = self.document.attachments.get()
        first_path = first.file.name
        self._upload(self._font_file(payload=b"OTTO-second-longer"))
        self.assertEqual(self.document.attachments.count(), 1)
        font = self.document.attachments.get()
        self.assertEqual(font.size_bytes, len(b"OTTO-second-longer"))
        self.assertFalse(font.file.storage.exists(first_path))
        self.assertTrue(font.file.storage.exists(font.file.name))

    def test_delete_font_removes_file(self):
        self._upload(self._font_file())
        font = self.document.attachments.get()
        path = font.file.name
        response = self.client.post(
            reverse(
                "documents:attachment_delete", args=[self.document.pk, font.pk]
            )
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.document.attachments.count(), 0)
        self.assertFalse(font.file.storage.exists(path))

    def test_document_delete_removes_font_files(self):
        self._upload(self._font_file())
        font = self.document.attachments.get()
        path = font.file.name
        storage = font.file.storage
        self.document.delete()
        self.assertFalse(storage.exists(path))

    def test_normal_document_cannot_take_fonts(self):
        normal = Document.objects.create(title="通常", owner=self.owner)
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("documents:attachment_upload", args=[normal.pk]),
            {"attachments": [self._font_file()]},
        )
        self.assertEqual(response.status_code, 404)

    def test_compile_passes_fonts_and_font_change_makes_pdf_stale(self):
        from unittest import mock

        from .tex import CompileResult

        self._upload(self._font_file())
        fake = CompileResult(
            ok=True, pdf=b"%PDF-1.4 fake", log="ok", engine="lualatex"
        )
        with mock.patch(
            "documents.jobs.compile_latex", return_value=fake
        ) as compile_mock:
            self.client.post(
                reverse("documents:document_compile", args=[self.document.pk])
            )
            from .jobs import run_next_job

            run_next_job()
        passed_fonts = compile_mock.call_args.kwargs["attachments"]
        self.assertEqual(
            [font.original_name for font in passed_fonts], ["MyFont.otf"]
        )
        self.document.refresh_from_db()
        self.assertFalse(self.document.pdf_is_stale)

        self._upload(self._font_file("Added.otf"))
        self.assertTrue(self.document.pdf_is_stale)

    def test_compile_latex_copies_fonts_into_workdir(self):
        import os
        from unittest import mock

        from . import tex

        self._upload(self._font_file("CopyMe.otf", b"OTTO-copy-me"))
        seen = {}

        def fake_run(command, cwd, env, timeout):
            seen["files"] = sorted(os.listdir(cwd))
            with open(os.path.join(cwd, "CopyMe.otf"), "rb") as fh:
                seen["font_bytes"] = fh.read()
            with open(os.path.join(cwd, "main.pdf"), "wb") as fh:
                fh.write(b"%PDF-1.4 fake")
            return 0, b"ok"

        with mock.patch.object(
            tex, "detect_engine", return_value=tex.TexEngine("lualatex", "/bin/true")
        ), mock.patch.object(tex, "_run_command", side_effect=fake_run):
            result = tex.compile_latex(
                self.document.latex_source,
                attachments=list(self.document.attachments.all()),
            )
        self.assertTrue(result.ok)
        self.assertIn("CopyMe.otf", seen["files"])
        self.assertEqual(seen["font_bytes"], b"OTTO-copy-me")

    def _png_file(self, name="rbs.png"):
        buffer = io.BytesIO()
        Image.new("RGB", (8, 8), "red").save(buffer, format="PNG")
        return SimpleUploadedFile(
            name, buffer.getvalue(), content_type="image/png"
        )

    def test_upload_image_and_aux_files_and_list_on_detail(self):
        response = self._upload(
            self._png_file(),
            SimpleUploadedFile("logo.jpg", b"\xff\xd8\xff\xe0fake-jpeg"),
            SimpleUploadedFile("figure.pdf", b"%PDF-1.4 fake"),
            SimpleUploadedFile(
                "mystyle.sty", "\\ProvidesPackage{mystyle}\n".encode()
            ),
            SimpleUploadedFile("refs.bib", b"@book{x, title={T}}\n"),
            SimpleUploadedFile("part.tex", "本文の一部\n".encode()),
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("attachment_error=", response["Location"])
        self.assertEqual(self.document.attachments.count(), 6)
        image = self.document.attachments.get(original_name="rbs.png")
        self.assertIn("documents/attachments/", image.file.name)
        self.assertTrue(image.file.storage.exists(image.file.name))

        response = self.client.get(
            reverse("documents:document_detail", args=[self.document.pk])
        )
        self.assertContains(response, "rbs.png")
        self.assertContains(response, "mystyle.sty")
        self.assertNotContains(
            response, "\\includegraphics[height=1.5em]{rbs.png}"
        )

    def test_rejects_bad_magic_reserved_and_executable(self):
        cases = [
            SimpleUploadedFile("fake.png", b"not-a-png"),
            SimpleUploadedFile("fake.jpg", b"not-a-jpeg"),
            SimpleUploadedFile("fake.pdf", b"not-a-pdf"),
            SimpleUploadedFile("main.tex", b"\\documentclass{article}"),
            SimpleUploadedFile("main.pdf", b"%PDF-1.4 fake"),
            SimpleUploadedFile("evil.exe", b"MZ-fake"),
            SimpleUploadedFile("evil.sh", b"#!/bin/sh\n"),
            SimpleUploadedFile("bin.sty", b"\x00\x01binary"),
        ]
        for uploaded in cases:
            response = self._upload(uploaded)
            self.assertIn("attachment_error=", response["Location"], uploaded.name)
        self.assertEqual(self.document.attachments.count(), 0)

    def test_rejects_forbidden_commands_in_aux_files(self):
        for payload in (
            b"\\directlua{os.execute('id')}\n",
            b"\\write18{id}\n",
            b"\\input{../secret.tex}\n",
            b"\\input{/etc/passwd}\n",
        ):
            response = self._upload(SimpleUploadedFile("evil.sty", payload))
            self.assertIn("attachment_error=", response["Location"], payload)
        self.assertEqual(self.document.attachments.count(), 0)

    def test_viewer_cannot_upload_image_but_sees_name(self):
        self._upload(self._png_file())
        attachment = self.document.attachments.get()

        response = self._upload(self._png_file("other.png"), user=self.viewer)
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.viewer)
        response = self.client.post(
            reverse(
                "documents:attachment_delete",
                args=[self.document.pk, attachment.pk],
            )
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.document.attachments.count(), 1)
        response = self.client.get(
            reverse("documents:document_detail", args=[self.document.pk])
        )
        self.assertContains(response, "rbs.png")
        self.assertNotContains(response, "添付する")

    def test_same_name_image_overwrites_and_delete_removes_file(self):
        self._upload(self._png_file())
        first = self.document.attachments.get()
        first_path = first.file.name
        self._upload(
            SimpleUploadedFile(
                "rbs.png",
                self._png_file().read() + b"extra",
                content_type="image/png",
            )
        )
        self.assertEqual(self.document.attachments.count(), 1)
        attachment = self.document.attachments.get()
        self.assertFalse(attachment.file.storage.exists(first_path))

        path = attachment.file.name
        storage = attachment.file.storage
        response = self.client.post(
            reverse(
                "documents:attachment_delete",
                args=[self.document.pk, attachment.pk],
            )
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.document.attachments.count(), 0)
        self.assertFalse(storage.exists(path))

    def test_compile_latex_copies_image_into_workdir(self):
        import os
        from unittest import mock

        from . import tex

        png = self._png_file()
        payload = png.read()
        png.seek(0)
        self._upload(png)
        seen = {}

        def fake_run(command, cwd, env, timeout):
            seen["files"] = sorted(os.listdir(cwd))
            with open(os.path.join(cwd, "rbs.png"), "rb") as fh:
                seen["png_bytes"] = fh.read()
            with open(os.path.join(cwd, "main.pdf"), "wb") as fh:
                fh.write(b"%PDF-1.4 fake")
            return 0, b"ok"

        source = (
            "\\documentclass{ltjsarticle}\n"
            "\\usepackage{graphicx}\n"
            "\\begin{document}\n"
            "\\includegraphics[height=1.5em]{rbs.png}\n"
            "\\end{document}\n"
        )
        with mock.patch.object(
            tex, "detect_engine", return_value=tex.TexEngine("lualatex", "/bin/true")
        ), mock.patch.object(tex, "_run_command", side_effect=fake_run):
            result = tex.compile_latex(
                source,
                attachments=list(self.document.attachments.all()),
            )
        self.assertTrue(result.ok)
        self.assertIn("rbs.png", seen["files"])
        self.assertEqual(seen["png_bytes"], payload)



class SharedAssetTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="asset-admin")
        self.member = User.objects.create_user(username="asset-member")
        make_member(self.member)
        self.document = Document.objects.create(
            title="共通素材文書",
            kind="latex",
            latex_source="\\documentclass{ltjsarticle}\n",
            owner=self.member,
        )

    def _png(self, name="rbs.png", color="red"):
        buffer = io.BytesIO()
        Image.new("RGB", (8, 8), color).save(buffer, format="PNG")
        return SimpleUploadedFile(
            name, buffer.getvalue(), content_type="image/png"
        )

    def _svg(self, name="logo.svg", body=None):
        payload = body or (
            '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
            '<rect width="10" height="10"/></svg>'
        )
        return SimpleUploadedFile(
            name, payload.encode(), content_type="image/svg+xml"
        )

    def _register(self, *files, user=None):
        self.client.force_login(user or self.admin)
        return self.client.post(
            reverse("documents:shared_asset_manage"),
            {"assets": list(files)},
        )

    def test_admin_registers_png_and_svg_and_detail_lists_them(self):
        response = self._register(self._png(), self._svg())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SharedAsset.objects.count(), 2)
        asset = SharedAsset.objects.get(name="rbs.png")
        self.assertTrue(asset.file.storage.exists(asset.file.name))
        self.assertIn("documents/shared_assets/", asset.file.name)
        # 共通素材は media 配下（MEDIA_ROOT）に保存する。
        self.assertTrue(
            asset.file.path.startswith(str(settings.MEDIA_ROOT))
        )
        self.assertTrue(asset.sha256)
        self.assertGreater(asset.size_bytes, 0)
        self.assertEqual(asset.uploader, self.admin)

        self.client.force_login(self.member)
        response = self.client.get(
            reverse("documents:document_detail", args=[self.document.pk])
        )
        self.assertContains(response, "共通素材")
        self.assertContains(response, "rbs.png")
        self.assertContains(response, "logo.svg")
        # 一般部員には登録画面へのリンクは出ない。
        self.assertNotContains(response, "共通素材を登録する")

    def test_member_cannot_register_or_delete(self):
        self._register(self._png())
        asset = SharedAsset.objects.get()

        response = self._register(self._png("other.png"), user=self.member)
        self.assertEqual(response.status_code, 403)
        response = self.client.get(reverse("documents:shared_asset_manage"))
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            reverse("documents:shared_asset_delete", args=[asset.pk])
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(SharedAsset.objects.count(), 1)

    def test_rejects_wrong_extension_and_fake_content(self):
        for uploaded in (
            SimpleUploadedFile("logo.jpg", b"\xff\xd8\xff\xe0fake"),
            SimpleUploadedFile("rbs.png", b"not-a-png"),
            self._svg(body="<html>not svg</html>"),
            self._svg(
                body='<svg xmlns="http://www.w3.org/2000/svg">'
                "<script>alert(1)</script></svg>"
            ),
            self._png("main.png"),
        ):
            response = self._register(uploaded)
            self.assertEqual(response.status_code, 200, uploaded.name)
            self.assertEqual(SharedAsset.objects.count(), 0, uploaded.name)

    def test_same_name_overwrites_and_delete_removes_file(self):
        self._register(self._png())
        first = SharedAsset.objects.get()
        first_path = first.file.name
        self._register(self._png(color="blue"))
        self.assertEqual(SharedAsset.objects.count(), 1)
        asset = SharedAsset.objects.get()
        self.assertFalse(asset.file.storage.exists(first_path))
        self.assertTrue(asset.file.storage.exists(asset.file.name))

        path = asset.file.name
        storage = asset.file.storage
        response = self.client.post(
            reverse("documents:shared_asset_delete", args=[asset.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SharedAsset.objects.count(), 0)
        self.assertFalse(storage.exists(path))

    def test_compile_copies_shared_asset_and_attachment_wins(self):
        import os
        from unittest import mock

        from . import tex

        self._register(self._png(color="red"), self._svg())
        shared_png = SharedAsset.objects.get(name="rbs.png")
        with shared_png.file.open("rb") as fh:
            shared_bytes = fh.read()

        # 文書側に同名添付がある場合はそちらが優先される。
        attachment = DocumentAttachment(
            document=self.document,
            uploader=self.member,
            original_name="rbs.png",
        )
        attachment.file.save("rbs.png", self._png(color="blue"), save=False)
        attachment.save()
        with attachment.file.open("rb") as fh:
            attachment_bytes = fh.read()
        self.assertNotEqual(shared_bytes, attachment_bytes)

        seen = {}

        def fake_run(command, cwd, env, timeout):
            seen["files"] = sorted(os.listdir(cwd))
            with open(os.path.join(cwd, "rbs.png"), "rb") as fh:
                seen["png_bytes"] = fh.read()
            with open(os.path.join(cwd, "main.pdf"), "wb") as fh:
                fh.write(b"%PDF-1.4 fake")
            return 0, b"ok"

        source = (
            "\\documentclass{ltjsarticle}\n"
            "\\usepackage{graphicx}\n"
            "\\begin{document}\n"
            "\\includegraphics{rbs.png}\n"
            "\\end{document}\n"
        )
        with mock.patch.object(
            tex, "detect_engine", return_value=tex.TexEngine("lualatex", "/bin/true")
        ), mock.patch.object(tex, "_run_command", side_effect=fake_run):
            result = tex.compile_latex(
                source,
                attachments=list(self.document.attachments.all()),
                shared_assets=list(SharedAsset.objects.all()),
            )
        self.assertTrue(result.ok)
        self.assertIn("rbs.png", seen["files"])
        self.assertIn("logo.svg", seen["files"])
        self.assertEqual(seen["png_bytes"], attachment_bytes)

    def test_compile_skips_missing_shared_asset_and_attachment(self):
        import os
        from unittest import mock

        from . import tex

        # DBにだけ残って実ファイルが無い共通素材と添付ファイル。
        self._register(self._png())
        missing_asset = SharedAsset.objects.get(name="rbs.png")
        missing_asset.file.storage.delete(missing_asset.file.name)
        missing_attachment = DocumentAttachment(
            document=self.document,
            uploader=self.member,
            original_name="font.otf",
        )
        missing_attachment.file.save(
            "font.otf", SimpleUploadedFile("font.otf", b"font"), save=False
        )
        missing_attachment.save()
        missing_attachment.file.storage.delete(missing_attachment.file.name)

        def fake_run(command, cwd, env, timeout):
            # 欠けた画像は空のプレースホルダで埋まる。
            with open(os.path.join(cwd, "rbs.png"), "rb") as fh:
                self.assertTrue(fh.read().startswith(b"\x89PNG"))
            self.assertNotIn("font.otf", os.listdir(cwd))
            with open(os.path.join(cwd, "main.pdf"), "wb") as fh:
                fh.write(b"%PDF-1.4 fake")
            return 0, b"ok"

        source = (
            "\\documentclass{ltjsarticle}\n"
            "\\usepackage{graphicx}\n"
            "\\begin{document}\n"
            "\\includegraphics{rbs.png}\n"
            "\\end{document}\n"
        )
        with mock.patch.object(
            tex, "detect_engine", return_value=tex.TexEngine("lualatex", "/bin/true")
        ), mock.patch.object(tex, "_run_command", side_effect=fake_run):
            result = tex.compile_latex(
                source,
                attachments=[missing_attachment],
                shared_assets=[missing_asset],
            )
        self.assertTrue(result.ok)
        # 画像欠落はエラーにも警告にもしない。フォント欠落は警告のまま。
        self.assertNotIn("rbs.png の実ファイルが見つからない", result.log)
        self.assertNotIn("エラーがありましたが", result.log)
        self.assertIn("font.otf の実ファイルが見つからない", result.log)

    def test_shared_asset_change_makes_pdf_stale(self):
        from unittest import mock

        from .tex import CompileResult, source_hash

        self._register(self._png())
        fake = CompileResult(
            ok=True, pdf=b"%PDF-1.4 fake", log="ok", engine="lualatex"
        )
        self.client.force_login(self.member)
        with mock.patch(
            "documents.jobs.compile_latex", return_value=fake
        ) as compile_mock:
            response = self.client.post(
                reverse("documents:document_compile", args=[self.document.pk])
            )
            from .jobs import run_next_job

            run_next_job()
        self.assertEqual(response.status_code, 302)
        passed = compile_mock.call_args.kwargs["shared_assets"]
        self.assertEqual([a.name for a in passed], ["rbs.png"])

        self.document.refresh_from_db()
        self.assertFalse(self.document.pdf_is_stale)
        self.assertEqual(
            self.document.compiled_source_hash,
            source_hash(self.document.latex_source),
        )

        # 共通素材を差し替えると「変わっている」扱いになる。
        self._register(self._png(color="blue"))
        self.document.refresh_from_db()
        self.assertTrue(self.document.pdf_is_stale)


class CompileWorkerTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="worker-owner")
        self.viewer = User.objects.create_user(username="worker-viewer")
        for user in (self.owner, self.viewer):
            make_member(user)
        self.document = Document.objects.create(
            title="ワーカー文書",
            kind="latex",
            latex_source="\\documentclass{ltjsarticle}\n\\begin{document}\n本文\n\\end{document}\n",
            owner=self.owner,
        )
        DocumentShare.objects.create(
            document=self.document, user=self.viewer, permission=Permission.VIEW
        )
        self.client.force_login(self.owner)

    def test_enqueue_then_worker_completes_and_status_polls(self):
        from unittest import mock

        from .jobs import run_next_job
        from .tex import CompileResult

        fake = CompileResult(ok=True, pdf=b"%PDF-1.4 fake", log="ok", engine="lualatex")
        with mock.patch("documents.jobs.compile_latex", return_value=fake):
            response = self.client.post(
                reverse("documents:document_compile", args=[self.document.pk])
            )
            self.assertEqual(response.status_code, 302)
            job = CompileJob.objects.get(document=self.document)
            self.assertEqual(job.status, "queued")
            # 詳細画面に待機中表示とポーリング先が出る。
            response = self.client.get(
                reverse("documents:document_detail", args=[self.document.pk])
            )
            self.assertContains(response, "待機中")
            self.assertContains(response, "data-compile-status")
            # 状態ポーリングは閲覧者でも見られる。
            self.client.force_login(self.viewer)
            response = self.client.get(
                reverse(
                    "documents:document_compile_status", args=[self.document.pk]
                )
            )
            self.assertEqual(response.json()["job_status"], "queued")
            self.assertTrue(response.json()["active"])
            self.client.force_login(self.owner)
            run_next_job()
        job.refresh_from_db()
        self.assertEqual(job.status, "success")
        self.document.refresh_from_db()
        self.assertEqual(self.document.compile_status, "success")
        self.assertTrue(self.document.compiled_pdf)
        response = self.client.get(
            reverse("documents:document_compile_status", args=[self.document.pk])
        )
        self.assertEqual(response.json()["job_status"], "success")
        self.assertFalse(response.json()["active"])
        self.assertTrue(response.json()["has_pdf"])

    def test_duplicate_enqueue_is_prevented(self):
        url = reverse("documents:document_compile", args=[self.document.pk])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(
            CompileJob.objects.filter(document=self.document).count(), 1
        )

    def test_source_snapshot_and_stale_after_change(self):
        from unittest import mock

        from .jobs import run_next_job
        from .tex import CompileResult

        fake = CompileResult(ok=True, pdf=b"%PDF-1.4 fake", log="ok", engine="lualatex")
        with mock.patch(
            "documents.jobs.compile_latex", return_value=fake
        ) as compile_mock:
            self.client.post(
                reverse("documents:document_compile", args=[self.document.pk])
            )
            # 投入後にソースを変えても、ジョブは投入時点の内容で組む。
            self.document.latex_source += "% 変更\n"
            self.document.save()
            run_next_job()
        self.assertNotIn("変更", compile_mock.call_args.args[0])
        self.document.refresh_from_db()
        self.assertTrue(self.document.pdf_is_stale)

    def test_worker_command_once(self):
        from unittest import mock

        from django.core.management import call_command

        from .tex import CompileResult

        fake = CompileResult(ok=True, pdf=b"%PDF-1.4 fake", log="ok", engine="lualatex")
        self.client.post(
            reverse("documents:document_compile", args=[self.document.pk])
        )
        with mock.patch("documents.jobs.compile_latex", return_value=fake):
            call_command("documents_compile_worker", "--once")
        self.assertEqual(CompileJob.objects.get().status, "success")

    def test_includesvg_is_rejected_immediately(self):
        from . import tex

        for source in (
            "\\documentclass{ltjsarticle}\n\\usepackage{svg}\n"
            "\\begin{document}\n\\includesvg{logo}\n\\end{document}\n",
            "\\documentclass{ltjsarticle}\n"
            "\\begin{document}\n\\includesvg[width=1cm]{logo}\n\\end{document}\n",
        ):
            result = tex.compile_latex(source)
            self.assertFalse(result.ok)
            self.assertIn("PDFへ変換して添付", result.error)
        # 添付 .sty 経由も同じチェックで塞ぐ。
        self.assertTrue(tex.has_forbidden_tex_commands("\\includesvg{logo}"))
        self.assertTrue(
            tex.has_forbidden_tex_commands("\\RequirePackage{svg}")
        )

    def test_missing_images_get_placeholders_without_error(self):
        import os
        import tempfile
        from unittest import mock

        from . import tex

        # 既にある画像は上書きせず、graphicspath 先も確認する。
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "figs"))
            existing = os.path.join(tmp, "figs", "logo.png")
            with open(existing, "wb") as fh:
                fh.write(b"real-image")
            created = tex._create_missing_image_placeholders(
                "\\graphicspath{{figs/}}\n\\includegraphics{logo}\n",
                tmp,
            )
            self.assertEqual(created, [])
            with open(existing, "rb") as fh:
                self.assertEqual(fh.read(), b"real-image")
            self.assertFalse(os.path.exists(os.path.join(tmp, "logo.pdf")))

        seen = {}

        def fake_run(command, cwd, env, timeout):
            for root, _dirs, files in os.walk(cwd):
                for filename in files:
                    path = os.path.relpath(os.path.join(root, filename), cwd)
                    with open(os.path.join(root, filename), "rb") as fh:
                        seen[path] = fh.read()
            with open(os.path.join(cwd, "main.pdf"), "wb") as fh:
                fh.write(b"%PDF-1.4 fake")
            return 0, b"ok"

        source = (
            "\\documentclass{ltjsarticle}\n"
            "\\usepackage{graphicx}\n"
            "\\begin{document}\n"
            "\\includegraphics{rbs.png}\n"
            "\\includegraphics[width=2cm]{images/写真.jpg}\n"
            "\\includegraphics{logo}\n"
            "\\includegraphics[page=3]{背景.pdf}\n"
            "\\pdfbackground{配線図.pdf}{4}\n"
            "% \\includegraphics{comment.png}\n"
            "\\end{document}\n"
        )
        with mock.patch.object(
            tex, "detect_engine", return_value=tex.TexEngine("lualatex", "/bin/true")
        ), mock.patch.object(tex, "_run_command", side_effect=fake_run):
            result = tex.compile_latex(source)

        self.assertTrue(result.ok)
        self.assertNotIn("エラーがありましたが", result.log)
        self.assertNotIn("警告", result.log)
        self.assertTrue(seen["rbs.png"].startswith(b"\x89PNG"))
        self.assertTrue(
            seen[os.path.join("images", "写真.jpg")].startswith(b"\xff\xd8")
        )
        # 拡張子なし参照は graphicx が見つける .pdf で置く。
        self.assertTrue(seen["logo.pdf"].startswith(b"%PDF"))
        self.assertIn(b"/Count 3", seen["背景.pdf"])
        self.assertIn(b"/Count 4", seen["配線図.pdf"])

    def test_missing_fonts_are_substituted(self):
        from . import tex

        source = (
            "\\documentclass{ltjsarticle}\n"
            "\\usepackage{fontspec}\n"
            "\\usepackage{luatexja-fontspec}\n"
            "\\setmainfont{TeX Gyre Termes}\n"
            "\\setmainjfont[BoldFont={PA1GothicStdN-Medium}]{UDMinchoPro-M}\n"
            "\\newjfontfamily\\sectionjfont{PA1GothicStdN-Medium}\n"
            "\\newfontfamily\\sectionfont{TsukuARdGothicStd-B}\n"
            "\\begin{document}\n"
            "本文で UDMinchoPro-M と書いても置き換えない。\n"
            "\\end{document}\n"
        )
        substituted, replaced = tex._substitute_missing_fonts(
            source,
            engine_name="lualatex",
            available_names={"haranoajiminchoregular"},
            available_files=set(),
            available_stems=set(),
            database_found=True,
        )
        self.assertIn("\\setmainfont{Latin Modern Roman}", substituted)
        self.assertIn(
            "\\setmainjfont[BoldFont={HaranoAjiGothic-Medium}]"
            "{HaranoAjiMincho-Regular}",
            substituted,
        )
        self.assertIn(
            "\\newjfontfamily\\sectionjfont{HaranoAjiGothic-Medium}",
            substituted,
        )
        self.assertIn(
            "\\newfontfamily\\sectionfont{HaranoAjiGothic-Bold}",
            substituted,
        )
        self.assertIn("本文で UDMinchoPro-M と書いても", substituted)
        self.assertEqual(
            dict(replaced)["UDMinchoPro-M"], "HaranoAjiMincho-Regular"
        )

        # 実ファイルがある環境では商用フォントをそのまま使う。
        kept, kept_replaced = tex._substitute_missing_fonts(
            source,
            engine_name="lualatex",
            available_names=set(),
            available_files=set(),
            available_stems={
                "udminchoprom",
                "pa1gothicstdnmedium",
                "tsukuardgothicstdb",
                "texgyretermesregular",
            },
            database_found=False,
        )
        self.assertEqual(kept, source)
        self.assertEqual(kept_replaced, [])

        # 未知のフォントも、DBで無いと確認できれば用途別に代替する。
        unknown, _ = tex._substitute_missing_fonts(
            "\\setsansjfont{Unknown Gothic}\n\\setmainfont{Unknown Serif}\n",
            engine_name="lualatex",
            available_names=set(),
            available_files=set(),
            available_stems=set(),
            database_found=True,
        )
        self.assertIn("\\setsansjfont{HaranoAjiGothic-Regular}", unknown)
        self.assertIn("\\setmainfont{Latin Modern Roman}", unknown)

    def test_compile_substitutes_missing_fonts_and_warns(self):
        import os
        from unittest import mock

        from . import tex

        seen = {}

        def fake_run(command, cwd, env, timeout):
            with open(os.path.join(cwd, "main.tex"), encoding="utf-8") as fh:
                seen["main"] = fh.read()
            with open(os.path.join(cwd, "main.pdf"), "wb") as fh:
                fh.write(b"%PDF-1.4 fake")
            return 0, b"ok"

        source = (
            "\\documentclass{ltjsarticle}\n"
            "\\usepackage{luatexja-fontspec}\n"
            "\\setmainjfont{UDMinchoPro-M}\n"
            "\\begin{document}\n本文\n\\end{document}\n"
        )
        with mock.patch.object(
            tex, "detect_engine", return_value=tex.TexEngine("lualatex", "/bin/true")
        ), mock.patch.object(
            tex, "_available_font_files", return_value=(set(), set())
        ), mock.patch.object(
            tex, "_luaotfload_font_names", return_value=(set(), True)
        ), mock.patch.object(tex, "_run_command", side_effect=fake_run):
            result = tex.compile_latex(source)

        self.assertTrue(result.ok)
        self.assertIn("\\setmainjfont{HaranoAjiMincho-Regular}", seen["main"])
        self.assertIn("UDMinchoPro-M", result.log)
        self.assertIn("HaranoAjiMincho-Regular", result.log)
        self.assertIn("代替してコンパイルしました", result.log)

    def test_compile_env_fixes_cache_dir(self):
        import os
        import tempfile

        from django.test import override_settings

        from . import tex

        with tempfile.TemporaryDirectory() as tmp:
            cache = os.path.join(tmp, "tex-cache")
            with override_settings(DOCUMENTS_TEX_CACHE_DIR=cache):
                env = tex._compile_env(tmp)
            self.assertEqual(env["TEXMFVAR"], os.path.join(cache, "texmf-var"))
            self.assertEqual(env["TEXMFHOME"], os.path.join(cache, "texmf-home"))
            self.assertEqual(env["XDG_CACHE_HOME"], os.path.join(cache, "xdg-cache"))
            self.assertEqual(env["HOME"], os.path.join(cache, "home"))
            self.assertTrue(os.path.isdir(env["TEXMFVAR"]))

    def test_timeout_kills_process_group(self):
        import os
        import subprocess
        import sys
        import tempfile
        import time

        from . import tex

        # 子プロセスを残すコマンドが、タイムアウトでまとめて止まること。
        with tempfile.TemporaryDirectory() as tmp:
            marker = os.path.join(tmp, "child-alive")
            script = (
                "import subprocess, sys, time;"
                "subprocess.Popen([sys.executable, '-c',"
                f"\"import time; time.sleep(2); open({marker!r}, 'w').write('x')\"]);"
                "time.sleep(30)"
            )
            with self.assertRaises(subprocess.TimeoutExpired):
                tex._run_command(
                    [sys.executable, "-c", script],
                    cwd=tmp,
                    env=dict(os.environ),
                    timeout=1,
                )
            time.sleep(2.5)
            self.assertFalse(os.path.exists(marker))
