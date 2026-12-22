"""LaTeX 文書のコンパイル。

エンジンは自動検出する（lualatex → tectonic → xelatex）。
settings.DOCUMENTS_TEX_ENGINE にエンジン名か実行ファイルのパスを書くと
それを優先する。コンパイルは専用の一時フォルダで、shell-escape 無効・
外部ファイル読み取り制限・タイムアウト付きで実行する。
"""

import base64
import gzip
import hashlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass

from django.conf import settings

MAX_SOURCE_BYTES = 512 * 1024
MAX_PDF_BYTES = 50 * 1024 * 1024
DEFAULT_TIMEOUT = 180  # Tectonic初回はバンドル取得で時間がかかる

# 同時コンパイルは全体で1件まで（小さいサーバー前提）。
_compile_lock = threading.Lock()

ENGINE_ORDER = ("lualatex", "tectonic", "xelatex")

INSTALL_HINT = (
    "TeXエンジンが見つかりません。Macでは次を実行すると "
    "Tectonic（XeTeX系）が入ります: brew install tectonic"
)

# LuaLaTeX 用。ltjsarticle は TeX Live の標準的な日本語クラス。
LUALATEX_TEMPLATE = r"""\documentclass[a4paper]{ltjsarticle}
\usepackage{hyperref}
\title{タイトル}
\author{}
\date{\today}

\begin{document}
\maketitle

ここに本文を書きます。日本語がそのまま書けます。

\section{見出し}
数式も書けます: $E = mc^2$

\end{document}
"""

# XeLaTeX / Tectonic 用。xeCJK で日本語を扱う。
# フォントはバンドル同梱の IPAex をファイル名で指定する（実証済み）。
# HaranoAjiMincho は Tectonic では日本語が消えるため使わない。
# IPAexMincho という名前指定もバンドル内フォントを引けず失敗する。
XELATEX_TEMPLATE = r"""\documentclass[a4paper,11pt]{article}
\usepackage[margin=25mm]{geometry}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{xcolor}
\usepackage{xeCJK}
\setCJKmainfont{ipaexm.ttf}[BoldFont=ipaexg.ttf]
\setCJKsansfont{ipaexg.ttf}[BoldFont=ipaexg.ttf]
\setCJKmonofont{ipaexg.ttf}
\usepackage[unicode,hidelinks]{hyperref}
\renewcommand{\figurename}{図}
\renewcommand{\tablename}{表}
\renewcommand{\contentsname}{目次}
\renewcommand{\refname}{参考文献}
\title{タイトル}
\author{}
\date{\today}

\begin{document}
\maketitle

ここに本文を書きます。日本語がそのまま書けます。

\section{見出し}
数式も書けます: $E = mc^2$

\end{document}
"""


@dataclass
class TexEngine:
    name: str
    path: str


@dataclass
class CompileResult:
    ok: bool
    pdf: bytes = b""
    log: str = ""
    engine: str = ""
    error: str = ""


_EXTERNAL_FILE_RE = re.compile(
    r"\\(input|include|openin|openout|read|write|includegraphics|"
    r"bibliography|addbibresource|lstinputlisting|verbatiminput|"
    r"InputIfFileExists|IfFileExists)\b[^\n{]*\{\s*([~/]|[^}]*\.\./)"
)

# LuaLaTeX の -safer は luaotfload が起動できず日本語が組めないため使わない。
# 代わりに、Lua コード実行と shell 実行の入口をソース側で止める。
_FORBIDDEN_COMMAND_RE = re.compile(
    r"\\(directlua|luaexec|luadirect|latelua|write18)\b"
)

# svg パッケージは裏で Inkscape を外部実行して変換する作りだが、
# shell-escape 無効のため変換は通らない。待ち続けて固まる前に止める。
_SVG_PACKAGE_RE = re.compile(
    r"\\includesvg\b|\\(?:usepackage|RequirePackage)(\[[^\]]*\])?\{[^}]*\bsvg\b[^}]*\}"
)

SVG_ERROR = (
    "SVGの直接取り込み（\\includesvg / svgパッケージ）は使えません。"
    "SVGを事前にPDFへ変換して添付し、\\includegraphics で入れてください。"
)

# 画像が欠けていてもエラーにしないためのプレースホルダ対象。
# \includegraphics 等の既知コマンドに加え、\pdfbackground{file.pdf}{2}
# のような独自マクロ経由の背景PDF取り込みも、拡張子付きの引数から拾う。
_PLACEHOLDER_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".eps", ".gif"}
_GRAPHICS_SEARCH_EXTENSIONS = (
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".eps",
    ".gif",
    ".PDF",
    ".PNG",
    ".JPG",
    ".JPEG",
    ".EPS",
    ".GIF",
)
_GRAPHICS_COMMAND_RE = re.compile(
    r"\\(?:includegraphics|includepdf|pgfimage)\s*"
    r"(?:\[([^\]]*)\])?\s*\{([^{}]+)\}",
    re.IGNORECASE,
)
_PGF_DECLARE_IMAGE_RE = re.compile(
    r"\\pgfdeclareimage\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}\s*\{([^{}]+)\}",
    re.IGNORECASE,
)
_EPSFIG_RE = re.compile(
    r"\\epsfig\s*\{[^{}]*?\bfile\s*=\s*([^,{}]+)[^{}]*\}",
    re.IGNORECASE,
)
_GENERIC_GRAPHICS_FILE_RE = re.compile(
    r"\\[A-Za-z@]+\s*(?:\[[^\]]*\])?\s*"
    r"\{([^{}]+?\.(?:pdf|png|jpe?g|eps|gif))\}"
    r"(?:\s*\{(\d+)\})?",
    re.IGNORECASE,
)
_GRAPHICSPATH_RE = re.compile(
    r"\\graphicspath\s*\{((?:\s*\{[^{}]*\})+)\s*\}",
    re.IGNORECASE,
)


