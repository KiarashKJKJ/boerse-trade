#!/usr/bin/env bash
# Bringt die App online, sobald jemand GitHub Pages eingeschaltet hat (Settings → Pages → Source „GitHub Actions“).
# Läuft im Hintergrund neben dem Dauerlauf und sieht alle paar Minuten nach. Ist die App schon online, ist sofort Schluss.
# Aufruf: app_online.sh <Adresse der App> [Pause in Sekunden] [Versuche]
set -u
adresse=$1 pause=${2:-150} versuche=${3:-45}

for ((i = 1; i <= versuche; i++)); do
  if curl -sf --max-time 20 -o /dev/null "${adresse}konfig.json"; then
    echo "App ist online: $adresse"; exit 0
  fi
  if [ "$(gh api "repos/$GITHUB_REPOSITORY/pages" --jq .build_type 2>/dev/null)" = workflow ]; then
    echo "GitHub Pages ist an, die App wird veröffentlicht"
    gh workflow run app.yml --repo "$GITHUB_REPOSITORY" --ref "$GITHUB_REF_NAME"; exit
  fi
  [ "$i" -lt "$versuche" ] && sleep "$pause"
done
echo "GitHub Pages ist noch aus"
