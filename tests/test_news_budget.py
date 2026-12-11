import time

from signal_system import news
from signal_system.config import lade_config


def test_volle_suche_haelt_zeitbudget(monkeypatch):
    cfg = lade_config()
    cfg["news"]["voll_budget_sekunden"] = 0.5
    cfg["news"]["allgemeine_feeds"] = []
    cfg["quellen"] = {"finnhub": "aus", "x": "aus"}

    def langsam(url, quelle, *a):
        time.sleep(0.3 if "yahoo" in url else 0)
        return []

    monkeypatch.setattr(news, "hole_feed", langsam)
    start = time.monotonic()
    ergebnis = news.sammle_nachrichten(cfg, pause_s=0)
    assert time.monotonic() - start < 3
    assert "_MARKT" in ergebnis
