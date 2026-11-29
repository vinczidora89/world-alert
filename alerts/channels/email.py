from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email

from .base import DeliveryError, Message


class EmailChannel:
    key = "email"
    label = "Email"

    def validate_destination(self, value: str) -> str:
        value = (value or "").strip()
        try:
            validate_email(value)
        except ValidationError:
            raise ValidationError("Enter a valid email address.") from None
        domain = value.rsplit("@", 1)[1].lower()
        if domain != settings.WORLD_ALERT_EMAIL_DOMAIN.lower():
            raise ValidationError(f"Only @{settings.WORLD_ALERT_EMAIL_DOMAIN} addresses are allowed.")
        return value

    def mask(self, value: str) -> str:
        local, sep, domain = value.rpartition("@")
        if not sep or not local:
            return "[email]"
        return f"{local[0]}***@{domain}"

    def send(self, destination: str, message: Message) -> None:
        try:
            send_mail(message.subject, message.text, None, [destination], fail_silently=False)
        except Exception as exc:  # noqa: BLE001
            raise DeliveryError(f"email send failed: {type(exc).__name__}: {exc}") from exc
