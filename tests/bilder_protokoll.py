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
bilder = []
for p in sorted(p for p in ordner.glob("*") if p.suffix in (".png", ".jpg")):
    try:
        b = Image.open(p).convert("RGB")
        bilder.append((p.stem, b.resize((400, round(b.height * 400 / b.width)), Image.LANCZOS)))
    except OSError as e:  # ein halb geschriebenes Foto hält die anderen nicht auf
        print(f"Bild {p.name} ist kaputt: {e}")
for start in range(0, len(bilder), je_blatt):
    teil = [b for _, b in bilder[start:start + je_blatt]]
    blatt = Image.new("RGB", (len(teil) * 410 - 10, max(b.height for b in teil)), (128, 128, 128))
    for i, b in enumerate(teil):
        blatt.paste(b, (i * 410, 0))
    puffer = io.BytesIO()
    blatt.save(puffer, "JPEG", quality=62)
    text = base64.b64encode(puffer.getvalue()).decode()
    print(f"BLATT-ANFANG {start // je_blatt} {' '.join(name for name, _ in bilder[start:start + je_blatt])}")
    for i in range(0, len(text), 1000):
        print(text[i:i + 1000])
    print("BLATT-ENDE", flush=True)
time.sleep(5)   # endet der Schritt sofort, fehlt auf GitHubs Macs der Schluss des Protokolls
