# 添付フォント(DocumentFont)を一般の添付ファイル(DocumentAttachment)へ
# 一般化する。既存の添付フォントの行と実ファイルはそのまま保持される。

import django.db.models.deletion
import documents.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('documents', '0004_document_fonts'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameModel(
            old_name='DocumentFont',
            new_name='DocumentAttachment',
        ),
        migrations.RenameField(
            model_name='document',
            old_name='compiled_fonts_hash',
            new_name='compiled_attachments_hash',
        ),
        migrations.AlterField(
            model_name='document',
            name='compiled_attachments_hash',
            field=models.CharField(blank=True, max_length=64, verbose_name='コンパイル時の添付ファイルハッシュ'),
        ),
        migrations.AlterModelOptions(
            name='documentattachment',
            options={'ordering': ['original_name'], 'verbose_name': 'Document添付ファイル', 'verbose_name_plural': 'Document添付ファイル'},
        ),
        migrations.RemoveConstraint(
            model_name='documentattachment',
            name='documents_font_document_name_unique',
        ),
        migrations.AddConstraint(
            model_name='documentattachment',
            constraint=models.UniqueConstraint(fields=('document', 'original_name'), name='documents_attachment_document_name_unique'),
        ),
        migrations.AlterField(
            model_name='documentattachment',
            name='document',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='attachments', to='documents.document', verbose_name='ドキュメント'),
        ),
        migrations.AlterField(
            model_name='documentattachment',
            name='file',
            field=models.FileField(storage=documents.models.private_storage, upload_to=documents.models.document_attachment_path, verbose_name='添付ファイル'),
        ),
        migrations.AlterField(
            model_name='documentattachment',
            name='uploader',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='document_attachments', to=settings.AUTH_USER_MODEL, verbose_name='アップロードした人'),
        ),
    ]
