"""Eine Meldung mit allem, was dazugehört: Text, Art, Aktie, Kerzen-Chart, Foto und Link.

Der Text bleibt wie bisher: Die erste Zeile ist die Überschrift, der Rest der Inhalt. ntfy bekommt dazu
den Chart als Bild, die eigene App die Kerzen als Zahlen (und zeichnet den Chart selbst, zum Antippen).
"""
from __future__ import annotations

import base64
import hashlib
import struct
from dataclasses import KW_ONLY, dataclass, field
from datetime import datetime, timezone
from functools import cached_property
from typing import Collection

import pandas as pd

from .bilder import Linie, Marke, kerzen_bild, uebersicht_bild, untereinander
from .knoepfe import Knopf

# Art der Meldung -> (Name in der App, dringend?)
ARTEN = {
    "kauf": ("Kaufsignale", True),
    "verkauf": ("Verkaufen", True),
    "alarm": ("Sofort-Alarme", True),
    "news": ("Nachrichten", False),
    "trump": ("Trump-Alarm", False),
    "wache": ("Große Nachrichten nachts und am Wochenende", False),
    "bald": ("Gleich interessant", False),
    "start": ("US-Start", False),
    "markt": ("Marktupdates", False),
    "bericht": ("Tagesbericht und Bilanz", False),
    "info": ("Hinweise", False),
    "antwort": ("Antworten", False),
}


