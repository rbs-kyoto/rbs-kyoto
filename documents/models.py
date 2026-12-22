import hashlib
import re
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .content import (
    document_to_html,
    document_to_markdown,
    markdown_to_document,
    normalize_document,
)


class Permission(models.TextChoices):
    NONE = "none", "なし"
    VIEW = "view", "閲覧"
    EDIT = "edit", "編集"


_PERMISSION_RANK = {None: 0, Permission.NONE: 0, Permission.VIEW: 1, Permission.EDIT: 2}


def stronger_permission(*permissions):
    """複数の権限のうち一番強いものを返す。"""
    best = None
    for permission in permissions:
        if _PERMISSION_RANK.get(permission, 0) > _PERMISSION_RANK.get(best, 0):
            best = permission
    return best


def private_storage():
    """画像は media/ の直リンクでは見えない場所に置き、権限確認を通して配る。"""
    return FileSystemStorage(
        location=settings.BASE_DIR / "private_media", base_url=None
    )


def document_pdf_path(instance, filename):
    return f"documents/pdf/{uuid.uuid4().hex}.pdf"


def document_font_path(instance, filename):
    # 旧マイグレーション(0004)が参照するため残す。新規添付は下を使う。
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "font"
    if suffix not in {"otf", "ttf", "ttc"}:
        suffix = "font"
    return f"documents/fonts/{uuid.uuid4().hex}.{suffix}"


ATTACHMENT_SUFFIXES = {
    "otf", "ttf", "ttc",
    "png", "jpg", "jpeg", "pdf",
    "sty", "cls", "bib", "bst", "tex", "def", "txt", "csv", "dat", "tikz",
}


def document_attachment_path(instance, filename):
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    if suffix not in ATTACHMENT_SUFFIXES:
        suffix = "bin"
    return f"documents/attachments/{uuid.uuid4().hex}.{suffix}"


SHARED_ASSET_SUFFIXES = {"png", "svg"}
MAX_SHARED_ASSET_BYTES = 20 * 1024 * 1024


def shared_asset_path(instance, filename):
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    if suffix not in SHARED_ASSET_SUFFIXES:
        suffix = "bin"
    return f"documents/shared_assets/{uuid.uuid4().hex}.{suffix}"


def validate_shared_asset(name, fileobj, size):
    """共通素材（png / svg）の名前・サイズ・中身を検証する。

    問題があれば ValidationError に日本語の理由を入れて投げる。
    サイト側の登録画面と Django admin の両方から使う。
    """
    if not name or len(name) > 200 or name.startswith("."):
        raise ValidationError(f"ファイル名が使えません: {name}")
    if "/" in name or "\\" in name or re.search(r'[\x00-\x1f{}%#~^\\[\]]', name):
        raise ValidationError(
            f"ファイル名に使えない文字が入っています: {name}"
            "（LaTeXから指定できる名前にしてください）"
        )
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix not in {".png", ".svg"}:
        raise ValidationError(
            f"共通素材に登録できるのは png / svg だけです: {name}"
        )
    if name.rsplit(".", 1)[0].lower() == "main":
        raise ValidationError(
            f"main.* という名前は使えません（本体と衝突します）: {name}"
        )
    if size is not None and size > MAX_SHARED_ASSET_BYTES:
        raise ValidationError(
            f"{name} は大きすぎます"
            f"（1ファイル{MAX_SHARED_ASSET_BYTES // (1024 * 1024)}MBまで）。"
        )
    if fileobj is None:
        return
    fileobj.seek(0)
    raw = fileobj.read()
    fileobj.seek(0)
    if suffix == ".png":
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValidationError(f"PNG画像ではありません: {name}")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationError(f"SVGファイルではありません: {name}")
        lowered = text.lower()
        if "<svg" not in lowered:
            raise ValidationError(f"SVGファイルではありません: {name}")
        # コンパイル時に変換ツールへ渡る可能性があるため、
        # スクリプトや外部参照を含むSVGは受け付けない。
        if (
            "<script" in lowered
            or "<foreignobject" in lowered
            or "javascript:" in lowered
            or re.search(r"\son\w+\s*=", lowered)
        ):
            raise ValidationError(
                f"スクリプト等を含むSVGは登録できません: {name}"
            )


def document_image_path(instance, filename):
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "img"
    if suffix not in {"png", "jpg", "jpeg", "gif", "webp"}:
        suffix = "img"
    return f"documents/images/{uuid.uuid4().hex}.{suffix}"


