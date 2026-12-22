#!/usr/bin/env bash
# Bringt die App online, sobald jemand GitHub Pages eingeschaltet hat (Settings → Pages → Source „GitHub Actions“).
# Läuft im Hintergrund neben dem Dauerlauf und sieht jede Minute nach. Ist die App schon online, ist sofort Schluss.
# Klappt die Veröffentlichung nicht gleich, kommt nach einer Viertelstunde der nächste Versuch (höchstens drei).
# Aufruf: app_online.sh <Adresse der App> [Pause in Sekunden] [so oft nachsehen]
set -u
adresse=$1 pause=${2:-60} runden=${3:-112}
versuche=0 fruehestens=1

for ((i = 1; i <= runden; i++)); do
  if curl -sf --max-time 20 -o /dev/null "${adresse}konfig.json"; then
    echo "App ist online: $adresse"; exit 0
  fi
  if [ "$versuche" -lt 3 ] && [ "$i" -ge "$fruehestens" ] &&
     [ "$(gh api "repos/$GITHUB_REPOSITORY/pages" --jq .build_type 2>/dev/null)" = workflow ]; then
    versuche=$((versuche + 1)) fruehestens=$((i + 15))
    echo "GitHub Pages ist an, die App wird veröffentlicht (Versuch $versuche)"
    gh workflow run app.yml --repo "$GITHUB_REPOSITORY" --ref "$GITHUB_REF_NAME"
  fi
  [ "$i" -lt "$runden" ] && sleep "$pause"
done
[ "$versuche" -gt 0 ] && echo "Die App ist trotz $versuche Versuchen nicht online" || echo "GitHub Pages ist noch aus"
