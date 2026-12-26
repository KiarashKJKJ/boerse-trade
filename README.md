# Börsen-Signal-System

Sagt dir, **wann du bei welcher Aktie LONG oder SHORT kaufen und wieder verkaufen kannst**, mit **Hebel,
Knock-out-Schwelle, Stop, Ziel und Einsatz in Euro**, passend für Knock-outs bei Trade Republic. Es
beobachtet die Kurse live und liest über 20 Nachrichtenquellen mit. Alles Wichtige kommt sofort **aufs
Handy: in die eigene App** (Ordner `app/`, kostenlos für den Home-Bildschirm) und/oder in die App ntfy.
Zu fast jeder Meldung gibt es einen **Kerzen-Chart**.

```
📊 Börsen-Signale Mi 09.12.2026                 ← jeden Morgen der Tagesbericht
⏰ In 45 Min (14:30 Uhr): 2 wichtige US-Zahlen   ← Vorwarnung mit Prognosen
🌍 US-Zahlen: Kerninflation höher als erwartet – eher schlecht 📉
🟢 JETZT LONG KAUFEN: Nvidia (NVDA)             ← wenn der Kursverlauf es bestätigt
⚡ Nvidia −1,2 % in 4 Minuten                   ← Kurssprung, mit möglichem Grund
📰 Nvidia: Exportregeln und Verbote – eher schlecht 📉
🛑 JETZT LONG VERKAUFEN (Stop erreicht): Nvidia ← Ausstiege: Stop, Ziel, Zahlen, News
🌙 Bilanz Mi 09.12. (Papierdepot): −45 €        ← abends: Was hat es gebracht?
```

So arbeitet es:

```
Kurse (Yahoo)  ───────────┐
News: RSS, Finnhub, (X) ──┼─► Score ─► Filter ─► Hebel, KO, Stop, Einsatz ─► Risiko 1–10
Termine (Zahlen, Fed …) ──┤   Trend    Termine,                                  │
Markt (DAX, S&P, VIX)  ───┘   Momentum kritische News,                          ▼
                              News     Panik           KI-Recherche (Claude über dein Abo, optional)
                              Markt                                              │
                                                                                 ▼
                         Tagesbericht ─► Live-Modus (Einstieg/Ausstieg/News/Termine) ─► Handy (App/ntfy/Telegram)
                                                                                  └──► Papierdepot
```

---

## Erst lesen: Was das System kann und was nicht

- **Niemand kann Kurse zuverlässig vorhersagen.** Auch dieses System nicht. Es setzt bekannte
  Regeln diszipliniert um: Trendfolge, Momentum, Nachrichtenlage, Termine, Risikobegrenzung.
  Viele Signale werden falsch sein. Das ist eingeplant: Der Stop begrenzt jeden Verlust,
  das Kursziel liegt doppelt so weit weg wie der Stop.
- **Hebelprodukte verstärken Verluste genauso wie Gewinne.** Bei Knock-outs ist das Geld komplett
  weg, wenn die Schwelle berührt wird, auch nachts durch eine Kurslücke. Bei CFDs, den engsten
  Verwandten der Knock-outs, müssen Anbieter in der EU offenlegen, wie viele Privatkunden Geld
  verlieren: meist zwischen 70 und 80 %.
- **Eingestellt ist der riskante Stil:** immer 50 € mit 30- bis 150-fachem Hebel, noch am selben Tag
  wieder raus (`live: zock:`). Ein Verlust kostet etwa 28 €, ein Gewinn bringt etwa 22 €. Um nur bei null
  zu landen, müssen also rund 56 % der Trades klappen. Der vorsichtige Plan (Hebel bis 5, höchstens 1 %
  des Kapitals Verlust pro Trade) ist auch eingebaut: `haupt: false`.
- **Genau für deine Frage „Funktioniert das theoretisch?“ gibt es das Papierdepot:** Der
  Live-Modus kauft und verkauft jedes Signal automatisch auf dem Papier, mit Hebel,
  Knock-out, Spread, Gebühren und Haltekosten. Nach 4 bis 8 Wochen siehst du schwarz auf weiß
  (`/bilanz`), ob es Geld verdient hätte. Erst dann über echtes Geld nachdenken.
- Das ist ein Werkzeug, keine Anlageberatung.

---

## Kosten: standardmäßig 0 €

In `config.yaml` steht `kostenlos: true`. Dann kostet nichts extra: Kurse von Yahoo, Nachrichten aus
RSS-Feeds (Google News, Yahoo, tagesschau), Termine (Nasdaq, Wirtschaftskalender), Push-Nachrichten
über die eigene App, ntfy oder Telegram, auf
Wunsch Finnhub (kostenloser Schlüssel) und **Claude über dein Claude-Abo** (Pro oder Max, Abschnitt 7).
**Die Claude-API und X kosten Geld und bleiben aus**, selbst wenn irgendwo ein Schlüssel eingetragen ist.

Ohne KI (kein Abo oder Claude Code nicht eingerichtet) bewertet eine Wortliste die Schlagzeilen,
und es gibt keine Web-Recherche als zweite Meinung und kein Morgen-Briefing. Alles andere läuft:
Signale, Hebel, Risiko 1–10, Termine, Live-Meldungen, Telegram-Befehle, Papierdepot.

Geld kostet erst das echte Handeln bei Trade Republic (1 € pro Order). Das Papierdepot ist gratis.

---

## Schnellstart

**Nur ein Handy, kein PC?** Dann direkt zu Abschnitt 11 B: Das System läuft kostenlos auf GitHub.

1. **Python installieren** (Abschnitt 1).
2. **App ntfy aufs Handy** und das Thema aus `config.yaml` abonnieren (Abschnitt 6). Kein Konto,
   kein Token.
3. **ZIP entpacken und `Starten_Windows.bat` doppelklicken** (Mac: `Starten_Mac.command`). Beim
   ersten Mal installiert der Starter alles und startet dann den Live-Modus. Ab dem zweiten Mal
   startet er sofort.
4. Den Tagesbericht gibt es werktags ab 7:45 Uhr von selbst, sofort mit `python live.py --bericht`.
5. Optional: Telegram mit Befehlen wie `/status` (Abschnitt 6), Backtest (Abschnitt 2), KI über
   dein Claude-Abo (Abschnitt 7), Finnhub (kostenlos, Abschnitt 8), Dauerbetrieb ohne PC über
   GitHub (Abschnitt 11 B).

## 1. Installation (einmalig)

