from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("api", "0002_row_level_security")]

    operations = [
        migrations.CreateModel(
            name="DailyUsage",
            fields=[
                ("user_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("day", models.DateField()),
                ("requests", models.IntegerField()),
            ],
            options={"db_table": "user_daily_usage"},
        ),
        migrations.RunSQL(
            "ALTER TABLE user_daily_usage ENABLE ROW LEVEL SECURITY",
            "ALTER TABLE user_daily_usage DISABLE ROW LEVEL SECURITY",
        ),
    ]
