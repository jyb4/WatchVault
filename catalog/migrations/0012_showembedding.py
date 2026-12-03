from django.db import migrations, models
import django.db.models.deletion
from pgvector.django import VectorExtension, VectorField


class Migration(migrations.Migration):
    dependencies = [("catalog", "0011_animearc")]

    operations = [
        VectorExtension(),
        migrations.CreateModel(
            name="ShowEmbedding",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source_text", models.TextField()),
                ("content_hash", models.CharField(db_index=True, max_length=64)),
                ("embedding", VectorField(dimensions=1536)),
                ("embedded_at", models.DateTimeField(auto_now=True)),
                ("show", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="semantic_document", to="catalog.show")),
            ],
        ),
    ]
