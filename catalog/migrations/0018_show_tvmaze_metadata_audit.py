from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0017_show_tvmaze_metadata"),
    ]

    operations = [
        migrations.AddField(
            model_name="show",
            name="tvmaze_metadata_checked_at",
            field=models.DateTimeField(blank=True, help_text="When TVmaze metadata was last checked.", null=True),
        ),
        migrations.AddField(
            model_name="show",
            name="tvmaze_metadata_error",
            field=models.CharField(blank=True, help_text="Last terminal TVmaze metadata result, such as not_found.", max_length=80),
        ),
    ]