@dataclass
class Chart:
    """Kerzen einer Aktie samt Marken – als Bild (ntfy) oder als Zahlen (App)."""
    kerzen: pd.DataFrame
    symbol: str
    name: str
    waehrung: str = "$"
    linien: list[Linie] = field(default_factory=list)
    marken: list[Marke] = field(default_factory=list)
    etikett: tuple[str, str] | None = None
    veraenderung: float | None = None
    minuten: int = 5

    def png(self) -> bytes:
        return kerzen_bild(self.kerzen, self.name, self.symbol, self.waehrung, self.linien, self.marken, self.etikett,
                           self.veraenderung, minuten=self.minuten)

    def kompakt(self, max_kerzen: int = 72) -> dict:
        """Kleines Format für die App: je Kerze 10 Bytes (Abstand zur vorigen in Kerzenlängen, Eröffnung,
        Hoch, Tief, Schluss als Bruchteil der Spanne, Volumen)."""
        d = self.kerzen.iloc[-max_kerzen:]
        tief, hoch = float(d["low"].min()), float(d["high"].max())
        spanne = max(hoch - tief, 1e-9)
        vol = d["volume"].astype(float)
        groesstes = max(float(vol.quantile(0.97)), 1.0)
        zeiten = [int(t.timestamp()) // 60 for t in d.index]
        roh, vorher = bytearray(), zeiten[0]
        for zeit, (_, k) in zip(zeiten, d.iterrows()):
            schritte = max(0, round((zeit - vorher) / self.minuten))
            while schritte > 254:  # Wochenende: große Lücken kürzen, die Uhrzeit steht in „z“
                schritte = 254
            vorher = zeit
            werte = [min(65535, max(0, round((float(k[s]) - tief) / spanne * 65535)))
                     for s in ("open", "high", "low", "close")]
            roh += struct.pack(">BHHHHB", schritte, *werte, min(255, round(float(k["volume"]) / groesstes * 255)))
        spruenge = [[i, z] for i, (z, v) in enumerate(zip(zeiten, zeiten[:1] + zeiten)) if i and z - v != self.minuten]
        return {"s": self.symbol, "n": self.name, "w": self.waehrung, "m": self.minuten, "t": zeiten[0],
                "u": round(tief, 4), "o": round(hoch, 4), "k": base64.b64encode(bytes(roh)).decode(),
                "z": spruenge,
                **({"v": round(self.veraenderung, 5)} if self.veraenderung is not None else {}),
                "l": [[x.art, x.name, round(x.preis, 4)] for x in self.linien],
                "p": [[int(x.zeit.timestamp()) // 60, x.name] + ([round(x.preis, 4)] if x.preis is not None else [])
                      for x in self.marken]}


@dataclass
class Nachricht:
    text: str
    art: str = "info"
    symbol: str = ""
    chart: Chart | None = None
    _: KW_ONLY
    rahmen: list[Chart] = field(default_factory=list)   # derselbe Chart mit längeren Kerzen (nur für den großen Chart der App)
    weitere: list[Chart] = field(default_factory=list)  # weitere Charts im selben Bild (die App hat dafür eigene, laufende Charts)
    liste: tuple[str, str, list[tuple[str, float]], list[tuple[str, float]]] | None = None  # Titel, Stand, Aktien, Indizes
    foto: str = ""   # Bild-Adresse aus dem Artikel
    link: str = ""
    dringend: bool | None = None
    leise: bool = False      # ohne Ton und Vibration, in der eigenen App nur in der Liste
    nur_ntfy: bool = False   # Antwort auf einen Knopf in ntfy: gehört nicht in die eigene App
    ohne: Collection[str] = ()   # diese Handys haben dazu schon eine eigene Meldung bekommen
    daten: dict | None = None    # Angaben für die eigene App, etwa Knock-out und Basispreis eines Scheins
    knoepfe: list[Knopf] | None = None   # None = passende sucht die LiveEngine aus
    zeit: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def titel(self) -> str:
        return self.text.strip("\n").partition("\n")[0].strip()

    @property
    def inhalt(self) -> str:
        return self.text.strip("\n").partition("\n")[2].strip("\n")

    @property
    def eilig(self) -> bool:
        return ARTEN.get(self.art, ("", False))[1] if self.dringend is None else self.dringend

    @cached_property
    def id(self) -> str:
        return hashlib.sha256(f"{self.zeit.timestamp():.3f}|{self.text}".encode()).hexdigest()[:12]

    @cached_property
    def bild(self) -> bytes | None:
        """Das Bild zur Meldung (PNG) oder None. Ein Fehler beim Zeichnen darf die Meldung nie aufhalten."""
        try:
            if self.chart is not None:
                return untereinander([c.png() for c in (self.chart, *self.weitere)]) if self.weitere else self.chart.png()
            if self.liste is not None:
                titel, stand, werte, indizes = self.liste
                return uebersicht_bild(werte, titel, stand, indizes)
        except Exception as e:  # lieber ohne Bild als gar nicht
            print(f"Bild nicht möglich: {type(e).__name__}: {e}")
        return None

    def fuer_app(self) -> dict:
        """Inhalt für die App (kurze Schlüssel, weil eine Push-Nachricht höchstens 4 KB groß sein darf)."""
        d: dict = {"i": self.id, "t": int(self.zeit.timestamp()), "a": self.art, "h": self.titel, "x": self.inhalt}
        if self.symbol:
            d["s"] = self.symbol
        if self.link.startswith(("https://", "http://")):
            d["l"] = self.link
        if self.foto.startswith("https://"):
            d["f"] = self.foto
        if self.chart is not None:
            try:
                d["c"] = self.chart.kompakt(100 if self.rahmen else 72)
                if self.rahmen:
                    d["cc"] = [c.kompakt(110) for c in self.rahmen]
            except Exception as e:
                print(f"Chart-Daten nicht möglich: {type(e).__name__}: {e}")
        if self.liste is not None:
            _, stand, werte, indizes = self.liste
            d["b"] = {"u": stand, "w": [[n, round(v, 5)] for n, v in werte], "o": [[n, round(v, 5)] for n, v in indizes]}
        if self.daten:
            d["d"] = self.daten
        return d


def als_nachricht(x: "Nachricht | str") -> Nachricht:
    return x if isinstance(x, Nachricht) else Nachricht(str(x))
