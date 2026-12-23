"""US-Konjunkturzahlen: Jede Quelle schreibt sie anders, herauskommen muss immer dasselbe."""
from __future__ import annotations

import pytest

from signal_system.eilnews import ist_muell
from signal_system.konjunktur import geordnet, lesen, messwert, richtung, ueberschrift, wichtig

KERN_PCE, PCE, KERN_CPI, CPI = ("Kerninflation (PCE)", "Inflation (PCE)", "Kerninflation (CPI)", "Inflation (CPI)")
BIP, JOBS, HILFE, QUOTE = ("Wirtschaftswachstum (BIP, aufs Jahr gerechnet)", "Neue Jobs", "Neue Anträge auf Arbeitslosenhilfe", "Arbeitslosenquote")


@pytest.mark.parametrize("titel, zeilen", [
    # Kerninflation (PCE), dieselbe Zahl in acht Schreibweisen
    ("US Core PCE Price Index MoM Actual 0.2% (Forecast 0.2%, Previous 0.3%)", [f"{KERN_PCE} zum Vormonat: 0,2 %, erwartet 0,2 %, zuletzt 0,3 % → wie erwartet"]),
    ("US NOV CORE PCE PRICE INDEX +0.2 PCT (CONSENSUS +0.2 PCT) VS OCT +0.3 PCT", [f"{KERN_PCE} zum Vormonat: 0,2 %, erwartet 0,2 %, zuletzt 0,3 % → wie erwartet"]),
    ("US CORE PCE PRICE INDEX (MOM) (NOV) ACTUAL: 0.2% VS 0.3% PREVIOUS; EST 0.2%", [f"{KERN_PCE} zum Vormonat: 0,2 %, erwartet 0,2 %, zuletzt 0,3 % → wie erwartet"]),
    ("US Core PCE Price Index MM (Nov) 0.2% vs. Exp. 0.2% (Prev. 0.3%)", [f"{KERN_PCE} zum Vormonat: 0,2 %, erwartet 0,2 %, zuletzt 0,3 % → wie erwartet"]),
    ("US CORE PCE PRICE INDEX NOV +0.2% (EST +0.2%, REV. PREV +0.3%)", [f"{KERN_PCE} zum Vormonat: 0,2 %, erwartet 0,2 %, zuletzt 0,3 % → wie erwartet"]),
    ("US NOV. CORE PCE PRICES RISE 0.3% M/M; EST. 0.2%", [f"{KERN_PCE} zum Vormonat: 0,3 %, erwartet 0,2 % → höher als erwartet"]),
    ("BREAKING: US Core PCE inflation rises to 2.9%, above expectations of 2.8%", [f"{KERN_PCE} zum Vorjahr: 2,9 %, erwartet 2,8 % → höher als erwartet"]),
    ("Core inflation rate watched by Fed hit 2.8% in November, lower than expected", [f"{KERN_PCE} zum Vorjahr: 2,8 % → niedriger als erwartet"]),
    ("US CORE PCE M/M 0.2% (EST 0.2%; PREV 0.3%); Y/Y 2.8% (EST 2.9%; PREV 2.8%)",
     [f"{KERN_PCE} zum Vormonat: 0,2 %, erwartet 0,2 %, zuletzt 0,3 % → wie erwartet", f"{KERN_PCE} zum Vorjahr: 2,8 %, erwartet 2,9 %, zuletzt 2,8 % → niedriger als erwartet"]),
    ("US NOV PCE PRICE INDEX +2.8 PCT YR/YR (CONS +2.7 PCT) VS OCT +2.7 PCT", [f"{PCE} zum Vorjahr: 2,8 %, erwartet 2,7 %, zuletzt 2,7 % → höher als erwartet"]),
    ("Fed's preferred inflation gauge rose 2.8% in November, in line with estimates", [f"{PCE} zum Vorjahr: 2,8 % → wie erwartet"]),
    # marketfeed schreibt die Zeit in Klammern
    ("US CORE PCE (M/M) NOV: 0.2% (EST 0.2%; PREV 0.3%)", [f"{KERN_PCE} zum Vormonat: 0,2 %, erwartet 0,2 %, zuletzt 0,3 % → wie erwartet"]),
    ("US GDP ANNUALIZED (Q/Q) Q3 T: 4.4% (EST 4.3%; PREV 4.3%)", [f"{BIP}: 4,4 %, erwartet 4,3 %, zuletzt 4,3 % → höher als erwartet"]),
    ("US CONTINUING JOBLESS CLAIMS DEC 12: 1923K (EST 1900K; PREV 1897K)", ["Arbeitslose mit laufender Hilfe: 1,923 Mio., erwartet 1,9 Mio., zuletzt 1,897 Mio. → mehr als erwartet"]),
    # Wirtschaftswachstum
    ("US GDP Growth Rate QoQ Final Actual 4.3% (Forecast 3.3%, Previous 3.8%)", [f"{BIP}: 4,3 %, erwartet 3,3 %, zuletzt 3,8 % → höher als erwartet"]),
    ("US Q3 FINAL GDP +4.3 PCT (CONSENSUS +3.3 PCT), PRELIM +3.8 PCT", [f"{BIP}: 4,3 %, erwartet 3,3 %, zuletzt 3,8 % → höher als erwartet"]),
    ("US GDP (Annualised) Q3 4.3% vs. Exp. 3.3% (Prev. 3.8%)", [f"{BIP}: 4,3 %, erwartet 3,3 %, zuletzt 3,8 % → höher als erwartet"]),
    ("*US 3Q GDP RISES AT 4.3% ANNUALIZED RATE; EST. 3.3%", [f"{BIP}: 4,3 %, erwartet 3,3 % → höher als erwartet"]),
    ("U.S. GDP GREW 4.3% IN Q3, VS. 3.3% EXPECTED", [f"{BIP}: 4,3 %, erwartet 3,3 % → höher als erwartet"]),
    ("US economy grew at 4.3% rate in third quarter, above 3.3% estimate", [f"{BIP}: 4,3 %, erwartet 3,3 % → höher als erwartet"]),
    ("US Economy Expands at 4.3% Pace in Third Quarter, Fastest in Two Years, Topping Estimates", [f"{BIP}: 4,3 % → höher als erwartet"]),
    ("US Q3 GDP +4.3% vs +3.3% est.; core PCE +2.9% vs +2.9% est.",
     [f"{BIP}: 4,3 %, erwartet 3,3 % → höher als erwartet", f"{KERN_PCE} im Quartal: 2,9 %, erwartet 2,9 % → wie erwartet"]),
    # Verbraucherpreise
    ("US NOV CPI +2.7% Y/Y, EST. +3.1%; CORE CPI +2.6% Y/Y, EST. +3.0%",
     [f"{CPI} zum Vorjahr: 2,7 %, erwartet 3,1 % → niedriger als erwartet", f"{KERN_CPI} zum Vorjahr: 2,6 %, erwartet 3,0 % → niedriger als erwartet"]),
    ("US consumer prices rise 0.2% in November vs 0.3% estimate; core up 0.2% vs 0.3% estimate",
     [f"{CPI} zum Vormonat: 0,2 %, erwartet 0,3 % → niedriger als erwartet", f"{KERN_CPI} zum Vormonat: 0,2 %, erwartet 0,3 % → niedriger als erwartet"]),
    ("US CPI falls from 3.0% to 2.7% in November; 3.1% was expected", [f"{CPI} zum Vorjahr: 2,7 %, erwartet 3,1 %, zuletzt 3,0 % → niedriger als erwartet"]),
    ("US May CPI +2.7% y/y vs +3.1% expected", [f"{CPI} zum Vorjahr: 2,7 %, erwartet 3,1 % → niedriger als erwartet"]),
    ("US core CPI inflation slows to 2.6% y/y, lowest since 2021, vs 3.0% expected", [f"{KERN_CPI} zum Vorjahr: 2,6 %, erwartet 3,0 % → niedriger als erwartet"]),
    # Arbeitsmarkt
    ("US NOV NONFARM PAYROLLS +64,000 (CONSENSUS +50,000) VS OCT -105,000", [f"{JOBS}: 64.000, erwartet 50.000, zuletzt −105.000 → mehr als erwartet"]),
    ("U.S. added 64,000 jobs in November, more than the 50,000 economists expected", [f"{JOBS}: 64.000, erwartet 50.000 → mehr als erwartet"]),
    ("US employers added 64,000 jobs in November vs. 50,000 estimate; unemployment rate at 4.6% vs. 4.4% expected",
     [f"{JOBS}: 64.000, erwartet 50.000 → mehr als erwartet", f"{QUOTE}: 4,6 %, erwartet 4,4 % → höher als erwartet"]),
    ("US unemployment rate rises to 4.6%, worse than expected", [f"{QUOTE}: 4,6 % → höher als erwartet"]),
    ("US JOBLESS CLAIMS FELL TO 214,000 DEC 20 WEEK (CONSENSUS 223,000) FROM 224,000 PRIOR WEEK", [f"{HILFE}: 214.000, erwartet 223.000, zuletzt 224.000 → weniger als erwartet"]),
    ("US Initial Jobless Claims w/e 214.0k vs. Exp. 223.0k (Prev. 224.0k)", [f"{HILFE}: 214 Tsd., erwartet 223 Tsd., zuletzt 224 Tsd. → weniger als erwartet"]),
    ("US jobless claims fall by 10,000 to 214,000, below 223,000 estimate", [f"{HILFE}: 214.000, erwartet 223.000 → weniger als erwartet"]),
    ("US private payrolls rose by 41,000 in December, below 47,000 forecast, ADP says", ["Neue Jobs (Umfrage von ADP): 41.000, erwartet 47.000 → weniger als erwartet"]),
    ("US JOLTS JOB OPENINGS OCT 7.67M VS 7.15M ESTIMATE", ["Offene Stellen (JOLTS): 7,67 Mio., erwartet 7,15 Mio. → mehr als erwartet"]),
    # Handel, Industrie, Stimmung
    ("US retail sales fell 0.2% in November, vs. 0.1% gain expected", ["Einzelhandelsumsätze zum Vormonat: −0,2 %, erwartet 0,1 % → niedriger als erwartet"]),
    ("US OCT RETAIL SALES UNCHANGED (CONSENSUS +0.1 PCT) VS SEPT +0.1 PCT", ["Einzelhandelsumsätze zum Vormonat: 0,0 %, erwartet 0,1 %, zuletzt 0,1 % → niedriger als erwartet"]),
    ("US OCT DURABLES ORDERS -2.2 PCT (CONSENSUS -1.5 PCT) VS SEPT +0.7 PCT", ["Bestellungen langlebiger Güter zum Vormonat: −2,2 %, erwartet −1,5 %, zuletzt 0,7 % → niedriger als erwartet"]),
    ("US ISM MANUFACTURING PMI NOV 48.2 VS 49.0 FORECAST; PRICES PAID 58.5 VS 59.5 FORECAST", ["Stimmung der Industrie (ISM): 48,2, erwartet 49,0 → niedriger als erwartet"]),
    ("US Services ISM rises to 54.0 in December, above the 52.3 expected and the highest since 2024", ["Stimmung der Dienstleister (ISM): 54,0, erwartet 52,3 → höher als erwartet"]),
    ("US UMICH SENTIMENT DEC PRELIM 53.3 VS 52.0 EST", ["Verbraucherstimmung (Uni Michigan): 53,3, erwartet 52,0 → höher als erwartet"]),
])
def test_jede_schreibweise(titel, zeilen):
    assert [z.text for z in lesen(titel)] == zeilen and not ist_muell(titel, "marketfeed")


