"""Mailversand. Der BCC aus der Konfiguration wird IMMER gesetzt — er ist die
Mitschrift des Hauses und kann in der Oberflaeche nicht uebergangen werden.

Rechnungen, die ueber das Debitorenkonto ausgecheckt wurden (City Ledger),
bekommen zusaetzlich eine zweite Blindkopie. Der Grund ist fachlich: Diese
Rechnungen sind nicht bezahlt, sondern stehen beim Debitor offen — sie gehen
die Debitorenbuchhaltung an, nicht nur die allgemeine."""
from __future__ import annotations
import copy
import email.errors
import io
import logging
import re
import smtplib
import socket
import ssl
from email.generator import BytesGenerator
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path

from . import m365, pfade

log = logging.getLogger(__name__)


class MailFehler(Exception):
    pass


class KundeAbgelehnt(MailFehler):
    """Der Kunde wurde abgelehnt, die Blindkopie im Haus aber angenommen. Fuer
    den Kunden ist nichts hinausgegangen — die Blindkopie mit Nummer und
    Inhalt aber schon. Wer nach einem Fehler etwas zurueckgibt (eine Nummer),
    darf das hier nicht."""


class Versandergebnis(str):
    """Die Message-ID — und welche Blindkopien der Mailserver abgelehnt hat.

    Ein str, damit jeder Aufrufer, der nur die Kennung braucht, unveraendert
    weiterarbeitet. Bis zum 12.10.2026 stand eine abgelehnte Blindkopie nur
    im technischen Log des Dienstes: Der Kunde bekam die Rechnung, die Kopie
    im Haus blieb aus, und in der Oberflaeche sah alles nach Erfolg aus."""
    bcc_abgelehnt: dict

    def __new__(cls, kennung: str, bcc_abgelehnt: dict | None = None):
        obj = super().__new__(cls, kennung)
        obj.bcc_abgelehnt = dict(bcc_abgelehnt or {})
        return obj


def ablehnung_text(abgelehnt: dict) -> str:
    """'kopie@haus.example (550 Relay denied)' — fuer Protokoll und Meldung."""
    teile = []
    for adresse, antwort in abgelehnt.items():
        try:
            code, text = antwort
        except (TypeError, ValueError):
            code, text = "", antwort
        if isinstance(text, bytes):
            text = text.decode(errors="replace")
        teile.append(f"{adresse} ({code} {text})".replace("( ", "(").strip())
    return ", ".join(teile)


# Genau EINE Adresse, ohne Anzeigenamen, ohne Trenner. Streng mit Absicht:
# Die Adresse kommt aus OPERA-Freitext oder von Hand. "a@kunde.de; b@fremd.de"
# passierte die Positivliste ueber endswith("@kunde.de"), und je nach
# Python-Version ging die Mail an die ERSTE, nicht freigegebene Adresse.
# Wie 1.6.0. Was im geschriebenen Kopf anders stuende als im SMTP-Umschlag
# (etwa eine halb geschlossene eckige Klammer), faengt senden() danach ab
# (_kopf_gleich_umschlag); adresse_verwendbar() fasst alles zusammen.
_EINE_ADRESSE = re.compile(r"^[^@\s,;<>()\"']+@[^@\s,;<>()\"']+\.[^@\s,;<>()\"']+$")


def adresse_gueltig(adresse: str) -> bool:
    return bool(_EINE_ADRESSE.match((adresse or "").strip()))


def empfaenger_erlaubt(cfg: dict, adresse: str) -> bool:
    """Sicherheitsnetz gegen den gefaehrlichsten Fehlgriff der Anwendung:
    eine Testmail an einen echten Gast. Solange 'erlaubte_empfaenger' gefuellt
    ist, geht nichts an eine andere Adresse — geprueft im Code, nicht per
    Absprache. Eintraege sind entweder ganze Adressen oder '@domain'.

    Was keine einzelne gueltige Adresse ist, ist nie erlaubt — auch nicht bei
    leerer Liste."""
    ziel = (adresse or "").strip().lower()
    if not adresse_gueltig(ziel):
        return False
    liste = [e.strip().lower() for e in (cfg["mail"].get("erlaubte_empfaenger") or []) if e.strip()]
    if not liste:
        return True
    return any(ziel == e or (e.startswith("@") and ziel.endswith(e)) for e in liste)


def host_pruefen(cfg: dict, sekunden: float = 3.0) -> str:
    """Ist der eingetragene Mailserver plausibel? Leerer String heisst:
    nichts zu beanstanden.

    Geprueft wird der Name UND der Port. Die Namensaufloesung allein reicht
    nicht — der Fall, der das ausgeloest hat, loeste sauber auf: Der Name zeigte
    auf einen Webserver, und auf Port 25 antwortete dort nichts. Eine Anwendung,
    die nur nachschlaegt, haette 'in Ordnung' gemeldet und beim ersten echten
    Versand versagt.

    Angemeldet wird sich nicht und gesendet erst recht nicht; es wird nur
    geschaut, ob jemand zuhoert. Das ist der Unterschied zum Knopf 'Testmail
    senden' — den drueckt man erst, wenn man schon vertraut."""
    m = cfg.get("mail") or {}
    host = (m.get("smtp_host") or "").strip()
    if not host:
        return "Es ist kein Mailserver eingetragen."
    port = int(m.get("smtp_port") or 25)
    try:
        socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        return (f"Der Mailserver '{host}' lässt sich nicht auflösen ({e.strerror or e}). "
                "Solange das so ist, scheitert jeder Versand — Schreibweise pruefen.")
    except OSError as e:
        return f"Der Mailserver '{host}' liess sich nicht prüfen: {e}"
    try:
        with socket.create_connection((host, port), sekunden):
            # Bewusst NICHT weiter: Ob dort wirklich SMTP spricht, zeigte erst
            # die Begruessungszeile ("220 ..."). Das waere machbar, aber die
            # Grenze ist hier richtig gezogen — wer wissen will, ob der Versand
            # funktioniert, hat den Knopf "Testmail senden". Bisher ist noch
            # niemand darueber gestolpert; wenn doch, steht hier die Stelle.
            return ""
    except OSError as e:
        return (f"'{host}' gibt es, aber auf Port {port} antwortet kein Mailserver "
                f"({getattr(e, 'strerror', None) or e}). Entweder ist der Name der eines "
                "Webservers, oder der Port stimmt nicht — 25, 465 oder 587 sind ueblich.")


