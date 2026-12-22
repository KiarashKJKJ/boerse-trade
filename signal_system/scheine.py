"""Knock-out-Scheine: zu einer ISIN aus Trade Republic Richtung, Knock-out, Basispreis und Bezugsverhältnis nachschlagen.

Trade Republic handelt mit Scheinen von HSBC, Société Générale, UBS und Vontobel. Zu jedem Schein muss der Herausgeber ein Informationsblatt
öffentlich bereithalten, darin steht alles Nötige. Bei Vontobel genügt die Produktseite. Ist ein Blatt nicht von heute, weiß das
Wertpapierregister der EU (ESMA, FIRDS) den Basispreis vom letzten Handelstag und ob es den Schein überhaupt noch gibt.

Gefragt wird nur nach dem einen Schein, den jemand in der App eintippt. Eine ISIN gehört nie ins Protokoll, es ist öffentlich.
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone

import requests

from .data import USER_AGENT

# Am ersten Zeichen der WKN ist der Herausgeber zu erkennen
HAEUSER = {"H": "HSBC", "T": "HSBC", "S": "Société Générale", "F": "Société Générale", "C": "Société Générale", "U": "UBS", "W": "UBS", "V": "Vontobel"}
LEI = {"JUNT405OW8OY5GN4DX16": "HSBC", "529900W18LQJJN6SJ336": "Société Générale", "BFM8T61CT2L1QCEMIK50": "UBS", "5299009N4N61DPCDHR97": "Vontobel"}
BLAETTER = {
    "HSBC": "https://kid.hsbc-zertifikate.de/DE/{isin}.pdf",
    "Société Générale": "https://kid.sgmarkets.com/public/api/kid/isin/{isin}?lang=ger",
    "UBS": "https://kid.ubs.com/product/generate_pdf?id_value={isin}&id_type=isin&language=de",
}
VONTOBEL = ("https://markets.vontobel.com/de-de/produkte/hebel/turbo-optionsscheine-open-end/{isin}",
            "https://markets.vontobel.com/de-de/produkte/hebel/mini-futures/{isin}")
REGISTER = "https://registers.esma.europa.eu/solr/esma_registers_firds/select"
FRIST = (6, 20)            # Sekunden zum Verbinden und zum Lesen
HOECHSTENS = 6_000_000     # Bytes: So groß ist kein Informationsblatt


class NichtGefunden(Exception):
    """Zu dieser ISIN gibt es keinen lesbaren Knock-out-Schein."""


class Beendet(Exception):
    """Den Schein gibt es nicht mehr: ausgeknockt, abgelaufen oder gekündigt."""


@dataclass(frozen=True)
class Schein:
    isin: str
    haus: str
    richtung: str                 # LONG oder SHORT
    basis: float                  # Basispreis: Der Schein ist so viel wert, wie der Kurs davon entfernt ist (mal Bezugsverhältnis)
    ko: float                     # Knock-out-Schwelle. Bei Turbos gleich dem Basispreis, bei Mini-Futures liegt sie davor
    name: str = ""                # Basiswert, wie ihn der Herausgeber nennt
    basis_isin: str = ""
    verhaeltnis: float | None = None
    waehrung: str = ""            # des Basiswerts
    stand: date | None = None     # von welchem Tag die Werte sind (der Basispreis ändert sich täglich ein wenig)
    register: bool = False        # Basispreis aus dem Register der EU

    @property
    def unsicher(self) -> bool:
        """Nur das Register kannte ihn: Dort steht der Basispreis, aber nicht, ob die Knock-out-Schwelle davor liegt."""
        return self.register and self.verhaeltnis is None


# ---------------------------------------------------------------- ISIN lesen
def _pruefziffer(k: str) -> str:
    """Letzte Stelle einer ISIN aus den ersten elf (Luhn, Buchstaben als zweistellige Zahl)."""
    summe = 0
    for i, z in enumerate(reversed("".join(str(int(c, 36)) for c in k))):
        n = int(z) * (1 if i % 2 else 2)
        summe += n // 10 + n % 10
    return str(-summe % 10)


def isin_aus(text: str) -> str:
    """Die ISIN aus dem, was jemand tippt oder einfügt: kleine Buchstaben, Leerzeichen, ein ganzer Satz oder nur die WKN sind recht.
    In deutschen Kennnummern gibt es kein I und kein O, gemeint sind dann 1 und 0. Leer, wenn die Prüfziffer nicht stimmt."""
    t = str(text)[:300].upper()
    for k in [*re.findall(r"(?<![A-Z0-9])[A-Z]{2}[A-Z0-9]{10}(?![A-Z0-9])", t), re.sub(r"[^A-Z0-9]", "", t)]:
        wkn = len(k) == 6 and any(c.isdigit() for c in k)  # „NVIDIA“ ist keine
        if wkn:
            k = "DE000" + k
        if k.startswith("DE"):
            k = "DE" + k[2:].replace("O", "0").replace("I", "1")
        if wkn:
            k += _pruefziffer(k)
        if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", k) and k[-1] == _pruefziffer(k[:-1]):
            return k
    return ""


# ---------------------------------------------------------------- Informationsblätter lesen
_Z = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"              # 132,814141 oder 20.780,25
_AM = r"(?::| Am \d{1,2}\. ?\w+ \d{4}:)? "                       # „Basispreis: “, „Barriere Am 22. Dezember 2026: “
_MONATE = ("januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember")
_BASISPREIS = re.compile(rf"(?:Basispreis|Strike-Level(?: / Aktuelles Knock-Out- ?Level)?){_AM}(?:([A-Z]{{3}}) )?{_Z}(?: ([A-Z]{{3}}|Punkte)\b)?")
_BARRIERE = re.compile(rf"(?:Barriere|(?<!/ )Aktuelles Knock-Out- ?Level|Stop-Loss-(?:Barriere|Level|Marke)){_AM}(?:[A-Z]{{3}} )?{_Z}", re.I)
_VERHAELTNIS = re.compile(rf"Bezugsverhältnis:? {_Z}(?: : {_Z})?")
_BASISWERT = re.compile(r"Basiswert(?: \(ISIN\)|:)? (?!Währung)((?:(?!Basiswert).){2,90}?) \((?:ISIN:? ?)?([A-Z]{2}[A-Z0-9]{9}\d)\)")
_RICHTUNG = re.compile(r"(?:Optionsscheintyp|Typ:|Richtung) (Call|Put|Long|Short)\b"
                       r"|(?:Name des Produkts:?|Produkt) (?:Open[- ]End[- ](?:Turbo|Mini Future)[- ])?(Call|Put|Long|Short)\b", re.I)
_DATUM = re.compile(r"(?:Datum des Basisinformationsblatts|Überarbeitung des Basisinformationsblatts|Erstellungsdatum(?: und -zeit| des Basisinformationsblatts)?):? "
                    r"(\d{1,2})\. ?(\w+)\.? ?(\d{4})", re.I)


def _zahl(text: str) -> float:
    return float(text.replace(".", "").replace(",", "."))


def _tag(text: str) -> date | None:
    if not (x := _DATUM.search(text)):
        return None
    try:
        return date(int(x[3]), int(x[2]) if x[2].isdigit() else _MONATE.index(x[2].lower()) + 1, int(x[1]))
    except ValueError:
        return None


def _glaubhaft(s: Schein) -> Schein | None:
    """Beim Long liegt die Knock-out-Schwelle nie unter dem Basispreis, beim Short nie darüber, und immer in seiner Nähe."""
    vz = 1 if s.richtung == "LONG" else -1
    return s if s.basis > 0 and s.ko > 0 and vz * (s.ko - s.basis) >= -1e-6 * s.basis and abs(s.ko / s.basis - 1) < 0.3 else None


def aus_blatt(text: str, isin: str, haus: str) -> Schein | None:
    """Ein Informationsblatt lesen (Text aus dem PDF). None, wenn etwas Wichtiges fehlt oder es um einen anderen Schein geht."""
    t = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).replace("\u2010", "-"))
    basis, richtung = _BASISPREIS.search(t), _RICHTUNG.search(t)
    if isin not in t or not basis or not richtung or not re.search("Knock-? ?out", t, re.I) or re.search("Faktor-? ?(?:Zertifikat|Optionsschein)", t, re.I):
        return None  # auch gewöhnliche Optionsscheine und Faktor-Zertifikate haben einen Basispreis
    barriere, wert, v = _BARRIERE.search(t), _BASISWERT.search(t), _VERHAELTNIS.search(t)
    name = re.sub(r"^(?:Aktien|(?:Stamm|Vorzugs|Inhaber|Namens)aktien|ADRs?|Anteile)\s+(?:der|des|von)\s+", "", wert[1]).strip() if wert else ""
    verhaeltnis = (_zahl(v[2]) / _zahl(v[1]) if v[2] else _zahl(v[1])) if v and _zahl(v[1]) else None
    return _glaubhaft(Schein(isin, haus, "LONG" if (richtung[1] or richtung[2]).lower() in ("call", "long") else "SHORT", _zahl(basis[2]),
                             _zahl(barriere[1]) if barriere else _zahl(basis[2]), name, wert[2] if wert else "", verhaeltnis or None,
                             basis[1] or basis[3] or "", _tag(t)))


def aus_seite(html: str, isin: str, heute: date) -> Schein | None:
    """Produktseite von Vontobel: Die Angaben stehen als JSON darin. Beendet, wenn der Schein dort nicht mehr gehandelt wird."""
    if not (stelle := re.search(rf'"isin":"{isin}","productType":', html)):
        return None
    lesen = json.JSONDecoder().raw_decode
    d, ende = lesen(html, html.rindex("{", 0, stelle.start()))
    if d.get("isActive") is False:
        raise Beendet
    richtung = re.search(r'"propertyID":"direction"[^}]*"value":"(Call|Put|Long|Short)"', html) or re.search(rf"\b(Call|Put|Long|Short) \| {isin}", html)
    if not richtung or not d.get("strikePrice"):
        return None
    werte = lesen(html, unten + 14)[0] if (unten := html.find('"underlyings":[{', ende)) > 0 else [{}]
    return _glaubhaft(Schein(isin, "Vontobel", "LONG" if richtung[1] in ("Call", "Long") else "SHORT", float(d["strikePrice"]),
                             float(d.get("barrier") or d.get("knockOut") or d["strikePrice"]), str(d.get("name", "")), str(werte[0].get("isin") or ""),
                             float(d.get("ratio") or 0) or None, str(d.get("underlyingCurrency", "")), heute))


def aus_register(eintraege: list[dict], isin: str, jetzt: datetime) -> Schein | None:
    """Einträge aus dem Register der EU, neueste zuerst. Der Basispreis vom letzten Handelstag steht bei zwei Börsen am Ende des Namens
    („Vontobel Financial Products TurboC O.End NVIDIA 52,76“). Beendet, wenn ihn keine Börse mehr handelt."""
    eintraege = [e for e in eintraege if e.get("isin", isin) == isin]
    if not eintraege:
        return None
    neueste: dict[str, dict] = {}
    for e in eintraege:
        neueste.setdefault(e.get("mic", ""), e)
    if all(e.get("status") == "TERM" or str(e.get("mrkt_trdng_trmination_date") or "9999") < f"{jetzt.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
           for e in neueste.values()):
        raise Beendet
    for e in eintraege:
        x = re.search(rf"Turbo([LCSP])\s+O\.End\s+(.+?)\s+{_Z}$", str(e.get("gnr_full_name", ""))) if e.get("mic") in ("FRAB", "HAND") else None
        art = {"CALL": "LONG", "PUTO": "SHORT"}.get(e.get("drv_option_type", "")) or ({"L": "LONG", "C": "LONG", "S": "SHORT", "P": "SHORT"}[x[1]] if x else "")
        if x and art:
            preis = _zahl(x[3])
            return _glaubhaft(Schein(isin, LEI.get(e.get("lei", ""), ""), art, preis, preis, x[2], e.get("drv_underlng_isin") or "", None, "",
                                     date.fromisoformat(str(e["valid_from_date"])[:10]), register=True))
    return None


# ---------------------------------------------------------------- Nachschlagen
def _holen(url: str, **k) -> requests.Response:
    r = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "de"}, timeout=FRIST, **k)
    if r.status_code != 404 and r.status_code != 410:
        r.raise_for_status()
    return r


def _pdf_text(inhalt: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(s.extract_text() for s in PdfReader(io.BytesIO(inhalt)).pages[:2])


def _beim_herausgeber(isin: str, haus: str, heute: date) -> Schein | None:
    if haus == "Vontobel":
        for adresse in VONTOBEL:
            r = _holen(adresse.format(isin=isin))
            if r.status_code == 200 and (s := aus_seite(r.text, isin, heute)):
                return s
        return None
    r = _holen(BLAETTER[haus].format(isin=isin))
    if r.status_code == 410:  # HSBC nimmt das Blatt vom Netz, sobald ein Schein ausgeknockt ist
        raise Beendet
    if r.status_code != 200 or b"%PDF" not in r.content[:20] or len(r.content) > HOECHSTENS:
        return None
    return aus_blatt(_pdf_text(r.content), isin, haus)


def _im_register(isin: str, jetzt: datetime) -> tuple[Schein | None, str]:
    """(Schein, Herausgeber laut Register)"""
    r = _holen(REGISTER, params={"q": f"isin:{isin}", "wt": "json", "rows": 60, "sort": "valid_from_date desc",
                                 "fl": "isin,mic,gnr_full_name,lei,drv_underlng_isin,drv_option_type,status,valid_from_date,mrkt_trdng_trmination_date"})
    eintraege = r.json()["response"]["docs"] if r.status_code == 200 else []
    return aus_register(eintraege, isin, jetzt), next((LEI[e["lei"]] for e in eintraege if e.get("lei") in LEI), "")


def _von_heute(s: Schein, heute: date) -> bool:
    """Werte vom letzten Handelstag sind auch recht: Der Basispreis ändert sich über Nacht nur um etwa 0,02 %."""
    gestern = heute - timedelta(days=1)
    while gestern.weekday() >= 5:
        gestern -= timedelta(days=1)
    return s.stand is not None and s.stand >= gestern


def nachschlagen(isin: str, jetzt: datetime) -> Schein:
    """Alles zu einem Schein, in 1 bis 12 Sekunden. NichtGefunden, Beendet oder ein Netzfehler (requests.RequestException), wenn es nicht klappt."""
    heute, haus = jetzt.date(), HAEUSER.get(isin[5:6], "") if isin.startswith("DE000") else ""
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="register")
    try:
        # Société Générale erneuert die Blätter nur alle paar Wochen: gleich beides fragen
        register: Future | None = pool.submit(_im_register, isin, jetzt) if haus in ("", "Société Générale") else None
        blatt, fehler = None, None
        if haus:
            try:
                blatt = _beim_herausgeber(isin, haus, heute)
            except (requests.RequestException, ValueError, KeyError) as e:
                fehler = e
            if blatt and _von_heute(blatt, heute):
                return blatt
        try:
            laut_eu, haus_eu = (register or pool.submit(_im_register, isin, jetzt)).result()
            if blatt is None and haus_eu and haus_eu != haus:  # Kennnummer passt nicht zum Herausgeber: Jetzt ist er bekannt
                blatt = _beim_herausgeber(isin, haus_eu, heute)
        except (requests.RequestException, ValueError, KeyError) as e:
            laut_eu, fehler = None, fehler or e
        if blatt and laut_eu and laut_eu.stand and (blatt.stand is None or laut_eu.stand > blatt.stand):
            return replace(blatt, basis=laut_eu.basis, ko=round(laut_eu.basis * blatt.ko / blatt.basis, 6), stand=laut_eu.stand, register=True)
        if gefunden := blatt or laut_eu:
            return gefunden
        if isinstance(fehler, requests.RequestException):
            raise fehler
        raise NichtGefunden
    finally:
        pool.shutdown(wait=False)
