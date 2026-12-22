"""Fachlicher Zugriff auf OPERA. Alle Abfragen liegen als .sql-Dateien unter
sql/opera/ und koennen dort angepasst werden, ohne den Code anzufassen."""
from __future__ import annotations
import logging
import re
from string import Formatter
from decimal import Decimal
from pathlib import Path

from . import config, db, xml_build

log = logging.getLogger(__name__)
SQL_DIR = Path(__file__).resolve().parent.parent / "sql" / "opera"
_cache: dict[str, str] = {}


# Das Schema, in dem die OPERA-Tabellen liegen, heisst nicht ueberall OPERA.
# In den Abfragen steht deshalb @SCHEMA@ statt eines festen Namens — genauso,
# wie die Discovery-Skripte es mit &&OPERA_OWNER halten.
#
# Vorher stand in allen 15 Abfragen "opera." fest, waehrend die Konfiguration
# ein Feld "schema" anbot. Das Feld wurde NIRGENDS gelesen: Wer es aenderte,
# bekam keine Fehlermeldung, sondern eine Anwendung, die weiter auf OPERA
# zeigte. Eine Einstellung, die etwas verspricht und nichts tut, ist
# schlimmer als gar keine.
#
# Der Name geht als Text in die Abfrage, nicht als Bindvariable — Oracle
# laesst Schemanamen dort nicht zu. Deshalb wird er geprueft: Was kein
# gueltiger Oracle-Bezeichner ist, kommt nicht in den Abfragetext.
_SCHEMA_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_$#]{0,29}$")
SCHEMA_VORGABE = "OPERA"


def _schema(cfg: dict | None = None) -> str:
    roh = str(((cfg or config.laden()).get("datenbank") or {}).get("schema") or "").strip()
    if not roh:
        return SCHEMA_VORGABE
    if not _SCHEMA_NAME.match(roh):
        log.error("Unzulaessiger Schemaname '%s' in datenbank.schema — erlaubt sind "
                  "Buchstaben, Ziffern, _ $ # (Anfang ein Buchstabe). Es gilt %s.",
                  roh, SCHEMA_VORGABE)
        return SCHEMA_VORGABE
    return roh


# Der Alternate Name (NAME_E.X…) steht in den Abfragen als
# NVL(n.xcompany_name, n.company). Ist der Schalter
# property.alternativname aus, wird daraus wieder n.company — fuer Haeuser,
# die das Feld fuer eine andere Schrift nutzen (z. B. chinesisch, kyrillisch).
_ALTERNATIV = re.compile(
    r'NVL\((\w+)\.x(?:company_name|last_name|first_name), (\1\.(?:company|"LAST"|"FIRST"))\)')


def alternativname_an(cfg: dict | None = None) -> bool:
    try:
        p = (cfg or config.laden()).get("property") or {}
    except Exception:
        return True
    return bool(p.get("alternativname", True))


def kaeufer_handelsname_an(cfg: dict | None = None) -> bool:
    """BT-45 (cac:PartyName des Kaeufers) schreiben? Optional — der Name
    steht ohnehin im Pflichtfeld BT-44. Vorgabe ja."""
    try:
        p = (cfg or config.laden()).get("property") or {}
    except Exception:
        return True
    return bool(p.get("kaeufer_handelsname", True))


def _sql(name: str, cfg: dict | None = None) -> str:
    if name not in _cache:
        _cache[name] = (SQL_DIR / name).read_text(encoding="utf-8")
    sql = _cache[name].replace("@SCHEMA@", _schema(cfg))
    if not alternativname_an(cfg):
        sql = _ALTERNATIV.sub(r"\2", sql)
    return sql


# Aeltere OPERA-Versionen ohne FOLIO$_TAX.DOCUMENT_TYPE und COMPANY_NAME
# (beide kamen mit 5.0.06.25 E00007, docs/16_OPERA_OHNE_DOCUMENT_TYPE.md).
#
# Die Abfragen bleiben, wie sie sind. Fehlt eine Spalte, wird sie vor dem
# Ausfuehren ersetzt:
# - DOCUMENT_TYPE durch NULL. Entschieden wird ohnehin nicht mehr nach
#   Belegart — jeder gueltige Beleg ist eine Rechnung. Die Spalte liefert nur
#   noch den Hinweis auf „COPY OF INVOICE“ und den Filter des
#   Gutschrift-Bezugs; Zeilen, die ohne sie nichts bedeuten, tragen den
#   Vermerk NUR_MIT_DOCUMENT_TYPE und fallen weg.
# - COMPANY_NAME durch den Firmennamen an der Reservierung. Am bisherigen Haus
#   gemessen: gefuellt genau dann, wenn die Reservierung eine Firma hat,
#   ohne Ausnahme in 8.837 Rechnungen.
#
# Keine Einstellung: Die Datenbank weiss, welche Spalten sie hat. Eine falsch
# gesetzte Einstellung gaebe ORA-00904 oder den Ersatz in einem Haus, das die
# echte Spalte hat.
ERSETZBARE_SPALTEN = ("DOCUMENT_TYPE", "COMPANY_NAME")
_spaltenstand: dict[tuple, frozenset] = {}
_FOLIO_ALIAS = re.compile(r"(?i)\bfolio\$_tax\s+(?!where\b|on\b|join\b)([a-z][a-z0-9_]*)")


def fehlende_spalten(cfg: dict | None = None) -> frozenset:
    """Welche der ersetzbaren Spalten fehlen FOLIO$_TAX in dieser Datenbank?
    Einmal je Verbindung gefragt (ALL_TAB_COLUMNS, nur lesend). Kennt der
    Katalog die Tabelle gar nicht, gilt nichts als fehlend — dann bleibt die
    Abfrage unveraendert, und ein echter Fehler zeigt sich als solcher."""
    schema = _schema(cfg)
    schluessel = (schema, id(db._pool))
    if schluessel not in _spaltenstand:
        zeilen = db.abfrage(
            "SELECT column_name FROM all_tab_columns "
            "WHERE owner = :besitzer AND table_name = 'FOLIO$_TAX'",
            {"besitzer": schema.upper()})
        vorhanden = {str(z.get("column_name") or "").upper() for z in zeilen}
        fehlt = frozenset(s for s in ERSETZBARE_SPALTEN if vorhanden and s not in vorhanden)
        if fehlt:
            log.warning("FOLIO$_TAX hat keine Spalte %s (aeltere OPERA-Version) — "
                        "die Abfragen laufen mit Ersatz", ", ".join(sorted(fehlt)))
        _spaltenstand.clear()
        _spaltenstand[schluessel] = fehlt
    return _spaltenstand[schluessel]


def ohne_spalten(sql: str, fehlt, schema: str) -> str:
    """Ersetzt die fehlenden Spalten in einer Abfrage, nur an Aliasen von
    FOLIO$_TAX. Eine Spalte, die im SELECT steht, muss dort ein AS tragen,
    damit der Name nach dem Ersetzen bleibt."""
    if not fehlt:
        return sql
    if "DOCUMENT_TYPE" in fehlt:
        sql = "\n".join(z for z in sql.splitlines() if "NUR_MIT_DOCUMENT_TYPE" not in z)
    aliase = set(a.lower() for a in _FOLIO_ALIAS.findall(sql))
    for alias in aliase:
        if "DOCUMENT_TYPE" in fehlt:
            sql = re.sub(rf"(?i)\b{alias}\.document_type\b", "CAST(NULL AS VARCHAR2(40))", sql)
        if "COMPANY_NAME" in fehlt:
            sql = re.sub(rf"(?i)\b{alias}\.company_name\b",
                         f"(SELECT MAX(nr.company_name) FROM {schema}.name_reservation nr "
                         f"WHERE nr.resv_name_id = {alias}.resv_name_id)", sql)
    return sql


def _umschreiben(sql: str) -> str:
    """Haken fuer db.abfrage: nur Abfragen, die eine der Spalten nennen."""
    if not re.search(r"(?i)\.(document_type|company_name)\b|NUR_MIT_DOCUMENT_TYPE", sql):
        return sql
    cfg = config.laden()
    return ohne_spalten(sql, fehlende_spalten(cfg), _schema(cfg))


db.umschreiben = _umschreiben


def _zahl(wert) -> float:
    if wert is None:
        return 0.0
    if isinstance(wert, Decimal):
        return float(wert)
    try:
        return float(wert)
    except (TypeError, ValueError):
        return 0.0


def _mit_udf(sql: str, spalte: str) -> str:
    """Den Platzhalter fuer das Kennzeichen durch die konfigurierte Spalte
    ersetzen. Ohne Konfiguration bleibt NULL stehen."""
    spalte = (spalte or "").strip().upper()
    if not spalte:
        return sql
    if spalte not in UDF_SPALTEN:
        log.error("Unzulaessiges benutzerdefiniertes Feld '%s' — die Auswahl "
                  "laeuft ohne Kennzeichen weiter.", spalte)
        return sql
    return sql.replace("NULL AS erechnung_kennzeichen",
                       f"n.{spalte} AS erechnung_kennzeichen")


_FIRMENPROFILE_VORGABE = "('COMPANY', 'TRAVEL_AGENT', 'G', 'S') /*FIRMENPROFILE*/"
_PROFILTYP = re.compile(r"^[A-Z0-9_]{1,30}$")


def _mit_firmenprofilen(sql: str, cfg: dict) -> str:
    """Die Profiltypen, die als Firma gelten, aus auswahl.firmenprofile.

    Die Einstellung stand in der Konfiguration, wurde aber nie gelesen — die
    Liste war in beiden Abfragen fest verdrahtet. Sie geht als Text in die
    Abfrage (eine IN-Liste mit wechselnder Laenge laesst sich nicht binden),
    deshalb nur Grossbuchstaben, Ziffern und Unterstrich."""
    roh = (cfg.get("auswahl") or {}).get("firmenprofile")
    if not roh:
        return sql
    typen = [str(x).strip().upper() for x in roh if str(x).strip()]
    unzulaessig = [x for x in typen if not _PROFILTYP.match(x)]
    if unzulaessig or not typen:
        log.error("Unzulaessige Eintraege in auswahl.firmenprofile: %s — es gilt die "
                  "Vorgabe COMPANY, TRAVEL_AGENT, G, S", ", ".join(unzulaessig) or "(leer)")
        return sql
    return sql.replace(_FIRMENPROFILE_VORGABE,
                       "(" + ", ".join(f"'{x}'" for x in typen) + ")")


# Wie ein Anzahlungsbeleg in OPERA heisst.
#
# Hier stand eine Liste von Umsatzcodes ('8990', '8997', ...), fest verdrahtet
# und in zwei Abfragen doppelt gepflegt. Sie war in jedem anderen Haus falsch
# — und, wie eine Messung an einem Jahr Daten zeigte, in diesem Haus
# UNVOLLSTAENDIG: Die drei haeufigsten Anzahlungscodes standen nicht darin
# — und zwar ausgerechnet die drei haeufigsten. Eine Schlussrechnung, die nur ueber sie
# angezahlt war, galt damit als Nullbeleg und wurde zurueckgelegt.
#
# Der Ersatz braucht gar keine Codes: Anzahlungen sind in OPERA eigene Belege
# mit STATUS = 'DEPOSIT' am selben FOLIO_NO. Die Spalte kennt nur vier Werte
# (OK, DEPOSIT, VOID, ZERO), englisch auch in deutschsprachigen
# Installationen — das sind Systemkonstanten, keine Hauskonfiguration.
#
# Nachgesehen wurde das an EINER Installation. Deshalb laesst sich der Wert
# uebersteuern, falls ihn eine andere OPERA-Version anders schreibt. Er geht
# als Bindvariable in die Abfrage, nicht als Text.
ANZAHLUNG_STATUS_VORGABE = "DEPOSIT"


def gueltiger_status(cfg: dict | None, status) -> bool:
    """Ist ein Beleg mit diesem FOLIO$_TAX.STATUS ein gueltiger, ausgegebener
    Beleg? OK oder ein Anzahlungsbeleg — gleich welcher Belegart
    (docs/16_OPERA_OHNE_DOCUMENT_TYPE.md). VOID und ZERO nicht. Eine Stelle
    fuer Einlesen, Erzeugen und Nachpruefung."""
    s = str(status or "").strip().upper()
    return s in ("OK", anzahlung_status(cfg).upper())


# Zahlungscodes, die KEINE Zahlung sind (BT-20): City Ledger, Uebertrag der
# Anzahlung, Korrekturen. Gemessen in einem Haus (04.12.2026); ein anderes Haus
# kann andere Codes haben, daher einstellbar. Nur Buchstaben und Ziffern —
# die Codes gehen als Text in die Abfrage.
KEINE_ZAHLUNG_VORGABE = ("8990", "8997", "8998", "9002", "9104", "9105", "9557", "9990")


def keine_zahlung_codes(cfg: dict | None = None) -> list[str]:
    roh = ((cfg or config.laden()).get("auswahl") or {}).get("keine_zahlung_codes")
    # Leer heisst Vorgabe — auch eine leere LISTE: Die Vorlage traegt [], und
    # das Ergaenzen neuer Schluessel schreibt sie in jede Installation. Ohne
    # das zaehlten City Ledger und Anzahlungsuebertrag als bezahlt.
    if not roh:
        return list(KEINE_ZAHLUNG_VORGABE)
    if isinstance(roh, str):
        roh = roh.replace(";", ",").split(",")
    codes = [str(c).strip() for c in roh if str(c).strip()]
    gut = [c for c in codes if re.fullmatch(r"[0-9A-Za-z_]{1,20}", c)]
    if len(gut) != len(codes):
        log.error("auswahl.keine_zahlung_codes enthaelt unzulaessige Werte %s — "
                  "es gilt die Vorgabe", codes)
        return list(KEINE_ZAHLUNG_VORGABE)
    return gut or list(KEINE_ZAHLUNG_VORGABE)


def _codes(roh) -> list[str] | None:
    """Eine Codeliste aus der Konfiguration, geprueft. None bei unzulaessigen
    Werten — die Codes gehen als Text in die Abfrage."""
    if isinstance(roh, str):
        roh = re.split(r"[\s,;]+", roh)
    codes = [str(c).strip() for c in (roh or []) if str(c).strip()]
    if any(not re.fullmatch(r"[0-9A-Za-z_]{1,20}", c) for c in codes):
        return None
    return list(dict.fromkeys(codes))


# OPERA-Parameter, deren Wert ein Code ist, der KEINE Zahlung ist. Die Namen
# sind OPERA-Standard und in jedem Haus gleich, die Codes nicht (Messung am
# Livesystem, 07.12.2026). Dieselbe Liste steht in
# sql/opera/zahlungscodes_parameter.sql.
PARAMETER_KEINE_ZAHLUNG = ("AR_SETTLE_CODE", "DEPOSIT_LED_TRX_CODE",
                           "DEPOSIT_LED_TAX_TRX_CODE", "PAYMENT CORRECTION CODE")


# Fehlt einer OPERA die Parametertabelle oder eine der Spalten, merkt sich das
# der Prozess, statt es bei jeder Rechnung neu zu versuchen (rechnung()).
_ZAHLUNG_OHNE = {"parameter": False, "spalten": False}


def zahlung_filter(cfg: dict | None = None, parameter: bool = True, spalten: bool = True) -> str:
    """Die Bedingung fuer echte Zahlungen in invoice_payments.sql.

    Ist auf der Seite "Zahlungsarten" eine Liste gewaehlt
    (auswahl.zahlungscodes), gilt genau sie — auch Codes ausserhalb der Gruppe
    PAY, etwa Loyalty-Punkte. Sonst die Vorgabe: Gruppe PAY ohne
    auswahl.keine_zahlung_codes und ohne die Codes, die OPERA in seinen
    Parametern als Nicht-Zahlung fuehrt (PARAMETER_KEINE_ZAHLUNG; die Namen
    sind in jedem Haus gleich, die Nummern nicht).

    In BEIDEN Faellen zaehlen seit 1.5.6 Zeilen mit AR_NUMBER oder
    AR_LED_DEBIT (City Ledger) oder TRX_NO_HEADER (Uebertrag der Anzahlung
    beim Check-in) nie — am Livesystem sind diese Spalten auf echten Zahlungen
    zu 0 % gefuellt. Sonst fiele der Schutz weg, sobald ein Haus die Seite
    speichert.

    parameter=False / spalten=False lassen die Teile weg, fuer eine OPERA ohne
    die Parametertabelle bzw. ohne die Spalten."""
    c = cfg or config.laden()
    zeile = (" AND ft.ar_number IS NULL AND ft.ar_led_debit IS NULL"
             " AND ft.trx_no_header IS NULL") if spalten else ""
    roh = (c.get("auswahl") or {}).get("zahlungscodes")
    liste = _codes(roh)
    if liste is None:
        log.error("auswahl.zahlungscodes enthaelt unzulaessige Werte %s — es gilt die Vorgabe", roh)
    elif liste:
        return "tc.trx_code IN (" + ", ".join(f"'{x}'" for x in liste) + ")" + zeile
    keine = ", ".join(f"'{x}'" for x in keine_zahlung_codes(c))
    bedingung = f"tc.tc_group = 'PAY' AND tc.trx_code NOT IN ({keine})" + zeile
    if parameter:
        namen = ", ".join(f"'{n}'" for n in PARAMETER_KEINE_ZAHLUNG)
        bedingung += (" AND tc.trx_code NOT IN (SELECT pv.parameter_value FROM "
                      f"{_schema(c)}.application_parameter_values_e pv"
                      " WHERE pv.resort = ft.resort"
                      f" AND pv.parameter_name IN ({namen})"
                      " AND pv.parameter_value IS NOT NULL)")
    return bedingung