_ISO_DATUM = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def datum_deutsch(wert):
    """2026-11-09 -> 09.11.2026, auch mitten im Text (" zur Rechnung 1234 vom
    2026-10-29"). OPERA und das XML fuehren das Datum nach ISO; in Betreff und
    Text der Mail liest der Kunde es deutsch. Alles andere bleibt unveraendert."""
    if not isinstance(wert, str):
        return wert
    return _ISO_DATUM.sub(r"\3.\2.\1", wert)


def _text(vorlage: str, werte: dict) -> str:
    """Vorlage fuellen. Scheitert das — unbekannter Platzhalter, eine
    Formatangabe wie {bill_no:05}, eine einzelne geschweifte Klammer —, bleibt
    der Text, wie er ist. Vorher fing das nur KeyError und IndexError; ein
    ValueError liess JEDEN Versand scheitern."""
    try:
        return vorlage.format(**werte)
    except (KeyError, IndexError, ValueError, AttributeError, TypeError):
        log.warning("Mailvorlage nicht fuellbar, bleibt unverändert: %r", vorlage[:80])
        return vorlage


def anhang_pdf(cfg: dict, bill_no: int) -> Path | None:
    """Sucht die PDF-Rechnung im konfigurierten Ordner. Optional."""
    m = cfg["mail"]
    ordner = (m.get("pdf_ordner") or "").strip()
    if not ordner:
        return None
    # Relativ zur INSTALLATION, nicht zum Arbeitsverzeichnis — das ist im
    # Freigabebetrieb die jeweilige Freigabe.
    pfad = pfade.im_bestand(ordner) / _text(m.get("pdf_muster") or "{bill_no}.pdf", {"bill_no": bill_no})
    return pfad if pfad.exists() else None


def blindkopien(cfg: dict, city_ledger: bool) -> list[str]:
    """Welche Blindkopien gehen mit? Die allgemeine immer, die zusaetzliche
    nur bei Rechnungen, die ueber das Debitorenkonto ausgecheckt wurden.
    Doppelte Eintraege werden zusammengefasst — sonst bekaeme dieselbe
    Adresse die Mail zweimal, wenn beide Felder gleich belegt sind."""
    m = cfg["mail"]
    # str(): Von Hand kann auch true oder 1 eingetragen sein — dann eine
    # ungueltige Adresse (die Pruefungen melden sie), kein Absturz.
    liste = [str(m.get("bcc") or "").strip()]
    if city_ledger:
        liste.append(str(m.get("bcc_city_ledger") or "").strip())
    aus: list[str] = []
    for adresse in liste:
        if adresse and adresse.lower() not in [a.lower() for a in aus]:
            aus.append(adresse)
    return aus


# Vorgaben, falls die Konfiguration einer aelteren Anlage die beiden Felder
# noch nicht kennt. Gleichlautend mit config/app.example.json.
GUTSCHRIFT_BETREFF = "Gutschrift {bill_no} vom {issuedate} - elektronische Rechnung (XRechnung)"
GUTSCHRIFT_TEXT = ("Guten Tag,\n\nanbei erhalten Sie die Gutschrift {bill_no} vom {issuedate}{bezug} "
                   "als elektronische Rechnung im Format XRechnung (XML-Datei).\n\n"
                   "Es handelt sich um dieselbe Gutschrift unter derselben Nummer, lediglich in dem "
                   "gesetzlich vorgeschriebenen strukturierten Format - keine zusaetzliche Gutschrift."
                   "\n\nMit freundlichen Gruessen\n{absender_name}")

# Stornorechnung (app/storno.py): eigene Nummer {bill_no}-S, hebt die
# Rechnung {bill_no} auf. Feste Texte — sie sagen, was der Kunde tun soll.
STORNO_BETREFF = ("Stornorechnung {bill_no}-S zu Rechnung {bill_no} vom {issuedate} - "
                  "elektronische Rechnung (XRechnung)")
STORNO_TEXT = ("Guten Tag,\n\nanbei erhalten Sie die Stornorechnung {bill_no}-S als elektronische "
               "Rechnung im Format XRechnung (XML-Datei). Sie hebt unsere Rechnung {bill_no} vom "
               "{issuedate} vollständig auf; die Rechnung {bill_no} ist damit gegenstandslos.\n\n"
               "Falls eine berichtigte Rechnung nötig ist, erhalten Sie sie gesondert unter einer "
               "eigenen Nummer.\n\nMit freundlichen Gruessen\n{absender_name}")


