"""Gemeinsame Test-Einstellungen."""
import sys
import types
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
def ntfy_zaehler_frisch(monkeypatch):
    """Jeder Test beginnt mit dem vollen Tageslimit."""
    from signal_system import notify
    monkeypatch.setattr(notify, "KONTINGENT", notify.Kontingent())


@pytest.fixture(autouse=True)
def yahoo_frisch():
    """Die Merkfunktion „Yahoo bremst (429)“ gilt nur innerhalb eines Tests."""
    from signal_system import data
    data._YAHOO_GESPERRT["ja"] = False
    yield
    data._YAHOO_GESPERRT["ja"] = False


@pytest.fixture(autouse=True)
def kein_netz(monkeypatch):
    """Kein Test greift ins Internet: Was nicht ausdrücklich gefälscht ist, meldet sofort „keine Verbindung“."""
    import requests
    from signal_system import intraday
    from signal_system.data import KeineDaten

    def gesperrt(self, method, url, **kw):
        raise requests.ConnectionError(f"Netz in Tests gesperrt: {url}")

    def kein_yahoo(*a, **k):
        raise KeineDaten("Netz in Tests gesperrt")

    monkeypatch.setattr(requests.Session, "request", gesperrt)
    yfinance = types.ModuleType("yfinance")
    yfinance.Ticker = yfinance.download = kein_yahoo
    monkeypatch.setitem(sys.modules, "yfinance", yfinance)
    monkeypatch.setattr(intraday, "WARTEN_S", 0)
    monkeypatch.setattr(intraday, "SPEICHER", None)


@pytest.fixture(scope="session")
def _test_config(tmp_path_factory):
    """config.yaml mit fester Test-Watchlist (deutsche + US-Werte) und allen Terminländern:
    Die Tests sollen nicht davon abhängen, welche Aktien gerade beobachtet werden."""
    import yaml
    projekt = Path(__file__).resolve().parent.parent
    cfg = yaml.safe_load((projekt / "config.yaml").read_text(encoding="utf-8"))
    cfg["watchlist"] = yaml.safe_load((Path(__file__).resolve().parent / "test_watchlist.yaml").read_text(encoding="utf-8"))
    cfg.setdefault("termine", {})["makro_laender"] = ["USD", "EUR"]
    cfg["live"]["news_meldungen"] = "alle"
    # Die bestehenden Tests prüfen den vorsichtigen Plan; der 50-€-Hebel-Stil hat eigene Tests
    cfg["live"].setdefault("zock", {})["haupt"] = False
    # Ein Tages-Schwerpunkt (z. B. KI-Chips) gilt nur an einem Datum – eigene Tests setzen ihn selbst
    cfg["live"].pop("schwerpunkt", None)
    pfad = tmp_path_factory.mktemp("cfg") / "config.yaml"
    pfad.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return pfad


@pytest.fixture(autouse=True)
def feste_test_config(monkeypatch, _test_config):
    monkeypatch.setenv("SIGNAL_CONFIG", str(_test_config))
