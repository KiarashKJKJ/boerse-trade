"""Zeichnet die Symbole der App (Kerzen auf Dunkelblau) nach app/icons. Nur nötig, wenn sich das Aussehen ändern soll.

    python werkzeuge/app_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

GROSS = 2048
KERZEN = [  # x, Docht oben, Körper oben, Körper unten, Docht unten (0–1), steigt?
    (0.24, 0.44, 0.52, 0.70, 0.78, False),
    (0.415, 0.40, 0.47, 0.64, 0.74, True),
    (0.585, 0.30, 0.36, 0.53, 0.60, True),
    (0.76, 0.18, 0.24, 0.44, 0.52, True),
]


def symbol(groesse: int, rand: float = 0.0) -> Image.Image:
    bild = Image.new("RGB", (GROSS, GROSS))
    z = ImageDraw.Draw(bild)
    oben, unten = (11, 16, 32), (30, 48, 104)
    for y in range(GROSS):
        a = y / GROSS
        z.line((0, y, GROSS, y), fill=tuple(round(o + (u - o) * a) for o, u in zip(oben, unten)))
    p = lambda w: (rand + w * (1 - 2 * rand)) * GROSS  # noqa: E731
    halb, docht = 0.058 * (1 - 2 * rand) * GROSS, 0.011 * (1 - 2 * rand) * GROSS
    for x, do, ko, ku, du, steigt in KERZEN:
        farbe = (47, 208, 178) if steigt else (255, 107, 104)
        z.rounded_rectangle((p(x) - docht, p(do), p(x) + docht, p(du)), radius=docht, fill=farbe)
        z.rounded_rectangle((p(x) - halb, p(ko), p(x) + halb, p(ku)), radius=halb * 0.38, fill=farbe)
    return bild.resize((groesse, groesse), Image.LANCZOS)


if __name__ == "__main__":
    ziel = Path(__file__).resolve().parent.parent / "app" / "icons"
    ziel.mkdir(parents=True, exist_ok=True)
    for name, groesse, rand in (("icon-180", 180, 0), ("icon-192", 192, 0), ("icon-512", 512, 0), ("icon-maske-512", 512, 0.12)):
        symbol(groesse, rand).save(ziel / f"{name}.png", optimize=True)
    print("Symbole gezeichnet:", ", ".join(p.name for p in sorted(ziel.glob("*.png"))))