def absender_kopf(m: dict, *, utf8: bool = False) -> str:
    """Der From-Kopf, genau wie ihn senden() setzt — wirft MailFehler, wenn
    mit diesem Absender kein Versand moeglich ist. Die Konfigurationsseite
    fragt dieselbe Funktion, damit Hinweis und Versand nie auseinanderlaufen.

    utf8=True: so geschrieben, wie smtplib es fuer Empfaenger mit Zeichen
    ausser ASCII tut (SMTPUTF8) — dort wird der Name nicht kodiert."""
    adresse = m.get("absender")
    name = m.get("absender_name") or ""
    ort = " (Konfiguration → Mailversand)"
    if adresse is None:
        raise MailFehler(f"Absender ist nicht eingetragen{ort}.")
    if not isinstance(adresse, str):
        raise MailFehler(f"Absender {adresse!r} ist keine Adresse{ort}.")
    if not isinstance(name, str):
        raise MailFehler(f"Absendername {name!r} ist kein Text{ort}.")
    # Leerraum am Rand gehoert nicht zur Adresse; senden() schickt den
    # Absender ebenso ohne ihn in MAIL FROM. Bleibt nichts uebrig, gilt er als
    # leer: versendet mit MAIL FROM:<>, die Konfigurationsseite warnt.
    adresse = adresse.strip()
    if _roh_steuerzeichen(adresse):
        raise MailFehler(f"Absender {adresse!r} enthält einen Zeilenumbruch oder ein "
                         f"Steuerzeichen{ort}.")
    if _adresse_kodiert(adresse):
        raise MailFehler(f"Absender {adresse!r} enthält ein kodiertes Textstück (beginnt mit =?…?q? oder =?…?b?) — das ist "
                         f"keine Mailadresse{ort}.")
    if not adresse.isascii():
        # formataddr scheitert daran ohnehin (schon immer) — nur mit klarer Meldung.
        raise MailFehler(f"Absender {adresse!r} enthält Zeichen außer ASCII (etwa Umlaute oder "
                         f"ein geschütztes Leerzeichen) — eine Mailadresse muss ASCII sein{ort}.")
    try:
        kopf = formataddr((name, adresse))
        probe = EmailMessage()
        probe["From"] = kopf
        if adresse.strip() and ("," in adresse or ";" in adresse):
            raise MailFehler(f"Absender {adresse!r} ist keine einzelne Adresse — nur eine "
                             f"eintragen{ort}.")
        if adresse and not _umschlag(adresse).strip():
            # Etwa "<>": quoteaddr liest daraus gar nichts. Ein reiner lokaler
            # Teil ohne Domain ("rechnung" hinter einem Relay, das die Domain
            # ergaenzt) ging in 1.6.0 und geht weiter.
            raise MailFehler(f"Absender {adresse!r} enthält keine Mailadresse — nur die reine "
                             f"Adresse eintragen (ohne Namen, spitze Klammern oder Kommentar){ort}.")
        if adresse and not umschlag_wie_eingetragen(adresse):
            raise MailFehler(f"Absender {adresse!r} würde als {_umschlag(adresse)!r} gelesen — nur "
                             f"die reine Adresse eintragen (ohne Namen, spitze Klammern, Kommentar "
                             f"oder Doppelpunkt){ort}.")
        if adresse and any(z in adresse for z in "()<>"):
            raise MailFehler(f"Absender {adresse!r} enthält keine Mailadresse — nur die reine "
                             f"Adresse eintragen (ohne Namen, spitze Klammern oder Kommentar){ort}.")
        if adresse.strip() and not _kopf_gleich_umschlag("From", kopf, adresse, utf8=utf8):
            raise MailFehler(f"Absender {adresse!r} stünde im Mailkopf anders als im SMTP-Umschlag "
                             f"(etwa eine halbe eckige Klammer) — keine verwendbare Mailadresse{ort}.")
        if _roh_steuerzeichen(str(probe["From"])):
            # Ein kodiertes Textstueck im Namen, das zu einem Zeilenumbruch
            # dekodiert wird (siehe _dekodierter_kopf_fehler).
            raise ValueError("Steuerzeichen nach dem Dekodieren")
        # Gemessen am Kopf, WIE ER GESCHRIEBEN WIRD — genau wie
        # smtplib.send_message: BytesGenerator, CRLF, bei SMTPUTF8 utf8=True.
        # Die Mailbibliothek dekodiert den Namen und kodiert beim Schreiben
        # nur Woerter mit Umlaut neu (mit utf8=True gar nicht) — ein
        # Steuerzeichen stuende dann roh im Kopf. Was sauber kodiert
        # hinausgeht, bleibt erlaubt.
        puffer = io.BytesIO()
        BytesGenerator(puffer, policy=probe.policy.clone(utf8=True) if utf8 else None).flatten(
            probe, linesep="\r\n")
        geschrieben = puffer.getvalue().split(b"\r\n\r\n", 1)[0].decode("utf-8", "replace")
    except MailFehler:
        raise
    except UnicodeError as e:
        raise MailFehler(f"Absendername {name!r} enthält ungültige Zeichen{ort}.") from e
    except ValueError as e:
        raise MailFehler(f"Absendername {name!r} enthält einen Zeilenumbruch oder ein "
                         f"Steuerzeichen{ort}.") from e
    except Exception as e:  # noqa: BLE001 — Python bis 3.13 wirft hier auch AttributeError
        log.warning("Absenderkopf nicht zu bilden: %s: %s", type(e).__name__, e)
        raise MailFehler(f"Absender {adresse!r} oder Absendername {name!r} ergibt keinen "
                         f"verwendbaren Mailkopf{ort}.") from e
    # Nur echte Faltungen (CRLF + Leerraum) sind erlaubt, jedes andere CR/LF
    # ist ein rohes Steuerzeichen.
    geschrieben = geschrieben.replace("\r\n ", " ").replace("\r\n\t", "\t")
    if _roh_steuerzeichen(geschrieben) or (utf8 and any(
            z in "\x85\u2028\u2029" or 0x80 <= ord(z) <= 0x9f for z in geschrieben)):
        raise MailFehler(f"Absendername {name!r} enthält ein Steuerzeichen, das roh in den "
                         f"Mailkopf käme{ort}.")
    return kopf


_HEADER_WRITE_ERROR = getattr(email.errors, "HeaderWriteError", ())
EINGESCHLEUST = "(eingeschleust)"   # Rueckgabe: ein Wert ergaebe eine zusaetzliche Kopfzeile
UNVOLLSTAENDIG = "(unvollstaendig)"  # Rueckgabe: nicht jeder Teil liess sich pruefen


def _dekodierter_kopf_fehler(nachricht: EmailMessage) -> str:
    """Name des ersten Kopfs (der Mail oder eines Teils), dessen Wert NACH dem
    Dekodieren ein ASCII-Steuerzeichen enthaelt, sonst "".

    Die eigentliche Sperre gegen eingeschleuste Kopfzeilen: Die Mailbibliothek
    dekodiert kodierte Textstuecke (=?utf-8?q?...=0D=0A...?=) schon beim
    Setzen. Ein so entstandener Zeilenumbruch steht dann im Wert — und je
    nach Python-Version roh in der geschriebenen Mail. Hier wird er gefunden,
    egal wie er spaeter geschrieben wuerde."""
    teile = [nachricht] + (list(nachricht.iter_parts()) if nachricht.is_multipart() else [])
    for teil in teile:
        for name, wert in teil.items():
            # str() verschluckt bei Adressen einen dekodierten Zeilenumbruch in
            # der Domain — die Bibliothek vermerkt ihn aber als Defekt.
            defekte = getattr(wert, "defects", ()) or ()
            if _roh_steuerzeichen(str(wert)) or any(
                    isinstance(d, email.errors.NonPrintableDefect) for d in defekte):
                return name
    return ""


# Ein kodiertes Textstueck (RFC 2047). In einer Mailadresse hat es nichts zu
# suchen — die Bibliothek dekodiert es aber, auch in der Domain.
# Schon der ANFANG genuegt: Die Bibliothek dekodiert auch ohne schliessendes
# ?= (Sonderfall "?q?=XX" bis zum Ende des Kopfs), und Leerraum im Zeichensatz
# zaehlt mit. Eine echte, aber exotische Adresse wie "a=?x?q?@b.de" wird damit
# abgelehnt — bewusst die sichere Seite.
_KODIERT = re.compile(r"=\?[^?]*\?[bBqQ]\?")


