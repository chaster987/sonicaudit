"""Never mix synthetic fixtures with a developer's library history."""

import pytest


@pytest.fixture(autouse=True)
def isolated_index(tmp_path, monkeypatch):
	monkeypatch.setenv("SONICAUDIT_DB", str(tmp_path.parent / (tmp_path.name + ".db")))
