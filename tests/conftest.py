"""Gemeinsame Test-Einstellungen."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(autouse=True)
def kein_echtes_claude_code(monkeypatch, tmp_path_factory):
    """Kein Test startet das echte Claude Code (das würde dein Abo-Limit nutzen)."""
    from signal_system import ki
    monkeypatch.setenv("SIGNAL_CLAUDE_BEFEHL", str(tmp_path_factory.getbasetemp() / "kein-claude"))
    monkeypatch.setattr(ki, "_ANMELDUNG", {})


@pytest.fixture(autouse=True)
def keine_echten_push_nachrichten(monkeypatch):
    """Kein Test schickt echte Push-Nachrichten an das ntfy-Thema aus config.yaml:
    ein ungültiges NTFY_THEMA schaltet ntfy ab. Tests für ntfy setzen ein eigenes Thema."""
    monkeypatch.setenv("NTFY_THEMA", "aus (Tests)")


@pytest.fixture(autouse=True)
def yahoo_frisch():
    """Die Merkfunktion „Yahoo bremst (429)“ gilt nur innerhalb eines Tests."""
    from signal_system import data
    data._YAHOO_GESPERRT["ja"] = False
    yield
    data._YAHOO_GESPERRT["ja"] = False
