from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0005_searchindexentry")]

    operations = [
        migrations.AddField(
            model_name="show",
            name="card_poster_url",
            field=models.URLField(blank=True, help_text="Smaller TVmaze artwork used in compact cards and rails."),
        ),
    ]
