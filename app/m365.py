"""Anmeldung am Mailserver von Microsoft 365 mit OAuth 2.0 statt Passwort.

Microsoft schaltet die Anmeldung mit Benutzername und Passwort fuer SMTP in
Exchange Online ab (standardmaessig ab Ende Dezember 2026, endgueltig zu einem
2027 angekuendigten Termin). SMTP selbst bleibt, nur die Anmeldung wechselt:
Die Anwendung holt sich mit einer in Entra ID registrierten Anwendung ein
Token (Client Credentials) und meldet sich damit per XOAUTH2 am Postfach an.

Bewusst ohne zusaetzliches Paket (msal): Es ist genau ein HTTPS-Aufruf, und
jede neue Abhaengigkeit muss in jedem Haus nachinstalliert werden.

Gilt nur, wenn mail.anmeldung = "oauth_m365" gesetzt ist. Fehlt die
Einstellung, bleibt alles beim Passwort — bestehende Installationen merken
von diesem Modul nichts."""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger(__name__)

PASSWORT = "passwort"
OAUTH = "oauth_m365"
ARTEN = (PASSWORT, OAUTH)

TOKEN_URL = "https://login.microsoftonline.com/{mandant}/oauth2/v2.0/token"
SCOPE = "https://outlook.office365.com/.default"
# Ein Token gilt rund eine Stunde. Fuenf Minuten vor Ablauf wird ein neues
# geholt, damit es nicht mitten in einem Durchlauf verfaellt.
PUFFER = 300

