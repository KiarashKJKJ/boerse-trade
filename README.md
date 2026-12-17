# Börsen-Signal-System

Sagt dir jeden Tag, **welche Aktie LONG, SHORT oder ABWARTEN**, mit **Hebel, Knock-out-Schwelle,
Stop-Loss, Kursziel und Einsatz in Euro**, passend für Knock-outs bei Trade Republic. Im
**Live-Modus** beobachtet es den Handelstag und schickt dir eine **Push-Nachricht aufs Handy**
(kostenlose App ntfy, auf Wunsch zusätzlich Telegram), sobald etwas zu tun ist:

```
📊 Börsen-Signale Mi 09.12.2026                 ← jeden Morgen der Tagesbericht
⏰ In 40 Min (14:30 Uhr): USA: Inflationsdaten  ← Vorwarnung vor wichtigen Terminen
🟢 JETZT LONG KAUFEN: Nvidia (NVDA)                  ← wenn der Kursverlauf das Signal bestätigt
📰 Nvidia: Gewinnwarnung …                      ← wichtige Nachrichten
   ⚠️ Widerspricht deinem LONG
🔴 JETZT LONG VERKAUFEN (Stop erreicht): Nvidia ← Ausstiege: Stop, Ziel, Zahlen, News
🌙 Bilanz Mi 09.12. (Papierdepot): −45 €        ← abends: was hat es gebracht?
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
                         Tagesbericht ─► Live-Modus (Einstieg/Ausstieg/News/Termine) ─► Handy (ntfy/Telegram)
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
- **Deshalb ist das System absichtlich vorsichtig:** höchstens 1 % des Kapitals Verlust pro Trade
  bis zum Stop, höchstens 4 % bei einem Knock-out, höchstens Hebel 5, kein Trade vor
  Quartalszahlen, bei kritischen News, in Panikphasen oder bei Risiko über 7/10.
- **Genau für deine Frage „Funktioniert das theoretisch?“ gibt es das Papierdepot:** Der
  Live-Modus kauft und verkauft jedes Signal automatisch auf dem Papier, mit Hebel,
  Knock-out, Spread, Gebühren und Haltekosten. Nach 4 bis 8 Wochen siehst du schwarz auf weiß
  (`/bilanz`), ob es Geld verdient hätte. Erst dann über echtes Geld nachdenken.
- Das ist ein Werkzeug, keine Anlageberatung.

---

## Kosten: standardmäßig 0 €

In `config.yaml` steht `kostenlos: true`. Dann kostet nichts extra: Kurse von Yahoo, Nachrichten aus
RSS-Feeds (Google News, Yahoo, tagesschau), Termine (Nasdaq, Wirtschaftskalender), Push-Nachrichten
über ntfy oder Telegram, auf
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

## 3. Der Tagesbericht

```bash
python run_daily.py              # alles (Kurse, News, Termine, KI)
python run_daily.py --ohne-ki    # ohne Claude (kostet nichts)
python run_daily.py --ohne-news  # nur Chartanalyse
python run_daily.py --nur SAP.DE NVDA
```

Im Live-Modus entsteht er jeden Morgen um 7:45 Uhr automatisch. Pro Trade steht drin:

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

Läuft dauerhaft und prüft alle 5 Minuten:

| Meldung | Wann |
|---|---|
| 📊 Tagesbericht | Mo–Fr ab 7:45 Uhr |
| ⏰ Vorwarnung | 45 Min vor Zinsentscheiden, Inflations- und Arbeitsmarktdaten. 30 Min davor bis 30 Min danach keine neuen Einstiege |
| 🟢 JETZT LONG KAUFEN / 🔴 JETZT SHORT KAUFEN | Tagessignal **und** Kursverlauf passen (siehe unten) |
| 🔴 JETZT LONG/SHORT VERKAUFEN, 💥 KNOCK-OUT | Stop, Ziel oder KO-Schwelle erreicht |
| 🔒 Stop auf Einstand | Trade liegt 1 R im Plus (so weit, wie der Stop entfernt war): Stop auf den Kaufkurs ziehen |
| 📅 Vor den Zahlen schließen | Quartalszahlen morgen früh oder heute Abend |
| ⏱ Jetzt schließen | Maximale Haltedauer erreicht |
| 📰 News | Neue Meldung mit starker Wirkung, mit Hinweis, wenn sie deiner Position widerspricht. Bei offener Position: Ausstieg im Papierdepot |
| 🇺🇸 US-Start | 30 Min vor der US-Eröffnung (meist 15:30) Ausblick über den Nasdaq-Future, danach die Start-Bilanz. Von der Eröffnung bis 15 Min danach keine neuen Einstiege; danach keine deutschen Einstiege gegen einen klar laufenden US-Markt |
| 🗓 Fahrplan, 👀 Gleich interessant | Morgens nach dem Bericht: wann was wichtig wird. Tagsüber: Einstieg steht kurz bevor |
| 🚨 Markt-Schock | DAX oder S&P 500 heute ±1,5 % oder VIX +15 % |
| 🌙 Bilanz | Abends 22:15 Uhr, freitags mit Wochenbilanz und Terminen der nächsten Woche |

### Wann kommt „JETZT LONG“?

Das Tagessignal allein reicht nicht. Der Einstieg kommt erst, wenn der Handelstag es bestätigt
(für Short spiegelbildlich):

1. Die ersten 30 Minuten nach Börsenstart sind vorbei (dann schwankt es am wildesten)
2. Der Kurs bricht über das Hoch dieser ersten 30 Minuten aus
3. Er liegt über dem Tagesdurchschnittspreis (VWAP)
4. Der 5-Minuten-Trend zeigt nach oben (EMA 9 über EMA 21)
5. Nicht hinterherlaufen: höchstens 1 Tagesschwankung (ATR) über dem VWAP
6. Der Gesamtmarkt fällt nicht stärker als 0,6 %
7. Keine Gegen-Nachricht in den letzten 6 Stunden, keine Quartalszahlen bis morgen, kein Termin in der Sperrzeit

Zusätzlich beobachtet der Live-Modus **Kandidaten**: Aktien mit schwächerem Tagessignal. Die
kommen nur mit deutlich erhöhtem Volumen (1,5-fach) und nur mit kleinem Hebel. Pro Aktie gibt es
höchstens einen Einstieg pro Tag, insgesamt höchstens 5 offene Positionen.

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
- **`boersenstart: {vorher_minuten: 10, takt_minuten: 5, bis_minuten: 60}`:** Rund um den US-Start
  kommen eigene Meldungen zu den Schwerpunkt-Werten: 10 Minuten vorher „⏰ Gleich US-Start“ mit den
  vorbörslichen Kursen, zum Start „🔔 US-Start“ mit den Eröffnungskursen, danach bis 60 Minuten nach
  dem Start alle 5 Minuten „📊 Zwischenstand“ (ab 16:00 mit Long-/Short-Marken). In dieser Zeit prüft
  der Dauerlauf jede Minute.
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
Währung der Aktie notieren. Der Einsatz ist immer in Euro. **Prüfe den Kurs in der App:** Die
kostenlosen Kursdaten sind je nach Börse bis zu 15 Minuten verzögert.

## 6. Benachrichtigung aufs Handy (kostenlos)

### ntfy: am einfachsten

ntfy ist eine kostenlose Push-App, ohne Konto, ohne Token, ohne Chat-ID.

1. App **ntfy** installieren (iPhone: App Store, Android: Google Play oder F-Droid).
2. In der App auf **+** tippen, das **Thema** aus `config.yaml` (Abschnitt `benachrichtigung`,
   Eintrag `ntfy_thema`) eintragen und abonnieren. Fertig.

Jede Meldung kommt als Push-Nachricht, die erste Zeile fett als Überschrift. Einstiege, Ausstiege,
Knock-outs und Markt-Schocks kommen mit hoher Priorität (langes Vibrieren). Das Thema ist ein
zufälliger Name und wirkt wie ein Passwort: Wer es kennt, kann mitlesen. Also nicht öffentlich
teilen und das GitHub-Repository privat lassen. Neues Thema: in `config.yaml` einen anderen
zufälligen Namen eintragen (Buchstaben, Ziffern, `-` und `_`, höchstens 64 Zeichen) und in der App
neu abonnieren. Statt in `config.yaml` geht auch die Umgebungsvariable bzw. das GitHub-Secret
`NTFY_THEMA`. `ntfy_thema: ""` schaltet ntfy ab.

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

## 8. Schnellere Nachrichten: Finnhub und X

Ohne Zusatz liest das System Google News, Yahoo Finance und tagesschau.de. Das ist kostenlos, aber
oft einige Minuten bis eine Stunde hinter den schnellsten Quellen.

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
  (falls eingerichtet), Yahoo Finance (auch deutsche Aktien). Regeln:
  - Zahlen heute oder am nächsten Handelstag: **kein neuer Trade**
  - Zahlen im Haltezeitraum: Haltedauer endet am Vortag
  - Offene Positionen: Meldung „📅 Vor den Zahlen schließen“ in der letzten Handelsstunde davor
- **Wirtschaftsdaten** mit hoher Bedeutung für USA und Euroraum (Zinsentscheide, Inflation,
  Arbeitsmarkt …): Vorwarnung 45 Minuten vorher, keine neuen Einstiege 30 Minuten davor bis danach
- **Eigene Termine**, falls eine Quelle etwas nicht kennt, in `config.yaml` unter `termine: manuell`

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

Nur so prüft das System wirklich alle 5 Minuten und beantwortet Befehle sofort.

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

1. Kostenloses Konto auf [github.com](https://github.com) und ein neues **privates** Repository
   anlegen ([github.com/new](https://github.com/new), Name z. B. `boersen-signal`, sonst nichts ankreuzen).
2. Code hochladen. Nur mit dem Handy: GitHub unter
   [claude.ai/connect-github](https://claude.ai/connect-github) mit Claude verbinden, der
   Claude-App das Repository erlauben und Claude bitten, den Code hochzuladen. Vom PC: diesen
   Ordner hochladen (ohne `.env`!).
3. App **ntfy** installieren und das Thema aus `config.yaml` abonnieren (Abschnitt 6).
4. Nach dem Hochladen startet GitHub sofort einen ersten Lauf: Nach 2 bis 4 Minuten kommen
   „✅ Verbunden!“ und der Tagesbericht aufs Handy. Ab dann läuft alles von selbst: Mo–Fr von 6:30 bis 22:20 Uhr ein Dauerlauf,
   der alle 3 Minuten prüft (morgens Tagesbericht mit Fahrplan, stündlich Marktupdate, abends Bilanz).
   Er läuft jeweils bis zu 2 Stunden und startet dann den nächsten. Sonntags der Backtest.
   Dafür das Repository **öffentlich** machen (unbegrenzte Gratis-Minuten) und das ntfy-Thema nicht in
   `config.yaml`, sondern als Secret `NTFY_THEMA` eintragen.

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

Einschränkungen: Einstiege, Ausstiege und Antworten auf Befehle kommen nur alle 12 Minuten, und
GitHub startet geplante Läufe teils mit Verspätung. Kommt plötzlich nichts mehr, unter
**Actions** nachsehen. Nach 60 Tagen ohne Änderungen am Repository kann GitHub Zeitpläne abschalten.

Kosten: Das kostenlose GitHub-Konto enthält für private Repositories 2.000 Minuten im Monat
([GitHub-Doku](https://docs.github.com/en/billing/concepts/product-billing/github-actions)). Ein
Durchlauf dauert meist unter einer Minute, das ergibt grob 1.700 Minuten im Monat, also
innerhalb des Kontingents. Hinterleg bei GitHub keine Zahlungsmethode, dann kann auch nichts
abgebucht werden. Den Verbrauch siehst du unter **Settings → Billing**.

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
python -m pytest tests
```