class Folder(models.Model):
    name = models.CharField("フォルダ名", max_length=100)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="document_folders",
        verbose_name="作成者",
    )
    club_permission = models.CharField(
        "部員全員への権限",
        max_length=10,
        choices=Permission.choices,
        default=Permission.NONE,
    )
    created_at = models.DateTimeField("作成日時", auto_now_add=True)
    updated_at = models.DateTimeField("更新日時", auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Documentフォルダ"
        verbose_name_plural = "Documentフォルダ"

    def __str__(self):
        return self.name

    def effective_permission(self, user):
        """部員であることはビュー側で確認済みとして、共有範囲だけを見る。"""
        if user is None or not user.is_authenticated:
            return None
        if self.owner_id == user.pk:
            return Permission.EDIT
        direct = (
            self.shares.filter(user=user)
            .values_list("permission", flat=True)
            .first()
        )
        return stronger_permission(self.club_permission, direct)

    def is_visible_to(self, user):
        return self.effective_permission(user) is not None

    def can_edit(self, user):
        return self.effective_permission(user) == Permission.EDIT


class Tag(models.Model):
    name = models.CharField("タグ名", max_length=50)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="document_tags",
        verbose_name="作成者",
    )
    created_at = models.DateTimeField("作成日時", auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Documentタグ"
        verbose_name_plural = "Documentタグ"
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "name"], name="documents_tag_owner_name_unique"
            )
        ]

    def __str__(self):
        return self.name


class DocumentKind(models.TextChoices):
    # normal は既存データとの互換のため値そのまま。画面上は Markdown。
    TEXT = "text", "プレーンテキスト"
    NORMAL = "normal", "Markdown"
    LATEX = "latex", "LuaLaTeX"


class CompileStatus(models.TextChoices):
    NEVER = "never", "未コンパイル"
    SUCCESS = "success", "成功"
    ERROR = "error", "失敗"


class CompileJobStatus(models.TextChoices):
    QUEUED = "queued", "待機中"
    RUNNING = "running", "コンパイル中"
    SUCCESS = "success", "成功"
    ERROR = "error", "失敗"


