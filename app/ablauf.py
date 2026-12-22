"""Der Ablauf einer Rechnung: einlesen, pruefen, XML bauen, versenden.
Wird sowohl von der Oberflaeche als auch von der Automatik benutzt —
damit gilt fuer den Knopfdruck und den Automatiklauf dieselbe Logik."""
from __future__ import annotations
import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path

from . import opera, pfade, store, storno, validate, xml_build, mailer

log = logging.getLogger(__name__)
# An einer Stelle formuliert, damit Setzen und Wiedererkennen nicht
# auseinanderlaufen — eine Textsuche nach einem anderswo geschriebenen Satz
# ist genau die Art Kopplung, die still bricht.
HINWEIS_OHNE_ADRESSE = ("Am Empfängerprofil ist keine E-Mail-Adresse hinterlegt "
                        "— Adresse eintragen oder Profil pflegen")
# Es gibt einen Eintrag, aber er taugt nicht als Empfaenger: mehrere Adressen
# in einem Feld, ein Name davor, ein Semikolon. Wer das als "keine Adresse"
# meldet, schickt jemanden zu einem Profil, an dem sehr wohl etwas steht.
HINWEIS_ADRESSE_UNBRAUCHBAR = ("Am Empfängerprofil steht keine einzelne gültige E-Mail-Adresse "
                               "(mehrere Adressen in einem Feld?) — in OPERA auf eine Adresse "
                               "zurückschneiden")
TRENNER = " · "


def hinweis_dazu(vorher: str | None, hinweis: str) -> str:
    """Einen Hinweis ergaenzen, ohne die vorhandenen zu verlieren."""
    teile = [x.strip() for x in (vorher or "").split(TRENNER) if x.strip()]
    if hinweis not in teile:
        teile.append(hinweis)
    return TRENNER.join(teile)


# Vermerk am Beleg, wenn die Vorpruefung den Versand angehalten hat.
VORPRUEFUNG_FEHLGESCHLAGEN = "Vorprüfung fehlgeschlagen — Befund auf der Detailseite"


def vorpruefung_bereinigen(bill_no: int, hinweise: list[str], benutzer: str = "system") -> bool:
    """Alte Befunde wegraeumen, wenn die Vorpruefung HEUTE nichts mehr findet.

    Ein Beleg, den die Vorpruefung einmal angehalten hat, stand auf 'fehler'
    mit dem Vermerk oben — und blieb dort, auch nachdem die Ursache behoben
    war (etwa eine Pruefung, die eine Eigenart aelterer OPERA-Versionen nicht
    kannte). Die Detailseite zeigte die Positionen sauber und den Versand
    moeglich, Liste und Sichtpruefung aber weiter rot. Die Automatik nimmt
    'fehler' nie wieder auf.

    Weggeraeumt wird NUR, was von der Vorpruefung stammt: der Vermerk und der
    gespeicherte Pruefbefund. Steht daneben etwas anderes — vor allem 'Versand
    begonnen, Ergebnis nicht bestaetigt' —, bleibt der Beleg auf 'fehler';
    sonst ginge eine vielleicht schon versendete Rechnung ein zweites Mal.
    Bleibt nichts uebrig, geht er zurueck auf 'neu'."""
    if hinweise:
        return False
    satz = store.rechnung(bill_no) or {}
    if not satz or satz.get("status") in ("gesendet", "ignoriert"):
        return False
    aenderung: dict = {}
    if satz.get("pruefbefund"):
        aenderung["pruefbefund"] = None
    if satz.get("status") == "fehler" and VORPRUEFUNG_FEHLGESCHLAGEN in (satz.get("fehler") or ""):
        rest = hinweis_weg(satz.get("fehler"), VORPRUEFUNG_FEHLGESCHLAGEN)
        aenderung["fehler"] = rest
        if not rest:
            aenderung["status"] = "neu"
    if not aenderung:
        return False
    store.setzen(bill_no, **aenderung)
    store.protokoll("pruefung", "Vorprüfung jetzt ohne Befund — alter Befund entfernt"
                    + (", Status wieder neu" if aenderung.get("status") == "neu" else ""),
                    bill_no=bill_no, benutzer=benutzer)
    return True


def hinweis_weg(vorher: str | None, hinweis: str) -> str | None:
    """Einen Hinweis herausnehmen und die anderen stehen lassen.

    Frueher wurde das ganze Feld geleert. Damit verschwand mit der geloesten
    Adressfrage auch der Grund, aus dem der Beleg sonst noch in der
    Sichtpruefung stand — etwa die Firma an der Reservierung."""
    teile = [x.strip() for x in (vorher or "").split(TRENNER) if x.strip() and x.strip() != hinweis]
    return TRENNER.join(teile) or None
BASE = pfade.PROGRAMM


HINWEIS_MINDESTBETRAG = "Unter Mindestbetrag"


def unter_mindestbetrag(brutto: float, grenze: float) -> str:
    """Der Grund in der Sichtpruefung. Beginnt immer mit
    HINWEIS_MINDESTBETRAG — daran erkennt die Liste das Kennzeichen."""
    return (f"{HINWEIS_MINDESTBETRAG} ({brutto:.2f} € < {grenze:.2f} €) — "
            "wird nicht automatisch versendet")


def zahlungen_grund(kopf: dict) -> str:
    """Warum die Zahlungen einer Rechnung nicht sicher eingeordnet sind — oder
    "" wenn doch. Fuer die Automatik (zurueckhalten) und die Detailseite."""
    unbekannt = kopf.get("zahlungscodes_unbekannt") or []
    if unbekannt:
        return ("Zahlungscode " + ", ".join(unbekannt) + " ist noch nicht eingeordnet — "
                "unter Konfiguration → Zahlungsarten einordnen, speichern und die Rechnung freigeben")
    if kopf.get("zahlungen_unplausibel"):
        return ("Zahlungsbuchungen ergeben mehr als den Rechnungsbetrag — "
                "Konfiguration → Zahlungsarten prüfen, dann die Rechnung freigeben")
    return ""


def zur_pruefung(bill_no: int, grund: str) -> None:
    """Einen Beleg in die Sichtpruefung legen und den Grund DAZUschreiben.

    Vorher setzte jede Stelle das Fehlerfeld neu. Bei einem neuen Beleg mit
    Firma an der Reservierung UND ohne Adresse ueberschrieb der zweite Grund
    den ersten; sobald die Adresse gepflegt war, gab _auffrischen den Beleg
    frei, und die Automatik versendete ihn ohne die zugesicherte Pruefung."""
    vorher = (store.rechnung(bill_no) or {}).get("fehler")
    store.setzen(bill_no, status="pruefung", fehler=hinweis_dazu(vorher, grund))


def _ordner(cfg: dict, schluessel: str) -> Path:
    """Die Ablage der erzeugten Rechnungen. Relative Angaben gelten gegenueber
    der INSTALLATION, nicht gegenueber dem Programm.

    Der Unterschied entscheidet ueber aufbewahrungspflichtige Belege: In der
    Konfiguration steht "data/xml". Loeste das gegen das Programmverzeichnis
    auf, laegen die Rechnungen in der Freigabe — und das Aufraeumen alter
    Freigaben loeschte sie nach der dritten Aktualisierung."""
    pfad = pfade.im_bestand(cfg["ablage"][schluessel])
    pfad.mkdir(parents=True, exist_ok=True)
    return pfad


HINWEIS_OHNE_TSE = ("Beleg ohne TSE-Nummer — er war nie beim Fiskalsystem. Bitte in OPERA "
                    "prüfen, ob er ausgegeben wurde")
HINWEIS_VOR_UMSTELLUNG = ("Voraus-, Zwischen- oder Anzahlungsrechnung von vor der Umstellung — "
                          "eine spätere Rechnung kann sie schon verrechnet haben. Ansehen, "
                          "bevor sie nachträglich hinausgeht")
# Dasselbe in einer OPERA ohne DOCUMENT_TYPE (docs/16_OPERA_OHNE_DOCUMENT_TYPE.md).
# Dort ist die Belegart unbekannt, und jeder Altbeleg faellt unter die Regel,
# auch die gewoehnliche Endrechnung. Der Text oben behauptete dann eine Voraus-,
# Zwischen- oder Anzahlungsrechnung, die es nicht gab (gesehen 17.11.2026 im
# neu eingerichteten Haus). Erkennbar bleibt dort nur die Anzahlung, am Status.
HINWEIS_VOR_ERSTEM_EINLESEN = ("Beleg von vor dem ersten Einlesen — die Belegart ist in dieser "
                               "OPERA-Version nicht erkennbar. Ansehen, bevor er nachträglich "
                               "hinausgeht")
HINWEIS_ANZAHLUNG_VOR_ERSTEM = ("Anzahlungsrechnung von vor dem ersten Einlesen — eine spätere "
                                "Rechnung kann sie schon verrechnet haben. Ansehen, bevor sie "
                                "nachträglich hinausgeht")
HINWEISE_VOR_UMSTELLUNG = (HINWEIS_VOR_UMSTELLUNG, HINWEIS_VOR_ERSTEM_EINLESEN,
                           HINWEIS_ANZAHLUNG_VOR_ERSTEM)
# Seit wann jeder gueltige Beleg eingelesen wird, nicht nur die Endrechnung.
# Beim ersten Einlesen danach festgehalten (Protokoll), damit der Altbestand
# des Zeitfensters nicht auf einen Schlag automatisch hinausgeht.
UMSTELLUNG_BELEGARTEN = "umstellung_belegarten"
# Vergibt das Haus TSE-Nummern? Beim Einlesen festgestellt, fuer das
# Aufnehmen von Hand gemerkt. None: noch nicht eingelesen.
_tse_im_haus: bool | None = None


# Gemessen (30.10.2026, 104 Belege in 90 Tagen): trotz des Namens keine Kopie,
# sondern ein Anzahlungsbeleg mit eigener Zahlung, eigenen Buchungszeilen und
# eigener TSE-Nummer, ohne Verweis auf ein Original. Wie OPERA den Typ
# vergibt, steht nirgends in der Datenbank. Entscheidung des Hauses: geht als
# Anzahlungsrechnung hinaus, aber nie automatisch — immer erst nach Sichtpruefung.
HINWEIS_COPY_OF_INVOICE = ("Belegart „COPY OF INVOICE“ — in OPERA trotz des Namens eine eigene "
                           "Anzahlungsrechnung mit eigener Zahlung und TSE-Nummer. Geht nie "
                           "automatisch hinaus: Betrag und Zahlung prüfen, dann freigeben")


def _neue_belegart(r: dict) -> bool:
    """Ein Beleg, der vor der Umstellung NICHT eingelesen wurde: alles ausser
    der Endrechnung (STATUS OK, DOCUMENT_TYPE INVOICE)."""
    status = str(r.get("beleg_status") or "").strip().upper()
    art = str(r.get("document_type") or "").strip().upper()
    return ("beleg_status" in r and status != "OK") or ("document_type" in r and art != "INVOICE")


def belegart_bekannt(gelesen: list[dict]) -> bool:
    """Fuehrt diese OPERA eine Belegart? Ohne DOCUMENT_TYPE ersetzt die
    Abfrage die Spalte durch NULL — dann ist sie an keinem Beleg gefuellt."""
    return any(str(r.get("document_type") or "").strip() for r in gelesen)


def hinweis_vor_umstellung(cfg: dict, r: dict, bekannt: bool) -> str:
    """Der passende Text fuer einen Altbeleg: genau, wenn die Belegart
    bekannt ist; sonst ehrlich, und die Anzahlung am Status erkannt."""
    if bekannt:
        return HINWEIS_VOR_UMSTELLUNG
    status = str(r.get("beleg_status") or "").strip().upper()
    if status and status == opera.anzahlung_status(cfg).upper():
        return HINWEIS_ANZAHLUNG_VOR_ERSTEM
    return HINWEIS_VOR_ERSTEM_EINLESEN


def _vor_umstellung_text(fehler: str | None) -> str | None:
    teile = [x.strip() for x in (fehler or "").split(TRENNER)]
    return next((h for h in HINWEISE_VOR_UMSTELLUNG if h in teile), None)


