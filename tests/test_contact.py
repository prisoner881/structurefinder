import dataclasses

import pytest

from structurefinder import config as cfg

CLS = next(v for v in vars(cfg).values() if dataclasses.is_dataclass(v) and "contact" in {f.name for f in dataclasses.fields(v)})
AGENT = next(n for n, v in vars(CLS).items() if isinstance(v, property) and "data APIs" in (v.__doc__ or ""))


@pytest.mark.parametrize("contact,kept", [
    ("me@example.org", True), ("https://example.org/bot", True), ("Example Org ops@example.org", True),
    ("$(grep -o '[A-Za-z]*@[A-Za-z]*' file | head -1)", False), ("$(grep", False), ("nobody", False)])
def test_only_an_address_is_sent_as_the_contact(contact, kept):
    assert (contact in getattr(CLS(contact=contact), AGENT)) is kept