class Document(models.Model):
    title = models.CharField("タイトル", max_length=200)
    kind = models.CharField(
        "種類",
        max_length=10,
        choices=DocumentKind.choices,
        default=DocumentKind.NORMAL,
    )
    # モードごとに本文を別々に持つ。切り替えて保存しても他モードの
    # 内容は上書き・複製しない。
    plain_text = models.TextField("プレーンテキスト本文", blank=True)
    latex_source = models.TextField("LaTeXソース", blank=True)
    compiled_pdf = models.FileField(
        "コンパイル済みPDF",
        upload_to=document_pdf_path,
        storage=private_storage,
        blank=True,
    )
    compiled_at = models.DateTimeField("最終コンパイル日時", null=True, blank=True)
    compile_status = models.CharField(
        "コンパイル状態",
        max_length=10,
        choices=CompileStatus.choices,
        default=CompileStatus.NEVER,
    )
    compile_log = models.TextField("コンパイルログ", blank=True)
    compile_engine = models.CharField("使用エンジン", max_length=30, blank=True)
    compiled_source_hash = models.CharField(
        "コンパイル時のソースハッシュ", max_length=64, blank=True
    )
    compiled_attachments_hash = models.CharField(
        "コンパイル時の添付ファイルハッシュ", max_length=64, blank=True
    )
    # 本文の正は content_json（構造化データ）。content は Markdown 書き出しと
    # 検索用のキャッシュで、保存時に content_json から生成する。
    content = models.TextField("本文(Markdownキャッシュ)", blank=True)
    content_json = models.JSONField("本文(構造化データ)", default=dict, blank=True)
    content_text = models.TextField("本文(検索用テキスト)", blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="作成者",
    )
    last_editor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="edited_documents",
        verbose_name="最終編集者",
    )
    club_permission = models.CharField(
        "部員全員への権限",
        max_length=10,
        choices=Permission.choices,
        default=Permission.NONE,
    )
    folder = models.ForeignKey(
        Folder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents",
        verbose_name="フォルダ",
    )
    tags = models.ManyToManyField(
        Tag, blank=True, related_name="documents", verbose_name="タグ"
    )
    created_at = models.DateTimeField("作成日時", auto_now_add=True)
    updated_at = models.DateTimeField("更新日時", auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Document"
        verbose_name_plural = "Document"

    def __str__(self):
        return self.title

    @property
    def markdown_body(self):
        """Markdownモードの本文（構造化データ）。

        content は Markdown キャッシュ専用。LaTeX ソースをここへ
        コピーしない（過去にコピーしていたため、LaTeX文書の本文欄に
        ソースがそのまま出ていた）。content_json が無い旧文書だけ、
        Markdown モードのとき content から変換する。
        """
        if self.content_json:
            return normalize_document(self.content_json)
        if self.kind == DocumentKind.NORMAL:
            return markdown_to_document(self.content)
        return normalize_document({})

    @property
    def body(self):
        return self.markdown_body

    @property
    def markdown_html(self):
        return document_to_html(self.markdown_body)

    @property
    def body_html(self):
        return self.markdown_html

    @property
    def body_markdown(self):
        return document_to_markdown(self.markdown_body)

    @property
    def is_plain_text(self):
        return self.kind == DocumentKind.TEXT

    @property
    def is_markdown(self):
        return self.kind == DocumentKind.NORMAL

    @property
    def is_latex(self):
        return self.kind == DocumentKind.LATEX

    @property
    def attachments_hash(self):
        """添付ファイル一式のハッシュ。追加・差し替え・削除で変わる。

        共通素材も含める（文書側に同名の添付があるものは文書側が
        優先されるため除く）。共通素材を差し替えると、既存PDFに
        「変わっている」表示が出る。
        """
        attachments = list(self.attachments.all().order_by("original_name"))
        attachment_names = {a.original_name for a in attachments}
        shared_assets = [
            asset
            for asset in SharedAsset.objects.all().order_by("name")
            if asset.name not in attachment_names
        ]
        if not attachments and not shared_assets:
            return ""
        digest = hashlib.sha256()
        for attachment in attachments:
            digest.update(attachment.original_name.encode("utf-8"))
            digest.update(b"\0")
            digest.update((attachment.sha256 or "").encode("ascii"))
            digest.update(b"\0")
        for asset in shared_assets:
            digest.update(b"shared\0")
            digest.update(asset.name.encode("utf-8"))
            digest.update(b"\0")
            digest.update((asset.sha256 or "").encode("ascii"))
            digest.update(b"\0")
        return digest.hexdigest()

    @property
    def pdf_is_stale(self):
        """コンパイル後にソースか添付ファイルが変わっていたら True。"""
        if not self.is_latex or not self.compiled_pdf:
            return False
        from .tex import source_hash

        return (
            self.compiled_source_hash != source_hash(self.latex_source)
            or self.compiled_attachments_hash != self.attachments_hash
        )

    def effective_permission(self, user):
        """直接共有・部員全員公開・フォルダ継承のうち一番強い権限。

        仮の既定: フォルダ共有を外しても文書側の直接共有は残る
        （直接共有は文書側に独立して保持するため、自然にそうなる）。
        """
        if user is None or not user.is_authenticated:
            return None
        if self.owner_id == user.pk:
            return Permission.EDIT
        direct = (
            self.shares.filter(user=user)
            .values_list("permission", flat=True)
            .first()
        )
        folder_permission = (
            self.folder.effective_permission(user) if self.folder_id else None
        )
        return stronger_permission(
            self.club_permission, direct, folder_permission
        )

    def is_visible_to(self, user):
        return self.effective_permission(user) is not None

    def can_edit(self, user):
        return self.effective_permission(user) == Permission.EDIT


class CompileJob(models.Model):
    """LaTeXコンパイルのジョブ。実行は別ワーカーが行う。

    ソースは投入時点のスナップショットを保持する（仮の既定）。
    添付ファイルは実行時点のものを使うが、記録するハッシュは投入時点の
    ものなので、途中で変われば完了後に「変わっている」表示になる。
    """

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="compile_jobs",
        verbose_name="ドキュメント",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requested_compile_jobs",
        verbose_name="依頼者",
    )
    status = models.CharField(
        "状態",
        max_length=10,
        choices=CompileJobStatus.choices,
        default=CompileJobStatus.QUEUED,
    )
    source_snapshot = models.TextField("投入時のLaTeXソース", blank=True)
    source_hash = models.CharField("投入時のソースハッシュ", max_length=64, blank=True)
    attachments_hash = models.CharField(
        "投入時の添付ファイルハッシュ", max_length=64, blank=True
    )
    error = models.TextField("エラー", blank=True)
    created_at = models.DateTimeField("投入日時", auto_now_add=True)
    started_at = models.DateTimeField("開始日時", null=True, blank=True)
    finished_at = models.DateTimeField("終了日時", null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Documentコンパイルジョブ"
        verbose_name_plural = "Documentコンパイルジョブ"
        constraints = [
            models.UniqueConstraint(
                fields=["document"],
                condition=models.Q(
                    status__in=[CompileJobStatus.QUEUED, CompileJobStatus.RUNNING]
                ),
                name="unique_active_compile_job_per_document",
            )
        ]

    def __str__(self):
        return f"{self.document} ({self.get_status_display()})"

    @property
    def is_active(self):
        return self.status in (CompileJobStatus.QUEUED, CompileJobStatus.RUNNING)


class DocumentShare(models.Model):
    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="shares",
        verbose_name="ドキュメント",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="shared_documents",
        verbose_name="共有先",
    )
    permission = models.CharField(
        "権限",
        max_length=10,
        choices=[
            (Permission.VIEW, Permission.VIEW.label),
            (Permission.EDIT, Permission.EDIT.label),
        ],
        default=Permission.VIEW,
    )
    created_at = models.DateTimeField("作成日時", auto_now_add=True)

    class Meta:
        verbose_name = "Document共有"
        verbose_name_plural = "Document共有"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "user"],
                name="documents_share_document_user_unique",
            )
        ]

    def __str__(self):
        return f"{self.document} -> {self.user} ({self.permission})"