def vor_umstellung_texte_angleichen(cfg: dict, gelesen: list[dict], bekannt: bool) -> int:
    """Schon gesetzte Hinweise auf den passenden Text umstellen. Belege, die
    gerade nicht im Zeitfenster stehen, bekommen den allgemeinen Text der
    unbekannten Belegart. Gibt die Anzahl zurueck."""
    if bekannt:
        return 0
    nach_nummer = {int(r["bill_no"]): r for r in gelesen if r.get("bill_no") is not None}
    zahl = 0
    for rec in store.liste("pruefung", limit=100000):
        alt = _vor_umstellung_text(rec.get("fehler"))
        if not alt:
            continue
        neu = hinweis_vor_umstellung(cfg, nach_nummer.get(int(rec["bill_no"]), {}), False)
        if neu == alt:
            continue
        store.setzen(rec["bill_no"], fehler=hinweis_dazu(hinweis_weg(rec.get("fehler"), alt), neu))
        zahl += 1
    return zahl


def vor_umstellung_aufraeumen(umstellung: str) -> int:
    """Den Hinweis "vor der Umstellung" dort entfernen, wo er nie hingehoerte:
    an Belegen vom Tag der Umstellung, die erst NACH dem ersten Lauf erstmals
    gesehen wurden. Die bekamen ihn bis 06.11.2026 faelschlich (siehe
    einlesen). Was der erste Lauf vorfand, ist Altbestand und behaelt ihn.
    Ohne anderen Grund gehen sie aus der Sichtpruefung zurueck auf 'neu'.
    Gibt die Anzahl zurueck."""
    tag = umstellung[:10]
    # Das Ende des ersten Laufs: sein Abschlussvermerk. Fehlt er (der erste
    # Lauf laeuft gerade), wird nichts angefasst.
    ende_erstlauf = store.erste_aktion_ab("einlesen", umstellung)
    if not ende_erstlauf:
        return 0
    zahl = 0
    for r in store.liste("pruefung", limit=100000):
        alt = _vor_umstellung_text(r.get("fehler"))
        if not alt:
            continue
        if not ((r.get("zuerst_gesehen") or "") > ende_erstlauf
                and str(r.get("issuedate") or "")[:10] >= tag):
            continue
        rest = hinweis_weg(r.get("fehler"), alt)
        felder: dict = {"fehler": rest}
        if not rest:
            felder["status"] = "neu"
        store.setzen(r["bill_no"], **felder)
        store.protokoll("pruefung", "Hinweis 'vor der Umstellung' entfernt — der Beleg ist neuer",
                        bill_no=r["bill_no"])
        zahl += 1
    return zahl


def _tse_hinweis_aufheben(bill_no: int) -> None:
    """Die TSE-Nummer ist inzwischen da: Der Hinweis faellt weg, und ohne
    anderen Grund geht der Beleg aus der Sichtpruefung zurueck. OPERA traegt
    sie Sekunden bis Minuten nach dem Beleg ein — ein Einlesen genau dazwischen
    legte den Beleg sonst dauerhaft mit falschem Grund ab."""
    bekannt = store.rechnung(bill_no) or {}
    if bekannt.get("status") in ("gesendet", "ignoriert"):
        return
    if HINWEIS_OHNE_TSE not in (bekannt.get("fehler") or ""):
        return
    rest = hinweis_weg(bekannt.get("fehler"), HINWEIS_OHNE_TSE)
    felder = {"fehler": rest}
    if bekannt.get("status") == "pruefung" and not rest:
        felder["status"] = "neu"
    store.setzen(bill_no, **felder)
    store.protokoll("pruefung", "TSE-Nummer inzwischen vorhanden", bill_no=bill_no)


def belegart_gruende(cfg: dict, r: dict, tse_im_haus: bool = True) -> list[str]:
    """Ist der Beleg eine Rechnung, die als XRechnung hinausgehen darf?
    Gibt die Gruende zurueck, die dagegen sprechen — leer heisst ja.

    Jeder gueltige Beleg ist eine Rechnung, gleich welcher Belegart
    (docs/16_OPERA_OHNE_DOCUMENT_TYPE.md): Schluss-, Voraus- und
    Zwischenrechnung (STATUS OK) und der Anzahlungsbeleg, alle als Typ 380.
    Vorher ging nur DOCUMENT_TYPE 'INVOICE' hinaus — Vorausrechnungen, im
    gemessenen Haus zu 79 % Firmenbuchungen und oft die einzige Rechnung
    ueber ihre Naechte, bekamen nie eine XRechnung.

    tse_im_haus: Nur wenn das Haus ueberhaupt TSE-Nummern vergibt, ist eine
    fehlende ein Befund. Sonst stuende in einem Haus ohne TSE jeder Beleg in
    der Sichtpruefung."""
    gruende: list[str] = []
    status = str(r.get("beleg_status") or "").strip().upper()
    if "beleg_status" in r and not opera.gueltiger_status(cfg, status):
        gruende.append(f"Belegstatus {status or 'leer'} — kein gültiger Beleg")
    art = str(r.get("document_type") or "").strip().upper()
    if art == "COPY OF INVOICE":
        gruende.append(HINWEIS_COPY_OF_INVOICE)
    if str(r.get("folio_type") or "").strip().upper() == "INTERNAL":
        gruende.append("Interne Umbuchung (FOLIO_TYPE INTERNAL), keine Rechnung an einen Gast")
    if tse_im_haus and "fiscal_bill_no" in r and not str(r.get("fiscal_bill_no") or "").strip():
        gruende.append(HINWEIS_OHNE_TSE)
    return gruende


