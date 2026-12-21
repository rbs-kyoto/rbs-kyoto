"""LaTeX 文書のコンパイル。

エンジンは自動検出する（lualatex → tectonic → xelatex）。
settings.DOCUMENTS_TEX_ENGINE にエンジン名か実行ファイルのパスを書くと
それを優先する。コンパイルは専用の一時フォルダで、shell-escape 無効・
外部ファイル読み取り制限・タイムアウト付きで実行する。
"""

import hashlib
import os
import re
import shutil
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


def _external_file_access(source):
    """絶対パスや ../ での外部ファイル参照を検出する。

    Tectonic には openin_any 相当の制限が無く、--untrusted でも
    絶対パス・遡上パスの読み書きができてしまう（実証済み）ため、
    ソース側で止める。完全な隔離ではない点は README に明記する。
    """
    source = source or ""
    return bool(
        _EXTERNAL_FILE_RE.search(source) or _FORBIDDEN_COMMAND_RE.search(source)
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


def _compile_env(workdir):
    env = dict(os.environ)
    # 外部ファイルの読み取り・書き出しを作業フォルダ内に制限する。
    env["openin_any"] = "p"
    env["openout_any"] = "p"
    env["shell_escape"] = "f"
    env["TEXMFOUTPUT"] = workdir
    # 一時ファイル類も作業フォルダへ寄せる。
    env["TMPDIR"] = workdir
    return env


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
    """
    for name, fileobj in attachments or []:
        # パス区切りを含む名前や、メインソース・生成物を上書きする名前は
        # 受け付けない（アップロード時にも弾く）。
        safe_name = os.path.basename(name or "")
        if not safe_name or safe_name != name:
            continue
        if safe_name.rsplit(".", 1)[0].lower() == "main":
            continue
        destination = os.path.join(workdir, safe_name)
        with fileobj.open("rb") as src, open(destination, "wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)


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
            try:
                # 共通素材を先に置き、同名の文書側添付で上書きする。
                files_by_name = {
                    asset.name: asset.file
                    for asset in list(shared_assets or [])
                }
                for attachment in list(attachments or []) + list(fonts or []):
                    files_by_name[attachment.original_name] = attachment.file
                _copy_attached_files(list(files_by_name.items()), workdir)
            except OSError as exc:
                return CompileResult(
                    ok=False,
                    engine=engine.name,
                    error=f"添付ファイルを読み込めませんでした: {exc}",
                )
            try:
                proc = subprocess.run(
                    _engine_command(engine, workdir),
                    cwd=workdir,
                    env=_compile_env(workdir),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                )
                log = proc.stdout.decode("utf-8", errors="replace")
                returncode = proc.returncode
            except subprocess.TimeoutExpired as exc:
                log = (exc.stdout or b"").decode("utf-8", errors="replace")
                return CompileResult(
                    ok=False,
                    engine=engine.name,
                    log=_trim_log(log),
                    error=f"コンパイルが{timeout}秒で終わらなかったため止めました。",
                )
            pdf_path = os.path.join(workdir, "main.pdf")
            # エンジンが別名で出す場合に備え、フォルダ内のPDFも探す。
            if not os.path.isfile(pdf_path):
                pdfs = [f for f in os.listdir(workdir) if f.endswith(".pdf")]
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
