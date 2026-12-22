"""Zustandshaltung in SQLite: Rechnungen, Versandprotokoll, Sitzungen."""
from __future__ import annotations
import logging
import sqlite3
from datetime import datetime, timedelta
import os
from pathlib import Path

from . import pfade

# Der Arbeitsstand gehoert zum BESTAND, nicht zum Programm (siehe app/pfade.py).
BASE = pfade.PROGRAMM
DATEN_DIR = pfade.DATEN_DIR
DB_FILE = DATEN_DIR / "status.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS rechnungen (
    bill_no        INTEGER PRIMARY KEY,
    resort         TEXT,
    invoice_no     TEXT,
    issuedate      TEXT,
    total_net      REAL,
    total_gross    REAL,
    kunde          TEXT,
    leitweg_id     TEXT,
    firmenbezug    TEXT,
    empfaenger_typ TEXT,
    empfaenger_land TEXT,
    city_ledger    REAL,
    empfaenger     TEXT,
    status         TEXT NOT NULL DEFAULT 'neu',
    xml_pfad       TEXT,
    fehler         TEXT,
    zuerst_gesehen TEXT,
    faellig_ab     TEXT,
    gesendet_am    TEXT
);
CREATE TABLE IF NOT EXISTS protokoll (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    zeit      TEXT NOT NULL,
    bill_no   INTEGER,
    benutzer  TEXT,
    aktion    TEXT NOT NULL,
    erfolg    INTEGER NOT NULL DEFAULT 1,
    text      TEXT
);
CREATE INDEX IF NOT EXISTS protokoll_bill_no ON protokoll (bill_no, id);
CREATE TABLE IF NOT EXISTS sitzungen (
    token    TEXT PRIMARY KEY,
    benutzer TEXT NOT NULL,
    rolle    TEXT NOT NULL,
    laeuft_ab TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS benutzer_ansicht (
    benutzer  TEXT PRIMARY KEY,
    ersteller TEXT
);
"""

# status: neu | pruefung | bereit | gesendet | fehler | ignoriert
#
# Gespeichert wird ohne Umlaute, weil der Wert auch in Adresszeilen, Protokoll
# und Dateinamen vorkommt. Was der Anwender SIEHT, ist etwas anderes — dafuer
# gibt es STATUS_NAMEN. Frueher stand in der Oberflaeche schlicht "pruefung".
STATUS_NAMEN = {
    "neu": "Neu",
    "pruefung": "Prüfung",
    "bereit": "Bereit",
    "gesendet": "Gesendet",
    "fehler": "Fehler",
    "ignoriert": "Zurückgelegt",
}
STATUS_REIHE = ["neu", "pruefung", "bereit", "gesendet", "fehler", "ignoriert"]

# Eigene Kategorie der Uebersicht, KEIN Status: Rechnungen unter dem
# Mindestbetrag stehen mit Status 'pruefung' in der Arbeitsliste (die
# Automatik versendet sie nicht), werden aber in einem eigenen Reiter gezeigt
# statt zwischen den echten Sichtpruefungen. Erkannt am Hinweistext, den
# ablauf.unter_mindestbetrag schreibt.
MINDESTBETRAG = "mindestbetrag"
MINDESTBETRAG_TEXT = "Unter Mindestbetrag"
STATUS_NAMEN_ANZEIGE = dict(STATUS_NAMEN, **{MINDESTBETRAG: "Unter Mindestbetrag"})
REITER_REIHE = ["neu", "pruefung", MINDESTBETRAG, "bereit", "gesendet", "fehler", "ignoriert"]


_UMLAUTE = (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"),
            ("Ü", "Ue"), ("ß", "ss"))


def umlaut_varianten(begriff: str) -> list[str]:
    """Der Suchbegriff, dazu mit Umlauten ersetzt und mit Umlauten
    eingesetzt — "Mueller" findet "Müller" und umgekehrt."""
    aus, ein = begriff, begriff
    for u, e in _UMLAUTE:
        aus = aus.replace(u, e)
        if u != "ß":
            ein = ein.replace(e, u).replace(e.upper(), u.upper())
    # SQLite-LIKE ignoriert Gross/Klein nur bei ASCII: "MÜLLER" findet
    # "Müller" nicht, "müller" schon.
    return list(dict.fromkeys([begriff, aus, ein, ein.lower(), ein.upper(),
                               begriff.lower(), begriff.upper()]))


def _nur_mindestbetrag(fehler: str | None) -> bool:
    """Ist "unter Mindestbetrag" der EINZIGE Grund? Mit weiteren Gruenden
    (Firma an der Reservierung, kein Land …) bleibt die Rechnung im Reiter
    "Pruefung" — dort wird sie ernsthaft angesehen, nicht als Kleinbetrag
    abgehakt. Die Gruende trennt ablauf.TRENNER (" · ")."""
    teile = [t.strip() for t in (fehler or "").split(" · ") if t.strip()]
    return bool(teile) and all(t.startswith(MINDESTBETRAG_TEXT) for t in teile)


def kategorie(satz: dict) -> str:
    """Der Reiter, unter dem eine Rechnung in der Uebersicht steht."""
    status = (satz.get("status") or "").strip()
    if status == "pruefung" and _nur_mindestbetrag(satz.get("fehler")):
        return MINDESTBETRAG
    return status


def status_name(wert: str | None) -> str:
    return STATUS_NAMEN.get((wert or "").strip(), (wert or "").strip())
#   pruefung = nie automatisch versenden, erst nach Sichtpruefung


def verbindung() -> sqlite3.Connection:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_FILE, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


# Was in den Tabellen stehen MUSS. CREATE TABLE IF NOT EXISTS legt eine
# bestehende Tabelle nicht an — eine spaeter hinzugekommene Spalte fehlt dort
# also fuer immer, und der Fehler zeigt sich erst mitten im Betrieb
# ("table rechnungen has no column named city_ledger"). Deshalb wird beim
# Start abgeglichen und additiv nachgezogen; in SQLite ist das gefahrlos.
SOLL_SPALTEN = {
    "rechnungen": {
        "bill_no": "INTEGER", "resort": "TEXT", "invoice_no": "TEXT",
        "issuedate": "TEXT", "total_net": "REAL", "total_gross": "REAL",
        "kunde": "TEXT", "leitweg_id": "TEXT", "firmenbezug": "TEXT",
        "empfaenger_typ": "TEXT", "empfaenger_land": "TEXT", "city_ledger": "REAL",
        "name_id": "INTEGER",
        # Eigene Spalte statt einer Textsuche im Fehlerfeld: Ein Beleg kann
        # gleichzeitig ohne Adresse UND aus einem anderen Grund in der
        # Sichtpruefung sein. Ueber den Text war nur eines von beidem
        # abbildbar — gut ein Drittel der Pflegefaelle fiel deshalb durch.
        "adresse_fehlt": "INTEGER",
        # Von Hand eingetragene Kaeuferreferenz (BT-10). Eine abgerechnete
        # Reservierung laesst sich in OPERA nicht mehr aendern — ohne dieses
        # Feld waere BT-10 fuer jede bereits erstellte Rechnung endgueltig,
        # und die Bestellnummer, die der Kunde nach der Abreise nennt, liesse
        # sich nirgends nachtragen.
        "buyerreference": "TEXT",
        # Wie die Positionen dastehen, von Hand gewaehlt: 'A', 'B' oder 'C'.
        # Leer heisst Vorbelegung (siehe ablauf.positionsart).
        "positionen": "TEXT",
        # In welcher XRechnung-Version die abgelegte Datei erzeugt wurde.
        # Belege von vor der Einfuehrung bleiben leer; sie sind 3.0.2.
        "xrechnung_version": "TEXT",
        # Befunde der letzten Erzeugung (Rechenpruefung und KoSIT). Getrennt vom
        # Feld 'fehler', das die Gruende fuer Sichtpruefung und Zuruecklegen
        # traegt: Vorher ueberschrieb jedes Erzeugen — auch das blosse Ansehen
        # des XML — diese Gruende, und ein Beleg verlor den Vermerk, warum er
        # in der Sichtpruefung stand.
        "pruefbefund": "TEXT",
        # Im Testlauf verarbeitet. Die Automatik nimmt solche Belege im
        # Testlauf nicht erneut: Sonst verarbeitete sie bei jedem Takt dieselben
        # aeltesten zwanzig und kam nie an den Rest.
        "testlauf_am": "TEXT",
        # Wann ein Mensch die Sichtpruefung abgeschlossen hat. Damit darf die
        # Automatik auch eine Gruppenrechnung schicken, deren Gastzuordnung
        # noch nicht an Daten bestaetigt ist — er hat sie ja angesehen.
        "freigabe_am": "TEXT",
        # Nachpruefung nach dem Versand (ablauf.nachpruefen): was sich in OPERA
        # seitdem geaendert hat — storniert oder anderer Rechnungsempfaenger.
        # Gefuellt heisst: eine offene Aufgabe, bis nachpruefung_erledigt
        # gesetzt ist. Der Status bleibt 'gesendet'; die Rechnung IST beim Kunden.
        "nachpruefung": "TEXT",
        "nachpruefung_am": "TEXT",
        "nachpruefung_erledigt": "TEXT",
        # Woran ein Befund wiedererkannt wird ("VOID>960043|NAME:12>99"). Der
        # Text taugt dafuer nicht: Er nennt den Stand des Ersatzbelegs in der
        # Arbeitsliste und Profilnamen, beides aendert sich, und eine erledigte
        # Aufgabe kam damit wieder.
        "nachpruefung_schluessel": "TEXT",
        # Empfaengerprofil (NVL(PAYEE_NAME_ID, NAME_ID)) beim Versand.
        "name_id_versand": "INTEGER",
        # Stornorechnung (app/storno.py) zu einer versendeten Rechnung, die in
        # OPERA storniert wurde: 'begonnen' vor dem Versand, 'gesendet' danach.
        # Bleibt es bei 'begonnen', ist unklar, ob die Mail hinausging — dann
        # kein zweiter Versand, ein Mensch sieht nach.
        "storno_versand": "TEXT",
        "storno_am": "TEXT",
        # Gast der Reservierung und Zimmer, fuer Anzeige und Suche in der
        # Uebersicht. Abgeleitet aus OPERA, beim Einlesen nachgetragen.
        "gastname": "TEXT", "zimmer": "TEXT",
        # Wann Gast und Zimmer zuletzt aus OPERA kamen. Leer heisst: noch nie —
        # dann holt ablauf.anzeige_nachholen sie schrittweise nach. Ohne den
        # Vermerk fragte der Nachtrag bei jeder Gruppe ohne Gast erneut nach.
        "gast_gelesen": "TEXT",
        # Wer den Beleg in OPERA erzeugt hat (FOLIO$_TAX.INSERT_USER) und sein
        # voller Name. Getrennt, weil der Name aus einer eigenen Abfrage kommt,
        # die je Haus an fehlenden Rechten scheitern kann.
        "ersteller_id": "INTEGER", "erstellt_von": "TEXT",
        # Stand der Anzeigefelder: kleiner als ANZEIGE_STAND heisst, der
        # Nachtrag (ablauf.anzeige_nachholen) hat diesen Beleg noch vor sich.
        "anzeige_stand": "INTEGER",
        "empfaenger": "TEXT", "status": "TEXT", "xml_pfad": "TEXT",
        "fehler": "TEXT", "zuerst_gesehen": "TEXT", "faellig_ab": "TEXT",
        "gesendet_am": "TEXT",
    },
    "protokoll": {
        "id": "INTEGER", "zeit": "TEXT", "bill_no": "INTEGER", "benutzer": "TEXT",
        "aktion": "TEXT", "erfolg": "INTEGER", "text": "TEXT",
    },
    "sitzungen": {
        "token": "TEXT", "benutzer": "TEXT", "rolle": "TEXT", "laeuft_ab": "TEXT",
    },
    # Seit 1.12.0: Filter "Erstellt von" je angemeldetem Benutzer — wer nach
    # dem Anmelden die Liste oeffnet, sieht gleich seine Schicht.
    "benutzer_ansicht": {"benutzer": "TEXT", "ersteller": "TEXT"},
}


def wanderung(con: sqlite3.Connection) -> list[str]:
    """Ergaenzt fehlende Spalten. Gibt zurueck, was ergaenzt wurde.
    Laeuft bei jedem Start und tut nichts, wenn alles vorhanden ist —
    auch dann nicht, wenn jemand von Hand nachgezogen hat."""
    ergaenzt = []
    for tabelle, spalten in SOLL_SPALTEN.items():
        vorhanden = {z[1] for z in con.execute(f"PRAGMA table_info({tabelle})")}
        if not vorhanden:
            continue                      # Tabelle gibt es (noch) nicht
        for name, typ in spalten.items():
            if name not in vorhanden:
                con.execute(f"ALTER TABLE {tabelle} ADD COLUMN {name} {typ}")
                ergaenzt.append(f"{tabelle}.{name}")
    return ergaenzt


def init() -> None:
    with verbindung() as con:
        # Der Index im Schema geht nur ueber Spalten, die es in protokoll von
        # Anfang an gibt — er kann also vor der Wanderung angelegt werden.
        con.executescript(SCHEMA)
        ergaenzt = wanderung(con)
        # Fuer letzte_aktion(): Die Automatik fragt bei jedem Takt danach.
        con.execute("CREATE INDEX IF NOT EXISTS protokoll_aktion ON protokoll (aktion, zeit)")
    if ergaenzt:
        logging.getLogger(__name__).info(
            "Arbeitsliste erweitert: %s", ", ".join(ergaenzt))
        protokoll("wanderung", "Spalten ergänzt: " + ", ".join(ergaenzt))


def jetzt() -> str:
    return datetime.now().isoformat(timespec="seconds")


def rechnung_anlegen(row: dict, wartezeit_minuten: int) -> bool:
    """Legt eine noch unbekannte Rechnung an. True, wenn sie neu war."""
    with verbindung() as con:
        vorhanden = con.execute(
            "SELECT 1 FROM rechnungen WHERE bill_no = ?", (row["bill_no"],)
        ).fetchone()
        if vorhanden:
            return False
        faellig = (datetime.now() + timedelta(minutes=wartezeit_minuten)).isoformat(timespec="seconds")
        con.execute(
            """INSERT INTO rechnungen
               (bill_no, resort, invoice_no, issuedate, total_net, total_gross,
                kunde, leitweg_id, firmenbezug, empfaenger_typ, empfaenger_land,
                city_ledger, name_id, gastname, zimmer, gast_gelesen, ersteller_id,
                anzeige_stand, status, zuerst_gesehen, faellig_ab)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'neu', ?, ?)""",
            (row["bill_no"], row.get("resort"), row.get("invoice_no"),
             row.get("issuedate"), row.get("total_net"), row.get("total_gross"),
             row.get("kunde"), row.get("leitweg_id"), row.get("firmenbezug"),
             row.get("empfaenger_typ"), row.get("empfaenger_land"),
             row.get("city_ledger"), row.get("name_id"),
             row.get("gastname") or None, row.get("zimmer") or None,
             # Kam die Zeile aus einer Abfrage mit Gast und Zimmer, sind sie
             # gelesen — auch wenn leer (Gruppe ohne Gast).
             jetzt() if ("gastname" in row or "zimmer" in row) else None,
             int(row.get("ersteller_id") or 0) or None,
             ANZEIGE_STAND if "ersteller_id" in row else None,
             jetzt(), faellig),
        )
    return True


# 1 = Gast und Zimmer (1.10.0), 2 = dazu der Ersteller (1.11.0).
ANZEIGE_STAND = 2


def anzeige_nachtragen(zeilen: list[dict]) -> int:
    """Gast und Zimmer aus OPERA-Zeilen in BEKANNTE Belege uebernehmen.
    Unbekannte Nummern bleiben unberuehrt (es wird nichts angelegt). Leere
    Werte aus OPERA leeren auch das Feld — sonst bliebe ein entfernter Gast
    stehen und wuerde weiter gefunden. Gibt die Zahl geaenderter Belege zurueck."""
    werte, nur_gast = [], []
    for z in zeilen or []:
        if not z.get("bill_no"):
            continue
        gast = str(z.get("gastname") or "").strip() or None
        zimmer = str(z.get("zimmer") or "").strip() or None
        if "ersteller_id" not in z:
            # Eine Zeile ohne die Spalte sagt nichts ueber den Ersteller — ihn
            # dann nicht leeren, und den Stand nicht hochsetzen.
            nur_gast.append((gast, zimmer, jetzt(), int(z["bill_no"]), gast or "", zimmer or ""))
            continue
        try:
            ersteller = (int(z["ersteller_id"]) or None) if z.get("ersteller_id") not in (None, "") else None
        except (TypeError, ValueError):
            ersteller = None
        werte.append((gast, zimmer, ersteller, ersteller, jetzt(), ANZEIGE_STAND,
                      int(z["bill_no"]), gast or "", zimmer or "", ersteller or 0, ANZEIGE_STAND))
    if not werte and not nur_gast:
        return 0
    with verbindung() as con:
        vorher = con.total_changes
        con.executemany(
            """UPDATE rechnungen SET gastname = ?, zimmer = ?, gast_gelesen = ?
                WHERE bill_no = ?
                  AND (IFNULL(gastname, '') <> ? OR IFNULL(zimmer, '') <> ?
                       OR gast_gelesen IS NULL)""", nur_gast)
        # Wechselt der Ersteller (kommt praktisch nicht vor), gilt der Name
        # nicht mehr; namen_aufloesen holt den neuen.
        con.executemany(
            """UPDATE rechnungen SET gastname = ?, zimmer = ?,
                      erstellt_von = CASE WHEN IFNULL(ersteller_id, 0) = IFNULL(?, 0)
                                          THEN erstellt_von END,
                      ersteller_id = ?, gast_gelesen = ?, anzeige_stand = ?
                WHERE bill_no = ?
                  AND (IFNULL(gastname, '') <> ? OR IFNULL(zimmer, '') <> ?
                       OR IFNULL(ersteller_id, 0) <> ?
                       OR gast_gelesen IS NULL OR IFNULL(anzeige_stand, 0) < ?)""", werte)
        return con.total_changes - vorher


# Im Filter "Erstellt von": Rechnungen ohne bekannten Ersteller (vor 1.11.0
# eingelesen und noch nicht nachgetragen).
OHNE_ERSTELLER = 0


def ersteller_bedingung(ids: list[int]) -> tuple[str, list]:
    echte = [int(i) for i in ids if int(i) != OHNE_ERSTELLER]
    teile = []
    if echte:
        teile.append("ersteller_id IN (" + ",".join("?" * len(echte)) + ")")
    if OHNE_ERSTELLER in [int(i) for i in ids]:
        # Wie in ersteller_auswahl gezaehlt: NULL und 0 sind "ohne Angabe".
        teile.append("IFNULL(ersteller_id, 0) = 0")
    return "(" + " OR ".join(teile) + ")", echte


def ersteller_auswahl() -> list[dict]:
    """Alle Ersteller der Arbeitsliste fuer den Filter: Nummer, Anzeige und
    Anzahl, nach Name sortiert. Ohne lesbaren Namen "Benutzer <Nummer>"."""
    with verbindung() as con:
        zeilen = con.execute(
            """SELECT IFNULL(ersteller_id, 0) AS id, MAX(erstellt_von) AS name, COUNT(*) AS anzahl
                 FROM rechnungen GROUP BY IFNULL(ersteller_id, 0)""").fetchall()
    aus = []
    for z in zeilen:
        i = int(z["id"])
        name = z["name"] or ("ohne Angabe" if i == OHNE_ERSTELLER else f"Benutzer {i}")
        aus.append({"id": i, "name": name, "anzahl": int(z["anzahl"])})
    # "ohne Angabe" ans Ende, sonst nach Name ohne Ruecksicht auf Gross/Klein
    return sorted(aus, key=lambda e: (e["id"] == OHNE_ERSTELLER, e["name"].casefold()))


def ersteller_filter_lesen(benutzer: str) -> list[int]:
    with verbindung() as con:
        z = con.execute("SELECT ersteller FROM benutzer_ansicht WHERE benutzer = ?",
                        (benutzer or "",)).fetchone()
    if not z or not z["ersteller"]:
        return []
    try:
        return [int(x) for x in str(z["ersteller"]).split(",") if x.strip()]
    except ValueError:
        return []


def ersteller_filter_loeschen(benutzer: str) -> None:
    with verbindung() as con:
        con.execute("DELETE FROM benutzer_ansicht WHERE benutzer = ?", (benutzer or "",))


def ersteller_filter_setzen(benutzer: str, ids: list[int]) -> None:
    wert = ",".join(str(int(i)) for i in sorted(set(ids)))
    with verbindung() as con:
        con.execute("INSERT INTO benutzer_ansicht (benutzer, ersteller) VALUES (?, ?) "
                    "ON CONFLICT(benutzer) DO UPDATE SET ersteller = excluded.ersteller",
                    (benutzer or "", wert))


def ersteller_ohne_namen() -> list[int]:
    with verbindung() as con:
        return [r[0] for r in con.execute(
            "SELECT DISTINCT ersteller_id FROM rechnungen "
            "WHERE ersteller_id IS NOT NULL AND erstellt_von IS NULL")]


def namen_setzen(namen: dict[int, str]) -> None:
    with verbindung() as con:
        con.executemany("UPDATE rechnungen SET erstellt_von = ? "
                        "WHERE ersteller_id = ? AND erstellt_von IS NULL",
                        [(n, i) for i, n in namen.items()])


def ohne_gast_gelesen(hoechstens: int) -> list[int]:
    """Belege, deren Anzeigefelder (Gast, Zimmer, Ersteller) noch nicht auf dem
    Stand ANZEIGE_STAND sind — neueste zuerst."""
    with verbindung() as con:
        return [r[0] for r in con.execute(
            "SELECT bill_no FROM rechnungen "
            "WHERE gast_gelesen IS NULL OR IFNULL(anzeige_stand, 0) < ? "
            "ORDER BY bill_no DESC LIMIT ?", (ANZEIGE_STAND, int(hoechstens)))]


def gast_gelesen_vermerken(bill_no: int) -> None:
    """In OPERA nicht (mehr) zu finden: nicht bei jedem Lauf erneut fragen."""
    setzen(bill_no, gast_gelesen=jetzt(), anzeige_stand=ANZEIGE_STAND)


def rechnung(bill_no: int) -> dict | None:
    with verbindung() as con:
        r = con.execute("SELECT * FROM rechnungen WHERE bill_no = ?", (bill_no,)).fetchone()
    return dict(r) if r else None


# Wonach sich sortieren laesst. Eine Positivliste, keine durchgereichte
# Zeichenkette: Der Spaltenname geht unmaskiert in die Abfrage, alles andere
# waere eine Einschleusung.
SORTIERBAR = {
    "bill_no": "bill_no", "issuedate": "issuedate", "kunde": "kunde",
    "firmenbezug": "firmenbezug", "total_net": "total_net",
    "total_gross": "total_gross", "empfaenger": "empfaenger",
    "status": "status", "faellig_ab": "faellig_ab",
    "gastname": "gastname", "zimmer": "zimmer",
    # Wie angezeigt: ohne lesbaren Namen "Benutzer <Nummer>".
    "erstellt_von": "COALESCE(erstellt_von, 'Benutzer ' || ersteller_id)",
}


def liste(status: str | None = None, limit: int = 300,
          sortieren: str = "", richtung: str = "", suche: str = "",
          ab_datum: str = "", bis_datum: str = "", reiter: bool = False,
          ersteller: list[int] | None = None) -> list[dict]:
    """ab_datum / bis_datum (JJJJ-MM-TT): nur Rechnungen mit Rechnungsdatum
    ab bzw. bis einschliesslich diesem Tag — fuer die Anzeige "letzte N Tage"
    und den Zeitraum von/bis. Leer: keine Grenze.

    ersteller: nur Rechnungen dieser OPERA-Benutzer (FOLIO$_TAX.INSERT_USER).
    OHNE_ERSTELLER steht fuer Rechnungen ohne bekannten Ersteller. Leer oder
    None: kein Filter."""
    sql = "SELECT * FROM rechnungen"
    args: list = []
    bedingungen: list[str] = []
    if ersteller:
        bed, arg = ersteller_bedingung(ersteller)
        bedingungen.append(bed)
        args += arg
    if ab_datum:
        bedingungen.append("issuedate >= ?")
        args.append(ab_datum)
    if bis_datum:
        # Nur der Tag zaehlt: Steht im Feld je eine Uhrzeit dahinter, faellt
        # der letzte Tag sonst heraus.
        bedingungen.append("substr(issuedate, 1, 10) <= ?")
        args.append(bis_datum)
    # Die Reiter der Uebersicht (reiter=True) trennen "Unter Mindestbetrag"
    # von "Pruefung". Interne Aufrufer (Aufraeumen, Texte angleichen) sehen
    # weiter JEDE Rechnung im Status pruefung.
    nur_mb = f"(IFNULL(fehler, '') LIKE '{MINDESTBETRAG_TEXT}%' AND fehler NOT LIKE '% · %')"
    if status == MINDESTBETRAG:
        bedingungen.append(f"status = 'pruefung' AND {nur_mb}")
    elif status == "pruefung" and reiter:
        bedingungen.append(f"status = 'pruefung' AND NOT {nur_mb}")
    elif status:
        bedingungen.append("status = ?")
        args.append(status)
    begriff = (suche or "").strip()
    if begriff:
        # Rechnungsnummer, Belegnummer, Kunde, Empfaenger, Kaeuferreferenz,
        # Gastname, Zimmer und Ersteller.
        # Wer eine Nummer sucht, hat sie meist vollstaendig; wer einen Namen
        # sucht, selten — deshalb ueberall LIKE.
        felder = ("CAST(bill_no AS TEXT)", "invoice_no", "kunde",
                  "empfaenger", "buyerreference", "gastname",
                  # Eine reine Zahl ist eine Rechnungs- oder Zimmernummer, kein
                  # "Benutzer 12" — sonst kaemen bei "12" alle seine Belege mit.
                  "erstellt_von" if begriff.isdigit()
                  else "COALESCE(erstellt_von, 'Benutzer ' || ersteller_id)")
        # Auch in der anderen Schreibweise: Die Liste zeigt seit 1.5.4 den
        # Alternate Name ("Müller"), in OPERA steht oft "Mueller".
        varianten = umlaut_varianten(begriff)
        bedingungen.append("(" + " OR ".join(f"{f} LIKE ?" for f in felder
                                             for _ in varianten) + ")")
        args += [f"%{v}%" for _ in felder for v in varianten]
        # Das Zimmer genau: "12" soll Zimmer 12 finden, nicht 112, 1207 und
        # jede Rechnungsnummer mit einer 12 darin (die findet LIKE oben ohnehin).
        bedingungen[-1] = bedingungen[-1][:-1] + " OR zimmer = ? COLLATE NOCASE)"
        args.append(begriff)
    if bedingungen:
        sql += " WHERE " + " AND ".join(bedingungen)
    spalte = SORTIERBAR.get(sortieren or "")
    ab = "DESC" if (richtung or "ab").lower() != "auf" else "ASC"
    if spalte:
        # Leere Felder ans Ende, egal in welcher Richtung — eine Liste, die
        # mit zwanzig Leerzeilen beginnt, beantwortet keine Frage.
        # Zimmer erst nach Laenge: als Text kaeme "1412" vor "207".
        wert = (f"LENGTH({spalte}) {ab}, {spalte}" if spalte == "zimmer"
                else f"{spalte} COLLATE NOCASE" if spalte == "gastname"
                or spalte.startswith("COALESCE(erstellt_von") else spalte)
        sql += f" ORDER BY (({spalte} IS NULL) OR ({spalte} = '')), {wert} {ab}, bill_no DESC"
    else:
        sql += " ORDER BY issuedate DESC, bill_no DESC"
    sql += " LIMIT ?"
    args.append(limit)
    with verbindung() as con:
        return [dict(r) for r in con.execute(sql, args)]


def setzen(bill_no: int, **felder) -> None:
    if not felder:
        return
    zuweisung = ", ".join(f"{k} = ?" for k in felder)
    with verbindung() as con:
        con.execute(f"UPDATE rechnungen SET {zuweisung} WHERE bill_no = ?",
                    (*felder.values(), bill_no))


def faellige(max_anzahl: int, city_ledger: bool = False, testlauf: bool = False) -> list[dict]:
    """Rechnungen, die automatisch versendet werden duerfen.

    City-Ledger-Rechnungen bleiben aussen vor, solange city_ledger nicht
    ausdruecklich gesetzt ist. Sie sind nicht bezahlt, sondern stehen beim
    Debitor offen — sie gehen die Debitorenbuchhaltung an, wo gegen das Konto
    gebucht, gemahnt und verrechnet wird. Dass so eine Rechnung ohne Blick
    hinausgeht, ist etwas anderes als bei einer bezahlten Gastrechnung.
    Von Hand versendbar bleiben sie."""
    bedingung = "" if city_ledger else " AND COALESCE(city_ledger, 0) <= 0"
    if testlauf:
        bedingung += " AND testlauf_am IS NULL"
    with verbindung() as con:
        return [dict(r) for r in con.execute(
            f"""SELECT * FROM rechnungen
                WHERE status IN ('neu', 'bereit')   -- 'pruefung' bewusst NICHT
                  AND faellig_ab <= ?
                  AND empfaenger IS NOT NULL AND empfaenger <> ''
                  {bedingung}
                ORDER BY faellig_ab LIMIT ?""",
            (jetzt(), max_anzahl))]


def protokoll(aktion: str, text: str = "", bill_no: int | None = None,
              benutzer: str = "system", erfolg: bool = True) -> None:
    with verbindung() as con:
        con.execute(
            "INSERT INTO protokoll (zeit, bill_no, benutzer, aktion, erfolg, text) VALUES (?,?,?,?,?,?)",
            (jetzt(), bill_no, benutzer, aktion, 1 if erfolg else 0, text[:4000]),
        )


def protokoll_lesen(limit: int = 200, bill_no: int | None = None) -> list[dict]:
    sql = "SELECT * FROM protokoll"
    args: list = []
    if bill_no:
        sql += " WHERE bill_no = ?"
        args.append(bill_no)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with verbindung() as con:
        return [dict(r) for r in con.execute(sql, args)]


def erste_aktion(aktion: str) -> str | None:
    """Zeitpunkt des aeltesten Protokolleintrags dieser Aktion, oder None."""
    with verbindung() as con:
        z = con.execute("SELECT MIN(zeit) FROM protokoll WHERE aktion = ?", (aktion,)).fetchone()
    return z[0] if z and z[0] else None


def erste_aktion_ab(aktion: str, ab: str) -> str | None:
    """Zeitpunkt des aeltesten Eintrags dieser Aktion ab einem Zeitpunkt."""
    with verbindung() as con:
        z = con.execute("SELECT MIN(zeit) FROM protokoll WHERE aktion = ? AND zeit >= ?",
                        (aktion, ab)).fetchone()
    return z[0] if z and z[0] else None


def letzte_aktion(aktion: str) -> str | None:
    """Zeitpunkt des juengsten Protokolleintrags dieser Aktion, oder None."""
    with verbindung() as con:
        z = con.execute("SELECT MAX(zeit) FROM protokoll WHERE aktion = ?", (aktion,)).fetchone()
    return z[0] if z and z[0] else None


def offene_aufgaben() -> list[dict]:
    """Versendete Belege mit einem Befund der Nachpruefung, der noch nicht
    erledigt ist — die Aufgabenliste."""
    with verbindung() as con:
        zeilen = con.execute(
            "SELECT * FROM rechnungen WHERE nachpruefung IS NOT NULL AND nachpruefung <> '' "
            "AND (nachpruefung_erledigt IS NULL OR nachpruefung_erledigt = '') "
            "ORDER BY nachpruefung_am DESC, bill_no DESC").fetchall()
    return [dict(z) for z in zeilen]


def gesendet_seit(grenze: str) -> list[dict]:
    """Versendete Belege mit gesendet_am ab grenze (ISO-Zeit)."""
    with verbindung() as con:
        zeilen = con.execute("SELECT * FROM rechnungen WHERE status = 'gesendet' "
                             "AND gesendet_am >= ? ORDER BY gesendet_am", (grenze,)).fetchall()
    return [dict(z) for z in zeilen]
