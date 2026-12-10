"""Gemeinsamer Zugang zu Claude: Anmeldung, Fehlerbehandlung, Kostenkontrolle.

Zwei Wege (config.yaml -> ki: zugang):

* abo (Standard): über Claude Code mit deinem Claude-Abo (Pro/Max). Keine Extrakosten,
  die Aufrufe zählen aber zu deinem Nutzungslimit, genau wie deine Chats mit Claude.
  Voraussetzung: Claude Code installiert und mit deinem Claude-Konto angemeldet.
  API-Zugangsdaten werden Claude Code bewusst NICHT mitgegeben, damit nie über die
  API abgerechnet wird. Eine Tagesgrenze für Aufrufe schont dein Limit.
* api: Claude-API mit eigenem Console-Konto (`ant auth login` oder ANTHROPIC_API_KEY).
  Kostet Geld und ist deshalb nur mit `kostenlos: false` erlaubt. Kosten werden pro Tag
  in data/ki_kosten.json mitgezählt; ist das Tagesbudget erreicht, pausiert die KI.

In beiden Fällen gilt: Klappt etwas nicht, arbeitet das System mit Wortliste und
Chartanalyse weiter.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import kostenlos, ordner

FALLBACK_BETA = "server-side-fallback-2026-07-01"

# Diese Variablen würden Claude Code auf API-Abrechnung umstellen – für den Abo-Weg entfernen
API_VARIABLEN = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "ANTHROPIC_CONFIG_DIR",
                 "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
LIMIT_TEXTE = ("hit your", "usage limit", "out of extra usage", "limit reached")
EXTRA_NUTZUNG_TEXTE = ("now using extra usage",)
ABO_SYSTEM = ("Du bist ein sorgfältiger Analyst. Befolge die Anweisungen im Abschnitt <anweisungen> "
              "der Eingabe. Antworte auf Deutsch.")
_ANMELDUNG: dict[str, tuple[float, str | None]] = {}  # Programmpfad -> (Zeit, Fehler): Prüfung zwischenspeichern


def abo_umgebung() -> dict:
    """Umgebung für Claude Code ohne API-Zugangsdaten: so kann nur dein Abo genutzt werden."""
    return {k: v for k, v in os.environ.items() if k not in API_VARIABLEN}


def _anmeldung_pruefen(programm: str) -> str | None:
    """Fragt Claude Code, wie es angemeldet ist. Gibt einen Fehlertext oder None (Abo ok) zurück."""
    try:
        r = subprocess.run([programm, "auth", "status", "--json"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60, env=abo_umgebung())
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"Claude Code startet nicht ({type(e).__name__})"
    try:
        s = json.loads(r.stdout)
    except json.JSONDecodeError:
        return "Anmeldestatus von Claude Code unlesbar – 'claude update' ausführen"
    if not s.get("loggedIn"):
        return "Claude Code ist nicht angemeldet – im Terminal 'claude' starten und mit deinem Claude-Konto anmelden"
    methode = s.get("authMethod")
    if methode == "oauth_token" or (methode == "claude.ai" and s.get("subscriptionType")):
        return None
    return ("Claude Code ist nicht mit einem Claude-Abo angemeldet (das würde API-Kosten verursachen) – "
            "in Claude Code /login wählen und dein Claude-Konto nehmen")


def json_aus_text(text: str) -> dict | None:
    """Erstes JSON-Objekt aus einem Text (falls die Antwort nicht als strukturierte Ausgabe kam)."""
    treffer = re.search(r"\{.*\}", text or "", re.S)
    if not treffer:
        return None
    try:
        daten = json.loads(treffer.group(0))
    except json.JSONDecodeError:
        return None
    return daten if isinstance(daten, dict) else None


class KI:
    def __init__(self, cfg: dict):
        kc = cfg.get("ki", {})
        self.modus = str(kc.get("modus", "auto")).lower()
        self.zugang = "api" if str(kc.get("zugang", "abo")).lower() == "api" else "abo"
        self.modell = kc.get("modell", "claude-opus-5-5")
        self.budget = float(kc.get("tagesbudget_usd", 3.0))
        preise = kc.get("preise", {})
        self.preis_ein = float(preise.get("eingabe_pro_mio", 4.0)) / 1e6
        self.preis_aus = float(preise.get("ausgabe_pro_mio", 20.0)) / 1e6
        self.preis_suche = float(preise.get("websuche", 0.01))
        # Zwischengespeicherte Eingaben (Prompt-Cache): lesen deutlich billiger, schreiben etwas teurer
        self.preis_cache_lesen = float(preise.get("cache_lesen_pro_mio", 0.05e6 * self.preis_ein)) / 1e6
        self.preis_cache_schreiben = float(preise.get("cache_schreiben_pro_mio", 1.25e6 * self.preis_ein)) / 1e6
        # Abo-Weg (Claude Code)
        self.abo_modell = str(kc.get("abo_modell", "sonnet"))
        self.abo_max = int(kc.get("abo_max_aufrufe_pro_tag", 12))
        self.abo_schlagzeilen = bool(kc.get("abo_schlagzeilen", False))
        self.abo_zeitlimit = int(kc.get("abo_zeitlimit_s", 300))
        self._programm_name = os.environ.get("SIGNAL_CLAUDE_BEFEHL") or str(kc.get("claude_befehl") or "claude")
        self._claude: str | None = None

        self.kostenlos = kostenlos(cfg)  # sperrt den API-Weg (kostet Geld); das Abo kostet nichts extra
        self.hinweis: str | None = None
        self._client = None
        self._anthropic = None
        self._kosten_pfad = ordner("data") / "ki_kosten.json"
        self.aktiv = self.modus in ("auto", "an", "on", "true")
        if not self.aktiv:
            return
        if self.zugang == "abo":
            fehler = self._abo_einrichten()
            if fehler:
                self.abschalten(fehler)
        elif self.kostenlos:
            self.aktiv = False
            self.hinweis = ("KI aus: Der API-Weg kostet Geld und ist im Kostenlos-Modus gesperrt "
                            "(ki: zugang: abo nutzt stattdessen dein Claude-Abo).")
        else:
            try:
                import anthropic
                self._anthropic = anthropic
                self._client = anthropic.Anthropic()
            except ImportError:
                self.abschalten("Paket 'anthropic' nicht installiert")
            except Exception as e:  # z. B. CredentialsError bei kaputtem Profil
                self.abschalten(f"Zugangsdaten nicht lesbar ({type(e).__name__})")

    def _abo_einrichten(self) -> str | None:
        programm = shutil.which(self._programm_name)
        if not programm:
            return "Claude Code nicht gefunden – installieren und anmelden, siehe README Abschnitt 7"
        gemerkt = _ANMELDUNG.get(programm)
        if gemerkt and time.monotonic() - gemerkt[0] < 600:
            fehler = gemerkt[1]
        else:
            fehler = _anmeldung_pruefen(programm)
            _ANMELDUNG[programm] = (time.monotonic(), fehler)
        if fehler is None:
            self._claude = programm
        return fehler

    # ------------------------------------------------------------ Zustand
    def abschalten(self, grund: str):
        if self.modus in ("an", "on", "true"):
            raise RuntimeError(f"KI ist auf 'an' gestellt, aber: {grund}")
        self.aktiv = False
        self.hinweis = f"KI aus ({grund}) – Wortliste und Chartanalyse laufen weiter."

    def _kosten(self) -> dict:
        heute = datetime.now(ZoneInfo("Europe/Berlin")).date().isoformat()
        try:
            k = json.loads(self._kosten_pfad.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            k = {}
        if k.get("datum") != heute:
            k = {"datum": heute, "usd": 0.0, "aufrufe": 0, "websuchen": 0}
        return k

    def kosten_heute(self) -> float:
        return self._kosten()["usd"]

    def abo_aufrufe_heute(self) -> int:
        return int(self._kosten().get("abo_aufrufe", 0))

    def kurzstatus(self) -> str:
        if not self.aktiv:
            return "aus"
        return "über dein Claude-Abo" if self.zugang == "abo" else "über die API (kostet Geld)"

    def _abo_sperren(self, grund: str):
        """Für den Rest des Tages keine Abo-Aufrufe mehr (z. B. Limit erreicht)."""
        k = self._kosten()
        k["abo_gesperrt"] = grund
        self._kosten_pfad.write_text(json.dumps(k), encoding="utf-8")
        self.hinweis = grund

    def verfuegbar(self) -> bool:
        if not self.aktiv:
            return False
        if self.zugang == "abo":
            k = self._kosten()
            if k.get("abo_gesperrt"):
                self.hinweis = k["abo_gesperrt"]
                return False
            if k.get("abo_aufrufe", 0) >= self.abo_max:
                self.hinweis = (f"KI: Tagesgrenze von {self.abo_max} Aufrufen über dein Claude-Abo erreicht "
                                "(schont dein Limit) – morgen geht es weiter.")
                return False
            return True
        if self.kosten_heute() >= self.budget:
            self.hinweis = f"KI-Tagesbudget von {self.budget:.2f} $ erreicht – KI pausiert bis morgen."
            return False
        return True

    def _verbuchen(self, antwort):
        u = getattr(antwort, "usage", None)
        if u is None:
            return
        ein = (getattr(u, "input_tokens", 0) or 0) * self.preis_ein \
            + (getattr(u, "cache_creation_input_tokens", 0) or 0) * self.preis_cache_schreiben \
            + (getattr(u, "cache_read_input_tokens", 0) or 0) * self.preis_cache_lesen
        aus = getattr(u, "output_tokens", 0) or 0  # enthält auch die Denk-Tokens
        stu = getattr(u, "server_tool_use", None)
        suchen = (getattr(stu, "web_search_requests", 0) or 0) if stu else 0
        k = self._kosten()
        k["usd"] = round(k["usd"] + ein + aus * self.preis_aus + suchen * self.preis_suche, 4)
        k["aufrufe"] += 1
        k["websuchen"] += suchen
        self._kosten_pfad.write_text(json.dumps(k), encoding="utf-8")

    # ------------------------------------------------------------ Anfrage
    def anfrage(self, **kwargs):
        """Schickt eine Anfrage an die Claude-API. Gibt die Antwort oder None (dann ohne KI weiter)."""
        if self.zugang != "api" or not self.verfuegbar():
            return None
        a = self._anthropic
        try:
            antwort = self._client.beta.messages.create(
                model=self.modell,
                # Lehnt das Modell aus Sicherheitsgründen ab, übernimmt automatisch ein anderes
                betas=[FALLBACK_BETA],
                fallbacks="default",
                **kwargs,
            )
        except TypeError as e:
            if "authentication" not in str(e).lower():
                raise
            self.abschalten("keine Zugangsdaten – 'ant auth login' oder ANTHROPIC_API_KEY setzen")
            return None
        except getattr(a, "CredentialsError", ()) as e:
            self.abschalten(f"keine gültigen Zugangsdaten ({str(e)[:80]})")
            return None
        except (a.AuthenticationError, a.PermissionDeniedError):
            self.abschalten("Zugangsdaten ungültig")
            return None
        except a.NotFoundError:
            self.abschalten(f"Modell '{self.modell}' nicht verfügbar")
            return None
        except a.RateLimitError:
            self.hinweis = "KI: Abruflimit erreicht, teils ohne KI weitergearbeitet."
            return None
        except a.BadRequestError as e:
            self.hinweis = f"KI: Anfrage abgelehnt ({str(getattr(e, 'message', e))[:120]})."
            return None
        except a.APIStatusError as e:
            self.hinweis = f"KI: API-Fehler {e.status_code}, teils ohne KI weitergearbeitet."
            return None
        except a.APIConnectionError:
            self.hinweis = "KI: keine Verbindung, teils ohne KI weitergearbeitet."
            return None
        self._verbuchen(antwort)
        return antwort

    # ------------------------------------------------------------ Abo-Weg (Claude Code)
    def abo_anfrage(self, anweisungen: str, inhalt: str, schema: dict | None = None,
                    websuche: bool = False) -> dict | None:
        """Fragt Claude über Claude Code (`claude -p`) mit deinem Claude-Abo.

        Gibt {"text": str, "daten": dict | None} zurück oder None (dann ohne KI weiter)."""
        if self.zugang != "abo" or not self._claude or not self.verfuegbar():
            return None
        arbeitsordner = ordner("data") / "claude_code"  # leer: Claude Code sieht keine Projektdateien
        arbeitsordner.mkdir(parents=True, exist_ok=True)
        befehl = [self._claude, "-p", "--output-format", "json", "--model", self.abo_modell,
                  "--system-prompt", ABO_SYSTEM, "--tools", "WebSearch" if websuche else "",
                  "--permission-mode", "dontAsk", "--no-session-persistence", "--safe-mode"]
        if websuche:
            befehl += ["--allowedTools", "WebSearch"]
        if schema:
            befehl += ["--json-schema", json.dumps(schema, ensure_ascii=True)]
        eingabe = f"<anweisungen>\n{anweisungen}\n</anweisungen>\n\n{inhalt}"
        k = self._kosten()
        k["abo_aufrufe"] = k.get("abo_aufrufe", 0) + 1
        self._kosten_pfad.write_text(json.dumps(k), encoding="utf-8")
        try:
            r = subprocess.run(befehl, input=eingabe, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=self.abo_zeitlimit, env=abo_umgebung(),
                               cwd=arbeitsordner)
        except subprocess.TimeoutExpired:
            self.hinweis = "KI (Abo): Zeitüberschreitung, teils ohne KI weitergearbeitet."
            return None
        except OSError as e:
            self.abschalten(f"Claude Code startet nicht ({type(e).__name__})")
            return None
        alles = f"{r.stdout}\n{r.stderr}".lower()
        extra = any(t in alles for t in EXTRA_NUTZUNG_TEXTE)
        if extra:  # Extra-Nutzung kostet Geld: ab sofort für heute keine Aufrufe mehr
            self._abo_sperren("KI aus für heute: Claude Code meldet kostenpflichtige Extra-Nutzung. "
                              "Schalte sie in den Claude-Einstellungen ab, dann bleibt alles kostenlos.")
        try:
            daten = json.loads(r.stdout)
        except json.JSONDecodeError:
            daten = None
        if not isinstance(daten, dict):
            if extra:
                return None
            if any(t in alles for t in LIMIT_TEXTE):
                self._abo_sperren("KI: Nutzungslimit deines Claude-Abos erreicht – heute ohne KI weiter.")
            else:
                self.hinweis = f"KI (Abo): unerwartete Antwort von Claude Code ({(r.stderr or r.stdout).strip()[:120]})."
            return None
        text = str(daten.get("result") or "")
        if daten.get("is_error") or daten.get("subtype") != "success":
            if extra:
                return None
            if any(t in (text.lower() + alles) for t in LIMIT_TEXTE):
                self._abo_sperren("KI: Nutzungslimit deines Claude-Abos erreicht – heute ohne KI weiter.")
            elif "login" in text.lower() or "authenticat" in text.lower():
                _ANMELDUNG.clear()
                self.abschalten("Claude Code ist nicht mehr angemeldet – 'claude' starten und neu anmelden")
            else:
                self.hinweis = f"KI (Abo): {(text or str(daten.get('subtype')))[:120]}"
            return None
        struktur = daten.get("structured_output")
        if schema and not isinstance(struktur, dict):
            struktur = json_aus_text(text)
        return {"text": text.strip(), "daten": struktur if isinstance(struktur, dict) else None}