@pytest.mark.parametrize("titel", [
    "US Q3 GDP data due at 8:30 a.m. ET, economists expect 3.3%", "US November retail sales expected to rise 0.4% vs 0.0% prior",
    "Atlanta Fed GDPNow Q4 estimate 3.0% vs 2.7% prior", "Goldman raises US GDP forecast to 2.8% vs 2.1% consensus", "Euro zone CPI YoY Actual 2.1% (Forecast 2.2%, Previous 2.2%)",
    "UK GDP QoQ Actual 0.1% (Forecast 0.1%, Previous 0.2%)", "US GDP Price Index QoQ Final Actual 3.8% (Forecast 3.8%, Previous 2.1%)", "US GDP Sales Final Actual 3.0% (Forecast 2.9%)",
    "US Michigan 1-Year Inflation Expectations Final Actual 4.2% (Forecast 4.1%)", "US 30-YEAR MORTGAGE RATE AVERAGES 6.21% VS 6.22% PRIOR WEEK",
    "US stocks fall 1% vs 2% drop expected after CPI", "US CPI 2.7% vs 3.1%", "Italy PPI (y/y) nov: 19.4% (prev 20.6%)", "US GDP PRICE INDEX (Q/Q) Q3: 3.8% (EST 3.8%; PREV 3.8%)",
    "US DURABLES EX TRANSPORTATION (M/M) NOV P: 0.3% (EST 0.3%; PREV 0.2%)", "US jobless claims 214K vs 5.2% expected",
])
def test_nichts_davon_ist_eine_neue_zahl(titel):
    assert lesen(titel) == []


