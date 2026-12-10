#!/bin/bash
# Börsen-Signal starten (Mac, geht auch unter Linux): Doppelklick oder im Terminal
#   bash Starten_Mac.command
# Beim ersten Mal werden die Pakete installiert und Telegram verbunden, danach startet
# der Live-Modus. Was genau passiert, steht in deploy/starter.py.
cd "$(dirname "$0")" || exit 1

warten() { echo; read -r -p "Zum Schließen Enter drücken ... " _; }

if [ ! -f deploy/starter.py ]; then
  echo "Bitte die ZIP-Datei zuerst entpacken (Doppelklick darauf) und dann im entpackten"
  echo "Ordner Starten_Mac.command öffnen."
  warten; exit 1
fi

PYTHON=""
for KANDIDAT in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
                /opt/homebrew/bin/python3 /usr/local/bin/python3 python3 python; do
  if command -v "$KANDIDAT" >/dev/null 2>&1 &&
     "$KANDIDAT" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
    PYTHON="$KANDIDAT"
    break
  fi
done

if [ -z "$PYTHON" ]; then
  echo "Python 3.11 oder neuer fehlt noch. So geht es:"
  echo "  1. Gleich öffnet sich python.org. Dort den gelben Download-Knopf klicken und installieren."
  echo "  2. Danach diese Datei noch einmal öffnen."
  { open "https://www.python.org/downloads/" || xdg-open "https://www.python.org/downloads/"; } >/dev/null 2>&1
  warten; exit 1
fi

"$PYTHON" deploy/starter.py
warten