_GUID = re.compile(r"^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")
# Mandant: die Verzeichnis-ID (GUID) oder die Domain (contoso.onmicrosoft.com).
# Streng, weil der Wert in eine URL eingesetzt wird.
_DOMAIN = re.compile(r"^(?=.{4,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                     r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
_TOKENZEICHEN = re.compile(r"[A-Za-z0-9._~+/=-]+")
_POSTFACH = re.compile(r"^[^@\s,;<>()\"']+@[^@\s,;<>()\"']+\.[^@\s,;<>()\"']+$")

# Haeufige Fehlercodes von Entra ID, uebersetzt in das, was zu tun ist.
_HINWEISE = {
    "AADSTS7000215": "Das Geheimnis stimmt nicht. Den Wert des Geheimnisses eintragen, nicht seine ID.",
    "AADSTS7000222": "Das Geheimnis ist abgelaufen. In Entra ID ein neues anlegen und hier eintragen.",
    "AADSTS700016": "Diese Anwendungs-ID gibt es im Mandanten nicht. Anwendungs-ID und Mandant prüfen.",
    "AADSTS90002": "Den Mandanten gibt es nicht. Verzeichnis-ID (GUID) oder Domain prüfen.",
    "AADSTS900023": "Die Mandanten-Angabe ist ungültig. Verzeichnis-ID (GUID) oder Domain eintragen.",
    "AADSTS65001": "Die Administratorzustimmung fehlt. In Entra ID unter API-Berechtigungen erteilen.",
    "AADSTS53003": "Eine Richtlinie für bedingten Zugriff blockiert die Anmeldung.",
}


class AnmeldeFehler(Exception):
    """Kein Token zu bekommen. Die Meldung sagt, was zu tun ist."""


def art(m: dict) -> str:
    """Welche Anmeldung gilt? Ohne Eintrag das Passwort — so wie bisher."""
    return str((m or {}).get("anmeldung") or PASSWORT).strip().lower()


def ist_m365_host(host: str) -> bool:
    """Ist der SMTP-Server Microsoft 365 (weltweite Cloud)? SICHERHEITSPRUEFUNG,
    nicht nur fuer die Meldung: Nur an diese Server geht das Token (siehe
    einstellungen_pruefen). Ein anderer Server koennte es eine Stunde lang bei
    Microsoft benutzen. Nicht lockern. Bewusst ohne .outlook.cn (China, von
    21Vianet betrieben) und .office365.us (Government) — fuer die gilt das
    Token der weltweiten Cloud ohnehin nicht."""
    h = str(host or "").strip().lower().rstrip(".")
    return h.endswith((".office365.com", ".outlook.com"))


def postfach(m: dict) -> str:
    """Das Postfach, an dem angemeldet wird: der Benutzer, sonst der Absender."""
    return str(m.get("benutzer") or m.get("absender") or "").strip()


def einstellungen_pruefen(m: dict) -> list[str]:
    """Was an der OAuth-Einrichtung fehlt oder falsch ist. Leere Liste: in
    Ordnung. Geprueft wird nur, was sich ohne Netz pruefen laesst."""
    fehler = []
    mandant = str(m.get("oauth_mandant") or "").strip()
    if not mandant:
        fehler.append("Mandant (Verzeichnis-ID) fehlt")
    elif not (_GUID.match(mandant) or _DOMAIN.match(mandant)):
        fehler.append(f"Mandant „{mandant}“ ist weder eine Verzeichnis-ID (GUID) noch eine Domain")
    client = str(m.get("oauth_client_id") or "").strip()
    if not client:
        fehler.append("Anwendungs-ID (Client-ID) fehlt")
    elif not _GUID.match(client):
        fehler.append(f"Anwendungs-ID „{client}“ ist keine GUID")
    if not _geheimnis(m):
        fehler.append("Geheimnis (Client Secret) fehlt")
    p = postfach(m)
    if not p:
        fehler.append("Benutzer (Postfach) fehlt")
    elif not (_POSTFACH.match(p) and p.isascii()):
        fehler.append(f"Benutzer „{p}“ ist keine einzelne Postfachadresse")
    # Das Token gilt fuer outlook.office365.com. Ginge es an einen anderen
    # Server (etwa den alten Mailserver, der stehen blieb), koennte der es eine
    # Stunde lang bei Microsoft benutzen. Deshalb nur an Microsoft 365.
    host = str(m.get("smtp_host") or "").strip()
    if not ist_m365_host(host):
        fehler.append(f"SMTP-Server „{host}“ ist nicht Microsoft 365 — für OAuth "
                      "smtp.office365.com eintragen")
    # smtp.office365.com bietet nur STARTTLS auf Port 587, kein SSL auf 465.
    if str(m.get("verschluesselung") or "starttls").strip().lower() != "starttls":
        fehler.append("Verschlüsselung muss starttls sein (Microsoft 365: smtp.office365.com, Port 587)")
    return fehler


_cache: dict = {}
_sperre = threading.Lock()


def _geheimnis(m: dict) -> str:
    """Das Geheimnis ohne Leerzeichen und Zeilenumbruch am Rand — beim Kopieren
    aus dem Entra-Portal rutschen sie leicht mit, und Microsoft lehnt das
    Geheimnis dann als falsch ab (AADSTS7000215)."""
    return str(m.get("oauth_geheimnis") or "").strip()


def _schluessel(m: dict) -> tuple:
    geheim = hashlib.sha256(_geheimnis(m).encode()).hexdigest()
    return (str(m.get("oauth_mandant") or "").strip().lower(),
            str(m.get("oauth_client_id") or "").strip().lower(), geheim)


def vergessen() -> None:
    """Gemerkte Tokens verwerfen — nach einer abgelehnten Anmeldung, damit der
    naechste Versuch ein frisches holt."""
    with _sperre:
        _cache.clear()


def _abrufen(url: str, daten: bytes, sekunden: float) -> dict:
    anfrage = urllib.request.Request(url, data=daten, method="POST", headers={
        "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "OPERA-XRechnung"})
    with urllib.request.urlopen(anfrage, timeout=sekunden,
                                context=ssl.create_default_context()) as antwort:
        return json.loads(antwort.read().decode("utf-8"))


def _fehler_text(roh: bytes) -> str:
    text = roh.decode("utf-8", errors="replace")
    try:
        daten = json.loads(text, strict=False)
        beschreibung = str(daten.get("error_description") or daten.get("error") or "").strip()
    except (ValueError, AttributeError):
        # Kein JSON (etwa eine Fehlerseite eines Proxys): den Text nehmen, aber
        # kurz — und die bekannten Codes trotzdem erklaeren.
        beschreibung = " ".join(text.split())[:200]
    erste = beschreibung.splitlines()[0] if beschreibung else ""
    # Trace-ID, Correlation-ID und Zeitstempel haengt Microsoft an — fuer den
    # Support, nicht fuer die Meldung an der Oberflaeche. Sie stehen im Log.
    if " Trace ID:" in erste:
        log.info("Microsoft 365: %s", erste)
        erste = erste.split(" Trace ID:", 1)[0].strip()
    # Den Code exakt zuordnen: "AADSTS90002" steckt auch in "AADSTS900023".
    code = re.search(r"\bAADSTS\d+\b", beschreibung)
    hinweis = _HINWEISE.get(code.group(0)) if code else None
    if hinweis:
        return f"{erste} — {hinweis}"
    return erste or "ohne Begründung"


def token(m: dict, *, jetzt=time.time, abrufen=None, sekunden: float = 20) -> str:
    """Ein gueltiges Zugriffstoken fuer SMTP. Wirft AnmeldeFehler."""
    fehler = einstellungen_pruefen(m)
    if fehler:
        raise AnmeldeFehler("Microsoft 365 (OAuth) ist nicht vollständig eingerichtet: "
                            + "; ".join(fehler))
    schluessel = _schluessel(m)
    with _sperre:
        gemerkt = _cache.get(schluessel)
        if gemerkt and gemerkt[1] - PUFFER > jetzt():
            return gemerkt[0]
    mandant = str(m["oauth_mandant"]).strip()
    url = TOKEN_URL.format(mandant=urllib.parse.quote(mandant, safe=""))
    daten = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": str(m["oauth_client_id"]).strip(),
        "client_secret": _geheimnis(m),
        "scope": SCOPE}).encode()
    try:
        antwort = (abrufen or _abrufen)(url, daten, sekunden)
    except urllib.error.HTTPError as e:
        try:
            roh = e.read()
        except Exception:
            roh = b""
        raise AnmeldeFehler(f"Microsoft 365 hat kein Token ausgestellt (HTTP {e.code}): "
                            f"{_fehler_text(roh)}") from e
    except http.client.HTTPException as e:
        # Abgebrochene Antwort, kaputte Statuszeile: Microsoft war erreichbar,
        # aber die Antwort kam kaputt an. Kein OSError — ohne diesen Zweig
        # liefe der Fehler am MailFehler vorbei.
        raise AnmeldeFehler(f"Die Antwort von login.microsoftonline.com kam unvollständig an "
                            f"({type(e).__name__}). Steht ein Proxy dazwischen?") from e
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        grund = getattr(e, "reason", None) or e
        raise AnmeldeFehler(f"login.microsoftonline.com ist nicht erreichbar ({grund}). "
                            "Die Anwendung braucht ausgehend HTTPS (Port 443) dorthin.") from e
    except ValueError as e:
        raise AnmeldeFehler(f"Die Antwort von Microsoft war nicht lesbar: {e}") from e
    if not isinstance(antwort, dict):
        raise AnmeldeFehler("Die Antwort von Microsoft war nicht lesbar: kein JSON-Objekt "
                            f"({type(antwort).__name__}). Steht ein Proxy dazwischen?")
    wert = antwort.get("access_token") or ""
    # Nur Zeichen, die in einem Token vorkommen (JWT: Base64url und Punkte).
    # Steuerzeichen wie \x01 sind die Trenner im XOAUTH2-Text.
    if not isinstance(wert, str) or (wert and not _TOKENZEICHEN.fullmatch(wert)):
        raise AnmeldeFehler("Die Antwort von Microsoft enthielt kein brauchbares Token. "
                            "Steht ein Proxy dazwischen?")
    if not wert:
        raise AnmeldeFehler("Microsoft 365 hat geantwortet, aber kein Token geliefert: "
                            f"{_fehler_text(json.dumps(antwort).encode())}")
    try:
        dauer = int(antwort.get("expires_in") or 3599)
    except (TypeError, ValueError, OverflowError):
        dauer = 3599
    # Unsinnige Laufzeiten begrenzen: hoechstens ein Tag. Gilt das Token
    # kuerzer als der Puffer, wird es fuer diese Mail benutzt, aber nicht
    # gemerkt — es waere beim naechsten Mal ohnehin zu alt.
    dauer = min(dauer, 86400)
    if dauer > PUFFER:
        with _sperre:
            _cache[schluessel] = (wert, jetzt() + dauer)
    return wert


def xoauth2(postfach_adresse: str, zugriffstoken: str):
    """Antwortfunktion fuer smtplib.SMTP.auth("XOAUTH2", ...).

    smtplib ruft sie zuerst ohne Argument auf (erste Antwort) und, falls der
    Server mit 334 und einer Fehlerbeschreibung antwortet, noch einmal mit der
    Herausforderung. Darauf gehoert eine LEERE Zeile, sonst wartet der Server
    weiter — dann kommt 535 und smtplib wirft SMTPAuthenticationError."""
    text = f"user={postfach_adresse}\x01auth=Bearer {zugriffstoken}\x01\x01"

    def antwort(herausforderung=None):
        return "" if herausforderung is not None else text
    return antwort