def einlesen(cfg: dict, tage: int | None = None) -> dict:
    """Holt neue Rechnungen aus OPERA in die Arbeitsliste. Gibt eine Aufstellung
    zurueck: wie viele gelesen, aufgenommen, uebersprungen und warum. Ohne die
    waere nicht nachvollziehbar, warum von 300 Rechnungen 12 uebrig bleiben."""
    a = cfg["automatik"]
    s = cfg.get("auswahl") or {}
    p_auswahl = cfg.get("property") or {}
    zahlen = {"gelesen": 0, "neu": 0, "bekannt": 0, "pruefung": 0,
              "ohne_firmenbezug": 0, "ausland": 0, "zu_klein": 0, "nullbeleg": 0}
    neu = 0
    gelesen = opera.kandidaten(cfg, tage)
    zahlen["gelesen"] = len(gelesen)
    # Vergibt das Haus TSE-Nummern? Dann ist ein Beleg ohne eine ein Befund.
    global _tse_im_haus
    tse_im_haus = any(str(r.get("fiscal_bill_no") or "").strip() for r in gelesen)
    _tse_im_haus = tse_im_haus
    umstellung = store.erste_aktion(UMSTELLUNG_BELEGARTEN)
    erstlauf = not umstellung
    bekannt = belegart_bekannt(gelesen)
    if erstlauf:
        store.protokoll(UMSTELLUNG_BELEGARTEN, "Ab jetzt wird jeder gültige Beleg eingelesen, "
                        "nicht nur die Endrechnung. " + (
                            "Ältere Voraus-, Zwischen- und Anzahlungsrechnungen gehen zur Sichtprüfung."
                            if bekannt else "Die Belegart ist in dieser OPERA-Version nicht "
                            "erkennbar: Belege von vor dem ersten Einlesen gehen zur Sichtprüfung."))
        umstellung = store.jetzt()
    umstellungstag = umstellung[:10]
    vor_umstellung_aufraeumen(umstellung)
    vor_umstellung_texte_angleichen(cfg, gelesen, bekannt)
    # Gast und Zimmer sind reine Anzeige. Aufgefrischt wird fuer JEDEN
    # gelesenen Beleg, der schon in der Arbeitsliste steht — vor den Filtern
    # unten, auch bei versendeten. Was nicht im Fenster liegt, holt
    # anzeige_nachholen() am Ende nach, ohne etwas anzulegen.
    store.anzeige_nachtragen(gelesen)
    for r in gelesen:
        bezug = r.get("firmenbezug") or "-"

        # Das benutzerdefinierte Kennzeichen an der Firmenkartei. Was ein
        # Eintrag dort BEDEUTET, entscheidet das Haus: Bei einem gewachsenen
        # Karteibestand ist
        # "erlaubt" nur praktikabel, wenn jemand sie vorher anfasst — deshalb
        # ist "schliesst_aus" die Vorgabe. Ein leerer Feldname ueberspringt die
        # Stufe ganz, dann gilt die Auswahl wie bisher.
        kennzeichen = str(r.get("erechnung_kennzeichen") or "").strip()
        bedeutung = (p_auswahl.get("udf_erechnung_bedeutung") or "schliesst_aus").lower()
        if (p_auswahl.get("udf_erechnung") or "").strip():
            if bedeutung == "erlaubt" and not kennzeichen:
                zahlen["ohne_kennzeichen"] = zahlen.get("ohne_kennzeichen", 0) + 1
                continue
            if bedeutung != "erlaubt" and kennzeichen:
                zahlen["ausgeschlossen"] = zahlen.get("ausgeschlossen", 0) + 1
                continue

        # Kein Anhaltspunkt fuer eine Firma — nicht aufnehmen.
        if a.get("nur_mit_firmenbezug", True) and bezug == "-":
            zahlen["ohne_firmenbezug"] += 1
            continue
        # Firma nur an der Reservierung: der Zahler kann eine Privatperson sein.
        if bezug == "RESERVIERUNG" and not s.get("reservierungsfirma_aufnehmen", True):
            zahlen["ohne_firmenbezug"] += 1
            continue
        # Ausland aussortieren. Ein leeres Land wird NICHT stillschweigend als
        # Inland gewertet — die Rechnung kommt in die Pruefung, damit sie
        # nicht unbemerkt verschwindet.
        land = (r.get("empfaenger_land") or "").upper()
        inland = [k.upper() for k in (s.get("inlandskennzeichen") or ["DE"])]
        if s.get("nur_inland", True) and land and land not in inland:
            zahlen["ausland"] += 1
            continue
        ohne_land = s.get("nur_inland", True) and not land
        # Die Betragsgrenze gilt nur fuer POSITIVE Betraege. Vorher lief sie
        # zuerst und verglich auch negative dagegen: Mit der Vorgabe 0 fiel
        # damit jeder negative Beleg als "unter dem Mindestbetrag" heraus —
        # unsichtbar, in keinem Status, und in der Aufstellung unter einer
        # Regel gezaehlt, die niemand gesetzt hat. Der Zweig weiter unten, der
        # ihn sichtbar zuruecklegen sollte, war damit nie erreichbar.
        #
        # Seit 1.5.4 fallen Kleinbetraege nicht mehr heraus: Sie stehen in der
        # Liste, gekennzeichnet "Unter Mindestbetrag", in der Sichtpruefung —
        # die Automatik versendet sie nicht, von Hand geht es.
        brutto = float(r.get("total_gross") or 0)
        grenze = float(s.get("mindestbetrag_brutto") or 0)
        zu_klein = 0 < brutto < grenze
        satz = {
            "bill_no": int(r["bill_no"]),
            "resort": cfg["property"]["resort"],
            "invoice_no": str(r.get("invoice_no") or ""),
            "issuedate": r.get("issuedate"),
            "total_net": float(r.get("total_net") or 0),
            "total_gross": float(r.get("total_gross") or 0),
            "kunde": r.get("company_name") or r.get("payee_name") or "",
            "leitweg_id": r.get("leitweg_id"),
            "empfaenger_typ": r.get("empfaenger_typ"),
            "empfaenger_land": r.get("empfaenger_land"),
            "city_ledger": float(r.get("city_ledger") or 0),
            "gastname": str(r.get("gastname") or "").strip(),
            "zimmer": str(r.get("zimmer") or "").strip(),
            "ersteller_id": r.get("ersteller_id"),
            "name_id": int(r["name_id"]) if r.get("name_id") else None,
        }
        satz["firmenbezug"] = bezug
        if store.rechnung_anlegen(satz, int(a.get("wartezeit_minuten", 120))):
            neu += 1
            # Firma nur an der Reservierung: nie ohne Sichtpruefung versenden.
            # Ein Beleg kann MEHRERE Gruende haben — gezaehlt wird er trotzdem
            # einmal. Sonst nennt der Bericht mehr Sichtpruefungen, als es
            # Rechnungen gibt.
            in_pruefung = False
            if bezug == "RESERVIERUNG" and s.get("reservierungsfirma_pruefen", True):
                zur_pruefung(satz["bill_no"], "Firma hängt an der Reservierung, nicht am Zahler — bitte prüfen")
                store.protokoll("pruefung", "Firma an der Reservierung — Sichtprüfung",
                                bill_no=satz["bill_no"])
                in_pruefung = True
            if ohne_land:
                zur_pruefung(satz["bill_no"], "Am Empfängerprofil ist kein Land gepflegt — Inland prüfen")
                store.protokoll("pruefung", "kein Land am Profil", bill_no=satz["bill_no"])
                in_pruefung = True
            if zu_klein:
                grund = unter_mindestbetrag(brutto, grenze)
                zur_pruefung(satz["bill_no"], grund)
                store.protokoll("pruefung", grund, bill_no=satz["bill_no"])
                zahlen["zu_klein"] += 1
                in_pruefung = True
            gruende = belegart_gruende(cfg, r, tse_im_haus)
            # "Vor der Umstellung" heisst: VOR dem Tag der Umstellung, oder am
            # Tag selbst, aber nur im ersten Lauf — da ist alles Vorhandene
            # Altbestand. Vorher galt "<=" fuer jeden Lauf: Jeder Beleg vom Tag
            # der Umstellung bekam den Hinweis, auch die danach entstandenen.
            # In einem Haus mit aelterer OPERA ohne DOCUMENT_TYPE gilt jeder
            # Beleg als "neue Belegart" — dort traf es ALLE frischen Rechnungen
            # des Tages, auch ganz gewoehnliche.
            tag = str(satz.get("issuedate") or "")[:10]
            if _neue_belegart(r) and (tag < umstellungstag or (erstlauf and tag == umstellungstag)):
                gruende.append(hinweis_vor_umstellung(cfg, r, bekannt))
            for grund in gruende:
                zur_pruefung(satz["bill_no"], grund)
                store.protokoll("pruefung", grund, bill_no=satz["bill_no"])
                in_pruefung = True
            zahlen["pruefung"] += 1 if in_pruefung else 0
            # Nullbelege und negative Betraege gar nicht erst in den Lauf lassen —
            # sichtbar zuruecklegen, nicht stillschweigend ueberspringen.
            #
            # ABER: Ein negativer KOPFbetrag heisst nicht Gutschrift. Liegen
            # Anzahlungen auf demselben Folio, ist der Kopf nur der Rest, und
            # die Rechnung ist voellig in Ordnung — Beleg 1400015 hat -703,05
            # im Kopf und 9.353,09 in den Zeilen. Solche Faelle gehoeren in die
            # Sichtpruefung, nicht in den Papierkorb.
            #
            # Das gilt auch fuer einen Kopf von GENAU 0,00: Decken die
            # Anzahlungen den Aufenthalt vollstaendig, ist die Schlussrechnung
            # trotzdem geschuldet (Positionen, BT-113 Anzahlung, BT-115 Zahlbetrag
            # 0,00). Vorher wurde sie als Nullbeleg dauerhaft zurueckgelegt.
            mit_anzahlung = str(r.get("ohne_anzahlung") or "J").upper() == "N"
            if satz["total_gross"] <= 0 and mit_anzahlung:
                zur_pruefung(satz["bill_no"],
                             f"Kopfbetrag {satz['total_gross']:.2f}, aber Anzahlungen auf "
                             "demselben Folio — die Zeilensumme entscheidet. Bitte ansehen.")
                store.protokoll("pruefung", "Kopfbetrag nicht positiv, mit Anzahlung",
                                bill_no=satz["bill_no"])
                zahlen["pruefung"] += 0 if in_pruefung else 1
                continue
            # Negativ OHNE Anzahlung: eine Gutschrift. Sie geht seit dem
            # 30.10.2026 als Typ 381 hinaus — vorher wurde sie zurueckgelegt,
            # 141 Belege in 90 Tagen. Vorerst immer ueber die Sichtpruefung:
            # OPERA kennt keinen Verweis auf die berichtigte Rechnung, die
            # Anwendung erkennt ihn nur an Reservierung und Betrag
            # (invoice_gutschrift_bezug.sql) — das soll ein Mensch ansehen.
            if satz["total_gross"] < 0:
                zur_pruefung(satz["bill_no"],
                             f"Gutschrift über {-satz['total_gross']:.2f} (Typ 381) — den Bezug "
                             "auf die berichtigte Rechnung auf der Detailseite prüfen")
                store.protokoll("pruefung", "Gutschrift (381)", bill_no=satz["bill_no"])
                zahlen["pruefung"] += 0 if in_pruefung else 1
                continue
            if satz["total_gross"] <= 0:
                grund = ("Gesamtbetrag 0,00" if satz["total_gross"] == 0
                         else f"negativer Gesamtbetrag {satz['total_gross']:.2f}")
                store.setzen(satz["bill_no"], status="ignoriert",
                             fehler=f"{grund} — automatisch zurückgelegt")
                store.protokoll("zurueckgelegt", grund, bill_no=satz["bill_no"])
                zahlen["nullbeleg"] += 1
                continue
            # Die Adressfrage wird IMMER gestellt, nicht nur wenn die
            # Automatik Empfaenger vorschlagen darf: Ob eine Rechnung
            # zustellbar ist, haengt nicht an dieser Einstellung.
            adressen = empfaenger_kandidaten(satz["bill_no"])
            if adressen is not None:
                store.setzen(satz["bill_no"], adresse_fehlt=0 if adressen else 1)
            if mailfelder_aktiv(cfg):
                # Die Mailfelder entscheiden — nicht die automatische Auswahl.
                adresse, grund = versandadresse(cfg, satz["bill_no"], satz.get("name_id"))
                if adresse:
                    store.setzen(satz["bill_no"], empfaenger=adresse, adresse_fehlt=0)
                elif grund:
                    zur_pruefung(satz["bill_no"], grund)
                    store.protokoll("pruefung", grund, bill_no=satz["bill_no"])
                    zahlen["pruefung"] += 0 if in_pruefung else 1
            elif adressen and a.get("empfaenger_automatisch"):
                store.setzen(satz["bill_no"], empfaenger=adressen[0]["email"])
            elif adressen == []:
                # Es gibt Firmenprofile ganz ohne Mailadresse — gesehen an
                # 1400010 und zwei weiteren. Ohne Adresse ist die Rechnung
                # nicht zustellbar, und BT-49 bleibt leer (Pflichtfeld).
                # Das gehoert vorne gesagt, nicht als Fehler beim Versuch:
                # Jemand muss die Adresse am Profil pflegen oder von Hand
                # eintragen, und das dauert.
                zur_pruefung(satz["bill_no"], adresshinweis(satz["bill_no"]))
                store.protokoll("pruefung", "keine brauchbare Mailadresse am Profil",
                                bill_no=satz["bill_no"])
                zahlen["pruefung"] += 0 if in_pruefung else 1
        else:
            zahlen["bekannt"] += 1
            if tse_im_haus and str(r.get("fiscal_bill_no") or "").strip():
                _tse_hinweis_aufheben(satz["bill_no"])
            _auffrischen(satz, a, s, zahlen, cfg)
    zahlen["neu"] = neu
    store.protokoll("einlesen", bericht(zahlen))
    anzeige_nachholen(cfg)
    namen_aufloesen(cfg)
    # Die Obergrenze gehoert HIER gemeldet, nicht nur auf der Seite des
    # Knopfes: Die Automatik liest ebenso ein, und dort sah es niemand.
    grenze = int(s.get("hoechstens", 10000))
    if zahlen["gelesen"] >= grenze:
        zahlen["grenze_erreicht"] = grenze
        store.protokoll("einlesen", f"ACHTUNG: Obergrenze von {grenze} erreicht — ältere "
                        "Rechnungen fehlen. Zeitraum verkleinern oder Obergrenze erhöhen.",
                        erfolg=False)
    return zahlen


ANZEIGE_JE_LAUF = 200


def anzeige_nachholen(cfg: dict, hoechstens: int = ANZEIGE_JE_LAUF) -> int:
    """Gast, Zimmer und Ersteller fuer Belege der Arbeitsliste nachholen, die
    sie noch nicht haben: vor 1.10.0 bzw. 1.11.0 eingelesen und nicht mehr im
    Einlesefenster, oder von Hand aufgenommen ohne Firmenbezug.

    Bewusst NICHT ueber ein Einlesen mit groesserem Zeitraum: Das legte jede
    aeltere Firmenrechnung neu an, und die Automatik verschickte sie. Hier wird
    nur gelesen — je Nummer ueber die indizierte Suche (RESORT, BILL_NO) — und
    nur in bekannte Belege geschrieben. Schrittweise, damit ein grosser
    Altbestand keinen Lauf aufhaelt. Faellt OPERA aus, endet der Schritt;
    der naechste Lauf macht weiter."""
    erledigt = 0
    for bill_no in store.ohne_gast_gelesen(hoechstens):
        try:
            treffer = [r for r in opera.suchen(cfg, str(bill_no))
                       if int(r.get("bill_no") or 0) == bill_no]
        except Exception:
            log.warning("Gast und Zimmer nicht lesbar (%s) — nächster Lauf", bill_no, exc_info=True)
            break
        if treffer:
            store.anzeige_nachtragen(treffer[:1])
        else:
            store.gast_gelesen_vermerken(bill_no)
        erledigt += 1
    return erledigt


# Ersteller, die sich nicht aufloesen liessen (keine Rechte, kein Eintrag in
# APPLICATION$_USER): erst nach dieser Zeit wieder fragen — sonst lief bei
# fehlendem Recht in jedem Automatiklauf eine Abfrage ins Leere.
NAMEN_WARTEZEIT = timedelta(hours=6)
_namen_versucht: dict[int, datetime] = {}


def namen_aufloesen(cfg: dict) -> int:
    """Voller Name fuer jeden Ersteller in der Arbeitsliste, der noch keinen hat.
    Kostet je Lauf nur so viele Abfragen, wie Ersteller ohne Namen da sind —
    nach dem ersten Lauf meist keine. Scheitert die Abfrage (Rechte), bleibt
    die Nummer stehen und der naechste Lauf versucht es wieder.

    Wirft NIE: Der Name ist reine Anzeige. Auch ein Fehler der lokalen
    Arbeitsliste (gesperrt) darf Einlesen oder Aufnehmen nicht abbrechen."""
    try:
        return _namen_aufloesen(cfg)
    except Exception:
        log.warning("Namen der Ersteller nicht aufgeloest", exc_info=True)
        return 0


def _namen_aufloesen(cfg: dict) -> int:
    jetzt_ = datetime.now()
    ids = [i for i in store.ersteller_ohne_namen()
           if jetzt_ - _namen_versucht.get(i, datetime.min) >= NAMEN_WARTEZEIT]
    if not ids:
        return 0
    try:
        namen = opera.benutzernamen(cfg, ids)
    except Exception:
        log.warning("Namen der Ersteller nicht lesbar", exc_info=True)
        namen = {}
    for i in ids:
        if i not in namen:
            _namen_versucht[i] = jetzt_
    if namen:
        store.namen_setzen(namen)
    return len(namen)