def has_svg_tex_commands(text):
    return bool(_SVG_PACKAGE_RE.search(text or ""))


def _external_file_access(source):
    """絶対パスや ../ での外部ファイル参照を検出する。

    Tectonic には openin_any 相当の制限が無く、--untrusted でも
    絶対パス・遡上パスの読み書きができてしまう（実証済み）ため、
    ソース側で止める。完全な隔離ではない点は README に明記する。
    """
    source = source or ""
    return bool(
        _EXTERNAL_FILE_RE.search(source)
        or _FORBIDDEN_COMMAND_RE.search(source)
        or _SVG_PACKAGE_RE.search(source)
    )


def has_forbidden_tex_commands(text):
    """外部ファイル参照や Lua / shell 実行の入口が含まれるか。

    添付した .sty / .tex 等にも同じ制限を掛けるために使う
    （メインソースだけ止めても補助ファイル経由で回避できてしまうため）。
    """
    return _external_file_access(text)


def source_hash(source):
    return hashlib.sha256((source or "").encode("utf-8")).hexdigest()


def _configured_engine():
    configured = getattr(settings, "DOCUMENTS_TEX_ENGINE", "") or ""
    configured = str(configured).strip()
    if not configured:
        return None
    path = shutil.which(configured) or (
        configured if os.path.isfile(configured) and os.access(configured, os.X_OK) else None
    )
    if path is None:
        return None
    name = os.path.basename(path).lower()
    for known in ENGINE_ORDER:
        if known in name:
            name = known
            break
    return TexEngine(name=name, path=path)


def _compatible_engines(source):
    """ソースの書き方に合うエンジンだけを優先順に返す。

    xeCJK は XeTeX 系専用、ltjsarticle / luatexja は LuaLaTeX 専用なので、
    両方入っている環境でもソースに合わないエンジンは飛ばす。
    """
    source = source or ""
    if re.search(r"\\usepackage(\[[^\]]*\])?\{xeCJK\}", source):
        return ("tectonic", "xelatex")
    if re.search(r"ltjsarticle|luatexja|ltjarticle|ltjbook", source):
        return ("lualatex",)
    if re.search(r"\\documentclass(\[[^\]]*\])?\{(jsarticle|jarticle|jbook)\}", source):
        # pLaTeX 系クラスはこの実装では扱わない。
        return ()
    return ENGINE_ORDER


def detect_engine(source=None):
    """使えるエンジンを1つ返す。無ければ None。"""
    compatible = _compatible_engines(source)
    configured = _configured_engine()
    if configured is not None and configured.name in compatible:
        return configured
    for name in ENGINE_ORDER:
        if name not in compatible:
            continue
        path = shutil.which(name)
        if path:
            return TexEngine(name=name, path=path)
    return None


def default_template():
    """新規LaTeX文書の初期ソース。検出できたエンジンに合わせる。

    エンジンが無い場合は、導入案内している Tectonic（XeTeX系）向けにする。
    """
    engine = detect_engine()
    if engine is not None and engine.name == "lualatex":
        return LUALATEX_TEMPLATE
    return XELATEX_TEMPLATE


def _engine_command(engine, workdir):
    if engine.name == "tectonic":
        # --untrusted: shell-escape を止める（ファイル読み書きは止まらないため
        # ソース側の外部ファイル参照チェックと併用する）。
        # -Z continue-on-errors: エラーがあっても飛ばして最後まで組む。
        command = [engine.path, "--untrusted", "-Z", "continue-on-errors"]
        bundle = getattr(settings, "DOCUMENTS_TEX_BUNDLE", "") or ""
        if bundle:
            command += ["--bundle", str(bundle)]
        command += ["--outdir", workdir, "main.tex"]
        return command
    # -halt-on-error は付けない。画像が無い等のエラーがあっても
    # 飛ばして最後まで組み、PDFを出す（nonstopmode）。
    command = [
        engine.path,
        "-interaction=nonstopmode",
        "-no-shell-escape",
    ]
    # LuaLaTeX の -safer は付けない。luaotfload が起動できず、
    # ltjsarticle の日本語が組めなくなるため（TeX Live 2026 で実測）。
    # \directlua 等はソース側チェックで止める。
    command += ["-output-directory=.", "main.tex"]
    return command


def tex_cache_dir():
    """フォントDB等のキャッシュ先（Web非公開の永続フォルダ）。

    settings.DOCUMENTS_TEX_CACHE_DIR で上書きできる。既定は
    private_media/tex-cache。luaotfload のフォント名データベースは
    初回生成に数分かかるため、実行ユーザーやHOMEに依存せず
    ここへ固定して使い回す。
    """
    configured = getattr(settings, "DOCUMENTS_TEX_CACHE_DIR", "") or ""
    if configured:
        return str(configured)
    return str(settings.BASE_DIR / "private_media" / "tex-cache")