def zahlungen_lesen(cfg: dict, je_beleg: dict) -> list[dict]:
    """Alle Zahlzeilen eines Belegs (invoice_payments.sql).

    Zurueckgefallen wird NUR, wenn OPERA die Tabelle oder Spalte nicht kennt
    (ORA-00942, ORA-01031 fuer die Parametertabelle, ORA-00904 fuer eine
    Spalte) — und das merkt sich der Prozess. Jeder andere Fehler (Netz,
    Zeitueberschreitung) geht nach oben: Ein Wiederholen OHNE die Pruefungen
    liesse City Ledger stillschweigend als Zahlung zaehlen."""
    vorlage = _sql("invoice_payments.sql", cfg)
    while True:
        mit_p = not _ZAHLUNG_OHNE["parameter"]
        mit_s = not _ZAHLUNG_OHNE["spalten"]
        filt = zahlung_filter(cfg, parameter=mit_p, spalten=mit_s)
        try:
            return db.abfrage(vorlage.replace("@ZAHLUNG_FILTER@", filt), je_beleg)
        except Exception as e:
            text = str(e)
            if "application_parameter_values_e" in filt and ("ORA-00942" in text or "ORA-01031" in text):
                # Gemerkt wird es erst, wenn es OHNE die Tabelle geht — sonst
                # lag es an einer anderen Tabelle, und die Parameter blieben
                # fuer immer aus.
                ohne = zahlung_filter(cfg, parameter=False, spalten=mit_s)
                zeilen = db.abfrage(vorlage.replace("@ZAHLUNG_FILTER@", ohne), je_beleg)
                _ZAHLUNG_OHNE["parameter"] = True
                log.warning("OPERA-Parameter fuer Zahlungscodes nicht lesbar (%s) — weiter ohne sie",
                            text.splitlines()[0] if text else "")
                return zeilen
            if "ORA-00904" in text and (mit_p or mit_s):
                # Welche Spalte fehlt, ist an der Meldung nicht sicher zu
                # erkennen: beide Zusaetze weg, die Nummernliste bleibt.
                _ZAHLUNG_OHNE.update(parameter=True, spalten=True)
                log.warning("Spalte fuer die Zahlungserkennung fehlt (%s) — weiter mit der Nummernliste",
                            text.splitlines()[0] if text else "")
                continue
            raise


def zahlungscodes_bekannt(cfg: dict | None = None) -> list[str]:
    """Alle Codes, die beim letzten Speichern der Seite "Zahlungsarten" zu
    sehen waren — angekreuzt oder nicht. Leer heisst: noch nie eingerichtet
    (oder vor 1.5.6). Dann gibt es keine Pruefung auf unbekannte Codes."""
    roh = ((cfg or config.laden()).get("auswahl") or {}).get("zahlungscodes_bekannt")
    return [x.upper() for x in (_codes(roh) or [])]


def zahlungscodes_parameter(cfg: dict) -> dict[str, str]:
    """Code -> OPERA-Parameter, fuer die Codes, die laut OPERA keine Zahlung
    sind. Leer, wenn die Parametertabelle nicht lesbar ist."""
    try:
        zeilen = db.abfrage(_sql("zahlungscodes_parameter.sql", cfg),
                            {"resort": cfg["property"]["resort"]})
    except Exception:
        log.exception("OPERA-Parameter fuer Zahlungscodes nicht lesbar")
        return {}
    aus: dict[str, str] = {}
    for z in zeilen or []:
        code = str(z.get("trx_code") or "").strip().upper()
        if code:
            aus.setdefault(code, str(z.get("parameter") or "").strip())
    return aus


def zahlart_namen(cfg: dict | None = None) -> dict[str, str]:
    """Eigene Namen je Zahlungscode fuer den Zahlungstext (auswahl.zahlart_namen)."""
    roh = ((cfg or config.laden()).get("auswahl") or {}).get("zahlart_namen") or {}
    if not isinstance(roh, dict):
        return {}
    return {str(k).strip(): " ".join(str(v).split()) for k, v in roh.items()
            if str(k).strip() and str(v or "").strip()}


def zahlungscodes_ermitteln(cfg: dict, tage: int = 90) -> list[dict]:
    """Welche Zahlungscodes stehen im eigenen Haus auf Rechnungen? Fuer die
    Einrichtungsseite, auf Knopfdruck."""
    benutzt = [dict(z) for z in db.abfrage(_sql("zahlungscodes.sql", cfg), {
        "resort": cfg["property"]["resort"], "tage": int(tage),
        "anzahlung_status": anzahlung_status(cfg)})]
    # Dazu alle Zahlungscodes aus dem Stamm, auch ohne Buchung im Zeitraum.
    gesehen = {str(z.get("trx_code") or "").strip() for z in benutzt}
    try:
        stamm = db.abfrage(_sql("zahlungscodes_stamm.sql", cfg), {"resort": cfg["property"]["resort"]})
    except Exception:
        log.exception("Zahlungscodes aus TRX$_CODES nicht lesbar — nur die benutzten")
        stamm = []
    for z in stamm:
        code = str(z.get("trx_code") or "").strip()
        if code and code not in gesehen:
            benutzt.append(dict(z, trx_code=code, buchungen=0))
            gesehen.add(code)
    # Was OPERA selbst als Nicht-Zahlung fuehrt (City Ledger, Uebertrag der
    # Anzahlung, Korrektur) — die Seite zeigt den Parameter dazu.
    parameter = zahlungscodes_parameter(cfg)
    for z in benutzt:
        z["parameter"] = parameter.get(str(z.get("trx_code") or "").strip().upper(), "")
    return benutzt


def anzahlung_status(cfg: dict | None = None) -> str:
    roh = str(((cfg or config.laden()).get("auswahl") or {})
              .get("anzahlung_status") or "").strip().upper()
    return roh or ANZAHLUNG_STATUS_VORGABE


# Die Umsatzcodes der Anzahlungen — nachsehbar und uebersteuerbar.
#
# Entschieden wird ueber den Belegstatus (anzahlung_status), nicht ueber
# Codes. Das Haus muss aber nachpruefen koennen, ob das bei ihm aufgeht, und
# es korrigieren koennen, wenn nicht: Ein Haus, das Anzahlungen nicht als
# eigene Belege fuehrt, sondern innerhalb desselben Belegs umbucht, wird von
# der Statusregel nicht erfasst.
#
# Deshalb hier eine ZUSAETZLICHE Bedingung, keine ersetzende. Steht in
# auswahl.anzahlungscodes etwas, gilt eine Rechnung auch dann als angezahlt,
# wenn sie eine Buchung mit einem dieser Codes traegt. Leer — die Vorgabe —
# laesst die Abfrage unveraendert.
#
# Welche Codes das Haus tatsaechlich benutzt, beantwortet
# anzahlungscodes_ermitteln() aus den eigenen Daten. Geraten wird nichts.
_TRX_CODE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
_ODER_CODES = "/*ODER_CODES*/"


def _mit_anzahlungscodes(sql: str, cfg: dict) -> str:
    roh = (cfg.get("auswahl") or {}).get("anzahlungscodes")
    if not roh:
        return sql
    codes = [str(x).strip().upper() for x in roh if str(x).strip()]
    unzulaessig = [x for x in codes if not _TRX_CODE.match(x)]
    if unzulaessig or not codes:
        log.error("Unzulaessige Eintraege in auswahl.anzahlungscodes: %s — es bleibt "
                  "bei der Erkennung ueber den Belegstatus.",
                  ", ".join(unzulaessig) or "(leer)")
        return sql
    liste = ", ".join(f"'{x}'" for x in codes)
    return sql.replace(_ODER_CODES,
                       # Das Schema hier selbst einsetzen: _sql() hat @SCHEMA@ schon
                       # ersetzt, bevor dieser Text hineinkommt. Sonst ORA-00903.
                       f" OR EXISTS (SELECT 1 FROM {_schema(cfg)}.financial_transactions t"
                       f" WHERE t.bill_no = f.bill_no AND t.resort = f.resort"
                       f" AND t.trx_code IN ({liste}))")


def anzahlungscodes_ermitteln(cfg: dict, tage: int = 365) -> list[dict]:
    """Welche Umsatzcodes stehen im eigenen Haus auf Anzahlungsbelegen?

    Fuer die Einrichtung: Sie zeigt, ob die Erkennung ueber den Belegstatus
    im eigenen Bestand etwas findet, und welche Codes dabei zusammenkommen.
    Findet sie nichts, stimmt die Annahme fuer dieses Haus nicht — dann
    gehoeren die Codes von Hand in die Konfiguration.

    Laeuft ueber ein Jahr und braucht einen Moment. Gehoert auf Knopfdruck,
    nicht in den Seitenaufbau."""
    return db.abfrage(_sql("anzahlungscodes.sql", cfg), {
        "resort": cfg["property"]["resort"],
        "anzahlung_status": anzahlung_status(cfg),
        "tage": int(tage),
    })


def _resort() -> str:
    """Das Resort fuer Abfragen, die ohne Konfiguration aufgerufen werden."""
    return config.laden()["property"]["resort"]


# Bindvariablen, die eine Zahl erwarten. Beim Abfragentest ist der Wert
# gleichgueltig — WHERE ROWNUM < 1 liefert keine Zeile —, er muss nur passen.
_ZAHLEN_BINDS = {"bill_no", "folio_no", "name_id", "days", "tage", "hoechstens", "invoice_no",
                 "benutzer_id"}


def _bindnamen(sql: str) -> list[str]:
    """Die Bindvariablen einer Abfrage — ohne Kommentare und Textkonstanten,
    sonst hielte man ':MI' in 'HH24:MI' fuer eine."""
    ohne = "\n".join(z.split("--")[0] for z in sql.splitlines())
    ohne = re.sub(r"/\*.*?\*/", "", ohne, flags=re.S)
    ohne = re.sub(r"'[^']*'", "''", ohne)
    return sorted(set(re.findall(r":([a-z_][a-z0-9_]*)", ohne)))


def abfragen_pruefen(cfg: dict) -> list[str]:
    """Passt jede Abfrage der Anwendung zu DIESER OPERA-Datenbank?
    Gibt eine Liste von Befunden zurueck, leer heisst: alles da.

    "Datenbank testen" fragte bisher nur die Oracle-Version ab und meldete
    "Verbindung steht" — auch dann, wenn einer OPERA-Version eine Spalte fehlt,
    die die Anwendung braucht (DOCUMENT_TYPE gibt es etwa im Datenwoerterbuch
    von 2010 noch nicht). Gemerkt haette man es erst beim ersten Einlesen, an
    einem ORA-00904 ohne Zusammenhang.

    Geprueft wird keine gepflegte Spaltenliste, die mit der Zeit veraltet,
    sondern jede Abfrage im Wortlaut, so wie sie spaeter laeuft — eingepackt in
    SELECT * FROM (...) WHERE ROWNUM < 1. Oracle loest beim Parsen jede Tabelle
    und Spalte auf (ORA-00904/00942 kommen dort) und bricht vor der ersten
    Zeile ab.

    Nicht WHERE 1 = 0, obwohl das naeher laege: An der echten Datenbank
    gemessen (30.10.2026) schob Oracle die Bedingung bei udf_uebersicht.sql in
    die Unterabfrage hinein, unter ein Aggregat — gezaehlt wurde trotzdem ueber
    alle 1,1 Mio. Profile, 1,1 s und 228.000 Lesezugriffe je Test. Mit
    ROWNUM < 1 steht COUNT STOPKEY ganz oben: 8 Lesezugriffe. Keine der
    Abfragen benutzt selbst ROWNUM, es kollidiert nichts."""
    p = cfg.get("property") or {}
    befunde: list[str] = []
    for datei in sorted(SQL_DIR.glob("*.sql")):
        name = datei.name
        sql = _sql(name, cfg)
        if "@SPALTE@" in sql:
            # Welches Feld die Abfrage liest, haengt an der Datei: Die Kartei
            # traegt Leitweg-ID und Mailadresse, die Reservierung nur die
            # Mailadresse. Ist keines eingerichtet, laeuft die Abfrage nie.
            if name == "reservierung_udf.sql":
                spalten = [p.get("udf_mail_reservierung")]
            else:
                spalten = [p.get("udf_leitweg"), p.get("udf_mail_profil")]
            spalten = [str(x or "").strip().upper() for x in spalten]
            spalten = [x for x in spalten if x in UDF_SPALTEN]
            if not spalten:
                continue
            sql = sql.replace("@SPALTE@", spalten[0])
        if "@ZAHLUNG_FILTER@" in sql:
            # Ohne die Parametertabelle: Die ist optional (zahlungen_lesen
            # faellt ohne sie zurueck) und wird unten eigens geprueft.
            sql = sql.replace("@ZAHLUNG_FILTER@", zahlung_filter(cfg, parameter=False))
        if name == "invoice_list.sql":
            sql = _mit_anzahlungscodes(_mit_firmenprofilen(
                _mit_udf(sql, p.get("udf_erechnung", "")), cfg), cfg)
        elif name in ("invoice_guard.sql",):
            sql = _mit_anzahlungscodes(sql, cfg)
        elif name == "invoice_suche.sql":
            sql = _mit_firmenprofilen(sql, cfg)
        binds = {b: (0 if b in _ZAHLEN_BINDS else "-") for b in _bindnamen(sql)}
        try:
            db.abfrage(f"SELECT * FROM (\n{sql}\n) WHERE ROWNUM < 1", binds)
        except Exception as e:
            meldung = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
            if name == "benutzer_name.sql" and ("ORA-00942" in meldung or "ORA-01031" in meldung):
                # Optional: Ohne das Recht an APPLICATION$_USER bleibt nur
                # "Erstellt von" ohne Namen; alles andere laeuft. Jeder andere
                # Fehler (etwa ORA-00904, fehlende Spalte) ist ein Befund.
                log.warning("Optional, nicht lesbar: %s: %s", name, meldung)
                continue
            if name == "zahlungscodes_parameter.sql":
                # Optional: Ohne die Tabelle gilt die Nummernliste. Kein
                # Befund, der wie ein Hindernis aussieht.
                log.warning("Optional, nicht lesbar: %s: %s", name, meldung)
                continue
            befunde.append(f"{name}: {meldung}")
    return befunde


def kandidaten(cfg: dict, tage: int | None = None) -> list[dict]:
    """Rechnungen der letzten n Tage samt Kennzeichen. Zeitraum und Obergrenze
    stehen in der Konfiguration und lassen sich beim Einlesen uebersteuern."""
    s = cfg.get("auswahl") or {}
    return alternativname_zeilen(cfg, db.abfrage(_mit_anzahlungscodes(_mit_firmenprofilen(_mit_udf(_sql("invoice_list.sql", cfg),
                              (cfg.get("property") or {}).get("udf_erechnung", "")), cfg), cfg), {
        "days": int(tage if tage is not None else s.get("zeitraum_tage", 30)),
        "resort": cfg["property"]["resort"],
        "leitweg_typ": cfg["property"]["mitgliedschaftstyp_leitweg"],
        "erechnung_typ": cfg["property"].get("mitgliedschaftstyp_erechnung") or "-",
        "hoechstens": int(s.get("hoechstens", 10000)),
        # Der Firmenfilter gehoert in die Abfrage, damit die Obergrenze auf die
        # SINNVOLLEN Zeilen wirkt und nicht auf alle Rechnungen des Hauses.
        "nur_firmen": "J" if (cfg.get("automatik") or {}).get("nur_mit_firmenbezug", True) else "N",
        "anzahlung_status": anzahlung_status(cfg),
    }))


def folio(cfg: dict | None, bill_no: int) -> int | None:
    """Das Folio zu einer Rechnungsnummer — oder None, wenn es sie nicht gibt.

    BILL_NO ist je Resort nicht eindeutig: Interne Umbuchungen verwenden
    Nummern echter Rechnungen wieder. Jede Abfrage je Beleg grenzt deshalb
    zusaetzlich auf dieses Folio ein; welches gemeint ist, entscheidet allein
    invoice_folio.sql."""
    resort = cfg["property"]["resort"] if cfg else _resort()
    zeilen = db.abfrage(_sql("invoice_folio.sql", cfg), {"bill_no": bill_no, "resort": resort})
    return zeilen[0].get("folio_no") if zeilen else None


def pruefung(cfg: dict, bill_no: int) -> dict:
    """Guard: rekonziliieren die Positionen gegen den Kopf?"""
    zeilen = db.abfrage(_mit_anzahlungscodes(_sql("invoice_guard.sql", cfg), cfg),
                        {"bill_no": bill_no, "resort": cfg["property"]["resort"],
                         "folio_no": folio(cfg, bill_no),
                         "anzahlung_status": anzahlung_status(cfg)})
    return zeilen[0] if zeilen else {}


def nachpruefung(cfg: dict, bill_no: int) -> dict | None:
    """Der heutige Stand eines bereits versendeten Belegs — oder None, wenn
    OPERA ihn nicht mehr kennt. Siehe invoice_nachpruefung.sql."""
    folio_no = folio(cfg, bill_no)
    if folio_no is None:
        return None
    zeilen = db.abfrage(_sql("invoice_nachpruefung.sql", cfg),
                        {"bill_no": bill_no, "folio_no": folio_no,
                         "resort": cfg["property"]["resort"],
                         "anzahlung_status": anzahlung_status(cfg)})
    return zeilen[0] if zeilen else None


def empfaenger(bill_no: int) -> list[dict]:
    """Alle E-Mail-Adressen, die zu dieser Rechnung gehoeren."""
    return db.abfrage(_sql("invoice_recipients.sql"), {"bill_no": bill_no, "resort": _resort(),
                                                       "folio_no": folio(None, bill_no)})


def profil(cfg: dict, bill_no: int) -> dict:
    zeilen = db.abfrage(_sql("invoice_profile.sql", cfg), {
        "bill_no": bill_no,
        "resort": cfg["property"]["resort"],
        "folio_no": folio(cfg, bill_no),
        "leitweg_typ": cfg["property"]["mitgliedschaftstyp_leitweg"],
        "erechnung_typ": cfg["property"].get("mitgliedschaftstyp_erechnung") or "-",
    })
    if not zeilen:
        return {}
    z = dict(zeilen[0])
    if z.get("company"):
        basis = z["company"]
        firmenname_voll(z, "company")
        if _vergleich(z.get("name")) == _vergleich(basis):
            z["name"] = z["company"]
    return z