def _adresse_kodiert(adresse: str) -> bool:
    return bool(_KODIERT.search(adresse or ""))


def _geschriebener_kopf_fehler(nachricht: EmailMessage, *, utf8: bool) -> str:
    """Beschreibung des ersten Kopfs (der Mail oder eines Teils), der
    geschrieben ein rohes Steuerzeichen enthielte oder eine Kopfzeile mehr
    ergaebe, als gesetzt wurde (eingeschleuster Zeilenumbruch), sonst "".
    Geschrieben wie smtplib.send_message: ohne Bcc, BytesGenerator, CRLF, bei
    SMTPUTF8 utf8=True — dann zaehlen auch Unicode-Steuerzeichen und
    -Zeilentrenner, weil nichts mehr kodiert wird. Wirft MailFehler, wenn
    sich die Mail gar nicht schreiben laesst."""
    kopie = copy.copy(nachricht)
    del kopie["Bcc"]
    del kopie["Resent-Bcc"]
    puffer = io.BytesIO()
    try:
        BytesGenerator(puffer, policy=kopie.policy.clone(utf8=True) if utf8 else None).flatten(
            kopie, linesep="\r\n")
    except _HEADER_WRITE_ERROR:
        # Neuere Python-Versionen (ab 3.12.5/3.11.10) erkennen den
        # eingeschleusten Zeilenumbruch schon beim Schreiben.
        return EINGESCHLEUST
    except (UnicodeError, ValueError, email.errors.MessageError) as e:
        hinweis = (" Der Rechnername enthält Umlaute (er steht in der Message-ID)."
                   if not str(kopie.get("Message-ID", "")).isascii() else "")
        raise MailFehler(f"Die Mail ließ sich nicht schreiben ({e}).{hinweis}") from e
    geschrieben = puffer.getvalue().decode("utf-8", "replace")
    # Kopf der Mail und die Koepfe aller Teile (Text, Anhaenge) — jeweils der
    # Block vor der ersten Leerzeile nach einer Grenze.
    # Nur die oberste Ebene: senden() baut keine verschachtelten Teile.
    teile = [kopie] + (list(kopie.iter_parts()) if kopie.is_multipart() else [])
    bloecke = [geschrieben.split("\r\n\r\n", 1)[0]]
    grenze = kopie.get_boundary()
    if grenze:
        for stueck in geschrieben.split("--" + grenze)[1:]:
            stueck = stueck.lstrip("\r\n")
            if stueck.startswith("--"):
                break
            bloecke.append(stueck.split("\r\n\r\n", 1)[0])
    if len(bloecke) != len(teile):
        # Nicht jeder Teil wiederzufinden — dann lieber nicht senden.
        return UNVOLLSTAENDIG
    for teil, block in zip(teile, bloecke):
        zeilen = block.split("\r\n")
        # Jede Zeile, die nicht mit Leerraum beginnt, ist eine neue Kopfzeile.
        # Ihre Namen muessen genau die gesetzten sein, in derselben Reihenfolge
        # — nur zaehlen genuegte nicht: Eine eingeschleuste Leerzeile beendet
        # den Kopf frueher, und eingeschleuste Zeilen fuellen die Luecke auf.
        neue = [z.split(":", 1)[0].strip().lower() for z in zeilen if z and z[0] not in " \t"]
        if neue != [k.lower() for k in teil.keys()]:
            return EINGESCHLEUST
        name = "Fortsetzungszeile"
        for zeile in zeilen:
            if zeile and zeile[0] not in " \t":
                name = zeile.split(":", 1)[0].strip()
            if _roh_steuerzeichen(zeile) or (utf8 and any(
                    z in "\x85\u2028\u2029" or 0x80 <= ord(z) <= 0x9f for z in zeile)):
                return name
    return ""


def _roh_steuerzeichen(text: str) -> bool:
    """ASCII-Steuerzeichen ausser Tabulator (\x00-\x1f, \x7f) — roh in einem
    Mailkopf oder in MAIL FROM/RCPT TO zerbrechen sie die Mail oder werden
    vom Server abgelehnt. Bewusst nur diese: Alles andere ging in 1.6.0
    sauber kodiert hinaus und soll weiter gehen."""
    return any((ord(z) < 32 and z != "\t") or ord(z) == 127 for z in text)


def _umschlag(adresse: str) -> str:
    """Die Adresse, wie smtplib sie in MAIL FROM/RCPT TO schreibt."""
    q = smtplib.quoteaddr(adresse)
    return q[1:-1] if q.startswith("<") and q.endswith(">") else q


def umschlag_wie_eingetragen(adresse: str) -> bool:
    """Geht die Mail an genau die eingetragene Adresse? smtplib liest sie fuer
    MAIL FROM/RCPT TO neu — "fremd:kunde@firma.de" (Gruppenschreibweise)
    wuerde an kunde@firma.de gehen, an der Liste erlaubter Empfaenger vorbei."""
    return _umschlag(adresse) == str(adresse).strip()


def _geschriebene_adresse(kopfname: str, wert: str, *, utf8: bool) -> str:
    """Die Adresse, wie sie im geschriebenen Kopf steht (wie smtplib schreibt:
    BytesGenerator, CRLF, bei SMTPUTF8 utf8=True). Beim From ohne den Namen.
    Ein in Anfuehrungszeichen gesetzter lokaler Teil ("a..b"@x) gilt als
    dieselbe Adresse."""
    probe = EmailMessage()
    probe[kopfname] = wert
    puffer = io.BytesIO()
    BytesGenerator(puffer, policy=probe.policy.clone(utf8=True) if utf8 else None).flatten(
        probe, linesep="\r\n")
    kopf = puffer.getvalue().split(b"\r\n\r\n", 1)[0].decode("utf-8", "replace")
    return _adresse_aus_kopfzeile(kopfname, kopf)


