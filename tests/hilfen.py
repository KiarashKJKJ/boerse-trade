"""Gemeinsame Hilfsmittel für die Tests (künstliche Kurse, gefälschte HTTP-Antworten)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

BERLIN = ZoneInfo("Europe/Berlin")
NEW_YORK = ZoneInfo("America/New_York")


def kunstkurs(drift: float, vola: float = 0.012, tage: int = 600, seed: int = 1, start: float = 100.0,
              ende: str | pd.Timestamp | None = None) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, vola, tage)
    close = start * np.exp(np.cumsum(r))
    open_ = np.r_[start, close[:-1]] * np.exp(rng.normal(0, vola / 4, tage))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, vola / 2, tage)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, vola / 2, tage)))
    ende = pd.Timestamp(ende) if ende is not None else pd.Timestamp.today().normalize()
    idx = pd.bdate_range(end=ende, periods=tage)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": 1e6}, index=idx)


class FakeAntwort:
    def __init__(self, status: int = 200, daten=None, text: str = ""):
        self.status_code = status
        self._daten = daten
        self.text = text or (json.dumps(daten) if daten is not None else "")
        self.ok = 200 <= status < 300

    def json(self):
        if self._daten is None:
            raise ValueError("kein JSON")
        return self._daten

    def raise_for_status(self):
        import requests
        if not self.ok:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def schreibe_tageskurse(ordner: Path, kurse: dict[str, pd.DataFrame]):
    ziel = ordner / "data" / "kurse"
    ziel.mkdir(parents=True, exist_ok=True)
    for sym, df in kurse.items():
        df.rename_axis("date").to_csv(ziel / f"{sym.replace('^', 'IDX_')}.csv")


def schreibe_intraday(ordner: Path, symbol: str, balken: list[tuple[datetime, float, float, float, float, float]],
                      vortag: float | None = None):
    """balken: (zeit, open, high, low, close, volume); zeit zeitzonenbewusst."""
    ziel = ordner / "data" / "intraday"
    ziel.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(balken, columns=["time", "open", "high", "low", "close", "volume"])
    df["time"] = [t.isoformat() for t in df["time"]]
    if vortag is not None:
        df["vortag"] = vortag
    df.to_csv(ziel / f"{symbol.replace('^', 'IDX_')}.csv", index=False)


def tagesbalken(tag: datetime, start: str, anzahl: int, preise: list[float], volumen: float = 1000.0,
                tz: ZoneInfo = NEW_YORK, spanne: float = 0.0) -> list[tuple]:
    """5-Minuten-Kerzen ab tag+start; preise[i] = Schlusskurs der i-ten Kerze."""
    h, m = map(int, start.split(":"))
    t0 = datetime(tag.year, tag.month, tag.day, h, m, tzinfo=tz)
    balken, vorher = [], preise[0]
    for i in range(anzahl):
        c = preise[i]
        o = vorher
        balken.append((t0 + timedelta(minutes=5 * i), o, max(o, c) + spanne, min(o, c) - spanne, c, volumen))
        vorher = c
    return balken


_FAKE_CLAUDE = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
hier = Path(__file__).resolve().parent
if sys.argv[1:3] == ["auth", "status"]:
    s = json.loads((hier / "status.json").read_text(encoding="utf-8"))
    print(json.dumps(s))
    sys.exit(0 if s.get("loggedIn") else 1)
eingabe = sys.stdin.read()
with open(hier / "aufrufe.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "eingabe": eingabe, "cwd": os.getcwd(),
                        "api_key": "ANTHROPIC_API_KEY" in os.environ}) + "\\n")
liste = json.loads((hier / "antworten.json").read_text(encoding="utf-8"))
a = liste.pop(0) if liste else {"type": "result", "subtype": "success", "is_error": False, "result": ""}
(hier / "antworten.json").write_text(json.dumps(liste), encoding="utf-8")
if a.get("_roh"):
    sys.stdout.write(a.get("stdout", "")); sys.stderr.write(a.get("stderr", "")); sys.exit(a.get("code", 0))
print(json.dumps(a))
'''


class FakeClaude:
    """Gefälschtes `claude`-Programm (Claude Code): feste Antworten, protokolliert jeden Aufruf."""

    def __init__(self, ordner: Path):
        ordner.mkdir(parents=True, exist_ok=True)
        self.pfad = ordner / "claude"
        self.pfad.write_text(_FAKE_CLAUDE, encoding="utf-8")
        self.pfad.chmod(0o755)
        self._ordner = ordner
        self.anmeldung({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "pro"})
        self.antworten([])

    def anmeldung(self, status: dict):
        (self._ordner / "status.json").write_text(json.dumps(status), encoding="utf-8")

    def antworten(self, liste: list):
        (self._ordner / "antworten.json").write_text(json.dumps(liste), encoding="utf-8")

    def aufrufe(self) -> list[dict]:
        log = self._ordner / "aufrufe.jsonl"
        return [json.loads(z) for z in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def ergebnis(struktur: dict | None = None, text: str = "", fehler: bool = False) -> dict:
    """Antwort von `claude -p --output-format json`."""
    a = {"type": "result", "subtype": "success", "is_error": fehler, "result": text, "session_id": "s"}
    if struktur is not None:
        a["structured_output"] = struktur
    return a


def vorsichtig(cfg: dict) -> dict:
    """Die Tests prüfen die vorsichtigen Standardwerte – unabhängig davon, wie risikofreudig
    die eigene config.yaml gerade eingestellt ist."""
    cfg["konto"].update(kapital_eur=10000, risiko_pro_trade=0.01, max_totalverlust_pro_position=0.04, max_hebel=5)
    cfg["risiko"].update(stop_atr_faktor=2.0, ko_puffer_atr_faktor=1.5, min_ko_abstand=0.08, max_risiko_score_trade=7)
    cfg["signal"].update(schwelle_long=0.40, schwelle_short=-0.40)
    cfg["markt"].update(nasdaq="", us_future="", update={}, update_vorboerse={})  # ohne Netz: nur die Test-Indizes
    cfg["live"]["marktupdate_stunden"] = []
    cfg["news"]["community_feeds"] = []
    cfg["live"]["max_offene_signale"] = cfg["konto"]["max_positionen"]  # kein Reddit im Test
    cfg["live"].update(kandidat_schwelle=0.30, kandidat_min_relvolumen=1.5, abendbilanz_uhrzeit="22:15")
    cfg["live"].setdefault("zock", {})["haupt"] = False  # vorsichtiger Plan statt 50 € mit 30x–150x
    return cfg
