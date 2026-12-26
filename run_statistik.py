#!/usr/bin/env python3
"""Statistik je Aktie: Was kam nach einem ähnlichen Start, wann bewegt sie sich am stärksten, und wie sehr macht sie den Markt mit?

    python run_statistik.py

Läuft auf GitHub jeden Sonntag mit dem Backtest, dauert etwa eine Minute und schreibt data/statistik.json. Von dort kommt sie in die App
(signal_system/statistik.py). Gedruckt wird nur, was zum Nachprüfen nötig ist: Anteile und Prozente, keine Kurse.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime

from signal_system import konsole_utf8, push, statistik
from signal_system.config import lade_config
from signal_system.kurse import lade_alle
from signal_system.live_logik import BERLIN


def main() -> int:
    cfg, jetzt = lade_config(), datetime.now(BERLIN)
    aktien = [a["symbol"] for a in cfg["watchlist"]]
    alle = list(dict.fromkeys([*aktien, *(a.get("markt", "QQQ") for a in cfg["watchlist"])]))
    taeglich, fuenfer = laden(alle, "1d", "10y", bereinigt=True), laden(aktien, "5m", "60d")
    if len([s for s in aktien if s in taeglich]) < len(aktien) / 2:
        print(f"Statistik: nur {len(taeglich)} von {len(alle)} Kursreihen bekommen, es bleibt bei der letzten Rechnung")
        return 1
    d = statistik.rechne(taeglich, fuenfer, cfg, jetzt)
    statistik.merke(d)
    print(f"Statistik bis {d['bis']}, {len(d['aktien'])} Aktien, für die App {len(push.b64(push.einpacken(d, bytes(16), 'statistik')))} Zeichen, "
          f"ungepackt {len(json.dumps(d, ensure_ascii=False, separators=(',', ':')))}")
    print("Starts: am Abend höher als zur Eröffnung, je 50 (n = seltener vorgekommen). Uhr: wildeste und ruhigste halbe Stunde seit Börsenstart, deutsche Zeit")
    stufen = (1, 2, 3, 5)
    print(f"{'':<6}{'seit':>11}" + "".join(f"{f'{-s:+} %'.replace('-', '−'):>9}" for s in reversed(stufen)) + "".join(f"{f'{s:+} %':>9}" for s in stufen)
          + f"{'immer':>7}   Uhr, dann: geht mit dem Markt, mit der Gruppe")
    for s, x in d["aktien"].items():
        st, u = x["st"], x.get("uh")
        werte = [st["u"][d["stufen"].index(p)] for p in reversed(stufen)] + [st["o"][d["stufen"].index(p)] for p in stufen]
        zeile = f"{s:<6}{x['seit']:>11}" + "".join(f"{'–' if w is None else str(w[1]) if w[0] == statistik.FAELLE else f'{w[1]}/{w[0]}':>9}" for w in werte)
        zeile += f"{50 * st['a'][1] / st['a'][0]:>7.0f}   "
        if u:
            boerse, erste = range(statistik.BOERSE, statistik.HALBE), next(i for i in range(statistik.HALBE) if u[i][0])
            oben, unten = max(boerse, key=lambda i: u[i][0]), min(boerse, key=lambda i: u[i][0])
            zeile += f"{_zeit(oben)} {u[oben][0] / 100:.2f} % (wild {u[oben][1] / 100:.2f} %), {_zeit(unten)} {u[unten][0] / 100:.2f} %, vorbörslich {max(u[i][0] for i in range(statistik.BOERSE)) / 100:.2f} %"
            zeile += f" (Kurse erst ab {_zeit(erste)})" if erste else ""
        elif s in fuenfer:
            zeile += f"keine Uhr: {len(fuenfer[s])} Kerzen an {len(set(fuenfer[s].index.date))} Tagen"
        print(zeile + (f" · {x['b'][0]} {x['b'][1]:.2f}" if x.get("b") else "") + (f" · Gruppe {x['g']:.2f}" if x.get("g") else ""))
    return 0


def laden(symbole: list[str], takt: str, zeitraum: str, **mehr) -> dict:
    """Beim ersten Versuch stolpert yfinance oft über einzelne Aktien: Die werden gleich noch einmal geholt."""
    da = lade_alle(symbole, takt, zeitraum, **mehr)
    if fehlen := [s for s in symbole if s not in da]:
        da |= lade_alle(fehlen, takt, zeitraum, **mehr)
        if fehlen := [s for s in fehlen if s not in da]:
            print(f"Statistik: keine Kurse ({takt}) zu {', '.join(fehlen)}")
    return da


def _zeit(nummer: int) -> str:
    """Halbe Stunden ab 10 Uhr, 11 → „15:30“"""
    return f"{10 + nummer // 2}:{'30' if nummer % 2 else '00'}"


if __name__ == "__main__":
    konsole_utf8()
    sys.exit(main())
