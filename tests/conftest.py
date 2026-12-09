"""Fixtures shared by the lfs-contact tests."""

import pytest
from django.core.management import call_command

from lfs.core.models import Shop


@pytest.fixture(autouse=True)
def shop(db: None) -> Shop:
    """The default shop, with an address that gets the contact mails."""
    call_command("loaddata", "lfs_shop.xml", verbosity=0)
    shop = Shop.objects.get()
    shop.notification_emails = "shop@example.invalid"
    shop.save()
    return shop
