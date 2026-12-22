#!/usr/bin/env bash
# Installiert einen Browser zum Testen auf GitHub. Der Download bleibt dort manchmal einfach hängen:
# Dann wird nach drei Minuten abgebrochen und neu begonnen (höchstens dreimal). Normal sind 20 bis 60 Sekunden.
# Aufruf: browser_holen.sh <chromium|webkit|chrome> [Geduld in Sekunden]
set -u
npm install --no-save --no-package-lock "playwright@$PLAYWRIGHT" || exit 1
for versuch in 1 2 3; do
  timeout --kill-after=10 "${2:-180}" npx playwright install --with-deps "$1" && exit 0
  echo "Versuch $versuch hat nicht geklappt"
  sudo pkill -9 apt-get; sudo dpkg --configure -a   # sonst sperrt der abgebrochene Versuch den nächsten
done
exit 1
