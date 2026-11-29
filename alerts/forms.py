from django import forms

from alerts.channels.registry import all_channels, get_channel
from alerts.models import Alert


class AlertForm(forms.ModelForm):
    """Create form. The owner is never a form field; the view sets it from request.user."""

    channel = forms.ChoiceField(choices=())
    destination = forms.CharField(max_length=500, strip=True)

    class Meta:
        model = Alert
        fields = ["category", "channel", "destination"]

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner  # for the duplicate check only; the view still sets alert.user
        # Evaluated per instantiation so channels registered later (tests, plugins) appear.
        self.fields["channel"].choices = [(c.key, c.label) for c in all_channels()]

    def clean(self):
        data = super().clean()
        key, value = data.get("channel"), data.get("destination")
        if key and value:
            try:
                data["destination"] = get_channel(key).validate_destination(value)
            except forms.ValidationError as exc:
                self.add_error("destination", exc)
                return data
            owner = getattr(self, "owner", None)
            if owner is not None and Alert.objects.filter(
                user=owner, category=data.get("category"), channel=key, destination=data["destination"]
            ).exists():
                self.add_error(None, "You already have this alert.")  # R-018
        return data