def _ensure_cache_dirs():
    cache = tex_cache_dir()
    for name in ("texmf-var", "texmf-home", "xdg-cache", "home"):
        os.makedirs(os.path.join(cache, name), exist_ok=True)
    return cache


def _cache_env(env):
    cache = _ensure_cache_dirs()
    env["TEXMFVAR"] = os.path.join(cache, "texmf-var")
    env["TEXMFHOME"] = os.path.join(cache, "texmf-home")
    env["XDG_CACHE_HOME"] = os.path.join(cache, "xdg-cache")
    env["HOME"] = os.path.join(cache, "home")
    return env


def _compile_env(workdir):
    env = dict(os.environ)
    # 外部ファイルの読み取り・書き出しを作業フォルダ内に制限する。
    env["openin_any"] = "p"
    env["openout_any"] = "p"
    env["shell_escape"] = "f"
    env["TEXMFOUTPUT"] = workdir
    # 一時ファイル類も作業フォルダへ寄せる。
    env["TMPDIR"] = workdir
    # フォントDB等のキャッシュは永続フォルダへ固定する。
    return _cache_env(env)


def _trim_log(log, limit=20000):
    log = log or ""
    if len(log) <= limit:
        return log
    return "…（前半省略）…\n" + log[-limit:]


def _copy_attached_files(attachments, workdir):
    r"""添付ファイルを作業フォルダへ元のファイル名でコピーする。

    attachments は (ファイル名, 開けるファイルオブジェクト) の並び。
    ソースからは \includegraphics{rbs.png} や
    \setmainjfont{ファイル名} の形で指定できる。

    実ファイルが欠けているもの（DBにだけ残っている等）は、強制
    コンパイルの流儀で飛ばして続行し、警告文の一覧を返す。
    画像・PDFは後段で空のプレースホルダを置くため、警告も出さない。
    """
    warnings = []
    for name, fileobj in attachments or []:
        # パス区切りを含む名前や、メインソース・生成物を上書きする名前は
        # 受け付けない（アップロード時にも弾く）。
        safe_name = os.path.basename(name or "")
        if not safe_name or safe_name != name:
            continue
        if safe_name.rsplit(".", 1)[0].lower() == "main":
            continue
        destination = os.path.join(workdir, safe_name)
        try:
            with fileobj.open("rb") as src, open(destination, "wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
        except OSError:
            # 途中まで書けたファイルは残さない（壊れた素材で組まない）。
            try:
                os.remove(destination)
            except OSError:
                pass
            extension = os.path.splitext(safe_name)[1].lower()
            if extension not in _PLACEHOLDER_EXTENSIONS:
                warnings.append(
                    f"警告: {safe_name} の実ファイルが見つからないため、"
                    "飛ばしてコンパイルしました。"
                    "共通素材・添付ファイルを登録し直してください。"
                )
    return warnings


def _blank_pdf(pages=1):
    """指定ページ数の空PDFを作る（背景PDFの page 指定にも耐える）。"""
    pages = max(1, min(int(pages or 1), 500))
    objects = []
    kids = " ".join(f"{index + 3} 0 R" for index in range(pages))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode("ascii")
    )
    for index in range(pages):
        contents_number = pages + 3 + index
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R "
                "/MediaBox [0 0 1 1] /CropBox [0 0 1 1] "
                "/Resources << /ProcSet [/PDF] >> "
                f"/Contents {contents_number} 0 R >>"
            ).encode("ascii")
        )
    for _ in range(pages):
        objects.append(b"<< /Length 4 >>\nstream\nq Q\nendstream")

    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode("ascii"))
        output.extend(body)
        output.extend(b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    output.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(output)


def _placeholder_bytes(extension, pages=1):
    extension = (extension or ".pdf").lower()
    if extension == ".pdf":
        return _blank_pdf(pages)
    if extension == ".png":
        # 1x1 の透明PNG。
        return base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
            "/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
        )
    if extension in {".jpg", ".jpeg"}:
        # 1x1 の白JPEG。
        return base64.b64decode(
            "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8S"
            "EhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEU"
            "Hh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wAAR"
            "CAABAAEDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAA"
            "AgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkK"
            "FhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWG"
            "h4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl"
            "5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREA"
            "AgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYk"
            "NOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOE"
            "hYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk"
            "5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD7LooooA//2Q=="
        )
    if extension == ".gif":
        # 1x1 の透明GIF。
        return base64.b64decode(
            "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
        )
    if extension == ".eps":
        return (
            b"%!PS-Adobe-3.0 EPSF-3.0\n"
            b"%%BoundingBox: 0 0 1 1\n"
            b"%%EndComments\n"
            b"showpage\n"
            b"%%EOF\n"
        )
    return _blank_pdf(pages)


