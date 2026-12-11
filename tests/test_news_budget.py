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


def test_reddit_trends_zaehlt_namen_und_kuerzel(monkeypatch):
    from datetime import datetime, timezone
    cfg = lade_config()
    cfg["news"]["community_feeds"] = [{"name": "r/test", "url": "x"}]
    jetzt = datetime.now(timezone.utc)
    titel = ["NVDA calls printing", "Nvidia earnings next week?", "$TSLA to the moon", "Metall ist teuer", "ARMED and ready"]
    monkeypatch.setattr(news, "hole_feed", lambda *a: [news.Meldung(t, "l", "r", jetzt) for t in titel])
    trends = dict(news.reddit_trends(cfg))
    assert trends["Nvidia"] == 2 and trends["Tesla"] == 1
    assert "Meta" not in trends and "Arm" not in trends