def suchen(cfg: dict, begriff: str) -> list[dict]:
    """Eine bestimmte Rechnung in OPERA finden — nach Rechnungs- oder
    Belegnummer.

    Damit ist auch eine Rechnung erreichbar, die gar nicht in der Arbeitsliste
    steht: weil sie aelter ist als das eingelesene Fenster, weil sie beim
    Einlesen aussortiert wurde oder weil niemand sie je eingelesen hat.

    Nach Namen wird hier NICHT gesucht — das liefe ohne passenden Index auf
    einen vollen Tabellendurchlauf hinaus. Namen findet man in der
    Arbeitsliste."""
    begriff = (begriff or "").strip()
    if not begriff:
        return []
    nur_ziffern = begriff.isdigit() and len(begriff) <= 18
    return alternativname_zeilen(cfg, db.abfrage(_mit_firmenprofilen(_sql("invoice_suche.sql", cfg), cfg), {
        "resort": cfg["property"]["resort"],
        "bill_no": int(begriff) if nur_ziffern else None,
        # INVOICE_NO ist in OPERA eine ZAHL. Als Text gebunden liess ein
        # Begriff wie "RE-1400003" die ganze Suche mit ORA-01722 scheitern.
        "invoice_no": int(begriff) if nur_ziffern else None,
    }))


# Erlaubte benutzerdefinierte Felder. Der Name geht in den Abfragetext, nicht
# als Bindvariable — Oracle laesst Spaltennamen dort nicht zu. Diese Liste ist
# deshalb keine Bequemlichkeit, sondern die Absicherung.
UDF_SPALTEN = {f"UDFC{n:02d}" for n in range(1, 41)}


def udf_feld(name_id, spalte: str) -> str:
    """Ein benutzerdefiniertes Feld der Kartei lesen. Leer, wenn nichts da ist.

    Traeger fuer die Leitweg-ID an der FIRMENkartei. Mitgliedschaften gibt es
    in OPERA nur an der Individualkartei; ein Kennzeichen, das dort liegt, ist
    fuer Firmenrechnungen wertlos."""
    spalte = (spalte or "").strip().upper()
    if not spalte or not name_id:
        return ""
    if spalte not in UDF_SPALTEN:
        log.error("Unzulaessiges benutzerdefiniertes Feld '%s' — erlaubt sind "
                  "UDFC01 bis UDFC40. Es wird nichts gelesen.", spalte)
        return ""
    try:
        zeilen = db.abfrage(_sql("profil_udf.sql").replace("@SPALTE@", spalte),
                            {"name_id": int(name_id)})
    except Exception:
        log.exception("Benutzerdefiniertes Feld %s nicht lesbar (%s)", spalte, name_id)
        return ""
    return (zeilen[0].get("wert") or "").strip() if zeilen else ""


def reservierung_udf(bill_no: int, spalte: str) -> str:
    """Ein benutzerdefiniertes Feld der Reservierung zum Beleg. Leer, wenn
    nichts da ist. Wirft bei einem Lesefehler — der Aufrufer muss 'leer' von
    'nicht lesbar' unterscheiden koennen (siehe ablauf.versandadresse)."""
    spalte = (spalte or "").strip().upper()
    if not spalte:
        return ""
    if spalte not in UDF_SPALTEN:
        raise ValueError(f"Unzulässiges Feld der Reservierung: {spalte}")
    zeilen = db.abfrage(_sql("reservierung_udf.sql").replace("@SPALTE@", spalte),
                        {"bill_no": bill_no, "resort": _resort(), "folio_no": folio(None, bill_no)})
    return (zeilen[0].get("wert") or "").strip() if zeilen else ""


def profil_udf_streng(name_id, spalte: str) -> str:
    """Wie udf_feld, wirft aber bei einem Lesefehler statt leer zu liefern."""
    spalte = (spalte or "").strip().upper()
    if not spalte or not name_id:
        return ""
    if spalte not in UDF_SPALTEN:
        raise ValueError(f"Unzulässiges Feld der Kartei: {spalte}")
    zeilen = db.abfrage(_sql("profil_udf.sql").replace("@SPALTE@", spalte),
                        {"name_id": int(name_id)})
    return (zeilen[0].get("wert") or "").strip() if zeilen else ""


def benutzernamen(cfg: dict, ids) -> dict[int, str]:
    """Voller Name (Rueckfall Login) je OPERA-Benutzer-ID. Eine Abfrage je ID
    ueber den Schluessel APP_USER_ID — im Haus sind es gut zwanzig Ersteller.
    Ist APPLICATION$_USER nicht lesbar, kommt ein leeres Ergebnis zurueck, kein
    Fehler: Am Namen haengt nur die Anzeige, nicht das Einlesen."""
    namen: dict[int, str] = {}
    sql = _sql("benutzer_name.sql", cfg)
    for i in sorted({int(x) for x in ids if x not in (None, "")}):
        try:
            zeilen = db.abfrage(sql, {"benutzer_id": i})
        except Exception as e:
            log.warning("Benutzernamen nicht lesbar (APPLICATION$_USER): %s",
                        str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__)
            break
        if zeilen:
            z = zeilen[0]
            name = " ".join(str(z.get("voller_name") or "").split()) or str(z.get("login") or "").strip()
            if name:
                namen[i] = name
    return namen


def gast_mails(bill_no: int) -> list[dict]:
    """Mailadressen des Gastes an der Reservierung — nur zur Auswahl von Hand."""
    return db.abfrage(_sql("reservierung_gast_mails.sql"),
                      {"bill_no": bill_no, "resort": _resort(), "folio_no": folio(None, bill_no)})


def udf_uebersicht() -> list[dict]:
    """Welche benutzerdefinierten Felder der Firmenkartei sind frei?

    Fuer die Einrichtung: Sie sagt je Feld, ob es an der Firmenkartei sichtbar
    ist, wie es dort beschriftet ist und wie viele Karteien schon einen Wert
    tragen. Beides zaehlt — ein freies Feld, das auf keinem Formular steht,
    kann niemand pflegen, und ein sichtbares mit Werten darin gehoert schon
    jemandem.

    Laeuft ueber alle Firmenkarteien und braucht deshalb einen Moment. Sie
    gehoert auf Knopfdruck, nicht in den Seitenaufbau."""
    zeilen = db.abfrage(_sql("udf_uebersicht.sql"))
    for z in zeilen:
        # Frei ist ein Feld nur, wenn es in KEINER Kartei einen Wert traegt —
        # die Spalte NAME.UDFCnn teilen sich alle Profiltypen. Gemessen am
        # 12.10.2026: zehn Felder waren an Firmenkarteien leer und an
        # Gastkarteien mit bis zu 183.579 Werten belegt.
        gesamt = z.get("belegt_gesamt")
        z["frei"] = not (gesamt if gesamt is not None else z.get("belegt"))
        z["sichtbar"] = str(z.get("sichtbar") or "N").upper() == "Y"
        z["empfohlen"] = z["frei"] and not z.get("beschriftung")
    return zeilen


def profil_name(name_id: int) -> str:
    """Der Name zu einer Profilnummer. Leerer String, wenn nichts zu holen ist.

    Fuer die Pflegeliste: Auf dem Beleg fehlt COMPANY_NAME haeufig, am Profil
    steht der Name trotzdem. Ohne ihn sucht der Empfang nach einer Nummer."""
    try:
        zeilen = db.abfrage(_sql("profil_name.sql"), {"name_id": int(name_id)})
    except Exception:
        log.exception("Profilname nicht lesbar (%s)", name_id)
        return ""
    return (zeilen[0].get("name") or "").strip() if zeilen else ""


def buchungsfirma(bill_no: int) -> dict:
    """Welche Firma haengt an der Reservierung? Nur fuer die Sichtpruefung
    einer einzelnen Rechnung — die Abfrage geht ueber eine grosse View und
    gehoert nicht in die Liste."""
    zeilen = db.abfrage(_sql("invoice_buchungsfirma.sql"), {"bill_no": bill_no, "resort": _resort(),
                                                           "folio_no": folio(None, bill_no)})
    if not zeilen:
        return {}
    z = dict(zeilen[0])
    firmenname_voll(z, "firma_profil", "firma_name2", "firma_name3")
    firmenname_voll(z, "reisebuero", "reisebuero_name2", "reisebuero_name3")
    return z


# BT-10 traegt eine Referenz, keinen Fliesstext. Die Norm setzt keine Grenze,
# die Empfangssysteme schon — und das Quellfeld FOLIO_TEXT1 fasst 2000 Zeichen.
BT10_LAENGE = 80


# Welche Felder der Buchung in BT-127 duerfen. Die Auswahl steht in der
# Konfiguration, weil verschiedene Haeuser verschiedene Felder fuellen — und
# weil das, was hier hereinkommt, an den Kunden geht.
BEMERKUNGSFELDER = {"remark": "bem_remark", "reference": "bem_reference"}

# Der Name EINES FREMDEN GASTES darf nicht auf die Rechnung.
#
# OPERA schreibt in REFERENCE kein Anwenderfeld, sondern ein Systemprotokoll.
# Bei umgeleiteten Buchungen (Routing) steht dort der Name UND die
# Zimmernummer des Gastes, VON DEM die Buchung kam:
#     [NA P.Room] [Routed From Mustermann Erika Of Room 412]
# An echten Daten gemessen: 14,9 % der belegten REFERENCE-Werte tragen
# diesen Baustein. In der Zielmenge waere jede zwoelfte Firmenrechnung
# betroffen.
# Das ist kein Schoenheitsfehler: Auf einer Firmenrechnung stuende der
# Aufenthalt einer anderen, womoeglich voellig unbeteiligten Person.
#
# Der Filter greift fuer JEDES Bemerkungsfeld, nicht nur fuer 'reference' —
# auch ein von Hand in REMARK kopierter Text ist derselbe Personenbezug.
_ROUTING_KLAMMER = re.compile(r"\[[^\]]*Routed\s+From[^\]]*\]", re.IGNORECASE)
_ROUTING_FREI = re.compile(r"Routed\s+From\b.*?(?:\s+Of\s+Room\s+\S+|$)", re.IGNORECASE)

# Zweiter Personenbezug, gefunden am selben Tag: GEWAEHLTE RUFNUMMERN.
#
# Bei Telefonbuchungen ist das "Supplement", das OPERA anzeigt, genau das
# REFERENCE-Feld (View FT_HBCALLS_VIEW: `ft.reference AS supplement`). Und in
# IFC_CALL_HIST — der Bestandstabelle dahinter — traegt praktisch jede
# Zeile eine Ziffernfolge von mindestens fuenf Stellen: die angerufene
# Nummer, im Schnitt 30 Zeichen mit Uhrzeit und Dauer daneben.
#
# Auf einer Firmenrechnung waere das die Telefonverbindung eines Mitarbeiters.
# Verkehrsdaten wiegen schwerer als ein Name. Dieselbe Regel faengt nebenbei
# Kartennummern ab, falls jemand so etwas in eine Bemerkung tippt.
#
# Die Schaerfe haengt am FELD, nicht am Text — die beiden Spalten tragen
# voellig Verschiedenes:
#
#   REFERENCE ist Systemprotokoll. Was dort an Ziffern steht, hat niemand fuer
#   den Kunden geschrieben; bei Telefonbuchungen ist es die gewaehlte Nummer.
#   Ab fuenf Stellen faellt der Wert weg, und es geht nichts verloren.
#
#   REMARK ist das Anwenderfeld — das "Supplement" der Buchungsmaske, am
#   17.09.2026 vom Haus bestaetigt: Auf der gedruckten Rechnung steht dort
#   "Beamer Raum Lissabon / Muster Pharma GmbH". ENTSCHEIDUNG DES HAUSES: Ist das
#   Feld gefuellt, geht es VOLLSTAENDIG auf die XRechnung. Kein Kuerzen, kein
#   Weglassen von Teilen. Der Text ist fuer den Kunden geschrieben, und wer
#   ihn erfasst, weiss, was er tut.
#
#   Dazu passen die Daten: An 90 Tagen trug kein einziger REMARK-Wert einen
#   Routing-Hinweis, und keine Ziffernfolge sah nach Rufnummer oder Karte aus
#   — es sind Gutscheinnummern ("Voucher 09000001") und Abrechnungsnummern
#   ("Abr. CC'S 230626 HP", "030552"). Genau die Angaben, mit denen der Kunde
#   die Position zuordnet.
#
#   None heisst: kein Ziffernfilter. Still gekuerzt wird hier nichts mehr.
#   Bleibt eine Folge von 13 und mehr Ziffern stehen — Kartenlaenge —, haelt
#   die Vorpruefung den Versand an, statt den Text zu veraendern
#   (xml_build.pruefsummen). Sichtbar anhalten ist etwas anderes als
#   heimlich wegnehmen.
_ZIFFERN_AB = {"bem_reference": 5, "bem_remark": None}
_ZIFFERN_VORGABE = 5


def _ohne_personenbezug(wert: str, ziffern_ab: int | None = _ZIFFERN_VORGABE) -> str:
    """Fremde Gastnamen und Rufnummern aus einem Bemerkungstext entfernen.

    Routing-Hinweise werden herausgeschnitten, der Rest bleibt stehen. Was
    danach noch nach Personenbezug aussieht — ein unbekanntes 'Routed From'
    oder eine lange Ziffernfolge — laesst den GANZEN Wert wegfallen. Halb
    bereinigt geht nichts hinaus; im Zweifel lieber keine Bemerkung."""
    sauber = wert
    if "routed from" in wert.lower():
        sauber = _ROUTING_FREI.sub("", _ROUTING_KLAMMER.sub("", wert))
        sauber = re.sub(r"\s{2,}", " ", sauber).strip(" ·-,;")
        if "routed from" in sauber.lower():
            log.warning("Positionsbemerkung enthaelt einen unbekannten Routing-Hinweis "
                        "und faellt ganz weg — sie nennte einen fremden Gast")
            return ""
    if ziffern_ab and re.search(r"\d{%d,}" % ziffern_ab, sauber):
        log.warning("Positionsbemerkung enthaelt eine Ziffernfolge ab %d Stellen und "
                    "faellt ganz weg — das ist keine Angabe fuer den Kunden "
                    "(Rufnummer, Kartennummer)", ziffern_ab)
        return ""
    return sauber


# ZUM VERANSTALTERNAMEN HINTER DEM SCHRAEGSTRICH — bewusst NICHT gefiltert.
#
# Die Bemerkungen der Tagungsbuchungen haben die Form "<Leistung> / <Firma>":
# "Beamer Raum Lissabon / Muster Pharma GmbH". Kurzzeitig wurde der Teil hinter dem
# Schraegstrich entfernt, sobald ein Beleg mehrere verschiedene Namen trug —
# Beleg 1400001 nennt vier (Muster Pharma GmbH, Muster Technik AG, Reisedienst Nord, Beispiel Chemie GmbH), und sein
# Empfaenger ist ein Reisebuero, also keiner von ihnen.
#
# DAS HAUS HAT DAGEGEN ENTSCHIEDEN (17.09.2026): Ist das Supplement-Feld
# gefuellt, geht es vollstaendig auf die Rechnung. Es steht so auch auf der
# gedruckten Rechnung, die der Kunde heute schon bekommt — eine XRechnung, die
# etwas anderes sagt als das Papier, waere das groessere Uebel.
#
# Die Zahlen zum Mitdenken, falls die Frage wiederkommt (eine Installation,
# ueber ein Quartal gemessen):
# 27 Belege mit Schraegstrich, davon 8 mit mehreren verschiedenen Namen;
# 26 der 27 gehen an einen Firmenempfaenger. Wer den Namen nicht auf fremden
# Rechnungen haben will, aendert das am Empfang — in dem Moment, in dem die
# Bemerkung erfasst wird. Die Software soll den erfassten Text nicht
# umschreiben.


def positionsbemerkung(zeilen: list[dict], p: dict) -> None:
    """BT-127 je Position aus den konfigurierten Feldern zusammensetzen.

    Mehrere Felder werden mit ' · ' verbunden, Doppeltes faellt weg: Steht
    dieselbe Check-Nummer in zwei Feldern, soll sie nicht zweimal auf der
    Rechnung stehen."""
    # Nur ein FEHLENDER Eintrag heisst Vorgabe. Eine leere Liste ist der
    # dokumentierte Ausschalter — mit "or" wurde sie wieder zur Vorgabe, und
    # interne Buchungsnotizen gingen an den Kunden.
    #
    # Die Vorgabe ist 'remark' — DAS ist das Feld, das OPERA in der
    # Buchungsmaske "Supplement" nennt. Belegt an Beleg 1400001: vier
    # Buchungen mit trx_code 2920 "Conference Center technical equipment",
    # und in REMARK steht "Beamer Raum Lissabon / <Firma>". Weder REFERENCE
    # (dort nur "CHECK# 1000001 [1]") noch O_TRX_DESC tragen den Text.
    #
    # Die Vorgabe war zwischendurch leer, weil eine 30-Tage-Stichprobe REMARK
    # mit 3,6 % Fuellung und einem "back" als haeufigstem Wert zeigte. Die
    # Stichprobe war der Fehler: In 30 Tagen Firmenrechnungen dominieren
    # Uebernachtungen, und dort ist REMARK fast immer leer. Bei
    # Konferenzbuchungen ist es zu 41 bis 63 % gefuellt — mit Raumnamen,
    # Ausstattung und Leistungsbezeichnungen (Genf, Beamer, Flipchart,
    # Tagungspauschale). Genau der Text, den die Buchhaltung meint, und
    # genau der Unterschied zwischen "technische Ausstattung 230,00" und
    # "Beamer Raum Lissabon".
    roh = p.get("positionsbemerkung")
    gewaehlt = [str(f).strip().lower() for f in (["remark"] if roh is None else roh)]
    unbekannt = [f for f in gewaehlt if f and f not in BEMERKUNGSFELDER]
    if unbekannt:
        log.error("Unbekannte Felder in property.positionsbemerkung: %s — "
                  "moeglich sind %s", ", ".join(unbekannt),
                  ", ".join(sorted(BEMERKUNGSFELDER)))
    for z in zeilen:
        teile: list[str] = []
        for feld in gewaehlt:
            spalte = BEMERKUNGSFELDER.get(feld, "")
            wert = _ohne_personenbezug(str(z.get(spalte) or "").strip(),
                                       _ZIFFERN_AB.get(spalte, _ZIFFERN_VORGABE))
            if wert and wert not in teile:
                teile.append(wert)
        z["bemerkung"] = " · ".join(teile)