def _safe_relative_path(raw_path):
    """作業フォルダ内の相対パスとして安全なものだけを返す。"""
    path = (raw_path or "").strip()
    if len(path) >= 2 and path[0] == path[-1] and path[0] in {"'", '"'}:
        path = path[1:-1].strip()
    if not path or any(char in path for char in "\\#${}%~:\x00"):
        return None
    parts = path.split("/")
    while parts and parts[0] == ".":
        parts.pop(0)
    if not parts or any(part in {"", ".", ".."} for part in parts):
        return None
    if parts[-1].rsplit(".", 1)[0].lower() == "main":
        return None
    return "/".join(parts)


def _path_extension(path):
    basename = path.rsplit("/", 1)[-1]
    if "." not in basename or basename.startswith("."):
        return ""
    return "." + basename.rsplit(".", 1)[-1].lower()


def _pages_from_options(options):
    pages = 1
    for match in re.finditer(r"\bpage\s*=\s*(\d+)", options or ""):
        pages = max(pages, int(match.group(1)))
    for match in re.finditer(
        r"\bpages\s*=\s*\{?([0-9][0-9,\-\s]*)\}?", options or ""
    ):
        for number in re.findall(r"\d+", match.group(1)):
            pages = max(pages, int(number))
    return min(pages, 500)


def _add_image_reference(references, raw_path, pages=1):
    path = _safe_relative_path(raw_path)
    if path is None:
        return
    extension = _path_extension(path)
    # .svg 等、形式自体を graphicx が扱えないものは対象外にする。
    # 未知の接尾辞（fig.v2 等）は拡張子なし参照として扱う。
    if extension in {".svg", ".bmp", ".webp", ".tif", ".tiff", ".mps"}:
        return
    references[path] = max(references.get(path, 1), min(int(pages or 1), 500))


def _image_references(texts):
    references = {}
    search_dirs = []
    for text in texts:
        text = text or ""
        for match in _GRAPHICSPATH_RE.finditer(text):
            for raw_dir in re.findall(r"\{([^{}]*)\}", match.group(1)):
                directory = _safe_relative_path(raw_dir.rstrip("/"))
                if directory and directory not in search_dirs:
                    search_dirs.append(directory)
        for match in _GRAPHICS_COMMAND_RE.finditer(text):
            _add_image_reference(
                references, match.group(2), _pages_from_options(match.group(1))
            )
        for match in _PGF_DECLARE_IMAGE_RE.finditer(text):
            _add_image_reference(references, match.group(1))
        for match in _EPSFIG_RE.finditer(text):
            _add_image_reference(references, match.group(1))
        for match in _GENERIC_GRAPHICS_FILE_RE.finditer(text):
            pages = int(match.group(2)) if match.group(2) else 1
            _add_image_reference(references, match.group(1), pages)
    return references, search_dirs


def _create_missing_image_placeholders(source, workdir):
    """参照先の無い画像に空のプレースホルダを置く。

    コメントや verbatim 内の参照を拾っても、余分な空ファイルが
    作業フォルダに増えるだけで実害はない。絶対パスや ../ は
    _safe_relative_path で弾くため、作業フォルダの外へは書かない。
    """
    texts = [source or ""]
    try:
        filenames = os.listdir(workdir)
    except OSError:
        filenames = []
    for filename in filenames:
        if filename == "main.tex":
            continue
        if not filename.lower().endswith((".tex", ".sty", ".cls", ".def", ".tikz")):
            continue
        path = os.path.join(workdir, filename)
        try:
            if os.path.getsize(path) > MAX_SOURCE_BYTES:
                continue
            with open(path, encoding="utf-8", errors="ignore") as fh:
                texts.append(fh.read())
        except OSError:
            continue

    references, search_dirs = _image_references(texts)
    workdir_abs = os.path.abspath(workdir)
    created = []
    for relative_path, pages in references.items():
        extension = _path_extension(relative_path)
        has_extension = extension in _PLACEHOLDER_EXTENSIONS
        candidates = []
        for base in ["", *search_dirs]:
            prefix = f"{base}/" if base else ""
            if has_extension:
                candidates.append(prefix + relative_path)
            else:
                candidates.extend(
                    prefix + relative_path + suffix
                    for suffix in _GRAPHICS_SEARCH_EXTENSIONS
                )
        if any(
            os.path.isfile(os.path.join(workdir_abs, *candidate.split("/")))
            for candidate in candidates
        ):
            continue

        destination_relative = (
            relative_path if has_extension else relative_path + ".pdf"
        )
        destination = os.path.abspath(
            os.path.join(workdir_abs, *destination_relative.split("/"))
        )
        if os.path.commonpath([workdir_abs, destination]) != workdir_abs:
            continue
        if os.path.exists(destination):
            continue
        try:
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            with open(destination, "xb") as fh:
                fh.write(
                    _placeholder_bytes(
                        extension if has_extension else ".pdf", pages
                    )
                )
        except OSError:
            continue
        created.append(destination_relative)
    return created


