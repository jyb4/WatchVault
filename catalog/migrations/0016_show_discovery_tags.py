# Generated for WatchVault's catalog-grounded discovery enrichment.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0015_tasteprofile"),
    ]

    operations = [
        migrations.AddField(
            model_name="show",
            name="discovery_tags",
            field=models.JSONField(blank=True, default=dict, help_text="AI-derived, catalog-grounded topics and tone signals for discovery."),
        ),
        migrations.AddField(
            model_name="show",
            name="discovery_tagged_at",
            field=models.DateTimeField(blank=True, help_text="When WatchVault last enriched this show for semantic discovery.", null=True),
        ),
    ]