class FolderShare(models.Model):
    folder = models.ForeignKey(
        Folder,
        on_delete=models.CASCADE,
        related_name="shares",
        verbose_name="フォルダ",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="shared_document_folders",
        verbose_name="共有先",
    )
    permission = models.CharField(
        "権限",
        max_length=10,
        choices=[
            (Permission.VIEW, Permission.VIEW.label),
            (Permission.EDIT, Permission.EDIT.label),
        ],
        default=Permission.VIEW,
    )
    created_at = models.DateTimeField("作成日時", auto_now_add=True)

    class Meta:
        verbose_name = "Documentフォルダ共有"
        verbose_name_plural = "Documentフォルダ共有"
        constraints = [
            models.UniqueConstraint(
                fields=["folder", "user"],
                name="documents_folder_share_folder_user_unique",
            )
        ]

    def __str__(self):
        return f"{self.folder} -> {self.user} ({self.permission})"


class DocumentImage(models.Model):
    # 新規作成中（文書がまだ保存されていない）アップロードは document=None で
    # 受け、文書の保存時に本文の参照から紐付ける。
    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="images",
        verbose_name="ドキュメント",
    )
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="document_images",
        verbose_name="アップロードした人",
    )
    image = models.ImageField(
        "画像", upload_to=document_image_path, storage=private_storage
    )
    original_name = models.CharField("元のファイル名", max_length=255, blank=True)
    created_at = models.DateTimeField("作成日時", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Document画像"
        verbose_name_plural = "Document画像"

    def __str__(self):
        return self.original_name or f"画像{self.pk}"

    def is_visible_to(self, user):
        if self.document_id:
            return self.document.is_visible_to(user)
        return self.uploader_id == getattr(user, "pk", None)


class DocumentAttachment(models.Model):
    r"""LaTeX文書に添付するファイル（フォント・画像・補助ファイル）。

    コンパイル時に元のファイル名で作業フォルダへ置くので、ソースからは
    \includegraphics{rbs.png} や \setmainjfont{Font.otf} の形で指定できる。
    ファイル自体は private_media/ に置き、ダウンロード用URLは作らない
    （閲覧だけの人が添付ファイルを持ち出せないようにするため）。
    旧 DocumentFont を一般化したもので、既存の添付フォントもここに入る。
    """

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="attachments",
        verbose_name="ドキュメント",
    )
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="document_attachments",
        verbose_name="アップロードした人",
    )
    file = models.FileField(
        "添付ファイル",
        upload_to=document_attachment_path,
        storage=private_storage,
    )
    # コンパイル時のファイル名。ソースからはこの名前で指定する。
    original_name = models.CharField("ファイル名", max_length=255)
    size_bytes = models.PositiveBigIntegerField("サイズ", default=0)
    sha256 = models.CharField("SHA-256", max_length=64, blank=True)
    created_at = models.DateTimeField("作成日時", auto_now_add=True)
    updated_at = models.DateTimeField("更新日時", auto_now=True)

    class Meta:
        ordering = ["original_name"]
        verbose_name = "Document添付ファイル"
        verbose_name_plural = "Document添付ファイル"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "original_name"],
                name="documents_attachment_document_name_unique",
            )
        ]

    def __str__(self):
        return self.original_name

    @property
    def size_mb(self):
        return self.size_bytes / (1024 * 1024)

    @property
    def size_display(self):
        if self.size_bytes >= 1024 * 1024:
            return f"{self.size_mb:.1f}MB"
        if self.size_bytes >= 1024:
            return f"{self.size_bytes / 1024:.0f}KB"
        return f"{self.size_bytes}B"


