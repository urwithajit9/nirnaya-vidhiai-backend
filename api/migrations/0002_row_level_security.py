from django.db import migrations

# Supabase lets its public "anon" role read every table in this schema unless row level security is on.
# No policies are needed: the backend and the daily update connect as the owner, which is not limited by it.
TABLES = ("user_history", "user_document", "user_passage", "django_migrations", "knowledge_base", "itc_hs_master")


class Migration(migrations.Migration):

    dependencies = [("api", "0001_user_data")]

    operations = [
        migrations.RunSQL(
            f"ALTER TABLE IF EXISTS {table} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE IF EXISTS {table} DISABLE ROW LEVEL SECURITY",
        )
        for table in TABLES
    ]