# Wie die Positionen auf der Rechnung stehen — docs/14_POSITIONEN.md.
# Entschieden von der Buchhaltung am 14.09.2026: zwei Arten, fuer
# Einzelrechnungen und fuer Gruppen; an der Position Gastname UND Zimmer; die
# Gastnamen duerfen und muessen auf die Rechnung.
#
# A bleibt waehlbar, ist aber keine Vorbelegung. Er ist der Stand vor der
# Entscheidung und der Rueckweg, falls eine gebuendelte Rechnung nicht aufgeht.
POSITIONSARTEN = {
    "B": "Zusammengefasst nach Leistung und Preis",
    "C": "Je Gast und Zimmer",
    "A": "Jede Buchung einzeln",
}


def positionsart_vorschlag(kopf: dict, zeilen: list[dict]) -> tuple[str, str]:
    """Die Vorbelegung: (Art, Begruendung).

    Gruppe heisst hier: Die Buchungen gehoeren zu mehr als einer Reservierung.
    Das ist unabhaengig davon, wie die Gruppe in OPERA angelegt ist, und es
    kostet keine Abfrage — die Zuordnung steht ohnehin an jeder Zeile.

    Zweiter Fall fuer C: ein Gast an den Buchungen, aber keiner am
    Rechnungskopf. Mit B stuende der Name dann nirgends auf der Rechnung."""
    gaeste = {z.get("gast_resv_name_id") for z in zeilen if z.get("gast_resv_name_id")}
    if len(gaeste) > 1:
        return "C", f"{len(gaeste)} Reservierungen auf dem Beleg"
    if not (kopf.get("gastname") or "").strip() \
            and any((z.get("gast_name") or "").strip() for z in zeilen):
        return "C", "am Rechnungskopf steht kein Gast"
    return "B", "ein Gast auf dem Beleg" if gaeste else "kein Gast an den Buchungen"


def _dezimal(wert) -> Decimal:
    try:
        return Decimal(str(wert if wert is not None else 0))
    except Exception:
        return Decimal(0)


def _menge_ausgeben(menge: Decimal):
    """Ganze Mengen als ganze Zahl — im Dokument soll '10' stehen, nicht '10.000'."""
    return int(menge) if menge == menge.to_integral_value() else float(menge)


def _zimmer_ordnung(zimmer: str):
    """Zimmer 9 vor Zimmer 10. Nicht-numerische Zimmer (Masterkonten, 'PM')
    ans Ende."""
    zimmer = (zimmer or "").strip()
    return (0, int(zimmer), "") if zimmer.isdigit() else (1, 0, zimmer)


def _gastbemerkung(zimmer: str, gast: str) -> str:
    teile = []
    if (zimmer or "").strip():
        teile.append(f"Zi. {zimmer.strip()}")
    if (gast or "").strip():
        teile.append(gast.strip())
    return " · ".join(teile)


def ohne_betrag(zeile: dict) -> bool:
    """Traegt diese Position weder netto noch brutto einen Betrag?

    Das sind die Paketbestandteile: OPERA bucht eine Pauschale als Huelle plus
    ihre Bestandteile, und die Bestandteile, deren Erloes schon in der Huelle
    steckt, stehen mit 0,00 da. Sie tragen nichts zur Rechnung bei.

    NETTO UND BRUTTO MUESSEN BEIDE NULL SEIN. Nur auf das Brutto zu sehen
    waere falsch: Die Steuerzeilen (Codes 71xx) fuehren einen Nettobetrag und
    kein Brutto — wer die wegwirft, verliert echtes Geld."""
    return _zahl(zeile.get("lineextensionamountnet")) == 0 \
        and _zahl(zeile.get("lineextensionamount")) == 0


def positionen_buendeln(zeilen: list[dict], art: str) -> list[dict]:
    """Die Buchungen zu Positionen zusammenfassen.

      B  je Umsatzcode, Steuersatz und Einzelpreis
      C  zusaetzlich je Gast (Reservierung); Zimmer und Name in BT-127,
         Aufenthalt in BT-134/135
      A  unveraendert — jede Buchung eine Position

    Zusammengefasst wird nur, was denselben BRUTTOpreis auf den Cent traegt:
    PEPPOL-EN16931-R120 rechnet Menge mal Einzelpreis nach, und ein
    Durchschnittspreis geht dabei nicht auf (1.026,27 / 5 = 205,25, mal 5 =
    1.026,25). Summiert werden die UNGERUNDETEN Betraege aus OPERA; gerundet
    wird wie bisher erst in xml_build._normalisieren. Die Summe der Positionen
    ist damit dieselbe wie ohne Buendelung, und die Gegenprobe gegen die
    Steuergruppen aus OPERA prueft unveraendert.

    Heben sich Buchungen auf (Buchung und Storno desselben Preises), faellt die
    Position weg. Ergibt eine Gruppe die Menge null bei einem Betrag, wird sie
    nicht zusammengefasst: Ihre Buchungen stehen dann einzeln da, wie unter A.
    Eine Position, die sich nicht nachrechnen laesst, waere schlimmer als eine
    laengere Rechnung."""
    if art not in ("B", "C"):
        return zeilen
    gruppen: dict[tuple, list[dict]] = {}
    for nr, z in enumerate(zeilen):
        # Menge 0 hat KEINEN Stueckpreis: invoice_lines.sql bildet ihn als
        # ROUND(brutto / NULLIF(menge, 0)), und das ist bei Menge 0 NULL.
        # Solche Buchungen landen deshalb im Zweig "einzeln" und werden nie
        # zusammengefasst — auch nicht miteinander.
        #
        # Hier stand frueher, eine Gruppe mit Menge null und Betrag null
        # "faellt weg". Das stimmte nicht: Der Zweig, der sie entfernt haette,
        # ist fuer sie unerreichbar, weil der fehlende Preis vorher greift. An
        # einer Gruppenrechnung standen so zehn gleich benannte Zeilen
        # "1 x 0,00" nebeneinander. Betragslose Buchungen werden jetzt in
        # ablauf.rechnungsdaten() ausgesondert, bevor sie hierher kommen —
        # diese Funktion sieht nur noch Positionen mit Betrag.
        preis = z.get("bruttopreis")
        if preis is None:
            schluessel: tuple = ("einzeln", nr)
        else:
            schluessel = (
                z.get("gast_resv_name_id") if art == "C" else None,
                # Das Zimmer gehoert mit in den Schluessel: Zieht ein Gast um,
                # traegt EINE Reservierung Buchungen aus zwei Zimmern, und die
                # Position nennte sonst nur das erste.
                str(z.get("gast_zimmer") or "") if art == "C" else None,
                str(z.get("itemcode") or ""),
                str(z.get("classifiedtaxcategoryid") or ""),
                # Normalisiert: 7, 7.0 und Decimal('7.00') sind derselbe Satz.
                (None if z.get("classifiedtaxcategorypercent") is None
                 else _dezimal(z.get("classifiedtaxcategorypercent")).normalize()),
                _dezimal(preis),
            )
        gruppen.setdefault(schluessel, []).append(z)

    aus: list[dict] = []
    for schluessel, teil in gruppen.items():
        # Die Spanne der tatsaechlich berechneten Tage dieser Buchungen.
        # Ein Storno nach der Abreise (negativ) dehnt den Zeitraum nicht —
        # auch nicht, wenn er mit den Buchungen desselben Artikels gebuendelt
        # wird. Nur wenn die Gruppe ganz aus Gutschriften besteht, zaehlt er.
        tage = sorted(str(z["leistungsdatum"]) for z in teil
                      if z.get("leistungsdatum") and _dezimal(z.get("lineextensionamountnet")) >= 0) \
            or sorted(str(z["leistungsdatum"]) for z in teil if z.get("leistungsdatum"))
        menge = sum((_dezimal(z.get("invoicedquantity")) for z in teil), Decimal(0))
        netto = sum((_dezimal(z.get("lineextensionamountnet")) for z in teil), Decimal(0))
        brutto = sum((_dezimal(z.get("lineextensionamount")) for z in teil), Decimal(0))
        if schluessel[0] == "einzeln" or len(teil) == 1:
            neu = [dict(z, buchungen=1,
                        leistung_von=z.get("leistungsdatum"), leistung_bis=z.get("leistungsdatum"))
                   for z in teil]
        elif menge == 0 and netto == 0 and brutto == 0:
            continue                      # Buchung und Storno heben sich auf
        elif menge == 0:
            # Menge null bei einem Betrag laesst sich nicht nachrechnen.
            # (Betrag null bei einer Menge schon: 5 x 0,00 = 0,00 — das sind
            # die Inklusivleistungen, und gerade die sollen zusammengehen.)
            neu = [dict(z, buchungen=1,
                        leistung_von=z.get("leistungsdatum"), leistung_bis=z.get("leistungsdatum"))
                   for z in teil]
        else:
            erste = teil[0]
            bemerkungen: list[str] = []
            for z in teil:
                b = (z.get("bemerkung") or "").strip()
                if b and b not in bemerkungen:
                    bemerkungen.append(b)
            neu = [dict(erste,
                        invoicedquantity=_menge_ausgeben(menge),
                        lineextensionamountnet=float(netto),
                        lineextensionamount=float(brutto),
                        priceamount=None,
                        bemerkung=" · ".join(bemerkungen),
                        buchungen=len(teil),
                        # Ein Satz aus dem Betrag in der Gruppe bleibt sichtbar
                        # (xml_build.pruefsummen haelt ohne Gegenprobe an).
                        satz_aus_betrag=any(z.get("satz_aus_betrag") for z in teil),
                        leistung_von=tage[0] if tage else None,
                        leistung_bis=tage[-1] if tage else None)]
        for z in neu:
            if art == "C":
                gast = _gastbemerkung(z.get("gast_zimmer"), z.get("gast_name"))
                # Fuer den Fall, dass die Position zum Abschlag wird
                # (xml_build._normalisieren): Dort gibt es keine Note, der Gast
                # geht in den Grund.
                if gast:
                    z["gast_kennung"] = gast
                eigene = (z.get("bemerkung") or "").strip()
                z["bemerkung"] = " · ".join(t for t in (gast, eigene) if t)
                # Der Zeitraum der Position ist die Spanne der BERECHNETEN Tage
                # (Buchungsdatum). Vorher stand dort der ganze Aufenthalt der
                # Reservierung — bei einem Masterkonto oder einer Dauerbuchung
                # ueber Monate, und der Rechnungszeitraum wurde entsprechend
                # aufgeweitet. Nur ohne Buchungsdatum gilt der Aufenthalt.
                beginn = z.get("leistung_von") or z.get("gast_beginn")
                ende = z.get("leistung_bis") or z.get("gast_ende")
                # BR-30: Ende nicht vor dem Beginn. Ein unvollstaendiger
                # Zeitraum bleibt ganz weg.
                if beginn and ende and str(beginn) <= str(ende):
                    z["zeitraum_beginn"], z["zeitraum_ende"] = beginn, ende
            aus.append(z)
    if art == "C":
        aus.sort(key=lambda z: (_zimmer_ordnung(z.get("gast_zimmer")),
                                (z.get("gast_name") or ""),
                                str(z.get("gast_resv_name_id") or "")))
    return aus


def rechnungszeitraum(kopf: dict, zeilen: list[dict]) -> None:
    """BT-73/74: erster bis letzter Buchungstag der LEISTUNGEN auf der
    Rechnung, nicht Anreise bis Abreise (Vorgabe des Hauses, 04.12.2026, wie
    in Suite8-Slim 2.4.21). Zahlungen stehen nicht in den Positionen und
    zaehlen damit ohnehin nicht; Auslagen (Paid-Out) sind Positionen und
    zaehlen mit.

    - Negative Positionen (Storno nach der Abreise, Rabatt) werden zu
      Abschlaegen ohne eigenen Zeitraum und dehnen den Zeitraum nicht. Nur
      wenn ALLES negativ ist (reine Gutschrift), zaehlen sie.
    - Ohne jeden Buchungstag bleibt der Aufenthalt stehen.
    - PEPPOL-EN16931-R110/R111 (fatal): Jeder Positionszeitraum (BT-134/135)
      muss im Rechnungszeitraum liegen. Wo eine Position mangels Buchungstag
      den Aufenthalt traegt, wird der Kopf deshalb darauf erweitert.

    Die Gastzeile in BT-22 bleibt davon unberuehrt; sie ist vorher gebaut und
    nennt den Aufenthalt des Gastes am Kopf. Vorher (bis 1.5.4) wurde der
    Aufenthalt nur erweitert, ausser bei einem Pseudozimmer (PM-Konto) — dort
    galt diese Regel schon."""
    # Dieselbe Regel wie xml_build._normalisieren: gerundetes Netto, leer = 0.
    # Was dort Position bleibt, muss hier mitzaehlen (R110/R111).
    def bleibt_position(z) -> bool:
        return _dezimal(z.get("lineextensionamountnet") or 0).quantize(Decimal("0.01")) >= 0
    positiv = [z for z in zeilen if bleibt_position(z)]
    basis = positiv if positiv else list(zeilen)
    # Art A buendelt nicht und traegt nur das Buchungsdatum.
    von = [str(z.get("leistung_von") or z.get("zeitraum_beginn") or z.get("leistungsdatum"))
           for z in basis if z.get("leistung_von") or z.get("zeitraum_beginn") or z.get("leistungsdatum")]
    bis = [str(z.get("leistung_bis") or z.get("zeitraum_ende") or z.get("leistungsdatum"))
           for z in basis if z.get("leistung_bis") or z.get("zeitraum_ende") or z.get("leistungsdatum")]
    if von and bis and min(von) <= max(bis):
        beginn, ende = min(von), max(bis)
    else:
        beginn = str(kopf["startdate"]) if kopf.get("startdate") else None
        ende = str(kopf["enddate"]) if kopf.get("enddate") else None
    for z in basis:
        if z.get("zeitraum_beginn") and z.get("zeitraum_ende"):
            beginn = min(filter(None, (beginn, str(z["zeitraum_beginn"]))))
            ende = max(filter(None, (ende, str(z["zeitraum_ende"]))))
    if beginn and ende:
        kopf["startdate"], kopf["enddate"] = beginn, ende


# Frueherer Name, falls ihn noch jemand ruft.
rechnungszeitraum_erweitern = rechnungszeitraum


def gastzeile(kopf: dict, p: dict) -> dict:
    """BT-22: die Zeile, die sagt, WER im Haus war.

    Eine Firmenrechnung ueber eine Uebernachtung nennt sonst den Zahler, den
    Zeitraum und die Positionen — aber nicht den Gast. Die Buchhaltung des
    Kunden kann sie damit keiner Reise und keinem Mitarbeiter zuordnen; auf der
    Papierrechnung aus OPERA steht der Gast oben.

    Der Text ist eine Vorlage mit Platzhaltern, weil verschiedene Haeuser dort
    Verschiedenes wollen. Fehlt der Gastname — bei Gruppen haengt keiner an der
    Reservierung —, faellt die Zeile ganz weg. 'Gast: None' waere schlimmer als
    keine Zeile."""
    vorlage = (p.get("gastzeile") or "").strip()
    gast = (kopf.get("gastname") or "").strip()
    if not vorlage or not gast:
        return kopf
    try:
        zeile = vorlage.format(
            gast=gast,
            zimmer=(kopf.get("zimmer") or "").strip(),
            anreise=kopf.get("startdate") or "",
            abreise=kopf.get("enddate") or "",
        ).strip()
    except (KeyError, IndexError, ValueError, AttributeError, TypeError) as e:
        # Eine vertippte Vorlage darf nicht JEDE Rechnung unbaubar machen.
        log.error("property.gastzeile nicht fuellbar (%s) — die Gastzeile entfaellt", e)
        return kopf
    # Gemerkt, damit die Zeile bei einer Gruppenrechnung wieder heraus kann
    # (ablauf.rechnungsdaten): Dort nennte sie nur den Gast der Kopfreservierung.
    kopf["gastzeile_text"] = zeile
    # Ein vorhandener Hinweis bleibt stehen; BT-22 gibt es nur einmal.
    vorher = (kopf.get("note") or "").strip()
    kopf["note"] = f"{vorher} · {zeile}" if vorher else zeile
    return kopf


# Eine Leitweg-ID ist aufgebaut als Grobadressierung, optionale
# Feinadressierung und zweistellige Pruefziffer, getrennt durch Bindestriche,
# hoechstens 46 Zeichen. Bis 1.5.3 sperrte das alles andere aus dem Feld der
# Firmenkartei; seit 1.5.4 darf dort auch eine gewoehnliche Kaeuferreferenz
# stehen. Das Muster entscheidet nur noch, wie die Herkunft angezeigt wird.
LEITWEG_MUSTER = re.compile(r"^\d{2,12}(-[0-9A-Za-z]{1,30})?-\d{2}$")


def leitweg_pruefen(wert: str) -> tuple[bool, str]:
    """Sieht der Wert aus wie eine Leitweg-ID? (ja/nein, Begruendung)"""
    wert = (wert or "").strip()
    if not wert:
        return False, "leer"
    if len(wert) > 46:
        return False, f"{len(wert)} Zeichen — eine Leitweg-ID hat hoechstens 46"
    if not LEITWEG_MUSTER.match(wert):
        return False, ("passt nicht zum Aufbau einer Leitweg-ID "
                       "(Grobadressierung-[Feinadressierung-]Pruefziffer)")
    return True, ""


