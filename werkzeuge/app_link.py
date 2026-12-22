"""Schickt den Link zum Einrichten der eigenen App in die ntfy-App. Der Code steckt schon darin.

    NTFY_THEMA=… python werkzeuge/app_link.py

Auf GitHub: Actions → App → Run workflow → „Danach den Link … schicken“ (geht erst, wenn die App online ist).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from signal_system.config import lade_config  # noqa: E402
from signal_system.notify import sende_app_link  # noqa: E402

if __name__ == "__main__":
    if not sende_app_link(lade_config()):
        raise SystemExit("Der Link ging nicht raus: Es fehlt das Thema (Secret NTFY_THEMA), oder ntfy hat ihn nicht angenommen.")
    print("Der Link zum Einrichten ist in der ntfy-App.")
