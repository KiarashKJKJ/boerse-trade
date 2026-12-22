"""Was du selbst steuerst: Aktien in den Fokus nehmen, eine eigene Position melden, den Stand abrufen.

Die Tipps kommen von den Knöpfen unter den ntfy-Meldungen (knoepfe.py) oder aus der eigenen App. In ntfy gilt alles für alle, die das Thema
abonniert haben. In der App gehören eigene Käufe nur zu dem Handy, auf dem sie eingetragen sind, der Fokus gilt auch dort für alle.
Alles gilt nur für diesen Handelstag: Danach zählt wieder die Einstellung aus config.yaml.
"""
from __future__ import annotations

import math
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import datetime, timedelta

from .bilder import Linie
from .config import schwerpunkt
from .eilnews import _CHIPFIRMEN
from .knoepfe import HOECHSTENS, Knopf, Tipp
from .live_logik import WOCHENTAG_KURZ, handelstag, us_eroeffnung_berlin, us_schluss_berlin
from .nachricht import Nachricht
from .papierdepot import Papierdepot, PapierTrade
from .report import eur
from .risk import zock_einstellungen, zock_plan
from .sofort import handelsphase, pm_eur, pm_prozent

FOKUS_AKTIEN = 3        # mehr Aktien im Fokus wären wieder zu viele Meldungen
FOKUS_VORGABE = {
    "name": "Dein Fokus", "zeichen": "⭐", "index": {"Chip-Index": "^SOX"}, "sprung_faktor": 0.6,
    "nachrichten": {"yahoo_sekunden": 20, "google_sekunden": 120},
    "boersenstart": {"vorher_minuten": 10, "start_ab_minuten": 2, "takt_minuten": 5, "bis_minuten": 60, "danach_minuten": 30}}
FRISCH = timedelta(minutes=10)                  # Auf „Stand“ von heute Nacht wartet morgens niemand mehr
AUCH_SPAETER = ("fokus", "fokus-aus", "raus")   # … das gilt auch noch, wenn der Tipp erst später ankommt
HEBEL = (30, 50, 75, 100, 150)                  # zur Auswahl bei „Bin drin“
KO_NAHE = 0.25                                  # Warnung, wenn nur noch ein Viertel des Abstands zum Knock-out übrig ist

STAND, NEWS, WAEHLEN = Knopf("📊 Stand", "stand"), Knopf("📰 News", "news"), Knopf("⭐ Fokus wählen", "fokus-wahl")


def _prozent(x: float) -> str:
    """0.0162 -> „1,6 %“ (Abstände ohne Vorzeichen, unter 1 % genauer)."""
    return f"{x * 100:.{2 if x < 0.00995 else 1}f}".replace(".", ",") + " %"


def _und(namen: list[str]) -> str:
    return " und ".join([", ".join(namen[:-1]), namen[-1]] if len(namen) > 1 else namen)


def andere_hebel(hebel: float, anzahl: int = HOECHSTENS) -> list[int]:
    """Hebel zum Antippen: die nächsten neben dem angenommenen."""
    rest = sorted((h for h in HEBEL if abs(h / hebel - 1) > 0.12), key=lambda h: abs(math.log(h / hebel)))
    return sorted(rest[:anzahl])


