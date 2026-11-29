from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from alerts.channels.registry import get_channel
from alerts.forms import AlertForm
from alerts.models import Alert


def _display(alert):
    try:
        channel = get_channel(alert.channel)
    except KeyError:
        return alert.channel, "[hidden]"
    return channel.label, channel.mask(alert.destination)


def _render_list(request, form, status=200):
    alerts = Alert.objects.filter(user=request.user).order_by("-created_at", "-id")
    rows = []
    for alert in alerts:
        label, masked = _display(alert)
        rows.append({"alert": alert, "channel_label": label, "masked": masked})
    return render(request, "alerts/list.html", {"rows": rows, "form": form}, status=status)


@login_required
def alert_list(request):
    if request.method == "POST":
        form = AlertForm(request.POST, owner=request.user)
        if form.is_valid():
            alert = form.save(commit=False)
            alert.user = request.user
            alert.active = True
            alert.save()
            return redirect("alert-list")
        return _render_list(request, form)
    return _render_list(request, AlertForm())


@login_required
@require_POST
def alert_toggle(request, pk):
    alert = get_object_or_404(Alert, pk=pk, user=request.user)
    alert.active = not alert.active
    alert.save(update_fields=["active"])
    return redirect("alert-list")
