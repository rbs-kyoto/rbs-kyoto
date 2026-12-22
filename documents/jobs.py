"""LaTeXコンパイルジョブの投入と実行。

コンパイルはリクエスト内では行わず、別ワーカープロセス
（management command: documents_compile_worker）が1件ずつ実行する。
重い文書でもサイト本体の処理を塞がないための分離。
"""

from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import CompileJob, CompileJobStatus, CompileStatus, Document, SharedAsset
from .tex import compile_latex, source_hash

ACTIVE_STATUSES = (CompileJobStatus.QUEUED, CompileJobStatus.RUNNING)


def active_job(document):
    return (
        document.compile_jobs.filter(status__in=ACTIVE_STATUSES)
        .order_by("created_at", "id")
        .first()
    )


def latest_job(document):
    return document.compile_jobs.order_by("-created_at", "-id").first()


def enqueue_compile(document, user=None):
    """ジョブを投入する。待機中／実行中のジョブがあればそれを返す。

    戻り値は (job, created)。ソースは投入時点のスナップショットを
    保持する（仮の既定）。添付は実行時点のものを使うが、ハッシュは
    投入時点のものを記録するので、途中で変われば完了後に
    「変わっている」表示になる。
    """
    existing = active_job(document)
    if existing is not None:
        return existing, False
    try:
        with transaction.atomic():
            job = CompileJob.objects.create(
                document=document,
                requested_by=user if getattr(user, "is_authenticated", False) else None,
                source_snapshot=document.latex_source,
                source_hash=source_hash(document.latex_source),
                attachments_hash=document.attachments_hash,
            )
    except IntegrityError:
        # 同時投入で一意制約に当たった場合は既存ジョブを返す。
        existing = active_job(document)
        if existing is not None:
            return existing, False
        raise
    return job, True


def _recover_stale_running():
    """ワーカー異常終了で実行中のまま残ったジョブを失敗にする。"""
    timeout = getattr(settings, "DOCUMENTS_TEX_TIMEOUT", 180)
    deadline = timezone.now() - timedelta(seconds=max(timeout * 2, 600))
    CompileJob.objects.filter(
        status=CompileJobStatus.RUNNING, started_at__lt=deadline
    ).update(
        status=CompileJobStatus.ERROR,
        error="コンパイルが中断されました。再度コンパイルしてください。",
        finished_at=timezone.now(),
    )


def _claim_next_job():
    """待機中の最古ジョブを1件だけ実行中にして返す。無ければ None。"""
    _recover_stale_running()
    while True:
        candidate = (
            CompileJob.objects.filter(status=CompileJobStatus.QUEUED)
            .order_by("created_at", "id")
            .values_list("id", flat=True)
            .first()
        )
        if candidate is None:
            return None
        claimed = CompileJob.objects.filter(
            id=candidate, status=CompileJobStatus.QUEUED
        ).update(status=CompileJobStatus.RUNNING, started_at=timezone.now())
        if claimed:
            return CompileJob.objects.select_related("document").get(id=candidate)
        # 他のワーカーが先に取った場合は次の候補へ。


def run_job(job):
    """ジョブ1件を実行し、結果を文書とジョブへ記録する。"""
    document = job.document
    result = compile_latex(
        job.source_snapshot,
        attachments=list(document.attachments.all()),
        shared_assets=list(SharedAsset.objects.all()),
    )
    now = timezone.now()
    document.compiled_at = now
    document.compile_engine = result.engine
    document.compile_log = result.log
    if result.ok:
        old_pdf_name = document.compiled_pdf.name if document.compiled_pdf else ""
        document.compiled_pdf.save(
            "document.pdf", ContentFile(result.pdf), save=False
        )
        document.compile_status = CompileStatus.SUCCESS
        # 投入時点のハッシュを記録する。実行中にソースや添付が
        # 変わっていれば pdf_is_stale で「変わっている」になる。
        document.compiled_source_hash = job.source_hash
        document.compiled_attachments_hash = job.attachments_hash
        document.save()
        if old_pdf_name and old_pdf_name != document.compiled_pdf.name:
            document.compiled_pdf.storage.delete(old_pdf_name)
        job.status = CompileJobStatus.SUCCESS
        job.error = ""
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
        job.status = CompileJobStatus.ERROR
        job.error = result.error
    job.finished_at = now
    job.save(update_fields=["status", "error", "finished_at"])
    return job


def run_next_job():
    """待機中のジョブを1件実行する。無ければ None を返す。"""
    job = _claim_next_job()
    if job is None:
        return None
    try:
        return run_job(job)
    except Exception as exc:  # ワーカーを落とさず、ジョブ側に失敗を残す。
        job.status = CompileJobStatus.ERROR
        job.error = f"コンパイルに失敗しました: {exc}"
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "error", "finished_at"])
        Document.objects.filter(pk=job.document_id).update(
            compile_status=CompileStatus.ERROR,
            compile_log=job.error,
            compiled_at=job.finished_at,
        )
        return job
