"""Per-laptop startup configuration must not reuse or replace local secrets."""

from urllib.parse import urlsplit

import pytest

from scripts import dev


@pytest.fixture
def laptop(tmp_path, monkeypatch):
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    for key in ("WEB_PORT", "POSTGRES_PORT", "APP_ORIGIN"):
        monkeypatch.delenv(key, raising=False)
    return tmp_path


def read_environment(path):
    return dict(line.split("=", 1) for line in path.read_text().splitlines())


def test_new_laptop_gets_its_own_secret_and_matching_connection(laptop):
    env = dev.ensure_environment()
    values = read_environment(env)
    assert len(values["POSTGRES_PASSWORD"]) >= 36
    database = urlsplit(values["DATABASE_URL"].replace("postgresql+psycopg", "postgresql"))
    assert database.password == values["POSTGRES_PASSWORD"]
    assert database.hostname == "127.0.0.1" and database.port == 55432
    assert values["APP_ORIGIN"] == "http://localhost:3140"
    assert values["ENVIRONMENT"] == "development"


def test_existing_laptop_configuration_is_never_replaced(laptop, monkeypatch):
    env = laptop / ".env"
    original = b"POSTGRES_PASSWORD=existing-local-secret\nWEB_PORT=3199\n"
    env.write_bytes(original)
    monkeypatch.setenv("WEB_PORT", "3143")
    assert dev.ensure_environment().read_bytes() == original


def test_isolated_ports_are_consistent(laptop, monkeypatch):
    monkeypatch.setenv("WEB_PORT", "3143")
    monkeypatch.setenv("POSTGRES_PORT", "55435")
    monkeypatch.setenv("APP_ORIGIN", "http://127.0.0.1:3143/")
    values = read_environment(dev.ensure_environment())
    assert values["APP_ORIGIN"] == "http://127.0.0.1:3143"
    assert values["POSTGRES_PORT"] == "55435" and values["WEB_PORT"] == "3143"
    assert "@127.0.0.1:55435/procureplan_dev" in values["DATABASE_URL"]


@pytest.mark.parametrize("settings", [
    {"WEB_PORT": "0"}, {"POSTGRES_PORT": "65536"},
    {"APP_ORIGIN": "https://example.com:3140"},
    {"APP_ORIGIN": "http://localhost:3199"},
    {"APP_ORIGIN": "http://localhost:3140/path"},
])
def test_invalid_local_configuration_leaves_no_environment_file(laptop, monkeypatch, settings):
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        dev.ensure_environment()
    assert not (laptop / ".env").exists()
