"""Börsen-Signal-System: tägliche Long/Short-Signale mit Hebel-Vorschlag."""
import sys


def konsole_utf8() -> None:
    """Verhindert Abstürze durch Umlaute/Emojis in der Windows-Konsole."""
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            try:
                strom.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