class Bedienung:
    """Teil der LiveEngine. Nutzt deren cfg, zustand, depot, ticker, namen und senden()."""

    # ------------------------------------------------------------ Tipps annehmen
    def _tipps(self, jetzt: datetime):
        """Was in ntfy angetippt wurde. Die Antwort sehen alle: Tippen zwei kurz nacheinander dasselbe, genügt eine."""
        if self.mitleser is None:
            return
        for t in self.mitleser.neue():
            if t.aktie and t.aktie not in self.namen:
                continue
            zeit, kennung = datetime.fromtimestamp(t.zeit, jetzt.tzinfo), " ".join(x for x in (t.name, t.aktie, t.zusatz) if x)
            if jetzt - zeit > FRISCH and not (t.name in AUCH_SPAETER and zeit.date() == jetzt.date()):
                self.log(f"Tipp {kennung}: zu alt ({zeit:%d.%m. %H:%M})")
                if t.name == "drin" and zeit.date() == jetzt.date():  # sonst glaubt man, es wird aufgepasst
                    self.senden(f"⏳ „Bin drin“ zu {self.namen[t.aktie]} von {zeit:%H:%M} kam erst jetzt an\nNoch drin? Dann tippe noch einmal.",
                                art="antwort", symbol=t.aktie, nur_ntfy=True)
                continue
            if (letzter := self._tipp_zeit.get(kennung)) and abs(zeit - letzter) < timedelta(seconds=20):
                continue
            if t.aktie:  # „raus“ und gleich wieder „drin“ sind zwei Wünsche
                self._tipp_zeit = {k: z for k, z in self._tipp_zeit.items() if k.split()[1:2] != [t.aktie]}
            self._tipp_zeit[kennung] = zeit
            self.log(f"Tipp: {kennung}")
            try:
                self._tipp_ausfuehren(t, jetzt)
            except Exception as e:  # ein Tipp darf den Lauf nicht stören
                self.log(f"Tipp {kennung}: {type(e).__name__}: {e}")

    @contextmanager
    def _nur_fuer(self, handy: str):
        """In diesem Abschnitt geht es um die eigenen Käufe auf einem einzelnen Handy (leer: um die gemeinsamen aus ntfy)."""
        vorher, self._handy = self._handy, handy
        try:
            yield
        finally:
            self._handy = vorher

    def _tipp_aus_app(self, t: Tipp, handy: str, jetzt: datetime):
        """Käufe gehören zum Handy, der Fokus gilt für alle. Hebel und „raus“ treffen den eigenen Kauf, sonst den gemeinsamen aus ntfy."""
        eigene, gemeinsame = self.zustand.get("drin_app", {}).get(handy, {}), self.zustand.get("drin", {})
        privat = bool(handy) and (t.name == "drin" or (t.name in ("hebel", "raus") and (t.aktie in eigene or t.aktie not in gemeinsame)))
        self.log("Tipp aus der App: " + ("eigener Kauf" if privat else " ".join(x for x in (t.name, t.aktie, t.zusatz) if x)))
        with self._nur_fuer(handy if privat else ""):
            self._tipp_ausfuehren(t, jetzt)

    def _sagen(self, text: str, art: str = "antwort", problem: bool = False, **zubehoer):
        """Etwas zu eigenen Käufen: an alle, oder nur an das Handy, zu dem sie gehören. Dass ein Tipp geklappt hat, zeigt die App selbst.
        Dort kommt als Antwort nur an, was nicht geht (problem)."""
        if not (handy := self._handy):
            self.senden(text, art=art, **zubehoer)
            return
        if self.app is None or (art == "antwort" and not problem):
            return
        n = Nachricht(text, art, **{k: v for k, v in zubehoer.items() if k in ("symbol", "chart")})
        self.log(f"--- Nachricht nur an ein Handy ({art}) ---")  # das Protokoll auf GitHub ist öffentlich
        weg = (lambda x: self.app.antworten({"von": handy, "name": "tipp", "offen": True}, x)) if art == "antwort" else (lambda x: self.app.nur_an(handy, x))
        self._sendungen.append(self._app_pool.submit(self._sicher_senden, weg, n))

    def _tipp_ausfuehren(self, t: Tipp, jetzt: datetime):
        if t.name == "stand":
            self.senden(self.jetzt_text(jetzt), art="antwort", liste=self._uebersicht(jetzt, "Stand jetzt"), nur_ntfy=True, knoepfe=[WAEHLEN, NEWS])
        elif t.name == "news":
            self.senden(self.news_ueberblick_text(jetzt), art="antwort", nur_ntfy=True, knoepfe=[WAEHLEN, STAND])
        elif t.name == "fokus-wahl":
            self._fokus_auswahl(jetzt)
        elif not t.aktie:
            return
        elif t.name == "aktie":
            self.senden(self.aktie_kurz_text(t.aktie, jetzt), art="antwort", symbol=t.aktie, nur_ntfy=True,
                        chart=self._chart(t.aktie, jetzt, linien=self._ausloeser_linien(t.aktie, jetzt)))
        elif t.name == "fokus":
            self._fokus_dazu(t.aktie, jetzt)
        elif t.name == "fokus-aus":
            self._fokus_weg(t.aktie, jetzt)
        elif t.name == "drin" and t.zusatz in ("LONG", "SHORT"):
            self._bin_drin(t.aktie, t.zusatz, jetzt)
        elif t.name == "hebel" and t.zusatz.isdigit():
            self._hebel_setzen(t.aktie, int(t.zusatz), jetzt)
        elif t.name == "raus":
            self._bin_raus(t.aktie, jetzt)
        elif t.name == "doch":
            self._doch_drin(t.aktie, jetzt)

    # ------------------------------------------------------------ Welche Knöpfe unter welcher Meldung
    def _knoepfe_fuer(self, n: Nachricht) -> list[Knopf]:
        """Bis zu drei Knöpfe. Bei Nachrichten steht davor noch „Artikel lesen“, dann fällt der letzte weg."""
        fokus, sym = self._fokus_heute(self._jetzt), n.symbol if n.symbol in self.namen else ""
        if n.art == "start" and fokus:  # Zwischenstand zu den Aktien im Fokus
            return ([Knopf(f"🔎 {self.namen[s]}", f"aktie {s}") for s in fokus] + [WAEHLEN])[:HOECHSTENS]
        if not sym:
            return [WAEHLEN, STAND, NEWS]
        details, raus = Knopf("🔎 Details", f"aktie {sym}"), Knopf("❌ Bin raus", f"raus {sym}")
        stern = STAND if sym in fokus else Knopf("⭐ Fokus", f"fokus {sym}")
        if sym in self._drin():
            return [raus, STAND, details]
        if n.art == "antwort":
            return [Knopf("🟢 Bin Long", f"drin {sym} LONG"), Knopf("🔴 Bin Short", f"drin {sym} SHORT"),
                    Knopf("☆ Fokus aus", f"fokus-aus {sym}") if sym in fokus else stern]
        if n.art == "kauf" and (t := self.depot.offen_fuer(sym)):
            return [Knopf("✅ Bin drin", f"drin {sym} {t.richtung}"), details, stern]
        return [stern, details]

    # ------------------------------------------------------------ Fokus selbst wählen
    def _fokus_heute(self, jetzt: datetime) -> list[str]:
        sp = schwerpunkt(self.cfg, jetzt.date())
        return list(sp["symbole"]) if sp else []

    def _fokus_anwenden(self, jetzt: datetime) -> None:
        """Selbst gewählte Aktien gelten statt der Einstellung aus config.yaml, bis zum Ende dieses Handelstags."""
        self._jetzt = jetzt
        live, wahl, vorlage = self.cfg["live"], self.zustand.get("fokus_wahl") or {}, self._fokus_vorlage
        if wahl.get("bis", "") >= jetzt.date().isoformat():
            if vorlage is None:
                vorlage = self._fokus_vorlage = live.get("schwerpunkt") or {}
            aktien = [s for s in wahl["aktien"] if s in self.namen]
            neu = {**FOKUS_VORGABE, **vorlage, "symbole": aktien, "wichtig": aktien, "bis": wahl["bis"]}
            if not set(aktien) & set(_CHIPFIRMEN):
                neu["index"] = {}  # zu Tesla passt kein Chip-Index
        elif vorlage is not None:
            neu, self._fokus_vorlage = vorlage, None
        else:
            return
        if neu != live.get("schwerpunkt"):
            live["schwerpunkt"] = neu
            if self.ticker is not None:
                self.ticker.takte_anpassen(self.cfg)

    def _fokus_tag(self, jetzt: datetime):
        """Für diesen Tag gilt ein Tipp: heute, nach dem US-Börsenschluss der nächste Handelstag."""
        schluss, tag = us_schluss_berlin(jetzt), jetzt.date()
        if schluss and jetzt < schluss:
            return tag
        tag += timedelta(days=1)
        while not handelstag("US", tag):
            tag += timedelta(days=1)
        return tag

    def _fokus_setzen(self, aktien: list[str], bis: str, jetzt: datetime) -> None:
        self.zustand["fokus_wahl"] = {"bis": bis, "aktien": aktien}
        self._fokus_anwenden(jetzt)

    def _fokus_dazu(self, sym: str, jetzt: datetime):
        name, tag, heute = self.namen[sym], self._fokus_tag(jetzt), jetzt.date()
        wahl = self.zustand.get("fokus_wahl") or {}
        aktien = self._fokus_heute(jetzt) if tag == heute or wahl.get("bis") == tag.isoformat() else []
        if sym in aktien:
            self.senden(f"⭐ {name} ist schon im Fokus\nDer nächste Stand kommt von allein. „🔎 Details“ zeigt ihn sofort.", art="antwort", symbol=sym,
                        nur_ntfy=True, knoepfe=[Knopf("🔎 Details", f"aktie {sym}"), Knopf("☆ Fokus aus", f"fokus-aus {sym}")])
            return
        weg = aktien[:max(0, len(aktien) + 1 - FOKUS_AKTIEN)]
        bleibt = aktien[len(weg):]
        self._fokus_setzen(bleibt + [sym], tag.isoformat(), jetzt)
        zusatz = [f"Dafür ist {_und([self.namen[s] for s in weg])} raus: Mehr als {FOKUS_AKTIEN} Aktien auf einmal wären zu viele Meldungen."] if weg else []
        self.zustand["fokus_aktien"] = {"datum": heute.isoformat(), "aktien": bleibt}
        vorher = len(self.protokoll)
        if tag == heute:
            self._fokus_zugang(jetzt, zusatz)
        if len(self.protokoll) == vorher:  # Börse zu oder noch keine Kurse
            self.zustand["fokus_aktien"] = {"datum": heute.isoformat(), "aktien": bleibt + [sym]}
            wann = "heute" if tag == heute else f"am {WOCHENTAG_KURZ[tag.weekday()]} {tag:%d.%m.}"
            self.senden("\n".join([f"⭐ {name} ist {wann} im Fokus", "Überblick kurz vor dem US-Start, danach regelmäßig ein Stand. "
                                   "Wichtige Nachrichten und Kurssprünge kommen sofort.", *zusatz]), art="antwort", symbol=sym,
                        knoepfe=[WAEHLEN, Knopf("☆ Fokus aus", f"fokus-aus {sym}")])

    def _fokus_weg(self, sym: str, jetzt: datetime):
        aktien, heute = self._fokus_heute(jetzt), jetzt.date().isoformat()
        rest = [s for s in aktien if s != sym]
        if sym in aktien:
            self._fokus_setzen(rest, max(heute, (self.zustand.get("fokus_wahl") or {}).get("bis", "")), jetzt)
            self.zustand["fokus_aktien"] = {"datum": heute, "aktien": rest}  # kommt sie wieder dazu, meldet sie sich neu
        self.senden(f"☆ {self.namen[sym]} ist nicht mehr im Fokus\n" + (f"Weiter im Fokus: {_und([self.namen[s] for s in rest])}." if rest else
                                                                        "Es kommen wieder die normalen Meldungen zu allen Aktien."),
                    art="antwort", symbol=sym, nur_ntfy=True, knoepfe=[WAEHLEN, Knopf("⭐ Doch wieder", f"fokus {sym}")])

    def _fokus_auswahl(self, jetzt: datetime):
        """Alle anderen Aktien zum Antippen, drei je Meldung. Die mit der größten Bewegung kommen zuletzt und stehen damit in ntfy ganz oben."""
        fokus = self._fokus_heute(jetzt)
        werte = [(s, n, x[1] if (x := self._tagesbewegung(s, jetzt)) else None) for s, n in self.namen.items() if s not in fokus]
        werte.sort(key=lambda w: -abs(w[2] or 0))
        gruppen = [werte[i:i + HOECHSTENS] for i in range(0, len(werte), HOECHSTENS)]
        for i, gruppe in reversed(list(enumerate(gruppen))):
            zeilen = [" · ".join(n + (f" {pm_prozent(v)}" if v is not None else "") for _, n, v in gruppe)]
            if i == 0:
                zeilen += [f"Jetzt im Fokus: {_und([self.namen[s] for s in fokus])}."] if fokus else []
                zeilen.append("Die anderen Aktien stehen in den Meldungen darunter.")
            self.senden("\n".join(["⭐ Welche Aktie soll in den Fokus?" if i == 0 else f"⭐ … oder eine von diesen ({i + 1}/{len(gruppen)})", *zeilen]),
                        art="antwort", nur_ntfy=True, leise=i > 0, knoepfe=[Knopf(f"⭐ {n}", f"fokus {s}") for s, n, _ in gruppe])

    # ------------------------------------------------------------ „Bin drin“: eigene Position
    def _drin(self) -> dict[str, dict]:
        """Aktie -> {trade, letzte (Meldung), gemeldet, signal (Ziel und Stop vom Kaufsignal?)}"""
        if self._handy:
            return self.zustand.setdefault("drin_app", {}).setdefault(self._handy, {})
        return self.zustand.setdefault("drin", {})

    def _drin_plan(self, sym: str, richtung: str, kurs: float, jetzt: datetime, hebel: float | None = None) -> PapierTrade:
        """Eigene Position zum Kurs beim Antippen. Ohne eigene Angabe der Hebel, den auch ein Kaufsignal nehmen würde."""
        z = zock_einstellungen(self.cfg)
        p = zock_plan(richtung == "LONG", kurs, self._atr(sym, jetzt), {**self.cfg, "live": {**self.cfg["live"], "zock": {**z, "hebel": [hebel]}}} if hebel else self.cfg)
        return PapierTrade(id=f"du-{sym}", symbol=sym, name=self.namen[sym], richtung=richtung, region="US", waehrung=self._waehrung(sym),
                           einstieg=round(kurs, 4), zeit=jetzt.isoformat(timespec="seconds"), hebel=float(p["hebel"]), ko=round(p["ko"], 4),
                           stop=round(p["stop"], 4), stop_start=round(p["stop"], 4), ziel=round(p["ziel"], 4), einsatz=p["einsatz"], haltetage=0)

    def _marken_zeile(self, t: PapierTrade) -> str:
        return " · ".join(f"{name} {eur(x, symbol=t.waehrung)}" for name, x in (("🎯 Ziel", t.ziel), ("🛑 Stop", t.stop), ("💥 Knock-out etwa", t.ko)) if x)

    def _bin_drin(self, sym: str, richtung: str, jetzt: datetime):
        name, x, alt = self.namen[sym], self._tagesbewegung(sym, jetzt), self._drin().get(sym)
        if alt and alt["trade"]["richtung"] == richtung:
            alt["letzte"] = ""  # noch einmal getippt: gleich den Stand schicken
            return
        if handelsphase(jetzt) in ("nach", "zu"):
            self._sagen(f"🌙 {name}: Die US-Börse ist zu\nIch passe nur bis zum Börsenschluss auf. Bist du morgen noch drin, tippe dann noch einmal.",
                        art="antwort", problem=True, symbol=sym, nur_ntfy=True, knoepfe=[STAND, NEWS])
            return
        if x is None:
            self._sagen(f"🤷 Zu {name} habe ich gerade keinen Kurs\nTippe in ein, zwei Minuten noch einmal.", art="antwort", problem=True, symbol=sym, nur_ntfy=True)
            return
        kurs, signal = x[0], self.depot.offen_fuer(sym)
        if signal and signal.richtung == richtung and signal.ko and signal.vz * (kurs - signal.ko) > 0:  # Ziel, Stop und Knock-out wie im Kaufsignal
            t = replace(signal, einstieg=round(kurs, 4), zeit=jetzt.isoformat(timespec="seconds"), hebel=round(kurs / abs(kurs - signal.ko), 1), notizen=[])
        else:
            t, signal = self._drin_plan(sym, richtung, kurs, jetzt), None
        self._drin()[sym] = {"trade": asdict(t), "letzte": jetzt.isoformat(), "gemeldet": [], "signal": signal is not None}
        auf, takt = us_eroeffnung_berlin(jetzt), self._drin_takt()
        ab = "Ab jetzt" if jetzt >= auf else f"Ab {auf:%H:%M}"
        self._sagen("\n".join([
            f"✅ Notiert: {name} {richtung.title()}", f"Einstieg etwa {eur(kurs, symbol=t.waehrung)} (Kurs beim Antippen) · gerechnet mit {t.hebel:.0f}x Hebel",
            self._marken_zeile(t), "Hast du einen anderen Hebel? Tippe ihn an, sonst stimmen Gewinn und Warnung nicht.",
            f"{ab} kommt alle {takt:g} Minuten dein Stand und eine Warnung, bevor es zum Knock-out kommt."]),
            art="antwort", symbol=sym, chart=self._drin_chart(t, jetzt), knoepfe=[Knopf(f"Hebel {h}x", f"hebel {sym} {h}") for h in andere_hebel(t.hebel)])

    def _hebel_setzen(self, sym: str, hebel: int, jetzt: datetime):
        d = self._drin().get(sym)
        if d is None:
            self._sagen(f"👌 {self.namen[sym]}: Hier läuft gerade kein „Bin drin“", art="antwort", problem=True, symbol=sym, nur_ntfy=True)
            return
        if hebel not in HEBEL:
            return
        alt = PapierTrade(**d["trade"])
        t = replace(self._drin_plan(sym, alt.richtung, alt.einstieg, jetzt, hebel), zeit=alt.zeit)
        d.update(trade=asdict(t), signal=False, letzte=jetzt.isoformat(), gemeldet=[])
        self._sagen(f"⚙️ {t.name} {t.richtung.title()}: ab jetzt mit {hebel}x Hebel\n{self._marken_zeile(t)}", art="antwort", symbol=sym, chart=self._drin_chart(t, jetzt),
                    knoepfe=[Knopf(f"Hebel {h}x", f"hebel {sym} {h}") for h in andere_hebel(hebel, 2)] + [Knopf("❌ Bin raus", f"raus {sym}")])

    def _bin_raus(self, sym: str, jetzt: datetime):
        name, d = self.namen[sym], self._drin().pop(sym, None)
        if d is None:
            self._sagen(f"👌 {name}: Hier läuft gerade kein „Bin drin“", art="antwort", problem=True, symbol=sym, nur_ntfy=True)
            return
        if not self._handy:
            self.zustand["drin_zuletzt"] = {sym: d}
        t, x = PapierTrade(**d["trade"]), self._tagesbewegung(sym, jetzt)
        z = [f"❌ {name} {t.richtung.title()} beendet"]
        if x:
            r = Papierdepot.rendite(t, x[0], jetzt, self.cfg)
            z.append(f"Seit {datetime.fromisoformat(t.zeit):%H:%M} ca. {pm_prozent(r, 0)}, das sind {pm_eur(t.einsatz * r)} bei {eur(t.einsatz, 0)} Einsatz.")
        z.append("Dazu kommen keine Stände und keine Warnungen mehr. Ist noch jemand von euch drin? Dann tippe „↩️ Noch drin“.")
        self._sagen("\n".join(z), art="antwort", symbol=sym, knoepfe=[Knopf("↩️ Noch drin", f"doch {sym}"), STAND])

    def _doch_drin(self, sym: str, jetzt: datetime):
        d = (self.zustand.get("drin_zuletzt") or {}).get(sym)
        if d and sym not in self._drin() and d["trade"]["zeit"].startswith(jetzt.date().isoformat()):
            self._drin()[sym] = {**d, "letzte": ""}
            self.zustand["drin_zuletzt"] = {}

    def _drin_takt(self) -> float:
        return float(self.cfg["live"].get("fokus_intervall_minuten", 5))

    def _drin_chart(self, t: PapierTrade, jetzt: datetime):
        return self._chart(t.symbol, jetzt, linien=[Linie(t.einstieg, "Einstieg", "kauf"), Linie(t.ziel, "Ziel", "ziel"), Linie(t.stop, "Stop", "stop")]
                           + ([Linie(t.ko, "KO", "ko")] if t.ko else []))

    def _eigene_positionen(self, jetzt: datetime):
        for handy in ["", *self.zustand.get("drin_app", {})]:
            with self._nur_fuer(handy):
                self._positionen_pruefen(jetzt)
        if self.zustand.get("drin_app"):
            self.zustand["drin_app"] = {h: drin for h, drin in self.zustand["drin_app"].items() if drin}

    def _positionen_pruefen(self, jetzt: datetime):
        """Zu jeder Aktie mit „Bin drin“: alle paar Minuten der Stand, dazwischen sofort eine Meldung am Ziel, am Stop und nahe am Knock-out."""
        drin, heute = self._drin(), jetzt.date().isoformat()
        for sym in [s for s, d in drin.items() if not d["trade"]["zeit"].startswith(heute)]:
            drin.pop(sym)  # von gestern (so angekündigt: Mit dem Börsenschluss ist Schluss)
        if not drin or handelsphase(jetzt) != "offen":
            return
        faellig, staende = [], {}
        schluss = us_schluss_berlin(jetzt)
        for sym, d in list(drin.items()):
            x = self._tagesbewegung(sym, jetzt)
            if x is None:
                continue
            t, kurs = PapierTrade(**d["trade"]), x[0]
            if d["signal"] and (s := self.depot.offen_fuer(sym)):
                t.stop = s.stop  # wird bei Gewinn nachgezogen
            elif d["signal"]:  # Die Verkaufsmeldung ist raus, aber du bist noch drin: ab hier selbst auf Ziel und Stop achten
                d["signal"] = False
                d["gemeldet"] += [n for n, da in (("ziel", t.vz * (kurs - t.ziel) >= 0), ("stop", t.vz * (kurs - t.stop) <= 0)) if da]
            if self._drin_alarm(sym, d, t, kurs, jetzt):
                continue
            staende[sym] = self._drin_stand(t, kurs, jetzt)
            if schluss and schluss - jetzt <= timedelta(minutes=15) and "schluss" not in d["gemeldet"]:
                d["gemeldet"].append("schluss")
                staende[sym].append(f"⏰ Um {schluss:%H:%M} schließt die Börse. Über Nacht kann der Kurs über die Knock-out-Marke springen. "
                                    "Danach kommen dazu keine Stände mehr.")
                faellig.append(sym)
            elif not d["letzte"] or jetzt >= datetime.fromisoformat(d["letzte"]) + timedelta(minutes=self._drin_takt(), seconds=-5):
                faellig.append(sym)
        if not faellig:
            return
        for sym in staende:  # Ist eine fällig, kommen alle zusammen: eine Meldung statt zwei
            drin[sym]["letzte"] = jetzt.isoformat()
        reihe = faellig + [s for s in staende if s not in faellig]
        knoepfe = [Knopf("❌ Bin raus" if len(reihe) == 1 else f"❌ {self.namen[s]} raus", f"raus {s}") for s in reihe] + [STAND]
        charts = [c for s in reihe[:2] if (c := self._drin_chart(PapierTrade(**drin[s]["trade"]), jetzt))]
        self._sagen("\n\n".join("\n".join(staende[s]) for s in reihe), art="info", symbol=reihe[0], dringend=False, knoepfe=knoepfe[:HOECHSTENS],
                    **({"chart": charts[0], "weitere": charts[1:]} if charts else {}))

    def _drin_alarm(self, sym: str, d: dict, t: PapierTrade, kurs: float, jetzt: datetime) -> bool:
        """Was nicht bis zum nächsten Stand warten kann. Ziel und Stop meldet beim Kaufsignal schon die Verkaufsmeldung."""
        w, name, r = t.waehrung, f"{t.name} {t.richtung.title()}", Papierdepot.rendite(t, kurs, jetzt, self.cfg)
        uebrig = t.vz * (kurs - t.ko) / abs(t.einstieg - t.ko) if t.ko and t.ko != t.einstieg else 1.0
        gewinn = f"ca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)})"
        if uebrig <= 0:
            self._drin().pop(sym)
            text = (f"💥 {name}: Knock-out-Marke {eur(t.ko, symbol=w)} erreicht\nLiegt deine Schwelle dort, ist der Einsatz weg. "
                    "Schau in Trade Republic nach: Bist du noch drin, liegt sie weiter weg. Dazu kommen keine Stände mehr.")
        elif uebrig <= KO_NAHE and "ko" not in d["gemeldet"]:
            d["gemeldet"] += ["ko", "stop"]
            text = (f"⚠️ {name}: nur noch {_prozent(abs(kurs / t.ko - 1))} bis zum Knock-out\n{gewinn[0].upper() + gewinn[1:]} · Kurs {eur(kurs, symbol=w)} · "
                    f"Knock-out etwa {eur(t.ko, symbol=w)}\nBeim Knock-out ist der ganze Einsatz weg. Jetzt verkaufen rettet den Rest.")
        elif not d["signal"] and t.vz * (kurs - t.ziel) >= 0 and "ziel" not in d["gemeldet"]:
            d["gemeldet"].append("ziel")
            text = f"🎯 {name}: Ziel erreicht, {gewinn}\nKurs {eur(kurs, symbol=w)}. Jetzt verkaufen sichert den Gewinn."
        elif not d["signal"] and t.vz * (kurs - t.stop) <= 0 and "stop" not in d["gemeldet"]:
            d["gemeldet"].append("stop")
            text = (f"🛑 {name}: Stop erreicht, {gewinn}\nKurs {eur(kurs, symbol=w)}. Nach deinem Plan jetzt verkaufen. "
                    f"Bis zum Knock-out sind es noch {_prozent(abs(kurs / t.ko - 1))}.")
        else:
            return False
        d["letzte"] = jetzt.isoformat()
        self._sagen(text, art="alarm", symbol=sym, chart=self._drin_chart(t, jetzt))
        return True

    def _drin_stand(self, t: PapierTrade, kurs: float, jetzt: datetime) -> list[str]:
        w, r, zum_ziel = t.waehrung, Papierdepot.rendite(t, kurs, jetzt, self.cfg), t.vz * (t.ziel / kurs - 1)
        z = [f"💼 {t.name} {t.richtung.title()}: ca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)}) seit {datetime.fromisoformat(t.zeit):%H:%M}",
             f"Kurs {eur(kurs, symbol=w)} · Einstieg etwa {eur(t.einstieg, symbol=w)} · {t.hebel:.0f}x",
             f"🎯 Ziel {eur(t.ziel, symbol=w)}: " + (f"noch {_prozent(zum_ziel)}" if zum_ziel > 0 else "erreicht")
             + (f" · 💥 Knock-out etwa {eur(t.ko, symbol=w)}: noch {_prozent(abs(kurs / t.ko - 1))}" if t.ko else "")]
        if t.vz * (kurs - t.stop) <= 0:
            z.append(f"🛑 Der Kurs steht {'unter' if t.vz > 0 else 'über'} dem Stop ({eur(t.stop, symbol=w)}): Nach dem Plan wäre schon verkauft.")
        elif ik := self._intraday(t.symbol, jetzt):
            fuer = [t.vz * (ik["kurs"] - ik["vwap"]) > 0, t.vz * (ik["ema9"] - ik["ema21"]) > 0]
            z.append("✅ Kurs und Trend laufen für dich." if all(fuer) else "➖ Gerade keine klare Richtung." if any(fuer) else "⚠️ Kurs und Trend laufen gegen dich.")
        return z

    def _drin_kurz(self, jetzt: datetime, symbol: str = "") -> list[str]:
        """„✅ Bei euch: Nvidia Long seit 16:05, ca. +18 % (+9 €)“ für „Stand jetzt“ und die Details zur Aktie. In der App dazu die eigenen Käufe („Bei dir“)."""
        z, eigene = [], self.zustand.get("drin_app", {}).get(self._handy, {})
        for wo, sym, d in [("Bei dir", s, d) for s, d in eigene.items()] + [("Bei euch", s, d) for s, d in self.zustand.get("drin", {}).items()]:
            if (not symbol or sym == symbol) and (x := self._tagesbewegung(sym, jetzt)):
                t = PapierTrade(**d["trade"])
                r = Papierdepot.rendite(t, x[0], jetzt, self.cfg)
                z.append(f"✅ {wo}: {t.name} {t.richtung.title()} seit {datetime.fromisoformat(t.zeit):%H:%M}, ca. {pm_prozent(r, 0)} ({pm_eur(t.einsatz * r)})")
        return z

    # ------------------------------------------------------------ Einmalige Erklärung
    def _knoepfe_erklaeren(self, jetzt: datetime):
        if self.mitleser is None or not self.mitleser.verbunden or self.zustand.get("knoepfe_erklaert"):
            return
        self.zustand["knoepfe_erklaert"] = jetzt.isoformat(timespec="minutes")
        self.senden("👆 Neu: Knöpfe unter den Meldungen\n"
                    "⭐ Fokus: Diese Aktie heute genauer beobachten.\n"
                    f"✅ Bin drin: steht unter jedem Kaufsignal. Dann kommt alle {self._drin_takt():g} Minuten dein Stand und eine Warnung vor dem Knock-out.\n"
                    "🔎 Details: alles zu einer Aktie. Dort kannst du auch einen eigenen Kauf eintragen.\n"
                    "Du findest sie in der ntfy-App unter der Meldung. Die Antwort kommt nach ein paar Sekunden als neue Meldung, Mo–Fr 6:30–22:20. "
                    "Was einer von euch antippt, gilt für alle.", art="info", nur_ntfy=True, knoepfe=[WAEHLEN, STAND, NEWS])
