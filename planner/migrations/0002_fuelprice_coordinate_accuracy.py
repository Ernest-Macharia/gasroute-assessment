from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("planner", "0001_initial")]
    operations = [
        migrations.AddField(
            model_name="fuelprice",
            name="coordinate_accuracy",
            field=models.CharField(blank=True, max_length=32),
        ),
    ]
