from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0018_show_tvmaze_metadata_audit"),
    ]

    operations = [
        migrations.AlterField(
            model_name="genre",
            name="name",
            field=models.CharField(max_length=255, unique=True),
        ),
        migrations.AlterField(
            model_name="genre",
            name="slug",
            field=models.SlugField(max_length=255, unique=True),
        ),
        migrations.AlterField(
            model_name="show",
            name="title",
            field=models.CharField(max_length=500),
        ),
        migrations.AlterField(
            model_name="show",
            name="slug",
            field=models.SlugField(max_length=255, unique=True),
        ),
        migrations.AlterField(
            model_name="show",
            name="poster_url",
            field=models.URLField(blank=True, max_length=1000),
        ),
        migrations.AlterField(
            model_name="show",
            name="card_poster_url",
            field=models.URLField(
                blank=True,
                help_text="Smaller TVmaze artwork used in compact cards and rails.",
                max_length=1000,
            ),
        ),
        migrations.AlterField(
            model_name="show",
            name="network",
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AlterField(
            model_name="show",
            name="source_url",
            field=models.URLField(blank=True, max_length=1000),
        ),
        migrations.AlterField(
            model_name="searchindexentry",
            name="title",
            field=models.CharField(max_length=500),
        ),
        migrations.AlterField(
            model_name="searchindexentry",
            name="poster_url",
            field=models.URLField(blank=True, max_length=1000),
        ),
        migrations.AlterField(
            model_name="searchindexentry",
            name="source_url",
            field=models.URLField(blank=True, max_length=1000),
        ),
    ]