64 Tests, alle ohne Internet: Indikatoren, Signale, Positionsgröße, Kalender, Risikomodell,
Finnhub/X (inkl. Budget), Kostenlos-Modus, KI über API und Abo (mit gefälschtem Claude Code,
das echte wird nie gestartet), Papierdepot, ntfy (es geht nie eine echte Push-Nachricht raus),
Telegram-Bot, Telegram-Einrichtung, Starter und ein
komplett simulierter Handelstag (Bericht → Vorwarnung → JETZT LONG → Stop → Bilanz).

## Ehrliche Grenzen

- **Verzögerte Kurse:** Kostenlose Yahoo-Daten sind je nach Börse bis zu 15 Minuten alt. Gerade
  bei schnellen Bewegungen kann der Kurs in der App schon woanders stehen.
- **News kommen nicht vor den Profis an.** Kostenlose RSS-Feeds hängen oft Minuten bis eine Stunde
  hinterher. Auch X-Squawks (kostenpflichtig) sind Sekunden bis Minuten hinter
  Bloomberg-Terminals. Das System reagiert schnell für einen Privatanleger, nicht für einen Hochfrequenzhändler.
- **Die KI kann sich irren**, Quellen falsch einordnen oder etwas übersehen. Deshalb ist sie nur
  zweite Meinung und Filter, nie alleiniger Grund für einen Trade.
- **Nachrichten, Termine und Live-Einstiege sind nicht rückwirkend getestet.** Das macht das Papierdepot ab jetzt.
- **Termin-Quellen** sind kostenlose, inoffizielle Schnittstellen und können ausfallen. Dann
  steht ein Hinweis im Bericht.