def _auffrischen(satz: dict, a: dict, s: dict, zahlen: dict, cfg: dict | None = None) -> None:
    """Einen BEKANNTEN Beleg mit neuen Erkenntnissen versorgen.

    rechnung_anlegen() legt nur an, was noch nicht da ist — das ist richtig,
    sonst uebeschriebe ein Einlesen die Handarbeit des Anwenders. Es hatte aber
    zur Folge, dass ein bestehender Datensatz auf ewig in der Fassung des Tages
    stand, an dem er eingelesen wurde: Weder eine inzwischen gepflegte Adresse
    noch eine verbesserte Suche kamen je bei ihm an. Nach der Erweiterung auf
    Rechnungsanschrift und Debitorenkonto blieben 21 Belege als 'ohne Adresse'
    stehen, obwohl sie laengst eine hatten.

    Aufgefrischt wird deshalb, was die Anwendung ABLEITET — nie, was der
    Anwender gesetzt hat: Ein eingetragener Empfaenger, ein Status und ein
    Versandvermerk bleiben unangetastet."""
    bekannt = store.rechnung(satz["bill_no"])
    if not bekannt:
        return
    if bekannt.get("status") in ("gesendet", "ignoriert"):
        return
    aenderungen = {}
    if satz.get("name_id") and not bekannt.get("name_id"):
        aenderungen["name_id"] = satz["name_id"]

    if cfg is not None and not (bekannt.get("empfaenger") or "").strip() and mailfelder_aktiv(cfg):
        # Mit Mailfeldern: Ist inzwischen eines gefuellt, geht die Rechnung
        # dorthin; der Hinweis faellt weg und, ist er der einzige Grund, die
        # Sichtpruefung auch. Sonst steht der passende Hinweis da.
        adresse, grund = versandadresse(cfg, satz["bill_no"], satz.get("name_id")
                                        or bekannt.get("name_id"))
        alt = bekannt.get("fehler") or ""
        ohne = alt
        for h in (HINWEIS_MAILFELD_LEER, HINWEIS_MAILFELD_UNGUELTIG):
            ohne = TRENNER.join(t for t in (ohne or "").split(TRENNER) if t and not t.startswith(h))
        if adresse:
            aenderungen.update(empfaenger=adresse, adresse_fehlt=0)
            if ohne != alt:
                aenderungen["fehler"] = ohne or None
                if bekannt.get("status") == "pruefung" and not ohne:
                    aenderungen["status"] = "neu"
        elif grund and grund not in alt:
            aenderungen["fehler"] = hinweis_dazu(ohne or None, grund)
            if bekannt.get("status") != "pruefung":
                aenderungen["status"] = "pruefung"
                zahlen["pruefung"] += 1
    elif not (bekannt.get("empfaenger") or "").strip():
        adressen = empfaenger_kandidaten(satz["bill_no"])
        if adressen is not None:
            fehlt = 0 if adressen else 1
            if bekannt.get("adresse_fehlt") != fehlt:
                aenderungen["adresse_fehlt"] = fehlt
        if adressen:
            if a.get("empfaenger_automatisch"):
                aenderungen["empfaenger"] = adressen[0]["email"]
            # Der Hinweis war einmal richtig und ist es nicht mehr.
            if HINWEIS_OHNE_ADRESSE in (bekannt.get("fehler") or "") \
                    or HINWEIS_ADRESSE_UNBRAUCHBAR in (bekannt.get("fehler") or ""):
                rest = hinweis_weg(hinweis_weg(bekannt.get("fehler"), HINWEIS_OHNE_ADRESSE),
                                   HINWEIS_ADRESSE_UNBRAUCHBAR)
                aenderungen["fehler"] = rest
                # Nur zurueck aus der Sichtpruefung, wenn KEIN anderer Grund
                # mehr steht — sonst holte die geloeste Adressfrage einen
                # Beleg heraus, den jemand aus einem anderen Grund ansehen soll.
                if bekannt.get("status") == "pruefung" and not rest:
                    aenderungen["status"] = "neu"
        elif adressen == [] and HINWEIS_OHNE_ADRESSE not in (bekannt.get("fehler") or "") \
                and HINWEIS_ADRESSE_UNBRAUCHBAR not in (bekannt.get("fehler") or ""):
            # Ein Beleg kann schon aus einem anderen Grund in der Sichtpruefung
            # stehen — dann kommt der Hinweis DAZU. Frueher wurde er nur
            # gesetzt, wenn das Feld leer war; gut ein Drittel der Pflegefaelle blieb
            # deshalb unmarkiert.
            aenderungen["fehler"] = hinweis_dazu(bekannt.get("fehler"), adresshinweis(satz["bill_no"]))
            if bekannt.get("status") != "pruefung":
                aenderungen["status"] = "pruefung"
                zahlen["pruefung"] += 1
    # Die Profilnummer nachzutragen ist Buchhaltung, keine Aenderung am Fall.
    # Sie mitzuzaehlen machte aus 21 wirklichen Auffrischungen eine 401 und
    # damit eine Zahl, die "angefasst" heisst und wie "geaendert" aussieht.
    inhaltlich = [k for k in aenderungen if k != "name_id"]
    if aenderungen:
        store.setzen(satz["bill_no"], **aenderungen)
        if inhaltlich:
            zahlen["aufgefrischt"] = zahlen.get("aufgefrischt", 0) + 1
        else:
            zahlen["ergaenzt"] = zahlen.get("ergaenzt", 0) + 1


def aufnehmen(cfg: dict, bill_no: int) -> str:
    """Eine in OPERA gefundene Rechnung von Hand in die Arbeitsliste holen.

    Der Weg fuer alles, was das Einlesen nicht erfasst: aeltere Belege,
    aussortierte, oder solche, nach denen jemand gezielt sucht. Anders als
    beim Einlesen wird hier NICHT gefiltert — wer eine bestimmte Rechnung
    ausdruecklich anfordert, soll sie bekommen. Wuerde sie beim Einlesen
    durchfallen, kommt sie stattdessen mit dem Grund in die Sichtpruefung:
    sichtbar statt stillschweigend verschwunden."""
    treffer = [r for r in opera.suchen(cfg, str(bill_no))
               if int(r.get("bill_no") or 0) == int(bill_no)]
    if not treffer:
        raise LookupError(f"Rechnung {bill_no} ist in OPERA nicht zu finden")
    r = treffer[0]
    s = cfg.get("auswahl") or {}
    a = cfg["automatik"]

    satz = {
        "bill_no": int(r["bill_no"]),
        "resort": cfg["property"]["resort"],
        "invoice_no": str(r.get("invoice_no") or ""),
        "issuedate": r.get("issuedate"),
        "total_net": float(r.get("total_net") or 0),
        "total_gross": float(r.get("total_gross") or 0),
        "kunde": r.get("kunde") or r.get("company_name") or "",
        "empfaenger_typ": r.get("empfaenger_typ"),
        "empfaenger_land": r.get("empfaenger_land"),
        "city_ledger": float(r.get("city_ledger") or 0),
        "gastname": str(r.get("gastname") or "").strip(),
        "zimmer": str(r.get("zimmer") or "").strip(),
        "ersteller_id": r.get("ersteller_id"),
        "name_id": int(r["name_id"]) if r.get("name_id") else None,
        "firmenbezug": r.get("firmenbezug") or "-",
    }
    if not store.rechnung_anlegen(satz, int(a.get("wartezeit_minuten", 120))):
        store.anzeige_nachtragen([r])
        namen_aufloesen(cfg)
        return f"Rechnung {bill_no} steht bereits in der Arbeitsliste."

    gruende: list[str] = []
    land = (r.get("empfaenger_land") or "").upper()
    inland = [k.upper() for k in (s.get("inlandskennzeichen") or ["DE"])]
    if s.get("nur_inland", True) and land and land not in inland:
        gruende.append(f"Empfänger im Ausland ({land})")
    if not land:
        gruende.append("Am Empfängerprofil ist kein Land gepflegt")
    if satz["firmenbezug"] == "-":
        gruende.append("Kein Firmenbezug erkennbar")
    elif satz["firmenbezug"] == "RESERVIERUNG":
        gruende.append("Firma hängt an der Reservierung, nicht am Zahler")
    if satz["total_gross"] <= 0:
        gruende.append(f"Gesamtbetrag {satz['total_gross']:.2f}")
    elif satz["total_gross"] < float(s.get("mindestbetrag_brutto") or 0):
        gruende.append(unter_mindestbetrag(satz["total_gross"],
                                           float(s.get("mindestbetrag_brutto") or 0)))
    # Aus der Suche kommt jeder Beleg, auch ein stornierter, eine Kopie oder
    # eine interne Umbuchung — dieselben Regeln wie beim Einlesen.
    # Ob eine fehlende TSE-Nummer ein Befund ist, weiss erst das Einlesen.
    # Vorher nicht: Ein Haus ohne TSE bekaeme sonst bei jedem Beleg den Hinweis.
    gruende.extend(belegart_gruende(cfg, r, tse_im_haus=bool(_tse_im_haus)))
    # Das Kennzeichen an der Firmenkartei, wie beim Einlesen.
    p_cfg = cfg.get("property") or {}
    udf = (p_cfg.get("udf_erechnung") or "").strip()
    if udf and satz["name_id"]:
        kennzeichen = opera.udf_feld(satz["name_id"], udf)
        if (p_cfg.get("udf_erechnung_bedeutung") or "schliesst_aus").lower() == "erlaubt":
            if not kennzeichen:
                gruende.append("Am Profil fehlt das E-Rechnungs-Kennzeichen")
        elif kennzeichen:
            gruende.append("Am Profil als 'keine E-Rechnung' gekennzeichnet")

    adressen = empfaenger_kandidaten(satz["bill_no"])
    if adressen is not None:
        store.setzen(satz["bill_no"], adresse_fehlt=0 if adressen else 1)
    if mailfelder_aktiv(cfg):
        adresse, grund = versandadresse(cfg, satz["bill_no"], satz.get("name_id"))
        if adresse:
            store.setzen(satz["bill_no"], empfaenger=adresse, adresse_fehlt=0)
        elif grund:
            gruende.append(grund)
    elif adressen and a.get("empfaenger_automatisch"):
        store.setzen(satz["bill_no"], empfaenger=adressen[0]["email"])
    elif adressen:
        # Der Schalter steht auf "Empfaenger von Hand waehlen". Dann darf auch
        # dieser Weg keine Adresse eintragen — sonst steht die Rechnung mit
        # Status 'neu' und gefuelltem Empfaenger da und wird vom naechsten
        # Automatiklauf verschickt, an eine Adresse, die niemand bestaetigt hat.
        gruende.append("Empfänger noch nicht gewählt")
    elif adressen == []:
        gruende.append(adresshinweis(satz["bill_no"]))

    if gruende:
        store.setzen(satz["bill_no"], status="pruefung",
                     fehler=TRENNER.join(["Von Hand aufgenommen"] + gruende))
    store.protokoll("aufgenommen",
                    "von Hand aus der Suche" + (f" — {'; '.join(gruende)}" if gruende else ""),
                    bill_no=satz["bill_no"])
    # Erst NACH den Gruenden: Der Name ist nur Anzeige und darf nie dazwischen
    # scheitern — sonst stuende der Beleg ohne Sichtpruefung als 'neu' da.
    namen_aufloesen(cfg)
    return (f"Rechnung {bill_no} aufgenommen"
            + (" — sie steht in der Sichtprüfung: " + "; ".join(gruende) if gruende else "."))


def bericht(z: dict) -> str:
    """Aus der Aufstellung einen Satz machen, der die Frage beantwortet:
    Warum sind aus so vielen Rechnungen so wenige geworden?"""
    teile = [f"{z['gelesen']} gelesen", f"{z['neu']} neu aufgenommen"]
    if z["bekannt"]:
        teile.append(f"{z['bekannt']} bereits bekannt")
    if z["pruefung"]:
        teile.append(f"{z['pruefung']} zur Sichtprüfung")
    for schluessel, text in (("ohne_firmenbezug", "ohne Firmenbezug"),
                             ("ausland", "ausländischer Empfänger"),
                             ("zu_klein", "unter dem Mindestbetrag (in der Sichtprüfung)"),
                             ("nullbeleg", "Nullbeleg"),
                             ("ausgeschlossen", "am Profil ausgeschlossen"),
                             ("ohne_kennzeichen", "ohne E-Rechnungs-Kennzeichen"),
                             ("aufgefrischt", "bekannte Belege aufgefrischt"),
                             ("ergaenzt", "nur Profilnummer nachgetragen")):
        if z.get(schluessel):
            teile.append(f"{z[schluessel]} {text}")
    return ", ".join(teile)