def _adresse_aus_kopfzeile(kopfname: str, kopf: str) -> str:
    """Aus einer geschriebenen Kopfzeile ("To: ..." samt Faltungen) die
    Adresse, wie sie dort steht — beim From ohne Namen, ein in
    Anfuehrungszeichen gesetzter lokaler Teil entpackt."""
    kopf = kopf.replace("\r\n ", " ").replace("\r\n\t", "\t")
    text = kopf.split(":", 1)[1].strip() if ":" in kopf else ""
    if kopfname == "From" and text.endswith(">") and "<" in text:
        text = text[text.rindex("<") + 1:-1]
    if text.startswith('"') and '"@' in text:
        lokal, domain = text[1:].rsplit('"@', 1)
        text = lokal.replace("\\\\", "\0").replace("\\", "").replace("\0", "\\") + "@" + domain
    return text


def _kopf_gleich_umschlag(kopfname: str, wert: str, adresse: str, *, utf8: bool) -> bool:
    """Steht im geschriebenen Kopf dieselbe Adresse wie im SMTP-Umschlag?
    Sonst (etwa eine halbe eckige Klammer, die neuere Python-Versionen im
    Kopf schliessen, im Umschlag aber nicht) wird nicht versendet."""
    try:
        return _geschriebene_adresse(kopfname, wert, utf8=utf8) == _umschlag(adresse)
    except Exception:  # noqa: BLE001 — nicht schreibbar heisst: nicht gleich
        return False


def adresse_verwendbar(adresse: str) -> bool:
    """Eine EMPFAENGER-Adresse, die senden() annimmt: gueltig, ohne
    Steuerzeichen und kodiertes Textstueck, im Umschlag wie eingetragen und im
    geschriebenen Kopf wie im Umschlag. Fuer die Auswahl der Versandadresse
    aus OPERA und die Eingabe von Hand. Blindkopien: blindkopie_verwendbar."""
    if not adresse_gueltig(adresse) or _roh_steuerzeichen(adresse) or _adresse_kodiert(adresse) \
            or not umschlag_wie_eingetragen(adresse):
        return False
    return _kopf_gleich_umschlag("To", adresse, adresse, utf8=not adresse.isascii())


def blindkopie_verwendbar(adresse: str) -> bool:
    """Eine Blindkopie-Adresse, die senden() annimmt. Anders als beim
    Empfaenger zaehlt nur der Umschlag (RCPT TO) — der Bcc-Kopf geht nicht
    mit hinaus."""
    return (adresse_gueltig(adresse) and not _roh_steuerzeichen(adresse)
            and not _adresse_kodiert(adresse) and umschlag_wie_eingetragen(adresse)
            and blindkopien_setzbar([adresse]))


def blindkopien_setzbar(liste: list[str]) -> bool:
    """Laesst sich der zusammengesetzte Bcc-Kopf setzen? (Python 3.9 wirft
    bei manchen Paaren, die einzeln gehen.)"""
    if not liste:
        return True
    try:
        EmailMessage()["Bcc"] = ", ".join(liste)
        return True
    except Exception:  # noqa: BLE001
        return False


def _abbrechen(server) -> None:
    """Verbindung mitten in der Anmeldung schliessen, OHNE QUIT. Sonst liest
    der Server QUIT als Antwort auf seine Herausforderung, antwortet mit 501,
    und dieser Fehler ersetzte beim Verlassen von "with server" die eigene,
    verstaendliche Meldung."""
    try:
        server.close()
    except Exception:  # noqa: BLE001 — Aufraeumen, darf nichts verdecken
        pass


def _oauth_abgelehnt(konto: str, code, text) -> str:
    """Die Meldung, wenn der Mailserver die XOAUTH2-Anmeldung ablehnt. Das
    Token war gueltig — die Ursache liegt am Server, am Postfach oder am
    Mandanten."""
    antwort = text.decode(errors="replace") if isinstance(text, bytes) else str(text)
    grund = f"({code} {antwort})"
    postfach = ("Meist fehlt am Postfach die Berechtigung der Anwendung "
                "(Add-MailboxPermission), oder SMTP AUTH ist abgeschaltet — für das "
                "Postfach (Set-CASMailbox -SmtpClientAuthenticationDisabled $false) oder "
                "die ganze Organisation (Set-TransportConfig -SmtpClientAuthenticationDisabled $false).")
    if code == 504:
        return (f"Microsoft 365 nimmt die Anmeldung mit OAuth nicht an {grund}. "
                "Meist ist SMTP AUTH abgeschaltet — für die ganze Organisation "
                "(Set-TransportConfig -SmtpClientAuthenticationDisabled $false) oder das "
                f"Postfach {konto} (Set-CASMailbox -SmtpClientAuthenticationDisabled $false).")
    return (f"Microsoft 365 hat die Anmeldung am Postfach {konto} abgelehnt {grund}. "
            f"Das Token war gültig. {postfach}")