def test_ueberschrift_nennt_das_wichtigste():
    def zahlen(*titel: str) -> list:
        return [z for t in titel for z in lesen(t)]
    bip, hilfe = "US GDP QoQ Final Actual 4.4% (Forecast 4.3%)", "US Initial Jobless Claims Actual 214K (Forecast 224K, Previous 224K)"
    monat, jahr = "US Core PCE Price Index MoM Actual 0.2% (Forecast 0.2%)", "US Core PCE Price Index YoY Actual 2.9% (Forecast 2.8%)"
    assert ueberschrift(zahlen(hilfe, bip, monat, jahr)) == "Kerninflation höher als erwartet", "Abweichung vor „wie erwartet“"
    assert ueberschrift(zahlen(hilfe, bip, monat)) == "Kerninflation wie erwartet" and ueberschrift(zahlen(hilfe, bip)) == "Wirtschaftswachstum höher als erwartet"
    assert ueberschrift(zahlen(hilfe)) == "Weniger Anträge auf Arbeitslosenhilfe als erwartet"
    jobs = zahlen("US Average Hourly Earnings YoY Actual 3.9% (Forecast 3.7%)", "US Non-Farm Payrolls Actual 64K (Forecast 50K, Previous -105K)")
    assert ueberschrift(jobs) == "Mehr neue Jobs als erwartet" and richtung(jobs) == 0, "beim Arbeitsmarkt entscheidet der Kurs"
    assert richtung(zahlen(hilfe, bip, jahr)) == -1 and richtung(zahlen(hilfe, bip, monat)) == 0
    assert [z.name.split()[0] for z in geordnet(zahlen(hilfe, bip, jahr))] == ["Kerninflation", "Wirtschaftswachstum", "Neue"]
    assert [wichtig(z) for z in zahlen(hilfe, bip, "US core PCE at 2.8% y/y, as expected")] == [False, True, False]
    quartal = zahlen("US Core PCE Prices QoQ Final Actual 2.6% (Forecast 2.5%, Previous 2.5%)")
    assert ueberschrift(quartal + zahlen(bip)) == "Kerninflation im Quartal höher als erwartet", "ohne den Zusatz klingt es nach der Zahl des Monats"
    assert ueberschrift(quartal + zahlen(jahr)) == "Kerninflation höher als erwartet" and not wichtig(*quartal)


