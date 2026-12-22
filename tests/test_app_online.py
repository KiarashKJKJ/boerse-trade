"""Der Helfer, der die App veröffentlicht, sobald GitHub Pages eingeschaltet ist. Mit nachgemachten Programmen, ohne Netz und ohne Warten."""
import os
import subprocess
from pathlib import Path

import pytest

SKRIPT = Path(__file__).parent.parent / "werkzeuge" / "app_online.sh"
PROGRAMME = {
    # „gh api“ zählt die Runden, „gh workflow run“ merkt sich, in welcher Runde veröffentlicht werden sollte
    "gh": '''n=$(cat "$ORDNER/runde" 2>/dev/null || echo 0)
if [ "$1" = api ]; then echo $((n + 1)) > "$ORDNER/runde"; [ "$n" -ge "$AN" ] && echo workflow || { echo '{"message":"Not Found"}'; exit 1; }
else echo "$n $*" >> "$ORDNER/starts"; fi''',
    "curl": '[ "$(cat "$ORDNER/runde" 2>/dev/null || echo 0)" -ge "$ONLINE" ]',
    "sleep": "exit 0",
}


@pytest.mark.skipif(os.name == "nt", reason="läuft nur auf GitHub (Linux)")
@pytest.mark.parametrize("an, online, runden, ausgabe", [
    (999, 999, [], "GitHub Pages ist noch aus"),
    (3, 6, [4], "App ist online"),
    (3, 14, [4, 12], "App ist online"),                                  # der erste Versuch ging schief
    (0, 999, [1, 9, 17, 25], "trotz 4 Versuchen nicht online"),
    (0, 0, [], "App ist online"),                                        # war es schon
])
def test_app_geht_online_sobald_pages_an_ist(tmp_path, an, online, runden, ausgabe):
    for name, inhalt in PROGRAMME.items():
        (tmp_path / name).write_text(f"#!/bin/bash\n{inhalt}\n")
        (tmp_path / name).chmod(0o755)
    umgebung = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "ORDNER": str(tmp_path), "AN": str(an), "ONLINE": str(online),
                "GITHUB_REPOSITORY": "wer/was", "GITHUB_REF_NAME": "main"}
    r = subprocess.run(["bash", str(SKRIPT), "https://example.com/", "60", "60"], env=umgebung, capture_output=True, text=True, timeout=60)
    starts = (tmp_path / "starts").read_text().splitlines() if (tmp_path / "starts").exists() else []
    assert [int(z.split()[0]) for z in starts] == runden and ausgabe in r.stdout.splitlines()[-1] and r.returncode == 0, r
    assert all(z.endswith("workflow run app.yml --repo wer/was --ref main") for z in starts)
