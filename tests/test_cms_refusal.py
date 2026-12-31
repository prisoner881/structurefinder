"""After a refusal by data.cms.gov the remaining questions are asked once, without retries."""
from types import SimpleNamespace

import pytest

from structurefinder.sources.cms import DATASETS, Cms


@pytest.mark.parametrize("status,later", [(429, 0), (403, 0), (500, 2)])
def test_no_retries_after_a_refusal(status, later):
    asked = []

    def get(url, params=None, retries=3, timeout=None):
        asked.append(retries)
        if len(asked) == 3:     # an answer the shared cache holds
            return SimpleNamespace(status=200, ok=True, json=lambda: [
                {"ORGANIZATION NAME": "Widget Clinic LLC", "ORGANIZATION NAME - OWNER": "Acme Corp"}])
        return SimpleNamespace(status=status, ok=False, describe=lambda: f"HTTP {status}")

    ctx = SimpleNamespace(http=SimpleNamespace(get=get), error=lambda *a: None, mark=lambda *a: None)
    rows = Cms(ctx).owned_by(["Acme Corp"])
    assert asked == [2] + [later] * (len(DATASETS) - 1)
    assert [r.provider for r in rows] == ["Widget Clinic LLC"]
