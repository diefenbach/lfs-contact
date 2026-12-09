"""The contact form's URLs end with a slash like every other LFS URL; the old ones without it keep working."""

import time

import pytest
from django.test import Client

from tests.test_bot_protection import message, shown_start

pytestmark = pytest.mark.django_db


def test_contact_form_is_at_contact_slash(client: Client) -> None:
    response = client.get("/contact/")

    assert response.status_code == 200
    assert 'name="message"' in response.content.decode()


@pytest.mark.parametrize("old, new", [("/contact", "/contact/"), ("/contact-form-sent", "/contact-form-sent/")])
def test_old_url_without_slash_redirects_permanently(client: Client, old: str, new: str) -> None:
    response = client.get(old)

    assert response.status_code == 301
    assert response["Location"] == new


def test_sent_message_leads_to_the_sent_page_with_slash(client: Client, mocker) -> None:
    started = shown_start(client)
    mocker.patch("time.time", return_value=time.time() + 5)

    response = client.post("/contact/", message(started=started))

    assert response.status_code == 302
    assert response["Location"] == "/contact-form-sent/"
    assert client.get(response["Location"]).status_code == 200
