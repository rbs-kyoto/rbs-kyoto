import hashlib
import json
import mimetypes
import re
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.core.files.base import ContentFile
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_POST

from accounts.decorators import club_editor_required, club_member_required

from .content import (
    collect_image_ids,
    document_to_html,
    document_to_markdown,
    document_to_text,
    markdown_to_document,
    normalize_document,
)
from .models import (
    CompileStatus,
    Document,
    DocumentAttachment,
    DocumentKind,
    DocumentImage,
    DocumentShare,
    Folder,
    FolderShare,
    Permission,
    SharedAsset,
    Tag,
    validate_shared_asset,
)
from .tex import (
    INSTALL_HINT,
    compile_latex,
    default_template,
    detect_engine,
    has_forbidden_tex_commands,
    source_hash,
)

User = get_user_model()

MAX_IMAGE_BYTES = 10 * 1024 * 1024
# 日本語フォントは1ファイル数十MBあるため、画像より大きく取る。
MAX_FONT_BYTES = 50 * 1024 * 1024
# 画像・PDFなどフォント以外の添付ファイル。
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
# .sty / .bib 等のテキスト補助ファイル。
MAX_TEXT_ATTACHMENT_BYTES = 5 * 1024 * 1024
MAX_ATTACHMENTS_TOTAL_BYTES = 200 * 1024 * 1024
MAX_ATTACHMENTS_PER_DOCUMENT = 50
FONT_EXTENSIONS = {".otf", ".ttf", ".ttc"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
TEXT_EXTENSIONS = {
    ".sty", ".cls", ".bib", ".bst", ".tex", ".def",
    ".txt", ".csv", ".dat", ".tikz",
}
ATTACHMENT_EXTENSIONS = (
    FONT_EXTENSIONS | IMAGE_EXTENSIONS | TEXT_EXTENSIONS | {".pdf"}
)
# OpenType / TrueType / TrueType Collection の先頭4バイト。
FONT_MAGICS = {b"OTTO", b"\x00\x01\x00\x00", b"true", b"typ1", b"ttcf"}
MAX_CONTENT_JSON_BYTES = 2 * 1024 * 1024


def _member_users():
    """共有先として選べる放送部員の一覧。"""
    return (
        User.objects.filter(is_active=True)
        .filter(Q(is_superuser=True) | Q(roster_entry__is_member=True))
        .select_related("roster_entry")
        .distinct()
        .order_by("username")
    )


def _display_name(user):
    if getattr(user, "display_name", ""):
        return user.display_name
    entry = getattr(user, "roster_entry", None)
    if entry is not None and entry.name:
        return entry.name
    return user.get_username()


def _visible_documents(user):
    return (
        Document.objects.filter(
            Q(owner=user)
            | Q(club_permission__in=[Permission.VIEW, Permission.EDIT])
            | Q(shares__user=user)
            | Q(folder__owner=user)
            | Q(folder__club_permission__in=[Permission.VIEW, Permission.EDIT])
            | Q(folder__shares__user=user)
        )
        .select_related("owner", "last_editor", "folder")
        .prefetch_related("tags")
        .distinct()
    )


def _visible_folders(user):
    return (
        Folder.objects.filter(
            Q(owner=user)
            | Q(club_permission__in=[Permission.VIEW, Permission.EDIT])
            | Q(shares__user=user)
        )
        .select_related("owner")
        .distinct()
    )


def _editable_folders(user):
    return (
        Folder.objects.filter(
            Q(owner=user)
            | Q(club_permission=Permission.EDIT)
            | Q(shares__user=user, shares__permission=Permission.EDIT)
        )
        .distinct()
        .order_by("name")
    )


def _get_document(request, pk, *, edit=False):
    document = get_object_or_404(
        Document.objects.select_related("owner", "last_editor", "folder"), pk=pk
    )
    permission = document.effective_permission(request.user)
    if permission is None or (edit and permission != Permission.EDIT):
        raise Http404
    document._permission = permission
    return document


def _get_folder(request, pk):
    folder = get_object_or_404(Folder.objects.select_related("owner"), pk=pk)
    if not folder.is_visible_to(request.user):
        raise Http404
    return folder


def _parse_body(request):
    """編集画面の構造化データを受け取る。旧形式（Markdown）も受ける。"""
    raw_json = request.POST.get("content_json", "")
    if raw_json:
        if len(raw_json.encode("utf-8")) > MAX_CONTENT_JSON_BYTES:
            raise ValueError("本文が大きすぎます。")
        try:
            return normalize_document(json.loads(raw_json))
        except (ValueError, TypeError):
            raise ValueError("本文の形式が正しくありません。")
    return markdown_to_document(request.POST.get("content", ""))


def _apply_body(document, body):
    document.content_json = body
    document.content = document_to_markdown(body)
    document.content_text = document_to_text(body)


def _attach_images(document, user):
    """本文で参照されている未紐付け画像を、この文書に紐付ける。"""
    image_ids = collect_image_ids(document.content_json)
    if image_ids:
        DocumentImage.objects.filter(
            pk__in=image_ids, document__isnull=True, uploader=user
        ).update(document=document)


def _apply_tags(document, raw_tags, user):
    names = []
    for name in re.split(r"[,、\n]", raw_tags or ""):
        name = name.strip()[:50]
        if name and name not in names:
            names.append(name)
    tags = []
    for name in names:
        tag, _ = Tag.objects.get_or_create(owner=user, name=name)
        tags.append(tag)
    document.tags.set(tags)


def _selected_folder(request, user, current=None):
    """フォームで選ばれたフォルダ。編集権限のあるフォルダだけ受け付ける。"""
    folder_id = request.POST.get("folder", "")
    if not folder_id:
        return None, None
    try:
        folder = Folder.objects.get(pk=int(folder_id))
    except (ValueError, Folder.DoesNotExist):
        return None, "選んだフォルダが見つかりません。"
    if current is not None and folder.pk == current.pk:
        return folder, None
    if not folder.can_edit(user):
        return None, "そのフォルダへ入れる権限がありません。"
    return folder, None


def _form_context(request, document=None, error=None):
    folders = list(_editable_folders(request.user))
    if document is not None and document.folder_id:
        if document.folder.pk not in [f.pk for f in folders]:
            folders.append(document.folder)
    return {
        "document": document,
        "folders": folders,
        "selected_folder_id": (
            request.POST.get("folder")
            if request.method == "POST"
            else (
                str(document.folder_id)
                if document is not None and document.folder_id
                else request.GET.get("folder", "")
            )
        ),
        "tags_text": (
            request.POST.get("tags", "")
            if request.method == "POST"
            else (
                ", ".join(tag.name for tag in document.tags.all())
                if document is not None
                else ""
            )
        ),
        "title_value": (
            request.POST.get("title", "")
            if request.method == "POST"
            else (document.title if document is not None else "")
        ),
        "kind_value": _posted_kind(request, document),
        "plain_text_value": (
            request.POST.get("plain_text", "")
            if request.method == "POST"
            else (document.plain_text if document is not None else "")
        ),
        "latex_source_value": (
            request.POST.get("latex_source", "")
            if request.method == "POST"
            else (
                document.latex_source
                if document is not None and document.latex_source
                else default_template()
            )
        ),
        "markdown_html_value": _markdown_html_value(request, document),
        "error": error,
    }


def _apply_latex(document, source):
    document.latex_source = source
    # 検索用テキストだけ更新する。content / content_json は Markdown
    # モードの本文なので触らない（以前はソースを content へコピーして
    # いたため、本文欄にもソースがそのまま出ていた）。
    document.content_text = source


def _apply_plain_text(document, text):
    document.plain_text = text
    document.content_text = text


def _posted_kind(request, document=None):
    """フォームで選択中のモード。

    新規作成時は自由に選択できる。編集時は作成時のモードを継承し、
    POST で kind を送られても形式は変えない。
    """
    if document is not None:
        return document.kind
    if request.method == "POST":
        kind = request.POST.get("kind", "")
        if kind in DocumentKind.values:
            return kind
    kind = request.GET.get("kind", DocumentKind.NORMAL)
    return kind if kind in DocumentKind.values else DocumentKind.NORMAL


def _markdown_html_value(request, document):
    """Markdownエディタの初期表示。エラー再表示時は投稿内容を戻す。"""
    if request.method == "POST" and request.POST.get("content_json"):
        try:
            return document_to_html(
                normalize_document(json.loads(request.POST["content_json"]))
            )
        except (ValueError, TypeError):
            pass
    if document is not None:
        return document.markdown_html
    return ""


def _apply_mode(request, document, kind):
    """選択中モードの内容だけを文書へ反映する。

    他モードの内容は上書き・複製しない。問題があればエラーメッセージ、
    無ければ None を返す。
    """
    document.kind = kind
    if kind == DocumentKind.LATEX:
        _apply_latex(
            document,
            request.POST.get("latex_source", "") or default_template(),
        )
    elif kind == DocumentKind.TEXT:
        _apply_plain_text(document, request.POST.get("plain_text", ""))
    else:
        try:
            body = _parse_body(request)
        except ValueError as exc:
            return str(exc)
        _apply_body(document, body)
    return None


@club_member_required
def document_list(request):
    documents = _visible_documents(request.user)
    query = request.GET.get("q", "").strip()
    folder_id = request.GET.get("folder", "")
    tag_id = request.GET.get("tag", "")
    selected_folder = None
    selected_tag = None

    if folder_id:
        try:
            selected_folder = _visible_folders(request.user).get(pk=int(folder_id))
        except (ValueError, Folder.DoesNotExist):
            selected_folder = None
        if selected_folder is not None:
            documents = documents.filter(folder=selected_folder)
    if tag_id:
        try:
            selected_tag = Tag.objects.get(pk=int(tag_id))
        except (ValueError, Tag.DoesNotExist):
            selected_tag = None
        if selected_tag is not None:
            documents = documents.filter(tags=selected_tag)
    if query:
        documents = documents.filter(
            Q(title__icontains=query)
            | Q(kind=DocumentKind.NORMAL, content__icontains=query)
            | Q(content_text__icontains=query)
            | Q(plain_text__icontains=query)
            | Q(latex_source__icontains=query)
            | Q(tags__name__icontains=query)
            | Q(folder__name__icontains=query)
        ).distinct()

    documents = list(documents)
    for document in documents:
        document.permission = document.effective_permission(request.user)

    tags = (
        Tag.objects.filter(documents__in=_visible_documents(request.user))
        .distinct()
        .order_by("name")
    )
    return render(
        request,
        "documents/document_list.html",
        {
            "documents": documents,
            "query": query,
            "folders": _visible_folders(request.user).order_by("name"),
            "tags": tags,
            "selected_folder": selected_folder,
            "selected_tag": selected_tag,
            # 共通素材の登録は編集担当（スーパーユーザー）だけ。
            "can_manage_shared_assets": request.user.is_superuser,
        },
    )


@club_member_required
def document_create(request):
    if request.method == "POST":
        kind = _posted_kind(request)
        folder, error = _selected_folder(request, request.user)
        document = Document(
            title=request.POST.get("title", "").strip() or "無題のドキュメント",
            kind=kind,
            owner=request.user,
            last_editor=request.user,
            folder=folder,
            # 新規は最初は自分だけ。共有は共有画面から開く。
            club_permission=Permission.NONE,
        )
        if error is None:
            error = _apply_mode(request, document, kind)
        if error is not None:
            return render(
                request,
                "documents/document_form.html",
                _form_context(request, error=error),
            )
        document.save()
        _apply_tags(document, request.POST.get("tags", ""), request.user)
        _attach_images(document, request.user)
        return redirect("documents:document_detail", pk=document.pk)

    return render(request, "documents/document_form.html", _form_context(request))


@club_member_required
def document_detail(request, pk):
    document = _get_document(request, pk)
    return render(
        request,
        "documents/document_detail.html",
        {
            "document": document,
            "permission": document._permission,
            "can_edit": document._permission == Permission.EDIT,
            "is_owner": document.owner_id == request.user.pk,
            "tex_engine": (
                detect_engine(document.latex_source) if document.is_latex else None
            ),
            "tex_install_hint": INSTALL_HINT,
            "attachments": (
                list(document.attachments.select_related("uploader"))
                if document.is_latex
                else []
            ),
            "attachment_error": request.GET.get("attachment_error", ""),
            "shared_assets": (
                list(SharedAsset.objects.select_related("uploader"))
                if document.is_latex
                else []
            ),
            "can_manage_shared_assets": request.user.is_superuser,
            "max_font_mb": MAX_FONT_BYTES // (1024 * 1024),
            "max_attachment_mb": MAX_ATTACHMENT_BYTES // (1024 * 1024),
        },
    )


@club_member_required
def document_edit(request, pk):
    document = _get_document(request, pk, edit=True)

    if request.method == "POST":
        folder, error = _selected_folder(
            request, request.user, current=document.folder
        )
        # 編集時は作成時のモードを継承する（kind の投稿は無視する）。
        if error is None:
            error = _apply_mode(request, document, _posted_kind(request, document))
        if error is not None:
            return render(
                request,
                "documents/document_form.html",
                _form_context(request, document=document, error=error),
            )
        document.title = (
            request.POST.get("title", "").strip() or "無題のドキュメント"
        )
        document.folder = folder
        document.last_editor = request.user
        document.save()
        _apply_tags(document, request.POST.get("tags", ""), request.user)
        _attach_images(document, request.user)
        return redirect("documents:document_detail", pk=document.pk)

    return render(
        request,
        "documents/document_form.html",
        _form_context(request, document=document),
    )


@club_member_required
def document_delete(request, pk):
    document = _get_document(request, pk)
    # 仮の既定: 削除できるのは作成者だけ。
    if document.owner_id != request.user.pk:
        raise Http404

    if request.method == "POST":
        document.delete()
        return redirect("documents:document_list")

    return render(
        request, "documents/document_delete.html", {"document": document}
    )


def _share_context(request, target, kind):
    shares = {share.user_id: share.permission for share in target.shares.all()}
    members = []
    for member in _member_users():
        if member.pk == target.owner_id:
            continue
        members.append(
            {
                "user": member,
                "name": _display_name(member),
                "permission": shares.get(member.pk, Permission.NONE),
            }
        )
    return {
        "target": target,
        "kind": kind,
        "members": members,
        "permission_choices": Permission.choices,
    }


def _save_shares(request, target, share_model, target_field):
    club_permission = request.POST.get("club_permission")
    if club_permission in Permission.values:
        target.club_permission = club_permission
        target.save(update_fields=["club_permission", "updated_at"])

    member_ids = set(_member_users().values_list("pk", flat=True))
    for user_id in member_ids:
        if user_id == target.owner_id:
            continue
        permission = request.POST.get(f"permission_{user_id}", Permission.NONE)
        if permission not in (Permission.VIEW, Permission.EDIT):
            share_model.objects.filter(
                **{target_field: target}, user_id=user_id
            ).delete()
        else:
            share_model.objects.update_or_create(
                **{target_field: target},
                user_id=user_id,
                defaults={"permission": permission},
            )


@club_member_required
def document_share(request, pk):
    document = _get_document(request, pk)
    # 仮の既定: 再共有・共有範囲の変更は作成者だけ。
    if document.owner_id != request.user.pk:
        raise Http404
    if request.method == "POST":
        _save_shares(request, document, DocumentShare, "document")
        return redirect("documents:document_detail", pk=document.pk)
    return render(
        request,
        "documents/share.html",
        _share_context(request, document, "document"),
    )


@club_member_required
@require_POST
def folder_create(request):
    name = request.POST.get("name", "").strip()[:100]
    if name:
        Folder.objects.create(name=name, owner=request.user)
    return redirect("documents:document_list")


@club_member_required
def folder_manage(request, pk):
    folder = _get_folder(request, pk)
    if folder.owner_id != request.user.pk:
        raise Http404
    if request.method == "POST":
        name = request.POST.get("name", "").strip()[:100]
        if name:
            folder.name = name
            folder.save(update_fields=["name", "updated_at"])
        _save_shares(request, folder, FolderShare, "folder")
        return redirect("documents:document_list")
    return render(
        request,
        "documents/folder_manage.html",
        _share_context(request, folder, "folder"),
    )


@club_member_required
@require_POST
def folder_delete(request, pk):
    folder = _get_folder(request, pk)
    if folder.owner_id != request.user.pk:
        raise Http404
    # 中のドキュメントは消さず、フォルダなしに戻る（SET_NULL）。
    folder.delete()
    return redirect("documents:document_list")


@club_member_required
def document_export(request, pk):
    document = _get_document(request, pk)
    if document.is_latex:
        filename = get_valid_filename(document.title) or "document"
        response = HttpResponse(
            document.latex_source, content_type="application/x-tex; charset=utf-8"
        )
        response["Content-Disposition"] = (
            'attachment; filename="document.tex"; '
            f"filename*=UTF-8''{quote(filename + '.tex')}"
        )
        return response
    if document.is_plain_text:
        filename = get_valid_filename(document.title) or "document"
        response = HttpResponse(
            document.plain_text, content_type="text/plain; charset=utf-8"
        )
        response["Content-Disposition"] = (
            'attachment; filename="document.txt"; '
            f"filename*=UTF-8''{quote(filename + '.txt')}"
        )
        return response
    markdown = f"# {document.title}\n\n{document.body_markdown}"
    filename = get_valid_filename(document.title) or "document"
    response = HttpResponse(markdown, content_type="text/markdown; charset=utf-8")
    response["Content-Disposition"] = (
        'attachment; filename="document.md"; '
        f"filename*=UTF-8''{quote(filename + '.md')}"
    )
    return response


@club_member_required
@require_POST
def document_compile(request, pk):
    document = _get_document(request, pk, edit=True)
    if not document.is_latex:
        raise Http404
    result = compile_latex(
        document.latex_source,
        attachments=list(document.attachments.all()),
        shared_assets=list(SharedAsset.objects.all()),
    )
    document.compiled_at = timezone.now()
    document.compile_engine = result.engine
    document.compile_log = result.log
    if result.ok:
        old_pdf_name = document.compiled_pdf.name if document.compiled_pdf else ""
        document.compiled_pdf.save(
            "document.pdf", ContentFile(result.pdf), save=False
        )
        document.compile_status = CompileStatus.SUCCESS
        document.compiled_source_hash = source_hash(document.latex_source)
        document.compiled_attachments_hash = document.attachments_hash
        document.save()
        if old_pdf_name and old_pdf_name != document.compiled_pdf.name:
            document.compiled_pdf.storage.delete(old_pdf_name)
    else:
        document.compile_status = CompileStatus.ERROR
        if result.error and result.error not in document.compile_log:
            document.compile_log = (
                result.error + "\n\n" + document.compile_log
            ).strip()
        document.save(
            update_fields=[
                "compiled_at",
                "compile_engine",
                "compile_log",
                "compile_status",
                "updated_at",
            ]
        )
    return redirect("documents:document_detail", pk=document.pk)


@club_member_required
def document_pdf(request, pk):
    document = _get_document(request, pk)
    if not document.is_latex or not document.compiled_pdf:
        raise Http404
    filename = get_valid_filename(document.title) or "document"
    response = FileResponse(
        document.compiled_pdf.open("rb"), content_type="application/pdf"
    )
    disposition = "attachment" if request.GET.get("download") else "inline"
    response["Content-Disposition"] = (
        f'{disposition}; filename="document.pdf"; '
        f"filename*=UTF-8''{quote(filename + '.pdf')}"
    )
    response["X-Content-Type-Options"] = "nosniff"
    # 詳細画面への同一オリジン埋め込み（object）を明示的に許可する。
    # XFrameOptionsMiddleware の既定も SAMEORIGIN だが、設定変更で
    # プレビューだけ壊れないようここで固定する。
    response["X-Frame-Options"] = "SAMEORIGIN"
    response["Cache-Control"] = "private, no-cache"
    return response


@club_member_required
def document_preview(request, pk):
    """PDFのページだけを表示する専用ページ（サイトのUIなし）。

    ブラウザ標準ビューワーのツールバーを出さないよう、PDF.js で
    canvas に描画する。権限は document_pdf と同じ。
    """
    document = _get_document(request, pk)
    if not document.is_latex:
        raise Http404
    return render(
        request, "documents/document_preview.html", {"document": document}
    )


@club_member_required
def document_print(request, pk):
    document = _get_document(request, pk)
    if document.is_latex:
        raise Http404
    return render(
        request, "documents/document_print.html", {"document": document}
    )


@club_member_required
@require_POST
def image_upload(request):
    uploaded = request.FILES.get("image")
    if uploaded is None:
        return JsonResponse({"error": "画像がありません。"}, status=400)
    if uploaded.size > MAX_IMAGE_BYTES:
        return JsonResponse(
            {"error": "画像は10MBまでです。"}, status=400
        )
    if not (uploaded.content_type or "").startswith("image/"):
        return JsonResponse({"error": "画像ファイルではありません。"}, status=400)

    # 中身が本当に画像か確認する。
    try:
        from PIL import Image

        image = Image.open(uploaded)
        image.verify()
        if image.format not in {"PNG", "JPEG", "GIF", "WEBP"}:
            raise ValueError
    except Exception:
        return JsonResponse({"error": "画像ファイルではありません。"}, status=400)
    uploaded.seek(0)

    document = None
    document_id = request.POST.get("document_id", "")
    if document_id:
        try:
            document = _get_document(request, int(document_id), edit=True)
        except (ValueError, Http404):
            return JsonResponse(
                {"error": "そのドキュメントへ追加できません。"}, status=404
            )

    document_image = DocumentImage(
        document=document,
        uploader=request.user,
        original_name=uploaded.name[:255],
    )
    document_image.image.save(uploaded.name, uploaded, save=True)
    return JsonResponse(
        {
            "id": document_image.pk,
            "url": f"/documents/images/{document_image.pk}/",
        }
    )


@club_member_required
def image_serve(request, pk):
    document_image = get_object_or_404(
        DocumentImage.objects.select_related("document", "uploader"), pk=pk
    )
    if not document_image.is_visible_to(request.user):
        raise Http404
    content_type, _ = mimetypes.guess_type(document_image.image.name)
    response = FileResponse(
        document_image.image.open("rb"),
        content_type=content_type or "application/octet-stream",
    )
    response["Content-Disposition"] = "inline"
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, max-age=3600"
    return response


def _attachment_redirect(document, error=None):
    url = reverse("documents:document_detail", args=[document.pk])
    if error:
        url += f"?attachment_error={quote(error)}"
    return redirect(url + "#attachments")


def _validate_attachment_upload(uploaded):
    """添付ファイル1件を検証し、(ファイル名, sha256) を返す。

    問題があれば ValueError に日本語の理由を入れて投げる。
    """
    name = (uploaded.name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or len(name) > 200 or name.startswith("."):
        raise ValueError(f"ファイル名が使えません: {uploaded.name}")
    if re.search(r'[\x00-\x1f{}%#~^\\[\]]', name):
        raise ValueError(
            f"ファイル名に使えない文字が入っています: {name}"
            "（LaTeXから指定できる名前にしてください）"
        )
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix not in ATTACHMENT_EXTENSIONS:
        raise ValueError(
            "添付できるのはフォント（.otf / .ttf / .ttc）、"
            "画像（.png / .jpg / .jpeg）、.pdf、"
            "補助ファイル（.sty / .cls / .bib / .bst / .tex / .def / "
            f".txt / .csv / .dat / .tikz）だけです: {name}"
        )
    # メインソースや生成物（main.tex / main.pdf / main.aux 等）を
    # 上書きする名前は受け付けない。
    if name.rsplit(".", 1)[0].lower() == "main":
        raise ValueError(
            f"main.* という名前は使えません（本体と衝突します）: {name}"
        )
    if suffix in FONT_EXTENSIONS:
        limit = MAX_FONT_BYTES
    elif suffix in TEXT_EXTENSIONS:
        limit = MAX_TEXT_ATTACHMENT_BYTES
    else:
        limit = MAX_ATTACHMENT_BYTES
    if uploaded.size > limit:
        raise ValueError(
            f"{name} は大きすぎます（1ファイル{limit // (1024 * 1024)}MBまで）。"
        )

    uploaded.seek(0)
    head = uploaded.read(8)
    uploaded.seek(0)
    if suffix in FONT_EXTENSIONS:
        if head[:4] not in FONT_MAGICS:
            raise ValueError(f"フォントファイルではありません: {name}")
        if suffix == ".ttc" and head[:4] != b"ttcf":
            raise ValueError(f"フォントファイルではありません: {name}")
    elif suffix == ".png":
        if head != b"\x89PNG\r\n\x1a\n":
            raise ValueError(f"PNG画像ではありません: {name}")
    elif suffix in {".jpg", ".jpeg"}:
        if head[:3] != b"\xff\xd8\xff":
            raise ValueError(f"JPEG画像ではありません: {name}")
    elif suffix == ".pdf":
        if head[:5] != b"%PDF-":
            raise ValueError(f"PDFファイルではありません: {name}")
    else:
        # テキスト補助ファイル。バイナリ混入と、メインソースと同じ
        # 実行系コマンド・外部ファイル参照を止める。
        raw = uploaded.read()
        uploaded.seek(0)
        if b"\x00" in raw:
            raise ValueError(f"テキストファイルではありません: {name}")
        text = None
        for encoding in ("utf-8", "cp932"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError(f"テキストファイルではありません: {name}")
        if has_forbidden_tex_commands(text):
            raise ValueError(
                f"{name} に使えないコマンド（\\directlua / \\write18 / "
                "絶対パス・../ の外部ファイル参照）が入っています。"
            )

    digest = hashlib.sha256()
    for chunk in uploaded.chunks():
        digest.update(chunk)
    uploaded.seek(0)
    return name, digest.hexdigest()


@club_member_required
@require_POST
def attachment_upload(request, pk):
    document = _get_document(request, pk, edit=True)
    if not document.is_latex:
        raise Http404
    uploads = request.FILES.getlist("attachments")
    if not uploads:
        return _attachment_redirect(document, "ファイルを選んでください。")
    try:
        validated = {}
        for uploaded in uploads:
            name, sha256 = _validate_attachment_upload(uploaded)
            # 同じ名前が複数来たら最後のものを採用する。
            validated[name] = (uploaded, sha256)
    except ValueError as exc:
        return _attachment_redirect(document, str(exc))

    existing = {
        attachment.original_name: attachment
        for attachment in document.attachments.all()
    }
    new_names = [name for name in validated if name not in existing]
    if len(existing) + len(new_names) > MAX_ATTACHMENTS_PER_DOCUMENT:
        return _attachment_redirect(
            document,
            f"添付ファイルは1文書に{MAX_ATTACHMENTS_PER_DOCUMENT}件までです。",
        )
    total = sum(
        attachment.size_bytes
        for name, attachment in existing.items()
        if name not in validated
    ) + sum(uploaded.size for uploaded, _ in validated.values())
    if total > MAX_ATTACHMENTS_TOTAL_BYTES:
        return _attachment_redirect(
            document,
            "添付ファイルの合計が大きすぎます"
            f"（1文書{MAX_ATTACHMENTS_TOTAL_BYTES // (1024 * 1024)}MBまで）。",
        )

    for name, (uploaded, sha256) in validated.items():
        # 仮の既定: 同じ名前のファイルを添付し直すと上書き（差し替え）になる。
        attachment = existing.get(name)
        if attachment is None:
            attachment = DocumentAttachment(document=document, original_name=name)
        else:
            attachment.file.storage.delete(attachment.file.name)
        attachment.uploader = request.user
        attachment.size_bytes = uploaded.size
        attachment.sha256 = sha256
        attachment.file.save(name, uploaded, save=False)
        attachment.save()
    return _attachment_redirect(document)


@club_member_required
@require_POST
def attachment_delete(request, pk, attachment_pk):
    document = _get_document(request, pk, edit=True)
    if not document.is_latex:
        raise Http404
    attachment = get_object_or_404(
        DocumentAttachment, pk=attachment_pk, document=document
    )
    attachment.delete()  # 実ファイルは post_delete シグナルで消える。
    return _attachment_redirect(document)


@club_editor_required
def shared_asset_manage(request):
    """共通素材（png / svg）の登録画面。編集担当だけ。

    登録した素材は全LaTeX文書のコンパイル時に元のファイル名で置かれる。
    同じ名前で登録し直すと上書き（差し替え）になる（仮の既定）。
    """
    error = ""
    if request.method == "POST":
        uploads = request.FILES.getlist("assets")
        if not uploads:
            error = "ファイルを選んでください。"
        else:
            validated = {}
            try:
                for uploaded in uploads:
                    name = (
                        (uploaded.name or "")
                        .replace("\\", "/")
                        .rsplit("/", 1)[-1]
                        .strip()
                    )
                    validate_shared_asset(name, uploaded, uploaded.size)
                    # 同じ名前が複数来たら最後のものを採用する。
                    validated[name] = uploaded
            except ValidationError as exc:
                error = " ".join(exc.messages)
            if not error:
                for name, uploaded in validated.items():
                    asset = SharedAsset.objects.filter(name=name).first()
                    if asset is None:
                        asset = SharedAsset(name=name)
                    asset.uploader = request.user
                    # 実ファイルの差し替えと旧ファイルの削除は
                    # SharedAsset.save() が行う。
                    asset.file.save(name, uploaded, save=False)
                    asset.save()
                return redirect("documents:shared_asset_manage")
    return render(
        request,
        "documents/shared_assets.html",
        {
            "shared_assets": list(
                SharedAsset.objects.select_related("uploader")
            ),
            "error": error,
        },
    )


@club_editor_required
@require_POST
def shared_asset_delete(request, pk):
    asset = get_object_or_404(SharedAsset, pk=pk)
    asset.delete()  # 実ファイルは post_delete シグナルで消える。
    return redirect("documents:shared_asset_manage")
