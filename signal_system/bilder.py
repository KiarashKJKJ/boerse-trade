"""Bilder für die Nachrichten: Kerzen-Chart (mit Kauf, Stop, Ziel und Knock-out) und Tagesübersicht.

Gezeichnet wird nur mit Pillow, in rund einer Zehntelsekunde. Die Farben für steigende und fallende
Kerzen sind so gewählt, dass man sie auch bei Rot-Grün-Schwäche unterscheiden kann.
"""
from __future__ import annotations

import io
import math
import time
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from PIL import Image, ImageDraw, ImageFont

BERLIN = ZoneInfo("Europe/Berlin")
NEW_YORK = ZoneInfo("America/New_York")
SCHRIFT = Path(__file__).resolve().parent / "schrift"

HINTERGRUND = "#0e1320"
GITTER = "#1d2535"
TRENNER = "#3a4660"
TEXT = "#f2f4f8"
LEISE = "#9aa5b8"
HOCH, RUNTER = "#26a69a", "#ef5350"
BLAU = "#4c8dff"
HELL = "#e6e9ef"

BREITE, HOEHE = 1200, 900
WOCHENTAGE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


@dataclass
class Linie:
    """Waagerechte Marke im Chart. art: kauf, ziel, stop, ko, long, short, kurs."""
    preis: float
    name: str
    art: str = "kurs"


@dataclass
class Marke:
    """Zeitpunkt im Chart, z. B. wann eine Nachricht kam oder gekauft wurde."""
    zeit: datetime
    name: str
    preis: float | None = None


FARBE = {"kauf": HELL, "ziel": HOCH, "stop": RUNTER, "ko": "#7a2230", "long": HOCH, "short": RUNTER, "kurs": BLAU}


@lru_cache(maxsize=32)
def _schrift(groesse: int, fett: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(SCHRIFT / f"Inter-{'SemiBold' if fett else 'Regular'}.otf"), groesse)


def _zahl(x: float, stellen: int = 2) -> str:
    return f"{x:,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _prozent(v: float, stellen: int = 1) -> str:
    v = round(v * 100, stellen) + 0.0
    return f"{'+' if v > 0 else '−' if v < 0 else '±'}{_zahl(abs(v), stellen)} %"


def _auf_farbe(farbe: str) -> str:
    """Schriftfarbe auf einer farbigen Fläche: hell oder dunkel, je nachdem, was besser lesbar ist."""
    def hell(c: str) -> float:
        teile = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = [t / 12.92 if t <= 0.04045 else ((t + 0.055) / 1.055) ** 2.4 for t in teile]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    h = hell(farbe) + 0.05
    return "#ffffff" if 1.05 / h >= h / (hell("#0b0e14") + 0.05) else "#0b0e14"


def _misch(farbe: str, anteil: float, grund: str = HINTERGRUND) -> str:
    a, b = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (farbe, grund))
    return "#" + "".join(f"{round(x * anteil + y * (1 - anteil)):02x}" for x, y in zip(a, b))


def _flaeche(bild: Image.Image, kasten: tuple[float, float, float, float], farbe: str, radius: float,
             ecken=(True, True, True, True)) -> None:
    """Rechteck mit runden, geglätteten Ecken."""
    x0, y0, x1, y1 = (round(v) for v in kasten)
    if x1 <= x0 or y1 <= y0:
        return
    maske = Image.new("L", ((x1 - x0) * 4, (y1 - y0) * 4), 0)
    ImageDraw.Draw(maske).rounded_rectangle((0, 0, maske.width - 1, maske.height - 1), radius * 4, fill=255, corners=ecken)
    bild.paste(farbe, (x0, y0), maske.resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS))


def _punkt(bild: Image.Image, x: float, y: float, r: int, farbe: str) -> None:
    _flaeche(bild, (x - r - 4, y - r - 4, x + r + 4, y + r + 4), HINTERGRUND, r + 4)
    _flaeche(bild, (x - r, y - r, x + r, y + r), farbe, r)


def _schritte(tief: float, hoch: float, anzahl: int = 5) -> tuple[list[float], int]:
    """Runde Werte für die Preisachse und die nötigen Nachkommastellen."""
    roh = max((hoch - tief) / max(1, anzahl), 1e-9)
    basis = 10 ** math.floor(math.log10(roh))
    schritt = next(f * basis for f in (1, 2, 2.5, 5, 10) if f * basis >= roh)
    stellen = max(0, -math.floor(math.log10(schritt) + 1e-9)) + (1 if round(schritt / basis, 2) == 2.5 else 0)
    start = math.ceil(tief / schritt) * schritt
    return [start + i * schritt for i in range(int((hoch - start) / schritt) + 1)], min(4, max(stellen, 0))