def _leitweg_bewerten(kopf: dict, bt10: str) -> None:
    """Eine Stelle fuer alle Leitweg-Vermerke (seit 1.7.1), egal aus welcher
    Stufe BT-10 kam. Angehalten wird (Vermerk, den pruefsummen meldet):
    - eine Mitgliedschaft vom Leitweg-Typ — ausdruecklich als Leitweg-ID
      gefuehrt —, die nicht BT-10 ist (verdraengt) oder BT-10 ist, aber Aufbau
      oder Pruefziffer nicht stimmen;
    - eine echte Leitweg-ID aus dem freien Kartei-Feld, die nicht BT-10 ist.
    Nur ein Hinweis: ein Wert im freien Kartei-Feld, der bloss wie eine
    Leitweg-ID aussieht (Kostenstelle), und nicht BT-10 ist."""
    lw = kuerzen(kopf.get("leitweg_id_vorhanden"))[0]
    if not lw:
        return
    echt = leitweg_echt(lw)
    mitgliedschaft = not kopf.get("leitweg_aus_kartei")
    # Genau verglichen, auch in der Gross-/Kleinschreibung: Ob Plattformen und
    # Buchhaltungen "test" und "TEST" gleich behandeln, ist nicht belegt. Weicht
    # nur die Schreibweise ab, haelt die Rechnung an — ein Mensch entscheidet.
    b = kuerzen(bt10)[0]
    # Woher BT-10 kam — kaeuferreferenz setzt die Herkunft vor dem Aufruf.
    herkunft = kopf.get("buyerreference_quelle") or "eine vorrangige Stufe der Käuferreferenz"
    if lw != b:
        if echt or mitgliedschaft:
            if not echt:
                zusatz = (f" Achtung: {_leitweg_mangel(lw)} — nicht einfach übernehmen, sondern "
                          "die richtige Leitweg-ID beim Kunden erfragen.")
            elif lw.isascii() and b.isascii() and lw.lower() == b.lower():
                zusatz = (" Die beiden Werte unterscheiden sich nur in der Groß-/Kleinschreibung — "
                          "bitte die richtige Schreibweise beim Kunden erfragen.")
            else:
                zusatz = ""
            kopf["leitweg_verdraengt"] = (
                f"Am Profil steht als Leitweg-ID „{lw}“.{zusatz} Als BT-10 geht aber „{bt10}“ "
                f"hinaus — Herkunft: {herkunft}. Ist der Kunde eine Behörde, braucht sie die "
                "Leitweg-ID: dann hier von Hand die Leitweg-ID eintragen; soll „"
                f"{bt10}“ hinausgehen, diesen Wert von Hand übernehmen. Bis BT-10 von Hand "
                "eingetragen ist, wird die Rechnung nicht versendet — auch nicht von Hand.")
        else:
            kopf["leitweg_verdacht_bestellnr"] = (
                f"Am Profil steht „{lw}“ — {_leitweg_mangel(lw)}. Als BT-10 geht „{bt10}“ hinaus — "
                f"Herkunft: {herkunft}. Für eine Behörde die richtige Leitweg-ID hier von Hand "
                "eintragen.")
    elif mitgliedschaft and not echt:
        kopf["leitweg_ungueltig"] = (
            f"„{lw}“ ist am Profil als Leitweg-ID geführt, aber {_leitweg_mangel(lw)}. Eine "
            "Behörde weist die Rechnung damit ab. Bitte die Mitgliedschaft am Profil korrigieren "
            "oder hier von Hand die richtige Leitweg-ID eintragen; bis dahin wird die Rechnung "
            "nicht versendet.")


def _leitweg_mangel(wert) -> str:
    """Warum ein Wert keine echte Leitweg-ID ist — fuer Hinweistexte."""
    if not leitweg_pruefen(wert)[0]:
        return "der Aufbau passt nicht zu einer Leitweg-ID"
    return "die Prüfziffer passt nicht zu einer Leitweg-ID"


def leitweg_echt(wert) -> bool:
    """Aufbau UND Pruefziffer einer Leitweg-ID stimmen (MOD 97-10 nach
    ISO/IEC 7064 ueber alles vor der Pruefziffer, Buchstaben A=10 … Z=35).
    leitweg_pruefen sieht nur auf den Aufbau — "4711-01" oder "2026-12"
    bestehen den, sind aber Kostenstellen oder Daten. Wo eine Rechnung
    angehalten wird, muss es eine echte Leitweg-ID sein."""
    wert = (wert or "").strip()
    if not leitweg_pruefen(wert)[0]:
        return False
    rumpf, pruef = wert.rsplit("-", 1)
    try:
        zahl = int("".join(str(int(z, 36)) for z in rumpf.replace("-", "")) + "00")
    except ValueError:
        return False
    return int(pruef) == 98 - zahl % 97


def kuerzen(wert) -> tuple[str, int]:
    """BT-10 auf Referenzlaenge bringen. Gibt (Wert, urspruengliche Laenge)
    zurueck; die Laenge ist 0, wenn nichts gekuerzt wurde.

    Eigene Funktion, weil dieselbe Regel fuer zwei Wege gilt: das Feld an der
    Reservierung und die Eingabe von Hand. Gaelte sie nur fuer einen, waere
    ausgerechnet der Weg ungeprueft, den ein Mensch benutzt."""
    roh = " ".join(str(wert or "").split())
    return roh[:BT10_LAENGE].strip(), len(roh) if len(roh) > BT10_LAENGE else 0


# Der Beispielwert, der bis 06.11.2026 in config/app.example.json stand. Er ist
# in bestehende Installationen gewandert und zeigte dort "Musterhotel Berlin"
# oben links, obwohl niemand ihn eingetragen hatte. Er gilt als nicht gesetzt.
BEISPIEL_HAUSNAMEN = {"Musterhotel Berlin"}


def eigener_hausname(p: dict) -> str:
    """Der eingetragene Name, ohne den alten Beispielwert. Leer: nicht gesetzt."""
    wert = (p.get("haus") or "").strip()
    return "" if wert in BEISPIEL_HAUSNAMEN else wert


def hausname(p: dict, aus_opera: str = "") -> str:
    """DER Name des Hauses fuer Oberflaeche und BT-10-Vorlage: der in der
    Konfiguration eingetragene (property.haus), sonst der aus OPERA, sonst das
    Resortkuerzel.

    Vorher gab es zwei Namen nebeneinander — {haus} aus der Konfiguration und
    {hotel} aus OPERA —, und welcher wo stand, war nicht zu sehen. Jetzt ist es
    einer: Bleibt das Feld leer, folgt er OPERA; wer einen anderen will,
    traegt ihn ein. Der Verkaeufer in der Rechnung (BT-27/28) kommt davon
    unberuehrt immer aus OPERA."""
    return (eigener_hausname(p) or (aus_opera or "").strip()
            or (p.get("resort") or "").strip())


# Platzhalter der BT-10-Vorlage, mit Beschreibung fuer die Konfigurationsseite.
# {hotel} und {haus} sind derselbe Name, siehe hausname(); {haus} bleibt, damit
# bestehende Vorlagen weiter gelten.
VORLAGE_PLATZHALTER = {
    "hotel": "Name des Hauses (eingetragen, sonst aus OPERA)",
    "haus": "dasselbe wie {hotel}",
    "reservierungsnummer": "Reservierungsnummer (Confirmation No.)",
    "rechnungsnummer": "Rechnungsnummer",
    "debitor": "Debitorennummer",
    "kunde": "Name des Rechnungsempfängers",
}
# Namen des Hauses zaehlen nicht als Wert: Eine Kaeuferreferenz, die nur sagt,
# welches Hotel sie ausgestellt hat, sagt dem Empfaenger nichts — das steht
# ohnehin als Verkaeufer in der Rechnung.
_NUR_RAHMEN = {"haus", "hotel"}


def vorlage_pruefen(vorlage: str) -> str:
    """Fehlertext fuer eine BT-10-Vorlage, leer wenn sie taugt. Fuer das
    Speichern der Konfiguration: Eine fehlerhafte Vorlage griffe sonst nie,
    und niemand saehe warum — nur das Protokoll."""
    vorlage = (vorlage or "").strip()
    if not vorlage:
        return ""
    try:
        benutzt = {name for _, name, _, _ in Formatter().parse(vorlage) if name is not None}
    except ValueError as e:
        return f"fehlerhafte Klammern ({e})"
    if "" in benutzt:
        return "leere Klammern {} — bitte einen Platzhalter hineinschreiben"
    unbekannt = benutzt - set(VORLAGE_PLATZHALTER)
    if unbekannt:
        return (f"unbekannter Platzhalter {', '.join('{' + u + '}' for u in sorted(unbekannt))} — "
                f"möglich sind {', '.join('{' + n + '}' for n in VORLAGE_PLATZHALTER)}")
    if not benutzt - _NUR_RAHMEN:
        return ("die Vorlage braucht mindestens eine Nummer oder den Kunden — "
                "nur der Hotelname sagt dem Empfänger nichts")
    return ""


def _vorlage_fuellen(vorlage: str, kopf: dict, p: dict, bill_no: int) -> str:
    """Die Vorlage fuer BT-10 fuellen. Leerer String heisst: nicht verwendbar.

    Fehlt einer der benutzten Werte, wird die Vorlage NICHT genommen — sonst
    stuende auf der Rechnung "… ReservNr.:" ohne Nummer, und das sieht aus wie
    ein Wert. Der Name des Hauses zaehlt dabei nicht als Wert (_NUR_RAHMEN);
    welcher Name es ist, sagt hausname()."""
    if not vorlage:
        return ""
    haus = hausname(p, str(kopf.get("suppliername") or ""))
    werte = {
        "hotel": haus,
        "haus": haus,
        "reservierungsnummer": str(kopf.get("reservierungsnummer") or "").strip(),
        "rechnungsnummer": str(bill_no or "").strip(),
        "debitor": str(kopf.get("debitorennummer") or "").strip(),
        "kunde": str(kopf.get("customername") or "").strip(),
    }
    try:
        benutzt = {name for _, name, _, _ in Formatter().parse(vorlage) if name}
    except ValueError as e:
        log.error("buyerreference_vorlage ist fehlerhaft (%s)", e)
        return ""
    unbekannt = benutzt - set(werte)
    if unbekannt:
        log.error("Unbekannte Platzhalter in buyerreference_vorlage: %s — "
                  "moeglich sind %s", ", ".join(sorted(unbekannt)),
                  ", ".join(sorted(werte)))
        return ""
    # ALLE benutzten Werte muessen da sein, nicht nur einer: Aus
    # "{kunde} / {debitor}" wurde sonst "Firma GmbH / " — ein halber Wert, der
    # wie ein ganzer aussieht.
    if not benutzt or any(not werte[n] for n in benutzt if n not in _NUR_RAHMEN) \
            or not benutzt - _NUR_RAHMEN:
        return ""
    try:
        return vorlage.format(**werte).strip()
    except (KeyError, IndexError, ValueError, AttributeError, TypeError) as e:
        log.error("buyerreference_vorlage nicht fuellbar (%s)", e)
        return ""


def kaeuferreferenz(kopf: dict, p: dict, bill_no: int) -> dict:
    """Setzt BT-10 und haelt fest, woher der Wert stammt.

    BR-DE-15 macht BT-10 zur Pflicht, aber eine Leitweg-ID hat nur die
    oeffentliche Verwaltung — bei gewoehnlichen Firmenkunden ist das Feld
    regelmaessig leer, und ein Ersatzwert ist zulaessig. Welcher, ist eine
    fachliche Entscheidung und steht deshalb in der Konfiguration.

    Die Herkunft wird mitgefuehrt: Ein Ersatzwert soll in der Oberflaeche
    sichtbar sein und nicht als echte Referenz des Kaeufers durchgehen.

    Eigene Funktion, damit der Test genau DIESE Kaskade aufrufen kann. Vorher
    baute er sie nach und prueft dann seinen eigenen Nachbau — er waere gruen
    geblieben, egal was hier steht."""
    def norm(wert) -> str:
        return " ".join(str(wert or "").split())

    def gleich(feld: str) -> bool:
        # Wie BT-10 selbst: Leerraum zusammengezogen und auf Referenzlaenge
        # gekuerzt — sonst fiele ein nachgeholter, gekuerzter Wert durch.
        wert = kuerzen(kopf.get(feld))[0]
        return bool(wert) and wert == kuerzen(kopf["buyerreference"])[0]

    # Nur Leerraum zaehlt als leer — sonst ginge " " als BT-10 hinaus. Oracles
    # TRIM nimmt nur Leerzeichen; ein FOLIO_TEXT1 aus Zeilenumbruch, Tab oder
    # geschuetztem Leerzeichen gewinnt dort die Kette. Dann hier die folgenden
    # Stufen der Abfrage nachholen — in DERSELBEN Reihenfolge —, statt gleich
    # auf den Ersatzwert zu fallen und eine Leitweg-ID zu verlieren.
    if isinstance(kopf.get("buyerreference"), str) and not kopf["buyerreference"].strip():
        kopf["buyerreference"] = None
        for _feld in ("leitweg_id_vorhanden", "erechnung_referenz", "externe_referenz", "kundenreferenz"):
            _w = str(kopf.get(_feld) or "").strip()
            if _w:
                kopf["buyerreference"], _g = kuerzen(_w)
                if _g:
                    kopf["buyerreference_gekuerzt"] = _g
                break
    if kopf.get("buyerreference"):
        # FOLIO_TEXT1 ist VARCHAR2(2000) und nimmt ganze Absaetze an. Was der
        # Empfang dort eintraegt, ist als Kaeuferreferenz gedacht, kann aber
        # ein Satz sein. Gekuerzt wird deshalb hier — und der Umstand wird
        # vermerkt, denn ein stillschweigend abgeschnittener Wert waere
        # schlimmer als ein zu langer: Er sieht aus wie eine gueltige Referenz.
        if gleich("buyer_reference1"):
            kopf["buyerreference"], gekuerzt = kuerzen(kopf["buyerreference"])
            kopf["buyerreference_quelle"] = "Bestellnr. aus der Reservierung"
            if gekuerzt:
                kopf["buyerreference_gekuerzt"] = gekuerzt
        elif gleich("leitweg_id_vorhanden"):
            _lw = norm(kopf["leitweg_id_vorhanden"])
            if leitweg_echt(_lw):
                kopf["buyerreference_quelle"] = "Leitweg-ID"
            elif kopf.get("leitweg_aus_kartei"):
                # Freies Feld: darf eine Kostenstelle tragen, die nur so aussieht.
                kopf["buyerreference_quelle"] = (
                    f"Feld {(p.get('udf_leitweg') or '').upper()} der Firmenkartei "
                    "(Käuferreferenz; Aufbau wie eine Leitweg-ID, Prüfziffer passt nicht)")
            else:
                kopf["buyerreference_quelle"] = "Leitweg-ID (bitte prüfen)"
        elif gleich("kartei_referenz"):
            kopf["buyerreference_quelle"] = (
                f"Feld {(p.get('udf_leitweg') or '').upper()} der Firmenkartei "
                "(Käuferreferenz, kein Aufbau einer Leitweg-ID)")
        elif gleich("erechnung_referenz"):
            kopf["buyerreference_quelle"] = "vereinbarte Referenz (E-Rechnungs-Kennzeichnung am Profil)"
        elif gleich("reservierungsnummer"):
            # Unsere Nummer, nicht seine — deshalb ausdruecklich als Ersatzwert.
            kopf["buyerreference_quelle"] = "Ersatzwert: Reservierungsnummer"
        elif gleich("externe_referenz"):
            kopf["buyerreference_quelle"] = "externe Referenz der Reservierung"
        elif gleich("kundenreferenz"):
            kopf["buyerreference_quelle"] = "Custom Ref. der Reservierung"
        else:
            kopf["buyerreference_quelle"] = "am Profil hinterlegte Referenz"
        # Leerraum am Rand oder doppelt (etwa aus einer Mitgliedschaftsnummer)
        # gehoert nicht in BT-10.
        kopf["buyerreference"] = norm(kopf["buyerreference"])
        _leitweg_bewerten(kopf, kopf["buyerreference"])
    else:
        # Eine Vorlage gewinnt gegen die feste Auswahl: BT-10 ist FREITEXT, nicht
        # numerisch. Die Norm verlangt nur, dass das Feld gefuellt ist
        # (BR-DE-15); Ziffern schreibt sie nirgends vor. Damit kann jedes Haus
        # den Satz hinschreiben, an dem sein Kunde die Rechnung wiedererkennt.
        vorlage = (p.get("buyerreference_vorlage") or "").strip()
        wert = _vorlage_fuellen(vorlage, kopf, p, bill_no)
        if wert:
            kopf["buyerreference"], gekuerzt = kuerzen(wert)
            kopf["buyerreference_quelle"] = "Ersatzwert: Vorlage des Hauses"
            if gekuerzt:
                kopf["buyerreference_gekuerzt"] = gekuerzt
            return kopf
        ersatz = (p.get("buyerreference_ersatz") or "reservierungsnummer").lower()
        # ACCOUNT_NO ist die Debitorennummer der Buchhaltung, ACCOUNT_CODE nur
        # der interne Schluessel der Tabelle — der stand hier bisher.
        if ersatz == "debitorennummer" and kopf.get("debitorennummer"):
            kopf["buyerreference"] = f"Debitor {kopf['debitorennummer']}"
            kopf["buyerreference_quelle"] = "Ersatzwert: Debitorennummer"
        elif ersatz == "kundenname" and kopf.get("customername"):
            kopf["buyerreference"] = kopf["customername"]
            kopf["buyerreference_quelle"] = "Ersatzwert: Kundenname"
        elif ersatz == "reservierungsnummer" and kopf.get("reservierungsnummer"):
            kopf["buyerreference"] = str(kopf["reservierungsnummer"])
            kopf["buyerreference_quelle"] = "Ersatzwert: Reservierungsnummer"
        else:
            kopf["buyerreference"] = str(bill_no)
            kopf["buyerreference_quelle"] = "Ersatzwert: Rechnungsnummer"
    return kopf


