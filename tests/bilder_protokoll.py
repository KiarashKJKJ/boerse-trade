"""Schreibt Bildschirmfotos klein und als Text ins Protokoll (für Prüfungen auf GitHub, wenn man an die
hochgeladenen Dateien nicht herankommt). Zurück: den Text zwischen den Marken mit base64 dekodieren.

    python tests/bilder_protokoll.py Ordner [Bilder je Blatt]
"""
from __future__ import annotations

import base64
import io
import sys
import time
from pathlib import Path

from PIL import Image

ordner, je_blatt = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 5
dateien = sorted(p for p in ordner.glob("*") if p.suffix in (".png", ".jpg"))
for start in range(0, len(dateien), je_blatt):
    teil = [Image.open(p).convert("RGB") for p in dateien[start:start + je_blatt]]
    teil = [b.resize((400, round(b.height * 400 / b.width)), Image.LANCZOS) for b in teil]
    blatt = Image.new("RGB", (len(teil) * 410 - 10, max(b.height for b in teil)), (128, 128, 128))
    for i, b in enumerate(teil):
        blatt.paste(b, (i * 410, 0))
    puffer = io.BytesIO()
    blatt.save(puffer, "JPEG", quality=62)
    text = base64.b64encode(puffer.getvalue()).decode()
    print(f"BLATT-ANFANG {start // je_blatt} {' '.join(p.stem for p in dateien[start:start + je_blatt])}")
    for i in range(0, len(text), 1000):
        print(text[i:i + 1000])
    print("BLATT-ENDE", flush=True)
time.sleep(5)   # endet der Schritt sofort, fehlt auf GitHubs Macs der Schluss des Protokolls