# ------------------------------------------------------------ Mailfelder
# Zwei benutzerdefinierte Felder bestimmen die Versandadresse, wenn sie
# eingerichtet sind (property.udf_mail_profil, property.udf_mail_reservierung):
# ZUERST das Feld an der Reservierung, dann das am Profil des
# Rechnungsempfaengers. Die Reservierung schlaegt das Profil: Was der Empfang
# fuer diesen einen Aufenthalt eintraegt, ist genauer als die Adresse, die fuer
# alle Rechnungen der Firma gilt (Entscheidung des Hauses, 12.11.2026; bis 1.1.0
# galt das Profil zuerst). Ist keines gefuellt, waehlt die Anwendung NICHT
# selbst, sondern legt die Rechnung zur Sichtpruefung vor, mit allen Adressen
# zur Auswahl (03.11.2026). Ohne eingerichtete Felder gilt die bisherige
# Auswahl unveraendert.
HINWEIS_MAILFELD_LEER = ("In den Mailfeldern (Profil, Reservierung) steht keine Versandadresse "
                         "— Empfänger bitte wählen")
HINWEIS_MAILFELD_UNGUELTIG = "Im Mailfeld steht keine einzelne gültige Adresse"


def mailfelder(cfg: dict) -> tuple[str, str]:
    p = cfg.get("property") or {}
    return (str(p.get("udf_mail_profil") or "").strip().upper(),
            str(p.get("udf_mail_reservierung") or "").strip().upper())


def mailfelder_aktiv(cfg: dict) -> bool:
    return any(mailfelder(cfg))


def versandadresse(cfg: dict, bill_no: int, name_id) -> tuple[str | None, str | None]:
    """Die Versandadresse aus den Mailfeldern: (adresse, Herkunft) — oder
    (None, Hinweis fuer die Sichtpruefung) — oder (None, None), wenn sich die
    Felder nicht lesen liessen. Den letzten Fall nicht als 'leer' behandeln:
    Ein Datenbankaussetzer legte sonst den halben Tagesbestand vor."""
    feld_profil, feld_resv = mailfelder(cfg)
    try:
        werte = [("an der Reservierung", opera.reservierung_udf(bill_no, feld_resv) if feld_resv else ""),
                 ("am Profil", opera.profil_udf_streng(name_id, feld_profil) if feld_profil else "")]
    except Exception:
        log.exception("Mailfelder nicht lesbar (%s)", bill_no)
        return None, None
    for herkunft, wert in werte:
        wert = (wert or "").strip()
        if not wert:
            continue
        # Dieselbe Pruefung wie beim Versand: Was senden() ablehnen wuerde,
        # gehoert in die Sichtpruefung, nicht in einen Versandfehler.
        if mailer.adresse_verwendbar(wert):
            return wert, f"Mailfeld {herkunft}"
        # Ein gefuelltes, aber unbrauchbares Feld ist eine Aussage des Hauses —
        # es wird nicht still uebergangen zugunsten des naechsten.
        return None, f"{HINWEIS_MAILFELD_UNGUELTIG} ({herkunft}: „{wert[:60]}“)"
    return None, HINWEIS_MAILFELD_LEER


def adressen_zur_auswahl(cfg: dict, bill_no: int, name_id) -> list[dict]:
    """Alle Adressen fuer die Auswahl von Hand: die Mailfelder zuerst (Reservierung
    vor Profil, wie beim Versand), dann die
    bisherigen Kandidaten, zuletzt die des Gastes an der Reservierung. Doppelte
    nur einmal, an der ersten Stelle."""
    liste: list[dict] = []
    feld_profil, feld_resv = mailfelder(cfg)
    try:
        if feld_resv:
            liste.append({"email": opera.reservierung_udf(bill_no, feld_resv),
                          "quelle": "Mailfeld", "rolle": "Reservierung", "primaer": "Y"})
        if feld_profil and name_id:
            liste.append({"email": opera.profil_udf_streng(name_id, feld_profil),
                          "quelle": "Mailfeld", "rolle": "Profil", "primaer": "Y"})
    except Exception:
        log.exception("Mailfelder nicht lesbar (%s)", bill_no)
    liste += opera.empfaenger(bill_no)
    if mailfelder_aktiv(cfg):
        try:
            liste += opera.gast_mails(bill_no)
        except Exception:
            log.exception("Adressen des Gastes nicht lesbar (%s)", bill_no)
    aus, gesehen = [], set()
    for a in liste:
        adresse = str(a.get("email") or "").strip()
        if adresse and adresse.lower() not in gesehen:
            gesehen.add(adresse.lower())
            aus.append({**a, "email": adresse})
    return aus


def adresshinweis(bill_no: int) -> str:
    """Welcher Grund gilt: gar keine Adresse oder eine unbrauchbare?"""
    roh = empfaenger_kandidaten(bill_no, roh=True)
    return HINWEIS_ADRESSE_UNBRAUCHBAR if roh else HINWEIS_OHNE_ADRESSE


def empfaenger_kandidaten(bill_no: int, roh: bool = False) -> list[dict] | None:
    """Adressen zur Rechnung, oder None, wenn sie sich nicht lesen liessen.

    Der Unterschied zwischen 'keine Adresse vorhanden' und 'Abfrage
    fehlgeschlagen' ist wichtig: Das eine ist ein Pflegefall im Haus, das
    andere eine Stoerung. Wer beides zu None zusammenfasst, legt bei einem
    Datenbankaussetzer den halben Tagesbestand zur Sichtprüfung."""
    try:
        adressen = opera.empfaenger(bill_no)
    except Exception:
        log.exception("Empfänger konnten nicht gelesen werden (%s)", bill_no)
        return None
    # Nur einzelne gueltige Adressen kommen als Empfaenger in Frage. Aus
    # OPERA-Freitext kommt auch "a@firma.de; b@firma.de" — das als Empfaenger
    # vorzubelegen, ergaebe einen Versand, den der Mailer verweigert, oder
    # einen, der an die falsche Haelfte geht.
    return adressen if roh else [a for a in adressen
                                 if mailer.adresse_verwendbar((a.get("email") or "").strip())]


def empfaenger_vorschlag(bill_no: int) -> str | None:
    """Erste Adresse aus der sortierten Kandidatenliste — Debitorenkonto,
    dann als primaer markierte Profiladressen."""
    kandidaten = empfaenger_kandidaten(bill_no)
    return kandidaten[0]["email"] if kandidaten else None


def rechnungsdaten(cfg: dict, bill_no: int) -> dict:
    """Die Rechnungsdaten, wie sie in das XML gehen — fuer die Anzeige UND fuer
    die Erzeugung.

    Es MUSS ein gemeinsamer Weg sein. Als der BT-49-Rueckfall nur in der
    Erzeugung stand, rechneten Detailseite und Erzeugung verschieden: Die
    Seite meldete 'BT-49 fehlt' und sperrte den Versandknopf, waehrend die
    Erzeugung zufrieden war. Der Anwender sah eine versandbereite Rechnung
    mit gueltigem Empfaenger, die sich nicht versenden liess — und es gab
    keinen Weg, es doch zu tun.

    BT-49 ist die elektronische Adresse des Kaeufers und in XRechnung Pflicht
    (PEPPOL-EN16931-R010). Massgeblich ist die Adresse, an die tatsaechlich
    versendet wird: erst die in der Arbeitsliste gewaehlte, sonst die erste
    aus der Kandidatenliste."""
    daten = opera.rechnung(cfg, bill_no)
    satz = store.rechnung(bill_no) or {}
    gewaehlt = (satz.get("empfaenger") or "").strip()
    daten["header"]["customerendpointid"] = gewaehlt or empfaenger_vorschlag(bill_no)

    # Eine von Hand eingetragene Kaeuferreferenz gewinnt gegen ALLES, auch
    # gegen die Leitweg-ID. Sie ist die einzige Stufe, bei der ein Mensch die
    # Rechnung vor Augen hatte und bewusst entschieden hat. Der umgekehrte
    # Fall waere schlimmer: Jemand traegt etwas ein, es wirkt nicht, und er
    # sieht nicht warum. Was passiert, steht in der Herkunftsanzeige.
    eigen = (satz.get("buyerreference") or "").strip()
    if eigen:
        wert, gekuerzt = opera.kuerzen(eigen)
        daten["header"]["buyerreference"] = wert
        daten["header"]["buyerreference_quelle"] = "von Hand eingetragen"
        daten["header"]["buyerreference_gekuerzt"] = gekuerzt or None
        # Von Hand entschieden: Der Hinweis auf eine verdraengte Leitweg-ID
        # ist damit erledigt und haelt die Rechnung nicht mehr an.
        for _vermerk in ("leitweg_verdraengt", "leitweg_verdacht_bestellnr", "leitweg_ungueltig",
                         "leitweg_verdacht"):
            daten["header"].pop(_vermerk, None)

    # Wie die Positionen dastehen. Auch das MUSS hier geschehen und nicht erst
    # in der Erzeugung: Die Detailseite zeigt sonst andere Positionen, als
    # hinausgehen.
    art, quelle = positionsart(cfg, satz, daten["header"], daten["lines"])
    daten["positionsart"] = art
    daten["positionsart_quelle"] = quelle
    daten["buchungen"] = len(daten["lines"])
    # Positionen ohne Betrag gehen nicht hinaus.
    #
    # Es sind die Paketbestandteile, deren Erloes bereits in der Huelle der
    # Pauschale steckt — im Umsatzcode heissen sie woertlich "inclusive". Sie
    # tragen null zu jeder Summe bei; die Rechnung stimmt mit und ohne sie auf
    # den Cent. An einer Gruppenrechnung nachgesehen: 20 solcher Zeilen,
    # Zeilensumme in beiden Faellen dieselbe.
    #
    # WARUM SIE WEG SOLLEN: Sie stammen aus der Reservierung des GRUPPENKOPFS,
    # waehrend die berechneten Leistungen aus den rund zwanzig darauf
    # gerouteten Reservierungen kommen. Fuer den Empfaenger sind sie also kein
    # Leistungsnachweis, sondern Buchungstechnik des Hauses. Auf der Rechnung
    # standen zehn gleich benannte Zeilen "1 x 0,00" ohne erkennbaren
    # Unterschied — die Buchhaltung des Kunden kann daran nichts pruefen.
    #
    # WARUM NICHT IN DER SQL: invoice_lines.sql ist der Datenvertrag und
    # liefert, was OPERA fuehrt. Was davon ins Dokument gehoert, entscheidet
    # sich hier — an der einen Stelle, die Anzeige UND Erzeugung gemeinsam
    # benutzen. Sonst zeigte die Seite Positionen, die nicht hinausgehen.
    #
    # DIE LETZTE POSITION BLEIBT. BR-16 verlangt mindestens eine; eine
    # Rechnung, die nur aus Nullzeilen besteht, waere sonst ein Dokument ohne
    # Positionen. Ein Beleg ueber 0,00 wird ohnehin zurueckgelegt
    # (siehe oben, "Nullbelege und negative Betraege"), aber die Detailseite
    # ruft diesen Weg fuer JEDE Rechnung auf.
    mit_betrag = [z for z in daten["lines"] if not opera.ohne_betrag(z)]
    daten["ohne_betrag"] = len(daten["lines"]) - len(mit_betrag)
    if mit_betrag:
        daten["lines"] = mit_betrag
    else:
        daten["ohne_betrag"] = 0
    daten["lines"] = opera.positionen_buendeln(daten["lines"], art)
    opera.rechnungszeitraum(daten["header"], daten["lines"])
    # Eine Gruppenrechnung nennt ihre Gaeste an den Positionen. Am Kopf stand
    # sonst weiter der Gast der Kopfreservierung — als Empfaenger der
    # Leistung (BT-70) und in der Gastzeile —, als haette er allein gewohnt.
    gaeste = {z.get("gast_resv_name_id") for z in daten["lines"] if z.get("gast_resv_name_id")}
    if art == "C" and len(gaeste) > 1:
        kopf = daten["header"]
        kopf["gastname"] = None
        if kopf.get("gastzeile_text"):
            kopf["note"] = hinweis_weg(kopf.get("note"), kopf["gastzeile_text"])
    return daten


