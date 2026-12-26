"""Tagesbericht als HTML (fürs Handy), Markdown, JSON und Telegram-Text."""
from __future__ import annotations

import html
import json
from datetime import datetime

from .config import ordner, schwerpunkt
from .kalender import WOCHENTAG
from .risk import zock_haupt, zock_plan
from .strategy import Signal

WT_KURZ = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
HINWEIS = (
    "Keine Anlageberatung. Die Signale beruhen auf Regeln und Wahrscheinlichkeiten und "
    "liegen oft falsch. Hebelprodukte können bis zum Totalverlust des Einsatzes führen. "
    "Setze nur Geld ein, dessen Verlust du verkraften kannst."
)
KI_URTEIL = {"LONG": "Long", "SHORT": "Short", "ABWARTEN": "Abwarten"}


def eur(x: float | None, nachkomma: int = 2, symbol: str = "€") -> str:
    if x is None:
        return "–"
    s = f"{x:,.{nachkomma}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} {symbol}"


def zahl(x: float, nachkomma: int = 2) -> str:
    return f"{x:,.{nachkomma}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pm_eur(x: float | None) -> str:
    if x is None:
        return "–"
    return ("+" if x > 0 else "−" if x < 0 else "±") + eur(abs(x), 0)


def und(worte: list[str]) -> str:
    """„Nvidia, AMD und Micron“"""
    return " und ".join([", ".join(worte[:-1]), worte[-1]] if len(worte) > 1 else worte)


def pm_prozent(x: float | None, stellen: int = 1) -> str:
    """0.012 -> „+1,2 %“. Was auf null gerundet wird, bekommt kein Vorzeichen („±0,0 %“)."""
    if x is None:
        return "–"
    gerundet = round(x * 100, stellen)
    return ("+" if gerundet > 0 else "−" if gerundet < 0 else "±") + f"{zahl(abs(gerundet), stellen)} %"


def prozent(x: float | None, nachkomma: int = 0) -> str:
    if x is None:
        return "–"
    if 0 <= x < 0.005 and nachkomma == 0:
        return "< 1 %"  # Schätzung – nie wirklich null
    return f"{zahl(x * 100, nachkomma)} %"


def datum_text(t: datetime) -> str:
    return f"{WOCHENTAG[t.weekday()]}, {t:%d.%m.%Y, %H:%M} Uhr"


def _trades(signale: list[Signal]) -> list[Signal]:
    return [s for s in signale if s.aktion in ("LONG", "SHORT") and s.position]


def live_kandidaten(signale: list[Signal], cfg: dict | None) -> list[Signal]:
    """Schwächere Signale ohne Filter-Warnung, die der Live-Modus zusätzlich beobachtet."""
    schwelle = (cfg or {}).get("live", {}).get("kandidat_schwelle", 0.30)
    return [s for s in signale if s.kandidat and abs(s.score) >= schwelle]


def blockiert(signale: list[Signal], cfg: dict | None) -> list[Signal]:
    """Signale, die stark genug für einen Trade wären, aber von einem Filter gestoppt wurden."""
    sc = (cfg or {}).get("signal", {})
    lang, kurz = sc.get("schwelle_long", 0.4), sc.get("schwelle_short", -0.4)
    return [s for s in signale if s.aktion == "ABWARTEN" and s.warnungen and (s.score >= lang or s.score <= kurz)]


def _richtung_wort(score: float) -> str:
    return "Long" if score > 0 else "Short"


def risiko_text(s: Signal) -> str:
    if not s.risiko_score:
        return "–"
    txt = f"{s.risiko_score}/10 ({s.risiko})"
    p = (s.risiko_details or {}).get("ko_wahrscheinlichkeit")
    if p is not None and s.position:
        txt += f" · Knock-out-Wahrscheinlichkeit ca. {prozent(p)}"
    return txt