# コンパイルする側に無いフォントは、文字が nullfont に落ちて消える。
# そのため、fontspec 系コマンドで指定されたフォントが見つからない場合は、
# TeX Live に入っている代替フォントへ置き換えてから組む。
# Mac ローカルのように実フォントがある環境では置き換えない。
_FONT_SUBSTITUTIONS = {
    "UDMinchoPro-R": "HaranoAjiMincho-Regular",
    "UDMinchoPro-M": "HaranoAjiMincho-Regular",
    "UDMinchoPro-B": "HaranoAjiMincho-Bold",
    "UDMinchoPro-DB": "HaranoAjiMincho-Bold",
    "PA1GothicStdN-Regular": "HaranoAjiGothic-Regular",
    "PA1GothicStdN-Medium": "HaranoAjiGothic-Medium",
    "PA1GothicStdN-Bold": "HaranoAjiGothic-Bold",
    "TsukuARdGothicStd-R": "HaranoAjiGothic-Regular",
    "TsukuARdGothicStd-M": "HaranoAjiGothic-Medium",
    "TsukuARdGothicStd-B": "HaranoAjiGothic-Bold",
    "TsukuBRdGothicStd-R": "HaranoAjiGothic-Regular",
    "TsukuBRdGothicStd-M": "HaranoAjiGothic-Medium",
    "TsukuBRdGothicStd-B": "HaranoAjiGothic-Bold",
    "HiraginoMinchoProN-W3": "HaranoAjiMincho-Regular",
    "HiraginoMinchoProN-W6": "HaranoAjiMincho-Bold",
    "HiraginoSans-W3": "HaranoAjiGothic-Regular",
    "HiraginoSans-W4": "HaranoAjiGothic-Medium",
    "HiraginoSans-W6": "HaranoAjiGothic-Bold",
    "HiraginoSans-W7": "HaranoAjiGothic-Bold",
    "YuMincho": "HaranoAjiMincho-Regular",
    "YuGothic": "HaranoAjiGothic-Regular",
    "Meiryo": "HaranoAjiGothic-Regular",
    "MS Mincho": "HaranoAjiMincho-Regular",
    "MS Gothic": "HaranoAjiGothic-Regular",
    "TeX Gyre Termes": "Latin Modern Roman",
    "TeXGyreTermes": "Latin Modern Roman",
    "Times New Roman": "Latin Modern Roman",
    "Helvetica": "Latin Modern Sans",
    "Arial": "Latin Modern Sans",
    "Noto Serif CJK JP": "HaranoAjiMincho-Regular",
    "Noto Sans CJK JP": "HaranoAjiGothic-Regular",
    "Source Han Serif JP": "HaranoAjiMincho-Regular",
    "Source Han Sans JP": "HaranoAjiGothic-Regular",
}

# システムフォントフォルダにも実ファイルが無ければ、フォント名DBが
# 無い段階でも代替してよい商用フォント。TeX Live 同梱フォントは
# DBで確認できるまで代替しない。
_FONT_SUBSTITUTE_WITHOUT_DATABASE = {
    "udminchopror",
    "udminchoprom",
    "udminchoprob",
    "udminchoprodb",
    "pa1gothicstdnregular",
    "pa1gothicstdnmedium",
    "pa1gothicstdnbold",
    "tsukuardgothicstdr",
    "tsukuardgothicstdm",
    "tsukuardgothicstdb",
    "tsukubrdgothicstdr",
    "tsukubrdgothicstdm",
    "tsukubrdgothicstdb",
    "hiraginominchopronw3",
    "hiraginominchopronw6",
    "hiraginosansw3",
    "hiraginosansw4",
    "hiraginosansw6",
    "hiraginosansw7",
    "yumincho",
    "yugothic",
    "meiryo",
    "msmincho",
    "msgothic",
}

_FONT_COMMAND_RE = re.compile(
    r"\\(?P<command>"
    r"setmainjfont|setsansjfont|setmonojfont|"
    r"setmainfont|setsansfont|setmonofont|"
    r"newjfontfamily|newfontfamily|jfontspec|fontspec|"
    r"setCJKmainfont|setCJKsansfont|setCJKmonofont"
    r")\b"
    r"(?P<family>\\[A-Za-z@]+)?"
    r"\s*(?:\[(?P<options_before>[^\]]*)\]\s*)?"
    r"\{(?P<font>[^{}]+)\}"
    r"(?:\s*\[(?P<options_after>[^\]]*)\])?"
)

_FONT_OPTION_RE = re.compile(
    r"\b(?P<key>BoldFont|ItalicFont|BoldItalicFont|SmallCapsFont|"
    r"SlantedFont|BoldSlantedFont|UprightFont)"
    r"(?P<equals>\s*=\s*)"
    r"(?P<value>\{[^{}]*\}|[^,\]]+)"
)


def _normalize_font_name(name):
    return re.sub(r"[^0-9a-z]+", "", (name or "").lower())


def _font_substitution_map():
    substitutions = {
        _normalize_font_name(name): substitute
        for name, substitute in _FONT_SUBSTITUTIONS.items()
    }
    configured = getattr(settings, "DOCUMENTS_TEX_FONT_SUBSTITUTIONS", None)
    if isinstance(configured, dict):
        for name, substitute in configured.items():
            if name and substitute:
                substitutions[_normalize_font_name(str(name))] = str(substitute)
    return substitutions


def _font_is_available(name, available_names, available_files, available_stems):
    clean = (name or "").strip().strip("\"'")
    if not clean:
        return True
    if clean.lower() in available_files:
        return True
    normalized = _normalize_font_name(os.path.splitext(clean)[0])
    if normalized in available_names or normalized in available_stems:
        return True
    # "TeX Gyre Termes" のようなファミリー名は、実ファイル名が
    # TeXGyreTermes-Regular.otf の形になるため前方一致も見る。
    if " " in clean:
        return any(stem.startswith(normalized) for stem in available_stems)
    return False