def positionsart(cfg: dict, satz: dict, kopf: dict, zeilen: list[dict]) -> tuple[str, str]:
    """(Art, Begruendung) fuer diese Rechnung.

    Reihenfolge: die Wahl auf der Detailseite, dann eine feste Vorgabe in der
    Konfiguration (property.positionen), dann die Vorbelegung nach Anzahl der
    Gaeste. Ein unbekannter Wert faellt auf die Vorbelegung zurueck und wird
    protokolliert — er soll nicht stillschweigend A bedeuten."""
    vorschlag, grund = opera.positionsart_vorschlag(kopf, zeilen)
    gewaehlt = (satz.get("positionen") or "").strip().upper()
    if gewaehlt in opera.POSITIONSARTEN:
        return gewaehlt, "von Hand gewählt"
    vorgabe = str((cfg.get("property") or {}).get("positionen") or "automatisch").strip()
    if vorgabe.upper() in opera.POSITIONSARTEN:
        return vorgabe.upper(), "feste Vorgabe der Konfiguration"
    if vorgabe.lower() != "automatisch":
        log.error("Unbekannter Wert property.positionen='%s' — möglich sind "
                  "automatisch, %s. Es gilt die Vorbelegung.", vorgabe,
                  ", ".join(opera.POSITIONSARTEN))
    return vorschlag, f"automatisch: {grund}"


def buyerreference_vorschlaege(kopf: dict) -> list[dict]:
    """Was OPERA zu dieser Rechnung an Referenzen hergibt — zur Auswahl auf
    der Detailseite. Der Anwender soll sehen, was da ist, statt raten zu
    muessen, was die Kette gewaehlt hat."""
    felder = (("buyer_reference1", "Bestellnr. an der Reservierung"),
              ("leitweg_id_vorhanden", "Leitweg-ID der Behörde"),
              ("kartei_referenz", "Käuferreferenz aus dem Feld der Firmenkartei"),
              ("erechnung_referenz", "Vereinbarte Referenz (E-Rechnungs-Kennzeichnung am Profil)"),
              ("externe_referenz", "External Reference an der Reservierung"),
              ("kundenreferenz", "Custom Ref. an der Reservierung (manchmal Portalnummer)"),
              ("reservierungsnummer", "Reservierungsnummer — unsere Nummer, nicht seine"))
    aus, gesehen = [], set()
    for feld, beschreibung in felder:
        wert = str(kopf.get(feld) or "").strip()
        if feld == "leitweg_id_vorhanden" and wert and not opera.leitweg_echt(wert):
            beschreibung = ("Käuferreferenz aus dem Feld der Firmenkartei" if kopf.get("leitweg_aus_kartei")
                            else "als Leitweg-ID am Profil, aber Aufbau oder Prüfziffer passen nicht")
        anzeige = opera.kuerzen(wert)[0]
        if anzeige and anzeige not in gesehen:
            gesehen.add(anzeige)
            aus.append({"wert": anzeige, "quelle": beschreibung})
    return aus


class BereitsVersendet(Exception):
    """Die Rechnung ist heraus. Neu erzeugen wuerde die abgelegte Datei
    ersetzen, und niemand saehe es."""


def versendete_fassung(cfg: dict, bill_no: int) -> Path | None:
    """Die archivierte Fassung einer versendeten Rechnung, falls vorhanden."""
    satz = store.rechnung(bill_no) or {}
    if satz.get("status") != "gesendet":
        return None
    archiv = _ordner(cfg, "archiv_ordner") / f"{bill_no}.xml"
    return archiv if archiv.exists() else None


def kosit_pruefen(cfg: dict, xml: bytes, bill_no: int) -> tuple[list[str], bool]:
    """KoSIT-Urteil ueber ein XML als Liste von Befunden (leer: in Ordnung)
    und ob der Validator gelaufen ist. Warnungen gehen ins Protokoll."""
    v = cfg.get("validierung") or {}
    kosit_gelaufen = False
    hinweise: list[str] = []
    if v.get("aktiv"):
        try:
            fehler, warnungen = validate.pruefen_ausfuehrlich(cfg, xml)
            kosit_gelaufen = True
            hinweise += [f"KoSIT: {m}" for m in fehler]
            # Warnungen halten den Versand nicht auf, sollen aber nicht
            # verschwinden: Sie landen im Protokoll und sind dort nachlesbar.
            for w in warnungen:
                store.protokoll("validierung", f"KoSIT-{w}", bill_no=bill_no)
        except validate.NichtEingerichtet as e:
            text = f"KoSIT-Validator nicht eingerichtet ({e})"
            if v.get("pflicht"):
                hinweise.append(text + " — Versand gesperrt, solange Pflicht gesetzt ist")
            else:
                log.warning(text)
                store.protokoll("validierung", text, bill_no=bill_no, erfolg=False)
        except validate.ValidierungsFehler as e:
            kosit_gelaufen = True
            hinweise += [f"KoSIT: {m}" for m in e.meldungen]
        except Exception as e:
            # Der Validator ist ein fremdes Programm in einem eigenen Prozess.
            # Was von dort unerwartet kommt, darf die Erzeugung nicht
            # abbrechen — aber es darf auch nicht durchgehen: Ohne Urteil kein
            # Versand. Der Fehler steht vollstaendig im Log.
            log.exception("Validierung mit unerwartetem Fehler (%s)", bill_no)
            hinweise.append(f"KoSIT: unerwarteter Fehler in der Validierung ({e}) — "
                            "kein Versand, bitte das Protokoll ansehen")
    elif v.get("pflicht"):
        # Pflicht heisst Pflicht — auch wenn jemand die Validierung abschaltet.
        # Vorher wirkte 'pflicht' nur bei eingeschalteter Validierung, und das
        # Protokoll meldete "KoSIT ohne Befund", obwohl KoSIT nie lief.
        hinweise.append("KoSIT-Validierung ist abgeschaltet, aber als Pflicht gesetzt — "
                        "kein Versand")
    return hinweise, kosit_gelaufen


def xml_erzeugen(cfg: dict, bill_no: int, ersetzen: bool = False,
                 ablegen: bool = True, daten: dict | None = None) -> tuple[bytes, Path, list[str]]:
    """Baut das XML, validiert es und legt es ab. Liefert (xml, pfad, hinweise).
    Hinweise sind die Befunde der eigenen Rechenpruefung UND des
    KoSIT-Validators — beides zusammen entscheidet ueber den Versand.

    Eine VERSENDETE Rechnung wird nicht neu gebaut, sondern aus dem Archiv
    zurueckgegeben. Vorher schrieb jeder Aufruf die Datei neu — auch das blosse
    Ansehen des XML, denn die Anzeige geht durch dieselbe Funktion. Danach lag
    dort etwas anderes als beim Kunden, und niemand konnte es sehen. Genau in
    dem Moment, in dem der Kunde nachfragt, sieht man sonst die falsche Datei.

    ersetzen=True ueberschreibt trotzdem — fuer den Fall, dass jemand es
    ausdruecklich will.

    ablegen=False ist das blosse ANSEHEN: gebaut und gerechnet, aber nichts
    geschrieben — keine Datei, kein Befund, kein Protokoll, kein Validator.
    Ein GET darf nichts veraendern; vorher ueberschrieb "XML ansehen" die
    Gruende, aus denen ein Beleg in der Sichtpruefung stand."""
    archiv = None if ersetzen else versendete_fassung(cfg, bill_no)
    if archiv is not None:
        return archiv.read_bytes(), archiv, []

    # Die Version VOR allem anderen: Ist sie unbekannt, entsteht keine Datei.
    version = xml_build.version_aus(cfg)
    # Der Aufrufer darf die Daten mitgeben — der Versand hat sie schon geladen,
    # und ein zweiter Umlauf durch OPERA kostet ohne Not Zeit.
    daten = daten if daten is not None else rechnungsdaten(cfg, bill_no)
    hinweise = xml_build.pruefsummen(daten)
    # Versendet ist versendet: Der BT-10-Vermerk zur verdraengten Leitweg-ID
    # entsteht aus den OPERA-Daten neu und gilt fuer einen Beleg, der schon
    # draussen ist, nicht mehr ("Heutigen Stand ablegen").
    if (store.rechnung(bill_no) or {}).get("status") == "gesendet":
        hinweise = [h for h in hinweise if not h.startswith("BT-10")]
    xml = xml_build.bauen(daten, version)
    pfad = _ordner(cfg, "xml_ordner") / f"{bill_no}.xml"
    if not ablegen:
        return xml, pfad, hinweise
    pfad.write_bytes(xml)

    kosit, kosit_gelaufen = kosit_pruefen(cfg, xml, bill_no)
    hinweise += kosit

    # Festgehalten wird, in welcher Version die abgelegte Datei steht. Im
    # Uebergang auf 4.0 liegen beide nebeneinander im Archiv, und bei einer
    # Rueckfrage des Kunden muss das ohne Oeffnen der Datei zu sehen sein.
    #
    # Die Befunde gehen in 'pruefbefund', NICHT in 'fehler': Dort stehen die
    # Gruende fuer die Sichtpruefung, und die ueberschrieb jedes Erzeugen.
    store.setzen(bill_no, xml_pfad=str(pfad), xrechnung_version=version,
                 pruefbefund="; ".join(hinweise) if hinweise else None)
    # Fuer den Monatsbericht (app/monatsbericht.py): WANN eine XRechnung
    # abgelegt wurde. 'geprueft' steht nur ohne Befund im Protokoll und taugt
    # dafuer allein nicht.
    store.protokoll("xml_erzeugt", f"XRechnung {version} abgelegt"
                    + (f", {len(hinweise)} Befund(e)" if hinweise else ""), bill_no=bill_no)
    vorpruefung_bereinigen(bill_no, hinweise)
    if not hinweise:
        store.protokoll("geprueft",
                        f"XRechnung {version}: Rechenprüfung ohne Befund, "
                        + ("KoSIT ohne Befund" if kosit_gelaufen else "KoSIT nicht gelaufen"),
                        bill_no=bill_no)
    return xml, pfad, hinweise


# Ein Versand zur Zeit. Die Oberflaeche und die Automatik laufen in eigenen
# Threads; zwei Klicks auf "Jetzt versenden", ein zweiter Tab oder ein
# Automatiklauf zur selben Zeit fuhren sonst beide an der Statuspruefung vorbei
# und verschickten dieselbe Rechnung zweimal (§ 14c UStG).
_versand_sperre = threading.Lock()

VERSAND_OFFEN = "Versand begonnen, Ergebnis nicht bestätigt — bitte prüfen, ob die Mail hinausging"


WARTET_AUF_ANZAHLUNG = ("Wartet auf die zugehörige Anzahlungsrechnung — geht automatisch "
                        "hinterher, sobald sie versendet ist")
WARTEN_MINUTEN = 60


def anzahlungen_offen(daten: dict) -> tuple[list[int], list[int]]:
    """Welche Anzahlungsrechnungen, die diese Rechnung abzieht, sind noch nicht
    beim Kunden? (noch offen, zurueckgelegt). Nur was in der Arbeitsliste steht."""
    offen: list[int] = []
    zurueck: list[int] = []
    for a in daten.get("deposits") or []:
        try:
            nummer = int(a.get("billingreferenceid"))
        except (TypeError, ValueError):
            continue
        bekannt = store.rechnung(nummer)
        if not bekannt or bekannt.get("status") == "gesendet":
            continue
        (zurueck if bekannt.get("status") == "ignoriert" else offen).append(nummer)
    return offen, zurueck


class Beschaeftigt(Exception):
    """Gerade laeuft ein anderer Versand. Kein Fehler, nur ein schlechter
    Zeitpunkt — der Aufrufer soll es sagen statt stumm zu warten."""


def versenden(cfg: dict, bill_no: int, benutzer: str = "system") -> str:
    """Erzeugt das XML und verschickt es. Wirft bei Problemen.
    Rechnungen mit Prueffehlern werden NICHT versendet."""
    # Kurz warten, dann aufgeben: Ein Klick, der eine Minute auf einen
    # Automatiklauf wartet, sieht aus wie eine haengende Anwendung.
    if not _versand_sperre.acquire(timeout=2):
        raise Beschaeftigt("Gerade wird eine andere Rechnung versendet (Automatiklauf). "
                           "Bitte einen Moment warten und es erneut versuchen.")
    try:
        return _versenden(cfg, bill_no, benutzer)
    finally:
        _versand_sperre.release()