def hauskontakt(kopf: dict, p: dict) -> dict:
    """Telefon und E-Mail des Hauses (BT-42, BT-43; die E-Mail auch als
    elektronische Adresse des Verkaeufers, BT-34).

    Die KONFIGURATION geht vor, OPERA ist der Rueckfall. Entscheidung des
    Hauses vom 14.09.2026. In OPERA steht am Resort die allgemeine Nummer und
    Adresse der Rezeption; Rueckfragen zu einer Rechnung gehoeren an die
    Buchhaltung, und genau die traegt die Konfiguration. Vorher war es
    umgekehrt: Ein gepflegter Eintrag in der Konfiguration wirkte nur, solange
    OPERA leer war — also praktisch nie."""
    telefon = str(p.get("kontakt_telefon") or "").strip()
    email = str(p.get("kontakt_email") or "").strip()
    kopf["suppliercontacttelephone"] = telefon or kopf.get("suppliercontacttelephone") or None
    kopf["suppliercontactelectronicmail"] = email or kopf.get("suppliercontactelectronicmail") or None
    return kopf


def verrechnungszeile(abzug: dict) -> dict:
    """Eine Position des Verrechnungsbelegs aus einem Abzug je Satz."""
    netto = round(_zahl(abzug.get("netto")), 2)
    grund = str(abzug.get("grund") or "Anzahlungsrechnung")
    return {"itemname": grund.replace("Abzüglich", "Verrechnung", 1), "itemcode": "",
            "invoicedquantity": 1, "lineextensionamountnet": netto,
            "lineextensionamount": round(netto + _zahl(abzug.get("steuer")), 2),
            "priceamount": netto,
            "classifiedtaxcategoryid": abzug.get("taxcategoryid") or "S",
            "classifiedtaxcategorypercent": abzug.get("taxcategorypercent") or 0}


# Umsatzsteuersaetze, die saetze_aus_betrag annehmen darf. Ein Kopftopf mit
# anderem Satz kann eine prozentuale Abgabe sein (City Tax, Kulturfoerderabgabe),
# keine Umsatzsteuer — die Gegenprobe "bestaetigte" ihn mit demselben Topf.
UST_SAETZE_AUS_BETRAG = (7.0, 19.0)


def saetze_aus_betrag(zeilen: list[dict], steuer_kopf: list[dict]) -> int:
    """Positionen OHNE erkannten Steuersatz: Satz aus Brutto/Netto der Buchung,
    aber nur, wenn er eindeutig zu einem Satz passt, den OPERA im
    Rechnungskopf (FOLIO$_TAX, TAXn_RATE) fuehrt. Gibt zurueck, wie viele
    Positionen so einen Satz bekamen; sie tragen satz_aus_betrag.

    Anlass (21.12.2026): In einem Haus kam bei JEDER Buchung kein Satz an —
    weder aus TAX_ELEMENTS noch aus der Generates-Konfiguration. Die Abfrage
    setzte dann 0 %, die Gegenprobe gegen den Kopf hielt jede Rechnung an
    ("Steuersatz 0.00 %: Die Positionen ergeben 0.93, der Rechnungskopf in
    OPERA fuehrt 0.00"), und keine einzige ging hinaus.

    Geraten wird nichts:
    - Die Toleranz ist allein die Rundung des Nettos auf den Cent, hoechstens
      ein halber Cent mal (1 + Satz). Sie waechst NICHT mit dem Betrag — sonst
      ginge eine Position mit Mischsatz (Arrangement mit 19-%-Anteil) als 7 %
      durch.
    - Nur Saetze UEBER 0. Eine Position ohne Satz mit Netto gleich Brutto
      bleibt, wie die Abfrage sie fuehrt (0 %); 0 % "aus dem Betrag" waere
      nichts Neues, wuerde aber bei Kleinstbetraegen mit echter Steuer unter
      einem halben Cent einen falschen Satz als bestaetigt ausweisen.
    - Nur die Umsatzsteuersaetze UST_SAETZE_AUS_BETRAG (7 und 19).
    - Kandidat ist nur ein Kopftopf, der selbst prozentual aufgeht (Steuer =
      Netto x Satz). Ein Topf mit festem Betrag, dessen RATE kein Prozentsatz
      ist, faellt so heraus.
    - Passen zwei Saetze oder keiner, bleibt die Position, wie sie war.
    Sicher wird es erst durch die Gegenprobe gegen den Kopf; kann die nicht
    laufen, haelt xml_build.pruefsummen eine solche Rechnung an."""
    saetze: dict[float, object] = {}
    for kb in steuer_kopf or []:
        roh = kb.get("taxcategorypercent")
        if roh is None:
            continue
        s, netto, steuer = _zahl(roh), _zahl(kb.get("taxableamount")), _zahl(kb.get("taxamount"))
        if abs(netto) <= 0.004 and abs(steuer) <= 0.004:
            continue
        if s not in UST_SAETZE_AUS_BETRAG or abs(netto * s / 100 - steuer) > 0.02 + 0.001 * abs(netto):
            continue
        saetze.setdefault(s, roh)
    if not saetze:
        return 0
    gesetzt = 0
    for z in zeilen:
        if z.get("classifiedtaxcategorypercent") is not None:
            continue
        netto = _zahl(z.get("lineextensionamountnet"))
        brutto = _zahl(z.get("lineextensionamount"))
        passend = [s for s in saetze
                   if abs(netto * (1 + s / 100) - brutto) <= 0.005 * (1 + s / 100) + 0.0005
                   and abs(brutto - netto) > 0.005]
        if len(passend) != 1:
            continue
        s = passend[0]
        # Derselbe Wert wie aus der Datenbank (Typ und Schreibweise), damit
        # Buendelung und Gruppen nicht an "7" gegen "7.0" auseinanderfallen.
        z["classifiedtaxcategorypercent"] = saetze[s]
        z["classifiedtaxcategoryid"] = "S"
        z["satz_aus_betrag"] = True
        gesetzt += 1
    return gesetzt


def steuer_umbuchen(steuer: list[dict], zeilen: list[dict]) -> list[dict]:
    """Die Aufteilung aus invoice_tax.sql um die Positionen mit Satz aus dem
    Betrag umbuchen: deren Betraege UNGERUNDET aus dem 0-%-Topf heraus (dort
    hat die Abfrage sie ueber NVL(pct, 0) einsortiert) und in den Topf ihres
    Satzes hinein. Nicht neu aus den Positionen bilden: Das rundete je Position
    und verlöre die Rundungsreste gegen OPERA, und es trennte 0-%-Positionen
    mit und ohne Satz in zwei Gruppen."""
    neu = [dict(e) for e in steuer or []]

    def topf(satz, kat):
        for e in neu:
            if str(e.get("taxcategoryid") or "") == kat and _zahl(e.get("taxcategorypercent")) == _zahl(satz):
                return e
        e = {"taxcategorypercent": satz, "taxcategoryid": kat, "taxschemeid": "VAT",
             "taxableamount": 0.0, "taxamount": 0.0, "positionen": 0}
        neu.append(e)
        return e

    for z in zeilen:
        if not z.get("satz_aus_betrag"):
            continue
        netto, brutto = _zahl(z.get("lineextensionamountnet")), _zahl(z.get("lineextensionamount"))
        alt, ziel = topf(0, "Z"), topf(z["classifiedtaxcategorypercent"], z["classifiedtaxcategoryid"])
        if alt is ziel:
            continue
        for e, vz in ((alt, -1), (ziel, 1)):
            e["taxableamount"] = _zahl(e.get("taxableamount")) + vz * netto
            e["taxamount"] = _zahl(e.get("taxamount")) + vz * (brutto - netto)
            e["positionen"] = int(_zahl(e.get("positionen"))) + vz
    return [e for e in neu if int(_zahl(e.get("positionen"))) > 0
            or abs(_zahl(e.get("taxableamount"))) > 0.004 or abs(_zahl(e.get("taxamount"))) > 0.004]


def steuer_aus_zeilen(zeilen: list[dict]) -> list[dict]:
    """Steueraufteilung je Kategorie und Satz aus Positionen mit Brutto."""
    je: dict[tuple, dict] = {}
    for z in zeilen:
        schluessel = (z.get("classifiedtaxcategoryid"), z.get("classifiedtaxcategorypercent"))
        e = je.setdefault(schluessel, {"taxcategoryid": schluessel[0],
                                       "taxcategorypercent": schluessel[1],
                                       "taxableamount": 0.0, "taxamount": 0.0})
        e["taxableamount"] = round(e["taxableamount"] + _zahl(z.get("lineextensionamountnet")), 2)
        e["taxamount"] = round(e["taxamount"] + _zahl(z.get("lineextensionamount"))
                               - _zahl(z.get("lineextensionamountnet")), 2)
    return list(je.values())


def stornos_aufheben(anzahlungen: list[dict]) -> list[dict]:
    """Ein Storno eines Anzahlungsbelegs ist in OPERA kein VOID, sondern ein
    NEGATIVER DEPOSIT-Beleg am selben Folio (gemessen 03.11.2026: 317 im Jahr).
    Zieht die Schlussrechnung beide einzeln ab, entsteht ein negativer Abzug
    mit Verweis auf den Stornobeleg.

    Gepaart wird 1:1: Jeder Storno hebt genau EINEN positiven Beleg gleichen
    Betrags auf, und zwar den letzten DAVOR. An 21 Folios im Jahr steht ein
    Storno gegen zwei oder drei gleich hohe Anzahlungen; nur eine davon ist
    storniert. Die Reihenfolge kommt aus der Belegnummer, nicht aus dem
    Belegdatum — das ist nur tagesgenau und verdrehte bei der Messung die
    Richtung. Empfaenger und DOCUMENT_TYPE zaehlen nicht: Beide weichen am
    Stornobeleg vom Original ab.

    Ein Storno ohne passenden Beleg davor bleibt stehen — dann stimmt die
    Summe nicht, und die Vorpruefung haelt die Rechnung an. Ein Storno mit
    Neuausgabe laesst genau den neuen Beleg uebrig."""
    def nr(a):
        try:
            return int(a.get("billingreferenceid"))
        except (TypeError, ValueError):
            return 0
    positive = [a for a in anzahlungen if _zahl(a.get("total_gross")) > 0]
    weg: set[int] = set()
    for n in sorted((a for a in anzahlungen if _zahl(a.get("total_gross")) < 0), key=nr):
        betrag = -_zahl(n.get("total_gross"))
        davor = [p for p in positive if id(p) not in weg and nr(p) < nr(n)
                 and abs(_zahl(p.get("total_gross")) - betrag) <= 0.02]
        if davor:
            weg.update({id(max(davor, key=nr)), id(n)})
    return [a for a in anzahlungen if id(a) not in weg]


def anzahlung_zuordnen(anzahlungen: list[dict], zeilen_brutto: float,
                       kopf_brutto: float) -> tuple[list[dict], str]:
    """Welche Anzahlungen gehoeren auf DIESEN Beleg? Gibt (Belege, Befund)
    zurueck; ein Befund sperrt den Versand (xml_build.pruefsummen).

    Die Anzahlungsbelege haengen am Folio, nicht an einer Schlussrechnung.
    Liegen mehrere Schlussrechnungen auf einem Folio, rechnet OPERA die
    Anzahlung genau EINER davon an. Welcher, steht in OPERA schon fest: Unter
    jeder Schlussrechnung liegen ihre Buchungen, und TOTAL_GROSS ist der Rest
    nach Anrechnung. Die Differenz ist der angerechnete Teil:
        Zeilensumme brutto - TOTAL_GROSS
          = Summe der Anzahlungen  -> dieser Beleg traegt sie
          = 0                      -> ein anderer Beleg traegt sie
    Nachgerechnet am 29.10.2026 an allen 54 Schlussrechnungen mit Buchungen
    auf den 27 Folios eines Quartals, die mehr als eine Schlussrechnung und
    eine Anzahlung haben: 27-mal die volle Summe, 22-mal genau 0, nie etwas
    dazwischen. Vorher bekam jede Schlussrechnung die volle Anzahlung
    abgezogen; die Vorpruefung sperrte diese Belege dann, sie gingen gar
    nicht hinaus.

    Etwas dazwischen waere eine Teilanrechnung. Welche Anzahlungsbelege mit
    welchem Teil gemeint sind, laesst sich daraus nicht ablesen — dann bleibt
    alles beim Alten, und der Befund haelt den Beleg zur Pruefung an."""
    if not anzahlungen:
        return [], ""
    summe = round(sum(_zahl(a.get("total_gross")) for a in anzahlungen), 2)
    anteil = round(zeilen_brutto - kopf_brutto, 2)
    if abs(anteil) <= 0.02:
        return [], ""
    if abs(anteil - summe) <= 0.02:
        return anzahlungen, ""
    return anzahlungen, (
        f"Anzahlung nur teilweise angerechnet: Positionen {zeilen_brutto:.2f} minus "
        f"Rechnungsbetrag in OPERA {kopf_brutto:.2f} ergibt {anteil:.2f}, die "
        f"Anzahlungsbelege des Folios summieren sich auf {summe:.2f}. Welcher Teil "
        "auf diese Rechnung gehoert, ist so nicht zu erkennen — bitte in OPERA prüfen.")


# Was bei einer Gutschrift das Vorzeichen wechselt. Eine Gutschrift (381)
# fuehrt in der XRechnung POSITIVE Betraege — der Belegtyp sagt, in welche
# Richtung sie gelten. OPERA fuehrt dieselbe Gutschrift als Rechnung mit
# negativen Betraegen. Gedreht wird an genau einer Stelle, hier, und zwar
# auch die Vergleichswerte: Dann prueft xml_build.pruefsummen() eine
# Gutschrift mit denselben Regeln wie eine Rechnung, ohne eine einzige
# Sonderregel.
_GUTSCHRIFT_ZEILE = ("lineextensionamountnet", "lineextensionamount", "invoicedquantity")
_GUTSCHRIFT_STEUER = ("taxableamount", "taxamount")
_GUTSCHRIFT_KOPF = ("invoicenet", "invoicegross", "invoicetaxtotal", "prepaidamount",
                    "payableamount", "city_ledger_betrag")
_GUTSCHRIFT_SUMMEN = ("invoicenet", "invoicegross", "invoicetaxtotal", "prepaidamount",
                      "payableamount", "spay_cl")


# --- Empfaengername: NAME2 / NAME3 -------------------------------------------
# NAME2/NAME3 werden ungefiltert uebernommen (Entscheidung 27.11.2026). In rund
# vier von fuenf Profilen sind sie ein Teil des Namens (umgebrochene Fortsetzung,
# Rechtsform). Der Rest — USt-Nummer, Abteilung, Person — steht dann ebenfalls im
# Empfaengernamen; das ist am Profil zu korrigieren, nicht hier.


def _nur_text(wert) -> str:
    return " ".join(str(wert or "").split())


def _vergleich(wert) -> str:
    return _nur_text(wert).casefold()


def alternativname(wert, normal, alternativ) -> str:
    """Den Alternate Name (NAME_E.X…) statt des Namens, wenn er gefuellt ist
    und der Name auf dem Beleg DIESER Name des Profils ist. OPERA fuehrt den
    normalen Namen oft ohne Umlaute; die richtige Schreibweise steht dann im
    Alternate Name (Vorgabe des Hauses, 04.12.2026).

    Nur bei Gleichheit (ohne Gross-/Kleinschreibung und Leerraum): Der Name
    auf dem Beleg ist oft eine ANDERE Firma als das Profil — die bekaeme sonst
    den Namen des Profils."""
    alt = _nur_text(alternativ)
    if alt and _nur_text(wert) and _vergleich(wert) == _vergleich(normal):
        return alt
    return wert


def alternativname_zeilen(cfg: dict | None, zeilen: list[dict]) -> list[dict]:
    """Liste und Suche: Firmennamen der Zeilen auf den Alternate Name."""
    if not alternativname_an(cfg):
        return zeilen
    for z in zeilen or []:
        normal, alt = z.get("profil_company"), z.get("profil_xcompany")
        if not _nur_text(alt):
            continue
        for feld in ("company_name", "payee_name", "kunde"):
            if feld in z:
                z[feld] = alternativname(z.get(feld), normal, alt)
    return zeilen


def alternativname_kopf(kopf: dict) -> dict:
    """Rechnungskopf: BT-44/BT-45 auf den Alternate Name des Zahlerprofils.
    Firma ueber XCOMPANY_NAME; Person ueber XLAST_NAME/XFIRST_NAME, wenn der
    Name auf dem Beleg "Nachname, Vorname", "Vorname Nachname" oder nur der
    Nachname ist. Danach gilt der Alternate Name auch als Firma des Profils —
    die Pruefung fuer NAME2/NAME3 in empfaengername() vergleicht dagegen."""
    xfirma = _nur_text(kopf.get("kunde_xcompany"))
    if xfirma:
        ersetzt = False
        for feld in ("customername", "customerregistrationname"):
            neu = alternativname(kopf.get(feld), kopf.get("kunde_company"), xfirma)
            ersetzt = ersetzt or neu != kopf.get(feld)
            kopf[feld] = neu
        # Nur wenn ersetzt wurde: Sonst steht im Namen weiter COMPANY (etwa
        # "Mueller GmbH Werk Nord"), und NAME2/NAME3 wuerden nicht mehr
        # angehaengt, weil "Müller GmbH" darin nicht vorkommt.
        if ersetzt or _vergleich(xfirma) == _vergleich(kopf.get("customername")):
            kopf["kunde_company"] = xfirma
        return kopf
    last, first = _nur_text(kopf.get("kunde_last")), _nur_text(kopf.get("kunde_first"))
    xlast = _nur_text(kopf.get("kunde_xlast")) or last
    xfirst = _nur_text(kopf.get("kunde_xfirst")) or first
    if not last or (xlast == last and xfirst == first):
        return kopf
    formen = [(f"{last}, {first}", f"{xlast}, {xfirst}"),
              (f"{first} {last}", f"{xfirst} {xlast}"),
              (last, xlast)] if first else [(last, xlast)]
    for feld in ("customername", "customerregistrationname"):
        for normal, alt in formen:
            neu = alternativname(kopf.get(feld), normal, alt)
            if neu != kopf.get(feld):
                kopf[feld] = neu
                break
    return kopf