Du brauchst **Python 3.11 oder neuer** ([python.org/downloads](https://www.python.org/downloads/),
großer Download-Knopf). Unter Windows installiert der den „Python install manager“: Fragt das
schwarze Fenster beim ersten Start auf Englisch nach (z. B. Python installieren, etwas zum PATH
hinzufügen), mit Enter bzw. `y` bestätigen. Beim klassischen Installationsprogramm das Häkchen
„Add python.exe to PATH“ setzen.

**Einfach: der Starter.** ZIP entpacken (Windows: Rechtsklick → „Alle extrahieren“), im Ordner
`Starten_Windows.bat` doppelklicken (bei ausgeblendeten Dateiendungen heißt sie `Starten_Windows`).
Er legt beim ersten Mal den Ordner `.venv` an, installiert die Pakete (1 bis 3 Minuten), verbindet
Telegram (nur, wenn kein ntfy-Thema eingetragen ist) und startet den Live-Modus. Was er genau tut, steht in `deploy/starter.py`.

- *Windows warnt* („Herausgeber konnte nicht verifiziert werden“ oder „Der Computer wurde durch
  Windows geschützt“): „Ausführen“ bzw. „Weitere Informationen“ → „Trotzdem ausführen“. Blockiert
  Windows ganz: Rechtsklick auf die ZIP-Datei → Eigenschaften → unten „Zulassen“ anhaken → OK,
  dann neu entpacken.
- *Mac:* Blockiert macOS den Doppelklick auf `Starten_Mac.command`, im Terminal `bash ` tippen
  (mit Leerzeichen), die Datei ins Fenster ziehen, Enter.
- Fenster offen lassen (minimieren ist okay). Beenden: Fenster schließen oder Strg+C.

**Von Hand** (für die übrigen Befehle dieser Anleitung): Im Projektordner ein Terminal öffnen
(Windows: in die Adressleiste des Ordners `cmd` tippen, Enter), dann:

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Mac/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

## 2. Zuerst: Backtest

```bash
python run_backtest.py
```

Simuliert die Chart-Logik über die letzten 10 Jahre: Einstieg am Folgetag, Stop, Ziel,
Knock-out bei Kurslücken, Gebühren (1 € je Order), Spread und Finanzierungskosten der
Knock-outs. Am Ende stehen der Vergleich mit einfachem Kaufen und Halten und eine Liste je
Aktie. Die Kennzahlen je Aktie erscheinen danach auch im Tagesbericht
(„Backtest 10 J.: 23 Trades, 52 % Treffer, Profit-Faktor 1,4“).

| Kennzahl | gut | schlecht |
|---|---|---|
| Profit-Faktor | über 1,3 | unter 1,0 (Verlust) |
| Rendite pro Jahr | über Kaufen & Halten | darunter |
| Max. Rückgang | den hältst du emotional aus | den hältst du nicht aus |
| Knock-outs | selten | häufig, dann `min_ko_abstand` erhöhen |

Nachrichten, Termine und der Live-Einstieg fehlen im Backtest, weil es dafür keine verlässlichen
historischen Daten gibt. Getestet wird der Chart-Teil. **Ist der Backtest schlecht, handle nicht
nach den Signalen.** Vorsicht beim Nachjustieren: Wer so lange dreht, bis die Vergangenheit gut
aussieht, baut ein System, das nur die Vergangenheit kann.

Die Live-Signale („JETZT LONG/SHORT KAUFEN“) rechnet ein zweiter Test nach, mit echten 5-Minuten-Kursen der letzten
60 Tage und 1-Minuten-Kursen der letzten 4 Wochen (mehr gibt es kostenlos nicht):
```
python run_tagestest.py
```
Er nimmt genau deine Live-Regeln (50 €, 30x–150x, Stop, Ziel, Kosten) und zeigt, was andere Einstellungen gebracht hätten.
Die Spalte „sicher“ sagt, ob ein Ergebnis mehr ist als Glück: Zwischen −2 und +2 kann es reiner Zufall sein.
Stundenkurse der letzten 2 Jahre zeigen gröber, aber über viel mehr Tage, ob etwas wirklich hält.
`python run_tagestest.py --suche` probiert alle Einstellungen gegeneinander aus (bei GitHub: „Run workflow“ → `tagestest`).
Backtest und Tagestest laufen jeden Sonntag von selbst, ebenso `python run_trumpeffekt.py` (zählt, was nach Trumps Beiträgen passiert ist, Abschnitt 8)
und `python run_statistik.py` (zählt für die App, wann sich jede Aktie am stärksten bewegt und wie ihre Tage nach großen Sprüngen zum Start endeten).

## 3. Der Tagesbericht

```bash
python run_daily.py              # alles (Kurse, News, Termine, KI)
python run_daily.py --ohne-ki    # ohne Claude (kostet nichts)
python run_daily.py --ohne-news  # nur Chartanalyse
python run_daily.py --nur SAP.DE NVDA
```

Im Live-Modus entsteht er jeden Morgen um 7:45 Uhr automatisch. Ganz oben steht dann die Nacht: Nasdaq und
S&P 500 seit dem US-Schluss, die größten Bewegungen, welche Kandidaten gerade Gegenwind haben und die wichtigsten
Nachrichten dazu. Pro Trade steht drin:

- Richtung, Hebel, KO-Schwelle, Stop, Ziel, Einsatz, Haltedauer
- **Risiko 1–10** mit Begründung und **Knock-out-Wahrscheinlichkeit** (Abschnitt 10)
- **Nächste Quartalszahlen**: Kommen sie im Haltezeitraum, wird die Haltedauer verkürzt; kommen sie
  heute oder morgen, gibt es keinen Trade („⏸ Abwarten trotz Signal: … Quartalszahlen morgen“)
- **KI-Recherche** (mit Claude): Claude sucht live im Web nach Nachrichten, Terminen und
  Analystenmeinungen und prüft den Vorschlag kritisch, mit Quellenlinks. Rät Claude zur
  Gegenrichtung oder sieht „sehr hohes“ Risiko, fällt der Trade weg; bei „abwarten“ halbiert
  sich der Einsatz (`ki: veto` in der `config.yaml`)
- **Marktbriefing** am Anfang: Was bewegt heute die Märkte, welche Termine sind wichtig
- **Termine der nächsten 7 Tage** (Quartalszahlen der Watchlist, Zinsentscheide, Inflationsdaten …)
- Klumpenrisiko: Laufen zwei Trades fast gleich (z. B. BMW und Mercedes), bekommt der schwächere
  nur den halben Einsatz

Dateien: `ausgabe/aktuell.html` (fürs Handy, kommt mit Telegram auch als Datei),
`ausgabe/signale_JJJJ-MM-TT.md` und `.json`.

## 4. Live-Modus

```bash
python live.py
```

Läuft den ganzen Handelstag. Die Kurse kommen live (etwa 2 Sekunden alt), Nachrichten je nach Quelle
alle 20 bis 60 Sekunden. Was eilt (Einstiege, Ausstiege, Kurssprünge, Eilmeldungen), wird **alle 4 Sekunden**
geprüft, alles Übrige einmal pro Minute.

| Meldung | Wann |
|---|---|
| 📊 Tagesbericht, 🗓 Fahrplan | Mo–Fr ab 7:45 Uhr: Was war über Nacht, was sind die Kandidaten, wann wird heute was wichtig? |
| 🟢 JETZT LONG KAUFEN / 🔴 JETZT SHORT KAUFEN | Der Kursverlauf passt (siehe unten) und hält 20 Sekunden |
| 🛑 Stop, ✅ Gewinn mitnehmen, 💥 Knock-out, ⏱ Tagesende | Sofort, wenn der Kurs die Marke erreicht |
| ⚡ Kurssprung | Ruhige Aktien ab 0,8 % in 5 Minuten, wilde ab 35 % ihrer üblichen Tagesschwankung, der Nasdaq 100 ab 0,45 %. Außerhalb der US-Börsenzeit (ab 6:30 Uhr früh) ab dem 1,5-Fachen. Mit möglichem Grund. Springen viele zugleich, kommt eine gemeinsame Meldung |
| 📰 🚨 Nachricht | Sehr große Meldungen sofort. Mittelgroße nur, wenn der Kurs innerhalb von 12 Minuten darauf reagiert – und zwar stärker als der Gesamtmarkt – und sie höchstens 35 Minuten alt sind (Kleinigkeiten wie neue Produkte: 15 Minuten). Nennt eine Schlagzeile zwei Firmen, zählt nur, was über deine Aktie gesagt wird. Werbung, Ratgeber und Wiederholungen fallen weg |
| ⏰ Vorwarnung | 45 Min vor Zinsentscheiden, Inflations- und Arbeitsmarktdaten, mit Prognose und letztem Wert. Mehrere Zahlen zur selben Uhrzeit kommen in einer Meldung. 30 Min davor bis 30 Min danach keine neuen Einstiege |
| 🌍 US-Zahlen | Sobald sie da sind: Wert, Prognose, letzter Wert und ob das für Aktien eher gut oder schlecht ist. Drei Minuten später die Reaktion des Marktes, falls es eine gibt |
| 📅 Vor den Zahlen schließen | Quartalszahlen morgen früh oder heute Abend |
| 🔔 Gewinn-Wächter | Nur zu Käufen, die du in der App eingetragen hast: Du warst gut im Plus, und ein Teil davon ist schon wieder weg |
| 🇺🇸 Trump-Alarm | Postet Donald Trump etwas zu Zöllen, Chips, der Notenbank oder zu deinen Aktien: etwa zwei Minuten später, mit Wortlaut, deutscher Überschrift und der Bewegung des Nasdaq seitdem. Dazu, wie oft der Nasdaq nach solchen Beiträgen bisher gefallen oder gestiegen ist. Alles andere von ihm bleibt draußen |
| 📊 Zahlen-Abend | Hat eine deiner Aktien nach US-Börsenschluss Quartalszahlen, bleibt das System bis 23:55 Uhr wach. Etwa zwei Minuten nach den ersten Werten kommt: besser oder schlechter als erwartet, und was der Kurs daraus macht. Höchstens drei Meldungen je Aktie, um 23:45 Uhr leise das Ergebnis des Abends |
| 🌍 Große Nachricht | Nachts und am Wochenende, nur bei ganz Großem: neue Zölle, Krieg oder Waffenruhe, ein Zinsentscheid außer der Reihe, eine Übernahme bei deinen Aktien, der Nasdaq-Future mehr als 2 % im Plus oder Minus (siehe „Die Wache“ in Abschnitt 8) |
| 📈 Marktupdate | Stündlich: Indizes, stärkste und schwächste Aktien, was kurz vor einem Signal steht |
| 🇺🇸 US-Start | 15 Minuten vorher der Ausblick, in der App mit Countdown und Rangliste, danach die Start-Bilanz mit den Auslöse-Kursen |
| 👀 Gleich interessant | Ein Einstieg steht kurz bevor |
| 🌙 Bilanz | Abends 21:40 Uhr, freitags mit Wochenbilanz und Terminen der nächsten Woche |
| 🗓 Wochen-Vorschau | Sonntags ab 18 Uhr: jeder Tag der neuen Börsenwoche mit seinen Terminen, die letzte Woche und die Nachrichten vom Wochenende |

### Wann kommt „JETZT LONG KAUFEN“?

Alle Punkte müssen passen (für Short spiegelbildlich):

1. Die ersten 30 Minuten nach dem US-Start sind vorbei (dann schwankt es am wildesten)
2. Der Kurs bricht über das Hoch dieser ersten 30 Minuten aus
3. Er liegt über dem Tagesdurchschnittspreis (VWAP)
4. Der 5-Minuten-Trend zeigt nach oben (EMA 9 über EMA 21)
5. Nicht hinterherlaufen: höchstens 1,5 Tagesschwankungen (ATR) über dem VWAP
6. Der Gesamtmarkt fällt nicht stärker als 0,6 %
7. Keine Gegen-Nachricht, keine Quartalszahlen bis morgen, kein Termin in der Sperrzeit

Beobachtet werden nicht nur Aktien mit klarem Tagessignal, sondern auch **Kandidaten** mit schwächerem.
An starken Markttagen geht das System auch gegen das Morgensignal mit dem Markt (`live: trend:`).

### Tages-Schwerpunkt (z. B. KI-Chips)

Mit `live.schwerpunkt` in `config.yaml` stehen bestimmte Aktien für einen Tag im Mittelpunkt:

```yaml
live:
  schwerpunkt:
    name: "KI-Chips"
    bis: "2026-12-15"            # gilt bis einschließlich diesem Tag, danach automatisch aus
    symbole: [NVDA, AMD, AVGO, MU, TSM, MRVL, ARM, QCOM, INTC, ASML, SMCI]
    index: {Halbleiter-Index: "^SOX"}
    wichtig: [NVDA]              # ⭐ besonders wichtig (siehe unten)
    nachrichten: {yahoo_sekunden: 20, google_sekunden: 120}   # Quellen zu diesen Aktien öfter fragen
    sprung_faktor: 0.6           # Kurssprünge schon ab 60 % der üblichen Schwelle melden
```

- **Mehr Kaufsignale:** Bei diesen Aktien entscheidet ohne klares Tagessignal der Kursverlauf die
  Richtung (über dem VWAP Long, darunter Short). Danach gelten dieselben Regeln wie oben, mit erhöhtem
  Volumen. Echte LONG/SHORT-Signale und Aktien mit Warnung (z. B. Quartalszahlen) bleiben, wie sie sind.
- **Eigener Block** „🤖 KI-Chips“ im stündlichen Marktupdate (vor dem US-Start vorbörslich), im
  „📍 Stand jetzt“, im Tagesbericht und im Fahrplan. Diese Aktien werden zuerst geprüft und aufgeführt.
- **⭐ `wichtig`:** Diese Werte stehen im Block vorn, nach dem Börsenstart mit den Auslöse-Kursen
  („Long über …, Short unter …“ = Spanne der ersten 30 Minuten) und dem, was noch fehlt. Sie bekommen
  auch dann Kaufsignale, wenn die Aktie gerade extrem schwankt. Dann steht eine deutliche Warnung dabei.
  Quartalszahlen sperren weiterhin.
- **Nachrichten zuerst:** Mittelgroße Meldungen zu diesen Aktien kommen sofort, ohne erst eine
  Kursreaktion abzuwarten, und zählen nicht ins Stundenlimit. Kurssprünge meldet das System früher
  (`sprung_faktor`) und je Richtung alle 15 statt 30 Minuten.
- **`boersenstart: {vorher_minuten: 10, takt_minuten: 5, bis_minuten: 60, danach_minuten: 30}`:** Rund um
  den US-Start kommen eigene Meldungen zu den Schwerpunkt-Werten: 10 Minuten vorher „⏰ Gleich US-Start“
  mit den vorbörslichen Kursen und den wichtigsten Nachrichten seit dem letzten US-Schluss, zum Start
  „🔔 US-Start“ mit den Eröffnungskursen, danach bis 60 Minuten nach dem Start alle 5 Minuten
  „📊 Zwischenstand“ (ab 16:00 mit Long-/Short-Marken) mit allem, was an Schlagzeilen dazukam, auch
  kleineren. Mit `danach_minuten` geht es bis zum Börsenschluss alle 30 Minuten weiter; zur vollen
  Stunde reicht das Marktupdate. Wer in der App einen eigenen Kauf eingetragen hat, bekommt dort statt der
  Zwischenstände alle 5 Minuten den Stand zum Kauf, und seine übrigen Aktien im Fokus stehen gleich mit drin.
- `zeichen: "⭐"` ändert das Symbol vor dem Block (Standard 🤖).
- Aktien, die nur für den Schwerpunkt auf der Watchlist stehen, bekommen dort ebenfalls `bis: "…"`.
  Danach fallen sie automatisch wieder heraus.

### Papierdepot

Jedes „JETZT LONG/SHORT“ wird automatisch auf dem Papier gekauft und bei Stop, Ziel, Knock-out,
Zeitablauf, Quartalszahlen oder Gegen-Nachricht wieder verkauft. Gerechnet wird mit Hebel,
Spread (0,4 %), Gebühren (2 × 1 €) und Haltekosten der Knock-outs (7 % pro Jahr auf den
geliehenen Teil). Daten: `data/papierdepot.json`.

### Telegram-Befehle

Nur mit Telegram (Abschnitt 6). Mit ntfy allein kommen die Meldungen, Befehle gibt es dort nicht.

| Befehl | Was passiert |
|---|---|
| `/signale` | Heutige Signale und Kandidaten |
| `/status` | Offene Positionen mit Gewinn/Verlust, was der Live-Modus gerade beobachtet und was noch fehlt |
| `/bilanz` | Papierdepot: Woche und seit Start (Trefferquote, Profit-Faktor, Knock-outs) |
| `/termine` | Quartalszahlen und Wirtschaftsdaten der nächsten 7 Tage |
| `/aktie SAP` | Alles zu einer Aktie: Signal, Gründe, Risiko, Plan, Termine |
| `/analyse NVDA` | Claude recherchiert jetzt im Web (über dein Abo, zählt zum Limit) |
| `/risiko` | Risiko-Überblick: Markt, Abstand deiner Positionen zu Stop und KO |
| `/bericht` | Tagesbericht neu erstellen |
| `/pause`, `/weiter` | Einstiegs- und News-Meldungen aus- bzw. einschalten. Ausstiege, Markt-Schocks und der Bericht kommen immer |

Der Bot reagiert nur auf **deinen** Chat (`TELEGRAM_CHAT_ID`). Schreibt ihm jemand anderes, passiert nichts.

`news_watch.py` (reiner News-Wächter) gibt es weiterhin. `live.py` enthält ihn bereits.

## 5. So setzt du ein Signal bei Trade Republic um

### Standard: 50 € mit hohem Hebel (30x–150x), noch am selben Tag raus

Eingestellt in `config.yaml` unter `live: zock:` (`haupt: true`, `einsatz_eur: 50`). Beispiel:
*🟢 JETZT LONG KAUFEN: Nvidia · 🎰 50 € in Knock-out Long, Hebel ca. 100x, KO-Schwelle höchstens
180,58 $ · 🛑 Stop-Loss bei der Hälfte des Kaufpreises (−25 €) · 🎯 Gewinn mitnehmen bei +50 % (+25 €)
· ⏱ spätestens 21:15 verkaufen*

1. In der App die Aktie suchen → **Derivate** → **Knock-out** → **Long/Short**, ein Produkt im
   angegebenen KO-Bereich mit kleinem Spread wählen und für **50 €** kaufen.
2. **Gleich danach eine Stop-Loss-Order** aufs Zertifikat setzen: bei der Hälfte deines Kaufpreises.
3. Verkaufen, sobald „✅ Gewinn mitnehmen“ kommt, sonst spätestens bei „⏱ Tagesende“ (US: 21:15 Uhr).
   Falls nötig vorher die Stop-Loss-Order löschen.

Der Hebel richtet sich nach der Schwankung der Aktie: ruhige Werte bis 150x, wilde eher 50x.
Je höher der Hebel, desto näher liegt die KO-Schwelle (100x = nur 1 % entfernt). Knock-outs
kommen in diesem Stil oft vor. Ob er sich lohnt, zeigt die Abendbilanz des Papierdepots, das
genau so mithandelt (Spread 1,5 %, 2 × 1 € Gebühren).

### Vorsichtiger Plan (`haupt: false`)

Beispiel: *🟢 JETZT LONG SAP, KO-Schwelle höchstens 165,00 €, Hebel ca. 4x, Einsatz 400 €,
Stop: SAP unter 190,00 € (Zertifikat ca. −22 %), Ziel 215,00 €*

1. In der App **SAP** suchen → **Derivate** → **Knock-out** → **Long** (je nach App-Version etwas anders benannt).
2. Ein Produkt wählen, dessen **KO-Schwelle bei höchstens 165,00 €** liegt (bei Short:
   *mindestens* so hoch wie angegeben). Weiter weg ist sicherer (kleinerer Hebel), näher dran ist verboten.
3. Für **400 €** kaufen, nicht mehr.
4. **Stop-Loss:** Fällt SAP unter 190,00 €, das Zertifikat verkaufen. Am einfachsten mit einer
   Stop-Order auf das Zertifikat, ca. 22 % unter deinem Kaufkurs (steht in der Meldung).
   Das ist ungefähr der Zertifikatskurs bei SAP = 190,00 €.
5. **Ziel:** Bei 215,00 € verkaufen. Kommt „🔒 Stop auf Einstand“, die Stop-Order auf deinen Kaufkurs hochziehen.
6. **Spätestens nach der angegebenen Haltedauer** schließen. Das System erinnert dich.

Für US-Aktien stehen Kurse, Stop und KO-Schwelle in **Dollar**, weil die Knock-outs in der
Währung der Aktie notieren. Der Einsatz ist immer in Euro. **Prüfe vor dem Kauf immer den Kurs in
Trade Republic.**

## 6. Benachrichtigung aufs Handy (kostenlos)

### Die eigene App

Eine Web-App für den Home-Bildschirm, ohne App Store. Ganz oben steht in einem Satz, wie du gerade stehst, darunter der
Kurs dazu: Im Plus leuchtet er grünlich, im Minus rötlich. Dann kommen offene Trades mit laufendem Gewinn und Verlust und
alle Meldungen mit Kerzen-Charts zum Antippen. Unter „Aktien“ stehen Live-Kurse und, ab welchem Kurs es ein Signal gibt.
Der runde Knopf **Stand** unten rechts zeigt den Stand jetzt, die wichtigsten News und die Bilanz.
Mitteilungen kommen direkt von Apple bzw. Google, etwa eine Sekunde nach dem Absenden. Neue Versionen holt sich die App
beim Öffnen von selbst.

**Einmal online stellen** (nur mit Variante B aus Abschnitt 11): im Repository **Settings → Pages → Source:
„GitHub Actions“** wählen. Den Rest erledigt der Workflow `app.yml`: Er testet die App und veröffentlicht sie
unter `https://<dein-name>.github.io/<repository>/`. Mo–Fr zwischen 6:30 und 22:20 Uhr merkt das System das von selbst
und die App ist etwa 5 Minuten später online. Sonst: **Actions → App → Run workflow**.

**Link aufs Handy schicken** (am bequemsten): im Repository **Actions → App → Run workflow**, dort „Danach den Link
zum Einrichten in die ntfy-App schicken“ anhaken. Alle, die dein ntfy-Thema abonniert haben, bekommen dann einen Link.
Der Code steckt schon darin, niemand muss ihn abtippen.

**Freunde einladen:** in der App auf **Mehr → Freunde einladen → Link zur App teilen** tippen und den Link verschicken, zum
Beispiel mit WhatsApp. Er geht auf iPhone und Android, und auch hier steckt der Code schon darin. Wer den Link hat, kann alle
Signale mitlesen, also gib ihn nur Leuten, die das dürfen.

**Auf dem iPhone:** den Link in **Safari** öffnen → **≡** links in der Adressleiste (vor iOS 27: **•••** rechts daneben) →
**Teilen** → **Zum Home-Bildschirm** → **Hinzufügen**. Dann das neue Symbol „Signale“ öffnen und Mitteilungen erlauben.
Fragt die App trotzdem nach einem Code: im Browser auf „Code kopieren“ tippen, in der App auf „Kopierten Code einfügen“. Wer
nur die Adresse öffnet, gibt den Code einmal ein: Das ist **der geheime Name deines ntfy-Themas** (Secret `NTFY_THEMA`).

**Auf Android:** den Link in **Chrome** öffnen → **App installieren** (oder die drei Punkte → **Zum Startbildschirm hinzufügen** →
**Installieren**). Dann das neue Symbol „Signale“ öffnen und Mitteilungen erlauben. Der Code ist schon da. Manchmal fragt das Handy
zweimal, erst für die App und dann für Chrome: beides zulassen. Fragt es gar nicht: Symbol „Signale“ gedrückt halten → **App-Info** → **Benachrichtigungen** einschalten, dann die App ganz
schließen und neu öffnen. Die App zeigt das nach ein paar Sekunden auch selbst, dazu einen Prüfbericht zum Weiterschicken.
Steht bei einer Mitteilung **„Möglicherweise Spam“**, ist das der Filter von Chrome: „Benachrichtigung anzeigen“ und dann
„Immer zulassen“ tippen. Wer das nie tut, bekommt nach etwa neun solchen Warnungen in einer Woche gar nichts mehr angezeigt.

- *Eigenen Kauf eintragen:* Aktie antippen, unter dem Chart bei „Dein Schein“ die **ISIN aus Trade Republic** und deinen
  **Einsatz** eingeben. Knock-out, Aktienkurs und Hebel kommen von selbst und lassen sich überschreiben. Danach meldet das
  System alle 5 Minuten deinen ungefähren Gewinn und warnt vor dem Knock-out, bis du „Bin raus“ tippst. Unter einem
  Kaufsignal genügt „Bin drin“, die ISIN kannst du dort nachtragen. Ohne ISIN geht es auch: Knock-out selbst eintippen.
  Geht unterwegs etwas verloren, schickt die App den Kauf von selbst noch einmal. Gebucht wird er nur einmal.
  Über Nacht bleibt er stehen, und am nächsten Handelstag fragt das System, ob du noch drin bist.
- *Gewinn-Wächter:* Das System merkt sich zu jedem eigenen Kauf den besten Kurs und klingelt, wenn davon zu viel wieder weg ist.
  Auf „Normal“ passt er auf, sobald du 40 % im Plus warst, und meldet sich, wenn ein Drittel davon weg ist (Früh: ab 25 %, ein
  Viertel; Spät: ab 50 %, die Hälfte). Einstellen kannst du das am Kauf oder unter „Mehr“, auf jedem Handy für sich. Die App
  darf dabei zu sein, die Mitteilungen müssen aber eingeschaltet sein. Er arbeitet an US-Handelstagen von 8 bis 22 Uhr. Bis 15:30 kommen
  wenige Kurse, da ist er langsamer, und gegen einen Sprung über Nacht hilft er nicht. Ob es danach noch einmal besser wird, weiß er auch
  nicht: Mit Zufallskursen brachte Verkaufen beim Klingeln im Schnitt genauso viel wie Behalten. `python run_tagestest.py --waechter`
  (auf GitHub: **Run workflow → waechter**) rechnet das mit den echten Kursen der letzten vier Wochen nach.
- *Behalten oder raus?:* Der Knopf unter deinem Kauf zeigt auf einer Waage, was gerade fürs Behalten und was fürs Verkaufen spricht: Abstand
  zum Knock-out, Ziel und Stop, Trend, Nasdaq, Nachrichten, das Signal des Systems, Uhrzeit, Quartalszahlen und Wirtschaftstermine. Jeder Grund
  zählt ein bis drei Punkte, ab zwei Punkten Unterschied gibt es ein Urteil. Die App rechnet das selbst, mit jedem neuen Kurs. Es sind feste
  Regeln (`app/halten.js`) und keine Vorhersage, und ob sie Geld bringen, ist nicht mit alten Kursen geprüft. Die Knock-out-Gefahr ist geschätzt:
  Sie nimmt an, dass die Aktie so schwankt wie in den letzten Wochen und dabei keine Richtung hat.
- *Was wäre wenn:* Auf der Seite jeder Aktie schiebst du den Kurs mit dem Finger hin und her und siehst, was dann aus deinem Einsatz wird.
  Gerechnet wird mit deinem Kauf, sonst mit dem Schein aus dem Formular, sonst mit einem Beispiel mit 30x bis 150x. Der helle Bereich zeigt,
  wie weit sich die Aktie an einem gewöhnlichen Tag bewegt. Alles ist geschätzt, mit 1,5 % Unterschied zwischen Kauf- und Verkaufspreis.
- *Knopf zu Trade Republic:* öffnet dort die Aktie oder deinen Schein. Offiziell beschrieben ist diese Adresse nirgends. Ob dein Handy
  dafür die App nimmt oder nur die Website, fragt die App deshalb nach dem ersten Mal. Geht nur die Website auf, kopiert der Knopf ab dann die ISIN.
- *Woher die Zahlen kommen:* aus dem öffentlichen Informationsblatt des Herausgebers (HSBC, Société Générale, UBS, Vontobel;
  andere Knock-outs hat Trade Republic nicht) und, wenn das Blatt älter ist, aus dem Wertpapierregister der EU
  ([ESMA](https://registers.esma.europa.eu/publication/)). Das dauert ein paar Sekunden. Der Hebel ist gerechnet und
  deshalb ungefähr. `python quellentest.py --scheine` prüft, ob alle Quellen antworten.
- *Fokus:* Der Stern nimmt eine Aktie in den Fokus (höchstens drei). Stände, Nachrichten und Kurssprünge zu ihr kommen dann
  öfter.
- *Jeder für sich:* Fokus, eigene Käufe, der Gewinn-Wächter und die Auswahl der Mitteilungen gelten nur auf dem Handy, auf dem du sie einstellst.
  Deine Freunde haben dieselben Funktionen und denselben Code, können bei dir aber nichts ändern und sehen in ihrer App
  deine Käufe nicht. An GitHub kommt über die App niemand. Nur die Kaufsignale sind für alle gleich.
- *Ausprobieren ohne Einrichten:* `python werkzeuge/app_vorschau.py _vorschau` baut die App mit ausgedachten Kursen und
  Meldungen in den Ordner `_vorschau`. Sie braucht keinen Code und kein Internet, nur einen Webserver
  (`python -m http.server -d _vorschau`).
- *Sicherheit:* Die Seite ist öffentlich, ihr Inhalt nicht. Alles ist mit einem Schlüssel aus deinem Code
  verschlüsselt (AES-256), auch unterwegs. Die Adresse allein nützt niemandem etwas. Damit die App den Link für Freunde
  bauen kann, liegt auch der Code in der Seite, aber verschlüsselt mit sich selbst: Lesen kann ihn nur, wer ihn schon hat.
  Ein kurzer oder leicht zu erratender Name fürs Thema wäre trotzdem unsicher. Auf dem iPhone nimmt ein Cookie
  den Code aus dem Link mit in die neue App (etwas anderes gibt Safari nicht weiter). Er verfällt nach einem Tag.
- *Wege:* Mitteilungen gehen vom System direkt an Apple bzw. Google, der Verlauf liegt 12 Stunden bei ntfy.sh.
  Deine Anmeldung und deine Fragen nehmen einen anderen Weg, weil ntfy.sh fremde Webseiten nicht schreiben lässt:
  über mehrere öffentliche Nostr-Relays gleichzeitig (`benachrichtigung → app_relays`). Dort liegt die Anmeldung
  wochenlang bereit, du kannst dich also auch nachts oder am Wochenende anmelden. Auf demselben Weg kommen Startseite
  und Antworten zurück, denn ntfy.sh nimmt nur 250 Nachrichten am Tag an, und die bleiben so für die Meldungen. Fallen
  Relays aus, genügen zwei andere; reicht das nicht, springt ntfy ein.
  `node werkzeuge/relays_messen.mjs --alle` zeigt, welche gerade taugen.
- *Aussehen:* immer dunkel, auch wenn das Handy auf hell steht. Schrift ([Inter Tight](https://github.com/rsms/inter-tight)) und Symbole
  ([Lucide](https://lucide.dev)) liegen in der App, sie lädt dafür nichts von fremden Servern.
- *Charts:* Der große Kerzen-Chart auf der Aktien-Seite läuft live mit, mit Kerzen von 1 Minute bis 1 Tag. Darunter
  lässt sich der Chart von TradingView aufklappen, zum Zoomen und Zeichnen. Er hinkt 15 Minuten hinterher, denn für
  Live-Kurse in eingebauten Charts verlangen die Börsen Geld von jeder einzelnen Website. Zum Feierabend legt das System
  von jeder Aktie die Charts in die App, damit sie auch nachts da sind (öffne die App dafür bis zum nächsten Vormittag
  einmal). Nur wenn ein eigener Chart fehlt, springt TradingView ein.
- *Börsenstart live:* Ab 15 Minuten vor dem US-Start steht auf der Startseite ein Countdown. Antippen zeigt, welche Aktien schon vorher stark
  laufen. Ab 15:30 Uhr ordnet sich die Rangliste neu: Jetzt zählt jede Aktie ab ihrem ersten Kurs, und wer die Richtung wechselt, ist
  markiert. Den Rest des Tages findest du sie unter „Aktien“.
- *Frag die App:* Das Feld auf der Startseite oder der runde Knopf: Frage eintippen, etwa „Soll ich Meta behalten?“, „Was kommt heute noch?“ oder „Warum
  fällt Nvidia?“. Die Antwort setzt das Handy selbst zusammen, aus den Kursen, Signalen, Terminen und Nachrichten, die ohnehin in der App liegen. Der Text
  deiner Frage verlässt es nicht. Es sind feste Regeln (`app/fragen.js`, `app/antworten.js`) und keine KI: Was die App nicht versteht, sagt sie, und
  schlägt vor, was sie kann. Geprüft wird das mit gut 800 Übungsfragen.
- *Warum bewegt sich die Aktie?:* Auf der Seite jeder Aktie steht, ob es an ihr selbst liegt, an ihrer Gruppe (zum Beispiel alle Chip-Aktien, siehe
  `gruppen` in `config.yaml`) oder am ganzen Markt, dazu die passende Schlagzeile, wenn es zur selben Zeit eine gab. Was die Börse wirklich denkt, weiß
  niemand, deshalb steht dort „wahrscheinlich“ oder „vielleicht“.
- *Countdown für US-Zahlen:* Am Tag von Inflation, Arbeitsmarkt oder Fed steht auf der Startseite, wann es so weit ist, was erwartet wird und wie du die Zahl
  liest. Danach steht groß da, ob sie gut oder schlecht für Long war, mit einer Live-Rangliste ab dieser Minute. Sind die Kurse schneller als die Zahl,
  zählen die Kurse. Beim Arbeitsmarkt und nach der Fed steht dort, wohin der Kurs läuft: Was die Börse gut findet, ist dann vorher nicht klar.
- *Was kommt nach so einem Start?:* Zählt aus zehn Jahren Tageskursen, wie die Tage endeten, an denen die Aktie so ähnlich gestartet ist wie heute: ein Pfeil
  je Tag. Mit dem Regler geht das für jeden anderen Start, darunter steht, wie oft ein Schein bis zum Abend wertlos war. Meistens ist es fast wie an
  normalen Tagen, und dann steht das auch da.
- *Börsen-Uhr:* zeigt für jede Aktie, wie weit sie in jeder halben Stunde üblicherweise läuft, gemessen an den letzten rund 60 Tagen. Am längsten sind die
  Strahlen fast immer nach dem Start um 15:30 Uhr. Dort ist ein hoher Hebel am gefährlichsten.
- *Stimmungs-Anzeige:* Der Tacho auf der Startseite zeigt, ob an der Börse gerade Angst herrscht (links) oder Gier (rechts). Er rechnet mit fünf
  Anzeigern aus echten Tageskursen, jeder verglichen mit dem Jahr davor: dem Angst-Barometer VIX, dem S&P 500 gegenüber seinem Schnitt, der Zahl deiner Aktien
  über ihrem Schnitt, Aktien gegen Staatsanleihen und riskante gegen sichere Anleihen. 50 ist ein ganz normaler Tag. Antippen zeigt jeden Anzeiger und die
  letzten 60 Handelstage. Es ist die Stimmung von heute, kein Kaufsignal und keine Vorhersage.
- *Zahlen-Abend:* Kommen nach Börsenschluss noch Quartalszahlen, steht oben auf der Startseite, von wem. Danach steht da, was die Aktie daraus macht
  („Netflix fällt nach guten Zahlen um 5,2 %“), mit dem Live-Kurs.
- *Trump-Alarm:* Unter dem Wortlaut stehen bis zu 20 Punkte, einer je früherem Beitrag zum selben Thema. Farbig sind die, nach denen der Nasdaq 100
  wirklich gefallen (oder nach guten Nachrichten gestiegen) ist. Der Strich zeigt, wie viele es normal wären.
- *Sonntags-Vorschau:* Die Meldung von Sonntagabend zeigt die fünf Tage der neuen Woche als Streifen. Einen Tag antippen führt zu seinen Terminen.
- *Kalender:* gut drei Monate voraus stehen dort Quartalszahlen, Zinsentscheide, Inflation und Arbeitsmarkt sowie die Tage, an
  denen Börsen oder Trade Republic wahrscheinlich zu haben oder früher schließen. Tag oder Termin antippen zeigt mehr. Die nächsten
  Termine stehen auch auf der Startseite, die nächsten Zahlen auf der Seite der Aktie. Er liegt zwei Wochen lang auf den Relays
  bereit, ist also auch nachts, am Wochenende und ohne Internet da. Woher die Tage kommen, steht in Abschnitt 9.
- *Sprünge nach Zahlen:* Bei jeder Aktie siehst du, wie weit es nach den letzten acht Quartalszahlen ging: der Balken bis zum
  Schlusskurs am ersten Tag danach, der Strich bis zum tiefsten und höchsten Kurs. Darunter steht, ob dein Schein das überlebt hätte.
- *Bilder:* In der Mitteilung selbst zeigt das iPhone bei Web-Apps nur Text. Der Chart ist da, sobald du sie
  antippst. In der ntfy-App siehst du das Bild schon in der Mitteilung.
- *Beides zusammen* geht auch, dann kommt aber alles doppelt. In der App lässt sich unter „Mehr“ jede Art von
  Meldung einzeln abschalten.

### ntfy

Eine kostenlose Push-App, ohne Konto, ohne Token.

1. App **ntfy** installieren (iPhone: App Store, Android: Google Play oder F-Droid).
2. In der App auf **+** tippen, dein **Thema** eintragen und abonnieren. Fertig.

Das Thema steht im Secret `NTFY_THEMA` (GitHub), in der Umgebungsvariable `NTFY_THEMA` oder in `config.yaml`
(`benachrichtigung → ntfy_thema`). Kerzen-Charts und Übersichten hängen als Bild an der Meldung, Einstiege,
Ausstiege und Alarme kommen mit hoher Priorität. Das Thema wirkt wie ein Passwort: Wer es kennt, kann
mitlesen. Also einen langen, zufälligen Namen wählen (Buchstaben, Ziffern, `-` und `_`, höchstens
64 Zeichen) und **nie in ein öffentliches Repository schreiben**.

**Knöpfe unter den Meldungen** (iPhone ab App-Version 1.7, Android, Firefox). In der ntfy-App stehen sie unter jeder Meldung,
auf dem Sperrbildschirm erscheinen sie, wenn du die neueste Mitteilung gedrückt hältst. Die Antwort kommt nach ein paar
Sekunden als neue Meldung, solange der Live-Modus läuft (Mo–Fr 6:30–22:20, an Abenden mit Quartalszahlen bis 23:55):

| Knopf | Was er macht |
|---|---|
| 📊 Stand | Sofort der Überblick über alle Aktien. |
| 📰 News | Die wichtigsten Nachrichten der letzten Stunden. |
| 🔎 Details | Alles zu der Aktie aus der Meldung, mit Chart. |

Ein Tipp geht an ein zweites ntfy-Thema, das sich aus deinem geheimen ergibt (`signal_system/knoepfe.py`). Die Antwort sehen
alle, die das Thema abonniert haben, verstellen lässt sich damit nichts. Fokus und eigene Käufe gibt es deshalb nur in der
eigenen App. Abschalten: `benachrichtigung → knoepfe: false`.

Optional: ntfy.sh begrenzt, wie viel ohne Konto je Internet-Adresse gesendet werden darf, und auf GitHub teilst du dir
die Adresse mit anderen. Mit einem kostenlosen ntfy-Konto zählt nur, was du selbst sendest: auf ntfy.sh unter *Account →
Access tokens* einen Schlüssel erzeugen und auf GitHub als Secret `NTFY_TOKEN` speichern.

### Telegram: zusätzlich mit Befehlen

Telegram ist optional. Es bietet zusätzlich Befehle wie `/status` oder `/bericht` und den Bericht
als Datei. Läuft beides, kommt jede Meldung auf beiden Wegen.

**Mit dem Einrichtungshelfer (empfohlen):**

1. In Telegram **@BotFather** suchen (blauer Haken), `/newbot` senden. BotFather fragt zuerst nach
   einem **Namen** (beliebig, z. B. „Meine Börsen-Signale“), dann nach einem **Benutzernamen**: Der
   muss auf `bot` enden und noch frei sein (z. B. `max_boersen_signal_bot`). Erst danach kommt
   „Done! Congratulations …“ mit dem **Token** (sieht aus wie `123456789:AAH…`, Antippen kopiert es).
2. `python telegram_einrichten.py` starten (ohne ntfy-Thema startet ihn auch der Starter von
   selbst). Token einfügen (Strg+V oder Rechtsklick), dann deinem Bot in Telegram „Hallo“
   schreiben. Der Helfer findet deine Chat-ID, speichert beides in der Datei `.env` und schickt
   dir eine Testnachricht. Am PC kommst du über
   [web.telegram.org](https://web.telegram.org) oder Telegram Desktop an das Token.
3. Test: In Telegram `/bericht` senden (oder `python live.py --bericht`).

Neuer Bot oder Token bei BotFather neu erzeugt? Der Starter merkt das und fragt neu. Von Hand:
`python telegram_einrichten.py`.

**Nur Handy (GitHub):** Die Chat-ID schickt dir der Bot selbst (Abschnitt 11 B).

**Von Hand:** Nach Schritt 1 deinem Bot eine Nachricht schicken, dann
`https://api.telegram.org/bot<TOKEN>/getUpdates` im Browser öffnen. Bei
`"chat":{"id":…}` steht deine **Chat-ID**. Token und Chat-ID in `.env` eintragen (Vorlage:
`cp deploy/env.beispiel .env`, Windows: `copy deploy\env.beispiel .env`) oder bei GitHub als
Secrets (Abschnitt 11 B).

Das Token ist wie ein Passwort: Wer es hat, kann als dein Bot schreiben. Gib es niemandem weiter.
Die Datei `.env` steht in `.gitignore` und wird nie hochgeladen. Der Bot reagiert nur auf deinen
eigenen Chat; schreibt ihm jemand anderes, passiert nichts.

## 7. KI (Claude)

Ohne KI bewertet eine Wortliste die Schlagzeilen (z. B. „Gewinnwarnung“ = negativ). Das ist grob.
Mit **Claude**

- schreibt es morgens ein Marktbriefing (mit Websuche)
- recherchiert es zu den stärksten Trades live im Web und gibt eine zweite Meinung mit Quellen.
  Es kann einen Trade stoppen (Gegenrichtung oder sehr hohes Risiko) oder den Einsatz halbieren
- prüft es im Live-Modus auffällige Nachrichten, bevor ein Alarm kommt (filtert Fehlalarme)
- recherchiert es auf Zuruf: `/analyse NVDA`

### Weg 1: mit deinem Claude-Abo (Pro oder Max), ohne Extrakosten – Standard

Die Claude-API ist in Pro **nicht** enthalten, Claude Code aber schon. Das Programm ruft deshalb
Claude Code auf deinem Rechner auf. Die Aufrufe zählen zu deinem normalen Nutzungslimit, genau
wie deine Chats mit Claude (ein Limit pro 5 Stunden und eins pro Woche).

Einrichten, einmalig auf dem Rechner, auf dem `live.py` läuft:

1. Claude Code installieren ([Anleitung](https://code.claude.com/docs/en/setup)):
   - Windows (PowerShell): `irm https://claude.ai/install.ps1 | iex`
   - Mac/Linux: `curl -fsSL https://claude.ai/install.sh | bash`
2. Im Terminal `claude` eingeben, im Browser mit deinem Claude-Konto (dem mit Pro) anmelden,
   dann mit `/exit` beenden.
3. Prüfen: `python live.py --bericht` zeigt in der ersten Zeile „KI über dein Claude-Abo“.

Damit es kostenlos bleibt:

- **Kein API-Schlüssel nötig.** Das Programm gibt Claude Code nie einen `ANTHROPIC_API_KEY` mit
  und schaltet die KI ab, wenn Claude Code mit einem API-Konto statt mit deinem Abo angemeldet ist.
- **Keine Zusatznutzung einschalten.** Lass in den Claude-Einstellungen die kostenpflichtige
  Zusatznutzung („Extra usage“) aus. Ist dein Limit erreicht, arbeitet das System dann einfach ohne
  KI weiter. Meldet Claude Code trotzdem Zusatznutzung, stoppt das Programm die KI für den Tag.
- **Limit schonen:** höchstens 12 Aufrufe pro Tag (`ki: abo_max_aufrufe_pro_tag`), Modell
  `sonnet` (`ki: abo_modell`). Morgens sind es meist 4 Aufrufe (Briefing und 3 Recherchen),
  tagsüber nur bei auffälligen Nachrichten. Arbeitest du selbst viel mit Claude, setz
  `tiefenanalyse_max_aktien: 1` oder `ki: modus: aus`.

Mit KI dauert der Morgenbericht ein paar Minuten länger, weil Claude im Web recherchiert.

**Auf GitHub** (Abschnitt 11 B): auf deinem Rechner einmal `claude setup-token` ausführen und das
angezeigte Token als Secret `CLAUDE_CODE_OAUTH_TOKEN` eintragen. Dann recherchiert Claude morgens
für den Tagesbericht. Die Läufe tagsüber bleiben ohne KI, damit die GitHub-Minuten reichen.

### Weg 2: über die Claude-API (kostet Geld)

Nur mit `kostenlos: false` und `ki: zugang: api` in `config.yaml`. Du brauchst ein Konto in der
Claude Console ([platform.claude.com](https://platform.claude.com)). Das ist ein eigenes Konto mit
eigener Abrechnung, unabhängig von deinem Claude-Abo, und es braucht Guthaben. Dann **einer**
dieser zwei Wege:

- **Anmeldung im Browser** mit dem Programm `ant` (Mac: `brew install anthropics/tap/ant`,
  andere Systeme: siehe [CLI-Anleitung](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)),
  dann `ant auth login`. Kein Schlüssel nötig.
- **API-Schlüssel** unter [platform.claude.com/keys/api-keys](https://platform.claude.com/keys/api-keys)
  erstellen und in `.env` als `ANTHROPIC_API_KEY=…` eintragen.

Falls du Claude Code auf demselben Rechner nutzt und es meldet, dass seine Anmeldung abläuft:
dort zuerst `/login` ausführen. Sonst kann Claude Code auf die `ant`-Anmeldung umschwenken und
über das Console-Konto abrechnen.

**Kosten** (Claude Opus 5.5: 4 $ pro Million Eingabe-Token, 20 $ pro Million Ausgabe-Token,
Websuche extra): grob 1 bis 2,50 $ pro Handelstag, also etwa 20 bis 50 $ im Monat.
**Harte Obergrenze:** `ki: tagesbudget_usd` (Standard 3 $). Ist sie erreicht, arbeitet das System
bis zum nächsten Tag ohne KI weiter. Lehnt das Modell eine Anfrage aus Sicherheitsgründen ab,
springt automatisch ein anderes ein (Server-Fallback).

In beiden Wegen gilt: Klappt etwas nicht, arbeitet das System mit Wortliste und Chartanalyse
weiter. `/status` zeigt, ob die KI läuft. `ki: modus: aus` schaltet sie ganz ab.

## 8. Nachrichtenquellen

Im Live-Modus liest das System über 20 kostenlose Quellen nebeneinander, die schnellsten alle 20 bis
60 Sekunden (`news: schnelle_quellen` in `config.yaml`), rund um wichtige US-Zahlen alle 8 bis 15 Sekunden.
Gemessen am 22.12.2026, von der Veröffentlichung bis zum Eintreffen: marketfeed (Telegram) 0,5 bis 1 Min, CNBC 0,5 bis 4 Min,
FinancialJuice 1,5 Min, SeekingAlpha 1 bis 3 Min, PR Newswire 1 bis 3 Min. FinancialJuice antwortet über den Feed höchstens
einmal pro Minute, deshalb hebt sich das System die Abfrage für den Moment auf, in dem US-Zahlen kommen. Der
Telegram-Kanal von FinancialJuice ist die Reserve: Er bringt nur eine Auswahl, und die einige Minuten später.

**Direkt vom Amt** (`signal_system/amtlich.py`): Die wichtigsten US-Zahlen liest das System zusätzlich selbst an der Quelle:
Zinsentscheide bei der US-Notenbank, Inflation (PCE) und Wirtschaftswachstum beim Statistikamt BEA, Einzelhandel und
langlebige Güter beim Census Bureau, Inflation (CPI), Erzeugerpreise und Arbeitsmarkt beim Arbeitsministerium. Gefragt wird
nur in den ersten vier Minuten nach dem Termin, dafür alle 3 bis 11 Sekunden. Fällt ein Nachrichtendienst aus, kommen diese
Zahlen trotzdem. Nennt eine Schlagzeile nur den neuen Wert, kommen Prognose und letzter Wert aus dem Wirtschaftskalender.

**Beiträge von Donald Trump** (`signal_system/trump.py`): Truth Social hat keine freie Schnittstelle. Den direkten Zugang verkauft Trump Media
nur an Firmen, laut Berichten für 60.000 bis 100.000 $ im Monat. Das System liest deshalb zwei Konten auf Bluesky, die seine Beiträge spiegeln
(über die offizielle, freie Schnittstelle von Bluesky), und das Archiv [trumpstruth.org](https://trumpstruth.org) von Defending Democracy Together.
Gemessen am 25.12.2026: Der schnellere Spiegel hat einen Beitrag meist 2 Minuten nach ihm (1,5 bis 4,5 Minuten), der andere nach 6 Minuten.
Den allerersten Ruck machen also andere. Gemeldet wird nur, was Kurse bewegt, denn er postet oft mehr als 20 Mal am Tag. Die Überschrift ist
nach festen Regeln übersetzt, darunter steht der englische Wortlaut. Nachts und am Wochenende passt nur die Wache auf: Ganz Großes meldet sie,
alles andere steht im Überblick um 7:45 Uhr oder in der Vorschau am Sonntag.
Regeln verstehen nicht jeden Satz. Geprüft sind sie an allen Beiträgen seit Januar 2025, und jeden Sonntag schreibt `run_trumpeffekt.py` ins
Protokoll, wie die der letzten 60 Tage gelesen wurden. Was dort danebenliegt, kommt als Beispiel in `tests/test_trump.py`.

**Was nach früheren Beiträgen passiert ist** (`signal_system/trumpeffekt.py`): Im Trump-Alarm steht, wie oft der Nasdaq 100 nach seinen letzten 20
Beiträgen zum selben Thema bis zum nächsten US-Börsenschluss gefallen oder gestiegen ist. Gezählt wird jeden Sonntag neu: Alle Beiträge der letzten
zwei Jahre kommen aus dem [Archiv, das CNN offen bereitstellt](https://ix.cnn.io/data/truth-social/truth_archive.json) (ersatzweise von Bluesky), dazu
Stundenkurse des Nasdaq-Futures, der auch nachts läuft. Mehrere Beiträge zum selben Thema vor demselben Schluss zählen einmal. Dabei steht immer, was
normal wäre, denn an fast jedem zweiten Tag fällt der Nasdaq auch ohne ihn. Kann der Unterschied Zufall sein, steht auch das da. Mit weniger als acht
Fällen fehlt die Zeile. Es ist eine Statistik und keine Vorhersage.

**Die Wache** (`signal_system/wache.py`, nur Variante B): Schläft das System, sieht immer wieder ein kurzer Lauf nach, ob etwas ganz Großes passiert
ist. Sie ist strenger als das laufende System, weil es dann kaum Kurse gibt, an denen man die Wirkung ablesen könnte:

- Nur die höchste Stufe zählt. Schreibt Trump selbst, reicht das. Alles andere müssen zwei verschiedene große Redaktionen melden.
- Dieselbe Geschichte kommt nur einmal, und höchstens drei Meldungen in zwölf Stunden klingeln. Weitere stehen nur in der Liste.
- „Nicht stören“ gilt: Zwischen 23 und 7 Uhr ist keine Meldung als dringend markiert. Abschalten kannst du sie unter „Mehr“ in der App.
- Sie sagt dazu, wann du wieder handeln kannst. Trade Republic und die US-Börse haben zu diesen Zeiten geschlossen.

Geplant ist das alle Viertelstunde, aber GitHub startet solche Läufe zu spät und lässt viele aus. In der ersten Nacht lagen 40 bis 70 Minuten dazwischen.
Rechne also eher mit einer Stunde als mit Minuten. Nachgerechnet mit allen Beiträgen Trumps seit dem 20. Januar 2025 hätte sie seinetwegen meist ein- bis
fünfmal im Monat geklingelt, in den Monaten des Krieges mit dem Iran (März bis Mai 2026) sechs- bis achtmal, von Oktober bis Dezember 2026 gar nicht.

investingLive brachte Neues erst nach Stunden und wird nur nebenbei gefragt. Die allgemeine Google-News-Suche hinkt 3 bis 16 Stunden hinterher und dient
nur noch für den Tagesbericht. Welche Quelle wie schnell ist, misst **Run workflow → quellentest**.

Das lässt sich noch erweitern:

**Finnhub** (kostenlos): Schlüssel auf [finnhub.io](https://finnhub.io) holen und als
`FINNHUB_API_KEY` in `.env` eintragen. Bringt schnelle Unternehmensnachrichten für US-Aktien,
allgemeine Marktnachrichten und Quartalstermine. Im Gratis-Tarif gelten 60 Abrufe pro Minute;
das System bleibt weit darunter.

**X / Twitter** (kostenpflichtig, im Kostenlos-Modus aus; nur mit `kostenlos: false`): Die
schnellsten Eilmeldungen kommen von „Squawk“-Konten wie
`DeItaone` und `FirstSquawk`. Die X-API rechnet pro gelesenem Beitrag ab. Laut mehreren Berichten
lag der Preis Ende 2026 bei etwa 0,005 $ pro Beitrag. **Prüfe den aktuellen Preis selbst** im
X-Entwicklerportal ([developer.x.com](https://developer.x.com)). Dort ein Projekt anlegen,
Guthaben aufladen, den **Bearer Token** kopieren und als `X_BEARER_TOKEN` in `.env` eintragen.

Kostenschutz (`config.yaml` → `x:`):
- `tagesbudget_posts: 300`: höchstens 300 Beiträge pro Tag (beim genannten Preis ca. 1,50 $ pro Tag)
- Das System verteilt das Budget automatisch bis 22 Uhr: Posten die Konten viel, fragt es seltener ab
- Jedes zusätzliche Konto unter `konten` verbraucht das Budget schneller. Mehr Budget = häufigere Abrufe

## 9. Termine

- **Quartalszahlen**: Nasdaq-Kalender (US, inkl. „vor Börsenöffnung/nach Börsenschluss“), Finnhub
  (falls eingerichtet), Yahoo Finance (auch deutsche Aktien, alle mit einer Anfrage). „Voraussichtlich“ heißt: Die Firma hat
  den Tag noch nicht bestätigt, oder er ist noch mehr als sechs Wochen hin. Regeln:
  - Zahlen heute oder am nächsten Handelstag: **kein neuer Trade**
  - Zahlen im Haltezeitraum: Haltedauer endet am Vortag
  - Offene Positionen: Meldung „📅 Vor den Zahlen schließen“ in der letzten Handelsstunde davor
- **Wirtschaftsdaten** mit hoher Bedeutung für USA und Euroraum (Zinsentscheide, Inflation,
  Arbeitsmarkt …): Vorwarnung 45 Minuten vorher, danach die Werte im Vergleich zur Prognose und die Reaktion
  des Marktes, keine neuen Einstiege 30 Minuten davor bis danach
- **Weiter voraus:** Der Wirtschaftskalender reicht nur ein bis zwei Wochen. Für die Zeit danach stehen die Tage von Zinsentscheid,
  Arbeitsmarktbericht, Inflation (CPI) und Kerninflation (PCE) für 2027 fest im Code (`AMTLICH` in `kalender.py`), aus den Plänen von
  [Notenbank](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm), [Arbeitsministerium](https://www.bls.gov/schedule/news_release/)
  und [Handelsministerium](https://www.bea.gov/news/schedule). Einmal im Jahr müssen die neuen dazu.
- **Sprünge nach Quartalszahlen:** Tage und Uhrzeiten der letzten acht Berichte kommen von Yahoo, die Sprünge rechnet `spruenge.py` aus den
  Tageskursen (verglichen mit dem letzten Schlusskurs davor). Nachgesehen wird einmal am Tag, gemerkt wird es in `data/spruenge.json`.
- **Handelstage:** US-Feiertage, verkürzte Tage und die Wochen, in denen die US-Börse wegen der Zeitumstellung schon um 14:30 öffnet, rechnet das
  System aus. Für Trade Republic nimmt es die Feiertage der deutschen Börsen an und am letzten Handelstag des Jahres 14 Uhr als Schluss, wie es die
  [LS Exchange](https://www.ls-x.de/de/wissen/handelszeiten) macht. Amtlich ist das nicht, deshalb steht dort „wohl“.
- **Eigene Termine**, falls eine Quelle etwas nicht kennt, in `config.yaml` unter `termine: manuell`. Sie stehen auch im Kalender der App.

`python quellentest.py --kalender` (auf GitHub: **Run workflow → kalender**) zeigt, welche Quelle antwortet und bei welcher Aktie ein Tag fehlt,
und legt die Termine gleich in die App, auch am Wochenende. Eine Mitteilung gibt es dabei nicht.

Die Quellen sind kostenlos, aber nicht offiziell für so etwas gedacht und können sich ändern.
Prüfe bei wichtigen Positionen die Termine auf der Investor-Relations-Seite der Firma.

## 10. Risiko-Score 1–10

| Baustein | Punkte |
|---|---|
| Knock-out-Wahrscheinlichkeit im Haltezeitraum (Formel und Historie, der höhere Wert zählt) | 0–3 |
| Größte Kurslücke der letzten 2 Jahre im Vergleich zum KO-Abstand | 0–2 |
| Hebel ab 4 | 1 |
| Schwankung ungewöhnlich hoch (im Vergleich zum letzten Jahr) | 0–2 |
| Quartalszahlen unmittelbar bevor / im Haltezeitraum | 3 / 1 |
| Wichtiger Wirtschaftstermin heute oder morgen | 1 |
| VIX nervös (ab 25) / Panik (ab 30), VIX steigt schnell | 1–2, +1 |
| Kritische Nachricht, News gegen die Richtung, Termin laut News | 2, 1, 1 |

Start bei 1, höchstens 10. **1–3 niedrig, 4–6 mittel, 7–10 hoch.** Ab 6 wird der Hebel auf das
Minimum (2) gesenkt, über 7 gibt es keinen Trade.

## 11. Dauerbetrieb

### Variante A: Raspberry Pi, alter PC oder kleiner Server (echtes Live)

Ohne die kurzen Pausen, die GitHub alle paar Stunden braucht (Variante B).

```bash
# auf dem Gerät (Linux), Projektordner z. B. nach /home/pi/boersen-signal kopieren
cd ~/boersen-signal
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python live.py --bericht                # Test: kommt der Bericht aufs Handy (ntfy)?
.venv/bin/python telegram_einrichten.py          # optional: zusätzlich Telegram verbinden

sudo cp deploy/boersen-signal.service /etc/systemd/system/
sudo nano /etc/systemd/system/boersen-signal.service   # Benutzer und Pfade anpassen
sudo systemctl enable --now boersen-signal
journalctl -u boersen-signal -f                   # Protokoll ansehen
```

Startet nach einem Absturz oder Neustart von selbst wieder.

### Variante B: GitHub (kostenlos, kein Gerät nötig, geht komplett mit dem Handy)

1. Kostenloses Konto auf [github.com](https://github.com) und ein neues **öffentliches** Repository
   anlegen ([github.com/new](https://github.com/new), Name z. B. `boersen-signal`, sonst nichts ankreuzen).
   Öffentlich, weil es nur dann unbegrenzte Gratis-Minuten gibt. Geheimes kommt nie in Dateien, nur in Secrets.
2. Code hochladen. Nur mit dem Handy: GitHub unter
   [claude.ai/connect-github](https://claude.ai/connect-github) mit Claude verbinden, der
   Claude-App das Repository erlauben und Claude bitten, den Code hochzuladen. Vom PC: diesen
   Ordner hochladen (ohne `.env`!).
3. Einen langen, zufälligen Namen für dein Thema ausdenken und als Secret eintragen: **Settings → Secrets and
   variables → Actions → New repository secret**, Name `NTFY_THEMA`.
4. App **ntfy** installieren und genau dieses Thema abonnieren, und/oder die eigene App online stellen
   (beides Abschnitt 6).
5. **Actions → Börsen-Signale → Run workflow.** Ab dann läuft alles von selbst: Mo–Fr von 6:30 bis 22:20 Uhr,
   an Abenden mit Quartalszahlen bis 23:55 Uhr. Dazwischen sieht etwa jede Stunde die Wache nach (Abschnitt 8).
   Ein Lauf dauert rund 2 Stunden (rund um den US-Start bis zu 5, damit dort keine Pause entsteht) und startet
   dann den nächsten. Beim Wechsel ist knapp eine Minute Pause. Sonntags läuft der Backtest, abends kommt die Wochen-Vorschau.

Klappt etwas nicht, im Repository unter **Actions** den letzten Lauf öffnen: „Benachrichtigung
prüfen“ zeigt, wohin die Meldungen gehen. Bericht sofort: **Actions → Börsen-Signale → Run
workflow → bericht** (im Handy-Browser fehlt der Knopf manchmal, dann im Browser-Menü
„Desktop-Website“ einschalten).

**Zusätzlich Telegram (optional):** Im Repository **Settings → Secrets and variables → Actions →
New repository secret** (oder direkt
`https://github.com/<dein-name>/boersen-signal/settings/secrets/actions/new`), Name
`TELEGRAM_BOT_TOKEN`, Secret: das Token von @BotFather. Deinem Bot „Hallo“ schreiben, dann **Run
workflow**. Nach 1 bis 2 Minuten schickt dir der Bot deine **Chat-ID** mit Link: als zweites
Secret `TELEGRAM_CHAT_ID` eintragen, fertig.

Optionale Secrets: `FINNHUB_API_KEY` (kostenlos, Abschnitt 8) und `CLAUDE_CODE_OAUTH_TOKEN` (KI
über dein Claude-Abo; das Token erzeugt `claude setup-token`, dafür braucht es einmal einen
Computer, Abschnitt 7). `ANTHROPIC_API_KEY` und `X_BEARER_TOKEN` wirken nur mit `kostenlos: false`
und kosten Geld.

Einschränkungen: GitHub startet den ersten Lauf am Morgen teils mit Verspätung (eine Stunde kommt vor).
Kommt plötzlich nichts mehr, unter **Actions** nachsehen. Nach 60 Tagen ohne Änderungen am Repository kann
GitHub Zeitpläne abschalten. GitHub Actions ist eigentlich zum Bauen und Testen von Software gedacht, nicht als
Dauer-Server. Es kann also sein, dass GitHub das irgendwann einschränkt. Dann ist Variante A der Ersatz.

Kosten: Für öffentliche Repositories sind die Minuten gratis. In einem privaten gibt es nur 2.000 Minuten im
Monat ([GitHub-Doku](https://docs.github.com/en/billing/concepts/product-billing/github-actions)), das reicht für den
Dauerlauf nicht. Hinterleg bei GitHub keine Zahlungsmethode, dann kann auch nichts abgebucht werden.

### Variante C: Windows-PC

Bei jeder Anmeldung automatisch starten: `Win + R` drücken, `shell:startup` eingeben, Enter. In
den Ordner, der sich öffnet, eine Verknüpfung zu `Starten_Windows.bat` legen (Rechtsklick auf die
Datei → „Verknüpfung erstellen“, dann die Verknüpfung hineinziehen). Läuft, solange der PC an ist
und nicht schläft: In den Windows-Einstellungen unter Energie den Energiesparmodus bei
Netzbetrieb auf „Nie“ stellen.

## 12. Wie die Signale entstehen

| Teilsignal | Gewicht | Was gemessen wird |
|---|---|---|
| Trend | 30 % | Kurs vs. 200-Tage-Linie, 50- vs. 200-Tage-Linie, Steigung der 50-Tage-Linie (stufenlos, gemessen in ATR) |
| Momentum | 30 % | 6-Monats-Rendite (ohne letzte Woche), 1-Monats-Rendite, MACD, normiert auf die Schwankung der Aktie |
| News | 20 % | Stimmung der Schlagzeilen der letzten 72 h, neue zählen mehr (Halbwertszeit 24 h) |
| Überhitzung | 10 % | RSI über 70 bremst Longs, unter 30 bremst Shorts |
| Markt | 10 % | DAX bzw. S&P 500 vs. 200-Tage-Linie, Angstbarometer VIX |

**Score ≥ +0,40 → LONG, ≤ −0,40 → SHORT**, sonst ABWARTEN. Die **Signalstärke** im Bericht sagt,
wie weit der Score über der Schwelle liegt (0 % = knapp, 100 % = Score ±1). Sie ist **keine
Trefferwahrscheinlichkeit**. Danach setzen Sicherheitsfilter ein
Signal auf ABWARTEN: Quartalszahlen heute/morgen, kritische Nachricht, Nachrichten widersprechen
dem Chart, Panik (VIX ≥ 30) bei schwachem Long, Short gegen sehr starken Markt, Jahresvolatilität
über 80 %, Risiko über 7/10, KI-Veto, mehr als 5 Trades (nur die 5 stärksten).

**Hebel und Knock-out-Schwelle:**
- Stop-Loss = 2 × ATR (typische Tagesschwankung) vom Kurs entfernt
- KO-Schwelle mindestens 1,5 ATR *hinter* dem Stop und mindestens 8 % vom Kurs entfernt,
  damit der Stop greift, bevor das Zertifikat wertlos wird
- Hebel = 1 / Abstand zur KO-Schwelle. Bei schwachem Signal Hebel 2, bei starkem bis 5, aber nie
  mehr, als der Mindestabstand erlaubt
- Einsatz so, dass der Verlust bis zum Stop 1 % des Kapitals beträgt, gedeckelt auf 4 % des
  Kapitals (falls der Knock-out doch fällt)

## 13. Anpassen

Alles steht in `config.yaml`: Kapital, Risiko, Hebelgrenzen, Schwellen, Gewichte, Live-Regeln,
KI-Budget, X-Budget und die **Watchlist** (Yahoo-Symbole: deutsche Aktien mit `.DE`, US-Aktien
ohne Zusatz). Aktuell beobachtet das System bewusst nur 16 große US-Werte – jede weitere Aktie
bringt mehr Meldungen. Stehen nur US-Werte auf der Liste, entfallen Xetra-Zeiten, DAX-Meldungen und
(mit `termine.makro_laender: [USD]`) die EZB-Termine automatisch. `live.news_meldungen: wichtig`
meldet News nur zu offenen Signalen und bei kritischen Nachrichten.
Nach Änderungen an der Signal-Logik erst `python run_backtest.py`.

Eigene Kursdaten (z. B. falls Yahoo nicht erreichbar ist): CSV mit den Spalten
`date,open,high,low,close,volume` als `data/kurse/<SYMBOL>.csv` ablegen (Indizes: `^` durch
`IDX_` ersetzen). Für Intraday-Kurse: `data/intraday/<SYMBOL>.csv` mit `time` (mit Zeitzone).

## 14. Tests

```bash
pip install pytest
python -m pytest                                 # alles in Python, dazu die App-Module mit Node
node tests/app_android.cjs bilder/               # auf echtem Android (vorher werkzeuge/android_starten.sh, nur auf GitHub: Actions → App)
node tests/app_einrichten.cjs chromium bilder/   # Link, Installieren, Mitteilungen einschalten (auch wenn das Handy nie antwortet)
node tests/app_browser.cjs chromium bilder/      # danach die App im Browser durchspielen, mit Bildschirmfotos
node tests/app_kalender.cjs chromium bilder/     # der Kalender: blättern, wischen, filtern, neue Termine, Sprünge nach Zahlen, ohne Netz
node tests/app_kauf.cjs chromium bilder/         # „Was wäre wenn?“, Gewinn-Wächter und der Knopf zu Trade Republic
node tests/app_halten.cjs chromium bilder/       # „Behalten oder raus?“: Regeln, Waage, Seite
node tests/app_woche.cjs chromium bilder/        # Sonntags-Vorschau, Trump-Alarm und die Wache
node tests/app_start.cjs chromium bilder/        # „Börsenstart live“: Countdown, Rangliste, Mitteilung
node tests/app_stimmung.cjs chromium bilder/     # Stimmungs-Anzeige: Zeiger, Zonen, Seite dazu
node tests/app_abend.cjs chromium bilder/        # Zahlen-Abend auf der Startseite und im Kalender
node tests/app_fragen.cjs chromium bilder/       # „Frag die App“: Versteht sie jede Übungsfrage, passt die Antwort zur Lage?
node tests/app_warum.cjs chromium bilder/        # „Warum bewegt sich die Aktie?“: Aktie, Gruppe oder Markt, mit Schlagzeile
node tests/app_uszahlen.cjs chromium bilder/     # Countdown für US-Zahlen: letzte Sekunden, Ergebnis, Rangliste
node tests/app_gezaehlt.cjs chromium bilder/     # Börsen-Uhr und „Was kommt nach so einem Start?“
node tests/app_dauerprobe.cjs chromium 60        # eine Minute lang auf zwei Handys kaufen und verkaufen: findet seltene Fehler
node tests/app_dauerprobe.cjs chromium 60 ausfaelle   # dasselbe, aber unterwegs geht ständig etwas verloren
```

Rund 2.000 Tests, alle ohne Internet: Signale, Kalender, Papierdepot, Kursstrom, Eilmeldungen, Kurssprünge,
Verschlüsselung (auch gegen das Beispiel aus dem Web-Push-Standard), ntfy (es geht nie eine echte Nachricht
raus) und ein komplett simulierter Handelstag. Bei jeder Änderung prüft der Workflow `app.yml` das alles auf
GitHub, dazu die App in Chromium, im Kern von Safari und im iPhone-Simulator sowie einen echten Push.

**Run workflow → quellentest** probiert das ganze System mit echten Kursen und Nachrichten aus. Die
Meldungen gehen dabei an ein zufälliges Thema, nicht an dich.

## Ehrliche Grenzen

- **Kurse:** Sie kommen live von Yahoo, ohne Garantie. Fällt der Strom aus, lädt das System die Kerzen alle
  20 Sekunden neu. Im Zweifel zählt der Kurs in Trade Republic.
- **News kommen nicht vor den Profis an.** Die schnellsten kostenlosen Quellen liegen eine halbe bis fünf Minuten
  hinter der Veröffentlichung. Der Kurs hat dann oft schon reagiert.
- **Mitteilungen** laufen über Apple, Google und ntfy. Meist dauert das eine Sekunde, versprechen kann es niemand.
- **Die KI kann sich irren**, Quellen falsch einordnen oder etwas übersehen. Deshalb ist sie nur
  zweite Meinung und Filter, nie alleiniger Grund für einen Trade.
- **Nachrichten, Termine und Live-Einstiege sind nicht rückwirkend getestet.** Das macht das Papierdepot ab jetzt.
- **Termin-Quellen** sind kostenlose, inoffizielle Schnittstellen und können ausfallen. Dann
  steht ein Hinweis im Bericht.