@pytest.mark.parametrize("titel, zeile", [
    ("US Core PCE Price Index YoY Actual 3.413079% (Forecast 3.3%, Previous 3.312%)", f"{KERN_PCE} zum Vorjahr: 3,4 %, erwartet 3,3 %, zuletzt 3,3 % → höher als erwartet"),
    ("US Core CPI MoM Actual 0.158% (Forecast 0.2%, Previous 0.3%)", "Kerninflation (CPI) zum Vormonat: 0,2 %, erwartet 0,2 %, zuletzt 0,3 % → wie erwartet"),
    ("US Retail Sales MoM Actual -0.04% (Forecast 0%, Previous 0.25%)", "Einzelhandelsumsätze zum Vormonat: 0,0 %, erwartet 0 %, zuletzt 0,2 % → wie erwartet"),
    ("US CPI YoY Actual 2.75% (Forecast 2.70%, Previous 2.70%)", "Inflation (CPI) zum Vorjahr: 2,75 %, erwartet 2,70 %, zuletzt 2,70 % → höher als erwartet"),
])
def test_krumme_stellen_wie_beim_amt(titel, zeile):
    assert [z.text for z in lesen(titel)] == [zeile]


def test_hoehere_inflation_ist_schlecht_der_rest_bleibt_offen():
    assert [z.wirkung for z in lesen("US CPI YoY Actual 3.1% (Forecast 2.9%, Previous 2.8%)")] == [-1]
    assert [z.wirkung for z in lesen("US CPI YoY Actual 2.7% (Forecast 2.9%, Previous 2.8%)")] == [1]
    assert [z.wirkung for z in lesen("US GDP QoQ Final Actual 4.3% (Forecast 3.3%, Previous 3.8%)")] == [0]


