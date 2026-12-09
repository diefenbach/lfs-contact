"""The contact form keeps bots out without a captcha: a honeypot field and a signed start time (as django-lfs's
registration). A refused submission sends no mail, shows an error asking to try again and is logged without
personal data; a person's submission is mailed without the protection fields."""

import logging
import re
import time

import pytest
from django import forms
from django.core import mail, signing
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django.utils import translation

from lfs.core.models import Shop
from lfs_contact.forms import ContactForm

pytestmark = pytest.mark.django_db

EMAIL = "visitor@example.invalid"
REFUSED = "Your message could not be sent. Please try again."


class PhoneContactForm(ContactForm):
    """A shop's own contact form, as hoehne-contact-form has: the standard one plus a required phone number."""

    phone = forms.CharField(label="Phone")


@pytest.fixture(autouse=True)
def shop(db: None) -> Shop:
    """The default shop, with an address that gets the contact mails."""
    call_command("loaddata", "lfs_shop.xml", verbosity=0)
    shop = Shop.objects.get()
    shop.notification_emails = "shop@example.invalid"
    shop.save()
    return shop


def shown_start(client: Client) -> str:
    """Opens the contact form like a visitor and returns the start time it carries in the hidden field."""
    html = client.get(reverse("lfs_contact_form")).content.decode()
    match = re.search(r'<input[^>]*name="started"[^>]*>', html)
    assert match, "the contact form has no hidden start time"
    return re.search(r'value="([^"]+)"', match.group(0)).group(1)


def later(mocker, seconds: float) -> None:
    """Moves the clock ``seconds`` ahead, as if the visitor took that long to fill in the form."""
    mocker.patch("time.time", return_value=time.time() + seconds)


def message(**fields: str) -> dict[str, str]:
    """A filled-in contact form, with ``fields`` added or replaced."""
    return {"name": "Jane Visitor", "email": EMAIL, "message": "Do you ship to Austria?", **fields}


def test_a_person_s_message_is_mailed_without_the_protection_fields(client: Client, mocker) -> None:
    started = shown_start(client)
    later(mocker, 5)

    response = client.post(reverse("lfs_contact_form"), message(started=started, **{"lfs-check": ""}))

    assert response.status_code == 302
    assert len(mail.outbox) == 1
    html = mail.outbox[0].alternatives[0][0]
    assert "Do you ship to Austria?" in html
    assert "Jane Visitor" in html
    assert started not in html
    assert "Started" not in html
    assert "Project-Id-Version" not in html  # what gettext("") of the honeypot's empty label would print


def test_filled_honeypot_is_refused(client: Client, mocker, caplog: pytest.LogCaptureFixture) -> None:
    started = shown_start(client)
    later(mocker, 5)

    with caplog.at_level(logging.WARNING):
        response = client.post(reverse("lfs_contact_form"), message(started=started, **{"lfs-check": "spam"}))

    assert response.status_code == 200
    assert REFUSED in response.content.decode()
    assert mail.outbox == []
    assert "honeypot filled" in caplog.text
    assert EMAIL not in caplog.text


def test_missing_start_time_is_refused(client: Client, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        response = client.post(reverse("lfs_contact_form"), message())

    assert REFUSED in response.content.decode()
    assert mail.outbox == []
    assert "start time missing or forged" in caplog.text
    assert EMAIL not in caplog.text


@pytest.mark.parametrize(
    "started",
    [
        "1700000000.0",
        signing.dumps(time.time() - 60, salt="lfs.customer.register-form-start"),  # the registration's start time
    ],
    ids=["unsigned", "other-salt"],
)
def test_forged_start_time_is_refused(client: Client, started: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        response = client.post(reverse("lfs_contact_form"), message(started=started))

    assert REFUSED in response.content.decode()
    assert mail.outbox == []
    assert "start time missing or forged" in caplog.text


def test_message_sent_too_fast_is_refused(client: Client, caplog: pytest.LogCaptureFixture) -> None:
    started = shown_start(client)

    with caplog.at_level(logging.WARNING):
        response = client.post(reverse("lfs_contact_form"), message(started=started))

    assert REFUSED in response.content.decode()
    assert mail.outbox == []
    assert "s after the form was shown" in caplog.text
    assert EMAIL not in caplog.text


def test_refusal_is_shown_in_german(client: Client) -> None:
    with translation.override("de"):
        response = client.post(reverse("lfs_contact_form"), message())

    assert "Ihre Nachricht konnte nicht gesendet werden. Bitte versuchen Sie es erneut." in response.content.decode()


def test_a_subclassed_form_is_protected_too(client: Client, mocker, settings) -> None:
    settings.LFS_CONTACT_FORM = "tests.test_bot_protection.PhoneContactForm"
    started = shown_start(client)
    later(mocker, 5)

    refused = client.post(reverse("lfs_contact_form"), message(started=started, phone="0123", **{"lfs-check": "x"}))
    assert REFUSED in refused.content.decode()
    assert mail.outbox == []

    client.post(reverse("lfs_contact_form"), message(started=started, phone="0123 456"))
    assert len(mail.outbox) == 1
    assert "0123 456" in mail.outbox[0].alternatives[0][0]