def namenszeilen(name, name2, name3) -> tuple[str, list[str]]:
    """NAME2 und NAME3 eines Firmenprofils an den Firmennamen haengen, ohne
    zu wiederholen, was schon darin steht. Gibt (Name, angehaengte Teile)."""
    name, zusatz = _nur_text(name), []
    if not name:
        return name, zusatz
    for roh in (name2, name3):
        teil = _nur_text(roh)
        if not teil or _vergleich(teil) in _vergleich(name):
            continue
        name = f"{name} {teil}"
        zusatz.append(teil)
    return name, zusatz


def firmenname_voll(zeile: dict, feld: str, name2: str = "name2", name3: str = "name3") -> dict:
    """Fuer Anzeigen ausserhalb der XRechnung (Detailseite,
    Zahlungsanforderung): Zeile 2 und 3 an zeile[feld] haengen. Die Abfragen
    liefern NAME2/NAME3 nur bei Firmenprofilen (COMPANY gefuellt), bei
    Personen bleiben sie leer."""
    if zeile and zeile.get(feld):
        zeile[feld], _ = namenszeilen(zeile[feld], zeile.get(name2), zeile.get(name3))
    return zeile


def empfaengername(kopf: dict) -> dict:
    """BT-45 (Handelsname, cac:PartyName, kopf['customername']) und BT-44
    (rechtlicher Name, cac:PartyLegalEntity/RegistrationName,
    kopf['customerregistrationname']): NAME2 und NAME3 des Profils anhaengen.

    Nur wenn der Name auf dem Beleg DIESE Firma ist (enthaelt COMPANY des
    Profils). COMPANY_NAME ist oft eine andere Firma — ein Bundesamt als
    Rechnungstraeger, eine Konzernmutter —, und deren Name bekaeme sonst die
    Abteilung einer fremden Firma angehaengt.

    Was schon im Namen steht, wird nicht noch einmal angehaengt (219 Profile
    fuehren NAME2 bereits in COMPANY). Angehaengte Teile stehen zusaetzlich in
    kopf['empfaengername_zusatz'] — zum Nachsehen, nicht fuer das Dokument.
    Gefiltert wird der Inhalt nicht: Was am Profil steht, kommt in den Namen."""
    basis = _nur_text(kopf.get("customername"))
    firma = _vergleich(kopf.get("kunde_company"))
    if not basis or not firma or firma not in _vergleich(basis):
        return kopf
    name, zusatz = namenszeilen(basis, kopf.get("kunde_name2"), kopf.get("kunde_name3"))
    if not zusatz:
        return kopf
    kopf["empfaengername_zusatz"] = zusatz
    # BT-44 ist bisher derselbe Name (LEGAL_COMPANY ist im Haus nie gefuellt).
    # Steht dort ein eigener Wert, bleibt er unberuehrt.
    if _vergleich(kopf.get("customerregistrationname")) in ("", _vergleich(basis)):
        kopf["customerregistrationname"] = name
    kopf["customername"] = name
    return kopf


def _ohne_leerzeichen(wert) -> str:
    return "".join(str(wert or "").split())


# BT-48 muss mit der Laenderkennung beginnen (BR-CO-9, im KoSIT-Regelwerk
# fatal). Steht in TAX1_NO eine Steuernummer wie "143/815/08150", waere
# die ganze Rechnung ungueltig — dann bleibt BT-48 leer, und die Detailseite
# sagt, warum.
USTID_MUSTER = re.compile(r"^[A-Z]{2}[0-9A-Z+*.]{2,13}$")
# BR-CO-9 verlangt einen ECHTEN Laendercode (ISO 3166-1 alpha-2, dazu EL fuer
# Griechenland) — "UID12345678" passt aufs Muster, ist aber keiner.
LAENDERCODES = frozenset("""
AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL
BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV
CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD
GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM
IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK
LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW
MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR
PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS
ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY
UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW EL XI
""".split())


def kaeufer_tax1_no(cfg: dict, name_id) -> str | None:
    """TAX1_NO des Zahlerprofils aus der Tabelle NAME_E. Leer, wenn nichts da
    ist; None, wenn nicht lesbar (z. B. fehlendes Leserecht auf NAME_E) —
    dann bleibt BT-48 leer, die Rechnung laeuft weiter."""
    if not name_id:
        return ""
    try:
        zeilen = db.abfrage(_sql("profil_ustid.sql", cfg), {"name_id": int(name_id)})
    except Exception:
        log.exception("NAME_E.TAX1_NO nicht lesbar (Profil %s) — BT-48 bleibt leer", name_id)
        return None
    return (zeilen[0].get("tax1_no") or "").strip() if zeilen else ""


def kaeufer_ustid(kopf: dict) -> dict:
    """BT-48 (USt-IdNr. des Kaeufers) aus NAME_E.TAX1_NO des Zahlerprofils,
    wenn gefuellt. Leerzeichen, Punkte und Bindestriche aus der Schreibweise
    auf Briefboegen fallen weg."""
    if kopf.get("customer_tax1_no_fehler"):
        kopf["customervatid_hinweis"] = ("NAME_E.TAX1_NO war nicht lesbar "
                                         "(Leserecht?) — BT-48 bleibt leer.")
        return kopf
    roh = str(kopf.get("customer_tax1_no") or "").strip()
    if not roh:
        return kopf
    wert = _ohne_leerzeichen(roh).replace("-", "").upper()
    if wert[:2].isalpha():
        wert = wert[:2] + wert[2:].replace(".", "")
    if USTID_MUSTER.match(wert) and wert[:2] in LAENDERCODES:
        kopf["customervatid"] = wert
    else:
        kopf["customervatid_hinweis"] = (
            f"TAX1_NO „{roh}“ ist keine USt-IdNr. mit Länderkennung "
            "(z. B. DE123456789) — BT-48 bleibt leer.")
    return kopf


def anzahlung_abzuege(cfg: dict, anzahlungen: list[dict]) -> tuple[list[dict], str]:
    """Die verrechneten Anzahlungen als Abzug je Steuersatz — Netto und Steuer
    aus den Buckets des Anzahlungsbelegs. Gibt (Abzuege, Befund) zurueck.

    § 14 Abs. 5 Satz 2 UStG: In der Endrechnung sind die vereinnahmten
    Anzahlungen UND die darauf entfallende Steuer abzusetzen, wenn ueber sie
    Rechnungen mit Steuerausweis ergangen sind. Seit die Anzahlungsrechnung
    selbst als XRechnung hinausgeht, ist das der Fall. Vorher stand die
    Anzahlung nur brutto als "bereits gezahlt" (BT-113), und die Endrechnung
    wies die volle Steuer aus — die Steuer auf die Anzahlung stuende damit auf
    zwei E-Rechnungen. OPERA selbst setzt sie auf dem Papier ab: TOTAL_NET der
    Endrechnung ist der Rest.

    Lassen sich die Buckets nicht lesen oder geben sie den Anzahlungsbeleg
    nicht wieder, wird nichts geraten: Der Befund sperrt den Versand."""
    abzuege: list[dict] = []
    for a in anzahlungen:
        nummer, datum = a.get("billingreferenceid"), a.get("billingreferenceissuedate")
        buckets = db.abfrage(_sql("invoice_tax_kopf.sql", cfg), {
            "bill_no": nummer, "resort": cfg["property"]["resort"], "folio_no": a.get("folio_no")})
        netto = round(sum(_zahl(b.get("taxableamount")) for b in buckets), 2)
        brutto = round(sum(_zahl(b.get("taxableamount")) + _zahl(b.get("taxamount"))
                           for b in buckets), 2)
        # Ohne Satz liesse sich der Abzug keiner Steuergruppe zuordnen. Auf
        # Anzahlungsbelegen gemessen nie (2.862 von 2.862 mit Satz); auf der
        # Schlussrechnung dagegen ist "ohne Satz" OPERAs eigener Abzug.
        ohne_satz = any(str(b.get("satz_fehlt") or "").upper() == "J" for b in buckets)
        if not buckets or ohne_satz or abs(netto - _zahl(a.get("total_net"))) > 0.02 \
                or abs(brutto - _zahl(a.get("total_gross"))) > 0.02:
            return [], (f"Die Steueraufteilung der Anzahlungsrechnung {nummer} ist nicht lesbar "
                        f"(Buckets netto {netto:.2f}, brutto {brutto:.2f}; Beleg netto "
                        f"{_zahl(a.get('total_net')):.2f}, brutto {_zahl(a.get('total_gross')):.2f}"
                        + ("; ein Betrag ohne Steuersatz" if ohne_satz else "") + "). "
                        "Ohne sie lässt sich die Steuer der Anzahlung nicht absetzen — bitte prüfen.")
        for b in buckets:
            prozent = _zahl(b.get("taxcategorypercent"))
            abzuege.append({
                "netto": _zahl(b.get("taxableamount")),
                "steuer": _zahl(b.get("taxamount")),
                "taxcategoryid": "S" if prozent > 0 else "Z",
                "taxcategorypercent": prozent,
                "grund": f"Abzüglich Anzahlungsrechnung {nummer}" + (f" vom {datum}" if datum else ""),
            })
    return abzuege, ""


def _umdrehen(eintrag: dict, felder: tuple) -> dict:
    eintrag = dict(eintrag)
    for f in felder:
        if eintrag.get(f) is not None:
            eintrag[f] = -_zahl(eintrag[f])
    return eintrag


def gutschrift_bezug(cfg: dict, bill_no: int, folio_no) -> tuple[list[dict], str]:
    """Die Rechnung, die diese Gutschrift berichtigt — als Liste fuer BG-3
    und ein Hinweis fuer die Sichtpruefung. Nur ein EINDEUTIGER Treffer wird
    verwendet; siehe invoice_gutschrift_bezug.sql."""
    treffer = db.abfrage(_sql("invoice_gutschrift_bezug.sql", cfg), {
        "bill_no": bill_no, "folio_no": folio_no, "resort": cfg["property"]["resort"]})
    if len(treffer) == 1:
        t = treffer[0]
        return [t], (f"Gutschrift zur Rechnung {t.get('billingreferenceid')} vom "
                     f"{t.get('billingreferenceissuedate')} — an derselben Reservierung "
                     "mit dem entgegengesetzten Betrag gefunden.")
    if not treffer:
        return [], ("Gutschrift ohne erkennbare Ursprungsrechnung: An derselben Reservierung "
                    "gibt es keine Rechnung mit dem entgegengesetzten Betrag. Die Gutschrift "
                    "geht ohne Rechnungsbezug (BG-3) hinaus — bitte prüfen, ob das genügt.")
    nummern = ", ".join(str(t.get("billingreferenceid")) for t in treffer)
    return [], (f"Gutschrift: mehrere Rechnungen kommen als Ursprung in Frage ({nummern}). "
                "Ein Bezug wird nicht geraten — die Gutschrift geht ohne BG-3 hinaus.")


# Steht in BT-22 einer Anzahlungsrechnung (Typ 380, siehe rechnung()).
ANZAHLUNG_VERMERK = "Anzahlungsrechnung – wird mit der späteren Rechnung verrechnet"