class SharedAsset(models.Model):
    r"""全LaTeX文書で共通して使える素材（png / svg）。DBに登録する。

    例: 部ロゴ rbs.png を一度登録しておけば、どのLaTeX文書からも
    \includegraphics{rbs.png} で使える。コンパイル時に元のファイル名で
    作業フォルダへ置く。文書側に同名の添付ファイルがある場合は
    文書側を優先する（仮の既定）。
    登録・削除は編集担当（スーパーユーザー）だけ。ファイル自体は
    media/documents/shared_assets/ に置く（全文書共通の素材で、
    文書ごとの共有範囲で見える範囲が変わるものではないため）。
    """

    # コンパイル時のファイル名。ソースからはこの名前で指定する。
    # 空ならアップロードしたファイル名を使う（clean で補う）ため blank 可。
    name = models.CharField("ファイル名", max_length=255, unique=True, blank=True)
    # 既定ストレージ（MEDIA_ROOT）を使う。保存先は
    # media/documents/shared_assets/ になる。
    file = models.FileField(
        "ファイル",
        upload_to=shared_asset_path,
    )
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="document_shared_assets",
        verbose_name="登録した人",
    )
    size_bytes = models.PositiveBigIntegerField("サイズ", default=0)
    sha256 = models.CharField("SHA-256", max_length=64, blank=True)
    created_at = models.DateTimeField("作成日時", auto_now_add=True)
    updated_at = models.DateTimeField("更新日時", auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Document共通素材"
        verbose_name_plural = "Document共通素材"

    def __str__(self):
        return self.name

    @property
    def size_display(self):
        if self.size_bytes >= 1024 * 1024:
            return f"{self.size_bytes / (1024 * 1024):.1f}MB"
        if self.size_bytes >= 1024:
            return f"{self.size_bytes / 1024:.0f}KB"
        return f"{self.size_bytes}B"

    def clean(self):
        super().clean()
        # 名前が空なら、アップロードされたファイル名から取る（admin用）。
        if not self.name and self.file:
            self.name = (
                (self.file.name or "").replace("\\", "/").rsplit("/", 1)[-1]
            )
        if self.file:
            # 既に保存済みのファイルは中身の再検証をしない
            # （名前だけ変える場合など）。
            is_new_file = not getattr(self.file, "_committed", True)
            validate_shared_asset(
                self.name,
                self.file if is_new_file else None,
                self.file.size if is_new_file else None,
            )
        elif self.name:
            validate_shared_asset(self.name, None, None)

    def save(self, *args, **kwargs):
        old_file_name = ""
        if self.pk:
            old_file_name = (
                SharedAsset.objects.filter(pk=self.pk)
                .values_list("file", flat=True)
                .first()
                or ""
            )
        # 新しいファイル（未保存、または保存済みだが差し替えられた）なら
        # サイズとハッシュを取り直す。file.save() 経由では保存済み扱いに
        # なるため、DB側の旧ファイル名との違いでも判定する。
        if self.file and (
            not getattr(self.file, "_committed", True)
            or old_file_name != self.file.name
        ):
            if getattr(self.file, "_committed", True):
                fh = self.file.open("rb")
            else:
                fh = self.file
                fh.seek(0)
            digest = hashlib.sha256()
            size = 0
            for chunk in fh.chunks() if hasattr(fh, "chunks") else iter(
                lambda: fh.read(1024 * 1024), b""
            ):
                digest.update(chunk)
                size += len(chunk)
            if fh is not self.file:
                fh.close()
            else:
                fh.seek(0)
            self.size_bytes = size
            self.sha256 = digest.hexdigest()
        super().save(*args, **kwargs)
        # 差し替えで使われなくなった実ファイルを消す。
        if old_file_name and self.file and old_file_name != self.file.name:
            self.file.storage.delete(old_file_name)


@receiver(post_delete, sender=SharedAsset)
def _delete_shared_asset_file(sender, instance, **kwargs):
    """共通素材の削除で実ファイルも消す。"""
    if instance.file:
        instance.file.storage.delete(instance.file.name)


@receiver(post_delete, sender=DocumentAttachment)
def _delete_attachment_file(sender, instance, **kwargs):
    """添付削除・文書削除（カスケード）で実ファイルも消す。"""
    if instance.file:
        instance.file.storage.delete(instance.file.name)