def foto_laden(adresse: str, breite: int = 1200, sekunden: float = 8) -> bytes | None:
    """Artikelbild holen und fürs Handy verkleinern (JPEG). None, wenn es nicht schnell und sauber klappt."""
    if not adresse.startswith("https://"):
        return None
    ende, roh = time.monotonic() + sekunden, bytearray()
    try:
        with requests.get(adresse, headers={"User-Agent": "Mozilla/5.0"}, timeout=(4, 5), stream=True) as r:
            r.raise_for_status()
            for stueck in r.iter_content(65536):
                roh += stueck
                if len(roh) > 8_000_000 or time.monotonic() > ende:
                    return None
        bild = Image.open(io.BytesIO(bytes(roh)))
        if bild.width * bild.height > 40_000_000 or min(bild.size) < 200:
            return None  # riesig oder nur ein Logo
        bild = bild.convert("RGB")
        bild.thumbnail((breite, breite))
        aus = io.BytesIO()
        bild.save(aus, "JPEG", quality=82, optimize=True)
        return aus.getvalue()
    except Exception as e:  # fremde Bilder können auf viele Arten kaputt sein – dann eben ohne
        print(f"Artikelbild nicht nutzbar: {type(e).__name__}")
        return None


def untereinander(bilder: list[bytes]) -> bytes:
    """Mehrere Charts in einem Bild (z. B. beide Aktien des Tages)."""
    teile = [Image.open(io.BytesIO(b)).convert("RGB") for b in bilder]
    ganz = Image.new("RGB", (max(t.width for t in teile), sum(t.height for t in teile)), HINTERGRUND)
    y = 0
    for t in teile:
        ganz.paste(t, (0, y))
        y += t.height
    return _png(ganz)


