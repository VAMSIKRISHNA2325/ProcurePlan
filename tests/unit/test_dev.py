import pytest
from scripts.dev import disposable


def test_destructive_target_requires_acknowledgement_and_disposable_database(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    assert disposable("postgresql://user@localhost/procureplan_test", True) == "procureplan_test"
    for url, acknowledged in [
        ("postgresql://user@localhost/procureplan_dev", True),
        ("postgresql://user@localhost/procureplan_test", False),
        ("postgresql://user@localhost/production", True),
    ]:
        with pytest.raises(ValueError, match="Refusing"):
            disposable(url, acknowledged)
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="production"):
        disposable("postgresql://user@localhost/procureplan_test", True)