def historie_text(s: Signal) -> str:
    h = s.historie
    if not h or not h.get("trades"):
        return ""
    pf = h.get("profit_faktor")
    pf_txt = f", Profit-Faktor {zahl(pf, 1)}" if pf is not None else ""
    return f"Backtest {h.get('zeitraum', '')}: {h['trades']} Trades, {prozent(h['trefferquote'])} Treffer{pf_txt}".replace("  ", " ")


def ki_kurz(a: dict | None) -> str:
    if not a:
        return ""
    risiko = str(a.get("risiko", "")).replace("_", " ")
    return f"KI-Recherche: {KI_URTEIL.get(a.get('urteil'), a.get('urteil'))}, Risiko {risiko} – {a.get('begruendung', '')}"


def _umsetzung(s: Signal) -> str:
    p = s.position
    if p.produkt == "Aktie direkt":
        return f"Aktie {s.name} direkt kaufen, Stop-Loss-Order bei {eur(p.stop, symbol=s.waehrung)} setzen."
    art = "Long" if s.aktion == "LONG" else "Short"
    vergleich = "höchstens" if s.aktion == "LONG" else "mindestens"
    # Zertifikatswert ∝ Abstand Kurs–KO: am Stop hat das Zertifikat Hebel × Stop-Abstand verloren
    zert_stop = p.hebel * p.stop_abstand
    return (
        f"In Trade Republic „{s.name}“ suchen → Derivate → Knock-out → {art}. "
        f"Produkt mit KO-Schwelle von {vergleich} {eur(p.ko_schwelle, symbol=s.waehrung)} wählen "
        f"(Hebel ca. {zahl(p.hebel, 1)}). Für {eur(p.einsatz_eur, 0)} kaufen. "
        f"Stop-Loss: verkaufen, wenn {s.name} {'unter' if s.aktion == 'LONG' else 'über'} "
        f"{eur(p.stop, symbol=s.waehrung)} {'fällt' if s.aktion == 'LONG' else 'steigt'} – als Stop-Order auf das Zertifikat ca. "
        f"{zahl(zert_stop * 100, 0)} % unter deinem Kaufkurs. "
        f"Gewinnziel: {eur(p.ziel, symbol=s.waehrung)}. Spätestens nach {p.haltetage} Handelstagen schließen."
    )


def _namen(signale: list[Signal], cfg: dict | None) -> dict[str, str]:
    namen = {a["symbol"]: a["name"] for a in (cfg or {}).get("watchlist", [])}
    namen.update({s.symbol: s.name for s in signale})
    return namen