def _default_font_substitute(command, name, option_key=None, engine_name=""):
    normalized = _normalize_font_name(name)
    japanese = command in {
        "setmainjfont",
        "setsansjfont",
        "setmonojfont",
        "newjfontfamily",
        "jfontspec",
        "setCJKmainfont",
        "setCJKsansfont",
        "setCJKmonofont",
    } or any(
        word in normalized
        for word in ("mincho", "gothic", "japanese", "cjk", "hiragino", "yu")
    )
    bold = bool(option_key and "Bold" in option_key) or any(
        word in normalized for word in ("bold", "demibold", "heavy")
    )
    medium = "medium" in normalized
    sans = command in {
        "setsansjfont",
        "setsansfont",
        "setCJKsansfont",
    } or any(word in normalized for word in ("gothic", "sans"))
    mono = command in {"setmonojfont", "setmonofont", "setCJKmonofont"} or any(
        word in normalized for word in ("mono", "courier", "typewriter")
    )

    if japanese:
        if engine_name in {"tectonic", "xelatex"}:
            return "ipaexg.ttf" if sans or mono or bold else "ipaexm.ttf"
        if sans or mono:
            if bold:
                return "HaranoAjiGothic-Bold"
            if medium:
                return "HaranoAjiGothic-Medium"
            return "HaranoAjiGothic-Regular"
        return "HaranoAjiMincho-Bold" if bold else "HaranoAjiMincho-Regular"
    if mono:
        return "Latin Modern Mono"
    if sans:
        return "Latin Modern Sans"
    return "Latin Modern Roman"


def _substitute_missing_fonts(
    source,
    engine_name="lualatex",
    available_names=None,
    available_files=None,
    available_stems=None,
    database_found=True,
):
    """見つからないフォント指定を代替フォントへ置き換える。

    戻り値は (置き換え後のソース, [(元のフォント, 代替フォント), ...])。
    本文中でフォント名に触れているだけの箇所は変えず、fontspec 系
    コマンドとそのオプションだけを見る。
    """
    if not getattr(settings, "DOCUMENTS_TEX_SUBSTITUTE_MISSING_FONTS", True):
        return source or "", []
    available_names = available_names or set()
    available_files = available_files or set()
    available_stems = available_stems or set()
    substitutions = _font_substitution_map()
    replaced = {}

    def choose(name, command, option_key=None):
        clean = (name or "").strip().strip("\"'")
        if not clean or "\\" in clean or "#" in clean:
            return None
        if _font_is_available(
            clean, available_names, available_files, available_stems
        ):
            return None
        normalized = _normalize_font_name(os.path.splitext(clean)[0])
        substitute = substitutions.get(normalized)
        if substitute and (
            database_found
            or normalized in _FONT_SUBSTITUTE_WITHOUT_DATABASE
            or engine_name != "lualatex"
        ):
            return substitute
        if engine_name == "lualatex" and not database_found:
            # フォント名DBが無いと、TeX Live 同梱フォントかどうかを
            # 確かめられない。商用フォント以外は勝手に代替しない。
            return None
        return _default_font_substitute(
            command, clean, option_key=option_key, engine_name=engine_name
        )

    def replace_options(options, command):
        if not options:
            return options

        def replace_option(match):
            raw_value = match.group("value").strip()
            braced = raw_value.startswith("{") and raw_value.endswith("}")
            name = raw_value[1:-1].strip() if braced else raw_value
            substitute = choose(name, command, option_key=match.group("key"))
            if not substitute or substitute == name:
                return match.group(0)
            replaced[name] = substitute
            value = "{" + substitute + "}" if braced else substitute
            return match.group("key") + match.group("equals") + value

        return _FONT_OPTION_RE.sub(replace_option, options)

    def replace_command(match):
        command = match.group("command")
        font = match.group("font").strip()
        substitute = choose(font, command)
        if substitute and substitute != font:
            replaced[font] = substitute
            font = substitute
        options_before = replace_options(match.group("options_before"), command)
        options_after = replace_options(match.group("options_after"), command)
        text = "\\" + command + (match.group("family") or "")
        if options_before is not None:
            text += "[" + options_before + "]"
        text += "{" + font + "}"
        if options_after is not None:
            text += "[" + options_after + "]"
        return text

    return _FONT_COMMAND_RE.sub(replace_command, source or ""), sorted(
        replaced.items()
    )


def _available_font_files(workdir):
    """作業フォルダとシステムフォントフォルダにある実ファイルを集める。"""
    home = os.path.expanduser("~")
    directories = [
        workdir,
        "/Library/Fonts",
        "/System/Library/Fonts",
        os.path.join(home, "Library", "Fonts"),
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        os.path.join(home, ".fonts"),
        os.path.join(home, ".local", "share", "fonts"),
    ]
    available_files = set()
    available_stems = set()
    for directory in directories:
        if not directory or not os.path.isdir(directory):
            continue
        for root, _dirs, filenames in os.walk(directory):
            for filename in filenames:
                if not filename.lower().endswith((".otf", ".ttf", ".ttc")):
                    continue
                available_files.add(filename.lower())
                available_stems.add(
                    _normalize_font_name(os.path.splitext(filename)[0])
                )
    return available_files, available_stems


