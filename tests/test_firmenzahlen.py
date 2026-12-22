"""Quartalszahlen in Kurzform, wie sie die schnellen Quellen Sekunden nach der Veröffentlichung schreiben."""
from __future__ import annotations

import pytest

from signal_system.firmenzahlen import beginn, lesen, richtung


@pytest.mark.parametrize("titel, text, wirkung", [
    ("Nvidia Q3 revenue $57.01B, est. $55.19B", "Umsatz Q3: 57,01 Mrd. $, erwartet 55,19 Mrd. $ → besser als erwartet", 1),
    ("Nvidia Q3 Data Center Revenue $51.2B, est. $49.34B", "Umsatz Rechenzentren Q3: 51,2 Mrd. $, erwartet 49,34 Mrd. $ → besser als erwartet", 1),
    ("Oracle Q2 adj. revenue $16.06B, est. $16.21B", "Umsatz Q2: 16,06 Mrd. $, erwartet 16,21 Mrd. $ → schlechter als erwartet", -1),
    ("Micron Q1 adj. EPS $4.78 (est $3.95)", "Gewinn je Aktie Q1: 4,78 $, erwartet 3,95 $ → besser als erwartet", 1),
    ("Tesla Q4 adj. EPS 50c, est. 45c", "Gewinn je Aktie Q4: 0,50 $, erwartet 0,45 $ → besser als erwartet", 1),
    ("Tesla Q4 loss per share $0.12 vs. $0.05 est.", "Verlust je Aktie Q4: 0,12 $, erwartet 0,05 $ → schlechter als erwartet", -1),
    ("Tesla Q4 deliveries 418K vs 440K expected", "Auslieferungen Q4: 418.000, erwartet 440.000 → schlechter als erwartet", -1),
    ("Tesla Q3 deliveries 497,099 vs. 443,919 estimate", "Auslieferungen Q3: 497.099, erwartet 443.919 → besser als erwartet", 1),
    ("Earnings Flash (NVDA) NVIDIA Reports Q3 Revenue $57.01B, vs. FactSet Est of $55.19B", "Umsatz Q3: 57,01 Mrd. $, erwartet 55,19 Mrd. $ → besser als erwartet", 1),
    ("Microsoft Q2 cloud revenue growth 39% vs. 37.8% expected", "Umsatzwachstum Cloud Q2: 39 %, erwartet 37,8 % → besser als erwartet", 1),
    ("AMD sees Q1 revenue $9.5B-$10.1B, est. $9.4B", "Ausblick Umsatz Q1: 9,5 Mrd. $ bis 10,1 Mrd. $, erwartet 9,4 Mrd. $ → besser als erwartet", 1),
    ("AMD sees Q1 revenue $9.5-10.1B, est. $9.4B", "Ausblick Umsatz Q1: 9,5 Mrd. $ bis 10,1 Mrd. $, erwartet 9,4 Mrd. $ → besser als erwartet", 1),
    ("Amazon sees Q1 net sales $173.5B-$178.5B, est. $175.54B", "Ausblick Umsatz Q1: 173,5 Mrd. $ bis 178,5 Mrd. $, erwartet 175,54 Mrd. $ → wie erwartet", 0),
    ("Nvidia sees Q4 revenue $65B, plus or minus 2%, est. $61.98B", "Ausblick Umsatz Q4: 65 Mrd. $, erwartet 61,98 Mrd. $ → besser als erwartet", 1),
    ("Micron Q2 revenue forecast $18.7B plus or minus $400M vs. $14.3B estimate", "Ausblick Umsatz Q2: 18,7 Mrd. $, erwartet 14,3 Mrd. $ → besser als erwartet", 1),
    ("Apple Q1 revenue $143.76B, +16% y/y, est. $138.4B", "Umsatz Q1: 143,76 Mrd. $, erwartet 138,4 Mrd. $ → besser als erwartet", 1),
    ("Palantir Q4 revenue 1.41 billion dollars vs. 1.33 billion expected", "Umsatz Q4: 1,41 Mrd. $, erwartet 1,33 Mrd. $ → besser als erwartet", 1),
    ("Meta sees 2027 capex $115B-$135B, est. $110.6B", "Ausblick Investitionen: 115 Mrd. $ bis 135 Mrd. $, erwartet 110,6 Mrd. $ → höher als erwartet", 0),
    ("Netflix Q4 paid net additions 19.07M, est. 9.19M", "Neue Abonnenten Q4: 19,07 Mio., erwartet 9,19 Mio. → besser als erwartet", 1),
])
def test_eine_zeile(titel, text, wirkung):
    z, = lesen(titel)
    assert (z.text, z.wirkung) == (text, wirkung)


@pytest.mark.parametrize("titel", [
    "Tesla Q3 deliveries 497,099 vs 462,890 last year",     # Vergleich mit dem Vorjahr, nicht mit der Erwartung
    "Nvidia shares fall 3% vs 1% drop in Nasdaq", "US CPI 2.7% vs 3.1% expected", "Nvidia stock at $136, est. fair value $150",
    "Nvidia Q3 revenue rises 62% to $57.01B", "Apple to launch 3 new iPhones in 2027, analyst expects", "Nvidia Q3 revenue $57.01B vs $55 expected",
])
def test_keine_quartalszahlen(titel):
    assert lesen(titel) == []


def test_ergebnis_und_ausblick():
    beide = lesen("Nvidia Q4 rev. $68.1B, est. $66.2B; sees Q1 rev. $78B, est. $72.8B")
    assert [z.name for z in beide] == ["Umsatz Q4", "Ausblick Umsatz Q1"] and richtung(beide) == 1
    assert richtung(lesen("AMD Q4 revenue $9.9B, est. $9.6B; sees Q1 revenue $9.1B, est. $9.4B")) == 0, "gutes Quartal, schwacher Ausblick: Der Kurs entscheidet"
    assert richtung(lesen("Disney Q1 adj EPS $1.63 Vs. $1.57 Est.; Revenue $25.98B Vs. $25.7B Est.")) == 1
    assert beginn("Nvidia Q3 revenue $57.01B, est. $55.19B") == "Nvidia Q3 revenue "
