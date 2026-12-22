from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("documents", "0007_plain_text_mode"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CompileJob",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("queued", "待機中"),
                            ("running", "コンパイル中"),
                            ("success", "成功"),
                            ("error", "失敗"),
                        ],
                        default="queued",
                        max_length=10,
                        verbose_name="状態",
                    ),
                ),
                (
                    "source_snapshot",
                    models.TextField(blank=True, verbose_name="投入時のLaTeXソース"),
                ),
                (
                    "source_hash",
                    models.CharField(
                        blank=True, max_length=64, verbose_name="投入時のソースハッシュ"
                    ),
                ),
                (
                    "attachments_hash",
                    models.CharField(
                        blank=True,
                        max_length=64,
                        verbose_name="投入時の添付ファイルハッシュ",
                    ),
                ),
                ("error", models.TextField(blank=True, verbose_name="エラー")),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="投入日時"),
                ),
                (
                    "started_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="開始日時"),
                ),
                (
                    "finished_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="終了日時"),
                ),
                (
                    "document",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="compile_jobs",
                        to="documents.document",
                        verbose_name="ドキュメント",
                    ),
                ),
                (
                    "requested_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="requested_compile_jobs",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="依頼者",
                    ),
                ),
            ],
            options={
                "verbose_name": "Documentコンパイルジョブ",
                "verbose_name_plural": "Documentコンパイルジョブ",
                "ordering": ["created_at", "id"],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(
                            ("status__in", ["queued", "running"])
                        ),
                        fields=("document",),
                        name="unique_active_compile_job_per_document",
                    )
                ],
            },
        ),
    ]