def _luaotfload_font_names():
    """luaotfload のフォント名DBから、引ける名前を集める。

    戻り値は (名前の集合, DBが見つかったか)。DBには商用フォントが
    載っていない場合があるため、実ファイルの有無と合わせて判定する。
    """
    names_dir = os.path.join(
        tex_cache_dir(),
        "texmf-var",
        "luatex-cache",
        "generic",
        "names",
    )
    for filename, opener in (
        ("luaotfload-names.lua.gz", gzip.open),
        ("luaotfload-names.lua", open),
    ):
        path = os.path.join(names_dir, filename)
        if not os.path.isfile(path):
            continue
        try:
            if os.path.getsize(path) > 64 * 1024 * 1024:
                return set(), True
            with opener(path, "rt", encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            return set(), True
        return {
            _normalize_font_name(value)
            for value in re.findall(r'"([^"\n]{1,200})"', text)
        }, True
    return set(), False


def _substitute_missing_fonts_in_workdir(source, workdir, engine_name):
    """メインソースと補助ファイルのフォント指定を代替する。"""
    if not getattr(settings, "DOCUMENTS_TEX_SUBSTITUTE_MISSING_FONTS", True):
        return source or "", []
    available_files, available_stems = _available_font_files(workdir)
    if engine_name == "lualatex":
        available_names, database_found = _luaotfload_font_names()
    else:
        available_names, database_found = set(), False

    substituted_source, replaced = _substitute_missing_fonts(
        source,
        engine_name=engine_name,
        available_names=available_names,
        available_files=available_files,
        available_stems=available_stems,
        database_found=database_found,
    )
    replaced_map = dict(replaced)

    try:
        filenames = os.listdir(workdir)
    except OSError:
        filenames = []
    for filename in filenames:
        if filename == "main.tex":
            continue
        if not filename.lower().endswith((".tex", ".sty", ".cls", ".def", ".tikz")):
            continue
        path = os.path.join(workdir, filename)
        try:
            if os.path.getsize(path) > MAX_SOURCE_BYTES:
                continue
            with open(path, encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            continue
        substituted_text, aux_replaced = _substitute_missing_fonts(
            text,
            engine_name=engine_name,
            available_names=available_names,
            available_files=available_files,
            available_stems=available_stems,
            database_found=database_found,
        )
        if substituted_text == text:
            continue
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(substituted_text)
        except OSError:
            continue
        replaced_map.update(aux_replaced)

    warnings = [
        f"警告: フォント {original} がこの環境に無いため、"
        f"{substitute} で代替してコンパイルしました。"
        for original, substitute in sorted(replaced_map.items())
    ]
    return substituted_source, warnings


def _limit_child(cpu_seconds):
    """子プロセスの優先度を下げ、CPU時間を制限する（preexec用）。"""
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass
    try:
        import resource

        resource.setrlimit(
            resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 5)
        )
    except Exception:
        pass


def _run_command(command, cwd, env, timeout):
    """コマンドを実行し (returncode, stdout_bytes) を返す。

    別セッションで起動し、タイムアウト時はプロセスグループごと
    killする（子孫プロセスを残さない）。タイムアウト時は
    subprocess.TimeoutExpired を送出する。
    """
    proc = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        preexec_fn=lambda: _limit_child(max(int(timeout) + 30, 60)),
    )
    try:
        stdout, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            proc.kill()
        stdout, _ = proc.communicate()
        raise subprocess.TimeoutExpired(command, timeout, output=stdout)
    return proc.returncode, stdout or b""


def warm_font_cache(timeout=None):
    """luaotfload のフォント名データベースを事前に生成する。

    コンパイルと同じキャッシュ先・環境で実行する。初回生成は
    数分かかるため、導入時に一度だけ実行する想定（毎回は走らせない）。
    戻り値は (ok, log)。
    """
    tool = shutil.which("luaotfload-tool")
    if not tool:
        return False, "luaotfload-tool が見つかりません。"
    if timeout is None:
        timeout = getattr(settings, "DOCUMENTS_TEX_WARM_TIMEOUT", 900)
    cache = _ensure_cache_dirs()
    env = _cache_env(dict(os.environ))
    env["openin_any"] = "p"
    env["openout_any"] = "p"
    env["shell_escape"] = "f"
    try:
        returncode, stdout = _run_command(
            [tool, "--update"], cwd=cache, env=env, timeout=timeout
        )
    except subprocess.TimeoutExpired as exc:
        log = (exc.stdout or b"").decode("utf-8", errors="replace")
        return False, _trim_log(log) + f"\n{timeout}秒で終わらなかったため止めました。"
    log = stdout.decode("utf-8", errors="replace")
    return returncode == 0, _trim_log(log)