def _versenden(cfg: dict, bill_no: int, benutzer: str) -> str:
    satz = store.rechnung(bill_no)
    if not satz:
        raise LookupError(f"Rechnung {bill_no} ist nicht in der Arbeitsliste")
    # Die Sperre gehoert in den Server, nicht nur als grauer Knopf in die
    # Seite: Fuer eine versendete Rechnung lieferte xml_erzeugen die
    # Archivfassung ohne Befund, und jeder weitere Aufruf mailte sie erneut.
    if satz.get("status") == "gesendet":
        raise BereitsVersendet(f"Rechnung {bill_no} ist am {(satz.get('gesendet_am') or '')[:10]} "
                               "bereits versendet worden — kein zweiter Versand.")
    if satz.get("status") == "ignoriert":
        raise ValueError(f"Rechnung {bill_no} ist zurückgelegt und wird nicht versendet.")
    an = (satz.get("empfaenger") or "").strip()
    if not an:
        raise ValueError("Kein Empfänger gewählt")

    automatisch = benutzer in ("automatik", "system")
    daten = rechnungsdaten(cfg, bill_no)
    xml, pfad, hinweise = xml_erzeugen(cfg, bill_no, daten=daten)
    if hinweise:
        store.setzen(bill_no, status="fehler", fehler=hinweis_dazu(
            satz.get("fehler"), VORPRUEFUNG_FEHLGESCHLAGEN))
        store.protokoll("pruefung", "; ".join(hinweise), bill_no=bill_no,
                        benutzer=benutzer, erfolg=False)
        raise ValueError("Vorprüfung fehlgeschlagen: " + "; ".join(hinweise))

    # Eine Rechnung, die Anzahlungen abzieht oder verrechnet, geht nicht vor
    # deren Anzahlungsrechnung hinaus — der Kunde saehe sonst einen Abzug fuer
    # eine Rechnung, die er nicht hat. Bei kurzen Aufenthalten entstehen beide
    # am selben Tag, und eine Anzahlungsrechnung kann in der Sichtpruefung
    # haengen (COPY OF INVOICE immer). Nur die Automatik wartet; wer von Hand
    # sendet, hat es gesehen. Anzahlungsrechnungen, die nicht in der
    # Arbeitsliste stehen (aelter, kein Firmenbezug), halten nichts auf.
    if automatisch:
        offen, zurueck = anzahlungen_offen(daten)
        if zurueck:
            grund = (f"Die Anzahlungsrechnung {', '.join(map(str, zurueck))} ist zurückgelegt — "
                     "diese Rechnung zieht sie ab. Prüfen, ob der Kunde sie hat")
            zur_pruefung(bill_no, grund)
            store.protokoll("pruefung", grund, bill_no=bill_no, benutzer=benutzer)
            return "pruefung"
        if offen:
            if WARTET_AUF_ANZAHLUNG not in (satz.get("fehler") or ""):
                store.protokoll("wartet", f"{WARTET_AUF_ANZAHLUNG}: {', '.join(map(str, offen))}",
                                bill_no=bill_no, benutzer=benutzer)
            spaeter = (datetime.now() + timedelta(minutes=WARTEN_MINUTEN)).isoformat(timespec="seconds")
            store.setzen(bill_no, faellig_ab=spaeter,
                         fehler=hinweis_dazu(satz.get("fehler"), WARTET_AUF_ANZAHLUNG))
            return "wartet"

    # Gruppenrechnungen nicht automatisch, solange die Gastzuordnung nicht an
    # Daten bestaetigt ist — es sei denn, ein Mensch hat DIESE Rechnung
    # ausdruecklich freigegeben. Ohne diese Ausnahme nahm der naechste Lauf die
    # Freigabe sofort wieder zurueck, Takt fuer Takt.
    if (automatisch and daten.get("positionsart") == "C"
            and not (cfg.get("property") or {}).get("gastzuordnung_bestaetigt")
            and not satz.get("freigabe_am")):
        zur_pruefung(bill_no, GRUPPE_UNGEPRUEFT)
        store.protokoll("pruefung", GRUPPE_UNGEPRUEFT, bill_no=bill_no, benutzer=benutzer)
        return "pruefung"

    # Zahlungen, die nicht sicher eingeordnet sind (seit 1.5.6): ein Code, den
    # auf der Seite "Zahlungsarten" noch niemand gesehen hat, oder Zahlungen,
    # die mehr ergeben als der Rechnungsbetrag. Dann kann "bereits gezahlt"
    # (BT-113) falsch sein und der Kunde einen bezahlten Betrag noch einmal
    # angefordert bekommen. Nur die Automatik haelt an; eine Freigabe von
    # Hand oder das Senden von Hand geht.
    # Im Testlauf aendert sich am Status nichts — auch hier nicht.
    if automatisch and not satz.get("freigabe_am") and not cfg["automatik"].get("testlauf"):
        grund = zahlungen_grund(daten.get("header") or {})
        if grund:
            zur_pruefung(bill_no, grund)
            store.protokoll("pruefung", grund, bill_no=bill_no, benutzer=benutzer)
            return "pruefung"

    if cfg["automatik"].get("testlauf"):
        # Der Status bleibt, wie er ist; vermerkt wird nur, dass der Beleg im
        # Testlauf dran war. Vorher setzte der Testlauf ihn auf 'bereit' — mit
        # demselben Faelligkeitszeitpunkt, und die Automatik nahm bei jedem
        # Takt dieselben aeltesten zwanzig wieder.
        store.setzen(bill_no, testlauf_am=store.jetzt())
        ist_cl = float(satz.get("city_ledger") or 0) != 0
        bcc = ", ".join(mailer.blindkopien(cfg, ist_cl)) or "-"
        store.protokoll("testlauf",
                        f"Kein Versand (Testlauf aktiv). Ziel wäre {an}, BCC {bcc}",
                        bill_no=bill_no, benutzer=benutzer)
        return "testlauf"

    # != statt >: Eine Gutschrift auf das Debitorenkonto bucht dort NEGATIV
    # (CLPAY -10,00) und geht die Debitorenbuchhaltung genauso an.
    ist_cl = float(satz.get("city_ledger") or 0) != 0

    # Die Archivkopie gehoert VOR den Versand. Sie stand danach, ausserhalb
    # jeder Fehlerbehandlung: Ist der Archivordner voll, schreibgeschuetzt oder
    # eine nicht erreichbare Freigabe, hat der Kunde die Rechnung, der Schreiben
    # scheitert, und die Automatik traegt 'fehler' ein. Der Anwender sieht dann
    # eine fehlgeschlagene Rechnung, die in Wahrheit zugestellt ist, und drueckt
    # noch einmal auf Senden — waehrend versendete_fassung() nichts mehr
    # zurueckgibt, weil sie am Status haengt.
    #
    # Vorher schreiben heisst: Scheitert es, geht gar nichts hinaus, und die
    # Meldung nennt den Grund. Das ist die sichere Richtung.
    archiv = _ordner(cfg, "archiv_ordner") / f"{bill_no}.xml"
    try:
        archiv.write_bytes(xml)
    except OSError as e:
        store.setzen(bill_no, status="fehler",
                     fehler=hinweis_dazu(satz.get("fehler"), f"Archivkopie nicht möglich: {e}"))
        raise ValueError(
            f"Kein Versand: Die Archivkopie liess sich nicht schreiben ({e}). "
            "Ohne Beleg dessen, was hinausgegangen ist, wird nicht versendet.") from e

    # VOR dem Versand festhalten, dass er begonnen hat. Bricht danach etwas ab —
    # der Mailserver trennt nach dem Einliefern, der Dienst wird neu gestartet,
    # das Schreiben des Status scheitert —, steht der Beleg auf 'fehler' mit
    # diesem Vermerk. Die Automatik nimmt ihn nicht wieder auf; ein Mensch
    # sieht nach, ob die Mail hinausging, statt dass sie ein zweites Mal geht.
    store.setzen(bill_no, status="fehler", fehler=hinweis_dazu(satz.get("fehler"), VERSAND_OFFEN))
    try:
        kennung = mailer.senden(cfg, an=an, bill_no=bill_no,
                                issuedate=satz.get("issuedate") or "",
                                xml=xml, xml_name=pfad.name,
                                pdf=mailer.anhang_pdf(cfg, bill_no),
                                city_ledger=ist_cl,
                                gutschrift=(daten.get("header") or {}).get("invoicetypecode") == "381",
                                bezug=(daten.get("header") or {}).get("gutschrift_zu") or "")
    except mailer.MailFehler as e:
        store.setzen(bill_no, status="fehler",
                     fehler=hinweis_dazu(satz.get("fehler"), f"Versand fehlgeschlagen: {e}"))
        store.protokoll("versand", f"fehlgeschlagen an {an}: {e}", bill_no=bill_no,
                        benutzer=benutzer, erfolg=False)
        raise
    # Das Empfaengerprofil, an das diese XRechnung ging — der Vergleichswert
    # der Nachpruefung. Der Wert vom Einlesen taugt nicht: Wird der Zahler vor
    # dem Versand in OPERA berichtigt (der uebliche Weg aus der Sichtpruefung),
    # meldete sie sonst am naechsten Morgen einen Wechsel, den es nach dem
    # Versand nie gab.
    empfaenger_profil = (daten.get("header") or {}).get("customer_name_id")
    store.setzen(bill_no, status="gesendet", gesendet_am=store.jetzt(), fehler=None,
                 pruefbefund=None,
                 name_id_versand=int(empfaenger_profil) if empfaenger_profil else None)
    bcc = ", ".join(mailer.blindkopien(cfg, ist_cl)) or "-"
    fassung = (store.rechnung(bill_no) or {}).get("xrechnung_version") or "?"
    store.protokoll("versand",
                    f"XRechnung {fassung} an {an}, BCC {bcc}"
                    f"{' (City Ledger)' if ist_cl else ''}, {kennung}",
                    bill_no=bill_no, benutzer=benutzer)
    # Die Rechnung IST beim Kunden — deshalb bleibt sie 'gesendet'. Aber die
    # Kopie im Haus fehlt, und das gehoert sichtbar ins Protokoll, nicht nur
    # ins technische Log.
    abgelehnt = getattr(kennung, "bcc_abgelehnt", None)
    if abgelehnt:
        store.protokoll("versand", "Blindkopie vom Mailserver abgelehnt: "
                        f"{mailer.ablehnung_text(abgelehnt)} — die Rechnung ging an {an}, "
                        "die Kopie im Haus fehlt", bill_no=bill_no, benutzer=benutzer,
                        erfolg=False)
    return kennung


GRUPPE_UNGEPRUEFT = ("Gruppenrechnung je Gast: Die Zuordnung der Buchungen zu den Gästen ist "
                     "an den Daten noch nicht bestätigt — einmal ansehen, dann freigeben "
                     "oder von Hand versenden")


# ------------------------------------------------------------ Nachpruefung
# Einmal am Tag, nach dem Tagesabschluss: Hat sich an Belegen, die schon beim
# Kunden sind, in OPERA etwas geaendert? Gemessen am 30.10.2026
# (docs/06_BEFUNDE_LIVE_DB.md): Betraege und Positionen einer ausgegebenen,
# gueltigen Rechnung aendert OPERA nie. Es bleiben zwei Faelle:
#   - storniert (VOID), meist mit sofortigem Ersatzbeleg — spaetestens am Tag
#     nach dem Buchungstag. Der Kunde hat dann eine Rechnung, die es nicht mehr
#     gibt, und braucht eine Stornorechnung.
#   - der Rechnungsempfaenger wechselt (Profil- oder Zahlerbezug), selten und
#     bis knapp zwei Tage nach der Ausgabe.
# Rechnungen gehen trotzdem nach der kurzen Wartezeit hinaus; auf den Folgetag
# zu warten, verzoegerte jede Rechnung, um eine von hundert abzufangen.
NACHPRUEFUNG_AB_STUNDE = 5     # der Nachtlauf ist dann durch
NACHPRUEFUNG_TAGE = 3          # versendet heute, gestern, vorgestern
# Nur ein VOLLSTAENDIGER Lauf ab NACHPRUEFUNG_AB_STUNDE schreibt diese Aktion.
# Ein Fehlschlag (OPERA nicht erreichbar) oder ein Lauf von Hand um 3 Uhr
# hiesse sonst "heute erledigt", und der Lauf nach dem Tagesabschluss fiele aus.
NACHPRUEFUNG_LAUF = "nachpruefung_lauf"


