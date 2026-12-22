#!/usr/bin/env bash
# Installiert einen Browser zum Testen auf GitHub. Der Download wird dort manchmal quälend langsam (minutenlang statt Sekunden):
# Dann wird nach 90 Sekunden abgebrochen und neu begonnen, höchstens fünfmal. Was schon geladen ist, bleibt liegen.
# Ab dem zweiten Versuch kommt alles direkt von Ubuntu statt von der Kopie bei Microsoft: Am 22.12.2026 lieferte die nur 100 kB/s.
# Aufruf: browser_holen.sh <chromium|webkit|chrome> [Geduld in Sekunden]
set -u
npm install --no-save --no-package-lock "playwright@$PLAYWRIGHT" || exit 1
for versuch in 1 2 3 4 5; do
  timeout --kill-after=10 "${2:-90}" npx playwright install --with-deps "$1" && exit 0
  echo "Versuch $versuch hat nicht geklappt"
  sudo pkill -9 apt-get; sudo dpkg --configure -a   # sonst sperrt der abgebrochene Versuch den nächsten
  sudo sed -i '/priority:1$/d' /etc/apt/apt-mirrors.txt
done
exit 1
