from alerts.models import Category, Severity


def seed_default_rules(model):
    """Create one enabled rule per category, min severity SEVERE, if missing.

    Takes the model class so a data migration can pass the historical model.
    """
    for category in Category.values:
        model.objects.get_or_create(
            category=category,
            defaults={"min_severity": int(Severity.SEVERE), "enabled": True},
        )