def _euro(wert) -> str:
    return f"{float(wert or 0):.2f}".replace(".", ",")


def nachpruefung_faellig(jetzt: datetime | None = None) -> bool:
    """Heute schon nach dem Tagesabschluss nachgeprueft? Einmal am Tag."""
    jetzt = jetzt or datetime.now()
    if jetzt.hour < NACHPRUEFUNG_AB_STUNDE:
        return False
    schwelle = jetzt.replace(hour=NACHPRUEFUNG_AB_STUNDE, minute=0, second=0,
                             microsecond=0).isoformat(timespec="seconds")
    letzte = store.letzte_aktion(NACHPRUEFUNG_LAUF)
    return not letzte or letzte < schwelle


def nachpruefung_befunde(cfg: dict, satz: dict, heute: dict | None) -> list[tuple[str, str]]:
    """Was hat sich an diesem versendeten Beleg geaendert? Leer heisst nichts.
    satz: der Eintrag der Arbeitsliste; heute: opera.nachpruefung().
    Gibt (Schluessel, Text) zurueck — der Schluessel erkennt einen Befund
    wieder, der Text darf sich aendern (Stand des Ersatzbelegs, Profilname)."""
    if heute is None:
        return [("WEG", "Der Beleg ist in OPERA nicht mehr zu finden — prüfen, was mit ihm "
                        "geschehen ist. Der Kunde hat die XRechnung.")]
    befunde: list[tuple[str, str]] = []
    status = str(heute.get("beleg_status") or "").strip().upper()
    if not opera.gueltiger_status(cfg, status):
        teile = [f"In OPERA storniert (Status {status or 'leer'}). Der Kunde hat die XRechnung "
                 "bereits — er braucht eine Stornorechnung (auf der Detailseite: „Stornorechnung senden“)."]
        spaeter = []
        for eintrag in str(heute.get("spaetere_belege") or "").split(","):
            nummer, _, betrag = eintrag.partition(":")
            if nummer.strip().isdigit() and int(nummer) not in [n for n, _ in spaeter]:
                spaeter.append((int(nummer), float(betrag or 0)))
        gleich = [n for n, b in spaeter if abs(b - float(satz.get("total_gross") or 0)) <= 0.02]

        def mit_stand(nummer: int) -> str:
            bekannt = store.rechnung(nummer)
            return (f"{nummer} (in der Arbeitsliste: {store.status_name(bekannt.get('status'))})"
                    if bekannt else f"{nummer} (noch nicht in der Arbeitsliste)")
        if gleich:
            teile.append("Ersatzbeleg mit gleichem Betrag: "
                         + ", ".join(mit_stand(n) for n in gleich) + ".")
            schluessel = "STORNO>" + ",".join(str(n) for n in gleich)
        elif spaeter:
            teile.append("Spätere Belege am selben Folio, anderer Betrag: "
                         + ", ".join(f"{mit_stand(n)} über {_euro(b)}" for n, b in spaeter) + ".")
            schluessel = "STORNO~" + ",".join(str(n) for n, _ in spaeter)
        else:
            teile.append("Kein Ersatzbeleg am selben Folio.")
            schluessel = "STORNO"
        befunde.append((schluessel, " ".join(teile)))
    alt = satz.get("name_id_versand") or satz.get("name_id")
    neu = heute.get("name_id")
    if alt and neu and int(alt) != int(neu):
        def name(nid) -> str:
            try:
                return opera.profil_name(int(nid)) or str(nid)
            except Exception:
                return str(nid)
        befunde.append((f"NAME:{int(alt)}>{int(neu)}",
                        f"Rechnungsempfänger in OPERA geändert: vorher {name(alt)}, jetzt "
                        f"{name(neu)}. Prüfen, ob die XRechnung an den Richtigen ging."))
    return befunde


def nachpruefen(cfg: dict, tage: int = NACHPRUEFUNG_TAGE) -> dict:
    """Prueft die in den letzten Tagen versendeten Belege gegen OPERA und legt
    Befunde in die Aufgabenliste. Gibt eine Aufstellung zurueck.

    Ein Befund, der schon gemeldet ist, wird nicht noch einmal gemeldet —
    auch nicht, wenn die Aufgabe erledigt ist. Wiedererkannt wird er am
    Schluessel, nicht am Text. Kommt etwas Neues hinzu (der Ersatzbeleg ist
    inzwischen da, der Empfaenger wechselt), kommt er neu."""
    jetzt = datetime.now()
    grenze = (jetzt - timedelta(days=tage)).isoformat(timespec="seconds")
    zahlen = {"geprueft": 0, "neu": 0, "fehler": 0}
    for satz in store.gesendet_seit(grenze):
        zahlen["geprueft"] += 1
        bill_no = int(satz["bill_no"])
        try:
            befunde = nachpruefung_befunde(cfg, satz, opera.nachpruefung(cfg, bill_no))
        except Exception as e:
            log.exception("Nachpruefung %s fehlgeschlagen", bill_no)
            zahlen["fehler"] += 1
            store.protokoll("nachpruefung", f"nicht möglich: {e}", bill_no=bill_no, erfolg=False)
            continue
        schluessel = "|".join(k for k, _ in befunde)
        if not schluessel or schluessel == (satz.get("nachpruefung_schluessel") or ""):
            continue
        text = TRENNER.join(t for _, t in befunde)
        store.setzen(bill_no, nachpruefung=text, nachpruefung_am=store.jetzt(),
                     nachpruefung_schluessel=schluessel, nachpruefung_erledigt=None)
        store.protokoll("nachpruefung", text, bill_no=bill_no, erfolg=False)
        zahlen["neu"] += 1
    bericht_text = (f"{zahlen['geprueft']} versendete Rechnung(en) der letzten {tage} Tage geprüft, "
                    f"{zahlen['neu']} neue Aufgabe(n)"
                    + (f", {zahlen['fehler']} nicht prüfbar" if zahlen["fehler"] else ""))
    # Als "heute gelaufen" zaehlt nur ein Lauf ohne Fehler nach dem
    # Tagesabschluss; sonst versucht es der naechste Takt noch einmal.
    aktion = (NACHPRUEFUNG_LAUF if not zahlen["fehler"] and jetzt.hour >= NACHPRUEFUNG_AB_STUNDE
              else "nachpruefung")
    store.protokoll(aktion, bericht_text, erfolg=not zahlen["fehler"])
    return zahlen


# ------------------------------------------------------------ Stornorechnung
# Wird eine versendete Rechnung in OPERA storniert, hat der Kunde eine
# Rechnung, die es nicht mehr gibt. Die Nachpruefung meldet das als Aufgabe;
# von dort erzeugt ein Mensch die Stornorechnung und schickt sie ab — nie
# automatisch (Entscheidung des Hauses, 02.11.2026). Gebaut wird sie aus der
# archivierten XRechnung, siehe app/storno.py.

def storno_hindernis(cfg: dict, bill_no: int) -> str | None:
    """Warum es zu dieser Rechnung keine Stornorechnung geben kann — oder
    None, wenn sie erzeugt werden kann."""
    satz = store.rechnung(bill_no) or {}
    if satz.get("status") != "gesendet":
        return "Die Rechnung ist nicht versendet — ohne Versand braucht es keine Stornorechnung."
    if not str(satz.get("nachpruefung_schluessel") or "").startswith("STORNO"):
        return ("Die Nachprüfung hat keinen Storno in OPERA festgestellt. Eine Stornorechnung "
                "gibt es nur zu einer Rechnung, die in OPERA storniert ist.")
    if satz.get("storno_versand") == "gesendet":
        return (f"Die Stornorechnung {storno.nummer(bill_no)} ist am "
                f"{(satz.get('storno_am') or '')[:10]} bereits versendet worden.")
    if satz.get("storno_versand") == "begonnen":
        return ("Der Versand der Stornorechnung hat begonnen, das Ergebnis ist nicht bestätigt — "
                "bitte prüfen, ob die Mail hinausging. Kein zweiter Versand.")
    if versendete_fassung(cfg, bill_no) is None:
        return "Die versendete Fassung fehlt im Archiv — die Stornorechnung lässt sich nicht bauen."
    return None


def storno_erzeugen(cfg: dict, bill_no: int, pruefen: bool = True) -> tuple[bytes, list[str]]:
    """Baut die Stornorechnung aus der archivierten Fassung. Liefert (xml,
    Befunde). Schreibt nichts — Ansehen veraendert nichts."""
    grund = storno_hindernis(cfg, bill_no)
    if grund:
        raise ValueError(grund)
    xml = storno.aus_rechnung(versendete_fassung(cfg, bill_no).read_bytes(),
                              datetime.now().date().isoformat())
    befunde: list[str] = []
    if pruefen:
        befunde, _ = kosit_pruefen(cfg, xml, bill_no)
    return xml, befunde


def storno_versenden(cfg: dict, bill_no: int, benutzer: str) -> str:
    """Erzeugt, prueft, archiviert und verschickt die Stornorechnung an den
    Empfaenger der Rechnung. Wirft bei Problemen."""
    if not _versand_sperre.acquire(timeout=2):
        raise Beschaeftigt("Gerade wird eine andere Rechnung versendet (Automatiklauf). "
                           "Bitte einen Moment warten und es erneut versuchen.")
    try:
        satz = store.rechnung(bill_no) or {}
        an = (satz.get("empfaenger") or "").strip()
        if not an:
            raise ValueError("Bei der Rechnung ist kein Empfänger vermerkt.")
        xml, befunde = storno_erzeugen(cfg, bill_no)
        nummer = storno.nummer(bill_no)
        if befunde:
            store.protokoll("storno", "Prüfung fehlgeschlagen: " + "; ".join(befunde),
                            bill_no=bill_no, benutzer=benutzer, erfolg=False)
            raise ValueError("Stornorechnung nicht versendet, Prüfung fehlgeschlagen: "
                             + "; ".join(befunde))
        if (cfg.get("automatik") or {}).get("testlauf"):
            store.protokoll("testlauf", f"Stornorechnung {nummer}: kein Versand (Testlauf "
                            f"aktiv). Ziel wäre {an}", bill_no=bill_no, benutzer=benutzer)
            return "testlauf"
        # Wie bei der Rechnung: erst archivieren, dann senden.
        archiv = _ordner(cfg, "archiv_ordner") / f"{nummer}.xml"
        try:
            archiv.write_bytes(xml)
        except OSError as e:
            raise ValueError(f"Kein Versand: Die Archivkopie der Stornorechnung liess sich "
                             f"nicht schreiben ({e}).") from e
        store.setzen(bill_no, storno_versand="begonnen", storno_am=store.jetzt())
        ist_cl = float(satz.get("city_ledger") or 0) != 0
        try:
            kennung = mailer.senden(cfg, an=an, bill_no=bill_no,
                                    issuedate=satz.get("issuedate") or "",
                                    xml=xml, xml_name=archiv.name, city_ledger=ist_cl,
                                    storno=True)
        except mailer.MailFehler as e:
            # Nichts ging hinaus — ein neuer Versuch ist erlaubt.
            store.setzen(bill_no, storno_versand=None, storno_am=None)
            store.protokoll("storno", f"Versand fehlgeschlagen an {an}: {e}",
                            bill_no=bill_no, benutzer=benutzer, erfolg=False)
            raise
        store.setzen(bill_no, storno_versand="gesendet", storno_am=store.jetzt(),
                     nachpruefung_erledigt=store.jetzt())
        bcc = ", ".join(mailer.blindkopien(cfg, ist_cl)) or "-"
        store.protokoll("storno", f"Stornorechnung {nummer} an {an}, BCC {bcc}, {kennung}",
                        bill_no=bill_no, benutzer=benutzer)
        return kennung
    finally:
        _versand_sperre.release()