@pytest.mark.parametrize("im_kalender, name", [
    ("Core PCE Price Index m/m", "Kerninflation (PCE) zum Vormonat"), ("CPI y/y", "Inflation (CPI) zum Vorjahr"), ("Core CPI m/m", "Kerninflation (CPI) zum Vormonat"),
    ("Final GDP q/q", BIP), ("Advance GDP q/q", BIP), ("Non-Farm Employment Change", "Neue Jobs"), ("ADP Non-Farm Employment Change", "Neue Jobs (Umfrage von ADP)"),
    ("Unemployment Claims", "Neue Anträge auf Arbeitslosenhilfe"), ("Core PPI m/m", "Erzeugerpreise ohne Energie und Essen zum Vormonat"),
    ("Retail Sales m/m", "Einzelhandelsumsätze zum Vormonat"), ("ISM Services PMI", "Stimmung der Dienstleister (ISM)"),
    # Klingt ähnlich, ist aber etwas anderes oder keine Zahl
    ("Final GDP Price Index q/q", ""), ("Core Retail Sales m/m", ""), ("Prelim Benchmark Payrolls Revision", ""), ("FOMC Statement", ""), ("Fed Chair Speaks", ""),
])
def test_groessen_aus_dem_kalender_heissen_wie_in_den_schlagzeilen(im_kalender, name):
    assert messwert(im_kalender) == name


PROGNOSEN = {f"{KERN_PCE} zum Vormonat": ("0.2%", "0.3%"), BIP: ("4.3%", "4.3%"), "Neue Jobs": ("60K", "64K"), "Neue Anträge auf Arbeitslosenhilfe": ("223K", "224K")}


@pytest.mark.parametrize("titel, zeilen", [
    ("US CORE PCE (M/M) NOV: 0.4% (PREV 0.3%)", [f"{KERN_PCE} zum Vormonat: 0,4 %, erwartet 0,2 %, zuletzt 0,3 % → höher als erwartet"]),
    ("U.S. economy grew at a 4.4% annual rate in third quarter, final estimate shows", [f"{BIP}: 4,4 %, erwartet 4,3 %, zuletzt 4,3 % → höher als erwartet"]),
    ("US payrolls rose 150,000 in December", ["Neue Jobs: 150.000, erwartet 60 Tsd., zuletzt 64 Tsd. → mehr als erwartet"]),
    ("US jobless claims fell by 10,000 to 214,000 last week", ["Neue Anträge auf Arbeitslosenhilfe: 214.000, erwartet 223 Tsd., zuletzt 224 Tsd. → weniger als erwartet"]),
    # Nennt die Quelle selbst eine Prognose, gilt ihre
    ("US CORE PCE (M/M) NOV: 0.4% (EST 0.3%)", [f"{KERN_PCE} zum Vormonat: 0,4 %, erwartet 0,3 % → höher als erwartet"]),
    # Anderer Zeitraum, Teilgröße oder nur erwähnt: Dazu passt die Prognose nicht
    ("Core PCE inflation rate was 2.9% in November, Fed's preferred gauge shows", []), ("US GDP consumer spending (Q/Q) Q3: 3.5%", []),
    ("US stocks rise 0.4% after core PCE", []), ("US GDP report lifts Nasdaq 0.6%", []), ("US core PCE in line; Nasdaq up 0.6%", []),
])
def test_prognose_aus_dem_kalender(titel, zeilen):
    assert [z.text for z in lesen(titel, PROGNOSEN)] == zeilen
