# Generated for festival DB pages (2026-12-30)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('main', '0029_calendarpdf_year'),
    ]

    operations = [
        migrations.CreateModel(
            name='FestivalYear',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('year', models.PositiveIntegerField(unique=True, verbose_name='年度')),
                ('title', models.CharField(help_text='例: 2026年度 文化祭特設ページ', max_length=100, verbose_name='タイトル')),
                ('hero_image', models.ImageField(blank=True, help_text='タイトルも含めた1枚画像。未登録の場合は年度カラーの面に年度とタイトルを表示します。', upload_to='festival/hero/', verbose_name='ヒーロー画像')),
                ('hero_alt', models.CharField(blank=True, max_length=200, verbose_name='ヒーロー画像の代替テキスト')),
                ('color', models.CharField(default='#819b37', help_text='#rrggbb 形式。', max_length=7, verbose_name='年度カラー')),
                ('theme_title', models.CharField(blank=True, max_length=100, verbose_name='展示テーマ')),
                ('theme_body', models.TextField(blank=True, verbose_name='展示テーマの説明')),
                ('festival_site_url', models.URLField(blank=True, verbose_name='文化祭ホームページURL')),
                ('guide_text', models.CharField(blank=True, help_text='空欄の場合は既定の誘導文を表示します。', max_length=200, verbose_name='文化祭ホームページへの誘導文')),
                ('is_published', models.BooleanField(default=False, verbose_name='公開')),
                ('order', models.PositiveIntegerField(default=0, verbose_name='表示順')),
            ],
            options={
                'verbose_name': '文化祭（年度）',
                'verbose_name_plural': '文化祭（年度）',
                'ordering': ['-year'],
            },
        ),
        migrations.CreateModel(
            name='FestivalTimetableItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('time_label', models.CharField(max_length=50, verbose_name='時間')),
                ('title', models.CharField(max_length=100, verbose_name='内容')),
                ('place', models.CharField(blank=True, max_length=100, verbose_name='場所')),
                ('order', models.PositiveIntegerField(default=0, verbose_name='表示順')),
                ('festival', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='timetable_items', to='main.festivalyear', verbose_name='年度')),
            ],
            options={
                'verbose_name': '文化祭タイムテーブル',
                'verbose_name_plural': '文化祭タイムテーブル',
                'ordering': ['order', 'pk'],
            },
        ),
        migrations.CreateModel(
            name='FestivalQA',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('question', models.CharField(max_length=200, verbose_name='質問')),
                ('answer', models.TextField(verbose_name='回答')),
                ('order', models.PositiveIntegerField(default=0, verbose_name='表示順')),
                ('festival', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='qa_items', to='main.festivalyear', verbose_name='年度')),
            ],
            options={
                'verbose_name': '文化祭Q&A',
                'verbose_name_plural': '文化祭Q&A',
                'ordering': ['order', 'pk'],
            },
        ),
        migrations.CreateModel(
            name='FestivalPhoto',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('image', models.ImageField(upload_to='festival/photos/', verbose_name='写真')),
                ('caption', models.CharField(blank=True, max_length=200, verbose_name='キャプション')),
                ('order', models.PositiveIntegerField(default=0, verbose_name='表示順')),
                ('festival', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='photos', to='main.festivalyear', verbose_name='年度')),
            ],
            options={
                'verbose_name': '文化祭の写真',
                'verbose_name_plural': '文化祭の写真',
                'ordering': ['order', 'pk'],
            },
        ),
        migrations.CreateModel(
            name='FestivalWork',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('slug', models.SlugField(max_length=100, verbose_name='ページ識別子')),
                ('title', models.CharField(max_length=100, verbose_name='作品タイトル')),
                ('genre', models.CharField(blank=True, max_length=50, verbose_name='ジャンル')),
                ('thumbnail', models.ImageField(blank=True, upload_to='festival/works/', verbose_name='サムネイル・メイン画像')),
                ('synopsis', models.TextField(blank=True, verbose_name='あらすじ・紹介文')),
                ('screening_time', models.CharField(blank=True, max_length=100, verbose_name='上映時間')),
                ('place', models.CharField(blank=True, max_length=100, verbose_name='会場')),
                ('staff', models.CharField(blank=True, max_length=200, verbose_name='制作')),
                ('runtime', models.CharField(blank=True, max_length=50, verbose_name='尺')),
                ('order', models.PositiveIntegerField(default=0, verbose_name='表示順')),
                ('is_published', models.BooleanField(default=True, verbose_name='公開')),
                ('festival', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='works', to='main.festivalyear', verbose_name='年度')),
            ],
            options={
                'verbose_name': '文化祭の作品',
                'verbose_name_plural': '文化祭の作品',
                'ordering': ['order', 'pk'],
                'constraints': [models.UniqueConstraint(fields=('festival', 'slug'), name='main_festivalwork_unique_year_slug')],
            },
        ),
    ]