def rechnung(cfg: dict, bill_no: int) -> dict:
    """Laedt Kopf, Positionen, Steueraufteilung, Summen und Anzahlungsbelege
    und setzt daraus die Struktur zusammen, die der XML-Bau erwartet."""
    p = cfg["property"]
    folio_no = folio(cfg, bill_no)
    # Ob eine echte Leitweg-ID vorliegt, wird vor dem Ersatzwert festgehalten.
    kopf_rows = db.abfrage(_sql("invoice_header.sql", cfg), {
        "bill_no": bill_no,
        "folio_no": folio_no,
        "leitweg_typ": p["mitgliedschaftstyp_leitweg"],
        "erechnung_typ": p.get("mitgliedschaftstyp_erechnung") or "-",
        "resort": p["resort"],
    })
    if not kopf_rows:
        raise LookupError(f"Rechnung {bill_no} nicht gefunden")
    kopf = kopf_rows[0]
    # Vor allem anderen: Die BT-10-Vorlage ({kunde}) und die Anzeige sollen
    # schon den vollstaendigen Namen sehen. Erst der Alternate Name (Umlaute),
    # dann NAME2/NAME3.
    if alternativname_an(cfg):
        alternativname_kopf(kopf)
    empfaengername(kopf)
    kopf["kaeufer_handelsname"] = kaeufer_handelsname_an(cfg)

    je_beleg = {"bill_no": bill_no, "resort": p["resort"], "folio_no": folio_no}
    zeilen = db.abfrage(_sql("invoice_lines.sql", cfg), je_beleg)
    positionsbemerkung(zeilen, p)
    steuer = db.abfrage(_sql("invoice_tax.sql", cfg), je_beleg)
    # Die Buckets des Rechnungskopfs — die UNABHAENGIGE Gegenprobe zur
    # Steueraufteilung aus den Positionen (xml_build.pruefsummen).
    steuer_kopf = db.abfrage(_sql("invoice_tax_kopf.sql", cfg), je_beleg)
    # Kein Satz an der Buchung erkennbar: aus dem Betrag, abgeglichen mit den
    # Saetzen des Kopfs (saetze_aus_betrag). Die Aufteilung der Abfrage kennt
    # nur den alten Satz — sie wird umgebucht (steuer_umbuchen).
    if saetze_aus_betrag(zeilen, steuer_kopf):
        log.info("Beleg %s: Steuersatz an %s Position(en) aus dem Betrag, abgeglichen mit dem Kopf",
                 bill_no, sum(1 for z in zeilen if z.get("satz_aus_betrag")))
        steuer = steuer_umbuchen(steuer, zeilen)
    summen_rows = db.abfrage(_sql("invoice_totals.sql", cfg), je_beleg)
    summen = summen_rows[0] if summen_rows else {}
    # :resort ist fuer den Index noetig, nicht nur fuer die Abgrenzung —
    # siehe invoice_deposits.sql.
    anzahlungen = db.abfrage(_sql("invoice_deposits.sql", cfg),
                             {"bill_no": bill_no, "resort": p["resort"], "folio_no": folio_no,
                              "anzahlung_status": anzahlung_status(cfg)})
    # Die einzelnen Zahlungen fuer den Zahlungstext (BT-20). Nicht lesbar ->
    # None: Dann gibt es keinen Text, die Rechnung selbst entsteht trotzdem.
    # Seit 1.5.6 kommen alle Zahlzeilen; ZAEHLT trennt die echten Zahlungen
    # von City Ledger, Uebertraegen und Codes, die das Haus nicht gewaehlt hat.
    try:
        zahlzeilen = zahlungen_lesen(cfg, je_beleg)
    except Exception:
        log.exception("Zahlungen zu Beleg %s nicht lesbar — kein Zahlungstext", bill_no)
        zahlzeilen = None
    if zahlzeilen is None:
        zahlungen = None
    else:
        # Fehlt ZAEHLT (aeltere Fassung der Abfrage), zaehlt die Zeile.
        zahlungen = [z for z in zahlzeilen
                     if z.get("zaehlt") is None or int(_zahl(z.get("zaehlt"))) == 1]
        namen = zahlart_namen(cfg)
        for z in zahlungen:
            eigen = namen.get(str(z.get("code") or "").strip())
            if eigen:
                z["zahlart"], z["zahlart_fest"] = eigen, True
        bekannt = set(zahlungscodes_bekannt(cfg))
        if bekannt:
            neu = sorted({str(z.get("code") or "").strip().upper() for z in zahlzeilen}
                         - bekannt - {""})
            if neu:
                kopf["zahlungscodes_unbekannt"] = neu

    # --- Konfigurationswerte ergaenzen, die OPERA nicht fuehrt ---------------
    # USt-IdNr., IBAN und BIC ohne Leerzeichen: Von Hand eingetragen stehen sie
    # oft in Vierergruppen ("DE81 3905 ..."), wie auf dem Briefbogen. In der
    # XRechnung gilt die elektronische Schreibweise ohne Leerzeichen; KoSIT
    # nimmt beides, die Buchhaltung des Empfaengers gleicht aber gegen ihre
    # Stammdaten ab, und "DE 153 229 077" ist dort eine andere Nummer als
    # "DE153229077". Gesehen in einem frisch eingerichteten Haus (10.11.2026).
    kopf["suppliercompanyid"] = _ohne_leerzeichen(p["ust_id"])
    # BT-30 und BT-33: nur aus der Konfiguration, nie aus OPERA. Leer heisst:
    # das Element fehlt in der XRechnung.
    kopf["supplierlegalregistrationid"] = xml_build.registernummer_normal(p.get("handelsregister"))
    kopf["supplierlegalform"] = str(p.get("rechtliche_angaben") or "").strip()
    kopf["suppliercontactname"] = p["kontakt_name"]
    hauskontakt(kopf, p)
    kopf["payeefinancialaccountid"] = _ohne_leerzeichen(p["iban"])
    kopf["payeefinancialaccountbic"] = _ohne_leerzeichen(p["bic"])
    kopf["payeefinancialaccountname"] = p["kontoinhaber"]
    _tax1 = kaeufer_tax1_no(cfg, kopf.get("customer_name_id"))
    if _tax1 is None:
        kopf["customer_tax1_no_fehler"] = True
    else:
        kopf["customer_tax1_no"] = _tax1
    kaeufer_ustid(kopf)

    # Leitweg-ID aus dem benutzerdefinierten Feld der FIRMENkartei, sofern
    # eines eingerichtet ist. Ist der Name leer, faellt die Stufe weg und die
    # bisherige Kette gilt unveraendert — ein anderes Haus kann bei den
    # Mitgliedschaften bleiben.
    # Mitgliedschaftsnummern aus reinem Leerraum zaehlen nicht — sonst sperrte
    # ein " " als "vorhandene Leitweg-ID" das Feld der Firmenkartei.
    for _feld in ("leitweg_id_vorhanden", "erechnung_referenz"):
        if isinstance(kopf.get(_feld), str) and not kopf[_feld].strip():
            kopf[_feld] = None
    udf = (p.get("udf_leitweg") or "").strip()
    if udf and not kopf.get("leitweg_id_vorhanden"):
        # customer_name_id — so heisst die Profilnummer in invoice_header.sql.
        # Hier stand name_id, das es dort nicht gibt: Das Feld wurde nie
        # gelesen, und Behoerdenrechnungen gingen mit dem Ersatzwert hinaus.
        wert = udf_feld(kopf.get("customer_name_id"), udf)
        if wert:
            # Seit 1.5.4 ohne Sperre: Das Feld darf eine Leitweg-ID oder eine
            # gewoehnliche Kaeuferreferenz tragen, beides geht als BT-10
            # hinaus. Der Aufbau entscheidet nur noch, wie die Herkunft
            # angezeigt wird.
            # Seit 1.7.1 geht die Bestellnr. der Reservierung (FOLIO_TEXT1)
            # vor: Steht dort etwas, bleibt BT-10 dabei. Gelesen wird das Feld
            # trotzdem — fuer die Auswahl und den Hinweis auf der Detailseite.
            if not str(kopf.get("buyer_reference1") or "").strip():
                kopf["buyerreference"], gekuerzt = kuerzen(wert)
                if gekuerzt:
                    kopf["buyerreference_gekuerzt"] = gekuerzt
            if leitweg_pruefen(wert)[0]:
                kopf["leitweg_id_vorhanden"] = wert
                # Aus dem freien Feld, nicht aus einer Mitgliedschaft vom
                # Leitweg-Typ — dort darf auch eine Kostenstelle stehen.
                kopf["leitweg_aus_kartei"] = True
            else:
                kopf["kartei_referenz"] = kuerzen(wert)[0]
                # Sieht aus wie eine Leitweg-ID (Ziffern, Bindestriche), passt
                # aber nicht: vermutlich vertippt. Nicht sperren, aber zeigen.
                if re.match(r"^\d{2,12}-", wert):
                    kopf["leitweg_verdacht"] = (
                        f"„{wert}“ sieht aus wie eine Leitweg-ID, passt aber nicht zu "
                        "ihrem Aufbau (Grobadressierung-[Feinadressierung-]Prüfziffer). "
                        "Für eine Behörde bitte am Feld der Firmenkartei prüfen.")
                    # Daneben eine andere Bestellnr.: Die geht als BT-10 hinaus,
                    # nicht dieser Wert. Nur ein Hinweis, kein Anhalten — "Ziffern
                    # und Bindestrich" trifft auch gewoehnliche Kostenstellen
                    # ("4711-EINKAUF"), und die darf das Feld ohne Sperre tragen.
                    # Ein Eintrag von Hand entfernt den Zusatz (ablauf.rechnungsdaten).
                    _res = str(kopf.get("buyer_reference1") or "").strip()
                    if _res and kuerzen(_res)[0] != kuerzen(wert)[0]:
                        kopf["leitweg_verdacht_bestellnr"] = (
                            "Als BT-10 geht ohnehin die Bestellnr. der Reservierung hinaus, nicht "
                            "dieser Wert — für eine Behörde die Leitweg-ID hier von Hand eintragen.")

    kaeuferreferenz(kopf, p, bill_no)
    # BT-83: Verwendungszweck fuer die Ueberweisung. Rechnungsnummer immer,
    # Debitorennummer dazu, wenn es eine gibt — damit die Buchhaltung des
    # Kunden die Zahlung zuordnen kann, ohne im Betreff zu suchen.
    teile = [f"Rechnung {bill_no}"]
    debitor = str(kopf.get("debitorennummer") or "").strip()
    if debitor:
        teile.append(f"Debitor {debitor}")
    kopf["verwendungszweck"] = ", ".join(teile)
    gastzeile(kopf, p)

    # Faelligkeit aus dem konfigurierten Zahlungsziel
    if not kopf.get("duedate") and kopf.get("issuedate"):
        from datetime import date, timedelta
        d = date.fromisoformat(str(kopf["issuedate"])[:10])
        kopf["duedate"] = (d + timedelta(days=int(p["zahlungsziel_tage"]))).isoformat()

    # --- Anzahlungen: BT-113 und BG-3 --------------------------------------
    # BT-113 ist alles, was bereits geflossen ist: Bar- und Kartenzahlungen auf
    # diesem Beleg (Kopf-SQL) sowie der Teil der Anzahlungen, den OPERA DIESEM
    # Beleg angerechnet hat (anzahlung_zuordnen).
    #
    # BT-115 wird daraus ABGELEITET und nicht getrennt bestimmt. Vorher kamen
    # die beiden Werte aus verschiedenen Quellen — prepaid aus der Kopf-SQL,
    # payable aus dem Rechnungsbrutto — und widersprachen sich, sobald eine
    # Anzahlung im Spiel war. BR-CO-16 verlangt genau diesen Zusammenhang:
    # Zahlbetrag = Gesamtbetrag mit USt minus Anzahlung.
    #
    # Der City-Ledger-Betrag zaehlt bewusst NICHT als gezahlt: Er ist die
    # Umbuchung auf das Debitorenkonto, die Rechnung steht dort offen.
    zeilen_brutto = sum(_zahl(z.get("lineextensionamount")) for z in zeilen)
    anzahlungen, anzahlung_befund = anzahlung_zuordnen(
        stornos_aufheben(anzahlungen), zeilen_brutto, _zahl(kopf.get("invoicegross")))
    # Die verrechneten Anzahlungen werden mit ihrer Steuer abgesetzt (Abzug je
    # Steuersatz, siehe anzahlung_abzuege), nicht mehr als BT-113 gefuehrt.
    abzuege: list[dict] = []
    if anzahlungen and not anzahlung_befund:
        abzuege, anzahlung_befund = anzahlung_abzuege(cfg, anzahlungen)
    if anzahlung_befund:
        kopf["anzahlung_befund"] = anzahlung_befund
    anz_brutto = 0.0 if abzuege else sum(_zahl(a.get("total_gross")) for a in anzahlungen)

    # --- Verrechnungsbeleg (381) ---------------------------------------------
    # Ein Beleg ohne Leistung, der nur Anzahlungen verrechnet: Die Leistungen
    # sind auf ein anderes Folio geroutet und dort voll abgerechnet (meist
    # Gruppen), hier bleibt allein der Abzug, als Guthaben aufs Debitorenkonto.
    # Gemessen 02.11.2026, 365 Tage: 110 Belege, Zeilensumme 0,00, Kopf genau
    # minus Summe der Anzahlungsbelege, der Abzug Topf fuer Topf gleich den
    # Toepfen der Anzahlungsbelege (981 von 981). Er geht als Gutschrift
    # hinaus: je Anzahlung und Steuersatz eine Position, Verweis auf die
    # Anzahlungsrechnungen (docs/06_BEFUNDE_LIVE_DB.md, Verrechnungsbeleg).
    verrechnung: list[dict] = []
    if (abzuege and not anzahlung_befund and abs(zeilen_brutto) <= 0.02
            and _zahl(kopf.get("invoicegross")) < -0.02):
        verrechnung, abzuege = abzuege, []
        zeilen = [verrechnungszeile(a) for a in verrechnung]
        steuer = steuer_aus_zeilen(zeilen)
        zeilen_brutto = sum(_zahl(z.get("lineextensionamount")) for z in zeilen)
        nummern = ", ".join(str(a.get("billingreferenceid")) for a in anzahlungen)
        kopf["invoicetypecode"] = "381"
        kopf["verrechnungsbeleg"] = True
        kopf["note"] = (f"Verrechnung der Anzahlungsrechnung(en) {nummern}. Die Leistungen "
                        "sind gesondert abgerechnet.")
        kopf["gutschrift_zu"] = f" zur Verrechnung der Anzahlungsrechnung(en) {nummern}"

    # --- Gutschrift (381) ---------------------------------------------------
    # Eine Gutschrift ist ein Beleg, dessen POSITIONEN zusammen negativ sind,
    # ohne Anzahlung. Nicht der Kopfbetrag entscheidet: Mit Anzahlung ist er
    # oft negativ, und die Rechnung ist trotzdem eine Rechnung (im Haus gesehen:
    # Positionen +1.983,40, Kopf -2.143,56). Vorher wurde aus der einzigen
    # negativen Position einer Gutschrift ein Abschlag, die Rechnung stand ohne
    # Position da und wurde zurueckgelegt — 141 Belege in 90 Tagen.
    bezug: list[dict] = []
    if zeilen_brutto < 0 and not anzahlungen:
        zeilen = [_umdrehen(z, _GUTSCHRIFT_ZEILE) for z in zeilen]
        steuer = [_umdrehen(b, _GUTSCHRIFT_STEUER) for b in steuer]
        steuer_kopf = [_umdrehen(b, _GUTSCHRIFT_STEUER) for b in steuer_kopf]
        summen = _umdrehen(summen, _GUTSCHRIFT_SUMMEN)
        kopf = _umdrehen(kopf, _GUTSCHRIFT_KOPF)
        zeilen_brutto = -zeilen_brutto
        kopf["invoicetypecode"] = "381"
        bezug, kopf["gutschrift_hinweis"] = gutschrift_bezug(cfg, bill_no, folio_no)
        if bezug:
            kopf["gutschrift_zu"] = (f" zur Rechnung {bezug[0].get('billingreferenceid')} "
                                     f"vom {bezug[0].get('billingreferenceissuedate')}")

    # --- Anzahlungsrechnung ----------------------------------------------------
    # Ein Anzahlungsbeleg mit eigenen Erloes- und Steuerzeilen ist eine
    # Anzahlungsrechnung. Die Rechnung, die sie spaeter verrechnet, zieht sie ab
    # und verweist auf sie (BG-3).
    #
    # Typ 380 mit Vermerk, NICHT 386 ("Prepayment invoice" aus UNTDID 1001):
    # XRechnung 3.0.2 laesst 386 nicht zu (BR-DE-17). KoSIT empfiehlt zwar
    # "annehmen", setzt das Gesamturteil aber auf ungueltig — und danach
    # richtet sich die Anwendung; jede Anzahlungsrechnung waere gesperrt worden
    # (an einem Beispiel mit dem lokalen Validator am 30.10.2026 gesehen).
    # Erst nach dem Gutschriftzweig: Die Rueckzahlung einer Anzahlung ist eine
    # Gutschrift (381) — ein gueltiger Beleg, aber ohne den Vermerk.
    if str(kopf.get("beleg_status") or "").strip().upper() == anzahlung_status(cfg).upper():
        kopf["ist_anzahlungsbeleg"] = True
        if kopf.get("invoicetypecode") != "381":
            vorher = (kopf.get("note") or "").strip()
            kopf["note"] = ANZAHLUNG_VERMERK + (f" · {vorher}" if vorher else "")

    # Summen fuer die Templates: bei Anzahlungen ist die Zeilensumme massgeblich,
    # der Kopfbetrag ist nur der Rest (siehe docs/06_BEFUNDE_LIVE_DB.md).
    zeilen_netto = sum(_zahl(z.get("lineextensionamountnet")) for z in zeilen)
    totals = {
        "invoicenet": zeilen_netto if anz_brutto else _zahl(summen.get("invoicenet")),
        "invoicegross": zeilen_brutto if anz_brutto else _zahl(summen.get("invoicegross")),
    }
    if verrechnung:
        totals["invoicenet"] = round(zeilen_netto, 2)
        totals["invoicegross"] = round(zeilen_brutto, 2)
    totals["invoicetaxtotal"] = round(totals["invoicegross"] - totals["invoicenet"], 2)
    totals["spay_cl"] = _zahl(summen.get("spay_cl"))

    # BT-113 seit 1.5.5 aus den Zahlungsbuchungen (invoice_payments.sql), nicht
    # mehr aus CASHPAY + CCPAY: Dort fehlen Ueberweisung, PayPal, Paylink und
    # teils Girocard — 45 von 3.594 Firmenrechnungen in 3 Monaten forderten
    # damit einen bereits bezahlten Betrag ein zweites Mal (Messung am Livesystem, 04.12.2026).
    # CASHPAY + CCPAY bleibt als Gegenprobe stehen; die Detailseite zeigt eine
    # Abweichung. Nicht lesbare Zahlungen oder eine Gutschrift: wie bisher.
    kopf["prepaidamount_opera"] = round(_zahl(kopf.get("prepaidamount")), 2)
    if zahlungen is not None and kopf.get("invoicetypecode") != "381":
        aus_buchungen = round(sum(_zahl(z.get("betrag")) for z in zahlungen), 2)
        # Unabhaengige Grenze: Zahlungen plus City Ledger koennen nicht mehr
        # sein als der Rest nach Anzahlung. Ist es mehr, ist die Codeauswahl
        # falsch (City Ledger oder Anzahlungsuebertrag als Zahlung gezaehlt)
        # — dann gilt Bar/Karte, und es gibt keinen Zahlungstext.
        rest = round(totals["invoicegross"] - anz_brutto, 2)
        cl = round(_zahl(kopf.get("city_ledger_betrag")), 2)
        if aus_buchungen + cl > rest + 0.05:
            kopf["zahlungen_unplausibel"] = True
            kopf["prepaid_abweichung"] = (
                f"Zahlungsbuchungen {aus_buchungen:.2f} plus City Ledger {cl:.2f} sind mehr als "
                f"der Rechnungsbetrag {rest:.2f} — vermutlich zählt ein Code als Zahlung, der "
                "keine ist (Konfiguration → Zahlungsarten). Es gilt Bar/Karte aus dem Kopf "
                f"({kopf['prepaidamount_opera']:.2f}), kein Zahlungstext.")
        else:
            if abs(aus_buchungen - kopf["prepaidamount_opera"]) > 0.005:
                kopf["prepaid_abweichung"] = (
                    f"Bereits gezahlt laut Zahlungsbuchungen {aus_buchungen:.2f}, laut "
                    f"Bar/Karte im Rechnungskopf {kopf['prepaidamount_opera']:.2f} — es gilt "
                    "die Summe der Buchungen (Überweisung, PayPal, Paylink fehlen im Kopf).")
            kopf["prepaidamount"] = aus_buchungen
            kopf["prepaid_quelle"] = "Zahlungsbuchungen"
    # Erst jetzt, wenn der Gesamtbetrag feststeht: Zahlbetrag daraus ableiten.
    kopf["prepaidamount"] = round(_zahl(kopf.get("prepaidamount")) + anz_brutto, 2)
    # Ein Anzahlungsbeleg ist bei Ausstellung bezahlt: am bisherigen Haus
    # 12.011 von 12.011 im Jahr ausgeglichen (Zahlungszeilen = Belegbetrag).
    # CCPAY/CASHPAY taugen dafuer nicht — Ueberweisung, Paylink, PayPal stehen
    # dort nicht, das waeren 55 % des Anzahlungsgeldes (gemessen 02.11.2026).
    if kopf.get("ist_anzahlungsbeleg"):
        kopf["prepaidamount"] = round(totals["invoicegross"], 2)
    kopf["payableamount"] = round(totals["invoicegross"] - kopf["prepaidamount"], 2)

    return {
        "bill_no": bill_no,
        "header": kopf,
        "lines": zeilen,
        "tax_breakdown": steuer,
        "tax_kopf": steuer_kopf,
        "totals": totals,
        "deposits": anzahlungen,
        # Einzelne Zahlungen (Datum, Zahlart, Betrag) fuer BT-20.
        "zahlungen": zahlungen,
        # Abzug der verrechneten Anzahlungen je Steuersatz (xml_build macht
        # daraus Abschlaege auf Dokumentebene).
        "anzahlung_abzuege": abzuege,
        # BG-3 einer Gutschrift: die berichtigte Rechnung, nur wenn eindeutig.
        "bezug": bezug,
        # Verrechnungsbeleg: der Abzug, aus dem die Positionen gebildet sind —
        # fuer die Gegenprobe gegen den Kopf (xml_build).
        "verrechnung": verrechnung,
        # Unabhaengige Vergleichswerte fuer die Vorpruefung: der Rechnungskopf
        # plus die Anzahlungsbelege desselben Folios muss die Zeilensumme ergeben
        # (Folio-Klammer, siehe docs/06_BEFUNDE_LIVE_DB.md).
        "kontrolle": {
            # Beim Verrechnungsbeleg ist der Kopf das Guthaben (negativ), die
            # Positionen der Gutschrift sind positiv.
            "kopf_netto": (-1 if verrechnung else 1) * _zahl(summen.get("invoicenet")),
            "kopf_brutto": (-1 if verrechnung else 1) * _zahl(summen.get("invoicegross")),
            # Mit Abzug steht die Anzahlung schon unter den Abschlaegen; der Kopf
            # aus OPERA ist dann direkt der Vergleichswert.
            "anzahlung_netto": 0.0 if (abzuege or verrechnung)
                               else sum(_zahl(a.get("total_net")) for a in anzahlungen),
            "anzahlung_brutto": anz_brutto,
            # Je Haus einstellbar (1.8.0): Codes, die die Gegenprobe wie
            # Paid Out bzw. wie City Tax behandelt. Nur fuer die Pruefung.
            **xml_build.codes_fuer_kontrolle(p),
        },
    }