# ---------------------------------------------------------------- Markdown
def markdown(signale: list[Signal], markt_info: list[str], hinweise: list[str], zeit: datetime,
             termine: list | None = None, briefing: dict | None = None, cfg: dict | None = None) -> str:
    z = [f"# Börsen-Signale – {datum_text(zeit)}", ""]
    z += ["**Marktlage:** " + " · ".join(markt_info), ""]
    if briefing and briefing.get("text"):
        z += ["## Briefing", "", briefing["text"], ""]
        z += [f"- [{q['titel']}]({q['url']})" for q in briefing.get("quellen", [])]
        z.append("")
    trades = _trades(signale)
    if trades:
        z += ["## Empfehlungen", "",
              "| Aktie | Aktion | Hebel | KO-Schwelle | Stop (Aktie) | Ziel (Aktie) | Einsatz | Verlust bei Stop | Signalstärke | Risiko |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for s in trades:
            p = s.position
            z.append(
                f"| {s.name} | **{s.aktion}** | {zahl(p.hebel, 1)}x | {eur(p.ko_schwelle, symbol=s.waehrung)} | {eur(p.stop, symbol=s.waehrung)} | "
                f"{eur(p.ziel, symbol=s.waehrung)} | {eur(p.einsatz_eur, 0)} | {eur(p.verlust_bei_stop_eur)} | "
                f"{prozent(s.konfidenz)} | {s.risiko_score}/10 |"
            )
        z.append("")
        for s in trades:
            z += [f"### {s.aktion} {s.name} ({s.symbol}) – Kurs {eur(s.kurs, symbol=s.waehrung)}", ""]
            z += [f"- {g}" for g in s.gruende]
            z.append(f"- Risiko {risiko_text(s)}")
            z += [f"  - {f}" for f in (s.risiko_details or {}).get("faktoren", [])]
            if s.naechste_zahlen:
                z.append(f"- Nächste Quartalszahlen: {s.naechste_zahlen}")
            if historie_text(s):
                z.append(f"- {historie_text(s)}")
            if s.news.get("zusammenfassung"):
                z.append(f"- KI-Einschätzung der News: {s.news['zusammenfassung']}")
            if s.tiefenanalyse:
                z.append(f"- {ki_kurz(s.tiefenanalyse)}")
                z += [f"  - Risiko: {r}" for r in s.tiefenanalyse.get("hauptrisiken", [])]
                z += [f"  - Quelle: [{q['titel']}]({q['url']})" for q in s.tiefenanalyse.get("quellen", [])]
            z += [f"- ⚠️ {w}" for w in s.warnungen]
            z += ["", f"**Umsetzung:** {_umsetzung(s)}", ""]
    else:
        z += ["## Empfehlungen", "", "Heute kein Trade, der alle Filter besteht. Abwarten ist auch eine Position.", ""]

    kand = live_kandidaten(signale, cfg)
    if kand:
        z += ["## Live beobachtet", "",
              "Schwächere Signale: Einstieg nur, wenn der Kursverlauf im Tagesverlauf bestätigt (mit erhöhtem Volumen).", ""]
        z += [f"- {s.name}: {_richtung_wort(s.score)} (Score {zahl(s.score)})" for s in kand]
        z.append("")
    if termine:
        namen = _namen(signale, cfg)
        z += ["## Termine (7 Tage)", ""] + [f"- {t.kurz(namen)}" for t in termine] + [""]

    z += ["## Abwarten", "", "| Aktie | Score | Risiko | Grund |", "|---|---|---|---|"]
    for s in signale:
        if s in trades:
            continue
        grund = s.warnungen[0] if s.warnungen else "Signal zu schwach"
        z.append(f"| {s.name} | {s.score:+.2f} | {s.risiko_score or '–'}/10 | {grund} |")
    if hinweise:
        z += ["", "## Hinweise zum Lauf", ""] + [f"- {h}" for h in hinweise]
    z += ["", "---", f"*{HINWEIS}*", ""]
    return "\n".join(z)


# ---------------------------------------------------------------- HTML
CSS = """
body{font-family:-apple-system,system-ui,Segoe UI,Roboto,sans-serif;margin:0;background:#f5f6f8;color:#1c1e21}
main{max-width:860px;margin:0 auto;padding:16px}
h1{font-size:1.35rem;margin:.2em 0}h2{font-size:1.1rem;margin:1.4em 0 .5em}
.markt{color:#555;margin-bottom:8px}
.karte{background:#fff;border-radius:12px;padding:14px 16px;margin:10px 0;box-shadow:0 1px 3px rgba(0,0,0,.08)}
.kopf{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.badge{font-weight:700;padding:3px 10px;border-radius:999px;color:#fff;font-size:.85rem}
.LONG{background:#0a7d32}.SHORT{background:#b3261e}.ABWARTEN{background:#777}
.name{font-weight:600;font-size:1.05rem}.kurs{color:#555;margin-left:auto}
.werte{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin:12px 0}
.wert{background:#f5f6f8;border-radius:8px;padding:6px 8px}.wert b{display:block;font-size:1rem}
.wert span{font-size:.75rem;color:#666}
.r1,.r2,.r3{color:#0a7d32}.r4,.r5,.r6{color:#8a4b00}.r7,.r8,.r9,.r10{color:#b3261e}
ul{margin:.4em 0;padding-left:1.2em}li{margin:.15em 0}
.warn{color:#8a4b00}.umsetzung{background:#eef4ff;border-radius:8px;padding:8px 10px;font-size:.92rem}
.ki{background:#f3efff;border-radius:8px;padding:8px 10px;font-size:.92rem;margin:8px 0}
.briefing{white-space:pre-line}
table{border-collapse:collapse;width:100%;background:#fff;border-radius:12px;overflow:hidden}
td,th{padding:6px 10px;border-bottom:1px solid #eee;text-align:left;font-size:.9rem}
.hinweis{font-size:.8rem;color:#666;margin-top:24px}
small{color:#666}a{color:#1a5fb4}
"""


def _quellen_html(quellen: list[dict]) -> str:
    e = html.escape
    if not quellen:
        return ""
    return "<br><small>Quellen: " + " · ".join(
        f"<a href='{e(q['url'])}'>{e(q['titel'][:60])}</a>" for q in quellen) + "</small>"


def html_bericht(signale: list[Signal], markt_info: list[str], hinweise: list[str], zeit: datetime,
                 termine: list | None = None, briefing: dict | None = None, cfg: dict | None = None) -> str:
    e = html.escape
    teile = [f"<h1>Börsen-Signale</h1><div class='markt'>{e(datum_text(zeit))}<br>"
             f"Marktlage: {e(' · '.join(markt_info))}</div>"]
    if briefing and briefing.get("text"):
        teile.append("<h2>Briefing</h2><div class='karte'><div class='briefing'>" + e(briefing["text"]) + "</div>"
                     + _quellen_html(briefing.get("quellen", [])) + "</div>")
    trades = _trades(signale)
    teile.append("<h2>Empfehlungen</h2>")
    if not trades:
        teile.append("<div class='karte'>Heute kein Trade, der alle Filter besteht. "
                     "Abwarten ist auch eine Position.</div>")
    for s in trades:
        p = s.position
        werte = [
            ("Hebel", f"{zahl(p.hebel, 1)}x"), ("KO-Schwelle", eur(p.ko_schwelle, symbol=s.waehrung)),
            ("Stop (Aktie)", eur(p.stop, symbol=s.waehrung)), ("Ziel (Aktie)", eur(p.ziel, symbol=s.waehrung)),
            ("Einsatz", eur(p.einsatz_eur, 0)), ("Verlust bei Stop", eur(p.verlust_bei_stop_eur)),
            ("Gewinn bei Ziel", eur(p.gewinn_bei_ziel_eur)), ("Signalstärke", prozent(s.konfidenz)),
            ("Haltedauer", f"bis {p.haltetage} Tage"),
        ]
        ko_p = (s.risiko_details or {}).get("ko_wahrscheinlichkeit")
        risiko_html = (f"<p><b class='r{s.risiko_score}'>Risiko {s.risiko_score}/10 ({e(s.risiko)})</b>"
                       + (f" · Knock-out-Wahrscheinlichkeit ca. {prozent(ko_p)}" if ko_p is not None else "")
                       + "</p>")
        faktoren = (s.risiko_details or {}).get("faktoren", [])
        if faktoren:
            risiko_html += "<ul>" + "".join(f"<li><small>{e(f)}</small></li>" for f in faktoren) + "</ul>"
        extra = []
        if s.naechste_zahlen:
            extra.append(f"📅 Nächste Quartalszahlen: {s.naechste_zahlen}")
        if historie_text(s):
            extra.append(historie_text(s))
        extra_html = "".join(f"<li>{e(x)}</li>" for x in extra)
        news_html = ""
        if s.news.get("zusammenfassung"):
            news_html += f"<p><b>KI-Einschätzung der News:</b> {e(s.news['zusammenfassung'])}</p>"
        if s.news.get("schlagzeilen"):
            news_html += "<details><summary>Schlagzeilen</summary><ul>" + "".join(
                f"<li><a href='{e(n['link'])}'>{e(n['titel'])}</a> <small>({e(n['quelle'])}, vor {n['alter_h']:.0f} h)</small></li>"
                for n in s.news["schlagzeilen"]
            ) + "</ul></details>"
        ki_html = ""
        a = s.tiefenanalyse
        if a:
            risiken = "".join(f"<li>{e(r)}</li>" for r in a.get("hauptrisiken", []))
            ki_html = (f"<div class='ki'><b>KI-Recherche:</b> {e(KI_URTEIL.get(a.get('urteil'), str(a.get('urteil'))))}, "
                       f"Risiko {e(str(a.get('risiko', '')).replace('_', ' '))}<br>{e(a.get('begruendung', ''))}"
                       f"<br><small>Nächster Termin laut Recherche: {e(a.get('naechster_termin', ''))}</small>"
                       + (f"<ul>{risiken}</ul>" if risiken else "") + _quellen_html(a.get("quellen", [])) + "</div>")
        teile.append(
            f"<div class='karte'><div class='kopf'><span class='badge {s.aktion}'>{s.aktion}</span>"
            f"<span class='name'>{e(s.name)}</span><small>{e(s.symbol)}</small>"
            f"<span class='kurs'>{eur(s.kurs, symbol=s.waehrung)}</span></div>"
            "<div class='werte'>" + "".join(f"<div class='wert'><span>{k}</span><b>{e(v)}</b></div>" for k, v in werte)
            + "</div>" + risiko_html + "<ul>" + "".join(f"<li>{e(g)}</li>" for g in s.gruende) + extra_html
            + "".join(f"<li class='warn'>⚠️ {e(w)}</li>" for w in s.warnungen) + "</ul>"
            + ki_html + news_html + f"<div class='umsetzung'><b>Umsetzung:</b> {e(_umsetzung(s))}</div></div>"
        )
    kand = live_kandidaten(signale, cfg)
    if kand:
        teile.append("<h2>Live beobachtet</h2><div class='karte'>Schwächere Signale – Einstieg nur, wenn der "
                     "Kursverlauf im Tagesverlauf bestätigt (mit erhöhtem Volumen):<ul>"
                     + "".join(f"<li>{e(s.name)}: {_richtung_wort(s.score)} (Score {zahl(s.score)})</li>" for s in kand)
                     + "</ul></div>")
    if termine:
        teile.append("<h2>Termine (7 Tage)</h2><div class='karte'><ul>"
                     + "".join(f"<li>{e(t.kurz(_namen(signale, cfg)))}</li>" for t in termine) + "</ul></div>")
    teile.append("<h2>Abwarten</h2><table><tr><th>Aktie</th><th>Score</th><th>Risiko</th><th>Grund</th></tr>")
    for s in signale:
        if s in trades:
            continue
        grund = s.warnungen[0] if s.warnungen else "Signal zu schwach"
        teile.append(f"<tr><td>{e(s.name)}</td><td>{zahl(s.score)}</td>"
                     f"<td class='r{s.risiko_score}'>{s.risiko_score or '–'}/10</td><td>{e(grund)}</td></tr>")
    teile.append("</table>")
    if hinweise:
        teile.append("<h2>Hinweise zum Lauf</h2><ul>" + "".join(f"<li>{e(h)}</li>" for h in hinweise) + "</ul>")
    teile.append(f"<p class='hinweis'>{e(HINWEIS)}</p>")
    return (
        "<!DOCTYPE html><html lang='de'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Börsen-Signale {zeit:%d.%m.%Y}</title><style>{CSS}</style></head>"
        f"<body><main>{''.join(teile)}</main></body></html>"
    )


# ---------------------------------------------------------------- Telegram
def _kuerzen(text: str, n: int) -> str:
    """Kürzt auf höchstens n Zeichen, Zeilenumbrüche bleiben erhalten, Schnitt am Wortende."""
    text = "\n".join(" ".join(zeile.split()) for zeile in text.strip().splitlines() if zeile.strip())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + " …"


# Hinweise, die nur zum vorsichtigen Plan (kleiner Hebel, mehrere Tage) gehören
_PLAN_HINWEISE = ("Einsatz begrenzt", "Sehr kleiner Einsatz", "Hebel wegen", "Handelstag(en) schließen",
                  "Aktie direkt", "sicheren Hebel")


def _hebel_trade_zeilen(s: Signal, cfg: dict) -> list[str]:
    """Dein Stil im Tagesbericht: fester Einsatz, höchster passender Hebel, gekauft erst beim JETZT-Signal."""
    zp = zock_plan(s.aktion == "LONG", s.kurs, s.atr / s.kurs, cfg)
    h = f"{zp['hebel']:g}"
    z = [f"🎰 {eur(zp['einsatz'], 0)} · Knock-out ca. {h}x (KO ca. {zahl(zp['abstand'] * 100, 1)} % entfernt) · "
         f"Aktie schwankt ca. {zahl(zp['atr_anteil'] * 100, 1)} % am Tag",
         f"Signalstärke {prozent(s.konfidenz)} · nur heute halten"]
    if zp["wild"]:
        z.append(f"⚠️ Schwankt extrem – selbst {h}x ist eigentlich zu viel.")
    return z


def telegram_text(signale: list[Signal], markt_info: list[str], zeit: datetime, termine: list | None = None,
                  briefing: dict | None = None, cfg: dict | None = None, live: bool = False) -> str:
    z = [f"📊 Börsen-Signale {WT_KURZ[zeit.weekday()]} {zeit:%d.%m.%Y}", " · ".join(markt_info), ""]
    if briefing and briefing.get("text"):
        z += ["🧠 Briefing", _kuerzen(briefing["text"], 900), ""]
    sp = schwerpunkt(cfg or {}, zeit.date())
    if sp:
        schwelle = (cfg or {}).get("live", {}).get("kandidat_schwelle", 0.30)
        gesperrt = {s.symbol for s in blockiert(signale, cfg)}
        teile = []
        for s in sorted((s for s in signale if s.symbol in sp["symbole"]), key=lambda s: -abs(s.score)):
            if s.aktion in ("LONG", "SHORT") and s.position:
                wort = f"{s.aktion.title()}-Kandidat"
            elif s.kandidat and abs(s.score) >= schwelle:
                wort = f"eher {_richtung_wort(s.score)}"
            else:
                wort = "abwarten" if s.symbol in gesperrt else "offen"
            teile.append(f"{s.name} {wort}")
        if teile:
            z += [f"🤖 Schwerpunkt heute: {sp['name']}", " · ".join(teile),
                  "Bei diesen Werten kommt ein Kaufsignal schon, wenn der Kursverlauf ausbricht – nach oben Long, "
                  "nach unten Short.", ""]
    trades = _trades(signale)
    haupt = zock_haupt(cfg or {})
    if not trades:
        z += ["Heute kein Trade, der alle Filter besteht – abwarten.", ""]
    for s in trades:
        p = s.position
        kopf = "🟢 LONG-Kandidat" if s.aktion == "LONG" else "🔴 SHORT-Kandidat"
        if haupt and s.atr and s.kurs:
            z += [f"{kopf} {s.name}"] + _hebel_trade_zeilen(s, cfg)
        else:
            if p.ko_schwelle:
                produkt = f"Hebel {zahl(p.hebel, 1)}x · KO {'≤' if s.aktion == 'LONG' else '≥'} {eur(p.ko_schwelle, symbol=s.waehrung)}"
            else:
                produkt = "Aktie direkt (ohne Hebel)"
            z += [
                f"{kopf} {s.name}",
                f"{produkt} · Einsatz {eur(p.einsatz_eur, 0)}",
                f"Stop {eur(p.stop, symbol=s.waehrung)} · Ziel {eur(p.ziel, symbol=s.waehrung)} · bis {p.haltetage} Handelstage",
                f"Risiko {risiko_text(s)} · Signalstärke {prozent(s.konfidenz)}",
            ]
        if s.tiefenanalyse:
            a = s.tiefenanalyse
            zeichen = "✅" if a.get("urteil") == s.aktion else "⚠️"
            z.append(f"{zeichen} KI: {KI_URTEIL.get(a.get('urteil'), a.get('urteil'))} – {_kuerzen(a.get('begruendung', ''), 220)}")
        if s.naechste_zahlen:
            z.append(f"📅 Zahlen: {s.naechste_zahlen}")
        warnungen = s.warnungen
        if haupt:
            warnungen = [w.replace(" – Einsatz halbiert.", ".") for w in warnungen
                         if not any(k in w for k in _PLAN_HINWEISE)]
        z += [f"⚠️ {w}" for w in warnungen[:2]]
        z.append("")
    if trades:
        if live:
            z += ["⏱ Das sind Kandidaten – noch NICHT kaufen. Gekauft wird erst bei „🟢 JETZT LONG KAUFEN“ "
                  "bzw. „🔴 JETZT SHORT KAUFEN“, sobald der Kursverlauf das Signal bestätigt"
                  + (" – dann mit genauer KO-Schwelle, Stop-Loss und Ziel." if haupt else "."), ""]
        else:
            z += ["⏱ Einstieg frühestens 30 Minuten nach Börsenstart (vorher größte Schwankungen).", ""]

    kand = live_kandidaten(signale, cfg)
    if kand and live:
        z += ["👀 Live beobachtet: " + ", ".join(f"{s.name} ({_richtung_wort(s.score)})" for s in kand[:8]), ""]
    gestoppt = blockiert(signale, cfg)
    if gestoppt:
        z.append("⏸ Abwarten trotz Signal:")
        z += [f"• {s.name} ({_richtung_wort(s.score)}): {_kuerzen(s.warnungen[0], 140)}" for s in gestoppt[:6]]
        z.append("")
    if termine:
        z.append("📅 Termine (7 Tage):")
        namen = _namen(signale, cfg)
        z += [f"• {t.kurz(namen)}" for t in termine[:10]]
        z.append("")
    rest = len(signale) - len(trades)
    z += [f"⏸ Abwarten: {rest} {'Aktie' if rest == 1 else 'Aktien'} – Details im Bericht.",
          "⚠️ Keine Anlageberatung. Hebelprodukte = Totalverlustrisiko."]
    return "\n".join(z)


# ---------------------------------------------------------------- Speichern / Laden
def speichere(signale: list[Signal], markt_info: list[str], hinweise: list[str], zeit: datetime,
              termine: list | None = None, briefing: dict | None = None, cfg: dict | None = None) -> dict:
    aus = ordner("ausgabe")
    stamm = f"signale_{zeit:%Y-%m-%d}"
    pfade = {
        "html": aus / f"{stamm}.html",
        "md": aus / f"{stamm}.md",
        "json": aus / f"{stamm}.json",
    }
    pfade["html"].write_text(html_bericht(signale, markt_info, hinweise, zeit, termine, briefing, cfg), encoding="utf-8")
    pfade["md"].write_text(markdown(signale, markt_info, hinweise, zeit, termine, briefing, cfg), encoding="utf-8")
    daten = {"zeit": zeit.isoformat(), "markt": markt_info, "hinweise": hinweise,
             "briefing": briefing, "termine": [t.__dict__ for t in (termine or [])],
             "signale": [s.als_dict() for s in signale]}
    pfade["json"].write_text(json.dumps(daten, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    # Feste Dateinamen für Live-Modus/News-Wächter und zum schnellen Öffnen
    (aus / "aktuell.html").write_text(pfade["html"].read_text(encoding="utf-8"), encoding="utf-8")
    (aus / "aktuell.json").write_text(pfade["json"].read_text(encoding="utf-8"), encoding="utf-8")
    return pfade


def lade_aktuell() -> dict | None:
    """Letzter Tagesbericht als dict (zeit, markt, signale …) oder None."""
    try:
        return json.loads((ordner("ausgabe") / "aktuell.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
