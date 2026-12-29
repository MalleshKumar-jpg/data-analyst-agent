import pytest

from agent import user_notes


@pytest.fixture(autouse=True)
def own_notes_folder(monkeypatch, tmp_path):
    """Keep the tests away from the notes the user has saved."""
    monkeypatch.setattr(user_notes, "FOLDER", tmp_path / "notes")
