import pytest


@pytest.fixture(autouse=True)
def isolated_cwd(tmp_path, monkeypatch):
    """Run every test in its own temp dir so tests never touch the real data/ folder."""
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    # Settings in the operator's shell must not change results or send test events to a real OBEOS.
    for name in ("THREE_THOUSAND_SOURCE", "THREE_THOUSAND_DATA_DIR", "OBEOS_EVENT_URL", "OBEOS_DELIVERY_DB"):
        monkeypatch.delenv(name, raising=False)