def senden(cfg: dict, *, an: str, bill_no: int, issuedate: str,
           xml: bytes | None, xml_name: str, pdf: Path | None = None,
           city_ledger: bool = False, gutschrift: bool = False,
           bezug: str = "", storno: bool = False,
           vorlage: tuple[str, str] | None = None,
           werte_dazu: dict | None = None,
           ohne_bcc: bool = False) -> Versandergebnis:
    """Verschickt eine Rechnung. Gibt die Message-ID zurueck, samt der
    Blindkopien, die der Server abgelehnt hat (Versandergebnis).
    Wirft MailFehler, wenn der Versand nicht moeglich ist."""
    m = cfg["mail"]
    if not m.get("aktiv"):
        raise MailFehler("Der Mailversand ist in der Konfiguration abgeschaltet.")
    if not an:
        raise MailFehler("Keine Empfängeradresse gewählt.")
    if not adresse_gueltig(an):
        raise MailFehler(f"'{an}' ist keine einzelne gültige E-Mail-Adresse. "
                         "Mehrere Adressen oder Namen davor gehen nicht.")
    if not empfaenger_erlaubt(cfg, an):
        erlaubt = ", ".join(cfg["mail"].get("erlaubte_empfaenger") or [])
        raise MailFehler(
            f"'{an}' steht nicht auf der Liste erlaubter Empfänger ({erlaubt}). "
            "Solange diese Liste gefuellt ist, geht keine Mail nach draussen.")

    werte = {"bill_no": bill_no, "issuedate": issuedate,
             "absender_name": m.get("absender_name") or "",
             "empfaenger": an,
             # Nur bei Gutschriften gefuellt: " zur Rechnung 1234 vom 29.10.2026"
             # oder leer, wenn die berichtigte Rechnung nicht eindeutig ist.
             "bezug": bezug,
             # Weitere Platzhalter fuer eine eigene Vorlage.
             **(werte_dazu or {})}
    # Datum in Betreff und Text deutsch (TT.MM.JJJJ), nicht ISO — die
    # Adresse des Empfaengers bleibt, wie sie ist.
    werte = {k: (v if k == "empfaenger" else datum_deutsch(v)) for k, v in werte.items()}
    # Eine Gutschrift bekommt eigene Vorlagen. Die Rechnungsvorlage sagte
    # "anbei erhalten Sie die Rechnung" — bei einer Gutschrift falsch, und der
    # Satz zu § 14c UStG ("keine zusaetzliche Forderung") passt dort nicht.
    # Eine eigene Vorlage (Betreff, Text) geht allem anderen vor — fuer
    # Rechnungen, die nicht aus einem OPERA-Beleg stammen.
    if vorlage is not None:
        betreff, text = vorlage
    elif storno:
        betreff, text = STORNO_BETREFF, STORNO_TEXT
    elif gutschrift:
        betreff = m.get("betreff_gutschrift") or GUTSCHRIFT_BETREFF
        text = m.get("text_gutschrift") or GUTSCHRIFT_TEXT
    else:
        betreff = m.get("betreff") or "Rechnung {bill_no}"
        text = m.get("text") or ""

    nachricht = EmailMessage()
    nachricht["From"] = absender_kopf(m)
    # adresse_gueltig prueft die Adresse ohne Leerraum am Rand; in den Kopf
    # kommt sie aber so, wie sie ist. Ein Zeilenumbruch am Ende ergaebe einen
    # kaputten To-Kopf.
    if _adresse_kodiert(an):
        raise MailFehler(f"Die Empfängeradresse {an!r} enthält ein kodiertes Textstück (beginnt mit =?…?q? oder =?…?b?) — "
                         "das ist keine Mailadresse.")
    if _roh_steuerzeichen(an):
        raise MailFehler(f"Die Empfängeradresse {an!r} enthält einen Zeilenumbruch oder ein "
                         "Steuerzeichen.")
    if not umschlag_wie_eingetragen(an):
        raise MailFehler(f"Die Empfängeradresse {an!r} würde als {_umschlag(an)!r} gelesen — die "
                         "Mail ginge an eine andere Adresse als eingetragen (etwa "
                         "Gruppenschreibweise mit Doppelpunkt). Nicht versendet.")
    try:
        nachricht["To"] = an
    except Exception as e:  # noqa: BLE001 — noch nichts verbunden; 3.9 wirft hier auch AttributeError
        raise MailFehler(f"Die Empfängeradresse {an!r} ist nicht verwendbar.") from e
    # ohne_bcc: fuer Schreiben an das Haus selbst (Monatsbericht) — die
    # Blindkopie ist das Rechnungspostfach, dort hat ein Bericht nichts verloren.
    bcc_liste = [] if ohne_bcc else blindkopien(cfg, city_ledger)
    # Auch die Blindkopien gehen durch das Sicherheitsnetz: Ein Tippfehler in
    # der BCC-Adresse schickt eine Kundenrechnung an einen Fremden, und zwar
    # unbemerkt — genau deshalb ist es eine Blindkopie.
    for adresse in bcc_liste:
        if _roh_steuerzeichen(adresse) or _adresse_kodiert(adresse):
            raise MailFehler(f"Die Blindkopie {adresse!r} enthält ein Steuerzeichen oder ein "
                             "kodiertes Textstück.")
        if not adresse_gueltig(adresse):
            raise MailFehler(f"Die Blindkopie {adresse!r} ist keine einzelne gültige Adresse.")
        if not umschlag_wie_eingetragen(adresse):
            raise MailFehler(f"Die Blindkopie {adresse!r} würde als {_umschlag(adresse)!r} gelesen — "
                             "sie ginge an eine andere Adresse als eingetragen (etwa "
                             "Gruppenschreibweise mit Doppelpunkt).")
        if not empfaenger_erlaubt(cfg, adresse):
            raise MailFehler(
                f"Die Blindkopie an '{adresse}' steht nicht auf der Liste erlaubter "
                "Empfaenger. Entweder die Adresse berichtigen oder die Liste ergaenzen.")
    # Auch zusammengesetzt: Zwei Haelften koennen erst gemeinsam ein kodiertes
    # Textstueck ergeben.
    if _adresse_kodiert(", ".join(bcc_liste)):
        raise MailFehler("Die Blindkopien ergeben zusammen ein kodiertes Textstück (beginnt mit =?…?q? oder =?…?b?) — "
                         "Adressen prüfen.")
    if bcc_liste:
        try:
            nachricht["Bcc"] = ", ".join(bcc_liste)
        except Exception as e:  # noqa: BLE001 — noch nichts verbunden; 3.9 wirft hier auch AttributeError
            raise MailFehler(f"Die Blindkopie {', '.join(bcc_liste)!r} ist nicht verwendbar.") from e

    # Empfaenger mit Zeichen ausser ASCII: smtplib schreibt die Mail dann mit
    # SMTPUTF8, der Absendername wird nicht kodiert. Den Kopf auch so pruefen.
    # Wie smtplib: mit dem Absender, wie er in MAIL FROM geht (ohne Rand).
    smtputf8 = not all(str(a).isascii() for a in [an] + bcc_liste + [str(m.get("absender") or "").strip()])
    if smtputf8:
        absender_kopf(m, utf8=True)
    # Der Kopf muss dieselbe Empfaengeradresse tragen wie der Umschlag
    # (RCPT TO) — so geschrieben, wie smtplib die Mail schreiben wird.
    if not _kopf_gleich_umschlag("To", an, an, utf8=smtputf8):
        raise MailFehler(f"Die Empfängeradresse {an!r} stünde im Mailkopf anders als im "
                         "SMTP-Umschlag (etwa eine halbe eckige Klammer) — nicht versendet.")
    # Ein Zeilenumbruch im Betreff (aus der Vorlage oder einem Platzhalter)
    # waere ein ValueError der Mailbibliothek — ein Leerzeichen tut es auch.
    # splitlines() kennt alle Umbrueche, die die Bibliothek ablehnt (\x0b,
    # \x0c, \x1c-\x1e, \x85, \u2028, \u2029), nicht nur CR und LF.
    betreff_zeile = _text(betreff, werte)
    def _steuer(z: str) -> bool:
        # ASCII-Steuerzeichen und C1 (0x80-0x9f, etwa ein falsch dekodierter
        # Gedankenstrich \x96 aus OPERA) — bei SMTPUTF8 stuenden sie roh im Kopf.
        return _roh_steuerzeichen(z) or 0x80 <= ord(z) <= 0x9f
    if any(_steuer(z) for z in betreff_zeile):
        # Wie einen Zeilenumbruch behandeln — unten zu einem Leerzeichen.
        betreff_zeile = "".join("\n" if _steuer(z) else z for z in betreff_zeile)
    if betreff_zeile.splitlines() != [betreff_zeile]:
        betreff_zeile = " ".join(t.strip() for t in betreff_zeile.splitlines() if t.strip())
    try:
        nachricht["Subject"] = betreff_zeile
    except ValueError as e:
        raise MailFehler(f"Der Betreff ist nicht verwendbar ({e}).") from e
    nachricht["Date"] = formatdate(localtime=True)
    nachricht["Message-ID"] = make_msgid()
    nachricht.set_content(_text(text, werte))

    # Ohne XML nur fuer Schreiben, die keine Rechnung sind (Zahlungsanforderung).
    if xml is not None:
        nachricht.add_attachment(xml, maintype="application", subtype="xml", filename=xml_name)
    pdf_inhalt = None
    if pdf:
        try:
            if pdf.exists():
                pdf_inhalt = pdf.read_bytes()
        except OSError as e:
            raise MailFehler(f"Die PDF {pdf.name} ließ sich nicht lesen: {e}") from e
    if pdf_inhalt is not None:
        nachricht.add_attachment(pdf_inhalt, maintype="application",
                                 subtype="pdf", filename=pdf.name)

    empfaenger = [an] + bcc_liste
    # Letzte Pruefung, bevor irgendetwas verbunden wird: die Mail so schreiben,
    # wie smtplib sie schreibt, und jede Kopfzeile auf rohe Steuerzeichen
    # pruefen. Die Mailbibliothek dekodiert kodierte Textstuecke
    # (=?utf-8?q?...?=) erst beim Setzen — Vorpruefungen am Eingabetext
    # sehen das nicht.
    dekodiert = _dekodierter_kopf_fehler(nachricht)
    if dekodiert:
        raise MailFehler(f"Die Kopfzeile „{dekodiert}“ enthielte nach dem Dekodieren einen "
                         "Zeilenumbruch oder ein Steuerzeichen (etwa aus einem kodierten "
                         "Textstück in einem OPERA-Feld) — nicht versendet. Betreff, Absender "
                         "und Empfänger prüfen.")
    kopf_fehler = _geschriebener_kopf_fehler(
        nachricht, utf8=not all(a.isascii() for a in empfaenger))
    if kopf_fehler == UNVOLLSTAENDIG:
        raise MailFehler("Die Mail ließ sich vor dem Versand nicht vollständig prüfen — nicht "
                         "versendet.")
    if kopf_fehler == EINGESCHLEUST:
        raise MailFehler("Ein Wert ergäbe eine zusätzliche Kopfzeile (eingeschleuster "
                         "Zeilenumbruch, etwa aus einem OPERA-Feld) — nicht versendet. "
                         "Betreff, Absender und Empfänger prüfen.")
    if kopf_fehler:
        raise MailFehler(f"Die Kopfzeile „{kopf_fehler}“ enthielte ein Steuerzeichen — nicht "
                         "versendet. Betreff, Absender und Empfänger prüfen.")
    # Wie bisher, ohne strip: Fuer den Passwort-Versand bleibt alles, wie es war.
    # Nur ein von Hand eingetragener Nicht-Text (true, 1) wird abgelehnt — bisher
    # brach .lower() daran ab, ohne MailFehler.
    if not isinstance(m.get("verschluesselung") or "starttls", str):
        raise MailFehler(f"Verschlüsselung „{m.get('verschluesselung')}“ unter Konfiguration → "
                         "Mailversand ist kein gültiger Wert — starttls, ssl oder keine wählen.")
    art = (m.get("verschluesselung") or "starttls").lower()
    host = m.get("smtp_host") or ""
    if not str(host).strip():
        raise MailFehler("Unter Konfiguration → Mailversand ist kein SMTP-Server eingetragen.")
    try:
        port = int(m.get("smtp_port"))
    except (TypeError, ValueError) as e:
        raise MailFehler(f"Der Port des Mailservers „{m.get('smtp_port')}“ ist keine Zahl.") from e
    # Anmeldung: Passwort (wie bisher, auch ohne Eintrag) oder Microsoft 365
    # mit OAuth. Das Token wird VOR dem Verbindungsaufbau geholt — scheitert
    # es, ist noch nichts an den Mailserver gegangen.
    anmeldung = m365.art(m)
    if anmeldung not in m365.ARTEN:
        raise MailFehler(f"Unbekannte Anmeldung „{anmeldung}“ unter Konfiguration → Mailversand.")
    if anmeldung == m365.OAUTH:
        # Bei OAuth mit strip: Ein von Hand eingetragenes " starttls " verbaende
        # sonst ohne Verschluesselung, waehrend die Pruefung es gelten liesse.
        # Ebenso der Server: geprueft wurde der Name ohne Leerzeichen.
        art = art.strip()
        host = str(host).strip()
    oauth_token = ""
    if anmeldung == m365.OAUTH:
        try:
            oauth_token = m365.token(m)
        except m365.AnmeldeFehler as e:
            raise MailFehler(str(e)) from e
        except Exception as e:  # noqa: BLE001 — bewusst alles, s. u.
            # Noch ist nichts verbunden und nichts versendet. Alles, was hier
            # unerwartet bricht, muss als MailFehler hinaus — sonst bliebe der
            # Beleg auf "Versand begonnen, bitte pruefen" stehen.
            log.exception("Token von Microsoft 365 nicht zu bekommen")
            raise MailFehler(f"Microsoft 365 (OAuth): Token nicht zu bekommen ({e}).") from e
        if art != "starttls":
            # Doppelt zu einstellungen_pruefen — das Token darf nie im
            # Klartext ueber die Leitung.
            raise MailFehler("Microsoft 365 (OAuth) nur mit Verschlüsselung starttls "
                             "(smtp.office365.com, Port 587).")
    elif art not in ("ssl", "starttls") and m.get("benutzer"):
        # Benutzer und Passwort gingen sonst im Klartext ueber die Leitung.
        raise MailFehler("Anmeldung am Mailserver ohne Verschlüsselung wird nicht gemacht — "
                         "unter Konfiguration 'starttls' oder 'ssl' wählen.")
    # Das Zertifikat des Servers wird GEPRUEFT. Ohne Kontext nimmt smtplib einen
    # ungeprueften, und jeder im Netzpfad koennte Passwort und Rechnungen
    # mitlesen oder die IBAN tauschen.
    try:
        kontext = ssl.create_default_context()
    except (ssl.SSLError, OSError) as e:
        raise MailFehler(f"Die Zertifikate des Rechners ließen sich nicht laden: {e}") from e
    eingeliefert = False
    abgelehnt = None
    try:
        if art == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=30, context=kontext)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
        with server:
            server.ehlo()
            if art == "starttls":
                server.starttls(context=kontext)
                server.ehlo()
            if anmeldung == m365.OAUTH:
                konto = m365.postfach(m)
                try:
                    code, auth_antwort = server.auth("XOAUTH2", m365.xoauth2(konto, oauth_token),
                                                     initial_response_ok=True)
                except smtplib.SMTPAuthenticationError as e:
                    code, auth_antwort = e.smtp_code, e.smtp_error
                except (smtplib.SMTPException, ValueError, OSError) as e:
                    # Verbindung getrennt oder Zeit abgelaufen, Endlosschleife, nicht kodierbares
                    # Token: nicht angemeldet. Das Token verwerfen, damit der
                    # naechste Versuch ein frisches holt.
                    m365.vergessen()
                    _abbrechen(server)
                    raise MailFehler(f"Die Anmeldung mit Microsoft 365 (OAuth) an {host} ist "
                                     f"abgebrochen ({e}). Nichts wurde gesendet; der nächste "
                                     "Versuch holt ein neues Token.") from e
                # smtplib wirft nicht bei 503 — angemeldet ist man nur mit 235.
                if code != 235:
                    m365.vergessen()
                    _abbrechen(server)
                    raise MailFehler(_oauth_abgelehnt(konto, code, auth_antwort))
            elif m.get("benutzer"):
                try:
                    server.login(m["benutzer"], m.get("passwort") or "")
                except smtplib.SMTPException:
                    # Abgelehnt, kein AUTH, Verbindung weg: wie in 1.6.0 —
                    # QUIT und "SMTP-Fehler: ...". SMTPException ist ein
                    # OSError und darf nicht in die Zweige darunter fallen.
                    raise
                except UnicodeError as e:
                    # smtplib kodiert Benutzer und Passwort als ASCII.
                    _abbrechen(server)
                    raise MailFehler("Benutzer oder Passwort für den Mailserver enthalten "
                                     "Zeichen, die SMTP nicht übertragen kann (etwa Umlaute "
                                     "oder §). Nichts wurde gesendet.") from e
                except (ValueError, OSError) as e:
                    # Eine Herausforderung des Servers, die kein Base64 ist.
                    # (Zeitablauf und Verbindungsabbruch wandelt smtplib in
                    # SMTPServerDisconnected — die gehen oben unveraendert
                    # weiter; OSError hier nur der Vollstaendigkeit halber.)
                    _abbrechen(server)
                    raise MailFehler(f"Die Anmeldung am Mailserver ist abgebrochen ({e}). "
                                     "Nichts wurde gesendet.") from e
            abgelehnt = server.send_message(nachricht, from_addr=str(m["absender"]).strip(), to_addrs=empfaenger)
            eingeliefert = True
    except (smtplib.SMTPException, OSError, UnicodeError) as e:
        if eingeliefert:
            # Der Server hat die Mail angenommen; erst das Verabschieden
            # (QUIT) ging schief. Die Mail ist draussen — als Fehler gemeldet,
            # ginge sie beim naechsten Versuch ein zweites Mal hinaus (bei
            # einem Storno besonders misslich).
            log.warning("Mail %s eingeliefert, Verbindungsende gestoert: %s",
                        nachricht["Message-ID"], e)
        elif isinstance(e, ssl.SSLCertVerificationError):
            raise MailFehler(f"Das Zertifikat des Mailservers ist nicht vertrauenswürdig: {e}") from e
        elif isinstance(e, ssl.SSLError):
            raise MailFehler(f"Die verschlüsselte Verbindung zum Mailserver kam nicht zustande "
                             f"(TLS-Version oder Einstellung des Servers): {e}") from e
        elif isinstance(e, UnicodeError):
            # smtplib schickt Befehle als ASCII (EHLO mit dem Rechnernamen),
            # und der Servername geht durch IDNA. Ein Umlaut oder ein
            # kaputter Name scheitert, bevor etwas hinausgeht.
            raise MailFehler(f"Ein Zeichen ließ sich nicht an den Mailserver übertragen ({e}). "
                             f"Den Namen des Mailservers „{host}“ und den Rechnernamen "
                             "(Umlaute?) prüfen.") from e
        else:
            raise MailFehler(f"SMTP-Fehler: {e}") from e
    # smtplib wirft nur, wenn ALLE Empfaenger abgelehnt werden. Die Blindkopie
    # des Hauses ist immer dabei — lehnte der Server nur den Kunden ab, galt
    # die Rechnung als gesendet, und die Kopie im Haus liess es so aussehen.
    abgelehnt = {k.lower(): v for k, v in (abgelehnt or {}).items()}
    if an.lower() in abgelehnt:
        code, text = abgelehnt[an.lower()]
        raise KundeAbgelehnt(f"Der Mailserver hat den Empfänger {an} abgelehnt ({code} "
                         f"{text.decode(errors='replace') if isinstance(text, bytes) else text}). "
                         "Die Blindkopie im Haus ist trotzdem angekommen.")
    if abgelehnt:
        log.warning("Blindkopie abgelehnt: %s", abgelehnt)
    return Versandergebnis(nachricht["Message-ID"], abgelehnt)


def test(cfg: dict, an: str) -> Versandergebnis:
    """Testmail an eine Adresse — prueft Server, Anmeldung und BCC."""
    return senden(cfg, an=an, bill_no=0, issuedate="",
                  xml=b"<test/>", xml_name="test.xml")