def compile_latex(
    source, timeout=None, attachments=None, fonts=None, shared_assets=None
):
    """LaTeX ソースをコンパイルして CompileResult を返す。

    attachments に文書の添付ファイル（DocumentAttachment の並び）を
    渡すと、作業フォルダへ元のファイル名で置いてからコンパイルする。
    shared_assets は全文書共通の素材（SharedAsset の並び）で、同じく
    元のファイル名で置く。同名の場合は文書側の添付を優先する
    （仮の既定）。fonts は旧名の互換用。
    """
    source = source or ""
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        return CompileResult(ok=False, error="ソースが大きすぎます（512KBまで）。")
    if has_svg_tex_commands(source):
        return CompileResult(ok=False, error=SVG_ERROR)
    if _external_file_access(source):
        return CompileResult(
            ok=False,
            error=(
                "絶対パスや ../ を使った外部ファイルの読み書きは使えません。"
                "必要な内容はソース内に書いてください。"
            ),
        )
    if not _compatible_engines(source):
        return CompileResult(
            ok=False,
            error=(
                "この文書クラス（jsarticle等、pLaTeX系）には対応していません。"
                "LuaLaTeXなら ltjsarticle、Tectonic/XeLaTeXなら "
                "article + xeCJK を使ってください。"
            ),
        )
    engine = detect_engine(source)
    if engine is None:
        return CompileResult(ok=False, error=INSTALL_HINT)
    if timeout is None:
        timeout = getattr(settings, "DOCUMENTS_TEX_TIMEOUT", DEFAULT_TIMEOUT)

    if not _compile_lock.acquire(blocking=False):
        return CompileResult(
            ok=False,
            engine=engine.name,
            error="別のコンパイルが実行中です。少し待ってからもう一度押してください。",
        )
    try:
        with tempfile.TemporaryDirectory(prefix="documents-tex-") as workdir:
            with open(os.path.join(workdir, "main.tex"), "w", encoding="utf-8") as fh:
                fh.write(source)
            # 共通素材を先に置き、同名の文書側添付で上書きする。
            # 実ファイルが欠けているものは警告にして飛ばし、止めない
            # （文書側添付が欠けていれば共通素材の方が残る）。
            copy_warnings = _copy_attached_files(
                [
                    (asset.name, asset.file)
                    for asset in list(shared_assets or [])
                ],
                workdir,
            )
            copy_warnings += _copy_attached_files(
                [
                    (attachment.original_name, attachment.file)
                    for attachment in list(attachments or [])
                    + list(fonts or [])
                ],
                workdir,
            )
            # 参照先の無い画像は空のプレースホルダで埋める。
            # 画像欠落だけで File not found エラーにしないため。
            placeholder_files = set(
                _create_missing_image_placeholders(source, workdir)
            )
            # コンパイルする側に無いフォントは代替フォントへ落とす。
            # 実フォントがある環境（Macローカル等）では置き換えない。
            compile_source, font_warnings = (
                _substitute_missing_fonts_in_workdir(source, workdir, engine.name)
            )
            if compile_source != source:
                with open(
                    os.path.join(workdir, "main.tex"), "w", encoding="utf-8"
                ) as fh:
                    fh.write(compile_source)
            copy_warnings += font_warnings
            warning_log = (
                "\n".join(copy_warnings) + "\n\n" if copy_warnings else ""
            )
            try:
                returncode, stdout = _run_command(
                    _engine_command(engine, workdir),
                    cwd=workdir,
                    env=_compile_env(workdir),
                    timeout=timeout,
                )
                log = warning_log + stdout.decode("utf-8", errors="replace")
            except subprocess.TimeoutExpired as exc:
                log = warning_log + (exc.stdout or b"").decode(
                    "utf-8", errors="replace"
                )
                return CompileResult(
                    ok=False,
                    engine=engine.name,
                    log=_trim_log(log),
                    error=f"コンパイルが{timeout}秒で終わらなかったため止めました。",
                )
            pdf_path = os.path.join(workdir, "main.pdf")
            # エンジンが別名で出す場合に備え、フォルダ内のPDFも探す。
            if not os.path.isfile(pdf_path):
                # プレースホルダPDFを生成結果と取り違えない。
                pdfs = [
                    f
                    for f in os.listdir(workdir)
                    if f.endswith(".pdf") and f not in placeholder_files
                ]
                if pdfs:
                    pdf_path = os.path.join(workdir, sorted(pdfs)[0])
            # エラーがあってもPDFができていれば成功として出す。
            # 失敗扱いはPDF自体が無いときだけ。
            if not os.path.isfile(pdf_path):
                return CompileResult(
                    ok=False,
                    engine=engine.name,
                    log=_trim_log(log),
                    error="コンパイルに失敗しました。下のログを確認してください。",
                )
            if os.path.getsize(pdf_path) > MAX_PDF_BYTES:
                return CompileResult(
                    ok=False,
                    engine=engine.name,
                    log=_trim_log(log),
                    error="生成されたPDFが大きすぎます（50MBまで）。",
                )
            with open(pdf_path, "rb") as fh:
                pdf = fh.read()
            if not pdf.startswith(b"%PDF"):
                return CompileResult(
                    ok=False,
                    engine=engine.name,
                    log=_trim_log(log),
                    error="PDFが生成されませんでした。下のログを確認してください。",
                )
            if returncode != 0:
                log = (
                    "エラーがありましたが、飛ばしてPDFを生成しました。"
                    "下のログを確認してください。\n\n" + log
                )
            return CompileResult(
                ok=True, pdf=pdf, log=_trim_log(log), engine=engine.name
            )
    finally:
        _compile_lock.release()