def _png(bild: Image.Image) -> bytes:
    puffer = io.BytesIO()
    bild.quantize(colors=160, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(
        puffer, "PNG", compress_level=6)
    return puffer.getvalue()


def _kopf(bild: Image.Image, z: ImageDraw.ImageDraw, titel: str, unter: str, etikett: tuple[str, str] | None,
          rechts: str, rechts_unter: tuple[str, float] | None) -> None:
    """Kopfzeile: Name links, Kurs rechts, dazwischen optional ein farbiges Etikett („JETZT LONG KAUFEN“)."""
    x, breite = 44, BREITE - 88
    if rechts:
        z.text((BREITE - 44, 78), rechts, font=_schrift(54, True), fill=TEXT, anchor="rs")
        breite -= z.textlength(rechts, font=_schrift(54, True)) + 40
    if rechts_unter:
        text, v = rechts_unter
        farbe = HOCH if v > 0 else RUNTER if v < 0 else LEISE
        f = _schrift(32, True)
        z.text((BREITE - 44, 126), text, font=f, fill=TEXT, anchor="rs")
        z.text((BREITE - 56 - z.textlength(text, font=f), 126), "▲" if v > 0 else "▼" if v < 0 else "■",
               font=_schrift(26, True), fill=farbe, anchor="rs")
    f = _schrift(54, True)
    kurz = titel
    while z.textlength(kurz, font=f) > breite and len(kurz) > 4:
        kurz = kurz[:-2].rstrip() + "…"
    z.text((x, 78), kurz, font=f, fill=TEXT, anchor="ls")
    if etikett:
        text, farbe = etikett
        f = _schrift(28, True)
        b = z.textlength(text, font=f)
        _flaeche(bild, (x, 98, x + b + 36, 142), farbe, 10)
        z.text((x + 18, 131), text, font=f, fill=_auf_farbe(farbe), anchor="ls")
        x += b + 56
    z.text((x, 131), unter, font=_schrift(28), fill=LEISE, anchor="ls")


def _strichfarbe(x: Linie) -> str:
    return RUNTER if x.art == "ko" else FARBE.get(x.art, BLAU)


def _pillen_verteilen(liste: list[tuple[float, Linie]], hoehe: float, oben: float, unten: float) -> list[tuple[float, float, Linie]]:
    """Schiebt Etiketten auseinander, die sich sonst überdecken. Ergebnis: (Mitte Etikett, Linie y, Linie)."""
    liste = sorted(liste, key=lambda t: t[0])
    ys = [min(max(y, oben), unten) for y, _ in liste]
    for _ in range(40):
        ruhig = True
        for i in range(len(ys) - 1):
            zuviel = hoehe - (ys[i + 1] - ys[i])
            if zuviel > 0.5:
                ys[i], ys[i + 1], ruhig = ys[i] - zuviel / 2, ys[i + 1] + zuviel / 2, False
        if ys and ys[0] < oben:
            ys[0], ruhig = oben, False
        if ys and ys[-1] > unten:
            ys[-1], ruhig = unten, False
        if ruhig:
            break
    return [(ny, y, linie) for ny, (y, linie) in zip(ys, liste)]


def kerzen_bild(df: pd.DataFrame, name: str, symbol: str = "", waehrung: str = "$", linien: list[Linie] | None = None,
                marken: list[Marke] | None = None, etikett: tuple[str, str] | None = None,
                veraenderung: float | None = None, max_kerzen: int = 78, stand: datetime | None = None,
                minuten: int = 5) -> bytes:
    """Kerzen-Chart als PNG. df: Index = Zeit (mit Zeitzone), Spalten open/high/low/close/volume."""
    if df is None or df.empty:
        raise ValueError("keine Kerzen")
    linien, marken = [x for x in linien or [] if x.preis and math.isfinite(x.preis)], list(marken or [])
    d = df.iloc[-max_kerzen:]
    kurs = float(d["close"].iloc[-1])
    bild = Image.new("RGB", (BREITE, HOEHE), HINTERGRUND)
    z = ImageDraw.Draw(bild)
    stand = (stand or d.index[-1] + pd.Timedelta(minutes=minuten)).astimezone(BERLIN)
    _kopf(bild, z, name, " · ".join(x for x in (symbol, f"{minuten}-Min-Kerzen", f"{stand:%d.%m. %H:%M}") if x), etikett,
          f"{_zahl(kurs)} {waehrung}", (f"{_prozent(veraenderung)} heute", veraenderung) if veraenderung is not None else None)

    links, rechts, oben, unten = 44, 936, 196, 716
    vol_oben, vol_unten, achse = 742, 822, 862
    # Preisbereich: alle Kerzen plus die Marken, solange sie den Chart nicht zusammendrücken
    tief, hoch = float(d["low"].min()), float(d["high"].max())
    spanne = max(hoch - tief, kurs * 0.002)
    for x in linien:
        if tief - spanne * 1.2 <= x.preis <= hoch + spanne * 1.2:
            tief, hoch = min(tief, x.preis), max(hoch, x.preis)
    rand = (hoch - tief) * 0.06 or kurs * 0.002
    tief, hoch = tief - rand, hoch + rand

    def y(preis: float) -> float:
        return unten - (preis - tief) / (hoch - tief) * (unten - oben)

    n = len(d)
    slot = (rechts - links) / max(n, 30)

    def x_mitte(i: float) -> float:
        return rechts - (n - i - 0.5) * slot

    # Gitter und Preisachse
    werte, stellen = _schritte(tief, hoch)
    for w in werte:
        z.line((links, round(y(w)), rechts, round(y(w))), fill=GITTER, width=2)
    zeiten = d.index.tz_convert(BERLIN)
    ny = d.index.tz_convert(NEW_YORK)
    us = waehrung == "$"
    vorboerse = [us and not (930 <= t.hour * 100 + t.minute < 1600) for t in ny]

    # Gewinn- und Verlustzone eines Signals (leichte Tönung ab dem Kauf)
    nach_art = {x.art: x for x in linien}
    ab = links
    if "kauf" in nach_art:
        if start := next((m for m in marken if m.preis is not None and m.name.startswith("Kauf")), None):
            ab = max(links, x_mitte(max(0, int((d.index <= start.zeit).sum()) - 1)))
        elif n:
            ab = x_mitte(n - 1) - slot * 3
        kauf = nach_art["kauf"].preis
        for art, farbe in (("ziel", HOCH), ("stop", RUNTER)):
            if art in nach_art and tief <= nach_art[art].preis <= hoch:
                a, b = sorted((y(kauf), y(nach_art[art].preis)))
                z.rectangle((round(ab), round(a), rechts, round(b)), fill=_misch(farbe, 0.17))

    # Senkrechte Trennlinien: neuer Tag, US-Start
    f_klein = _schrift(24)
    besetzt: list[tuple[float, float]] = []
    for i in range(1, n):
        text = ""
        if us and vorboerse[i - 1] and not vorboerse[i]:
            text = f"US-Start {zeiten[i]:%H:%M}"
        elif zeiten[i].date() != zeiten[i - 1].date():
            text = f"{WOCHENTAGE[zeiten[i].weekday()]} {zeiten[i]:%d.%m.}"
        if text:
            x = round(x_mitte(i) - slot / 2)
            z.line((x, oben - 8, x, vol_unten), fill=TRENNER, width=2)
            b = z.textlength(text, font=f_klein)
            xt = min(max(links, x - b / 2), rechts - b)
            if all(xt > r + 16 or xt + b < l - 16 for l, r in besetzt):
                z.text((xt, oben - 16), text, font=f_klein, fill=LEISE, anchor="ls")
                besetzt.append((xt, xt + b))

    # Volumen (eigener schmaler Bereich, ohne Achse)
    vol = d["volume"].astype(float)
    if vol.max() > 0:
        grenze = max(float(vol.quantile(0.97)), 1.0)
        for i, (_, k) in enumerate(d.iterrows()):
            h = min(1.0, float(k["volume"]) / grenze) * (vol_unten - vol_oben)
            if h >= 1:
                farbe = HOCH if k["close"] >= k["open"] else RUNTER
                hb = max(1, round(slot * 0.34))
                xm = round(x_mitte(i))
                z.rectangle((xm - hb, round(vol_unten - h), xm + hb, vol_unten), fill=_misch(farbe, 0.42))

    # Waagerechte Marken liegen unter den Kerzen
    sichtbar = [x for x in linien if tief <= x.preis <= hoch]
    for x in sichtbar:
        pos, ly = links, round(y(x.preis))
        while pos < rechts:
            z.rectangle((pos, ly - 2, min(pos + 18, rechts), ly + 1), fill=_strichfarbe(x))
            pos += 30

    # Kerzen (vor- und nachbörslich blasser)
    halb = min(20, max(1, round(slot * 0.36)))
    docht = 3 if slot >= 9 else 2
    for i, (_, k) in enumerate(d.iterrows()):
        xm = round(x_mitte(i))
        farbe = HOCH if k["close"] >= k["open"] else RUNTER
        if vorboerse[i]:
            farbe = _misch(farbe, 0.5)
        z.rectangle((xm - docht // 2, round(y(k["high"])), xm - docht // 2 + docht - 1, round(y(k["low"]))), fill=farbe)
        a, b = sorted((round(y(k["open"])), round(y(k["close"]))))
        z.rectangle((xm - halb, a, xm + halb, max(b, a + 2)), fill=farbe)

    # Zeitachse
    schritt = next((s for s in (15, 30, 60, 120, 180, 240) if s / minuten * slot >= 120), 360)
    letzte = -1e9
    for i, t in enumerate(zeiten):
        x = x_mitte(i) - slot / 2
        if (t.hour * 60 + t.minute) % schritt == 0 and x - letzte >= 100 and links + 30 < x < rechts - 30:
            z.text((x, achse), f"{t:%H:%M}", font=f_klein, fill=LEISE, anchor="ms")
            letzte = x

    # Zeitpunkte: Nachricht, Kauf, Verkauf
    for m in marken:
        i = int((d.index <= m.zeit).sum()) - 1
        if i < 0:
            continue
        x = round(x_mitte(i))
        if m.preis is None:
            z.line((x, oben, x, unten), fill=BLAU, width=3)
            f = _schrift(24, True)
            b = z.textlength(m.name, font=f)
            xt = min(max(links, x - b / 2 - 14), rechts - b - 28)
            _flaeche(bild, (xt, oben + 2, xt + b + 28, oben + 40), BLAU, 8)
            z.text((xt + 14, oben + 30), m.name, font=f, fill=_auf_farbe(BLAU), anchor="ls")
        else:
            _punkt(bild, x, y(m.preis), 11, HELL)

    # Preise der Achse, dann die waagerechten Marken mit Namen und Zahl am rechten Rand
    f_pille = _schrift(27, True)
    if not any(abs(y(x.preis) - y(kurs)) < 30 for x in sichtbar):
        sichtbar.append(Linie(kurs, "Kurs", "kurs"))
    pillen = _pillen_verteilen([(y(x.preis), x) for x in sichtbar], 48, oben + 4, unten + 10)
    for w in werte:
        if all(abs(y(w) - py) > 40 for py, _, _ in pillen):
            z.text((rechts + 18, y(w)), _zahl(w, stellen), font=f_klein, fill=LEISE, anchor="lm")
    for py, ly, x in pillen:
        farbe = FARBE.get(x.art, BLAU)
        z.line((rechts, round(ly), rechts + 14, round(py)), fill=_strichfarbe(x), width=3)
        text = f"{x.name} {_zahl(x.preis)}"
        f = f_pille
        for groesse in (27, 25, 23, 21):
            f = _schrift(groesse, True)
            if z.textlength(text, font=f) <= BREITE - rechts - 14 - 40:
                break
        b = z.textlength(text, font=f)
        _flaeche(bild, (rechts + 14, py - 21, rechts + 14 + b + 26, py + 21), farbe, 8)
        z.text((rechts + 27, py), text, font=f, fill=_auf_farbe(farbe), anchor="lm")
    return _png(bild)


def uebersicht_bild(werte: list[tuple[str, float]], titel: str, unter: str = "", oben: list[tuple[str, float]] | None = None) -> bytes:
    """Alle Aktien nach Tagesbewegung sortiert: Balken nach rechts = im Plus, nach links = im Minus."""
    if not werte:
        raise ValueError("keine Werte")
    werte = sorted(werte, key=lambda w: -w[1])
    zeile, kopf = 58, 168
    hoehe = kopf + zeile * len(werte) + 36
    bild = Image.new("RGB", (BREITE, hoehe), HINTERGRUND)
    z = ImageDraw.Draw(bild)
    z.text((44, 78), titel, font=_schrift(54, True), fill=TEXT, anchor="ls")
    x = 44.0
    if unter:
        z.text((x, 131), unter, font=_schrift(28), fill=LEISE, anchor="ls")
        x += z.textlength(unter, font=_schrift(28)) + 34
    for name, v in oben or []:
        z.text((x, 131), name, font=_schrift(28), fill=LEISE, anchor="ls")
        x += z.textlength(name, font=_schrift(28)) + 12
        z.text((x, 131), "▲" if v > 0 else "▼" if v < 0 else "■", font=_schrift(22, True),
               fill=HOCH if v > 0 else RUNTER if v < 0 else LEISE, anchor="ls")
        x += 28
        z.text((x, 131), _prozent(v), font=_schrift(28, True), fill=TEXT, anchor="ls")
        x += z.textlength(_prozent(v), font=_schrift(28, True)) + 34
    f_name, f_wert = _schrift(32), _schrift(32, True)
    name_bis = 44 + max(z.textlength(n, font=f_name) for n, _ in werte) + 24
    platz = 168  # für „+12,3 %“ neben dem Balken
    groesste = max(max(abs(v) for _, v in werte), 0.005)
    neg, pos = max(0.0, -min(v for _, v in werte)), max(0.0, max(v for _, v in werte))
    links = name_bis + (platz if neg > 0 else 0)
    rechts = BREITE - 44 - (platz if pos > 0 else 0)
    einheit = (rechts - links) / max(neg + pos, groesste)
    null = links + neg * einheit
    for i, (name, v) in enumerate(werte):
        ym = kopf + zeile * i + zeile / 2
        z.text((44, ym), name, font=f_name, fill=TEXT, anchor="lm")
        ende = null + v * einheit
        if v >= 0:
            if v > 0:
                _flaeche(bild, (null + 2, ym - 15, max(ende, null + 6), ym + 15), HOCH, 7, (False, True, True, False))
            z.text((max(ende, null + 6) + 14, ym), _prozent(v), font=f_wert, fill=TEXT, anchor="lm")
        else:
            _flaeche(bild, (min(ende, null - 6), ym - 15, null - 2, ym + 15), RUNTER, 7, (True, False, False, True))
            z.text((min(ende, null - 6) - 14, ym), _prozent(v), font=f_wert, fill=TEXT, anchor="rm")
    z.line((round(null), kopf + 4, round(null), kopf + zeile * len(werte) - 4), fill=TRENNER, width=2)
    return _png(bild)
