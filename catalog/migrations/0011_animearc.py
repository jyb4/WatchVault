from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0010_merge_card_poster_and_watchlist"),
    ]

    operations = [
        migrations.CreateModel(
            name="AnimeArc",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=120)),
                ("episode_start", models.PositiveSmallIntegerField()),
                ("episode_end", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("show", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="anime_arcs", to="catalog.show")),
            ],
            options={"ordering": ("episode_start", "title")},
        ),
        migrations.AddConstraint(
            model_name="animearc",
            constraint=models.UniqueConstraint(fields=("show", "title"), name="unique_anime_arc_title"),
        ),
    ]
