# Generated manually for the TVmaze catalog metadata expansion.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0016_show_discovery_tags"),
    ]

    operations = [
        migrations.AddField(
            model_name="show",
            name="language",
            field=models.CharField(blank=True, help_text="Primary language reported by TVmaze.", max_length=80),
        ),
        migrations.AddField(
            model_name="show",
            name="popularity",
            field=models.FloatField(blank=True, help_text="TVmaze popularity weight used for catalog ranking.", null=True),
        ),
        migrations.AddField(
            model_name="show",
            name="show_type",
            field=models.CharField(blank=True, help_text="TVmaze show type, such as Scripted or Animation.", max_length=40),
        ),
        migrations.AddField(
            model_name="show",
            name="tvmaze_status",
            field=models.CharField(blank=True, help_text="TVmaze lifecycle status, such as Running or Ended.", max_length=40),
        ),
    ]
