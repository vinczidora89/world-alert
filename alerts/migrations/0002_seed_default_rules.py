from django.db import migrations

from alerts.defaults import seed_default_rules


def seed(apps, schema_editor):
    seed_default_rules(apps.get_model("alerts", "ImportanceRule"))


class Migration(migrations.Migration):
    dependencies = [("alerts", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
