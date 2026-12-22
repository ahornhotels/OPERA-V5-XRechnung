"""Funktionstest ohne Datenbank: startet die Anwendung, meldet sich an und
ruft alle Seiten auf. Faengt Vorlagen- und Verdrahtungsfehler ab.

ERFUNDENE TESTDATEN
Alle Belege, Namen und Betraege hier sind erfunden. Das war einmal anders:
Drei Belege trugen echte Betraege aus einem Produktivbestand, und dieser Test
fiel rot aus, sobald jemand im Haus einen davon stornierte — ohne dass am Code
etwas falsch gewesen waere. Die Zahlenverhaeltnisse sind erhalten geblieben,
damit die Rundungspruefungen weiter greifen; die Herkunft ist es nicht.
"""

import json, os, pathlib, shutil, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

# Der Test arbeitet auf KOPIEN von Konfiguration und Bestandsdatenbank.
# Vorher lief er auf den echten Dateien und hinterliess dort seine Testwerte:
# Blindkopie ueberschrieben, Mailversand abgeschaltet, Rechnungen im Bestand.
# Beim naechsten Lauf fielen dann Pruefungen rot aus, obwohl am Code nichts
# fehlte — der Test hatte sich seine eigene Grundlage zerschossen.
# Das Umlenken muss VOR dem ersten Import von app.config geschehen.
_echt = pathlib.Path(__file__).resolve().parent.parent
_sandkasten = pathlib.Path(tempfile.mkdtemp(prefix="xrechnung-test-"))
shutil.copytree(_echt / "config", _sandkasten / "config")
(_sandkasten / "data").mkdir()
# Der Sandkasten enthaelt eine KOPIE von secret.key, users.json und app.json —
# also den Schluessel und die damit entschluesselbaren Zugangsdaten. Er lag
# nach jedem Lauf dauerhaft in /tmp, waehrend die Schlusszeile meldete, die
# echte Konfiguration sei unberuehrt geblieben. Das stimmte, sagte aber nicht
# alles.
import atexit as _atexit
_atexit.register(lambda: shutil.rmtree(_sandkasten, ignore_errors=True))
os.chmod(_sandkasten, 0o700)
os.environ["XRECHNUNG_BASIS"] = str(_sandkasten)
os.environ["XRECHNUNG_CONFIG_DIR"] = str(_sandkasten / "config")
os.environ["XRECHNUNG_DATEN_DIR"] = str(_sandkasten / "data")
os.environ["XRECHNUNG_LOG_DIR"] = str(_sandkasten / "logs")

try:
    from fastapi.testclient import TestClient
except RuntimeError as e:
    # httpx steht bewusst nicht in requirements.txt — es braucht nur der Test.
    # Auf einer Anlage, die genau danach eingerichtet wurde, brach der Test
    # hier mit einer Meldung ab, die nicht sagt, was zu tun ist.
    print("Der Selbsttest braucht httpx, die Anwendung selbst nicht.\n"
          f"  Meldung: {e}\n"
          "  Auf einem Entwicklungsrechner:  pip install -r requirements-dev.txt\n"
          "  Auf einer Produktivanlage NICHT ins venv installieren, sondern daneben:\n"
          "      pip install --target /tmp/testwerkzeug httpx\n"
          "      PYTHONPATH=/tmp/testwerkzeug python tools/smoketest.py")
    sys.exit(2)
from app import auth, config, opera, store, xml_build

BASE = pathlib.Path(__file__).resolve().parent.parent
fehler = []

def pruefe(bedingung, text):
    print(("  ok   " if bedingung else "  FEHL ") + text)
    if not bedingung:
        fehler.append(text)

print("Testdaten sind erfunden — keine Datenbank noetig.\n")
from app import updater, validate
import os as _os, stat as _stat
print("1) Konfiguration")
cfg = config.laden()
pruefe(isinstance(cfg.get("property", {}).get("resort"), str) and cfg["property"]["resort"],
       f"app.json geladen (Resort {cfg.get('property', {}).get('resort')})")
oeff = config.oeffentlich(cfg)
pruefe(oeff["mail"]["passwort"] in ("", "gesetzt"), "Passwoerter erscheinen nie im Klartext")

# Der Schluessel entschluesselt die Zugangsdaten zu OPERA und zum Mailserver,
# die Benutzerdatei traegt die Passwort-Hashes. Beide lagen mit der
# Standardmaske auf der Platte — weltweit lesbar, geschuetzt nur durch ein
# 'chmod 700' auf den Ordner, das genau ein Zweig genau eines
# Installationsskripts setzt.
if hasattr(_os, "geteuid"):
    config._key()          # legt an oder zieht die Rechte nach
    # Reihenfolge wie beim Start der Anwendung (main.py): erst die Datenbank,
    # dann die Zugaenge. Ohne users.json - ein frischer Checkout - legt
    # benutzer_laden den admin an und beendet dabei dessen Sitzungen; ohne
    # Schema brach der Test dort mit "no such table: sitzungen" ab.
    store.init()
    auth.benutzer_laden()
    for _datei in (config.KEY_FILE, auth.USER_DATEI):
        _rechte = _stat.S_IMODE(_datei.stat().st_mode)
        pruefe(_rechte & 0o077 == 0,
               f"{_datei.name} ist nur fuer den Eigentuemer lesbar ({oct(_rechte)})")
    # Auch eine von Hand danebengelegte Sicherung. Sie traegt denselben Inhalt
    # wie app.json — die naechste koennte Zugangsdaten enthalten.
    _sicherung = config.CONFIG_DIR / "app.json.vor_irgendwas"
    _sicherung.write_text("{}", encoding="utf-8")
    _os.chmod(_sicherung, 0o644)
    _angefasst = config.ordner_absichern()
    pruefe(_sicherung.name in _angefasst,
           f"eine offene Handsicherung wird zugezogen ({_angefasst})")
    pruefe(_stat.S_IMODE(_sicherung.stat().st_mode) & 0o077 == 0,
           "und liegt danach nur noch fuer den Eigentuemer offen")
    pruefe("app.example.json" not in config.ordner_absichern(),
           "die Vorlage bleibt ausgenommen — sie enthaelt keine Geheimnisse")
    _sicherung.unlink()

# Die folgenden Vorgaben gehoeren zum PROGRAMM, nicht zur Anlage. Sie deshalb
# gegen die Vorlage pruefen: Wer sie gegen die geladene Konfiguration prueft,
# meldet einem zweiten Haus mit anderem Kuerzel einen Fehler im Code — und
# uebersieht umgekehrt, dass die Vorlage falsche Vorgaben traegt.
_vorlage = json.loads((BASE / "config" / "app.example.json").read_text(encoding="utf-8"))
pruefe("keine zusaetzliche Rechnung" in _vorlage["mail"]["text"],
       "Vorlage: Mailtext stellt klar: dieselbe Rechnung, keine zweite Forderung")
import re as _re0
pruefe("{bill_no}" in _vorlage["mail"]["betreff"], "Vorlage: Betreff traegt die Rechnungsnummer")
# Geprueft wird die FORM, nicht der Name. Vorher stand hier der Name des
# Repositorys fest — und damit fiel dieser Test bei jedem Abzweig rot aus,
# ohne dass etwas falsch gewesen waere. Wer die Anwendung forkt, traegt sein
# eigenes Repository ein; genau dafuer ist die Einstellung da.
pruefe(_re0.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", _vorlage["update"]["repo"] or ""),
       f"Vorlage: Update-Vorgabe ist ein Repository in der Form Konto/Name "
       f"({_vorlage['update']['repo']})")
pruefe(_vorlage["update"]["zweig"] == "main",
       "Vorlage: Update-Vorgabe zeigt auf den Standardzweig main")
# Und in der geladenen Konfiguration nur das, was jede Anlage braucht.
for _feld in ("repo", "zweig"):
    pruefe(bool((cfg.get("update") or {}).get(_feld)),
           f"die Anlage hat update.{_feld} gesetzt ({(cfg.get('update') or {}).get(_feld)})")

print("1b) Aktualisierung darf die Konfiguration nicht ueberschreiben")
import json as _json
# Alle Dateipfade hier zeigen in den Sandkasten (config.CONFIG_DIR), nicht in
# den Betriebsordner. Dieser Block schreibt eine Wegwerf-Konfiguration und
# LOESCHT sie danach — auf der echten Datei war das ein Datenverlust.
eigene = config.CONFIG_DIR / "app.json"
# Eine Konfiguration wie nach einem Update: eigene Werte, aber alte Struktur
alt = {
    "server": {"port": 9999},                       # eigener Wert, weicht ab
    "property": {"resort": "MEINHAUS", "ust_id": "DE999999999"},
    "mail": {"bcc": "chef@meinhaus.de", "aktiv": False},
}
eigene.write_text(_json.dumps(alt, indent=2), encoding="utf-8")
frisch = config.laden()
pruefe(frisch["server"]["port"] == 9999, "eigener Port bleibt erhalten")
pruefe(frisch["property"]["resort"] == "MEINHAUS", "eigenes Resort bleibt erhalten")
pruefe(frisch["property"]["ust_id"] == "DE999999999", "eigene USt-IdNr. bleibt erhalten")
pruefe(frisch["mail"]["bcc"] == "chef@meinhaus.de", "eigener BCC bleibt erhalten")
pruefe(frisch["mail"]["aktiv"] is False, "eigener Schalter bleibt aus (nicht durch Vorgabe ueberschrieben)")
pruefe("auswahl" in frisch and "firmenprofile" in frisch["auswahl"],
       "neue Einstellungen kommen aus der Vorlage dazu")
pruefe("validierung" in frisch and "update" in frisch,
       "auch ganze neue Abschnitte werden ergaenzt")
pruefe(frisch["automatik"]["testlauf"] is True, "Vorgabe fuer Unbekanntes greift")
# Zweiter Lauf darf nichts mehr veraendern
zweiter = config.laden()
pruefe(zweiter["server"]["port"] == 9999 and zweiter["property"]["resort"] == "MEINHAUS",
       "wiederholtes Laden bleibt stabil")
kopie = config.sichern()
pruefe(kopie is not None and kopie.exists(), "Konfiguration laesst sich sichern")
kopie.unlink()
eigene.unlink()

print("1c) Nicht schreibbare Konfiguration darf nicht stumm scheitern")
import os as _os, stat as _stat
# root ignoriert 0555 auf einem Verzeichnis und schreibt trotzdem. Der Block
# pruefte damit nicht die Anwendung, sondern die Identitaet des Aufrufers —
# und haette einen echten Fehler in config.schreibbar() gar nicht finden
# koennen. Ein uebersprungener Test, der es sagt, ist ehrlicher als ein roter.
_als_root = hasattr(_os, "geteuid") and _os.geteuid() == 0
if _als_root:
    print("  ---  uebersprungen: als root ausgefuehrt, Dateirechte greifen nicht")
if not _als_root:
    eigene = config.CONFIG_DIR / "app.json"
    eigene.write_text(_json.dumps({"mail": {"bcc": "vorher@beispiel.de"}}, indent=2), encoding="utf-8")
    config.laden()
    moeglich, _ = config.schreibbar()
    pruefe(moeglich, "beschreibbare Konfiguration wird als solche erkannt")
    # Eine schreibgeschuetzte Datei allein blockiert NICHT: Geschrieben wird ueber
    # eine temporaere Datei mit anschliessendem Umbenennen, und das haengt an den
    # Rechten des Verzeichnisses.
    _os.chmod(eigene, 0o444)
    try:
        cfg_test = config.laden()
        cfg_test["mail"]["bcc"] = "trotzdem@beispiel.de"
        config.speichern(cfg_test)
        pruefe(config.laden()["mail"]["bcc"] == "trotzdem@beispiel.de",
               "schreibgeschuetzte Datei in beschreibbarem Ordner laesst sich ersetzen")
    except config.KonfigFehler:
        pruefe(False, "schreibgeschuetzte Datei in beschreibbarem Ordner laesst sich ersetzen")
    finally:
        if eigene.exists():
            _os.chmod(eigene, 0o644)

    # Der Fall, der wirklich blockiert: das VERZEICHNIS ist nicht beschreibbar
    _os.chmod(config.CONFIG_DIR, 0o555)
    try:
        moeglich, grund = config.schreibbar()
        pruefe(not moeglich, "nicht beschreibbares Verzeichnis wird erkannt")
        pruefe("chown" in grund, f"die Meldung nennt den Weg zur Loesung: {grund[:55]}...")
        try:
            cfg_test = config.laden()
            cfg_test["mail"]["bcc"] = "geht-nicht@beispiel.de"
            config.speichern(cfg_test)
            pruefe(False, "Speichern wirft dann KonfigFehler statt HTTP 500")
        except config.KonfigFehler as e:
            pruefe("chown" in str(e), "Speichern wirft KonfigFehler mit Loesungshinweis")
        pruefe(config.laden()["mail"]["bcc"] == "trotzdem@beispiel.de",
               "Laden funktioniert weiter, auch wenn nicht geschrieben werden kann")
    finally:
        _os.chmod(config.CONFIG_DIR, 0o755)
        eigene.unlink(missing_ok=True)

print("1c2) Programm oder Bestand — wogegen loesen Pfade auf?")
# Der Unterschied entscheidet ueber aufbewahrungspflichtige Belege. In der
# Konfiguration steht "data/xml". Loeste das gegen das PROGRAMM auf, laegen die
# erzeugten Rechnungen in der Freigabe — und das Aufraeumen alter Freigaben
# loeschte sie nach der dritten Aktualisierung. Still, ohne Fehlermeldung.
from app import ablauf, pfade, validate as _val
pruefe(pfade.BASIS == _sandkasten,
       f"die Installation liegt, wo XRECHNUNG_BASIS sagt ({pfade.BASIS})")
pruefe(pfade.PROGRAMM == BASE,
       "das Programm bleibt, wo der Code liegt — Handbuch und SQL gehoeren dorthin")
pruefe(pfade.BASIS != pfade.PROGRAMM,
       "und beide sind im Test wirklich verschieden, sonst prueft das hier nichts")

_cfg_pfade = json.loads(json.dumps(cfg))
_cfg_pfade["ablage"] = {"xml_ordner": "data/xml", "archiv_ordner": "data/archiv"}
for _schluessel in ("xml_ordner", "archiv_ordner"):
    _ziel = ablauf._ordner(_cfg_pfade, _schluessel)
    pruefe(_sandkasten in _ziel.parents or _ziel.parent == _sandkasten / "data",
           f"{_schluessel} liegt im Bestand, nicht im Programm ({_ziel})")
    pruefe(pfade.PROGRAMM not in _ziel.parents,
           f"{_schluessel} liegt NICHT unter dem Programmverzeichnis")
_cfg_pfade["validierung"] = dict(cfg["validierung"],
                                 kosit_jar="validation/validationtool.jar")
_z = _val.zustand(_cfg_pfade)
pruefe(str(_sandkasten) in _z["jar"],
       f"auch der Validator wird gegen den Bestand aufgeloest ({_z['jar']})")
pruefe(str(pfade.im_bestand("/tmp/absolut")) == "/tmp/absolut",
       "ein absoluter Pfad bleibt absolut")
# Und die Logs: sie gehoeren zum Betrieb, nicht zum Programm.
pruefe(pfade.LOG_DIR == _sandkasten / "logs", "die Logs liegen im Bestand")

print("1d) Alle Abfragen gegen das Data Dictionary")
import subprocess as _sp
lauf = _sp.run([sys.executable, str(BASE / "tools" / "sql_pruefen.py")],
               capture_output=True, text=True, cwd=str(BASE))
pruefe(lauf.returncode == 0,
       "sql/opera/*.sql verwenden nur Spalten, die es wirklich gibt")
# Zwei Formen, die keine Spaltenfehler sind, aber jede Abfrage von
# Millisekunden auf Sekunden ziehen — beide sind hier vorgekommen. Geprueft
# wird, dass die Regel sie FINDET; eine Regel, von der man nicht gesehen hat,
# dass sie anschlagen kann, ist eine Behauptung.
sys.path.insert(0, str(BASE / "tools"))
from sql_pruefen import pruefe_folio_zugriff as _folio
pruefe(len(_folio("FROM opera.folio$_tax d WHERE d.folio_no = 4711")) == 1,
       "die Regel findet die direkte Suche ueber FOLIO_NO")
pruefe(len(_folio("FROM opera.folios fo WHERE fo.folio_no = f.folio_no")) == 1,
       "die Regel findet die korrelierte Folionummer")
pruefe(all(not _folio(q.read_text(encoding="utf-8"))
           for q in (BASE / "sql" / "opera").glob("*.sql")),
       "und keine der heutigen Abfragen faellt darunter")
if lauf.returncode != 0:
    for zeile in lauf.stdout.splitlines():
        if "FEHLER" in zeile:
            print("        ", zeile.strip())

print("1d2) Die Obergrenze darf nicht vor dem Firmenfilter greifen")
sql_liste = (BASE / "sql" / "opera" / "invoice_list.sql").read_text(encoding="utf-8")
pos_filter = sql_liste.find(":nur_firmen")
pos_grenze = sql_liste.find("FETCH FIRST")
pruefe(pos_filter != -1, "der Firmenfilter steht in der Abfrage")
pruefe(pos_filter < pos_grenze,
       "der Firmenfilter steht VOR der Obergrenze — sonst schneidet sie ungefiltert ab")
pruefe(sql_liste.count("SELECT * FROM (") == 1,
       "die Abfrage filtert in einer aeusseren Huelle")
vorlage = _json.loads((config.CONFIG_DIR / "app.example.json").read_text(encoding="utf-8"))
pruefe(vorlage["auswahl"]["hoechstens"] >= 2000,
       f"die Obergrenze deckt mehr als ein paar Tage ab ({vorlage['auswahl']['hoechstens']})")

print("1e) Schema-Wanderung: alte Arbeitsliste bekommt neue Spalten")
import sqlite3 as _sq
_alt_db = store.DB_FILE
# Im Sandkasten, nicht unter BASE/data: Dort blieben -shm und -wal der
# Wegwerf-Datenbank im echten Datenordner der Anlage liegen.
store.DB_FILE = store.DATEN_DIR / "wanderung_test.sqlite"
store.DB_FILE.unlink(missing_ok=True)
_c = _sq.connect(store.DB_FILE)
_c.executescript("""CREATE TABLE rechnungen (bill_no INTEGER PRIMARY KEY, resort TEXT,
     status TEXT, kunde TEXT, zuerst_gesehen TEXT);
   INSERT INTO rechnungen VALUES (4711,'IHRHAUS','neu','Alte GmbH','2026-09-01');""")
_c.commit(); _c.close()
try:
    store.init()
    _c = _sq.connect(store.DB_FILE)
    spalten = {z[1] for z in _c.execute("PRAGMA table_info(rechnungen)")}
    daten = _c.execute("SELECT kunde, status FROM rechnungen").fetchall()
    _c.close()
    pruefe("city_ledger" in spalten, "fehlende Spalte wird beim Start ergaenzt")
    pruefe("firmenbezug" in spalten and "empfaenger" in spalten,
           "auch aeltere Erweiterungen werden nachgezogen")
    pruefe(daten == [("Alte GmbH", "neu")], "vorhandene Daten bleiben erhalten")
    store.init()   # zweiter Lauf muss folgenlos bleiben
    pruefe(True, "wiederholter Start ergaenzt nichts mehr")
finally:
    for _endung in ("", "-shm", "-wal"):
        pathlib.Path(str(store.DB_FILE) + _endung).unlink(missing_ok=True)
    store.DB_FILE = _alt_db
pruefe(str(_alt_db).startswith(str(_sandkasten)),
       "die Arbeitsliste des Tests liegt im Sandkasten, nicht im Datenordner der Anlage")

# Von Hand bearbeitete app.json mit einfachem Backslash im Windows-Pfad: Der
# Dienst startete nicht, im Protokoll stand nur "Invalid \\escape". Die Meldung
# muss Zeile, Einstellung und Abhilfe nennen — aber nicht den Inhalt der Zeile.
_kaputt = _sandkasten / "kaputt.json"
_kaputt.write_text('{\n  "datenbank": {\n    "passwort": "geheim123",\n'
                   '    "oracle_client_pfad": "C:\\oracle\\client"\n  }\n}\n', encoding="utf-8")
try:
    config._json_lesen(_kaputt)
    pruefe(False, "eine app.json mit einfachem Backslash meldet sich verstaendlich")
except config.KonfigFehler as e:
    pruefe("Zeile 4" in str(e) and "oracle_client_pfad" in str(e) and "C:/oracle/client" in str(e)
           and "geheim123" not in str(e),
           f"eine app.json mit einfachem Backslash meldet Zeile, Einstellung und Abhilfe ({str(e)[-120:]})")

print("2) Anmeldung")
store.init()
auth.anlegen("pruefer", "Geheim!123", "verwalten")
pruefe(auth.anmelden("pruefer", "falsch", "127.0.0.1") is None, "falsches Passwort wird abgelehnt")
token = auth.anmelden("pruefer", "Geheim!123", "127.0.0.1")
pruefe(bool(token), "richtiges Passwort meldet an")
pruefe(auth.netz_erlaubt("10.0.5.7", ["10.0.0.0/8"]), "Netzfilter laesst Hausnetz durch")
pruefe(not auth.netz_erlaubt("8.8.8.8", ["10.0.0.0/8"]), "Netzfilter sperrt fremdes Netz")
pruefe(not auth.zugang_aus_netz("8.8.8.8", {"erlaubte_netze": ["10.0.0.0/8"]}),
       "Netzfilter ohne Schalter-Eintrag ist an (Vorgabe: sperren)")
pruefe(auth.zugang_aus_netz("8.8.8.8", {"netzfilter_aktiv": False, "erlaubte_netze": ["10.0.0.0/8"]}),
       "Netzfilter aus: fremdes Netz kommt herein")
pruefe(not auth.zugang_aus_netz("8.8.8.8", {"netzfilter_aktiv": "nein", "erlaubte_netze": ["10.0.0.0/8"]})
       and not auth.zugang_aus_netz("8.8.8.8", {"netzfilter_aktiv": None, "erlaubte_netze": ["10.0.0.0/8"]}),
       "Netzfilter: nur ein echtes false schaltet ab, ein kaputter Eintrag laesst ihn an")

print("3) XML-Bau mit Beispieldaten (Beleg 1400003 aus der Live-Pruefung)")
rechnung = {
    "bill_no": 1400003,
    "header": {
        "id": 1400003, "issuedate": "2026-07-13", "duedate": "2026-07-27",
        "invoicetypecode": "380", "documentcurrencycode": "EUR",
        "buyerreference": "991-33333TEST-33",
        "startdate": "2026-07-08", "enddate": "2026-07-13",
        "suppliername": "Musterhotel", "supplierregistrationname": "Musterhotel GmbH",
        "supplierstreetname": "Musterstrasse 1", "suppliercityname": "Berlin",
        "supplierpostalzone": "10787", "supplieridentificationcode": "DE",
        "suppliercompanyid": "DE123456789", "suppliercontactname": "Buchhaltung",
        "suppliercontacttelephone": "+49 30 000000", "suppliercontactelectronicmail": "buchhaltung@example.com",
        "customername": "Beispiel GmbH", "customerregistrationname": "Beispiel GmbH",
        "customerstreetname": "Musterweg 1", "customercityname": "Berlin",
        "customerpostalzone": "10115", "customeridentificationcode": "DE",
        "customerendpointid": "rechnung@beispiel.de",
        "payeefinancialaccountid": "DE02120300000000202051", "payeefinancialaccountbic": "BYLADEM1001",
        "payeefinancialaccountname": "Musterhotel GmbH",
        "prepaidamount": 0.0, "payableamount": 3688.57,
    },
    "lines": [
        {"itemname": "Accommodation 7%", "itemcode": "1000", "invoicedquantity": 1,
         "lineextensionamountnet": 2748.18, "lineextensionamount": 2940.55,
         "priceamount": 2748.18, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7},
        {"itemname": "Breakfast 7%", "itemcode": "2000", "invoicedquantity": 1,
         "lineextensionamountnet": 139.72, "lineextensionamount": 149.50,
         "priceamount": 139.72, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7},
        {"itemname": "City Tax 7%", "itemcode": "7600", "invoicedquantity": 1,
         "lineextensionamountnet": 206.14, "lineextensionamount": 220.57,
         "priceamount": 206.14, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7},
        {"itemname": "Breakfast beverages 19%", "itemcode": "2004", "invoicedquantity": 1,
         "lineextensionamountnet": 12.56, "lineextensionamount": 14.95,
         "priceamount": 12.56, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19},
        {"itemname": "Parking 19%", "itemcode": "5200", "invoicedquantity": 1,
         "lineextensionamountnet": 100.84, "lineextensionamount": 120.00,
         "priceamount": 100.84, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19},
        {"itemname": "Late Cancellation fee 0%", "itemcode": "5410", "invoicedquantity": 1,
         "lineextensionamountnet": 243.00, "lineextensionamount": 243.00,
         "priceamount": 243.00, "classifiedtaxcategoryid": "Z", "classifiedtaxcategorypercent": 0},
    ],
    "tax_breakdown": [
        {"taxcategorypercent": 7, "taxcategoryid": "S", "taxableamount": 3094.04, "taxamount": 216.58},
        {"taxcategorypercent": 19, "taxcategoryid": "S", "taxableamount": 113.40, "taxamount": 21.55},
        {"taxcategorypercent": 0, "taxcategoryid": "Z", "taxableamount": 243.00, "taxamount": 0.00},
    ],
    "totals": {"invoicenet": 3450.44, "invoicegross": 3688.57, "invoicetaxtotal": 238.13, "spay_cl": 3688.57},
    "deposits": [],
    "kontrolle": {"kopf_netto": 3450.44, "kopf_brutto": 3688.57,
                  "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0},
}
hinweise = xml_build.pruefsummen(rechnung)
pruefe(not hinweise, f"Vorpruefung sauber ({hinweise})")
# Aeltere OPERA: Positionen ohne Umsatzsteuer (dort die City Tax) zaehlen
# nicht in TOTAL_NET, nur in TOTAL_GROSS. Die Klammer geht dann nur auf, wenn
# die Abweichung GENAU die 0-%-Positionen sind UND das Brutto stimmt.
_alt_opera = json.loads(json.dumps(rechnung))
_alt_opera["kontrolle"]["kopf_netto"] = 3450.44 - 243.00 + 0.00329  # ungerundet wie dort
pruefe(not [h for h in xml_build.pruefsummen(_alt_opera) if "Folio-Klammer" in h],
       "aeltere OPERA: Kopf ohne die 0-%-Positionen, Brutto stimmt — keine Klammer-Meldung")
_alt_falsch = json.loads(json.dumps(_alt_opera))
_alt_falsch["kontrolle"]["kopf_brutto"] = 3688.57 - 243.00
pruefe(any("Folio-Klammer" in h for h in xml_build.pruefsummen(_alt_falsch)),
       "stimmt dabei das Brutto nicht, bleibt die Meldung")
# Dasselbe gegen die Steuertoepfe des Kopfs: Dort steht die City Tax in
# keinem Topf. Gemeldet aus einem frisch eingerichteten Haus: jede Rechnung
# mit City Tax "Steuersatz 0.00 %: Die Positionen ergeben 2.50, der
# Rechnungskopf in OPERA fuehrt 0.00".
_alt_topf = json.loads(json.dumps(_alt_opera))
_alt_topf["tax_kopf"] = [{"taxcategorypercent": 7, "taxableamount": 3094.04},
                         {"taxcategorypercent": 19, "taxableamount": 113.40}]
pruefe(not [h for h in xml_build.pruefsummen(_alt_topf) if h.startswith("Steuersatz")],
       "aeltere OPERA: 0-%-Position in keinem Steuertopf, Brutto stimmt — keine Meldung "
       f"({[h for h in xml_build.pruefsummen(_alt_topf) if h.startswith('Steuersatz')]})")
_alt_topf_falsch = json.loads(json.dumps(_alt_topf))
_alt_topf_falsch["kontrolle"]["kopf_brutto"] = 3688.57 - 243.00
pruefe(any(h.startswith("Steuersatz 0") for h in xml_build.pruefsummen(_alt_topf_falsch)),
       "stimmt dabei das Brutto nicht, meldet die Gegenprobe den 0-%-Topf weiter")
_alt_topf_falsch = json.loads(json.dumps(rechnung))
_alt_topf_falsch["tax_kopf"] = [{"taxcategorypercent": 7, "taxableamount": 3094.04},
                                {"taxcategorypercent": 19, "taxableamount": 113.40},
                                {"taxcategorypercent": 0, "taxableamount": 143.00}]
_alt_topf_falsch["kontrolle"]["kopf_netto"] = 3350.44
pruefe(any(h.startswith("Steuersatz 0") for h in xml_build.pruefsummen(_alt_topf_falsch)),
       "fuehrt der Kopf im 0-%-Topf einen anderen Betrag, bleibt die Meldung")
_alt_falsch = json.loads(json.dumps(rechnung))
_alt_falsch["kontrolle"]["kopf_netto"] = 3450.44 - 200.00
pruefe(any("Folio-Klammer" in h for h in xml_build.pruefsummen(_alt_falsch)),
       "ist die Abweichung nicht genau die 0-%-Summe, bleibt die Meldung")
# Mit Anzahlung (dasselbe Haus): Positionen 535,51, Kopf 475,31 — der
# Unterschied ist die City Tax (Gruppe MI) mit 60,20. Die Steuerumbuchung der
# Anzahlung steht ebenfalls in MI, einmal plus, einmal minus.
_roh_mi = {"anzahlung_abzuege": [{"netto": 2420.55, "steuer": 459.90}],
           "lines": [{"tc_group": "MI", "lineextensionamountnet": 60.20},
                     {"tc_group": "MI", "lineextensionamountnet": 459.90},
                     {"tc_group": "MI", "lineextensionamountnet": -459.90},
                     {"tc_group": "PAIDOUTS", "lineextensionamountnet": 34.85}]}
_r_mi = {"allowances": [{"amount": 2880.45}], "lines": []}
_k_mi = {"kopf_brutto": 350.00, "anzahlung_brutto": 0.0}
from decimal import Decimal as _D
pruefe(xml_build._klammer_ohne_null(_r_mi, _roh_mi, _k_mi, _D("60.197"), _D("350.00")),
       "aeltere OPERA mit Anzahlung: Abweichung = City Tax (MI), Brutto stimmt — keine Meldung")
pruefe(not xml_build._klammer_ohne_null(_r_mi, _roh_mi, _k_mi, _D("60.197"), _D("351.00")),
       "stimmt das Brutto nicht, bleibt die Meldung")
pruefe(not xml_build._klammer_ohne_null(_r_mi, _roh_mi, _k_mi, _D("95.05"), _D("350.00")),
       "ist die Abweichung etwas anderes als die City Tax, bleibt die Meldung")
# Paid Out steht nicht in den Steuertoepfen des Kopfs, wohl aber als 0-%-Position.
_roh_po = dict(_roh_mi, tax_kopf=[
    {"satz_fehlt": "N", "taxcategorypercent": 0, "taxableamount": 146.60, "taxamount": 0},
    {"satz_fehlt": "J", "taxcategorypercent": None, "taxableamount": -2420.55, "taxamount": -459.90}],
    tax_breakdown=[{"taxcategoryid": "Z", "taxcategorypercent": 0, "taxableamount": 181.45, "taxamount": 0}])
pruefe(not [h for h in xml_build._kopf_gegenprobe_anzahlung(_roh_po) if h.startswith("Steuersatz")],
       "0 %: Abweichung = Paid Out — keine Meldung")
_roh_po2 = dict(_roh_po, lines=[z for z in _roh_po["lines"] if z["tc_group"] != "PAIDOUTS"])
pruefe([h for h in xml_build._kopf_gegenprobe_anzahlung(_roh_po2) if h.startswith("Steuersatz 0")],
       "ohne Paid Out bleibt die Abweichung ein Befund")
xml = xml_build.bauen(rechnung)
text = xml.decode()
# Eine Textdatei endet mit einem Zeilenumbruch; Jinja liess ihn weg.
pruefe(xml.endswith(b"</ubl:Invoice>\n"), "die XML-Datei endet mit einem Zeilenumbruch")
for muss in ("<cbc:BuyerReference>991-33333TEST-33", "<cbc:CustomizationID>",
             "3450.44", "3688.57", "<cbc:Percent>19.00", "<cbc:ID>Z</cbc:ID>"):
    pruefe(muss in text, f"XML enthaelt {muss[:40]}")
# BT-48 aus NAME.TAX1_NO: nur mit Laenderkennung, sonst leer (BR-CO-9).
for _roh, _soll in (("DE 123 456 789", "DE123456789"), ("de123456789", "DE123456789"),
                    ("ATU-1234.5678", "ATU12345678"), ("143/815/08150", None),
                    ("123456789", None), ("", None), (None, None),
                    ("UID 12345678", None), ("AB-1234", None), ("EL123456789", "EL123456789")):
    _k = opera.kaeufer_ustid({"customer_tax1_no": _roh})
    pruefe(_k.get("customervatid") == _soll
           and bool(_k.get("customervatid_hinweis")) is (bool(_roh) and _soll is None),
           f"BT-48 aus TAX1_NO '{_roh}' -> {_k.get('customervatid') or 'leer'}")
_mit_ust = json.loads(json.dumps(rechnung))
_mit_ust["header"]["customervatid"] = "DE123456789"
_t48 = xml_build.bauen(_mit_ust).decode()
_kunde = _t48[_t48.index("<cac:AccountingCustomerParty>"):_t48.index("</cac:AccountingCustomerParty>")]
pruefe("<cbc:CompanyID>DE123456789</cbc:CompanyID>" in _kunde
       and _kunde.index("PartyTaxScheme") < _kunde.index("PartyLegalEntity")
       and _kunde.index("PostalAddress") < _kunde.index("PartyTaxScheme"),
       "BT-48 steht beim Kaeufer zwischen Anschrift und PartyLegalEntity")
# BT-45 (PartyName des Kaeufers) abschaltbar; BT-44 bleibt, der Gast auch.
pruefe("<cac:PartyName>" in _kunde, "BT-45: ohne Einstellung steht der Handelsname beim Kaeufer")
pruefe(opera.kaeufer_handelsname_an({"property": {}})
       and not opera.kaeufer_handelsname_an({"property": {"kaeufer_handelsname": False}}),
       "BT-45: Vorgabe an, abschaltbar ueber property.kaeufer_handelsname")
_ohne45 = json.loads(json.dumps(rechnung))
_ohne45["header"]["kaeufer_handelsname"] = False
_ohne45["header"]["gastname"] = "Erika Gast"
_t45 = xml_build.bauen(_ohne45).decode()
_k45 = _t45[_t45.index("<cac:AccountingCustomerParty>"):_t45.index("</cac:AccountingCustomerParty>")]
pruefe("PartyName" not in _k45 and "<cbc:RegistrationName>" in _k45
       and "<cac:DeliveryParty>" in _t45 and "Erika Gast" in _t45,
       "BT-45 aus: kein PartyName beim Kaeufer, RegistrationName und Gast bleiben")
_echt_abf48 = opera.db.abfrage
_sql48 = []
opera.db.abfrage = lambda sql, parameter=None: (_sql48.append((sql, parameter)), [{"tax1_no": " DE 999 "}])[1]
try:
    pruefe(opera.kaeufer_tax1_no(cfg, 4711) == "DE 999"
           and "name_e" in _sql48[0][0].lower() and _sql48[0][1] == {"name_id": 4711},
           "BT-48 wird aus der Tabelle NAME_E gelesen, gebunden an das Zahlerprofil")
    def _kein_recht(sql, parameter=None):
        raise RuntimeError("ORA-00942: table or view does not exist")
    opera.db.abfrage = _kein_recht
    _k48 = opera.kaeufer_ustid({"customer_tax1_no_fehler": opera.kaeufer_tax1_no(cfg, 4711) is None})
    pruefe(not _k48.get("customervatid") and "nicht lesbar" in (_k48.get("customervatid_hinweis") or ""),
           "ohne Leserecht auf NAME_E bleibt BT-48 leer, mit Hinweis")
finally:
    opera.db.abfrage = _echt_abf48
pruefe("PartyTaxScheme" not in text[text.index("<cac:AccountingCustomerParty>"):
                                     text.index("</cac:AccountingCustomerParty>")],
       "ohne TAX1_NO kein leeres PartyTaxScheme beim Kaeufer")
# BT-20: Zahlungstext bei beglichenen Rechnungen (wie Suite8-Slim 2.4.22)
def _zt(zahlungen, prepaid, payable=0, deposits=None, abzuege=None, typ="380"):
    return xml_build.zahlungstext({"header": {"documentcurrencycode": "EUR", "invoicetypecode": typ},
                                   "zahlungen": zahlungen, "deposits": deposits or [],
                                   "anzahlung_abzuege": abzuege},
                                  {"prepaidamount": prepaid, "payableamount": payable})
_z1 = [{"datum": "2026-12-03", "zahlart": "Visa", "betrag": 1000},
       {"datum": "2026-12-03", "zahlart": "SumUp - Visa", "betrag": 100},
       {"datum": "2026-12-04", "zahlart": "Cash", "betrag": 50.5}]
pruefe(_zt(_z1, 1150.5) == "Rechnung bereits beglichen am 03.12.2026 mit 1.100,00 EUR Visa "
       "sowie am 04.12.2026 mit 50,50 EUR Bar", f"BT-20 nur Zahlungen ({_zt(_z1, 1150.5)})")
_dep = [{"billingreferenceid": "1400005", "total_gross": 9676.14},
        {"billingreferenceid": "1400009", "total_gross": 380.0}]
pruefe(_zt([], 10056.14, deposits=_dep) == "Rechnung per Vorauszahlung beglichen # 1400005 sowie # 1400009",
       "BT-20 nur Anzahlung")
pruefe(_zt([{"datum": "2026-12-03", "zahlart": "Manual - MasterCard", "betrag": 183.04}], 563.04,
           deposits=[{"billingreferenceid": "1400009", "total_gross": 380.0}])
       == "Rechnung per Vorauszahlung beglichen # 1400009 sowie am 03.12.2026 mit 183,04 EUR MasterCard",
       "BT-20 Anzahlung und Restzahlung")
pruefe(_zt([{"datum": "2026-12-03", "zahlart": "Visa", "betrag": 183.04}], 183.04,
           deposits=[{"billingreferenceid": "1400009", "total_gross": 380.0}], abzuege=[{"x": 1}])
       .startswith("Rechnung per Vorauszahlung beglichen # 1400009 sowie am"),
       "BT-20 mit als Abzug verrechneter Anzahlung")
for _fall, _args in (("offener Betrag", (_z1, 1150.5, 20)),
                     ("Summe passt nicht zu BT-113", (_z1, 1200)),
                     ("Erstattung", ([{"datum": "2026-12-03", "zahlart": "Visa", "betrag": 100},
                                      {"datum": "2026-12-04", "zahlart": "Visa", "betrag": -20}], 80)),
                     ("Zahlungen nicht lesbar", (None, 100)),
                     ("keine Zahlung (City Ledger)", ([], 0))):
    pruefe(_zt(*_args) == "", f"BT-20 kein Text: {_fall}")
pruefe(_zt(_z1, 1150.5, typ="381") == "", "BT-20 kein Text bei Gutschrift")
pruefe("tc.tc_group = 'PAY' AND tc.trx_code NOT IN ('8990'" in opera.zahlung_filter({"auswahl": {}})
       and opera.zahlung_filter({"auswahl": {"zahlungscodes": ["9005", "9280"]}}).startswith("tc.trx_code IN ('9005', '9280') AND ft.ar_number IS NULL")
       and "tc_group = 'PAY'" in opera.zahlung_filter({"auswahl": {"zahlungscodes": ["9005", "x' OR 1=1"]}}),
       "Zahlungsfilter: Vorgabe, gewaehlte Liste (auch Loyalty), unzulaessige Werte -> Vorgabe")
_f156 = opera.zahlung_filter({"auswahl": {}})
pruefe("ft.ar_number IS NULL" in _f156 and "ft.ar_led_debit IS NULL" in _f156
       and "ft.trx_no_header IS NULL" in _f156
       and ".application_parameter_values_e pv" in _f156 and "@SCHEMA@" not in _f156
       and all(f"'{n}'" in _f156 for n in opera.PARAMETER_KEINE_ZAHLUNG),
       "Vorgabe ohne Einrichtung: City Ledger und Uebertrag auch an OPERA-Parametern und Spalten erkannt")
pruefe("application_parameter_values_e" not in opera.zahlung_filter({"auswahl": {"zahlungscodes": ["9005"]}})
       and "ft.trx_no_header IS NULL" in opera.zahlung_filter({"auswahl": {"zahlungscodes": ["9005"]}})
       and "ar_number" not in opera.zahlung_filter({"auswahl": {}}, parameter=False, spalten=False),
       "eigene Auswahl: Spaltenschutz bleibt, Parameter nur in der Vorgabe")
pruefe("application_parameter_values_e" not in opera.zahlung_filter({"auswahl": {}}, parameter=False)
       and "ft.ar_number IS NULL" in opera.zahlung_filter({"auswahl": {}}, parameter=False),
       "Zahlungsfilter ohne Parametertabelle")
pruefe(all(f"'{n}'" in (BASE / "sql" / "opera" / "zahlungscodes_parameter.sql").read_text(encoding="utf-8")
           for n in opera.PARAMETER_KEINE_ZAHLUNG),
       "dieselbe Parameterliste in zahlungscodes_parameter.sql")
pruefe(opera.zahlungscodes_bekannt({"auswahl": {"zahlungscodes_bekannt": ["9005", "lr1"]}}) == ["9005", "LR1"]
       and opera.zahlungscodes_bekannt({"auswahl": {"zahlungscodes_bekannt": ["1' OR '1"]}}) == []
       and opera.zahlungscodes_bekannt({"auswahl": {}}) == [],
       "bekannte Zahlungscodes: geprueft, leer heisst nicht eingerichtet")
pruefe(opera.zahlart_namen({"auswahl": {"zahlart_namen": {"9280": " Bonus  punkte ", "9005": ""}}}) == {"9280": "Bonus punkte"},
       "eigene Namen je Zahlungscode")
pruefe(_zt([{"datum": "2026-12-03", "zahlart": "SumUp - Bonuspunkte", "zahlart_fest": True, "betrag": 25}], 25)
       == "Rechnung bereits beglichen am 03.12.2026 mit 25,00 EUR SumUp - Bonuspunkte",
       "ein eigener Name bleibt im Zahlungstext unveraendert")
pruefe(opera.keine_zahlung_codes({"auswahl": {"keine_zahlung_codes": []}}) == list(opera.KEINE_ZAHLUNG_VORGABE)
       and "'9002'" in opera.zahlung_filter({"auswahl": {"keine_zahlung_codes": [], "zahlungscodes": []}}),
       "eine leere Liste (wie in der Vorlage) heisst Vorgabe — City Ledger bleibt ausgeschlossen")
pruefe(opera.keine_zahlung_codes({"auswahl": {}}) == list(opera.KEINE_ZAHLUNG_VORGABE)
       and opera.keine_zahlung_codes({"auswahl": {"keine_zahlung_codes": "9002; 7777"}}) == ["9002", "7777"]
       and opera.keine_zahlung_codes({"auswahl": {"keine_zahlung_codes": ["9002", "1' OR '1"]}})
           == list(opera.KEINE_ZAHLUNG_VORGABE),
       "BT-20: ausgeschlossene Zahlungscodes einstellbar, unzulaessige Werte abgewiesen")
_echt_abf20 = opera.db.abfrage
_sql20 = []
opera.db.abfrage = lambda sql, parameter=None: (_sql20.append(sql), [])[1]
try:
    opera.abfragen_pruefen(cfg)
finally:
    opera.db.abfrage = _echt_abf20
pruefe(any("invoice_payments" in q or "guest_account_credit" in q.lower() for q in _sql20)
       and not any("@ZAHLUNG_FILTER@" in q for q in _sql20), "die Startpruefung setzt die Zahlungscodes ein")
pruefe(_zt([{"datum": "2026-12-03", "zahlart": "Visa", "betrag": 50},
            {"datum": "2026-12-03", "zahlart": "Visa", "betrag": -50},
            {"datum": "2026-12-03", "zahlart": "Visa", "betrag": 70}], 70)
       == "Rechnung bereits beglichen am 03.12.2026 mit 70,00 EUR Visa", "BT-20 Stornopaar hebt sich auf")
_mit_zt = json.loads(json.dumps(rechnung))
_mit_zt["zahlungen"] = [{"datum": "2026-12-03", "zahlart": "Visa",
                         "betrag": float(xml_build._normalisieren(rechnung)["totals"]["invoicegross"])}]
_mit_zt["header"]["prepaidamount"] = _mit_zt["zahlungen"][0]["betrag"]
_mit_zt["deposits"] = []
_x20 = xml_build.bauen(_mit_zt).decode()
pruefe("<cac:PaymentTerms>" in _x20 and "Rechnung bereits beglichen am 03.12.2026" in _x20
       and _x20.index("</cac:PaymentMeans>") < _x20.index("<cac:PaymentTerms>") < _x20.index("<cac:TaxTotal>"),
       "BT-20 steht im XML zwischen PaymentMeans und TaxTotal")
pruefe("<cac:PaymentTerms>" not in text, "ohne Zahlungen kein PaymentTerms-Block")
(BASE / "data" / "bt20_beispiel.xml").parent.mkdir(exist_ok=True)
(BASE / "data" / "bt20_beispiel.xml").write_text(_x20, encoding="utf-8")
(BASE / "data").mkdir(exist_ok=True)
(BASE / "data" / "beispiel.xml").write_bytes(xml)
# Die versionierte Beispieldatei ist der erste Pruefling fuer den
# KoSIT-Validator. Sie muss zum aktuellen Erzeuger passen, sonst prueft
# jemand eine veraltete Datei.
beispiel = BASE / "beispiele" / "rechnung_beispiel.xml"
pruefe(beispiel.exists(), "beispiele/rechnung_beispiel.xml ist im Repository")
if beispiel.exists():
    pruefe(beispiel.read_bytes() == xml,
           "die Beispieldatei entspricht dem aktuellen Stand (sonst neu erzeugen)")
    inhalt = beispiel.read_text(encoding="utf-8")
    # Die Beispieldatei liegt IM Repository. Sie darf nichts aus der echten
    # Konfiguration tragen — kein Hausname, keine USt-IdNr., keine Bankdaten.
    #
    # Frueher standen hier vier feste Suchwoerter: die echte BIC, der Anfang
    # der echten IBAN und der Name des Rechtstraegers. Die Pruefung, die das
    # Durchsickern verhindern sollte, schrieb die Werte damit selbst ins
    # Repository — und sie fing nur genau dieses eine Haus.
    #
    # Jetzt kommen die Suchwoerter aus config/app.json, die nicht versioniert
    # ist. Damit prueft sie bei JEDEM Haus die dortigen Werte. Fehlt die
    # Datei (frischer Klon), bleibt die Pruefung ohne Befund — dann gibt es
    # auch keine echten Werte, die durchsickern koennten.
    _echte = BASE / "config" / "app.json"
    _verraeter = []
    if _echte.exists():
        _e = json.loads(_echte.read_text(encoding="utf-8"))
        _p, _m = _e.get("property") or {}, _e.get("mail") or {}
        _verraeter = [str(w).strip() for w in (
            _p.get("haus"), _p.get("ust_id"), _p.get("iban"), _p.get("bic"),
            _p.get("kontakt_email"), _p.get("kontakt_telefon"), _p.get("resort"),
            _m.get("absender"), _m.get("bcc"),
        ) if str(w or "").strip() and len(str(w).strip()) >= 4]
    _drin = [w for w in _verraeter if w in inhalt]
    pruefe(not _drin,
           f"die Beispieldatei enthaelt keine Werte aus der echten Konfiguration ({_drin})")

print("4) Anzahlungsfall: Rechnungsbezug BG-3 und Anzahlungsbetrag BT-113")
mit_anz = json.loads(json.dumps(rechnung))
mit_anz["deposits"] = [{"billingreferenceid": 1400005, "billingreferenceissuedate": "2026-07-28",
                        "total_net": 500.0, "total_gross": 535.0}]
mit_anz["header"]["prepaidamount"] = 535.0
# BR-CO-16: Zahlbetrag = Brutto minus Anzahlung. Die neue Regel deckt auf,
# wenn eine dieser drei Zahlen nicht zu den anderen passt.
mit_anz["header"]["payableamount"] = 3688.57 - 535.00
mit_anz["kontrolle"]["kopf_netto"] = 2950.44
mit_anz["kontrolle"]["anzahlung_netto"] = 500.0
xml2 = xml_build.bauen(mit_anz).decode()
pruefe("<cac:BillingReference>" in xml2 and "1400005" in xml2, "BG-3 Rechnungsbezug erzeugt")
pruefe("<cbc:PrepaidAmount" in xml2 and "535.00" in xml2, "BT-113 Anzahlungsbetrag erzeugt")
pruefe(not xml_build.pruefsummen(mit_anz), "Folio-Klammer geht auf")

# Der Fall, der monatelang unbemerkt blieb: Die Anzahlung deckt die Rechnung
# VOLLSTAENDIG, der OPERA-Kopf weist deshalb TOTAL_GROSS = 0 aus. An echten
# Daten ist das keine Ausnahme, sondern ein erheblicher Teil aller Rechnungen
# mit Anzahlung — die Messung steht in docs/06_BEFUNDE_LIVE_DB.md. Faellt
# BT-113 hier aus, fordert die Rechnung den vollen Betrag ein zweites Mal.
voll_gedeckt = json.loads(json.dumps(rechnung))
voll_gedeckt["deposits"] = [{"billingreferenceid": 1400020,
                             "billingreferenceissuedate": "2026-09-09",
                             "total_net": 3450.44, "total_gross": 3688.57}]
voll_gedeckt["header"]["prepaidamount"] = 3688.57
voll_gedeckt["header"]["payableamount"] = 0.0
voll_gedeckt["kontrolle"] = {"kopf_netto": 0.0, "kopf_brutto": 0.0,
                             "anzahlung_netto": 3450.44, "anzahlung_brutto": 3688.57}
xml2b = xml_build.bauen(voll_gedeckt).decode()
pruefe("<cbc:PrepaidAmount currencyID=\"EUR\">3688.57</cbc:PrepaidAmount>" in xml2b,
       "voll gedeckt: BT-113 traegt den vollen Anzahlungsbetrag")
pruefe("<cbc:PayableAmount currencyID=\"EUR\">0.00</cbc:PayableAmount>" in xml2b,
       "voll gedeckt: BT-115 ist 0,00 und nicht der Gesamtbetrag")
pruefe(not xml_build.pruefsummen(voll_gedeckt), "voll gedeckt: BR-CO-16 geht auf")

# BT-113 und BT-115 stehen in totals, nicht nur in der Vorlage — sonst muesste
# die Detailseite die Formel ein zweites Mal fuehren, und genau daran lag es,
# dass sie den Anzahlungsbetrag ueberhaupt nicht zeigte.
_t = xml_build.aufbereiten(voll_gedeckt)["totals"]
pruefe(round(_t["prepaidamount"], 2) == 3688.57 and round(_t["payableamount"], 2) == 0.0,
       f"die Summen tragen BT-113 und BT-115 fuer die Anzeige ({_t['prepaidamount']} / {_t['payableamount']})")

print("3b) Kaeuferreferenz BT-10 ohne Leitweg-ID")
# BR-DE-15 macht BT-10 zur Pflicht, aber nur Behoerden haben eine Leitweg-ID.
# Ohne Ersatzwert waere jede Rechnung an einen gewoehnlichen Firmenkunden
# unerzeugbar — das betraefe die gesamte Zielmenge.
ohne_ref = json.loads(json.dumps(rechnung))
ohne_ref["header"]["buyerreference"] = ""
pruefe(any("BR-DE-15" in h for h in xml_build.pruefsummen(ohne_ref)),
       "eine leere Kaeuferreferenz wird erkannt")
# Das Muster erkennt eine Leitweg-ID. Seit 1.5.4 sperrt es nichts mehr, es
# entscheidet nur, ob die Herkunft als Leitweg-ID oder als Kaeuferreferenz der
# Firmenkartei angezeigt wird.
for _wert, _gilt in (("991-33333TEST-33", True),
                     ("04011000-1234512345-06", True),
                     ("991-12345-33", True),
                     ("BLACKLIST", False),
                     ("030 123456", False),
                     ("", False),
                     ("9" * 50, False)):
    _ja, _grund = opera.leitweg_pruefen(_wert)
    pruefe(_ja is _gilt,
           f"Leitweg-Pruefung: '{_wert[:22]}' -> {'gilt' if _ja else _grund}")

# Und der Spaltenname geht in den Abfragetext, nicht als Bindvariable. Was
# nicht auf der Liste steht, darf gar nicht erst zu einer Abfrage werden.
_echt_abf = opera.db.abfrage
_gestellte_sql = []
opera.db.abfrage = lambda sql, parameter=None: (_gestellte_sql.append(sql), [{"wert": "X"}])[1]
try:
    pruefe(opera.udf_feld(4711, "UDFC05") == "X", "ein erlaubtes Feld wird gelesen")
    pruefe("n.UDFC05" in _gestellte_sql[0], "und steht im Abfragetext")
    for _boese in ("UDFC41", "PASSWORT", "UDFC05; DROP TABLE name--", "1=1"):
        _gestellte_sql.clear()
        pruefe(opera.udf_feld(4711, _boese) == "" and not _gestellte_sql,
               f"'{_boese}' fuehrt zu gar keiner Abfrage")
finally:
    opera.db.abfrage = _echt_abf

# Geprueft wird opera.kaeuferreferenz() selbst. Vorher baute dieser Block die
# Kaskade nach und prueft dann seinen eigenen Nachbau — er waere gruen
# geblieben, egal was in opera.py steht.
for ersatz, erwartet in (("rechnungsnummer", "1400003"),
                         ("debitorennummer", "Debitor 4711"),
                         ("kundenname", "Beispiel GmbH"),
                         ("unbekannter_wert", "1400003"),
                         ("", "1400003")):
    # debitorennummer ist ACCOUNT_NO (die Nummer der Buchhaltung). Der Test
    # gab hier frueher account_code vor — und schrieb damit genau den Fehler
    # fest, dass der interne Tabellenschluessel als Debitorennummer hinausging.
    kopf = opera.kaeuferreferenz(
        {"buyerreference": None, "account_code": 99, "debitorennummer": "4711",
         "customername": "Beispiel GmbH"},
        {"buyerreference_ersatz": ersatz}, 1400003)
    pruefe(kopf["buyerreference"] == erwartet,
           f"Ersatzwert '{ersatz}' ergibt {erwartet} (ist {kopf['buyerreference']})")
    pruefe(kopf["buyerreference_quelle"].startswith("Ersatzwert"),
           f"Ersatzwert '{ersatz}' ist als solcher gekennzeichnet")
# Fehlt die Grundlage fuer den gewuenschten Ersatzwert, faellt er auf die
# Rechnungsnummer zurueck statt leer zu bleiben — BT-10 ist Pflicht.
for ersatz, fehlt in (("debitorennummer", "debitorennummer"), ("kundenname", "customername")):
    kopf = opera.kaeuferreferenz(
        {"buyerreference": None, "account_code": 99, "debitorennummer": "4711",
         "customername": "Beispiel GmbH", fehlt: None}, {"buyerreference_ersatz": ersatz}, 1400003)
    pruefe(kopf["buyerreference"] == "1400003",
           f"'{ersatz}' ohne {fehlt} faellt auf die Rechnungsnummer zurueck")
# Und die Herkunft echter Werte wird richtig benannt — daran haengt, ob die
# Oberflaeche einen Ersatzwert als solchen ausweist.
for kopf, erwartet in (
        ({"buyerreference": "991-33333TEST-33", "leitweg_id_vorhanden": "991-33333TEST-33"}, "Leitweg-ID"),
        ({"buyerreference": "Kostenstelle 4711", "kartei_referenz": "Kostenstelle 4711"},
         "Feld UDFC05 der Firmenkartei (Käuferreferenz, kein Aufbau einer Leitweg-ID)"),
        ({"buyerreference": "BST-4711", "kundenreferenz": "BST-4711"},
         "Custom Ref. der Reservierung"),
        ({"buyerreference": "PO-2026-88", "buyer_reference1": "PO-2026-88"},
         "Bestellnr. aus der Reservierung"),
        ({"buyerreference": "0815ABC", "reservierungsnummer": "0815ABC"},
         "Ersatzwert: Reservierungsnummer"),
        ({"buyerreference": "irgendwas"}, "am Profil hinterlegte Referenz")):
    pruefe(opera.kaeuferreferenz(kopf, {"udf_leitweg": "udfc05"}, 1400003)
           ["buyerreference_quelle"] == erwartet,
           f"Herkunft wird als '{erwartet}' benannt")

# 1.5.8: NAME2/NAME3 auch auf Detailseite und Zahlungsanforderung.
pruefe(opera.namenszeilen(" Beispiel  GmbH ", "& Co. KG", "beispiel gmbh") == ("Beispiel GmbH & Co. KG", ["& Co. KG"]),
       "NAME2/NAME3: angehaengt, Wiederholung weggelassen, Leerzeichen bereinigt")
pruefe(opera.namenszeilen("", "Einkauf", None) == ("", []), "NAME2/NAME3: ohne Namen nichts anhaengen")
_echt_abf158 = opera.db.abfrage
try:
    opera.db.abfrage = lambda sql, parameter=None: [{"name": "Beispiel GmbH", "company": "Beispiel GmbH",
                                                     "name2": "& Co. KG", "name3": None}]
    _p158 = opera.profil(cfg, 1)
    pruefe(_p158["company"] == "Beispiel GmbH & Co. KG" and _p158["name"] == "Beispiel GmbH & Co. KG",
           f"Detailseite, Profil: Firmenname mit NAME2 ({_p158})")
    opera.db.abfrage = lambda sql, parameter=None: [{"firma_profil": "Beispiel GmbH", "firma_name2": "Werk Nord",
                                                     "reisebuero": "Reisen AG", "reisebuero_name3": "Filiale 3"}]
    _b158 = opera.buchungsfirma(1)
    pruefe(_b158["firma_profil"] == "Beispiel GmbH Werk Nord" and _b158["reisebuero"] == "Reisen AG Filiale 3",
           f"Detailseite, Buchung: Firma und Reisebuero mit NAME2/NAME3 ({_b158})")
    import app.zahlungsanforderung as _za158
    opera.db.abfrage = lambda sql, parameter=None: (
        [{"name": "Beispiel GmbH", "name2": "& Co. KG", "name3": "Buchhaltung"}]
        if "profil_anschrift" in sql or "address1" in sql else [])
    _k158 = _za158.kunde(cfg, 1)
    pruefe(_k158["name"] == "Beispiel GmbH & Co. KG Buchhaltung",
           f"Zahlungsanforderung: Kundenname mit NAME2/NAME3 ({_k158['name']})")
    opera.db.abfrage = lambda sql, parameter=None: [{"name": "Muster, Erika", "name2": None, "name3": None}]
    pruefe(_za158.kunde(cfg, 1)["name"] == "Muster, Erika", "Zahlungsanforderung: Person bleibt, wie sie ist")
finally:
    opera.db.abfrage = _echt_abf158
for _sqlname in ("invoice_profile.sql", "profil_anschrift.sql", "invoice_buchungsfirma.sql"):
    _txt158 = (pathlib.Path(__file__).resolve().parent.parent / "sql" / "opera" / _sqlname).read_text(encoding="utf-8").lower()
    pruefe("name2" in _txt158 and "name3" in _txt158 and "is not null then n.name2" in _txt158.replace("c.name2", "n.name2"),
           f"{_sqlname}: NAME2/NAME3 nur bei Firmen")

# 1.5.4: Alternate Name (NAME_E.XCOMPANY_NAME/XLAST_NAME/XFIRST_NAME) statt
# des Namens ohne Umlaute — aber nur, wenn der Beleg DIESES Profil nennt.
_ak = opera.alternativname_kopf({"customername": "MUELLER GMBH", "customerregistrationname": "MUELLER GMBH",
                                 "kunde_company": "Mueller GmbH", "kunde_xcompany": " Müller  GmbH "})
pruefe(_ak["customername"] == "Müller GmbH" and _ak["customerregistrationname"] == "Müller GmbH"
       and _ak["kunde_company"] == "Müller GmbH",
       f"Firma: XCOMPANY_NAME gilt fuer BT-44 und BT-45 ({_ak['customername']})")
_ak = opera.alternativname_kopf({"customername": "Bundesamt fuer Beispiele", "kunde_company": "Mueller GmbH",
                                 "kunde_xcompany": "Müller GmbH"})
pruefe(_ak["customername"] == "Bundesamt fuer Beispiele",
       "Firma: eine ANDERE Firma auf dem Beleg bekommt den Alternate Name nicht")
_ak = opera.empfaengername(opera.alternativname_kopf({
    "customername": "Mueller GmbH Werk Nord", "customerregistrationname": "Mueller GmbH Werk Nord",
    "kunde_company": "Mueller GmbH", "kunde_xcompany": "Müller GmbH", "kunde_name2": "Einkauf"}))
pruefe(_ak["customername"] == "Mueller GmbH Werk Nord Einkauf",
       f"Firma: ohne Ersetzung wird NAME2 weiter angehaengt ({_ak['customername']})")
_ak = opera.empfaengername(opera.alternativname_kopf({
    "customername": "Müller GmbH & Co. Holding KG", "customerregistrationname": "Müller GmbH & Co. Holding KG",
    "kunde_company": "Mueller GmbH", "kunde_xcompany": "Müller GmbH", "kunde_name2": "Abteilung Einkauf"}))
pruefe(_ak["customername"] == "Müller GmbH & Co. Holding KG",
       f"Firma: eine andere Firma, die mit dem Namen beginnt, bekommt kein NAME2 ({_ak['customername']})")
_ak = opera.empfaengername(opera.alternativname_kopf({
    "customername": "Müller GmbH", "customerregistrationname": "Müller GmbH",
    "kunde_company": "Mueller GmbH", "kunde_xcompany": "Müller GmbH", "kunde_name2": "Einkauf"}))
pruefe(_ak["customername"] == "Müller GmbH Einkauf",
       f"Firma: Beleg schon mit Umlauten, NAME2 wird angehaengt ({_ak['customername']})")
_ak = opera.alternativname_kopf({"customername": "Mueller GmbH", "kunde_company": "Mueller GmbH",
                                 "kunde_xcompany": ""})
pruefe(_ak["customername"] == "Mueller GmbH", "Firma: ohne XCOMPANY_NAME bleibt der Name")
for _beleg, _soll in (("Mueller, Juergen", "Müller, Jürgen"), ("Juergen Mueller", "Jürgen Müller"),
                      ("MUELLER", "Müller"), ("Schmidt, Anna", "Schmidt, Anna")):
    _ak = opera.alternativname_kopf({"customername": _beleg, "kunde_last": "Mueller", "kunde_first": "Juergen",
                                     "kunde_xlast": "Müller", "kunde_xfirst": "Jürgen"})
    pruefe(_ak["customername"] == _soll, f"Person: '{_beleg}' -> '{_ak['customername']}'")
_ak = opera.alternativname_kopf({"customername": "Mueller, Anna", "kunde_last": "Mueller", "kunde_first": "Anna",
                                 "kunde_xlast": "Müller", "kunde_xfirst": None})
pruefe(_ak["customername"] == "Müller, Anna", "Person: nur XLAST_NAME gefuellt, der Vorname bleibt")
_zl = opera.alternativname_zeilen(None, [
    {"company_name": "MUELLER GMBH", "payee_name": "Mueller GmbH", "profil_company": "Mueller GmbH",
     "profil_xcompany": "Müller GmbH"},
    {"company_name": "Andere AG", "kunde": "Andere AG", "profil_company": "Mueller GmbH",
     "profil_xcompany": "Müller GmbH"}])
pruefe(_zl[0]["company_name"] == "Müller GmbH" and _zl[0]["payee_name"] == "Müller GmbH"
       and _zl[1]["company_name"] == "Andere AG" and _zl[1]["kunde"] == "Andere AG",
       "Liste/Suche: Alternate Name nur fuer den Namen dieses Profils")
for _datei in ("profil_name.sql", "profil_suche.sql", "profil_anschrift.sql", "invoice_profile.sql"):
    _t = (BASE / "sql" / "opera" / _datei).read_text(encoding="utf-8")
    pruefe("NVL(n.xcompany_name, n.company)" in _t and 'NVL(n.xlast_name, n."LAST")' in _t,
           f"{_datei}: Alternate Name vor dem Namen")
# Schalter property.alternativname: aus -> wieder die normalen Felder
_cfg_alt = json.loads(json.dumps(cfg))
_cfg_alt["property"]["alternativname"] = False
for _datei in ("profil_name.sql", "invoice_profile.sql", "invoice_header.sql", "invoice_lines.sql"):
    _aus = opera._sql(_datei, _cfg_alt)
    pruefe("NVL(n.x" not in _aus and "NVL(g.x" not in _aus,
           f"{_datei}: mit ausgeschaltetem Schalter keine X-Felder")
pruefe('n."LAST"' in opera._sql("profil_name.sql", _cfg_alt)
       and "n.company" in opera._sql("profil_name.sql", _cfg_alt),
       "ausgeschaltet: die normalen Felder stehen wieder da")
_zl_aus = opera.alternativname_zeilen(_cfg_alt, [{"company_name": "Mueller GmbH",
    "profil_company": "Mueller GmbH", "profil_xcompany": "Müller GmbH"}])
pruefe(_zl_aus[0]["company_name"] == "Mueller GmbH", "ausgeschaltet: Liste ohne Alternate Name")
pruefe(opera.alternativname_an({"property": {}}) is True, "ohne Eintrag gilt der Schalter als an")
for _datei in ("invoice_header.sql", "invoice_lines.sql"):
    _t = (BASE / "sql" / "opera" / _datei).read_text(encoding="utf-8")
    pruefe('NVL(g.xlast_name, g."LAST")' in _t and 'NVL(g.xfirst_name, g."FIRST")' in _t,
           f"{_datei}: Gastname mit Alternate Name")

# 1.5.4: Das Feld der Firmenkartei geht ungeprueft als BT-10 hinaus, ob
# Leitweg-ID oder gewoehnliche Referenz — geprueft am echten Weg in rechnung().
_echt_abf2, _echt_udf2 = opera.db.abfrage, opera.udf_feld
# --- 1.10.1: Steuersatz der Position aus dem Betrag (Beleg 126474) ---------
# Ein Haus, in dem an KEINER Buchung ein Satz erkennbar war: Logis 1,00 brutto,
# 0,93 netto, im Kopf 7 %. Vorher 0 % an der Position, die Gegenprobe hielt
# jede Rechnung an.
_z1 = [{"lineextensionamountnet": 0.93, "lineextensionamount": 1.00,
        "classifiedtaxcategorypercent": None, "classifiedtaxcategoryid": "Z"}]
_k7 = [{"taxcategorypercent": 7, "taxableamount": 0.93, "taxamount": 0.07}]
pruefe(opera.saetze_aus_betrag(_z1, _k7) == 1 and _z1[0]["classifiedtaxcategorypercent"] == 7
       and _z1[0]["classifiedtaxcategoryid"] == "S",
       "fehlt der Satz an der Buchung, kommt er aus dem Betrag, wenn er zum Kopf passt")
_k2 = [{"taxcategorypercent": 7, "taxableamount": 1, "taxamount": 0.07},
       {"taxcategorypercent": 19, "taxableamount": 1, "taxamount": 0.19}]
_z2 = [{"lineextensionamountnet": 0.09, "lineextensionamount": 0.10,
        "classifiedtaxcategorypercent": None}]
pruefe(opera.saetze_aus_betrag(_z2, _k2) == 1 and _z2[0]["classifiedtaxcategorypercent"] == 7,
       "auch 0,10/0,09 ist eindeutig 7 % (19 % gaebe 0,08)")
_z2b = [{"lineextensionamountnet": 100.0, "lineextensionamount": 105.0,
         "classifiedtaxcategorypercent": None}]
_k2b = [{"taxcategorypercent": 7, "taxableamount": 10, "taxamount": 0.70},
        {"taxcategorypercent": 5, "taxableamount": 100, "taxamount": 5.0}]
pruefe(opera.saetze_aus_betrag(_z2b, _k2b) == 0 and _z2b[0]["classifiedtaxcategorypercent"] is None,
       "ein prozentualer Kopftopf, der keine Umsatzsteuer ist (5 % Abgabe), ist kein Kandidat")
_z2c = [{"lineextensionamountnet": 0.10, "lineextensionamount": 0.10,
         "classifiedtaxcategorypercent": None}]
pruefe(opera.saetze_aus_betrag(_z2c, _k2) == 0,
       "netto gleich brutto bekommt nie einen Satz ueber 0 (steuerfreier Kleinstposten)")
_z2d = [{"lineextensionamountnet": 934.20, "lineextensionamount": 1000.00,
         "classifiedtaxcategorypercent": None}]
pruefe(opera.saetze_aus_betrag(_z2d, _k2) == 0,
       "eine Position mit Mischsatz (19-%-Anteil) wird nicht als 7 % eingeordnet")
_z2e = [{"lineextensionamountnet": 0.30, "lineextensionamount": 0.30,
         "classifiedtaxcategorypercent": None}]
pruefe(opera.saetze_aus_betrag(_z2e, [{"taxcategorypercent": 2.5, "taxableamount": 0,
                                        "taxamount": 3.0}]) == 0,
       "ein Kopftopf mit festem Betrag (Rate kein Prozentsatz) ist kein Kandidat")
# Umbuchen statt neu bilden: ungerundet, 0-%-Positionen bleiben eine Gruppe
_zu = [{"lineextensionamountnet": 10.004, "lineextensionamount": 10.704,
        "classifiedtaxcategorypercent": None, "classifiedtaxcategoryid": "Z"} for _ in range(3)]
_zu.append({"lineextensionamountnet": 5.0, "lineextensionamount": 5.0,
            "classifiedtaxcategorypercent": 0, "classifiedtaxcategoryid": "Z"})
opera.saetze_aus_betrag(_zu, [{"taxcategorypercent": 7, "taxableamount": 30.01, "taxamount": 2.10}])
_su = opera.steuer_umbuchen([{"taxcategorypercent": 0, "taxcategoryid": "Z", "taxschemeid": "VAT",
                              "taxableamount": 35.012, "taxamount": 2.1, "positionen": 4}], _zu)
_su = {(opera._zahl(e["taxcategorypercent"]), e["taxcategoryid"]):
       (round(opera._zahl(e["taxableamount"]), 4), round(opera._zahl(e["taxamount"]), 4), e["positionen"])
       for e in _su}
pruefe(_su == {(0.0, "Z"): (5.0, 0.0, 1), (7.0, "S"): (30.012, 2.1, 3)},
       f"Umbuchung ungerundet, die echte 0-%-Position bleibt in einer Gruppe ({_su})")
_z3 = [{"lineextensionamountnet": 100.0, "lineextensionamount": 119.0,
        "classifiedtaxcategorypercent": None}]
pruefe(opera.saetze_aus_betrag(_z3, _k7) == 0, "passt kein Satz des Kopfs, bleibt die Position offen")
_z4 = [{"lineextensionamountnet": 100.0, "lineextensionamount": 100.0,
        "classifiedtaxcategorypercent": 0, "classifiedtaxcategoryid": "Z"}]
pruefe(opera.saetze_aus_betrag(_z4, _k7) == 0 and _z4[0]["classifiedtaxcategorypercent"] == 0,
       "ein erkannter Satz (auch 0 %) wird nie ueberschrieben")
_z5 = [{"lineextensionamountnet": 840.34, "lineextensionamount": 1000.0,
        "classifiedtaxcategorypercent": None}]
pruefe(opera.saetze_aus_betrag(_z5, _k2) == 1 and _z5[0]["classifiedtaxcategorypercent"] == 19.0,
       "bei grossen Betraegen trennt der Betrag die Saetze sicher")

_echt_abf_126 = opera.db.abfrage
def _abfrage_126474(sql, parameter=None):
    if "AS buyerreference" in sql:
        return [{"id": 126474, "issuedate": "2026-12-21", "invoicetypecode": "380",
                 "documentcurrencycode": "EUR", "buyerreference": "Test 1234",
                 "customer_name_id": 4711, "customername": "Beispiel GmbH",
                 "invoicenet": 0.93, "invoicegross": 1.0, "invoicetaxtotal": 0.07,
                 "prepaidamount": 0, "payableamount": 1.0, "beleg_status": "OK",
                 "startdate": "2026-12-20", "enddate": "2026-12-22"}]
    if "AS classifiedtaxcategorypercent" in sql:
        return [{"trx_no": 1, "invoicedquantity": 1, "lineextensionamountnet": 0.93,
                 "lineextensionamount": 1.0, "priceamount": 0.93, "itemname": "Logis",
                 "itemcode": "1000", "classifiedtaxcategorypercent": None,
                 "classifiedtaxcategoryid": "Z", "taxschemeid": "VAT", "bruttopreis": 1.0,
                 "leistungsdatum": "2026-12-21"}]
    if "AS positionen" in sql:
        return [{"taxcategorypercent": 0, "taxcategoryid": "Z", "taxschemeid": "VAT",
                 "taxableamount": 0.93, "taxamount": 0.07, "positionen": 1}]
    if "UNPIVOT" in sql:
        return [{"bucket": 1, "taxableamount": 0.93, "taxamount": 0.07, "taxcategorypercent": 7,
                 "taxcategoryid": "S", "satz_fehlt": "N", "taxschemeid": "VAT"}]
    if "AS spay_cl" in sql:
        return [{"invoicenet": 0.93, "invoicegross": 1.0, "invoicetaxtotal": 0.07,
                 "prepaidamount": 0, "payableamount": 1.0}]
    return []
opera.db.abfrage = _abfrage_126474
try:
    _r126 = opera.rechnung(cfg, 126474)
    _s126 = [(b.get("taxcategorypercent"), b.get("taxcategoryid")) for b in _r126.get("tax_breakdown") or []]
    pruefe(_s126 == [(7.0, "S")], f"Beleg 126474: Steueraufteilung 7 % aus den Positionen ({_s126})")
    _f126 = [f for f in xml_build.pruefsummen(_r126)
             if "Steuer" in f or "weicht" in f or "BR-CO-16" in f]
    pruefe(not _f126, f"Beleg 126474: keine Abweichung zum Kopf mehr ({_f126})")
    # Kann die Gegenprobe nicht laufen (Anzahlung), wird nicht versendet.
    _r126b = dict(_r126, deposits=[{"billingreferenceid": 1}])
    pruefe(any("aus dem Betrag ermittelt" in f for f in xml_build.pruefsummen(_r126b)),
           "ohne Gegenprobe gegen den Kopf haelt ein Satz aus dem Betrag die Rechnung an")
    _r126c = dict(_r126, deposits=[{"billingreferenceid": 1}],
                  lines=[dict(z, satz_aus_betrag=False) for z in _r126["lines"]])
    pruefe(not any("aus dem Betrag ermittelt" in f for f in xml_build.pruefsummen(_r126c)),
           "ohne abgeleiteten Satz kein solcher Befund")
    # Mit Anzahlung UND Abzuegen laeuft die Gegenprobe je Satz -> kein Anhalten
    _r126d = dict(_r126, deposits=[{"billingreferenceid": 1}],
                  anzahlung_abzuege=[{"netto": -0.5, "steuer": -0.04}],
                  tax_kopf=list(_r126["tax_kopf"]) + [{"taxableamount": 0.5, "taxamount": 0.04,
                                                       "taxcategorypercent": None, "satz_fehlt": "J"}])
    pruefe(not any("aus dem Betrag ermittelt" in f for f in xml_build.pruefsummen(_r126d)),
           "mit Anzahlung bestaetigt die Gegenprobe je Satz den abgeleiteten Satz")
    _z0 = [{"lineextensionamountnet": 0.018692, "lineextensionamount": 0.02,
            "classifiedtaxcategorypercent": None},
           {"lineextensionamountnet": 2.5, "lineextensionamount": 2.5,
            "classifiedtaxcategorypercent": None}]
    pruefe(opera.saetze_aus_betrag(_z0, [{"taxcategorypercent": 7, "taxableamount": 10, "taxamount": 0.7},
                                         {"taxcategorypercent": 0, "taxableamount": 5, "taxamount": 0}]) == 0
           and not any(z.get("satz_aus_betrag") for z in _z0),
           "0 % wird nie aus dem Betrag abgeleitet, Kleinstbetraege bleiben offen")
except Exception as _e126:
    pruefe(False, f"Beleg 126474 nachgestellt: {_e126!r}")
finally:
    opera.db.abfrage = _echt_abf_126


def _rechnung_mit_udf(wert, reservierung=None):
    # reservierung: "Bestellnr." (FOLIO_TEXT1). Seit 1.7.1 geht sie der Kartei vor;
    # die Abfrage liefert sie dann schon als buyerreference.
    def _abfrage(sql, parameter=None):
        if "AS buyerreference" in sql:
            return [{"buyerreference": reservierung or "PO-RES-1", "buyer_reference1": reservierung,
                     "externe_referenz": None if reservierung else "PO-RES-1",
                     "customer_name_id": 4711, "customername": "Beispiel GmbH"}]
        return []
    opera.db.abfrage = _abfrage
    opera.udf_feld = lambda name_id, feld: wert
    _c = json.loads(json.dumps(cfg))
    _c["property"]["udf_leitweg"] = "UDFC05"
    try:
        return opera.rechnung(_c, 1400003)
    except Exception as e:
        return {"_fehler": repr(e)}
try:
    for _wert, _leitweg in (("991-33333TEST-33", True), ("Kostenstelle 4711", False),
                            ("BLACKLIST", False)):
        _r = _rechnung_mit_udf(_wert)
        _h = _r.get("header") or _r.get("kopf") or _r
        pruefe(_h.get("buyerreference") == _wert,
               f"Kartei-Feld '{_wert}' wird BT-10 ({_h.get('buyerreference') or _r.get('_fehler')})")
        pruefe(bool(_h.get("leitweg_id_vorhanden")) is _leitweg,
               f"Kartei-Feld '{_wert}' als {'Leitweg-ID' if _leitweg else 'Kaeuferreferenz'} erkannt")
        pruefe(not _h.get("leitweg_udf_fehler"), f"Kartei-Feld '{_wert}' ohne Sperrvermerk")
    _h = _rechnung_mit_udf("991-33333TEST-3")
    _h = _h.get("header") or _h
    pruefe(_h.get("buyerreference") == "991-33333TEST-3" and _h.get("leitweg_verdacht"),
           "eine vertippte Leitweg-ID geht hinaus, aber mit Hinweis")
    # 1.7.1: Die Bestellnr. der Reservierung geht vor — vor jeder Kartei-Referenz,
    # auch vor einer Leitweg-ID (Entscheidung des Hauses: "genau wie E-Mail").
    for _wert, _leitweg in (("991-33333TEST-33", True), ("Kostenstelle 4711", False)):
        _h = _rechnung_mit_udf(_wert, reservierung="BEST-4711")
        _h = _h.get("header") or _h
        pruefe(_h.get("buyerreference") == "BEST-4711"
               and _h.get("buyerreference_quelle") == "Bestellnr. aus der Reservierung",
               f"Reservierung vor Kartei '{_wert}': BT-10 = Bestellnr. ({_h.get('buyerreference')})")
        pruefe(bool(_h.get("leitweg_verdraengt")) is _leitweg
               and (not _leitweg or "991-33333TEST-33" in _h["leitweg_verdraengt"]),
               f"Kartei '{_wert}': Hinweis auf verdraengte Leitweg-ID nur bei einer Leitweg-ID")
        _vs = [v["wert"] for v in ablauf.buyerreference_vorschlaege(_h)]
        pruefe(_vs[:2] == ["BEST-4711", _wert],
               f"Auswahl auf der Detailseite: Reservierung zuerst, Kartei-Wert bleibt waehlbar ({_vs})")
        _vf = [f for f in xml_build.pruefsummen({"header": _h, "lines": []}) if f.startswith("BT-10:")]
        pruefe(bool(_vf) is _leitweg,
               f"Kartei '{_wert}': verdraengte Leitweg-ID haelt die Rechnung an (keine Automatik)")
    # Nur eine ECHTE Leitweg-ID (Aufbau + Pruefziffer MOD 97-10) haelt an.
    for _lw_t, _echt in (("991-33333TEST-33", True), ("04011000-1234512345-06", True),
                         ("991-33333TEST-34", False), ("4711-01", False), ("2026-12", False)):
        pruefe(opera.leitweg_echt(_lw_t) is _echt, f"Leitweg-ID {_lw_t!r}: Pruefziffer {'stimmt' if _echt else 'stimmt nicht'}")
    _h = _rechnung_mit_udf("4711-01", reservierung="PO-123")
    _h = _h.get("header") or _h
    pruefe(_h.get("buyerreference") == "PO-123" and not _h.get("leitweg_verdraengt")
           and _h.get("leitweg_verdacht_bestellnr")
           and not any(f.startswith("BT-10:") for f in xml_build.pruefsummen({"header": _h, "lines": []})),
           "Kostenstelle '4711-01' (Aufbau wie Leitweg-ID, Pruefziffer falsch) neben Bestellnr.: nur Hinweis")
    # Mitgliedschaft vom Leitweg-Typ (ausdruecklich Leitweg-ID): haelt auch vertippt an.
    for _mlw in ("991-33333TEST-34", "99133333TEST33"):
        _k = opera.kaeuferreferenz({"buyerreference": "PO-1", "buyer_reference1": "PO-1",
                                    "leitweg_id_vorhanden": _mlw}, {}, 1)
        pruefe(bool(_k.get("leitweg_verdraengt")),
               f"Mitgliedschaft Leitweg-Typ {_mlw!r} neben Bestellnr.: angehalten, auch wenn vertippt")
    # Leitweg-ID mit falscher Pruefziffer geht ohne Bestellnr. hinaus: Hinweis, Herkunft ehrlich.
    _k = opera.kaeuferreferenz({"buyerreference": "991-33333TEST-34", "leitweg_id_vorhanden": "991-33333TEST-34"}, {}, 1)
    pruefe(_k["buyerreference_quelle"] == "Leitweg-ID (bitte prüfen)" and "Prüfziffer" in (_k.get("leitweg_ungueltig") or ""),
           "Leitweg-ID mit falscher Pruefziffer als BT-10: Herkunft 'bitte prüfen' und Hinweis")
    _vs = ablauf.buyerreference_vorschlaege({"leitweg_id_vorhanden": "4711-01"})
    _vs2 = ablauf.buyerreference_vorschlaege({"leitweg_id_vorhanden": "991-33333TEST-33"})
    pruefe(_vs and _vs[0]["quelle"] != "Leitweg-ID der Behörde" and _vs2[0]["quelle"] == "Leitweg-ID der Behörde",
           f"Auswahl: nur eine echte Leitweg-ID heisst 'Leitweg-ID der Behörde' ({_vs[0]['quelle']})")
    # Mitgliedschaft vom Leitweg-Typ, vertippt, selbst BT-10: angehalten.
    _k = opera.kaeuferreferenz({"buyerreference": "991-33333TEST-34", "leitweg_id_vorhanden": "991-33333TEST-34"}, {}, 1)
    pruefe(_k.get("leitweg_ungueltig") and any(f.startswith("BT-10:") for f in xml_build.pruefsummen({"header": _k, "lines": []})),
           "vertippte Leitweg-Mitgliedschaft als BT-10: angehalten")
    # Kartei-Feld, das nur so aussieht, selbst BT-10: keine Warnung, Herkunft Kartei.
    _k = opera.kaeuferreferenz({"buyerreference": "4711-01", "leitweg_id_vorhanden": "4711-01",
                                "leitweg_aus_kartei": True}, {"udf_leitweg": "udfc05"}, 1)
    pruefe(_k["buyerreference_quelle"].startswith("Feld UDFC05 der Firmenkartei") and not _k.get("leitweg_ungueltig")
           and not any(f.startswith("BT-10:") for f in xml_build.pruefsummen({"header": _k, "lines": []})),
           "Kostenstelle '4711-01' aus dem Kartei-Feld als BT-10: Kartei-Referenz, kein Anhalten")
    # Vertippte Mitgliedschaft verdraengt: angehalten, Text warnt vor dem Uebernehmen.
    _k = opera.kaeuferreferenz({"buyerreference": "PO-1", "buyer_reference1": "PO-1",
                                "leitweg_id_vorhanden": "991-33333TEST-34"}, {}, 1)
    pruefe("nicht einfach übernehmen" in (_k.get("leitweg_verdraengt") or ""),
           "verdraengte, vertippte Leitweg-Mitgliedschaft: Hinweis warnt vor dem Uebernehmen")
    # Bestellnr. gleich der vertippten Mitgliedschaft: trotzdem angehalten.
    _k = opera.kaeuferreferenz({"buyerreference": "991-33333TEST-34", "buyer_reference1": "991-33333TEST-34",
                                "leitweg_id_vorhanden": "991-33333TEST-34"}, {}, 1)
    pruefe(_k.get("leitweg_ungueltig"), "Bestellnr. = vertippte Leitweg-Mitgliedschaft: angehalten")
    # Nachgeholte Stufe mit Zeilenumbruch/Doppelleerraum: Herkunft stimmt, Leitweg-Pruefung greift.
    _k = opera.kaeuferreferenz({"buyerreference": "\n", "kundenreferenz": "ABC\nDEF"}, {}, 1)
    pruefe(_k["buyerreference"] == "ABC DEF" and _k["buyerreference_quelle"] == "Custom Ref. der Reservierung",
           f"nachgeholte Custom Ref. mit Zeilenumbruch: Herkunft richtig ({_k['buyerreference_quelle']})")
    _k = opera.kaeuferreferenz({"buyerreference": "\t", "leitweg_id_vorhanden": "991-33333  TEST-34"}, {}, 1)
    pruefe(_k.get("leitweg_ungueltig"), "nachgeholte Leitweg-Mitgliedschaft mit Doppelleerraum: Pruefung greift")
    _k = opera.kaeuferreferenz({"buyerreference": " 991-33333TEST-33 ", "leitweg_id_vorhanden": " 991-33333TEST-33 "}, {}, 1)
    pruefe(_k["buyerreference"] == "991-33333TEST-33" and _k["buyerreference_quelle"] == "Leitweg-ID",
           "Leitweg-Mitgliedschaft mit Leerraum am Rand: bereinigt in BT-10")
    _vs = ablauf.buyerreference_vorschlaege({"leitweg_id_vorhanden": "4711-01", "leitweg_aus_kartei": True})
    pruefe(_vs[0]["quelle"] == "Käuferreferenz aus dem Feld der Firmenkartei",
           "Auswahl: Kostenstelle aus dem Kartei-Feld heisst Käuferreferenz")
    _k = opera.kaeuferreferenz({"buyerreference": "991-33333test-33", "buyer_reference1": "991-33333test-33",
                                "leitweg_id_vorhanden": "991-33333TEST-33"}, {}, 1)
    pruefe(bool(_k.get("leitweg_verdraengt")),
           "Bestellnr. = Leitweg-ID nur in anderer Schreibweise: angehalten (Gleichbehandlung nicht belegt)")
    pruefe("Groß-/Kleinschreibung" in (_k.get("leitweg_verdraengt") or ""), "und der Hinweis nennt die Schreibweise als Grund")
    _k = opera.kaeuferreferenz({"buyerreference": "KST-1", "erechnung_referenz": "KST-1",
                                "leitweg_id_vorhanden": "991-33333TEST-33", "buyer_reference1": None}, {}, 1)
    pruefe(bool(_k.get("leitweg_verdraengt")), "vereinbarte Referenz verdraengt Leitweg-ID: angehalten")
    pruefe("Herkunft: vereinbarte Referenz" in (_k.get("leitweg_verdraengt") or "")
           and "Bestellnr." not in (_k.get("leitweg_verdraengt") or ""),
           "Hinweis nennt die tatsaechliche Herkunft, nicht pauschal die Bestellnr.")
    # Nur isascii trennt diesen Fall: Kelvin-Zeichen U+212A wird mit lower() zu "k".
    _kel_lw = None
    for _pz in range(100):
        if opera.leitweg_echt(f"04011000-K2345-{_pz:02d}"):
            _kel_lw = f"04011000-K2345-{_pz:02d}"
    _k = opera.kaeuferreferenz({"buyerreference": _kel_lw.replace("K", "\u212a"), "buyer_reference1": _kel_lw.replace("K", "\u212a"),
                                "leitweg_id_vorhanden": _kel_lw}, {}, 1)
    pruefe(bool(_k.get("leitweg_verdraengt")) and "Groß-/Kleinschreibung" not in _k["leitweg_verdraengt"],
           "Kelvin-Zeichen statt K: angehalten, aber nicht als reine Gross-/Kleinschreibung bezeichnet")
    _k = opera.kaeuferreferenz({"buyerreference": "\n", "kundenreferenz": "X" * 100}, {}, 1)
    pruefe(_k["buyerreference_quelle"] == "Custom Ref. der Reservierung",
           f"nachgeholte, gekuerzte Custom Ref.: Herkunft richtig ({_k['buyerreference_quelle']})")
    _vs = [v["wert"] for v in ablauf.buyerreference_vorschlaege({"buyer_reference1": "PO  1", "erechnung_referenz": "PO 1"})]
    pruefe(_vs == ["PO 1"], f"Auswahl: nur im Leerraum verschiedene Werte einmal ({_vs})")
    # Leerzeichen in der Bestellnr.: zaehlt als leer, die Kartei greift.
    _h = _rechnung_mit_udf("991-33333TEST-33", reservierung="   ")
    _h = _h.get("header") or _h
    pruefe(_h.get("buyerreference") == "991-33333TEST-33" and not _h.get("leitweg_verdraengt"),
           f"Bestellnr. nur aus Leerzeichen: Leitweg-ID der Kartei bleibt BT-10 ({_h.get('buyerreference')!r})")
    _k = opera.kaeuferreferenz({"buyerreference": "  ", "reservierungsnummer": "3000001"},
                               {"buyerreference_vorlage": "", "buyerreference_ersatz": "reservierungsnummer"}, 1)
    pruefe(_k["buyerreference"] == "3000001" and _k["buyerreference_quelle"].startswith("Ersatzwert"),
           f"BT-10 nur aus Leerzeichen gilt als leer: Ersatzwert ({_k['buyerreference']!r})")
    _ksql_t = (BASE / "sql" / "opera" / "invoice_header.sql").read_text(encoding="utf-8")
    pruefe(all(f"TRIM(resv.{x})" in _ksql_t for x in ("folio_text1", "external_reference", "custom_reference")),
           "Abfrage: Reservierungsfelder der BT-10-Kette mit TRIM (Leerzeichen = NULL)")
    # Vertippte Leitweg-ID an der Kartei UND Bestellnr.: Hinweis sagt, dass ohnehin die Bestellnr. geht.
    _h = _rechnung_mit_udf("991-33333TEST-3", reservierung="BEST-4711")
    _h = _h.get("header") or _h
    pruefe(_h.get("buyerreference") == "BEST-4711" and "ohnehin die Bestellnr." in (_h.get("leitweg_verdacht_bestellnr") or "")
           and not any(f.startswith("BT-10:") for f in xml_build.pruefsummen({"header": _h, "lines": []})),
           "vertippte Leitweg-ID neben Bestellnr.: Hinweis, aber kein Anhalten (Kostenstellen sehen genauso aus)")
    _h = _rechnung_mit_udf("4711-EINKAUF", reservierung="PO-123")
    _h = _h.get("header") or _h
    pruefe(_h.get("buyerreference") == "PO-123"
           and not any(f.startswith("BT-10:") for f in xml_build.pruefsummen({"header": _h, "lines": []})),
           "Kostenstelle '4711-EINKAUF' an der Kartei neben Bestellnr.: kein Anhalten")
    _h = _rechnung_mit_udf("991-33333TEST-3", reservierung="991-33333TEST-3")
    _h = _h.get("header") or _h
    pruefe(not _h.get("leitweg_verdacht_bestellnr") and not _h.get("leitweg_verdraengt"),
           "Bestellnr. gleich dem Kartei-Wert: kein Verdraengungs-Hinweis")
    # Bestellnr. nur aus Zeilenumbruch/Tab/NBSP (Oracles TRIM laesst das stehen):
    # die folgenden Stufen greifen, die Leitweg-ID geht nicht verloren.
    for _ws in ("\r\n", "\t", "\xa0"):
        _k = opera.kaeuferreferenz({"buyerreference": _ws, "buyer_reference1": _ws,
                                    "leitweg_id_vorhanden": "991-33333TEST-33", "reservierungsnummer": "3000001"},
                                   {"buyerreference_vorlage": "", "buyerreference_ersatz": "reservierungsnummer"}, 1)
        pruefe(_k["buyerreference"] == "991-33333TEST-33" and _k["buyerreference_quelle"] == "Leitweg-ID",
               f"Bestellnr. nur {_ws!r}: Leitweg-ID der Mitgliedschaft bleibt BT-10 ({_k['buyerreference']!r})")
    _k = opera.kaeuferreferenz({"buyerreference": "\n", "erechnung_referenz": "KST-900", "kundenreferenz": "X1"},
                               {}, 1)
    _k2 = opera.kaeuferreferenz({"buyerreference": "\n", "leitweg_id_vorhanden": " ", "erechnung_referenz": "KST-901",
                                 "kundenreferenz": "KST-901"}, {}, 1)
    pruefe(_k2["buyerreference"] == "KST-901" and _k2["buyerreference_quelle"].startswith("vereinbarte Referenz"),
           f"Leitweg-Mitgliedschaft nur Leerraum: Herkunft ehrlich, vereinbarte Referenz vor Custom Ref. ({_k2['buyerreference_quelle']})")
    _k3 = opera.kaeuferreferenz({"buyerreference": "\t", "kundenreferenz": "ABC\nDEF" + "x" * 100}, {}, 1)
    pruefe("\n" not in _k3["buyerreference"] and len(_k3["buyerreference"]) <= 80 and _k3.get("buyerreference_gekuerzt"),
           "nachgeholte Stufe wird wie die anderen gekuerzt und bereinigt")
    pruefe(_k["buyerreference"] == "KST-900" and _k["buyerreference_quelle"].startswith("vereinbarte Referenz"),
           f"Bestellnr. nur Zeilenumbruch: vereinbarte Referenz greift vor Custom Ref. ({_k['buyerreference']!r})")
    # Vereinbarte Referenz (E-Rechnungs-Mitgliedschaft) bleibt waehlbar.
    _vs = [v["wert"] for v in ablauf.buyerreference_vorschlaege(
        {"buyer_reference1": "BEST-1", "erechnung_referenz": "KST-900"})]
    pruefe(_vs == ["BEST-1", "KST-900"], f"vereinbarte Referenz bleibt in der Auswahl ({_vs})")
    # BT-113 aus den Zahlungsbuchungen (1.5.5)
    def _abfrage113(sql, parameter=None):
        if "AS buyerreference" in sql:
            return [{"buyerreference": "PO-1", "buyer_reference1": "PO-1", "customer_name_id": 4711,
                     "customername": "Beispiel GmbH", "prepaidamount": 100.0}]
        if "invoice_totals.sql" in sql.splitlines()[0]:
            return [{"invoicenet": 150.0, "invoicegross": 150.0}]
        if "guest_account_credit" in sql.lower():
            return [{"datum": "2026-12-03", "code": "9005", "zahlart": "Visa", "betrag": 100.0},
                    {"datum": "2026-12-03", "code": "9024", "zahlart": "PayPal", "betrag": 50.0}]
        return []
    opera.db.abfrage = _abfrage113
    opera.udf_feld = lambda name_id, feld: ""
    _r113 = opera.rechnung(json.loads(json.dumps(cfg)), 1400003)
    pruefe(_r113["header"]["prepaidamount"] == 150.0 and _r113["header"].get("prepaidamount_opera") == 100.0
           and "150.00" in (_r113["header"].get("prepaid_abweichung") or ""),
           f"BT-113 aus den Zahlungsbuchungen, Bar/Karte als Gegenprobe ({_r113['header'].get('prepaidamount')})")
    def _abfrage113b(sql, parameter=None):
        if "guest_account_credit" in sql.lower():
            raise RuntimeError("ORA-00942")
        return _abfrage113(sql, parameter)
    opera.db.abfrage = _abfrage113b
    _r113 = opera.rechnung(json.loads(json.dumps(cfg)), 1400003)
    pruefe(not opera._ZAHLUNG_OHNE["parameter"],
           "fehlt eine ANDERE Tabelle, bleiben die OPERA-Parameter an")
    pruefe(_r113["header"]["prepaidamount"] == 100.0 and not _r113["header"].get("prepaid_abweichung"),
           "BT-113: Zahlungen nicht lesbar -> wie bisher Bar + Karte")
    # Unplausibel: Zahlungen + City Ledger mehr als der Rechnungsbetrag
    def _abfrage113c(sql, parameter=None):
        if "AS buyerreference" in sql:
            return [{"buyerreference": "PO-1", "buyer_reference1": "PO-1", "customer_name_id": 4711,
                     "customername": "Beispiel GmbH", "prepaidamount": 0.0, "city_ledger_betrag": 150.0}]
        if "invoice_totals.sql" in sql.splitlines()[0]:
            return [{"invoicenet": 150.0, "invoicegross": 150.0}]
        if "guest_account_credit" in sql.lower():
            return [{"datum": "2026-12-03", "code": "9002", "zahlart": "City Ledger", "betrag": 150.0}]
        return []
    opera.db.abfrage = _abfrage113c
    _r113 = opera.rechnung(json.loads(json.dumps(cfg)), 1400003)
    pruefe(_r113["header"]["prepaidamount"] == 0.0 and _r113["header"].get("zahlungen_unplausibel")
           and xml_build.zahlungstext(_r113, {"prepaidamount": 0, "payableamount": 0}) == "",
           f"BT-113: City Ledger als Zahlung gezaehlt -> unplausibel, Bar/Karte, kein Text "
           f"({_r113['header'].get('prepaidamount')}, {_r113['header'].get('prepaid_abweichung')})")
    # 1.5.6: Die Abfrage liefert alle Zahlzeilen mit ZAEHLT; nur ZAEHLT = 1
    # ist bereits gezahlt. Codes, die beim Speichern der Seite nicht zu sehen
    # waren, werden gemeldet.
    opera._ZAHLUNG_OHNE.update(parameter=False, spalten=False)
    _sql156 = []
    def _abfrage156(sql, parameter=None):
        if "guest_account_credit" in sql.lower() and "invoice_payments" in sql.splitlines()[0]:
            _sql156.append(sql)
            if "application_parameter_values_e" in sql.lower():
                raise RuntimeError("ORA-00942: table or view does not exist")
            return [{"datum": "2026-12-03", "code": "9005", "zahlart": "Visa", "zaehlt": 1, "betrag": 100.0},
                    {"datum": "2026-12-03", "code": "9002", "zahlart": "City Ledger", "zaehlt": 0, "betrag": 50.0},
                    {"datum": "2026-12-03", "code": "9777", "zahlart": "Neu", "zaehlt": 0, "betrag": 20.0}]
        return _abfrage113(sql, parameter)
    opera.db.abfrage = _abfrage156
    _c156 = json.loads(json.dumps(cfg))
    _c156.setdefault("auswahl", {}).update(zahlungscodes=[], zahlungscodes_bekannt=["9005", "9002"])
    _r156 = opera.rechnung(_c156, 1400003)
    pruefe(_r156["header"]["prepaidamount"] == 100.0 and [z["code"] for z in _r156["zahlungen"]] == ["9005"],
           f"BT-113 zaehlt nur Zeilen mit ZAEHLT = 1 ({_r156['header'].get('prepaidamount')})")
    pruefe(_r156["header"].get("zahlungscodes_unbekannt") == ["9777"],
           f"ein Code, der beim Einrichten nicht zu sehen war, wird gemeldet ({_r156['header'].get('zahlungscodes_unbekannt')})")
    pruefe(len(_sql156) == 2 and "application_parameter_values_e" in _sql156[0].lower()
           and "application_parameter_values_e" not in _sql156[1].lower(),
           "ohne lesbare OPERA-Parameter geht es ohne sie weiter")
    _sql156.clear()
    opera.rechnung(_c156, 1400003)
    pruefe(len(_sql156) == 1 and "application_parameter_values_e" not in _sql156[0].lower(),
           "die fehlende Parametertabelle wird gemerkt, kein zweiter Versuch je Rechnung")
    opera._ZAHLUNG_OHNE.update(parameter=False, spalten=False)
    def _abfrage156b(sql, parameter=None):
        if "invoice_payments" in sql.splitlines()[0]:
            _sql156.append(sql)
            raise RuntimeError("DPY-4011: the database or network closed the connection")
        return _abfrage113(sql, parameter)
    opera.db.abfrage = _abfrage156b
    _sql156.clear()
    _r156b = opera.rechnung(_c156, 1400003)
    pruefe(len(_sql156) == 1 and _r156b["zahlungen"] is None and not opera._ZAHLUNG_OHNE["parameter"],
           "ein Netzfehler fuehrt NICHT zu einem Versuch ohne Pruefungen")
    def _abfrage156c(sql, parameter=None):
        if "invoice_payments" in sql.splitlines()[0]:
            _sql156.append(sql)
            if "trx_no_header" in sql.lower():
                raise RuntimeError("ORA-00904: \"FT\".\"TRX_NO_HEADER\": invalid identifier")
            return [{"datum": "2026-12-03", "code": "9005", "zahlart": "Visa", "zaehlt": 1, "betrag": 100.0}]
        return _abfrage113(sql, parameter)
    opera.db.abfrage = _abfrage156c
    _sql156.clear()
    _r156c = opera.rechnung(_c156, 1400003)
    pruefe(len(_sql156) == 2 and _r156c["header"]["prepaidamount"] == 100.0,
           "fehlt eine Spalte, geht es mit der Nummernliste weiter")
    opera._ZAHLUNG_OHNE.update(parameter=False, spalten=False)
    opera.db.abfrage = _abfrage156
    _c156["auswahl"]["zahlungscodes_bekannt"] = []
    _r156 = opera.rechnung(_c156, 1400003)
    pruefe(not _r156["header"].get("zahlungscodes_unbekannt"),
           "nie eingerichtet: keine Meldung unbekannter Codes")
    pruefe(ablauf.zahlungen_grund({"zahlungscodes_unbekannt": ["9777"]}).startswith("Zahlungscode 9777")
           and "Rechnungsbetrag" in ablauf.zahlungen_grund({"zahlungen_unplausibel": True})
           and ablauf.zahlungen_grund({}) == "",
           "Grund zum Anhalten: unbekannter Code oder unplausible Zahlungen")
    _r = _rechnung_mit_udf("X" * 120)
    _h = _r.get("header") or _r.get("kopf") or _r
    pruefe(len(_h.get("buyerreference") or "") <= 80 and _h.get("buyerreference_gekuerzt") == 120,
           "ein ueberlanges Kartei-Feld wird gekuerzt und vermerkt")
finally:
    opera.db.abfrage, opera.udf_feld = _echt_abf2, _echt_udf2

# Die vom Haus entschiedene Reihenfolge (seit 1.7.1): Bestellnr. der Reservierung, dann Leitweg, dann
# die Reservierungsnummer. Geprueft wird an der Stelle, an der sie WIRKT — in
# der Abfrage —, denn dort steht sie, nicht in Python.
_kopf_sql = (BASE / "sql" / "opera" / "invoice_header.sql").read_text(encoding="utf-8")
_kette = _kopf_sql[_kopf_sql.index("COALESCE("):_kopf_sql.index("AS buyerreference")]
_ohne_kommentar_kette = "\n".join(z.split("--")[0] for z in _kette.splitlines())
_stellen = [(_ohne_kommentar_kette.index(f), f) for f in ("resv.folio_text1", ":leitweg_typ")]
pruefe(_stellen == sorted(_stellen), "BT-10: Bestellnr. der Reservierung vor der Leitweg-ID (seit 1.7.1)")
# Die Reservierungsnummer darf NICHT in der Kette der Abfrage stehen: Sie ist
# immer gefuellt, BT-10 war damit nie leer, und die Vorlage des Hauses griff
# nie. Sie ist der Rueckfall der Vorlage in app/opera.py.
pruefe("confirmation_no" not in _ohne_kommentar_kette,
       "die Reservierungsnummer steht nicht mehr in der Kette — sonst greift die Vorlage nie")
pruefe(_kette.index("resv.folio_text1") < _kette.index("resv.custom_reference"),
       "und Buyer Reference1 vor der Kundenreferenz")

# BT-10 ist FREITEXT, nicht numerisch — die Norm verlangt nur, dass das Feld
# gefuellt ist. Das Haus kann deshalb einen Satz hinschreiben, an dem sein
# Kunde die Rechnung wiedererkennt.
_haus_p = {"haus": "Beispielhaus Mitte",
           "buyerreference_vorlage": "{haus} ReservNr.: {reservierungsnummer}",
           "buyerreference_ersatz": "reservierungsnummer"}
_k = opera.kaeuferreferenz(
    {"buyerreference": None, "reservierungsnummer": "3000001"}, _haus_p, 1400019)
pruefe(_k["buyerreference"] == "Beispielhaus Mitte ReservNr.: 3000001",
       f"die Vorlage des Hauses wird gefuellt ({_k['buyerreference']})")
pruefe(_k["buyerreference_quelle"].startswith("Ersatzwert"),
       "und bleibt als Ersatzwert gekennzeichnet")
# Fehlt der eingesetzte Wert, wird die Vorlage NICHT genommen: "ReservNr.:"
# ohne Nummer sieht aus wie ein Wert und ist keiner.
_k = opera.kaeuferreferenz(
    {"buyerreference": None, "reservierungsnummer": None}, _haus_p, 1400019)
pruefe(_k["buyerreference"] == "1400019",
       f"ohne Reservierungsnummer faellt sie auf den festen Ersatzwert zurueck "
       f"({_k['buyerreference']})")
# Eine Vorlage, die NUR den Hausnamen traegt, sagt dem Empfaenger nichts.
pruefe(opera._vorlage_fuellen("{haus}", {}, _haus_p, 1) == "",
       "eine Vorlage aus nur dem Hausnamen wird nicht verwendet")
pruefe(opera._vorlage_fuellen("{unsinn}", {}, _haus_p, 1) == "",
       "ein unbekannter Platzhalter fuehrt nicht zu einem halben Satz")
pruefe(json.loads((BASE / "config" / "app.example.json").read_text(
           encoding="utf-8"))["property"]["buyerreference_vorlage"]
       == "{hotel} ReservNr.: {reservierungsnummer}",
       "die Vorlage steht so in der Konfigurationsvorlage")
# EIN Name des Hauses: eingetragen (property.haus), sonst aus OPERA
# (suppliername), sonst das Resortkuerzel. {hotel} und {haus} sind derselbe.
_hp = {"haus": "Name aus der Konfig", "resort": "IHRHAUS",
       "buyerreference_vorlage": "{hotel} ReservNr.: {reservierungsnummer}"}
_mit_opera = {"suppliername": "Hotel aus OPERA", "reservierungsnummer": "3000001"}
pruefe(opera._vorlage_fuellen("{hotel} ReservNr.: {reservierungsnummer}", _mit_opera, _hp, 1)
       == "Name aus der Konfig ReservNr.: 3000001",
       "ist ein Name eingetragen, gilt er — auch gegen OPERA")
_hp_leer = dict(_hp, haus="")
pruefe(opera._vorlage_fuellen("{hotel} ReservNr.: {reservierungsnummer}", _mit_opera, _hp_leer, 1)
       == "Hotel aus OPERA ReservNr.: 3000001",
       "ist das Feld leer, gilt der Hotelname aus OPERA")
pruefe(opera._vorlage_fuellen("{haus} ReservNr.: {reservierungsnummer}", _mit_opera, _hp_leer, 1)
       == opera._vorlage_fuellen("{hotel} ReservNr.: {reservierungsnummer}", _mit_opera, _hp_leer, 1),
       "{haus} und {hotel} sind derselbe Name")
pruefe(opera.hausname(_hp_leer, "") == "IHRHAUS", "ohne beides bleibt das Resortkuerzel")
pruefe(opera.hausname({"haus": "Musterhotel Berlin", "resort": "IHRHAUS"}, "Hotel aus OPERA")
       == "Hotel aus OPERA",
       "der alte Beispielwert 'Musterhotel Berlin' gilt als nicht eingetragen — es zaehlt OPERA")
pruefe(json.loads((BASE / "config" / "app.example.json").read_text(encoding="utf-8"))["property"]["haus"] == "",
       "die Vorlage laesst den Namen leer, er folgt also OPERA")
pruefe(opera._vorlage_fuellen("{hotel}", {"suppliername": "Hotel aus OPERA"}, _hp, 1) == "",
       "eine Vorlage aus nur dem Hotelnamen wird nicht verwendet")
for _v, _gut in (("{hotel} ReservNr.: {reservierungsnummer}", True), ("", True),
                 ("{hotel}", False), ("{haus} {hotel}", False), ("{hotle} {debitor}", False),
                 ("Res {", False), ("Res {}", False), ("Debitor {debitor}", True)):
    pruefe((opera.vorlage_pruefen(_v) == "") == _gut,
           f"Vorlage {_v!r} gilt als {'brauchbar' if _gut else 'fehlerhaft'} "
           f"({opera.vorlage_pruefen(_v) or 'ohne Befund'})")

# FOLIO_TEXT1 fasst 2000 Zeichen. Ein Satz darin ist als Kaeuferreferenz
# unbrauchbar — gekuerzt wird, aber nie stillschweigend.
_lang = "Bestellung des Kunden vom 3. September 2026, " * 5
_k = opera.kaeuferreferenz({"buyerreference": _lang, "buyer_reference1": _lang}, {}, 1)
pruefe(len(_k["buyerreference"]) <= opera.BT10_LAENGE,
       f"ein zu langer Eintrag wird gekuerzt ({len(_k['buyerreference'])} Zeichen)")
pruefe(_k.get("buyerreference_gekuerzt") == len(" ".join(_lang.split())),
       "und die urspruengliche Laenge wird festgehalten")
_mit = json.loads(json.dumps(rechnung))
_mit["header"]["buyerreference_gekuerzt"] = 230
pruefe(any("BT-10 war 230 Zeichen" in h for h in xml_build.pruefsummen(_mit)),
       "die Vorpruefung sagt es, statt es zu verschweigen")
_zeilen = opera.kaeuferreferenz(
    {"buyerreference": "PO 4711\nAbteilung Einkauf", "buyer_reference1": "PO 4711\nAbteilung Einkauf"},
    {}, 1)["buyerreference"]
pruefe("\n" not in _zeilen and _zeilen == "PO 4711 Abteilung Einkauf",
       f"Zeilenumbrueche werden zu Leerzeichen ({_zeilen!r})")

# CUSTOM_REFERENCE („Custom Ref.“) ist seit 05.11.2026 die VORLETZTE Stufe:
# immer, ohne Schalter und ohne Filter auf den Inhalt, nach EXTERNAL_REFERENCE
# und vor dem Ersatzwert (Entscheidung des Hauses).
_kopf_sql = (BASE / "sql" / "opera" / "invoice_header.sql").read_text(encoding="utf-8")
_kette_ck = "\n".join(z.split("--")[0] for z in
                      _kopf_sql[_kopf_sql.index("COALESCE("):_kopf_sql.index("AS buyerreference")].splitlines())
pruefe("resv.custom_reference" in _kette_ck and "CASE" not in _kette_ck,
       "die Abfrage nimmt CUSTOM_REFERENCE ohne Bedingung")
pruefe(_kette_ck.index("resv.external_reference") < _kette_ck.index("resv.custom_reference"),
       "EXTERNAL_REFERENCE steht in der Kette VOR der Custom Ref.")
pruefe(_kette_ck.rstrip().rstrip(")").rstrip().removesuffix(")").endswith("resv.custom_reference"),
       "die Custom Ref. ist die letzte Stufe der Abfrage, danach kommt nur der Ersatzwert")
pruefe(":kundenreferenz_nutzen" not in _kopf_sql,
       "der alte Schalter ist aus der Abfrage verschwunden")
pruefe("kundenreferenz_als_buyerreference" not in (BASE / "config" / "app.example.json").read_text(
           encoding="utf-8"), "die Vorlage kennt den alten Schalter nicht mehr")
# Ein Portalwert geht jetzt hinaus — und wird als Custom Ref. ausgewiesen,
# nicht als Ersatzwert und nicht als Referenz am Profil.
_k = opera.kaeuferreferenz({"buyerreference": "4711081599", "kundenreferenz": "4711081599",
                            "reservierungsnummer": "3050411"},
                           {"buyerreference_vorlage": "{haus} ReservNr.: {reservierungsnummer}"}, 1)
pruefe(_k["buyerreference"] == "4711081599" and _k["buyerreference_quelle"] == "Custom Ref. der Reservierung",
       f"eine Custom Ref. schlaegt die Vorlage des Hauses ({_k['buyerreference']!r}, {_k['buyerreference_quelle']!r})")

# --- Wer war im Haus? BT-22 und BT-70 ---------------------------------------
# Eine Firmenrechnung nennt sonst nur den Zahler. Der Gast haengt an der
# RESERVIERUNG, der Zahler am Folio — bei genau diesen Rechnungen fallen die
# beiden auseinander (1400019: Gast Mustermann, Zahler Beispiel Industrie GmbH).
_gast_p = {"gastzeile": "Gast: {gast}, Zimmer {zimmer}, {anreise} bis {abreise}"}
_k = opera.gastzeile({"gastname": "Mustermann, Erika", "zimmer": "641",
                      "startdate": "2026-08-30", "enddate": "2026-09-09"}, _gast_p)
pruefe(_k["note"] == "Gast: Mustermann, Erika, Zimmer 641, 2026-08-30 bis 2026-09-09",
       f"die Gastzeile wird aus der Vorlage gebaut ({_k['note']})")
# Bei Gruppen haengt kein einzelner Gast an der Reservierung (1400017).
pruefe("note" not in opera.gastzeile({"gastname": None, "zimmer": "9033"}, _gast_p),
       "ohne Gast faellt die Zeile weg statt 'Gast: None' zu schreiben")
pruefe("note" not in opera.gastzeile({"gastname": "Mustermann, Erika"}, {"gastzeile": ""}),
       "und eine leere Vorlage schaltet sie ab")
_vorhanden = opera.gastzeile({"gastname": "Mustermann", "note": "Bereits bezahlt"}, _gast_p)
pruefe(_vorhanden["note"].startswith("Bereits bezahlt"),
       f"ein vorhandener Hinweis bleibt stehen — BT-22 gibt es nur einmal ({_vorhanden['note']})")

# Empfaengername mit NAME2/NAME3. Der Name auf dem Beleg ist COMPANY ohne diese
# Zeilen. Uebernommen wird ungefiltert (Entscheidung 27.11.2026).
def _en(**w):
    k = {"customername": "Bundesamt fuer Beispiele", "customerregistrationname": "Bundesamt fuer Beispiele",
         "kunde_company": "Bundesamt fuer Beispiele"}
    k.update(w)
    return opera.empfaengername(k)
_k = _en(kunde_name2="und Muster", kunde_name3="GmbH & Co. KG")
pruefe(_k["customername"] == "Bundesamt fuer Beispiele und Muster GmbH & Co. KG"
       and _k["customerregistrationname"] == _k["customername"],
       f"NAME2/NAME3: Fortsetzung und Rechtsform werden angehaengt, BT-44 und BT-45 ({_k['customername']})")
for _zusatz in ("Reisestelle", "VAT: DE123456789", "z.Hd. Erika Mustermann"):
    _k = _en(kunde_name2=_zusatz)
    pruefe(_k["customername"] == f"Bundesamt fuer Beispiele {_zusatz}",
           f"NAME2 '{_zusatz}' wird ungefiltert uebernommen — korrigiert wird am Profil")
_k = opera.empfaengername({"customername": "Beispiel Medical GmbH", "kunde_company": "Beispiel Medical GmbH",
                           "kunde_name2": "Medical GmbH"})
pruefe(_k["customername"] == "Beispiel Medical GmbH", "NAME2, das schon im Namen steht, kommt nicht doppelt")
_k = _en(customername="Konzernmutter Beispiel AG", customerregistrationname="Konzernmutter Beispiel AG",
         kunde_name2="und Muster")
pruefe(_k["customername"] == "Konzernmutter Beispiel AG",
       "NAME2 einer anderen Firma als der auf dem Beleg wird nicht angehaengt")
_k = _en(kunde_name2="und Muster", customerregistrationname="Bundesamt fuer Beispiele (Register)")
pruefe(_k["customerregistrationname"] == "Bundesamt fuer Beispiele (Register)",
       "eine eigene Firmierung (LEGAL_COMPANY) bleibt unberuehrt")
_k = _en(kunde_name2="  und   Muster ", kunde_name3=None)
pruefe(_k["customername"] == "Bundesamt fuer Beispiele und Muster" and not _en()["customername"].endswith(" "),
       "Leerraum wird bereinigt, ohne NAME2/NAME3 bleibt alles, wie es war")
pruefe(opera.empfaengername({"customername": None, "kunde_company": None, "kunde_name2": "GmbH"})
       .get("customername") is None, "ohne Namen auf dem Beleg wird nichts erfunden")

# Die beiden Fehler, die diese Zeile im Echtbetrieb mitgebracht hat, an der
# Stelle geprueft, an der sie entstehen — in der ABFRAGE.
_kopf_sql = (BASE / "sql" / "opera" / "invoice_header.sql").read_text(encoding="utf-8")
pruefe("NVL(resv.begin_date, f.bill_start_date)" in _kopf_sql
       and "NVL(resv.end_date,   f.business_date)" in _kopf_sql,
       "der Zeitraum kommt aus der Reservierung, nicht aus dem Folio")
pruefe("AS startdate" in _kopf_sql and "f.bill_start_date, 'YYYY-MM-DD')               AS folio_beginn"
       in _kopf_sql, "der Folio-Zeitraum bleibt daneben stehen, als Rueckfall und zur Probe")
# Ohne Kommentare vergleichen: Dort steht g.company als BEGRUENDUNG, warum es
# nicht verwendet wird — der Test haette den Kommentar mitgelesen.
_ohne_kommentar = "\n".join(z.split("--")[0] for z in _kopf_sql.splitlines())
_gast_teil = _ohne_kommentar[:_ohne_kommentar.index("AS gastname")][-400:]
pruefe("g.company" not in _gast_teil,
       f"der Gastname faellt NICHT auf die Firma zurueck — dort stehen Gruppenkuerzel")

# Sonderzeichen aus OPERA: Ein Gastname wie "Meyer & Soehne GmbH" kommt
# unveraendert aus der Datenbank. Ohne Maskierung ist die Rechnung nicht
# baubar — und zwar dauerhaft, weil der Name sich nicht aendert.
_zeichen = json.loads(json.dumps(rechnung))
_zeichen["header"].update(gastname="Meyer & Söhne GmbH <Hauptsitz>",
                          note="Gast: Meyer & Söhne GmbH",
                          customername="Meyer & Söhne GmbH",
                          customerendpointid="a&b@firma.de")
_z = xml_build.bauen(_zeichen).decode()
pruefe("&amp;" in _z and "Meyer & Söhne GmbH <Haupt" not in _z,
       "das kaufmaennische Und wird maskiert, nicht roh eingesetzt")
pruefe("&lt;Hauptsitz&gt;" in _z, "spitze Klammern ebenfalls")
pruefe("a&amp;b@firma.de" in _z, "auch in der elektronischen Adresse")
from lxml import etree as _et2
_et2.fromstring(_z.encode())   # wirft, wenn es nicht wohlgeformt ist
pruefe(True, "und das Dokument bleibt wohlgeformt")

# Fehlende Werte duerfen nicht als Zeichenkette "None" im Dokument stehen —
# das sieht nach einem Wert aus und ist keiner. Ein Laenderkennzeichen "None"
# ist kein ISO-Code, ein currencyID="None" keine Waehrung.
# XRechnung verbietet LEERE Elemente (KoSIT R008). Die Vorlage schrieb jedes
# Feld hin, auch ein optionales ohne Wert: Fehlte am Profil nur die Strasse,
# entstand <cbc:StreetName></cbc:StreetName> und die Rechnung wurde
# zurueckgewiesen — obwohl BT-50 optional ist und sie ohne das Element gueltig
# waere. Blockiert aus dem falschen Grund, und die Meldung nannte das Element
# nicht einmal.
_ohne_strasse = json.loads(json.dumps(rechnung))
_ohne_strasse["header"]["customerstreetname"] = None
_os_xml = xml_build.bauen(_ohne_strasse).decode()
import re as _re4
pruefe(_re4.findall(r"<([a-z]+:[A-Za-z]+)[^>]*></\1>", _os_xml) == [],
       f"kein leeres Element im Dokument "
       f"({_re4.findall(r'<([a-z]+:[A-Za-z]+)[^>]*></.1>', _os_xml)[:2]})")
pruefe("<cbc:CityName>" in _os_xml and "<cbc:PostalZone>" in _os_xml,
       "die vorhandenen Anschriftfelder bleiben stehen")
pruefe(xml_build.pruefsummen(_ohne_strasse) == [],
       f"und eine fehlende Strasse blockiert die Rechnung nicht "
       f"({xml_build.pruefsummen(_ohne_strasse)})")

_luecken = json.loads(json.dumps(rechnung))
_luecken["header"].update(customerstreetname=None, customerpostalzone=None,
                          customercityname=None, customeridentificationcode=None,
                          documentcurrencycode=None)
_l = xml_build.bauen(_luecken).decode()
pruefe(">None<" not in _l and 'currencyID="None"' not in _l,
       f"fehlende Werte bleiben leer, statt 'None' zu schreiben "
       f"({[z.strip() for z in _l.splitlines() if 'None' in z][:2]})")
_lh = xml_build.pruefsummen(_luecken)
for _feld in ("BT-5", "BT-52", "BT-55"):
    pruefe(any(_feld in h for h in _lh), f"und die Vorpruefung nennt {_feld}")
_falschesland = json.loads(json.dumps(rechnung))
_falschesland["header"]["customeridentificationcode"] = "Deutschland"
pruefe(any("BR-CL-14" in h for h in xml_build.pruefsummen(_falschesland)),
       "ein Land, das kein Zwei-Buchstaben-Code ist, faellt auf")

# Wuensche aus dem Haus: Bemerkung je Buchung (BT-127), Debitorennummer als
# unsere Kennung des Kunden (BT-46) und als Verwendungszweck (BT-83).
_referenzen = json.loads(json.dumps(rechnung))
_referenzen["header"].update(debitorennummer="4711",
                             verwendungszweck="Rechnung 1400003, Debitor 4711")
_referenzen["lines"][0]["bemerkung"] = "Check 88421, Tisch 12"
_r = xml_build.bauen(_referenzen).decode()
pruefe("<cbc:Note>Check 88421, Tisch 12</cbc:Note>" in _r,
       "BT-127: die Bemerkung steht an der Position")
pruefe(_r.index("<cbc:Note>Check 88421") > _r.index("<cac:InvoiceLine>"),
       "und zwar innerhalb der Position, nicht am Kopf")
_zeile = _r[_r.index("<cac:InvoiceLine>"):_r.index("</cac:InvoiceLine>")]
pruefe(_zeile.index("<cbc:Note>") < _zeile.index("<cbc:InvoicedQuantity"),
       "UBL-Reihenfolge: ID, Note, Menge")
pruefe("<cac:PartyIdentification>" in _r and "<cbc:ID>4711</cbc:ID>" in _r,
       "BT-46: die Debitorennummer steht am Kunden")
_kunde = _r[_r.index("AccountingCustomerParty"):_r.index("</cac:AccountingCustomerParty>")]
pruefe("<cac:PartyIdentification>" in _kunde,
       "und beim KUNDEN, nicht beim Lieferanten")
pruefe("<cbc:PaymentID>Rechnung 1400003, Debitor 4711</cbc:PaymentID>" in _r,
       "BT-83: Verwendungszweck mit Rechnungs- und Debitorennummer")
# Ohne Debitorenkonto bleibt beides weg bzw. nennt nur die Rechnung.
_ohne_ar = json.loads(json.dumps(rechnung))
_ohne_ar["header"].update(debitorennummer=None, verwendungszweck="Rechnung 1400003")
_oa = xml_build.bauen(_ohne_ar).decode()
pruefe("<cac:PartyIdentification>" not in _oa,
       "ohne Debitorenkonto entsteht keine leere Kennung")
pruefe("<cbc:PaymentID>Rechnung 1400003</cbc:PaymentID>" in _oa,
       "und der Verwendungszweck nennt dann nur die Rechnung")

_mit_gast = json.loads(json.dumps(rechnung))
_mit_gast["header"].update(gastname="Mustermann, Erika",
                           note="Gast: Mustermann, Erika, Zimmer 641")
_g = xml_build.bauen(_mit_gast).decode()
pruefe("<cbc:Note>Gast: Mustermann, Erika, Zimmer 641</cbc:Note>" in _g,
       "BT-22 steht im Dokument")
pruefe("<cbc:Name>Mustermann, Erika</cbc:Name>" in _g and "<cac:Delivery>" in _g,
       "BT-70 traegt den Namen strukturiert")
# UBL-Reihenfolge, an der die BillingReference schon einmal gescheitert ist:
pruefe(_g.index("<cbc:Note>") < _g.index("<cbc:DocumentCurrencyCode>"),
       "BT-22 steht vor DocumentCurrencyCode")
pruefe(_g.index("</cac:AccountingCustomerParty>") < _g.index("<cac:Delivery>")
       < _g.index("<cac:PaymentMeans>"),
       "Delivery steht nach AccountingCustomerParty und vor PaymentMeans")
_ohne = json.loads(json.dumps(rechnung))
_ohne["header"]["gastname"] = None
pruefe("<cac:Delivery>" not in xml_build.bauen(_ohne).decode(),
       "ohne Gast bleibt der Block ganz weg, statt leer zu erscheinen")

print("4b) Echte Gegenprobe: Beleg 1400017 mit zwei Anzahlungen (Zahlen aus der Live-DB)")
anz = {
    "bill_no": 1400017,
    "header": dict(rechnung["header"], id=1400017, issuedate="2026-09-08",
                   prepaidamount=29613.18, payableamount=2188.40),
    "lines": [
        {"itemname": "Leistungen 7 %", "itemcode": "1000", "invoicedquantity": 1,
         "lineextensionamountnet": 7850.47, "lineextensionamount": 8400.00,
         "priceamount": 7850.47, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7},
        {"itemname": "Leistungen 19 %", "itemcode": "5200", "invoicedquantity": 1,
         "lineextensionamountnet": 19665.19, "lineextensionamount": 23401.58,
         "priceamount": 19665.19, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19},
    ],
    "tax_breakdown": [
        {"taxcategorypercent": 7, "taxcategoryid": "S", "taxableamount": 7850.47, "taxamount": 549.53},
        {"taxcategorypercent": 19, "taxcategoryid": "S", "taxableamount": 19665.19, "taxamount": 3736.39},
    ],
    "totals": {"invoicenet": 27515.66, "invoicegross": 31801.58, "invoicetaxtotal": 4285.92},
    "deposits": [
        {"billingreferenceid": 1400006, "billingreferenceissuedate": "2026-08-03",
         "total_net": 13256.45, "total_gross": 15775.18},
        {"billingreferenceid": 1400012, "billingreferenceissuedate": "2026-08-25",
         "total_net": 12278.85, "total_gross": 13838.00},
    ],
    "kontrolle": {"kopf_netto": 1980.36, "kopf_brutto": 2188.40,
                  "anzahlung_netto": 25535.30, "anzahlung_brutto": 29613.18},
}
pruefe(not xml_build.pruefsummen(anz), f"Vorpruefung sauber ({xml_build.pruefsummen(anz)})")
x = xml_build.bauen(anz).decode()
pruefe("1400006" in x and "1400012" in x, "beide Anzahlungsbelege als BG-3 referenziert")
pruefe("<cbc:PrepaidAmount currencyID=\"EUR\">29613.18" in x, "BT-113 ist der BRUTTO-Betrag")
pruefe("<cbc:PayableAmount currencyID=\"EUR\">2188.40" in x,
       "BT-115 entspricht dem Kopfbetrag der Schlussrechnung")
# Der gefaehrliche Fehler: Netto statt Brutto als Anzahlung
falsch = json.loads(json.dumps(anz))
falsch["header"]["prepaidamount"] = 25535.30
pruefe(any("BT-113" in h or "BR-CO-16" in h for h in xml_build.pruefsummen(falsch)),
       "Netto statt Brutto bei BT-113 wird erkannt")

print("4c) Durchlaufende Posten: Beleg 1400002 (Zahlen aus der Live-DB)")
paid = {
    "bill_no": 1400002,
    "header": dict(rechnung["header"], id=1400002, prepaidamount=0.0, payableamount=1217.42),
    "lines": [
        {"itemname": "Paid out", "itemcode": "8000", "invoicedquantity": 1,
         "lineextensionamountnet": 114.00, "lineextensionamount": 114.00,
         "priceamount": 114.00, "classifiedtaxcategoryid": "Z", "classifiedtaxcategorypercent": 0},
        {"itemname": "Leistungen 7 %", "itemcode": "1000", "invoicedquantity": 1,
         "lineextensionamountnet": 86.38, "lineextensionamount": 92.43,
         "priceamount": 86.38, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7},
        {"itemname": "Leistungen 19 %", "itemcode": "5200", "invoicedquantity": 1,
         "lineextensionamountnet": 849.57, "lineextensionamount": 1010.99,
         "priceamount": 849.57, "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19},
    ],
    "tax_breakdown": [
        {"taxcategorypercent": 0, "taxcategoryid": "Z", "taxableamount": 114.00, "taxamount": 0.00},
        {"taxcategorypercent": 7, "taxcategoryid": "S", "taxableamount": 86.38, "taxamount": 6.05},
        {"taxcategorypercent": 19, "taxcategoryid": "S", "taxableamount": 849.57, "taxamount": 161.42},
    ],
    "totals": {"invoicenet": 1049.95, "invoicegross": 1217.42, "invoicetaxtotal": 167.47},
    "deposits": [],
    "kontrolle": {"kopf_netto": 1049.95, "kopf_brutto": 1217.42,
                  "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0},
}
pruefe(not xml_build.pruefsummen(paid), f"Vorpruefung sauber ({xml_build.pruefsummen(paid)})")
y = xml_build.bauen(paid).decode()
pruefe(y.count("<cbc:ID>Z</cbc:ID>") >= 2, "durchlaufende Posten als Kategorie Z, 0 %")

print("5) Fehlerfall wird erkannt")
kaputt = json.loads(json.dumps(rechnung))
kaputt["lines"][0]["lineextensionamountnet"] = 9999.99
# Seit die Normalisierung die Summen selbst bildet, ist das Dokument mit einer
# falschen Position IN SICH stimmig — BR-CO-10 kann das nicht mehr melden.
# Auffallen muss es am Vergleich mit OPERA, und genau darauf wird geprueft.
_gemeldet = xml_build.pruefsummen(kaputt)
pruefe(any("Steuergruppe" in h for h in _gemeldet),
       f"falsche Positionssumme faellt gegen die OPERA-Zahlen auf ({_gemeldet})")
pruefe(any("Folio-Klammer" in h for h in _gemeldet),
       "und die Folio-Klammer meldet sie ebenfalls")
null = json.loads(json.dumps(rechnung))
null["totals"] = {"invoicenet": 0.0, "invoicegross": 0.0, "invoicetaxtotal": 0.0}
null["lines"] = []
null["tax_breakdown"] = []
null["kontrolle"] = {"kopf_netto": 0.0, "kopf_brutto": 0.0,
                     "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0}
pruefe(any("Nullbeleg" in h for h in xml_build.pruefsummen(null)),
       "Nullbeleg (Gesamtbetrag 0,00) wird abgelehnt")
negativ = json.loads(json.dumps(rechnung))
negativ["totals"]["invoicegross"] = -703.05
pruefe(any("Gutschrift" in h for h in xml_build.pruefsummen(negativ)),
       "negativer Gesamtbetrag verlangt Gutschrift 381")

ohne_leitweg = json.loads(json.dumps(rechnung))
ohne_leitweg["header"]["buyerreference"] = ""
pruefe(any("BR-DE-15" in h for h in xml_build.pruefsummen(ohne_leitweg)), "fehlende Leitweg-ID faellt auf")

print("6) Sicherheitsnetz Empfaenger")
from app import mailer
cfg_test = json.loads(json.dumps(cfg))
cfg_test["mail"]["erlaubte_empfaenger"] = ["@musterhotel.example", "chef@beispielgruppe.example"]
# Der Test setzt seine Voraussetzung selbst. Vorher hing er daran, dass in der
# geladenen Konfiguration der Versand eingeschaltet war — stand er aus, lief er
# in die Meldung 'Versand abgeschaltet' und meldete faelschlich, die Sperre
# gegen fremde Adressen greife nicht.
cfg_test["mail"]["aktiv"] = True
pruefe(mailer.empfaenger_erlaubt(cfg_test, "test@musterhotel.example"), "eigene Domain ist erlaubt")
pruefe(mailer.empfaenger_erlaubt(cfg_test, "chef@beispielgruppe.example"), "einzelne Adresse ist erlaubt")
pruefe(not mailer.empfaenger_erlaubt(cfg_test, "gast@fremde-firma.de"),
       "fremde Adresse wird abgelehnt")
cfg_frei = json.loads(json.dumps(cfg))
cfg_frei["mail"]["erlaubte_empfaenger"] = []
pruefe(mailer.empfaenger_erlaubt(cfg_frei, "gast@fremde-firma.de"),
       "leere Liste hebt die Beschraenkung auf")
try:
    mailer.senden(cfg_test, an="gast@fremde-firma.de", bill_no=1, issuedate="2026-01-01",
                  xml=b"<x/>", xml_name="x.xml")
    pruefe(False, "Versand an fremde Adresse wird verweigert")
except mailer.MailFehler as e:
    pruefe("nicht auf der Liste" in str(e), "Versand an fremde Adresse wird verweigert")

print("5b) Auswahlregeln — wer kommt in die Liste, wer in die Pruefung")
from app import ablauf
import sqlite3
store.init()
with store.verbindung() as con:
    con.execute("DELETE FROM rechnungen")
kandidaten = [
    # Empfaenger ist eine Firma -> darf automatisch laufen
    {"bill_no": 900001, "issuedate": "2026-09-01", "total_gross": 400.0, "total_net": 350.0,
     "company_name": "Beispiel GmbH", "payee_name": "Beispiel GmbH", "account_code": 4711,
     "empfaenger_typ": "COMPANY", "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER",
     "leitweg_id": None, "kennzeichen": 0, "invoice_no": "1",
     "gastname": "Mustermann, Erika", "zimmer": "412", "ersteller_id": 209},
    # Firma nur an der Reservierung -> Pruefung
    {"bill_no": 900002, "issuedate": "2026-09-01", "total_gross": 300.0, "total_net": 260.0,
     "company_name": "Beispiel GmbH", "payee_name": "Herr Schulz", "account_code": None,
     "empfaenger_typ": "D", "empfaenger_land": "DE", "firmenbezug": "RESERVIERUNG",
     "leitweg_id": None, "kennzeichen": 0, "invoice_no": "2"},
    # Auslaendischer Empfaenger -> gar nicht aufnehmen
    {"bill_no": 900003, "issuedate": "2026-09-01", "total_gross": 900.0, "total_net": 800.0,
     "company_name": "Foreign Inc", "payee_name": "Foreign Inc", "account_code": 4712,
     "empfaenger_typ": "COMPANY", "empfaenger_land": "US", "firmenbezug": "EMPFAENGER",
     "leitweg_id": None, "kennzeichen": 0, "invoice_no": "3"},
    # Privatgast ohne Firmenbezug -> gar nicht aufnehmen
    {"bill_no": 900004, "issuedate": "2026-09-01", "total_gross": 200.0, "total_net": 180.0,
     "company_name": None, "payee_name": "Frau Meier", "account_code": None,
     "empfaenger_typ": "D", "empfaenger_land": "DE", "firmenbezug": "-",
     "leitweg_id": None, "kennzeichen": 0, "invoice_no": "4"},
    # Kleinbetrag mit Firmenbezug -> mitnehmen (keine Betragsgrenze gesetzt)
    {"bill_no": 900005, "issuedate": "2026-09-01", "total_gross": 120.0, "total_net": 100.0,
     "company_name": "Kleine GmbH", "payee_name": "Kleine GmbH", "account_code": 4713,
     "empfaenger_typ": "COMPANY", "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER",
     "leitweg_id": None, "kennzeichen": 0, "invoice_no": "5"},
    # Negativer Kopfbetrag OHNE Anzahlung -> eine Gutschrift (381), in die
    # Sichtpruefung. Bis zum 30.10.2026 wurde sie zurueckgelegt. Mit der Vorgabe
    # mindestbetrag_brutto=0 fiel sie noch frueher an der Betragsgrenze heraus:
    # unsichtbar, in keinem Status, gezaehlt unter einer Regel, die niemand
    # gesetzt hat.
    {"bill_no": 900007, "issuedate": "2026-09-01", "total_gross": -703.05, "total_net": -586.75,
     "company_name": "Gutschrift GmbH", "payee_name": "Gutschrift GmbH", "account_code": 4715,
     "empfaenger_typ": "COMPANY", "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER",
     "leitweg_id": None, "kennzeichen": 0, "invoice_no": "7", "ohne_anzahlung": "J"},
    # Negativer Kopfbetrag MIT Anzahlung -> das ist keine Gutschrift, sondern
    # der Rest. Beleg 1400015: -703,05 im Kopf, 9.353,09 in den Zeilen.
    {"bill_no": 900008, "issuedate": "2026-09-01", "total_gross": -703.05, "total_net": -586.75,
     "company_name": "Anzahlung GmbH", "payee_name": "Anzahlung GmbH", "account_code": 4716,
     "empfaenger_typ": "COMPANY", "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER",
     "leitweg_id": None, "kennzeichen": 0, "invoice_no": "8", "ohne_anzahlung": "N"},
    # Firmenprofil ohne Land -> aufnehmen, aber pruefen
    {"bill_no": 900006, "issuedate": "2026-09-01", "total_gross": 500.0, "total_net": 450.0,
     "company_name": None, "payee_name": "Ohne Land GmbH", "account_code": 4714,
     "empfaenger_typ": "COMPANY", "empfaenger_land": None, "firmenbezug": "EMPFAENGER",
     "leitweg_id": None, "kennzeichen": 0, "invoice_no": "6"},
]
echt = opera.kandidaten
opera.kandidaten = lambda cfg, tage=30: kandidaten
# Adressen mitspielen lassen: 900001 hat eine, 900005 keine, und bei 900002
# faellt die Abfrage aus. Ohne diesen Unterschied laesst sich nicht pruefen,
# ob eine Stoerung anders behandelt wird als ein Pflegefall.
_echt_empf = opera.empfaenger


def _empfaenger_stub(bill_no):
    if bill_no == 900002:
        raise RuntimeError("ORA-12170: TNS:Connect timeout occurred")
    if bill_no == 900005:
        return []
    return [{"email": f"rechnung{bill_no}@beispiel.de", "quelle": "Profil"}]


opera.empfaenger = _empfaenger_stub
try:
    zahlen = ablauf.einlesen(cfg, tage=30)
    aufgenommen = zahlen["neu"]
finally:
    opera.kandidaten = echt
    opera.empfaenger = _echt_empf
liste = {r["bill_no"]: r for r in store.liste()}
pruefe(aufgenommen == 6, f"6 von 8 Rechnungen aufgenommen (waren {aufgenommen})")
pruefe(zahlen["gelesen"] == 8, "die Aufstellung nennt die gelesene Menge")
pruefe(zahlen["zu_klein"] == 0,
       f"ein negativer Beleg zaehlt NICHT als 'unter dem Mindestbetrag' ({zahlen})")
# 1.5.4: Unter dem Mindestbetrag wird eingelesen, gekennzeichnet und in die
# Sichtpruefung gelegt — die Automatik versendet nur Status 'neu'.
_cfg_mb4 = json.loads(json.dumps(cfg))
_cfg_mb4["auswahl"]["mindestbetrag_brutto"] = 150
_klein = [dict(kandidaten[4], bill_no=900091, invoice_no="91", total_gross=120.0),
          dict(kandidaten[4], bill_no=900092, invoice_no="92", total_gross=180.0)]
opera.kandidaten = lambda cfg, tage=30: _klein
opera.empfaenger = lambda bill_no: [{"email": f"r{bill_no}@beispiel.de", "quelle": "Profil"}]
try:
    _z4 = ablauf.einlesen(_cfg_mb4, tage=30)
finally:
    opera.kandidaten = echt
    opera.empfaenger = _echt_empf
_l4 = {r["bill_no"]: r for r in store.liste()}
pruefe(900091 in _l4 and _l4[900091]["status"] == "pruefung"
       and (_l4[900091].get("fehler") or "").startswith("Unter Mindestbetrag (120.00 € < 150.00 €)"),
       f"unter dem Mindestbetrag: eingelesen und in der Sichtpruefung ({_l4.get(900091)})")
pruefe(_z4["zu_klein"] == 1 and _z4["neu"] == 2,
       f"die Aufstellung zaehlt ihn als aufgenommen und unter dem Mindestbetrag ({_z4})")
pruefe("Mindestbetrag" not in (_l4.get(900092, {}).get("fehler") or ""),
       "ueber dem Mindestbetrag kein Kennzeichen")
pruefe("unter dem Mindestbetrag (in der Sichtprüfung)" in ablauf.bericht(_z4),
       "der Bericht sagt, wo die Kleinbetraege stehen")
# Eigene Kategorie in der Uebersicht: Reiter "Unter Mindestbetrag", nicht
# zwischen den echten Sichtpruefungen.
pruefe(store.kategorie(_l4[900091]) == "mindestbetrag", "Kategorie: unter Mindestbetrag")
_ids_mb = {r["bill_no"] for r in store.liste("mindestbetrag", limit=5000)}
pruefe(900091 in _ids_mb, "der Reiter 'Unter Mindestbetrag' zeigt sie")
_ids_pr = {r["bill_no"] for r in store.liste("pruefung", reiter=True, limit=5000)}
pruefe(900091 not in _ids_pr, "der Reiter 'Pruefung' zeigt den reinen Kleinbetrag nicht")
pruefe(900091 in {r["bill_no"] for r in store.liste("pruefung", limit=5000)},
       "interne Aufrufer (Aufraeumen) sehen ihn weiter unter 'pruefung'")
pruefe(900007 in _ids_pr and 900007 not in _ids_mb,
       "eine echte Sichtpruefung bleibt im Reiter 'Pruefung'")
pruefe(store.kategorie({"status": "pruefung", "fehler": "Firma hängt an der Reservierung · "
                        "Unter Mindestbetrag (80.00 € < 100.00 €) — wird nicht automatisch versendet"})
       == "pruefung", "mit weiterem Grund bleibt ein Kleinbetrag im Reiter 'Pruefung'")
pruefe("müller" in store.umlaut_varianten("MUELLER"), "Suche in Grossbuchstaben findet die Umlautschreibweise")
pruefe("MÜLLER" in store.umlaut_varianten("Müller"), "Suche 'Müller' findet auch 'MÜLLER'")
pruefe(set(store.umlaut_varianten("Mueller")) >= {"Mueller", "Müller"}
       and "Mueller" in store.umlaut_varianten("Müller"),
       "die Suche kennt beide Schreibweisen")
pruefe(900007 in liste and liste[900007]["status"] == "pruefung"
       and "Gutschrift" in (liste[900007].get("fehler") or ""),
       f"ein negativer Beleg ohne Anzahlung ist eine Gutschrift und kommt in die Sichtpruefung "
       f"({liste.get(900007, {}).get('status')}: {liste.get(900007, {}).get('fehler')})")
pruefe(900008 in liste and liste[900008]["status"] == "pruefung"
       and "Anzahlungen" in (liste[900008].get("fehler") or ""),
       f"mit Anzahlung kommt er in die Pruefung, nicht in den Papierkorb "
       f"({liste.get(900008, {}).get('fehler')})")
pruefe(zahlen["ausland"] == 1 and zahlen["ohne_firmenbezug"] == 1,
       "die Aufstellung nennt die Gruende fuer das Aussortieren")
pruefe("gelesen" in ablauf.bericht(zahlen) and "aufgenommen" in ablauf.bericht(zahlen),
       f"der Bericht ist lesbar: {ablauf.bericht(zahlen)}")
pruefe(900001 in liste and liste[900001]["status"] == "neu", "Firma als Empfaenger: laeuft normal")
pruefe(900002 in liste and liste[900002]["status"] == "pruefung",
       "Firma nur an der Reservierung: Sichtpruefung")
pruefe(900003 not in liste, "auslaendischer Empfaenger wird nicht aufgenommen")
pruefe(900004 not in liste, "Privatgast ohne Firmenbezug wird nicht aufgenommen")
pruefe(900005 in liste, "Kleinbetrag mit Firmenbezug kommt mit (keine Betragsgrenze)")
# Profil ohne Mailadresse: sichtbar zurueckgelegt, nicht erst beim Versand.
pruefe(liste[900005]["status"] == "pruefung" and "E-Mail" in (liste[900005]["fehler"] or ""),
       f"Profil ohne Mailadresse kommt in die Pruefung ({liste[900005]['fehler']})")
pruefe((liste[900001].get("empfaenger") or "") == "rechnung900001@beispiel.de",
       "gefundene Adresse wird uebernommen")
# Und eine gestoerte Abfrage ist KEIN Pflegefall: 900002 steht wegen der
# Reservierungsfirma in der Pruefung, nicht wegen der Adresse.
pruefe("E-Mail" not in (liste[900002]["fehler"] or ""),
       f"Datenbankstoerung wird nicht als fehlende Adresse ausgelegt ({liste[900002]['fehler']})")
pruefe(900006 in liste and liste[900006]["status"] == "pruefung",
       "fehlendes Land fuehrt zur Pruefung statt zum stillen Verschwinden")
# Ein ZWEITES Einlesen darf bekannte Belege mit neuen Erkenntnissen versorgen,
# ohne die Handarbeit des Anwenders anzutasten. Vorher stand ein Beleg auf ewig
# in der Fassung des Tages, an dem er eingelesen wurde: Weder eine inzwischen
# gepflegte Adresse noch eine verbesserte Suche kamen je bei ihm an.
store.setzen(900001, empfaenger="", status="pruefung",
             fehler=ablauf.HINWEIS_OHNE_ADRESSE)
# Ein Beleg mit ZWEI Gruenden: Die geloeste Adressfrage darf den anderen nicht
# mitnehmen — sonst holt sie einen Beleg aus der Sichtpruefung, den jemand aus
# einem anderen Grund ansehen soll.
# (900002 nicht: dort bricht im Stub die Abfrage ab, dann wird zu Recht
# nichts geaendert.)
store.setzen(900006, empfaenger="", status="pruefung",
             fehler=ablauf.hinweis_dazu("Am Empfängerprofil ist kein Land gepflegt",
                                        ablauf.HINWEIS_OHNE_ADRESSE))
store.setzen(900005, empfaenger="handarbeit@beispiel.de", status="bereit")
# Gast und Zimmer kommen auch bei einem bekannten Beleg nach (Stand vor 1.10.0).
pruefe(store.rechnung(900001).get("gastname") == "Mustermann, Erika"
       and store.rechnung(900001).get("zimmer") == "412",
       "Einlesen legt Gastname und Zimmer in der Arbeitsliste ab")
pruefe(store.rechnung(900001).get("ersteller_id") == 209
       and store.rechnung(900001).get("anzeige_stand") == store.ANZEIGE_STAND,
       "Einlesen legt die Nummer des Erstellers ab, der Nachtrag hat nichts mehr zu tun")
pruefe(not store.rechnung(900005).get("gastname"), "ohne Gast bleibt das Feld leer")
for _k in kandidaten:
    if _k["bill_no"] == 900005:
        _k.update(gastname="Nachtrag, Nora", zimmer="105")
    if _k["bill_no"] == 900001:
        _k.update(gastname=None)       # Gast in OPERA von der Reservierung genommen
opera.kandidaten = lambda cfg, tage=30: kandidaten
opera.empfaenger = _empfaenger_stub
try:
    _zweit = ablauf.einlesen(cfg, tage=30)
finally:
    opera.kandidaten, opera.empfaenger = echt, _echt_empf
_nachher = {r["bill_no"]: r for r in store.liste()}
pruefe(_zweit["neu"] == 0 and _zweit["bekannt"] > 0,
       f"zweites Einlesen legt nichts neu an ({_zweit})")
pruefe(_nachher[900005].get("gastname") == "Nachtrag, Nora" and _nachher[900005].get("zimmer") == "105"
       and _nachher[900005].get("empfaenger") == "handarbeit@beispiel.de"
       and _nachher[900005].get("status") == "bereit",
       "ein bekannter Beleg bekommt Gast und Zimmer nachgetragen, Handarbeit bleibt")
pruefe(_nachher[900001].get("gastname") is None and _nachher[900001].get("zimmer") == "412",
       "ein in OPERA entfernter Gast verschwindet auch aus der Liste")
pruefe(900003 not in _nachher and 900004 not in _nachher,
       "der Nachtrag legt keine aussortierten Belege an")
pruefe((_nachher[900001].get("empfaenger") or "") == "rechnung900001@beispiel.de",
       f"die inzwischen gefundene Adresse kommt an ({_nachher[900001].get('empfaenger')})")
pruefe("E-Mail" not in (_nachher[900001].get("fehler") or ""),
       "und der Hinweis, der einmal richtig war, verschwindet")
pruefe(_nachher[900001]["status"] == "neu",
       f"der Beleg verlaesst die Sichtpruefung ({_nachher[900001]['status']})")
pruefe(_nachher[900006]["status"] == "pruefung"
       and "kein Land" in (_nachher[900006].get("fehler") or "")
       and ablauf.HINWEIS_OHNE_ADRESSE not in (_nachher[900006].get("fehler") or ""),
       f"der andere Pruefgrund bleibt stehen ({_nachher[900006].get('fehler')})")
# Und die Gegenrichtung: Ein Beleg, der schon aus einem anderen Grund in der
# Sichtpruefung steht, bekommt den Adresshinweis DAZU. Frueher wurde er nur
# gesetzt, wenn das Feld leer war — 47 von 126 Pflegefaellen blieben deshalb
# unmarkiert und tauchten in der Uebersicht nicht auf.
pruefe(_nachher[900005].get("adresse_fehlt") == 1,
       f"das Fehlen der Adresse steht in der eigenen Spalte "
       f"({_nachher[900005].get('adresse_fehlt')})")
pruefe(ablauf.HINWEIS_OHNE_ADRESSE in (_nachher[900002].get("fehler") or "")
       or _nachher[900002].get("adresse_fehlt") is None,
       "eine gestoerte Abfrage aendert am Adressvermerk nichts")
pruefe(_nachher[900005].get("empfaenger") == "handarbeit@beispiel.de"
       and _nachher[900005]["status"] == "bereit",
       "eine von Hand eingetragene Adresse wird NICHT ueberschrieben")
pruefe("E-Mail" in (_nachher[900005].get("fehler") or "")
       or not (_nachher[900005].get("fehler") or ""),
       "und der Status des Anwenders bleibt stehen")

# City Ledger geht NICHT automatisch hinaus. Diese Rechnungen sind nicht
# bezahlt, sondern stehen beim Debitor offen — sie gehen die
# Debitorenbuchhaltung an. Von Hand versendbar bleiben sie.
store.rechnung_anlegen({"bill_no": 900009, "resort": "IHRHAUS", "invoice_no": "CL",
                        "issuedate": "2026-09-01", "total_net": 100.0,
                        "total_gross": 119.0, "kunde": "Debitor GmbH",
                        "city_ledger": 119.0, "firmenbezug": "EMPFAENGER"}, 0)
store.setzen(900009, empfaenger="debitor@beispiel.de", status="bereit")
pruefe(900009 not in [r["bill_no"] for r in store.faellige(50)],
       "eine City-Ledger-Rechnung greift die Automatik nicht auf")
pruefe(900009 in [r["bill_no"] for r in store.faellige(50, city_ledger=True)],
       "mit ausdruecklicher Freigabe schon")
pruefe(json.loads((BASE / "config" / "app.example.json").read_text(
           encoding="utf-8"))["automatik"]["city_ledger_versenden"] is False,
       "die Vorlage laesst sie ausgeschaltet")
# Das Kennzeichen an der Firmenkartei: Was ein Eintrag BEDEUTET, entscheidet
# das Haus. Bei 93.042 Karteien ist "erlaubt" erst praktikabel, wenn jemand sie
# gepflegt hat — sonst geht gar nichts hinaus. Deshalb beide Richtungen.
_mit_kennzeichen = json.loads(json.dumps(kandidaten))
_mit_kennzeichen[0]["erechnung_kennzeichen"] = "X"
_echt_k2 = opera.kandidaten
opera.kandidaten = lambda cfg, tage=30: json.loads(json.dumps(_mit_kennzeichen))
opera.empfaenger = _empfaenger_stub
try:
    for _bedeutung, _drin in (("schliesst_aus", False), ("erlaubt", True)):
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen")
        _cfg_k = json.loads(json.dumps(cfg))
        _cfg_k["property"]["udf_erechnung"] = "UDFC05"
        _cfg_k["property"]["udf_erechnung_bedeutung"] = _bedeutung
        ablauf.einlesen(_cfg_k, tage=30)
        _da = 900001 in {r["bill_no"] for r in store.liste()}
        pruefe(_da is _drin,
               f"'{_bedeutung}': die gekennzeichnete Kartei ist "
               f"{'dabei' if _da else 'draussen'}")
    # Ohne Feldnamen faellt die Stufe weg — die Auswahl gilt wie bisher.
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen")
    _cfg_k = json.loads(json.dumps(cfg))
    _cfg_k["property"]["udf_erechnung"] = ""
    ablauf.einlesen(_cfg_k, tage=30)
    pruefe(900001 in {r["bill_no"] for r in store.liste()},
           "ohne Feldnamen wird das Kennzeichen gar nicht erst betrachtet")
    # Und der Spaltenname geht nur nach Positivliste in die Abfrage.
    _sql_roh = (BASE / "sql" / "opera" / "invoice_list.sql").read_text(encoding="utf-8")
    pruefe("n.UDFC05 AS erechnung_kennzeichen" in opera._mit_udf(_sql_roh, "UDFC05"),
           "ein erlaubtes Feld wird eingesetzt")
    pruefe("NULL AS erechnung_kennzeichen" in opera._mit_udf(_sql_roh, "UDFC99; DROP--"),
           "ein unerlaubtes nicht — der Platzhalter bleibt stehen")
finally:
    opera.kandidaten, opera.empfaenger = _echt_k2, _echt_empf
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen")

faellig = [r["bill_no"] for r in store.faellige(50)]
pruefe(900002 not in faellig and 900006 not in faellig,
       "Pruefungsfaelle werden von der Automatik nie aufgegriffen")
with store.verbindung() as con:
    con.execute("DELETE FROM rechnungen")

print("6a) Handbuch in der Oberflaeche")
from app import markdown as md
for datei in ("HANDBUCH.md", "INSTALLATION.md"):
    quelle = (BASE / datei).read_text(encoding="utf-8")
    html_text, verzeichnis = md.rendern(quelle)
    pruefe(len(verzeichnis) >= 8, f"{datei}: Inhaltsverzeichnis mit {len(verzeichnis)} Eintraegen")
    pruefe("<table>" in html_text, f"{datei}: Tabellen werden dargestellt")
    pruefe("|---" not in html_text and "**" not in html_text,
           f"{datei}: keine unverarbeiteten Markdown-Reste")
pruefe("&lt;script&gt;" in md.rendern("<script>alert(1)</script>")[0],
       "HTML in der Quelle wird entschaerft")
# Auszeichnung ueber einen Zeilenumbruch hinweg: Markdown-Quellen sind
# umbrochen, und eine je Zeile verarbeitete Liste zerreisst **fett** in zwei
# Haelften, von denen keine ein vollstaendiges Paar ergibt.
umbruch, _ = md.rendern("- Anfang **ueber zwei\n  Zeilen** Ende\n- zweiter Punkt")
pruefe("<strong>ueber zwei Zeilen</strong>" in umbruch,
       "Auszeichnung ueber einen Zeilenumbruch wird zusammengefuehrt")
pruefe(umbruch.count("<li>") == 2, "die Fortsetzungszeile bleibt Teil derselben Position")

print("6a2) Beide Plattformen")
import os, stat
for name in ("install/INSTALLIEREN.cmd", "install/INSTALLIEREN_OHNE_WINGET.cmd", "install/installieren.ps1", "install/dienst_einrichten.cmd",
             "install/dienst_entfernen.cmd", "run.cmd"):
    pruefe((BASE / name).exists(), f"Windows: {name} vorhanden")
for name in ("install/installieren.sh", "install/dienst_einrichten.sh",
             "install/dienst_entfernen.sh", "install/xrechnung.service", "run.sh"):
    pfad = BASE / name
    pruefe(pfad.exists(), f"Linux: {name} vorhanden")
    if pfad.exists() and name.endswith(".sh"):
        pruefe(bool(pfad.stat().st_mode & stat.S_IXUSR), f"Linux: {name} ist ausfuehrbar")
dienst = (BASE / "install/xrechnung.service").read_text(encoding="utf-8")
for platzhalter in ("@BASIS@", "@BENUTZER@", "@PORT@"):
    pruefe(platzhalter in dienst, f"systemd-Vorlage enthaelt {platzhalter}")
pruefe("Restart=always" in dienst, "systemd startet den Dienst nach einem Absturz neu")
# Java-Suche muss auf diesem System eine Antwort geben (Pfad oder None), nie krachen
java = validate.java_pfad({"validierung": {"java": "java"}})
pruefe(java is None or isinstance(java, str), f"Java-Suche laeuft auf {os.name}: {java or 'nicht gefunden'}")
pruefe("java.exe" not in (java or "") or os.name == "nt",
       "kein java.exe-Pfad auf einem Nicht-Windows-System")
# Ein gefundener Pfad beweist nicht, dass Java laeuft — macOS liefert einen
# Platzhalter unter /usr/bin/java. Die Probe muss das auseinanderhalten.
if java:
    version = validate.java_laeuft(java)
    pruefe(version is None or isinstance(version, str),
           f"Java-Startprobe: {version or 'startet nicht (Platzhalter)'}")
pruefe(validate.java_laeuft("/gibt/es/nicht/java") is None,
       "nicht vorhandenes Java wird als nicht lauffaehig erkannt")

# Ein Java 8 startet, laeuft aber den Validator nicht. Auf einem Windows-Server
# lag genau das im Pfad, und der Installer meldete es als in Ordnung.
for _zeile, _haupt in (('java version "1.8.0_431"', 8), ('openjdk version "11.0.2" 2019-01-15', 11),
                       ('openjdk version "21.0.4" 2024-07-16 LTS', 21), ('openjdk version "25" 2025-09-16', 25),
                       ("Java", None)):
    pruefe(validate.java_hauptversion(_zeile) == _haupt,
           f"Java-Hauptversion aus {_zeile!r}: {_haupt}")
_alt_java = validate._java_versionen.copy()
try:
    _java8 = _json.loads(_json.dumps(cfg))
    _java8["validierung"] = dict(_java8.get("validierung") or {}, java=sys.executable)
    validate._java_versionen[sys.executable] = 'java version "1.8.0_431"'
    pruefe(any("zu alt" in m for m in validate.zustand(_java8)["fehlt"]),
           "ein Java 8 meldet der Validator als zu alt statt als einsatzbereit")
finally:
    validate._java_versionen.clear(); validate._java_versionen.update(_alt_java)

print("6a3) Version und CHANGELOG")
import re as _re_v
sys.path.insert(0, str(BASE / "tools"))
import versionshinweise as _vh
_version = (BASE / "VERSION").read_text(encoding="utf-8").strip()
pruefe(_re_v.fullmatch(r"\d+\.\d+\.\d+", _version) is not None,
       f"VERSION hat die Form Haupt.Neben.Korrektur ({_version})")
_abschn = _vh.abschnitte((BASE / "CHANGELOG.md").read_text(encoding="utf-8"))
pruefe(bool(_abschn) and _abschn[0][0] == _version and _abschn[0][1],
       f"der oberste Abschnitt in CHANGELOG.md ist die Version aus VERSION "
       f"({_abschn[0][0] if _abschn else '-'} / {_version})")
pruefe(_vh.hinweise("v" + _version) == _abschn[0][1] if _abschn else False,
       "die Release-Hinweise finden den Abschnitt auch mit 'v' davor")
_probe = "## [2.0.0] – x\nNeu\n\n## Nicht nummeriert\nweg\n## [1.9.1] – y\nAlt\n"
pruefe(_vh.hinweise("2.0.0", _probe) == "Neu" and _vh.hinweise("1.9.1", _probe) == "Alt"
       and _vh.hinweise("1.9.0", _probe) is None,
       "ein Abschnitt endet am naechsten, eine fehlende Version ergibt nichts")
_wf = (BASE / ".github/workflows/release.yml").read_text(encoding="utf-8")
pruefe("tags:" in _wf and "VERSION" in _wf and "versionshinweise.py" in _wf
       and "gh release create" in _wf,
       "zu jedem Tag legt der Workflow ein Release an, nach Abgleich mit VERSION")
pruefe("CHANGELOG.md" in updater.PROGRAMM, "CHANGELOG.md kommt mit jeder Aktualisierung mit")

print("6b) Validierung und Aktualisierung")
z = validate.zustand(cfg)
pruefe("bereit" in z and isinstance(z["fehlt"], list), "Validator meldet seinen Zustand")
# Die Voraussetzung setzt der Test selbst. Vorher stand hier schlicht
# `not z["bereit"]` — das war nur auf einem Rechner gruen, auf dem der
# Validator FEHLT, also auf dem Entwicklungsrechner. Auf jeder korrekt
# eingerichteten Anlage war es rot, und ein zustand(), das faelschlich immer
# False meldet, waere unentdeckt geblieben.
_ohne = _json.loads(_json.dumps(cfg))
_ohne["validierung"] = dict(_ohne.get("validierung") or {},
                            jar=str(BASE / "gibt-es-nicht" / "validator.jar"),
                            szenarien=str(BASE / "gibt-es-nicht" / "szenarien.xml"))
_z_ohne = validate.zustand(_ohne)
pruefe(not _z_ohne["bereit"], "ohne installiertes JAR meldet er sich als nicht einsatzbereit")
pruefe(any("gibt-es-nicht" in m or "jar" in m.lower() for m in _z_ohne["fehlt"]),
       f"und nennt, was fehlt: {_z_ohne['fehlt']}")
if z["bereit"]:
    print(f"  ---  auf dieser Anlage ist der Validator eingerichtet: {z.get('jar')}")

# Der Daemon spart den Regelaufbau (rund zwoelf Sekunden je Rechnung). Er darf
# aber nie zur Bedingung werden: Laeuft er nicht, muss der Einzelaufruf
# uebernehmen. Geprueft wird deshalb der Rueckfall, nicht der Gutfall — den
# kann nur eine Anlage mit installiertem Validator zeigen.
pruefe(validate.daemon_zustand()["laeuft"] is False,
       "ohne gestarteten Daemon meldet er sich als nicht laufend")
_kaputt = dict(z, java=str(BASE / "gibt-es-nicht" / "java"), jar="/nichts.jar",
               szenarien=str(BASE / "gibt-es-nicht" / "scenarios.xml"))
pruefe(validate._daemon_starten(_kaputt, wartezeit=3) == 0,
       "ein Daemon, der sich nicht starten laesst, meldet 0 statt zu blockieren")
pruefe(validate._ueber_daemon(_kaputt, b"<x/>") is None,
       "und der Aufrufer bekommt None — Zeichen, den Einzelaufruf zu nehmen")
pruefe(validate.daemon_zustand()["laeuft"] is False,
       "der fehlgeschlagene Start hinterlaesst keinen halben Zustand")
validate.daemon_stoppen()   # darf auch ohne laufenden Daemon nicht werfen

# Der GUTFALL, ohne Java: ein Schein-Daemon, der antwortet wie der echte.
# Vorher prueste dieser Block nur den Rueckfall — und genau deshalb blieb ein
# Absturz unentdeckt, der JEDE Rechnung ueber den Daemon-Weg getroffen haette:
# etree.fromstring() liefert ein Element, _bericht_auswerten() ruft aber
# getroot() auf, das nur ein Baum hat. Ein Test, der nur prueft, dass der
# schnelle Weg NICHT genommen wird, sagt nichts ueber den schnellen Weg.
import http.server as _hs
import threading as _th

_ANGENOMMEN = b"""<?xml version="1.0" encoding="UTF-8"?>
<report xmlns="http://www.xoev.de/de/validator/varl/1" valid="true">
  <message level="warning" code="PEPPOL-EN16931-R120">Menge mal Preis</message>
</report>"""
_ABGELEHNT = b"""<?xml version="1.0" encoding="UTF-8"?>
<report xmlns="http://www.xoev.de/de/validator/varl/1" valid="false">
  <message level="error" code="PEPPOL-EN16931-R010">BT-49 fehlt</message>
</report>"""


class _ScheinDaemon(_hs.BaseHTTPRequestHandler):
    def do_POST(self):
        koerper = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        # Der echte Daemon signalisiert das Urteil ueber den HTTP-Status und
        # legt den Bericht in BEIDEN Faellen in den Koerper.
        abgelehnt = b"ABLEHNEN" in koerper
        antwort = _ABGELEHNT if abgelehnt else _ANGENOMMEN
        self.send_response(406 if abgelehnt else 200)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(antwort)))
        self.end_headers()
        self.wfile.write(antwort)

    def log_message(self, *_):
        pass


_server = _hs.HTTPServer(("127.0.0.1", 0), _ScheinDaemon)
_th.Thread(target=_server.serve_forever, daemon=True).start()
_port = _server.server_address[1]
try:
    _roh = validate.anfrage_an_daemon(_port, b"<Invoice/>")
    pruefe(_roh is not None and b"valid=" in _roh, "der Daemon-Weg holt einen Bericht ab")
    from lxml import etree as _et
    _f, _w = validate._bericht_auswerten(_et.ElementTree(_et.fromstring(_roh)))
    pruefe(_f == [] and any("R120" in x for x in _w),
           f"angenommene Rechnung: keine Fehler, die Warnung bleibt erhalten ({_f}, {_w})")
    # HTTP 406 ist das Urteil "abgelehnt", nicht ein Fehler des Weges. Wer nur
    # 200 gelten laesst, schickt jede abgelehnte Rechnung in den langsamen
    # Einzelaufruf — und merkt es nie, weil das Ergebnis stimmt.
    _roh = validate.anfrage_an_daemon(_port, b"<Invoice>ABLEHNEN</Invoice>")
    pruefe(_roh is not None and b'valid="false"' in _roh,
           "auch bei HTTP 406 kommt der Bericht durch, nicht der Rueckfall")
    _f, _w = validate._bericht_auswerten(_et.ElementTree(_et.fromstring(_roh)))
    pruefe(any("R010" in x for x in _f), f"abgelehnte Rechnung nennt ihren Grund ({_f})")
    # Regelwerk 2026-08-31: valid="false" schon bei einer Warnung, die
    # Annahmeempfehlung sagt aber "accept". Gilt die Empfehlung nicht, wird
    # jede Rechnung mit Warnung abgelehnt — ohne genannten Grund.
    _R = "http://www.xoev.de/de/validator/varl/1"
    _f, _w = validate._bericht_auswerten(_et.ElementTree(_et.fromstring(f"""
<rep:report xmlns:rep="{_R}" valid="false">
  <rep:message level="warning" code="BR-DE-21">Hinweis</rep:message>
  <rep:assessment><rep:accept><rep:explanation/></rep:accept></rep:assessment>
</rep:report>""".strip().encode())))
    pruefe(_f == [] and any("BR-DE-21" in x for x in _w),
           f"valid=false mit rep:accept und nur Warnungen gilt als angenommen ({_f}, {_w})")
    _f, _w = validate._bericht_auswerten(_et.ElementTree(_et.fromstring(f"""
<rep:report xmlns:rep="{_R}" valid="true">
  <rep:assessment><rep:reject><rep:explanation/></rep:reject></rep:assessment>
</rep:report>""".strip().encode())))
    pruefe(len(_f) == 1 and "keinen Grund" in _f[0],
           f"rep:reject sperrt auch bei valid=true und nennt einen Sammelfehler ({_f})")
finally:
    _server.shutdown()
    # server_close() nicht vergessen: Ohne das bleibt der lauschende Socket
    # offen, die naechste Anfrage wird angenommen und nie beantwortet — der
    # Test lief in den 120-Sekunden-Zeitablauf.
    _server.server_close()
# Und ein Port, auf dem nichts lauscht, gibt sauber None zurueck.
pruefe(validate.anfrage_an_daemon(_port, b"<x/>") is None,
       "ein toter Port fuehrt zum Rueckfall, nicht zum Abbruch")

# Der Weg, den die Anwendung wirklich geht — pruefen_ausfuehrlich() mit
# antwortendem Daemon. Die Pruefungen oben werten den Bericht selbst aus und
# haetten den Absturz NICHT gefunden: Er lag darin, wie validate.py das
# Ergebnis weiterreicht, nicht darin, wie es ausgewertet wird.
_echt_daemon, _echt_zustand = validate._ueber_daemon, validate.zustand
validate._ueber_daemon = lambda z, xml: _ABGELEHNT if b"ABLEHNEN" in xml else _ANGENOMMEN
validate.zustand = lambda cfg: {"bereit": True, "fehlt": [], "java": "java",
                                "jar": "x.jar", "szenarien": "s.xml"}
try:
    _cfg_d = json.loads(json.dumps(cfg))
    _cfg_d["validierung"]["daemon"] = True
    _f, _w = validate.pruefen_ausfuehrlich(_cfg_d, b"<Invoice/>")
    pruefe(_f == [] and any("R120" in x for x in _w),
           f"ueber den Daemon: angenommen, mit Warnung ({_f}, {_w})")
    _f, _w = validate.pruefen_ausfuehrlich(_cfg_d, b"<Invoice>ABLEHNEN</Invoice>")
    pruefe(any("R010" in x for x in _f),
           f"ueber den Daemon: abgelehnt, mit Grund ({_f})")
    pruefe(validate.pruefen(_cfg_d, b"<Invoice/>") == [],
           "und pruefen() liefert weiterhin nur die Fehler")
    # Ein unerwarteter Fehler im Validator darf die Erzeugung nicht
    # abbrechen — aber auch nicht durchgehen. Genau das war der Absturz:
    # Er lief bis zum Aufrufer durch und riss die ganze Erzeugung mit.
    validate._ueber_daemon = lambda z, xml: (_ for _ in ()).throw(
        AttributeError("'_Element' object has no attribute 'getroot'"))
    from app import ablauf as _abl
    _echt_rd = _abl.rechnungsdaten
    _abl.rechnungsdaten = lambda cfg, bill_no: json.loads(json.dumps(rechnung))
    try:
        _cfg_d["validierung"]["aktiv"] = True
        _, _, _h = _abl.xml_erzeugen(_cfg_d, 1400003)
        pruefe(any("unerwarteter Fehler" in x for x in _h),
               f"ein Absturz im Validator sperrt den Versand, statt alles mitzureissen ({_h})")
    except Exception as e:
        pruefe(False, f"ein Absturz im Validator reisst die Erzeugung mit: {e!r}")
    finally:
        _abl.rechnungsdaten = _echt_rd
finally:
    validate._ueber_daemon, validate.zustand = _echt_daemon, _echt_zustand
pruefe(updater.version() != "", f"Version gelesen: {updater.version()}")
p_update = updater.pruefen({"update": {"aktiv": False}})
pruefe(p_update["moeglich"] is False, "abgeschaltete Aktualisierung meldet sich als abgeschaltet")

# Der Austausch laeuft Bereich fuer Bereich: loeschen, neu schreiben, naechster.
# Scheitert er in der Mitte, ist die Installation halb ersetzt und es gibt
# keinen Rueckweg. Auf dem Server ist genau das passiert — der Dienst durfte im
# Programmverzeichnis nicht schreiben. Deshalb wird VOR dem ersten Loeschen
# gefragt.
if not _als_root:
    _gesperrt = BASE / "data" / "nur_lesen_test"
    _gesperrt.mkdir(parents=True, exist_ok=True)
    _os.chmod(_gesperrt, 0o555)
    try:
        _echt_base = updater.BASE
        updater.BASE = _gesperrt
        pruefe(updater.schreibrechte_pruefen() != [],
               "ein nicht beschreibbares Programmverzeichnis wird erkannt")
        updater.BASE = _echt_base
        pruefe(updater.schreibrechte_pruefen() == [],
               "und ein beschreibbares nicht faelschlich beanstandet")
    finally:
        updater.BASE = _echt_base
        _os.chmod(_gesperrt, 0o755)
        _gesperrt.rmdir()
else:
    print("  ---  uebersprungen: als root greifen Dateirechte nicht")

# Der Quellverweis: Die systemd-Unit muss gegen config/app.json GEWINNEN.
# Auf dem Server ist das nicht zu beobachten, weil beide dasselbe Repository
# nennen — dort waere der Vorrang nur behauptet. Hier stehen sie deshalb
# absichtlich gegeneinander.
_cfg_q = json.loads(json.dumps(cfg))
_cfg_q["update"] = dict(_cfg_q.get("update") or {},
                        repo="aus/app-json", zweig="aus-app-json")
for _var in ("XRECHNUNG_UPDATE_REPO", "XRECHNUNG_UPDATE_ZWEIG"):
    os.environ.pop(_var, None)
_repo, _zweig, _fest = updater.quelle(_cfg_q)
pruefe((_repo, _zweig, _fest) == ("aus/app-json", "aus-app-json", False),
       f"ohne Unit-Vorgabe gilt app.json ({_repo}, {_zweig}, festgenagelt={_fest})")
os.environ["XRECHNUNG_UPDATE_REPO"] = "aus/der-unit"
os.environ["XRECHNUNG_UPDATE_ZWEIG"] = "aus-der-unit"
try:
    _repo, _zweig, _fest = updater.quelle(_cfg_q)
    pruefe((_repo, _zweig) == ("aus/der-unit", "aus-der-unit"),
           f"die Unit gewinnt gegen app.json ({_repo}, {_zweig})")
    pruefe(_fest is True, "und die Oberflaeche erfaehrt, dass sie festgenagelt ist")
    # Ein uebernommener Dienst koennte app.json schreiben — das darf folgenlos
    # bleiben. Genau dafuer steht der Zeiger in der root-eigenen Unit.
    _cfg_q["update"]["repo"] = "angreifer/boeses-repo"
    pruefe(updater.quelle(_cfg_q)[0] == "aus/der-unit",
           "ein veraenderter Eintrag in app.json bleibt wirkungslos")
finally:
    for _var in ("XRECHNUNG_UPDATE_REPO", "XRECHNUNG_UPDATE_ZWEIG"):
        os.environ.pop(_var, None)

# --- Freigaben: umschalten, aufraeumen, zurueckgehen ----------------------
# Der Umschalter ist der einzige Schritt, der die laufende Installation
# beruehrt. Geprueft wird deshalb genau das: dass er in EINEM Schritt passiert
# und dass das Aufraeumen nie das loescht, worauf 'aktuell' zeigt.
_fr_basis = _sandkasten / "programm"
_echt_dirs = (updater.PROGRAMM_DIR, updater.FREIGABEN, updater.AKTUELL)
updater.PROGRAMM_DIR = _fr_basis
updater.FREIGABEN = _fr_basis / "freigaben"
updater.AKTUELL = _fr_basis / "aktuell"
try:
    updater.FREIGABEN.mkdir(parents=True, exist_ok=True)
    for _name in ("20260908-100000-aaaaaaaa", "20260909-100000-bbbbbbbb",
                  "20260910-100000-cccccccc", "20260910-110000-dddddddd"):
        (updater.FREIGABEN / _name).mkdir()
        (updater.FREIGABEN / _name / "VERSION").write_text(_name, encoding="utf-8")
    pruefe(updater.freigabenbetrieb(), "der Freigabenbetrieb wird erkannt")
    _neueste = updater.freigaben()[0]
    updater.umschalten(_neueste)
    pruefe(updater.AKTUELL.is_symlink(), "'aktuell' ist ein Symlink")
    pruefe(updater.AKTUELL.resolve().name == _neueste.name,
           f"und zeigt auf die neueste Freigabe ({updater.AKTUELL.resolve().name})")
    # Zweimal umschalten muss gehen — beim zweiten Mal liegt der Symlink schon da.
    updater.umschalten(updater.freigaben()[1])
    pruefe(updater.AKTUELL.resolve().name == "20260910-100000-cccccccc",
           "erneutes Umschalten ersetzt den Symlink, statt daran zu scheitern")
    pruefe(not (updater.AKTUELL.with_name("aktuell.neu")).exists(),
           "und laesst keinen Hilfsnamen liegen")
    # Aufraeumen: die aktive Freigabe ist aelter als die neueste. Sie zu
    # loeschen hiesse, dem laufenden Dienst den Boden wegzuziehen.
    _weg = updater.aufraeumen(behalten=2)
    _uebrig = {f.name for f in updater.freigaben()}
    pruefe("20260910-100000-cccccccc" in _uebrig,
           f"die laufende Freigabe bleibt, auch wenn sie alt ist ({sorted(_uebrig)})")
    pruefe("20260908-100000-aaaaaaaa" not in _uebrig,
           f"die aelteste wird entfernt ({_weg})")
    # Zurueckgehen: der Verweis wandert, nichts wird kopiert.
    # Der Weg, den die Oberflaeche nimmt. Auf dem Produktivserver wurde er
    # bewusst NICHT ausgeloest — zurueckzurollen, nur um zu sehen ob es geht,
    # ist dort der falsche Ort. Also hier.
    # Zurueckgesetzt wird auf die Freigabe VOR der laufenden. Vorher nahm
    # zuruecksetzen() ohne Namen die neueste — von der aeltesten aus ging es
    # damit nach VORN, obwohl der Knopf "zurueck" heisst.
    updater.umschalten(updater.FREIGABEN / "20260910-110000-dddddddd")
    _vorher = updater.AKTUELL.resolve().name
    _meldung = updater.zuruecksetzen()
    pruefe(updater.AKTUELL.resolve().name == "20260910-100000-cccccccc",
           f"Zurücksetzen hängt den Verweis auf die vorherige Freigabe ({_meldung})")
    pruefe(all((updater.FREIGABEN / f).exists() for f in _uebrig),
           "und laesst alle Freigaben stehen — es wird nichts zurueckkopiert")
    # DER FALL, FUER DEN DER RUECKWEG GEBAUT IST: Nach dem Zuruecksetzen muss
    # sich wieder nach vorn kommen lassen. Vorher schrieb nur anwenden() den
    # Stand — nach einem Zuruecksetzen stand dort weiterhin die NEUERE Freigabe,
    # pruefen() verglich die Spitze dagegen und meldete "Bereits aktuell". Wer
    # zurueckgegangen war, kam ueber die Oberflaeche nicht wieder heraus.
    # Verzeichnisname und Kennung muessen zusammenpassen — sonst prueft der
    # verkuerzte Vergleich unten etwas anderes, als er zu pruefen scheint.
    _voll_a = "cccccccc" + "1" * 32
    _voll_b = "dddddddd" + "2" * 32
    for _f, _sha in ((updater.FREIGABEN / "20260910-100000-cccccccc", _voll_a),
                     (updater.FREIGABEN / "20260910-110000-dddddddd", _voll_b)):
        (_f / updater.FREIGABE_STAND).write_text(
            json.dumps({"sha": _sha, "datum": "", "eingespielt": ""}), encoding="utf-8")
    updater.umschalten(updater.FREIGABEN / "20260910-110000-dddddddd")
    pruefe(updater.stand().get("sha") == _voll_b,
           f"der Stand kommt aus der laufenden Freigabe ({updater.stand().get('sha', '')[:8]})")
    updater.zuruecksetzen()
    pruefe(updater.stand().get("sha") == _voll_a,
           "und wandert beim Zuruecksetzen mit — ohne dass jemand ihn nachfuehrt")
    # Damit meldet pruefen() die neuere Fassung wieder als verfuegbar.
    _echt_anfrage = updater._anfrage
    updater._anfrage = lambda url, token="", roh=False: {
        "sha": _voll_b, "commit": {"author": {"date": "2026-09-10"}, "message": "neu"}}
    try:
        _p = updater.pruefen({"update": {"aktiv": True, "repo": "a/b", "zweig": "main"}})
        pruefe(_p["moeglich"] is True,
               f"nach dem Zuruecksetzen laesst sich wieder nach vorn ({_p['text']})")
        updater.umschalten(updater.FREIGABEN / "20260910-110000-dddddddd")
        _p = updater.pruefen({"update": {"aktiv": True, "repo": "a/b", "zweig": "main"}})
        pruefe(_p["moeglich"] is False,
               f"und auf dem neuesten Stand meldet er 'bereits aktuell' ({_p['text']})")
        # Eine Freigabe ohne eigenen Vermerk: der Verzeichnisname reicht.
        (updater.FREIGABEN / "20260910-110000-dddddddd" / updater.FREIGABE_STAND).unlink()
        pruefe(updater.stand().get("sha") == "dddddddd",
               f"ohne Vermerk liefert der Verzeichnisname die Kennung ({updater.stand()})")
        _p = updater.pruefen({"update": {"aktiv": True, "repo": "a/b", "zweig": "main"}})
        pruefe(_p["moeglich"] is False,
               "und der verkuerzte Wert gilt trotzdem als derselbe Stand")
        # Anzeige und Entscheidung muessen aus DERSELBEN Rechnung kommen.
        # Vorher verglich der Text exakt und moeglich praefixbewusst: Bei einer
        # Freigabe ohne eigenen Vermerk meldete die Oberflaeche "Neuer Stand
        # verfuegbar" und weigerte sich zugleich, ihn einzuspielen.
        pruefe(_p["text"] == "Bereits aktuell",
               f"und die Meldung sagt dasselbe wie der Knopf ({_p['text']})")
        (updater.FREIGABEN / "20260910-110000-dddddddd" / updater.FREIGABE_STAND
         ).write_text(json.dumps({"sha": _voll_b}), encoding="utf-8")
        _p = updater.pruefen({"update": {"aktiv": True, "repo": "a/b", "zweig": "main"}})
        pruefe(_p["text"] == "Bereits aktuell" and _p["moeglich"] is False,
               "mit Vermerk ebenso")
        updater.umschalten(updater.FREIGABEN / "20260910-100000-cccccccc")
        _p = updater.pruefen({"update": {"aktiv": True, "repo": "a/b", "zweig": "main"}})
        pruefe(_p["moeglich"] is True and _p["text"] == "Neuer Stand verfügbar",
               f"und auf einem aelteren Stand sagen beide, dass es etwas gibt ({_p['text']})")
    finally:
        updater._anfrage = _echt_anfrage

    # Auf der aeltesten Freigabe gibt es nichts mehr davor: Das sagt die
    # Meldung, und der Verweis bleibt, wo er ist. Vorher sprang er nach vorn.
    updater.umschalten(updater.FREIGABEN / "20260910-100000-cccccccc")
    _nach_erstem = updater.AKTUELL.resolve().name
    _m2 = updater.zuruecksetzen()
    pruefe(updater.AKTUELL.resolve().name == _nach_erstem and "keine frühere" in _m2,
           f"auf der aeltesten Freigabe bleibt der Verweis stehen ({_m2})")
    # Auf eine bestimmte Freigabe zeigen — und ein Fehlgriff bleibt folgenlos.
    _ziel = sorted(_uebrig)[0]
    updater.zuruecksetzen(_ziel)
    pruefe(updater.AKTUELL.resolve().name == _ziel,
           f"eine benannte Freigabe laesst sich ansteuern ({_ziel})")
    _stand = updater.AKTUELL.resolve().name
    _m = updater.zuruecksetzen("gibt-es-nicht")
    pruefe("gibt es nicht" in _m and updater.AKTUELL.resolve().name == _stand,
           f"ein unbekannter Name aendert nichts ({_m})")
    # Der Name kommt aus einem Formular. 'ist ein Verzeichnis' genuegt als
    # Bedingung NICHT: '../../data/boese' erfuellt das auch, und data/ kann der
    # Dienst selbst befuellen. 'aktuell' haette dann auf selbst geschriebenen
    # Code gezeigt — neustartfest, ohne Token, ohne Repository.
    _ausbruch = _sandkasten / "data" / "boese"
    _ausbruch.mkdir(parents=True, exist_ok=True)
    for _versuch in ("../../data/boese", "../..", "/etc",
                     "20260910-100000-cccccccc/../../../data/boese"):
        _m = updater.zuruecksetzen(_versuch)
        pruefe(updater.AKTUELL.resolve().name == _stand,
               f"'{_versuch}' fuehrt nicht aus den Freigaben heraus ({_m[:40]})")
    # Und die Absicherung eine Ebene tiefer greift auch bei direktem Aufruf.
    try:
        updater.umschalten(_ausbruch)
        pruefe(False, "umschalten() nimmt ein Ziel ausserhalb der Freigaben an")
    except ValueError:
        pruefe(True, "umschalten() lehnt ein Ziel ausserhalb der Freigaben ab")
finally:
    updater.PROGRAMM_DIR, updater.FREIGABEN, updater.AKTUELL = _echt_dirs

# Shell-Skripte: eine Fehlerklasse, die 'bash -n' NICHT findet.
# Ein Heredoc in einer Kommandosubstitution vertraegt sich nicht mit einem
# '[[ ]] &&' davor — Bash schiebt beim erneuten Parsen das '|| true' hinter den
# Heredoc-Koerper. Der Syntaxfehler entsteht erst beim AUSFUEHREN, weil der
# Inhalt einer Substitution erst dann geparst wird. Genau das hat die
# Umstellung auf dem Server beim ersten Versuch abbrechen lassen.
import re as _re3
import shutil as _sh


def _heredoc_in_substitution(text: str) -> list[str]:
    """Zeilen, die eine Kommandosubstitution mit Heredoc UND einer
    Und/Oder-Verkettung mischen."""
    treffer = []
    for nr, zeile in enumerate(text.splitlines(), 1):
        if "$(" in zeile and "<<" in zeile and ("||" in zeile or "&&" in zeile):
            treffer.append(f"Zeile {nr}: {zeile.strip()[:90]}")
    return treffer


_kaputt = (
    'SHA="$( [[ -f x ]] && python3 - x <<\'PY\' 2>/dev/null || true\n'
    'print(1)\nPY\n)"')
pruefe(_heredoc_in_substitution(_kaputt) != [],
       "die Regel findet ein Heredoc in einer Substitution mit || davor")
pruefe(_heredoc_in_substitution('X="$(python3 - x <<\'PY\'\nprint(1)\nPY\n)"') == [],
       "und beanstandet die unkritische Form nicht")
for _skript in sorted((BASE / "install").glob("*.sh")) + [BASE / "run.sh"]:
    _befunde = _heredoc_in_substitution(_skript.read_text(encoding="utf-8"))
    pruefe(not _befunde, f"{_skript.name}: keine Heredocs in Substitutionen ({_befunde})")
# bash -n zusaetzlich — es findet zwar diese Klasse nicht, aber andere.
for _skript in sorted((BASE / "install").glob("*.sh")) + [BASE / "run.sh"]:
    _lauf = _sp.run(["bash", "-n", str(_skript)], capture_output=True, text=True)
    pruefe(_lauf.returncode == 0, f"{_skript.name}: bash -n sauber ({_lauf.stderr[:80]})")
if _sh.which("shellcheck"):
    for _skript in sorted((BASE / "install").glob("*.sh")) + [BASE / "run.sh"]:
        _lauf = _sp.run(["shellcheck", "-S", "error", str(_skript)],
                        capture_output=True, text=True)
        pruefe(_lauf.returncode == 0, f"{_skript.name}: shellcheck ohne Fehler")
else:
    print("  ---  shellcheck nicht installiert — es faende SC1009/SC1073 dieser Klasse")

# Startskripte im Freigabenbetrieb: Wer von Hand startet und dabei eine
# Rechnung erzeugt, schreibt sie sonst in die Freigabe — wo das Aufraeumen sie
# spaeter entfernt. Es traefe ausgerechnet den, der gerade sucht.
for _skript, _muster in (("run.sh", "programm/freigaben"),
                         ("run.cmd", "programm\\freigaben")):
    _inhalt = (BASE / _skript).read_text(encoding="utf-8", errors="replace")
    pruefe(_muster in _inhalt,
           f"{_skript} erkennt, ob es in einer Freigabe liegt")
    pruefe(all(v in _inhalt for v in ("XRECHNUNG_BASIS", "XRECHNUNG_CONFIG_DIR",
                                      "XRECHNUNG_DATEN_DIR", "XRECHNUNG_LOG_DIR")),
           f"{_skript} setzt dann alle vier Variablen")

# beispiele/ gehoert zum Programm — sonst faellt die Beleg-Probe der Umstellung
# lautlos aus, weil die Datei in der Freigabe fehlt.
pruefe("beispiele" in updater.PROGRAMM,
       "beispiele/ wird bei einer Aktualisierung mitgeliefert")
pruefe("beispiele" in (BASE / "install" / "umstellen_freigaben.sh").read_text(encoding="utf-8"),
       "und die Umstellung verschiebt es mit")

# Ein falscher Zweigname darf nicht als Berechtigungsproblem erscheinen.
# Bestehende Installationen tragen teils noch "master" — der Updater soll den
# richtigen Namen nennen, statt den Anwender den Token pruefen zu lassen.
import urllib.error as _ue
_echt = updater._anfrage
# GitHub antwortet auf einen unbekannten Zweig mit 422, nicht mit 404:
# der commits-Endpunkt behandelt den Zweig als Referenz. 404 kommt nur, wenn
# das Repository selbst nicht sichtbar ist. Deshalb wird HIER der echte
# Auslöser geprueft und nicht die eigene Annahme.
for _code, _grund in ((422, "unbekannte Referenz"), (404, "Rueckfall, falls GitHub sich aendert")):
    def _antwort(url, token="", roh=False, _c=_code):
        if "/commits/" in url:
            raise _ue.HTTPError(url, _c, "Fehler", {}, None)
        return {"default_branch": "main"}
    updater._anfrage = _antwort
    try:
        z = updater.pruefen({"update": {"aktiv": True, "repo": "ahornhotels/XRechnungOPERA",
                                        "zweig": "master", "token": "x"}})
    finally:
        updater._anfrage = _echt
    pruefe(z.get("zweig_falsch") is True and z.get("standardzweig") == "main",
           f"HTTP {_code} ({_grund}): falscher Zweig wird erkannt")
    pruefe("'main'" in z["text"] and "master" in z["text"],
           f"HTTP {_code}: die Meldung nennt beide Zweignamen")
# Und wenn das Repository selbst nicht lesbar ist, bleibt es beim Token-Hinweis
def _antwort_zu(url, token="", roh=False):
    raise _ue.HTTPError(url, 404, "Not Found", {}, None)
updater._anfrage = _antwort_zu
try:
    z2 = updater.pruefen({"update": {"aktiv": True, "repo": "ahornhotels/GibtEsNicht",
                                     "zweig": "main", "token": "x"}})
finally:
    updater._anfrage = _echt
pruefe(not z2.get("zweig_falsch") and "Token" in z2["text"],
       "unsichtbares Repository bleibt ein Berechtigungshinweis")
# Beide Fehler zugleich: falscher Zweig UND kein Token. Ohne Token ist das
# Repository unsichtbar, dann kann die Rueckfrage den Standardzweig gar nicht
# kennen — es muss der Berechtigungshinweis kommen. Der Anwender wird so
# zweimal hintereinander richtig gefuehrt statt einmal falsch.
updater._anfrage = _antwort_zu
try:
    z3 = updater.pruefen({"update": {"aktiv": True, "repo": "ahornhotels/XRechnungOPERA",
                                     "zweig": "master", "token": ""}})
finally:
    updater._anfrage = _echt
pruefe(not z3.get("zweig_falsch") and "privat" in z3["text"],
       "falscher Zweig ohne Token: erst die Berechtigung, dann der Zweig")

print("6c) Passwortwechsel")
auth.anlegen("wechsler", "AltesPasswort1", "ansehen")
pruefe(auth.passwort_aendern("wechsler", "falsch", "NeuesPasswort1") is not None,
       "falsches altes Passwort wird abgelehnt")
pruefe(auth.passwort_aendern("wechsler", "AltesPasswort1", "kurz") is not None,
       "zu kurzes neues Passwort wird abgelehnt")
pruefe(auth.passwort_aendern("wechsler", "AltesPasswort1", "NeuesPasswort1") is None,
       "Passwortwechsel gelingt")
pruefe(auth.anmelden("wechsler", "NeuesPasswort1", "127.0.0.1") is not None,
       "Anmeldung mit neuem Passwort")

print("6d) Zweite Blindkopie fuer City Ledger")
# Der eingetragene Mailserver: Name UND Port. Die Namensaufloesung allein
# reicht nicht — der Fall, der das ausgeloest hat, loeste sauber auf: Der Name
# zeigte auf einen Webserver, auf Port 25 antwortete nichts. Eine Pruefung, die
# nur nachschlaegt, haette "in Ordnung" gemeldet.
import socket as _so
_horcher = _so.socket()
_horcher.bind(("127.0.0.1", 0))
_horcher.listen(1)
_offen = _horcher.getsockname()[1]
try:
    pruefe(mailer.host_pruefen({"mail": {"smtp_host": "127.0.0.1", "smtp_port": _offen}}) == "",
           "ein antwortender Server wird nicht beanstandet")
finally:
    _horcher.close()
_zu = mailer.host_pruefen({"mail": {"smtp_host": "127.0.0.1", "smtp_port": _offen}}, 1)
pruefe("antwortet kein Mailserver" in _zu,
       f"ein aufloesbarer Name ohne Mailserver faellt auf ({_zu[:60]})")
pruefe("Port" in _zu and "587" in _zu, "und die Meldung nennt die ueblichen Ports")
_weg = mailer.host_pruefen({"mail": {"smtp_host": "kein-mailserver.invalid", "smtp_port": 25}}, 1)
pruefe("nicht auflösen" in _weg, f"ein unbekannter Name ebenfalls ({_weg[:50]})")
pruefe("kein Mailserver eingetragen" in mailer.host_pruefen({"mail": {"smtp_host": ""}}),
       "und ein leeres Feld wird benannt")
pruefe(mailer.host_pruefen({"mail": {"smtp_host": "127.0.0.1", "smtp_port": _offen}}, 1)
       != mailer.host_pruefen({"mail": {"smtp_host": "kein-mailserver.invalid"}}, 1),
       "die beiden Faelle werden unterschiedlich benannt, nicht nur beide gemeldet")

cfg_bcc = json.loads(json.dumps(cfg))
cfg_bcc["mail"]["bcc"] = "buchhaltung@beispiel.de"
cfg_bcc["mail"]["bcc_city_ledger"] = "debitoren@beispiel.de"
cfg_bcc["mail"]["erlaubte_empfaenger"] = ["@beispiel.de"]
pruefe(mailer.blindkopien(cfg_bcc, False) == ["buchhaltung@beispiel.de"],
       "ohne City Ledger geht nur die allgemeine Blindkopie mit")
pruefe(mailer.blindkopien(cfg_bcc, True) == ["buchhaltung@beispiel.de", "debitoren@beispiel.de"],
       "mit City Ledger gehen beide Blindkopien mit")
# Dieselbe Adresse in beiden Feldern darf die Mail nicht doppelt zustellen
cfg_gleich = json.loads(json.dumps(cfg_bcc))
cfg_gleich["mail"]["bcc_city_ledger"] = "Buchhaltung@Beispiel.de"
pruefe(mailer.blindkopien(cfg_gleich, True) == ["buchhaltung@beispiel.de"],
       "dieselbe Adresse in beiden Feldern wird nur einmal zugestellt")
# Leeres Feld heisst: keine zusaetzliche Kopie
cfg_leer = json.loads(json.dumps(cfg_bcc))
cfg_leer["mail"]["bcc_city_ledger"] = ""
pruefe(mailer.blindkopien(cfg_leer, True) == ["buchhaltung@beispiel.de"],
       "leeres Feld schaltet die zusaetzliche Blindkopie ab")
# Auch die Blindkopie geht durch die Whitelist
cfg_fremd = json.loads(json.dumps(cfg_bcc))
cfg_fremd["mail"]["bcc_city_ledger"] = "jemand@fremde-firma.de"
cfg_fremd["mail"]["aktiv"] = True   # Voraussetzung des Tests, nicht der Umgebung
try:
    mailer.senden(cfg_fremd, an="kunde@beispiel.de", bill_no=1, issuedate="2026-01-01",
                  xml=b"<x/>", xml_name="x.xml", city_ledger=True)
    pruefe(False, "eine Blindkopie ausserhalb der Liste wird abgelehnt")
except mailer.MailFehler as e:
    pruefe("Blindkopie" in str(e), "eine Blindkopie ausserhalb der Liste wird abgelehnt")

print("7) Oberflaeche")
from app.main import app
from app import main
# Je Installation ein eigenes Anmelde-Cookie: Zwei Installationen auf einem
# Rechner (je Hotelcode eine) melden sich sonst gegenseitig ab, Browser trennen
# Cookies nicht nach Port.
pruefe(main.SITZUNG_COOKIE.startswith("sitzung_") and len(main.SITZUNG_COOKIE) == 18,
       f"Anmelde-Cookie traegt eine Kennung der Installation ({main.SITZUNG_COOKIE})")
# Hotelcode: Der Verbindungstest sagt, welches Haus er bezeichnet, und nennt
# bei einem unbekannten die vorhandenen (Multiproperty).
_echt_abfrage_hc = main.db.abfrage
main.db.abfrage = lambda sql, parameter=None: (
    [{"resort": "NORD", "name": "Haus Nord"}, {"resort": "CRO", "name": "Zentrale"},
     {"resort": "SUED", "name": "Haus Sued"}] if "resort_liste.sql" in sql.splitlines()[0] else [])
try:
    _hc_ok = main.hotelcode_pruefen({"property": {"resort": "NORD"}, "datenbank": {}})
    _hc_falsch = main.hotelcode_pruefen({"property": {"resort": "IHRHAUS"}, "datenbank": {}})
finally:
    main.db.abfrage = _echt_abfrage_hc
pruefe("Haus Nord" in _hc_ok and "2 weitere" in _hc_ok and "ACHTUNG" not in _hc_ok,
       f"Verbindungstest nennt das Haus zum Hotelcode ({_hc_ok.strip()})")
pruefe("ACHTUNG" in _hc_falsch and "NORD (Haus Nord)" in _hc_falsch and "SUED" in _hc_falsch,
       f"ein unbekannter Hotelcode wird gemeldet, mit den vorhandenen ({_hc_falsch.strip()})")
# TestClient meldet sich sonst als Host "testclient" — der Netzfilter
# erwartet eine IP-Adresse, deshalb hier ausdruecklich 127.0.0.1.
with TestClient(app, client=("127.0.0.1", 50000)) as klient:
    pruefe(klient.get("/health").status_code == 200, "/health erreichbar")
    pruefe(klient.get("/", follow_redirects=False).status_code == 303, "ohne Anmeldung Umleitung")
    pruefe(klient.get("/login").status_code == 200, "Anmeldeseite laedt")
    _ico = klient.get("/favicon.ico")
    pruefe(_ico.status_code == 200 and _ico.content[:4] == b"\x00\x00\x01\x00"
           and klient.get("/static/favicon.svg").status_code == 200
           and 'href="/static/favicon.svg"' in klient.get("/login").text,
           "Symbol ohne Anmeldung abrufbar, ICO und SVG, im Kopf der Seiten verlinkt")
    antwort = klient.post("/login", data={"benutzer": "pruefer", "passwort": "Geheim!123"},
                          follow_redirects=False)
    pruefe(antwort.status_code == 303 and main.SITZUNG_COOKIE in antwort.cookies, "Anmeldung setzt Sitzung")
    for pfad in ("/", "/protokoll", "/konfiguration", "/benutzer", "/?status=neu",
                 "/hilfe", "/hilfe/installation"):
        seite = klient.get(pfad)
        pruefe(seite.status_code == 200, f"{pfad} laedt")
    # Die Konfigurationsseite muss die GESPEICHERTEN Werte auch anzeigen.
    # In Jinja trifft die Punktschreibweise zuerst Attribute — cfg.update ist
    # die dict-Methode update(), nicht der Abschnitt. Das rendert leer, und
    # weil das Formular den Leerstring zuruecksendet, loescht das naechste
    # Speichern die Angaben. Deshalb wird hier auf den Inhalt geprueft.
    seite = klient.get("/konfiguration")
    # Verglichen wird gegen die JETZT gueltige Konfiguration, nicht gegen die
    # beim Start eingelesene: Dazwischen liegen Pruefungen, die schreiben.
    # Vorher stand hier das cfg von ganz oben — die Pruefung verglich damit
    # einen veralteten Stand und wurde rot, sobald irgendwo anders ein Wert
    # geaendert wurde. Rot, ohne dass an der Seite etwas falsch war.
    _jetzt = config.laden()
    for wert, was in ((_jetzt["update"]["repo"], "Repository"),
                      (_jetzt["update"]["zweig"], "Zweig"),
                      (_jetzt["property"]["resort"], "Resort"),
                      (_jetzt["mail"]["betreff"][:20], "Mailbetreff")):
        pruefe(wert in seite.text, f"die Konfigurationsseite zeigt den {was} an")
    # Kein Geheimnis darf in einer ausgelieferten Seite stehen. Der Fall ist
    # real aufgetreten: Der Update-Token fehlte in GEHEIM und wurde, sobald die
    # Anzeige repariert war, vollstaendig im HTML ausgegeben — ein Fehler hatte
    # den anderen verdeckt.
    from app.config import GEHEIM as _geheim
    _roh = _json.loads((config.CONFIG_DIR / "app.json").read_text(encoding="utf-8"))
    marker = {"datenbank": "GEHEIMES-DB-PASSWORT", "mail": "GEHEIMES-SMTP-PASSWORT",
              "update": "GEHEIMER-TOKEN-1234567890"}
    for sektion, feld in _geheim:
        _roh.setdefault(sektion, {})[feld] = marker[sektion]
    (config.CONFIG_DIR / "app.json").write_text(_json.dumps(_roh, indent=2), encoding="utf-8")
    config.laden()          # verschluesselt die Klartextwerte einmalig
    for pfad in ("/konfiguration", "/", "/benutzer", "/protokoll"):
        seite = klient.get(pfad)
        for sektion, feld in _geheim:
            pruefe(marker[sektion] not in seite.text,
                   f"{pfad}: {sektion}.{feld} steht nicht im HTML")
    gespeichert = _json.loads((config.CONFIG_DIR / "app.json").read_text(encoding="utf-8"))
    for sektion, feld in _geheim:
        pruefe(gespeichert[sektion][feld].startswith("enc:"),
               f"{sektion}.{feld} liegt verschluesselt in der Datei")

    # Ein NEU eingetragener Token muss sofort verschluesselt in der Datei
    # landen — nicht erst beim naechsten Start. Sonst laege er bis zum
    # Neustart im Klartext, und genau das war der Fehler.
    # Tooltips: je Feld der Seite eine Erklaerung, gelesen aus
    # docs/15_EINSTELLUNGEN.md — keine zweite Fassung in der Oberflaeche.
    from app import einstellungen as _einst
    _erkl = _einst.erklaerungen()
    _kseite = klient.get("/konfiguration").text
    _felder = set(_re0.findall(r'name="([a-z_]+\.[a-z_]+)"', _kseite))
    pruefe(_felder and not (_felder - set(_erkl)),
           f"jede Einstellung der Seite hat eine Erklaerung im Dokument ({sorted(_felder - set(_erkl))})")
    pruefe(_kseite.count('class="tipp"') == len(_felder),
           f"und jede bekommt ihren Tooltip ({_kseite.count('class=\"tipp\"')} von {len(_felder)})")
    pruefe(not [t for t in _erkl.values() if "**" in t or "`" in t],
           "die Tooltips sind schlichter Text, ohne Markdown")
    pruefe("Blindkopie bei jeder verschickten Rechnung" in _kseite,
           "der Text steht tatsaechlich auf der Seite")
    # Der Weg von BT-10 steht auf der Seite, in DERSELBEN Reihenfolge wie in
    # der Abfrage. Aendert sich die Kette, faellt die Liste hier auf.
    _weg = _kseite[_kseite.index("So wird BT-10 gefüllt"):]
    _weg = _weg[:_weg.index("</ol>")]
    _stufen = ["Von Hand", "FOLIO_TEXT1", "<strong>Leitweg-ID</strong>", "Vereinbarte Referenz",
               "EXTERNAL_REFERENCE", "CUSTOM_REFERENCE", "Ersatzwert"]
    pruefe(all(s in _weg for s in _stufen)
           and [_weg.index(s) for s in _stufen] == sorted(_weg.index(s) for s in _stufen),
           "die Konfiguration zeigt den Weg von BT-10 in der Reihenfolge der Kette")
    _ksql = (BASE / "sql" / "opera" / "invoice_header.sql").read_text(encoding="utf-8")
    _ksql = "\n".join(z.split("--")[0] for z in
                      _ksql[_ksql.index("COALESCE("):_ksql.index("AS buyerreference")].splitlines())
    _sqlstufen = ["resv.folio_text1", ":leitweg_typ", ":erechnung_typ",
                  "resv.external_reference", "resv.custom_reference"]
    pruefe([_ksql.index(s) for s in _sqlstufen] == sorted(_ksql.index(s) for s in _sqlstufen),
           "und die Abfrage geht dieselben Stufen in derselben Reihenfolge")
    pruefe(_kseite.count("<li>", _kseite.index("So wird BT-10 gefüllt"),
                         _kseite.index("</ol>", _kseite.index("So wird BT-10 gefüllt"))) == 7,
           "es sind genau sieben Stufen — keine stille achte")
    pruefe(_einst.erklaerungen(_sandkasten / "gibt-es-nicht.md") == {},
           "fehlt das Dokument, gibt es keine Tooltips — aber keinen Absturz")

    klient.post("/konfiguration", data={"update.token": "github_pat_FRISCH_EINGETRAGEN"},
                follow_redirects=False)
    datei = (config.CONFIG_DIR / "app.json").read_text(encoding="utf-8")
    pruefe("github_pat_FRISCH_EINGETRAGEN" not in datei,
           "ein neu eingetragener Token steht nicht im Klartext in der Datei")
    pruefe(_json.loads(datei)["update"]["token"].startswith("enc:"),
           "ein neu eingetragener Token ist sofort verschluesselt, ohne Neustart")
    pruefe(config.laden()["update"]["token"] == "github_pat_FRISCH_EINGETRAGEN",
           "und er ist zur Laufzeit weiterhin brauchbar")

    # --- 1.6.0: Anmeldung am Mailserver auf der Konfigurationsseite --------
    _mvor = dict(config.laden()["mail"])
    _kseite_m = klient.get("/konfiguration").text
    pruefe(_mvor.get("anmeldung") == "passwort" and 'name="mail.anmeldung"' in _kseite_m
           and 'value="passwort" selected' in _kseite_m,
           "Konfiguration: Anmeldung steht auf Benutzer und Passwort (Vorgabe)")
    _r = klient.post("/konfiguration", data={"mail.anmeldung": "oauth_m365"}, follow_redirects=False)
    pruefe("NICHT" in _r.headers.get("location", "")
           and config.laden()["mail"]["anmeldung"] == "passwort",
           "Konfiguration: unvollstaendiges OAuth wird nicht gespeichert, Versand bleibt beim Passwort")
    _r = klient.post("/konfiguration", data={"mail.anmeldung": "irgendwas"}, follow_redirects=False)
    pruefe("NICHT" in _r.headers.get("location", ""),
           "Konfiguration: eine unbekannte Anmeldung wird nicht gespeichert")
    _r = klient.post("/konfiguration", data={
        "mail.anmeldung": "oauth_m365", "mail.oauth_mandant": " hotel.onmicrosoft.com ",
        "mail.oauth_client_id": "11111111-2222-3333-4444-555555555555",
        "mail.oauth_geheimnis": "GEHEIM~frisch.eingetragen", "mail.benutzer": "rechnung@haus.example",
        "mail.verschluesselung": "starttls", "mail.smtp_host": "smtp.office365.com",
        "mail.absender": "rechnung@haus.example"}, follow_redirects=False)
    _mdatei = (config.CONFIG_DIR / "app.json").read_text(encoding="utf-8")
    _mnach = config.laden()["mail"]
    pruefe("NICHT" not in _r.headers.get("location", "")
           and _mnach["anmeldung"] == "oauth_m365" and _mnach["oauth_mandant"] == "hotel.onmicrosoft.com"
           and _mnach["oauth_geheimnis"] == "GEHEIM~frisch.eingetragen",
           "Konfiguration: vollstaendiges OAuth wird gespeichert")
    pruefe("GEHEIM~frisch.eingetragen" not in _mdatei
           and _json.loads(_mdatei)["mail"]["oauth_geheimnis"].startswith("enc:")
           and "GEHEIM~frisch.eingetragen" not in klient.get("/konfiguration").text,
           "Konfiguration: das Geheimnis steht verschluesselt in der Datei und nie auf der Seite")
    _sv = klient.get("/konfiguration").text
    pruefe("wird nichts versendet" not in _sv and "Absender fehlt" not in _sv and "UNVERSCHLÜSSELT" not in _sv,
           "Konfiguration: vollstaendiges OAuth (mit Absender) zeigt weder Hindernis noch Warnung")
    pruefe(_mnach.get("passwort") == _mvor.get("passwort"),
           "Konfiguration: das bisherige Passwort bleibt fuer den Rueckweg gespeichert")
    klient.post("/konfiguration", data={"mail.anmeldung": "oauth_m365", "mail.oauth_geheimnis": ""},
                follow_redirects=False)
    pruefe(config.laden()["mail"]["oauth_geheimnis"] == "GEHEIM~frisch.eingetragen",
           "Konfiguration: ein leeres Geheimnisfeld laesst das gespeicherte stehen")
    klient.post("/konfiguration", data={"mail.anmeldung": "oauth_m365", "mail.oauth_geheimnis": "   "},
                follow_redirects=False)
    pruefe(config.laden()["mail"]["oauth_geheimnis"] == "GEHEIM~frisch.eingetragen",
           "Konfiguration: ein Geheimnis nur aus Leerzeichen ueberschreibt das gespeicherte nicht")
    klient.post("/konfiguration", data={"mail.anmeldung": "passwort", "mail.oauth_geheimnis": "   "},
                follow_redirects=False)
    pruefe(config.laden()["mail"]["oauth_geheimnis"] == "GEHEIM~frisch.eingetragen",
           "Konfiguration: auch bei Passwort-Anmeldung ueberschreiben Leerzeichen das Geheimnis nicht")
    klient.post("/konfiguration", data={"mail.anmeldung": "oauth_m365",
                                        "mail.oauth_geheimnis": " GEHEIM~kopiert.mit.rand \n"},
                follow_redirects=False)
    pruefe(config.laden()["mail"]["oauth_geheimnis"] == "GEHEIM~kopiert.mit.rand",
           "Konfiguration: Leerzeichen und Zeilenumbruch am Rand des Geheimnisses werden entfernt")
    # Von Hand mit Leerzeichen eingetragen: Die Seite zeigt trotzdem OAuth an,
    # sonst schickte das naechste Speichern stillschweigend "passwort".
    _cfg_hand = config.laden()
    _cfg_hand["mail"]["anmeldung"] = " OAuth_M365 "
    config.speichern(_cfg_hand)
    pruefe('value="oauth_m365" selected' in klient.get("/konfiguration").text,
           "Konfiguration: eine von Hand mit Leerzeichen eingetragene Anmeldung wird richtig angezeigt")
    _cfg_hand = config.laden()
    _vs_vor = _cfg_hand["mail"].get("verschluesselung")
    _cfg_hand["mail"]["verschluesselung"] = " SSL "
    config.speichern(_cfg_hand)
    pruefe('value="ssl" selected' in klient.get("/konfiguration").text,
           "Konfiguration: eine von Hand eingetragene Verschluesselung ' SSL ' wird richtig angezeigt")
    _cfg_hand = config.laden()
    _cfg_hand["mail"].update(verschluesselung=" starttls ", anmeldung="passwort")
    config.speichern(_cfg_hand)
    _seite_pw = klient.get("/konfiguration").text
    pruefe('value=" starttls " selected' in _seite_pw and 'value="starttls" selected' not in _seite_pw,
           "Konfiguration: ' starttls ' beim Passwort-Versand erscheint als unbekannt, nicht als starttls")
    _cfg_hand = config.laden()
    _cfg_hand["mail"]["verschluesselung"] = "tls"
    config.speichern(_cfg_hand)
    _seite_tls = klient.get("/konfiguration").text
    klient.post("/konfiguration", data={"mail.verschluesselung": "tls", "mail.absender_name":
                                        config.laden()["mail"].get("absender_name") or ""},
                follow_redirects=False)
    pruefe('value="tls" selected' in _seite_tls and "tls (unbekannt)" in _seite_tls
           and config.laden()["mail"]["verschluesselung"] == "tls",
           "Konfiguration: eine unbekannte Verschluesselung bleibt beim Speichern, wie sie ist")
    # Roter Hinweis nach denselben Regeln wie mailer.senden (Passwort-Weg).
    for _v, _ben, _warnung in (("tls", "rechnung@haus.example", True), ("keine", "rechnung@haus.example", True),
                               ("tls", "", False), ("starttls", "rechnung@haus.example", False)):
        _cfg_hand = config.laden()
        _cfg_hand["mail"].update(verschluesselung=_v, benutzer=_ben, anmeldung="passwort", aktiv=True)
        config.speichern(_cfg_hand)
        _s = klient.get("/konfiguration").text
        pruefe(("angemeldet wird nur mit starttls oder ssl" in _s) == _warnung,
               f"Konfiguration: Verschluesselung {_v!r}, Benutzer {'ja' if _ben else 'nein'} — "
               f"{'roter Hinweis' if _warnung else 'kein Hinweis'}")
    # Blindkopien auf der Seite: dieselben Regeln wie beim Versand.
    # Seite und Versand einig: rot genau dann, wenn senden() ablehnt.
    for _bcc in ("a@[b.example", "a@b]x.example", "archiv@[10.0.0.5]", "a@=?utf-8?q?x.example"):
        _cfg_hand = config.laden()
        _cfg_hand["mail"].update(aktiv=True, bcc=_bcc, erlaubte_empfaenger=[])
        config.speichern(_cfg_hand)
        _sb = klient.get("/konfiguration").text
        _lehnt_ab = not mailer.blindkopie_verwendbar(_bcc)   # dass senden() dasselbe tut: Abschnitt 10
        pruefe(("Blindkopie „" in _sb) == _lehnt_ab,
               f"Konfiguration bei Blindkopie {_bcc!r} ({'rot' if _lehnt_ab else 'geht'})")
    # City-Ledger-Kopie: nur Warnung (die uebrigen Rechnungen gehen); zwei
    # Kopien, die zusammen ein kodiertes Textstueck ergeben: ebenso.
    for _bcc, _cl, _erwartet in (("", "keine-adresse.example", "Debitorenkonto werden so nicht versendet"),
                                 ("a=?utf@b.example", "c?q?@d.example", "ergeben zusammen")):
        _cfg_hand = config.laden()
        _cfg_hand["mail"].update(aktiv=True, bcc=_bcc, bcc_city_ledger=_cl, erlaubte_empfaenger=[])
        config.speichern(_cfg_hand)
        _sb = klient.get("/konfiguration").text
        _hind = _re0.search(r"wird nichts versendet:(.*?)</p>", _sb, _re0.S)
        pruefe(_erwartet in _sb and not (_hind and ("City Ledger" in _hind.group(1)
                                                   or "ergeben zusammen" in _hind.group(1))),
               f"Konfiguration: Blindkopien {_bcc!r}/{_cl!r} — Warnung „{_erwartet}“")
    # Blindkopie mit Umlaut: Absender wird auch im SMTPUTF8-Modus geprueft.
    _cfg_hand = config.laden()
    _cfg_hand["mail"].update(aktiv=True, bcc="archiv@hotel-müller.example", bcc_city_ledger="",
                             absender="rechnung@haus.example", absender_name="Hötel\x96x",
                             erlaubte_empfaenger=[])
    config.speichern(_cfg_hand)
    _su = klient.get("/konfiguration").text
    _hu = _re0.search(r"wird nichts versendet:(.*?)</p>", _su, _re0.S)
    pruefe(_hu and "roh in den" in _hu.group(1),
           "Konfiguration: allgemeine Blindkopie mit Umlaut — Absendername (SMTPUTF8) als Hindernis")
    # Nur die City-Ledger-Kopie oder nur Gaeste mit Umlaut betroffen: Warnung.
    for _b, _c in (("", "archiv@hotel-müller.example"), ("archiv@hotel.example", "")):
        _cfg_hand = config.laden()
        _cfg_hand["mail"].update(bcc=_b, bcc_city_ledger=_c)
        config.speichern(_cfg_hand)
        _su = klient.get("/konfiguration").text
        _hu = _re0.search(r"wird nichts versendet:(.*?)</p>", _su, _re0.S)
        pruefe("Adressen mit Umlauten" in _su and not (_hu and "roh in den" in _hu.group(1)),
               f"Konfiguration: SMTPUTF8-Absender bei bcc={_b!r}, cl={_c!r} — nur Warnung")
    # Von Hand ein Nicht-Text als Blindkopie: Seite erscheint trotzdem.
    _cfg_hand = config.laden()
    _cfg_hand["mail"].update(bcc=1, bcc_city_ledger=True, absender_name="Hotel")
    config.speichern(_cfg_hand)
    _rb = klient.get("/konfiguration")
    pruefe(_rb.status_code == 200 and "keine einzelne gültige" in _rb.text,
           "Konfiguration: Blindkopie als Nicht-Text — Seite erscheint, Hinweis rot")
    _cfg_hand = config.laden()
    for _k in ("bcc", "bcc_city_ledger", "erlaubte_empfaenger", "aktiv", "absender", "absender_name"):
        if _k in _mvor:
            _cfg_hand["mail"][_k] = _mvor[_k]
        else:
            _cfg_hand["mail"].pop(_k, None)
    config.speichern(_cfg_hand)
    # Unverschluesselt, aber gewollt ("keine") oder versehentlich (" starttls ").
    for _v, _warnung in (("keine", False), (" starttls ", True), ("tls", True)):
        _cfg_hand = config.laden()
        _cfg_hand["mail"].update(verschluesselung=_v, benutzer="", anmeldung="passwort", aktiv=True)
        config.speichern(_cfg_hand)
        _s = klient.get("/konfiguration").text
        pruefe(("UNVERSCHLÜSSELT" in _s) == _warnung,
               f"Konfiguration: Verschluesselung {_v!r} ohne Benutzer — "
               f"{'Warnung unverschluesselt' if _warnung else 'keine Warnung (gewollt)'}")
    # Von Hand ein Nicht-Text (true) und ein Port, der keine Zahl ist: Die
    # Seite erscheint trotzdem und sagt es.
    _cfg_hand = config.laden()
    _cfg_hand["mail"].update(verschluesselung=True, smtp_port="587a", aktiv=True, benutzer="")
    config.speichern(_cfg_hand)
    _rk = klient.get("/konfiguration")
    pruefe(_rk.status_code == 200 and "keine Zahl" in _rk.text and "kein gültiger Wert" in _rk.text
           and "UNVERSCHLÜSSELT" not in _rk.text,
           "Konfiguration: Nicht-Text in verschluesselung und falscher Port — Seite erscheint, Hindernisse rot")
    _cfg_hand = config.laden()
    _cfg_hand["mail"]["smtp_port"] = None   # fehlende Schluessel ergaenzt laden() wieder
    _cfg_hand["mail"]["absender"] = ""
    config.speichern(_cfg_hand)
    _rk = klient.get("/konfiguration").text
    pruefe("Port fehlt" in _rk and "Port „None“" not in _rk
           and "Absender fehlt — die Mails gehen ohne Absender" in _rk,
           "Konfiguration: fehlender Port als 'Port fehlt', leerer Absender als Warnung")
    for _ab_l in ("   ", "\t", " \n", "\x0b", "\xa0"):
        _cfg_hand = config.laden()
        _cfg_hand["mail"].update(absender=_ab_l, absender_name="Hotel", aktiv=True, smtp_host="mail.haus.example",
                                 smtp_port=587, anmeldung="passwort", verschluesselung="starttls")
        config.speichern(_cfg_hand)
        _rk = klient.get("/konfiguration").text
        pruefe("Absender fehlt —" in _rk and "wird nichts versendet" not in _rk,
               f"Konfiguration: Absender nur aus Leerraum {_ab_l!r} — Warnung, kein Hindernis")
    for _feld, _wert, _texte in (("absender", None, ("Absender ist nicht eingetragen",)),
                                 ("absender", "rechnung@hotel-müller.example", ("muss ASCII sein",)),
                                 ("absender", "rechnung@haus.example\ufeff", ("muss ASCII sein",)),
                                 ("absender", "rech\x0bnung@haus.example", ("Absender &#39;rech", "Steuerzeichen")),
                                 # Leerraum am Rand wird entfernt (auch \n, \x0b, NBSP am Ende):
                                 ("absender", "rechnung@haus.example\n", None),
                                 ("absender", "rechnung@haus.example\x0b", None),
                                 ("absender", "rechnung@haus.example\xa0", None),
                                 ("absender_name", True, ("ist kein Text",)),
                                 ("absender_name", "Hotel\nAm See", ("Absendername &#39;Hotel", "Zeilenumbruch")),
                                 ("absender_name", "Hotel\x00", ("Absendername &#39;Hotel", "Steuerzeichen")),
                                 ("absender_name", "Hötel am See\x0b", ("Steuerzeichen",)),
                                 ("absender_name", "Hötel Am\x00See", ("Steuerzeichen",)),
                                 ("absender_name", "Hotel\tAm See", None),
                                 ("absender_name", "Hotel\xadname", None),
                                 ("absender_name", "Hötel am Sée", None)):
        _cfg_hand = config.laden()
        # Alles andere gueltig, damit nur der Absender ein Hindernis sein kann.
        _cfg_hand["mail"].update(absender="rechnung@haus.example", absender_name="Hotel", aktiv=True,
                                 smtp_host="mail.haus.example", smtp_port=587, anmeldung="passwort",
                                 verschluesselung="starttls")
        _cfg_hand["mail"][_feld] = _wert
        config.speichern(_cfg_hand)
        _rk = klient.get("/konfiguration").text
        if _texte:
            pruefe("wird nichts versendet" in _rk and all(_t in _rk for _t in _texte)
                   and "Absender fehlt —" not in _rk,
                   f"Konfiguration: {_feld}={_wert!r} — rotes Hindernis ({', '.join(_texte)})")
        else:
            pruefe("wird nichts versendet" not in _rk and "Absender fehlt —" not in _rk,
                   f"Konfiguration: {_feld}={_wert!r} — kein Hindernis")
    # Aufraeumen: die Mailwerte von vorher, fehlende Schluessel wieder weg.
    _cfg_hand = config.laden()
    for _k in ("verschluesselung", "benutzer", "aktiv", "anmeldung", "smtp_port", "absender", "absender_name",
               "smtp_host"):
        if _k in _mvor:
            _cfg_hand["mail"][_k] = _mvor[_k]
        else:
            _cfg_hand["mail"].pop(_k, None)
    _cfg_hand["mail"]["verschluesselung"] = "tls"
    config.speichern(_cfg_hand)
    _cfg_hand = config.laden()
    _cfg_hand["mail"].update(verschluesselung="ssl", anmeldung="oauth_m365")
    config.speichern(_cfg_hand)
    pruefe("wird nichts versendet" in klient.get("/konfiguration").text,
           "Konfiguration: OAuth mit ssl (etwa aus 1.6.0) wird auf der Seite gemeldet")
    _cfg_hand = config.laden()
    _cfg_hand["mail"]["verschluesselung"] = _vs_vor
    _cfg_hand["mail"]["anmeldung"] = " OAuth_M365 "
    config.speichern(_cfg_hand)
    # Unbekannte, von Hand eingetragene Anmeldung: rot gemeldet, beim
    # Speichern anderer Felder bleibt sie stehen.
    _cfg_hand = config.laden()
    _cfg_hand["mail"]["anmeldung"] = "oauth"
    config.speichern(_cfg_hand)
    _seite_u = klient.get("/konfiguration").text
    _ru = klient.post("/konfiguration", data={"mail.anmeldung": "oauth", "mail.absender_name":
                                              config.laden()["mail"].get("absender_name") or ""},
                      follow_redirects=False)
    pruefe('value="oauth" selected' in _seite_u and "ist unbekannt" in _seite_u
           and "NICHT" not in _ru.headers.get("location", "")
           and config.laden()["mail"]["anmeldung"] == "oauth",
           "Konfiguration: unbekannte Anmeldung wird gemeldet und beim Speichern nicht ersetzt")
    klient.post("/konfiguration", data={"mail.anmeldung": "passwort", "mail.benutzer": _mvor.get("benutzer") or "",
                                        "mail.smtp_host": _mvor.get("smtp_host") or "",
                                        "mail.oauth_mandant": "", "mail.oauth_client_id": ""},
                follow_redirects=False)
    pruefe(config.laden()["mail"]["anmeldung"] == "passwort"
           and config.laden()["mail"].get("passwort") == _mvor.get("passwort"),
           "Konfiguration: zurueck auf Benutzer und Passwort geht jederzeit")

    # Und ein Speichern anderer Felder darf sie nicht loeschen.
    #
    # Verglichen wird gegen den Stand DIREKT VOR dem Speichern, nicht gegen
    # die Konfiguration von Testbeginn. Vorher stand hier cfg von ganz oben —
    # die Pruefung wurde damit rot, sobald irgendwo anders ein Wert geaendert
    # wurde, und zeigte auf die falsche Ursache. Derselbe Fehler steckte in
    # der Pruefung der Konfigurationsseite.
    _vorher_repo = config.laden()["update"]["repo"]
    # Der Oracle-Client-Pfad stand nicht auf der Seite. Wer ihn brauchte,
    # bearbeitete app.json von Hand — mit einfachen Backslashes startete der
    # Dienst danach nicht mehr. Ueber die Seite eingetragen, muss er sauber
    # gespeichert werden und die Datei ladbar bleiben.
    pruefe('name="datenbank.oracle_client_pfad"' in klient.get("/konfiguration").text,
           "der Oracle-Client-Pfad laesst sich auf der Konfigurationsseite eintragen")
    _vorher_pfad = config.laden()["datenbank"].get("oracle_client_pfad", "")
    klient.post("/konfiguration", data={"datenbank.oracle_client_pfad": "C:\\oracle\\instantclient_21_13"},
                follow_redirects=False)
    pruefe(config._json_lesen(config.CONFIG_FILE)["datenbank"]["oracle_client_pfad"]
           == "C:\\oracle\\instantclient_21_13",
           "ein Windows-Pfad mit Backslashes wird so gespeichert, dass die Datei ladbar bleibt")
    klient.post("/konfiguration", data={"datenbank.oracle_client_pfad": _vorher_pfad},
                follow_redirects=False)
    # Nach dem Einspielen startet der Dienst selbst neu. Vorher endete die
    # Weiterleitung mit "Internal Server Error" (alter Code, neue Vorlagen),
    # bis jemand den Dienst auf dem Server von Hand neu startete.
    import time as _time_up
    _echt_anw, _echt_ns = updater.anwenden, updater.neustart
    _ns_gerufen = []
    try:
        updater.neustart = lambda *a, **k: _ns_gerufen.append(1)
        updater.anwenden = lambda *a, **k: "Stand abc1234 eingespielt (3 Bereiche). Der Dienst muss neu starten."
        _a = klient.post("/update/anwenden", follow_redirects=False)
        _time_up.sleep(1.5)
        pruefe(_a.status_code == 200 and "startet jetzt neu" in _a.text and "refresh" in _a.text,
               "nach dem Einspielen kommt eine eigene Seite, keine Weiterleitung auf die neue Vorlage")
        pruefe(_ns_gerufen == [1], "und der Dienst startet von selbst neu")
        _ns_gerufen.clear()
        updater.anwenden = lambda *a, **k: ("Stand abc1234 eingespielt. ACHTUNG: requirements.txt "
                                            "hat sich geändert (neu).")
        _a = klient.post("/update/anwenden", follow_redirects=False)
        _time_up.sleep(1.5)
        pruefe(_a.status_code == 303 and not _ns_gerufen,
               "fehlen neue Abhaengigkeiten, startet er NICHT neu — erst lesen, was zu tun ist")
        updater.anwenden = lambda *a, **k: "Keine Aktualisierung möglich."
        _a = klient.post("/update/anwenden", follow_redirects=False)
        _time_up.sleep(1.5)
        pruefe(_a.status_code == 303 and not _ns_gerufen, "ohne eingespielten Stand kein Neustart")
    finally:
        updater.anwenden, updater.neustart = _echt_anw, _echt_ns
    # Die BT-10-Vorlage ist auf der Seite editierbar; eine fehlerhafte wird
    # abgelehnt, statt still nie zu greifen.
    _kseite_v = klient.get("/konfiguration").text
    pruefe('name="property.buyerreference_vorlage"' in _kseite_v and "{hotel}" in _kseite_v,
           "die BT-10-Vorlage steht editierbar auf der Konfigurationsseite, mit {hotel}")
    _vorher_vorlage = config.laden()["property"].get("buyerreference_vorlage")
    _a = klient.post("/konfiguration", data={"property.buyerreference_vorlage": "{hotle} {debitor}"},
                     follow_redirects=False)
    pruefe("NICHT" in _a.headers.get("location", "") and
           config.laden()["property"].get("buyerreference_vorlage") == _vorher_vorlage,
           "eine Vorlage mit Tippfehler im Platzhalter wird nicht gespeichert")
    klient.post("/konfiguration", data={"property.buyerreference_vorlage": "{hotel} Debitor {debitor}"},
                follow_redirects=False)
    pruefe(config.laden()["property"].get("buyerreference_vorlage") == "{hotel} Debitor {debitor}",
           "eine gueltige Vorlage wird gespeichert")
    klient.post("/konfiguration", data={"property.buyerreference_vorlage": _vorher_vorlage or ""},
                follow_redirects=False)
    # BT-30/BT-33 auf der Konfigurationsseite: Felder da, Pruefung beim Speichern.
    pruefe('name="property.handelsregister"' in _kseite_v and 'name="property.rechtliche_angaben"' in _kseite_v
           and "§ 35a GmbHG" in _kseite_v and "§ 37a HGB" in _kseite_v and "§ 25a GenG" in _kseite_v,
           "Konfiguration: Felder fuer BT-30 und BT-33 mit Hilfetext nach HGB")
    _a = klient.post("/konfiguration", data={"property.handelsregister": "DE123456789"}, follow_redirects=False)
    pruefe("NICHT" in _a.headers.get("location", "") and not config.laden()["property"].get("handelsregister"),
           "BT-30: USt-IdNr. als Registernummer wird nicht gespeichert")
    _a = klient.post("/konfiguration", data={"property.handelsregister": "HRB 1 #B & C"}, follow_redirects=True)
    pruefe("HRB 1 #B &amp; C" in _a.text and "keine Registernummer" in _a.text,
           "Ablehnungsmeldung mit # und & kommt vollstaendig an")
    _a = klient.post("/konfiguration", data={"property.handelsregister": "GenR 77"}, follow_redirects=False)
    pruefe(config.laden()["property"].get("handelsregister") == "GnR 77", "BT-30: GenR wird als GnR gespeichert")
    _kp = klient.get("/konfiguration").text
    import re as _re_p
    _pat = _re_p.search(r'name="property.handelsregister"[^>]*pattern="([^"]+)"', _kp)
    pruefe(_pat is not None and all(_re_p.fullmatch(_pat.group(1).replace("&#34;", '"'), w)
                                    for w in ("GenR 77", "HRB 12345 B", "HRB12345")),
           "BT-30: das Browsermuster laesst GenR und die gueltigen Schreibweisen zu")
    # Browser uebersetzen pattern mit dem v-Flag: In Zeichenklassen sind dort
    # ( ) [ ] { } / - | und doppelte Satzzeichen verboten. Nur einfache Bereiche zulassen.
    pruefe(_pat is not None and all(_re_p.fullmatch(r"(?:[A-Za-z]-[A-Za-z]|[0-9]-[0-9])+", k)
                                    for k in _re_p.findall(r"\[([^\]]*)\]", _pat.group(1))),
           "BT-30: Browsermuster nur mit einfachen Bereichen in Zeichenklassen (v-Flag)")
    klient.post("/konfiguration", data={"property.handelsregister": " HRB12345 ",
                                        "property.rechtliche_angaben": " GmbH; Sitz: Musterstadt "},
                follow_redirects=False)
    pruefe((config.laden()["property"].get("handelsregister"), config.laden()["property"].get("rechtliche_angaben"))
           == ("HRB 12345", "GmbH; Sitz: Musterstadt"),
           "BT-30/BT-33 werden vereinheitlicht gespeichert")
    _a = klient.post("/konfiguration", data={"property.rechtliche_angaben": "Zeile1\nZeile2"}, follow_redirects=False)
    pruefe("NICHT" in _a.headers.get("location", "")
           and config.laden()["property"].get("rechtliche_angaben") == "GmbH; Sitz: Musterstadt",
           "BT-33 mit Zeilenumbruch wird nicht gespeichert")
    klient.post("/konfiguration", data={"property.handelsregister": "", "property.rechtliche_angaben": ""},
                follow_redirects=False)
    klient.post("/konfiguration", data={"property.codes_durchlauf": " pos, 9900 ,pos", "property.codes_wie_steuer": "ctax"},
                follow_redirects=False)
    pruefe(config.laden()["property"].get("codes_durchlauf") == ["9900", "POS"]
           and config.laden()["property"].get("codes_wie_steuer") == ["CTAX"],
           "Codes werden gross, ohne Doppelte und sortiert gespeichert")
    _a = klient.post("/konfiguration", data={"property.codes_durchlauf": "9900 PO"}, follow_redirects=False)
    pruefe("NICHT" in _a.headers.get("location", "") and config.laden()["property"].get("codes_durchlauf") == ["9900", "POS"],
           "ungueltiger Code wird nicht gespeichert")
    klient.post("/konfiguration", data={"property.codes_durchlauf": "", "property.codes_wie_steuer": ""},
                follow_redirects=False)
    _ch = config.laden(); _ch["property"]["codes_durchlauf"] = 9900; config.speichern(_ch)
    klient.post("/konfiguration", data={"property.codes_durchlauf": "9900, PO"}, follow_redirects=False)
    pruefe(config.laden()["property"].get("codes_durchlauf") == ["9900", "PO"],
           "Zahl als Code in app.json: Seite speichert die ergaenzte Liste")
    _a = klient.post("/konfiguration", data={"property.codes_durchlauf": "CTAX", "property.codes_wie_steuer": "ctax"},
                     follow_redirects=False)
    pruefe("NICHT" in _a.headers.get("location", "") and config.laden()["property"].get("codes_wie_steuer") != ["CTAX"],
           "derselbe Code in beiden Listen wird nicht gespeichert")
    _ch = config.laden(); _ch["property"]["codes_durchlauf"] = 9900; config.speichern(_ch)
    _a = klient.post("/konfiguration", data={"property.codes_durchlauf": "9900 PO"}, follow_redirects=False)
    pruefe(_a.status_code == 303 and "NICHT" in _a.headers.get("location", ""),
           "Zahl in app.json und ungueltige Eingabe: Ablehnung statt Absturz")
    _ch = config.laden(); _ch["property"]["codes_durchlauf"] = ["CTAX"]; _ch["property"]["codes_wie_steuer"] = ["CTAX"]
    config.speichern(_ch)
    pruefe("so gilt der Code für keine der beiden" in klient.get("/konfiguration").text,
           "Code in beiden Listen (von Hand) wird auf der Seite angezeigt")
    _ch = config.laden(); _ch["property"]["codes_durchlauf"] = []; _ch["property"]["codes_wie_steuer"] = []; config.speichern(_ch)
    _ch = config.laden(); _ch["property"]["codes_wie_steuer"] = "CITYTAX BTAX"; config.speichern(_ch)
    pruefe("wirkt nicht und fällt beim nächsten Speichern weg" in klient.get("/konfiguration").text,
           "ungueltiger Code aus app.json wird auf der Seite angezeigt")
    _ch = config.laden(); _ch["property"]["codes_wie_steuer"] = []; config.speichern(_ch)
    for _hand in (None, 9900, "POS, CTAX"):
        _ch = config.laden(); _ch["property"]["codes_durchlauf"] = _hand; config.speichern(_ch)
        pruefe(klient.get("/konfiguration").status_code == 200,
               f"Konfigurationsseite oeffnet auch mit codes_durchlauf={_hand!r} von Hand in app.json")
    _ch = config.laden(); _ch["property"]["codes_durchlauf"] = []; config.speichern(_ch)
    pruefe(config.laden()["property"].get("codes_durchlauf") == [] and config.laden()["property"].get("codes_wie_steuer") == [],
           "Codes lassen sich wieder leeren")
    pruefe(config.laden()["property"].get("handelsregister") == ""
           and config.laden()["property"].get("rechtliche_angaben") == "",
           "BT-30/BT-33 lassen sich wieder leeren")
    klient.post("/konfiguration", data={"mail.bcc": "test@beispiel.de"},
                follow_redirects=False)
    danach = config.laden()
    pruefe(danach["update"]["repo"] == _vorher_repo,
           f"Speichern eines anderen Feldes loescht das Repository nicht "
           f"(vorher {_vorher_repo!r}, danach {danach['update']['repo']!r})")
    pruefe(danach["update"]["zweig"] == cfg["update"]["zweig"],
           "Speichern eines anderen Feldes loescht den Zweig nicht")
    # Versionsschalter auf der Konfigurationsseite: angeboten wird, was es
    # gibt; eine unbekannte Version wird nicht gespeichert.
    _kseite = klient.get("/konfiguration").text
    pruefe('name="xrechnung.version"' in _kseite and '<option value="3.0.2"' in _kseite,
           "die Konfigurationsseite bietet den Versionsschalter an")
    _a = klient.post("/konfiguration", data={"xrechnung.version": "4.0"}, follow_redirects=False)
    from urllib.parse import unquote as _unquote
    _ort = _unquote(_a.headers.get("location", ""))   # der Ort ist URL-kodiert
    pruefe("NICHT GESPEICHERT" in _ort and config.laden()["xrechnung"]["version"] == "3.0.2",
           f"eine nicht verfuegbare Version wird nicht gespeichert ({_ort[:70]}, "
           f"gespeichert: {config.laden()['xrechnung']['version']})")
    klient.post("/konfiguration", data={"xrechnung.version": "3.0.2"}, follow_redirects=False)
    pruefe(config.laden()["xrechnung"]["version"] == "3.0.2",
           "eine verfuegbare Version laesst sich speichern")
    # Der Versandknopf haengt an dem, was die SEITE rechnet. Stand der
    # BT-49-Rueckfall nur in der Erzeugung, meldete die Seite "BT-49 fehlt"
    # und sperrte den Knopf, waehrend die Erzeugung zufrieden war: eine
    # versandbereite Rechnung mit gueltigem Empfaenger, die sich nicht
    # versenden liess — und kein Weg, es doch zu tun. Geprueft wird deshalb
    # die Seite, nicht die Funktion.
    from app import ablauf as _ablauf
    _ohne_adresse = json.loads(json.dumps(rechnung))
    _ohne_adresse["header"]["customerendpointid"] = None
    _echt_r, _echt_e = opera.rechnung, opera.empfaenger
    opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_ohne_adresse))
    opera.empfaenger = lambda bill_no: []
    # Die Detailseite fragt VOR den Rechnungsdaten Profil, Vorpruefung und
    # Buchungsfirma ab. Ohne Datenbank brach sie dort ab, rechnete gar nichts —
    # und die Pruefungen unten waren gruen, weil eine leere Seite weder BT-49
    # meldet noch den Knopf sperrt. Sie konnten nicht rot werden.
    _echt_pr, _echt_pf, _echt_bf = opera.profil, opera.pruefung, opera.buchungsfirma
    opera.profil = lambda cfg, bill_no: {}
    opera.pruefung = lambda cfg, bill_no: {}
    opera.buchungsfirma = lambda bill_no: {}
    store.rechnung_anlegen({"bill_no": 1400003, "resort": "IHRHAUS", "invoice_no": "1",
                            "issuedate": "2026-07-13", "total_net": 3450.44,
                            "total_gross": 3688.57, "kunde": "Beispiel GmbH",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    try:
        # Ohne gewaehlten Empfaenger: BT-49 fehlt, und das gehoert gemeldet.
        store.setzen(1400003, empfaenger="", status="neu")
        _d = _ablauf.rechnungsdaten(cfg, 1400003)
        pruefe(any("BT-49" in h for h in xml_build.pruefsummen(_d)),
               "ohne Empfaenger fehlt BT-49 — und das wird gesagt")
        # Nach dem Eintragen der Adresse muss der Befund weg sein, auf
        # demselben Weg, den auch die Erzeugung geht.
        store.setzen(1400003, empfaenger="rechnung@musterhotel.example", status="bereit")
        _d = _ablauf.rechnungsdaten(cfg, 1400003)
        pruefe(_d["header"]["customerendpointid"] == "rechnung@musterhotel.example",
               "die eingetragene Adresse wird zu BT-49")
        pruefe(not any("BT-49" in h for h in xml_build.pruefsummen(_d)),
               "und der Befund ist weg")
        # 1.7.1: Verdraengte Leitweg-ID — von Hand entschieden, ist der Vermerk weg.
        _echt_rg = opera.rechnung
        _mit_lw = json.loads(json.dumps(_ohne_adresse))
        _mit_lw["header"].update(buyerreference="BEST-1", buyer_reference1="BEST-1",
                                 leitweg_id_vorhanden="991-33333TEST-33",
                                 leitweg_verdraengt="Am Profil steht die Leitweg-ID …")
        opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_mit_lw))
        try:
            _d = _ablauf.rechnungsdaten(cfg, 1400003)
            pruefe(any(h.startswith("BT-10:") for h in xml_build.pruefsummen(_d)),
                   "verdraengte Leitweg-ID: Rechnung wird angehalten")
            store.setzen(1400003, buyerreference="991-33333TEST-33")
            _d = _ablauf.rechnungsdaten(cfg, 1400003)
            pruefe(_d["header"]["buyerreference"] == "991-33333TEST-33"
                   and not _d["header"].get("leitweg_verdraengt")
                   and not any(h.startswith("BT-10:") for h in xml_build.pruefsummen(_d)),
                   "Leitweg-ID von Hand eingetragen: Hinweis und Anhalten sind weg")
        finally:
            opera.rechnung = _echt_rg
            store.setzen(1400003, buyerreference="")
        seite = klient.get("/rechnung/1400003")
        pruefe("OPERA-Zugriff" not in seite.text and "Accommodation 7%" in seite.text,
               "die Detailseite hat die Rechnungsdaten wirklich gerechnet")
        pruefe("OPERA-Codes und Rechnungskopf zum Abgleich" in seite.text,
               "die Detailseite zeigt OPERA-Codes und Kopf zum Abgleich (1.8.0)")
        pruefe("BT-49" not in seite.text,
               "die Detailseite meldet BT-49 nicht mehr als fehlend")
        _knopf = [z for z in seite.text.splitlines() if 'class="haupt"' in z and "button" in z]
        pruefe(bool(_knopf) and "disabled" not in _knopf[0],
               f"und der Versandknopf ist freigeschaltet ({(_knopf or ['kein Knopf'])[0].strip()[:70]})")
        # Gutschrift: Betraege auf der Seite mit Minus, klar benannt — im XML positiv.
        _gs_daten = json.loads(json.dumps(_ohne_adresse))
        _gs_daten["header"]["invoicetypecode"] = "381"
        opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_gs_daten))
        _gs_seite = klient.get("/rechnung/1400003").text
        _netto1 = "%.2f" % _gs_daten["lines"][0]["lineextensionamountnet"]
        pruefe("Positionen der Gutschrift" in _gs_seite and "Gutschrift gesamt" in _gs_seite
               and f">-{_netto1}<" in _gs_seite,
               "Gutschrift: Positionen und Summen mit Minus und als Gutschrift benannt")
        opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_ohne_adresse))
        pruefe("Positionen der Gutschrift" not in klient.get("/rechnung/1400003").text,
               "eine Rechnung bleibt, wie sie war")
        # "Bezahlt über": die Marke aus dem Zahlungscode statt nur "Karte".
        _mz = json.loads(json.dumps(_ohne_adresse))
        _mz["zahlungen"] = [
            {"datum": "2026-07-13", "code": "9404", "zahlart": "SumUp - Visa", "betrag": 60},
            {"datum": "2026-07-13", "code": "9004", "zahlart": "Visa", "betrag": 40},
            {"datum": "2026-07-13", "code": "9000", "zahlart": "Cash", "betrag": 20},
            {"datum": "2026-07-13", "code": "9005", "zahlart": "MasterCard", "betrag": 0}]
        opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_mz))
        opera.buchungsfirma = lambda bill_no: {"resv_name_id": 1, "karte": 100, "bar": 20,
                                               "city_ledger": 0}
        _bz = klient.get("/rechnung/1400003").text
        pruefe("Visa (100.00), Bar (20.00)" in _bz and "Karte (100.00)" not in _bz
               and "MasterCard" not in _bz,
               "Bezahlt über: Marke statt 'Karte', gleiche Namen zusammengefasst, Null weggelassen")
        opera.buchungsfirma = lambda bill_no: {"resv_name_id": 1, "karte": 0, "bar": 0,
                                               "city_ledger": 250}
        pruefe("City Ledger" in klient.get("/rechnung/1400003").text,
               "Bezahlt über: City Ledger hat weiter Vorrang")
        _mz["zahlungen"] = None
        opera.buchungsfirma = lambda bill_no: {"resv_name_id": 1, "karte": 100, "city_ledger": 0}
        pruefe("Karte (100.00)" in klient.get("/rechnung/1400003").text,
               "Bezahlt über: ohne lesbare Zahlungen bleibt die OPERA-Kopfsumme 'Karte'")
        opera.buchungsfirma = lambda bill_no: {}
        opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_ohne_adresse))
    finally:
        opera.rechnung, opera.empfaenger = _echt_r, _echt_e
        opera.profil, opera.pruefung, opera.buchungsfirma = _echt_pr, _echt_pf, _echt_bf
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no = 1400003")

    # Die Pflegeliste: 126 von 438 Belegen haben nirgends eine Adresse. Das
    # ist Handarbeit im Haus, und sie wird nach PROFIL erledigt, nicht nach
    # Rechnung — ein Profil traegt oft mehrere. Deshalb wird gebuendelt.
    store.rechnung_anlegen({"bill_no": 950001, "resort": "IHRHAUS", "invoice_no": "A",
                            "issuedate": "2026-09-02", "total_net": 100.0,
                            "total_gross": 119.0, "kunde": "Muster; GmbH",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    store.rechnung_anlegen({"bill_no": 950002, "resort": "IHRHAUS", "invoice_no": "B",
                            "issuedate": "2026-09-01", "total_net": 200.0,
                            "total_gross": 238.0, "kunde": "Muster; GmbH",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    store.rechnung_anlegen({"bill_no": 950003, "resort": "IHRHAUS", "invoice_no": "C",
                            "issuedate": "2026-09-03", "total_net": 50.0,
                            "total_gross": 59.5, "kunde": "Hat Adresse GmbH",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    # Zwei Belege desselben Profils, einer eines anderen — und ein vierter
    # ohne Kundennamen. Ueber den NAMEN gebuendelt landeten der und der andere
    # namenlose in einem Topf; ueber die Profilnummer nicht.
    store.rechnung_anlegen({"bill_no": 950004, "resort": "IHRHAUS", "invoice_no": "D",
                            "issuedate": "2026-09-04", "total_net": 10.0,
                            "total_gross": 11.9, "kunde": "",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    store.setzen(950001, name_id=4711)
    store.setzen(950002, name_id=4711)
    store.setzen(950003, name_id=4712)
    store.setzen(950004, name_id=4713)
    # Die Marke im Fehlerfeld darf KEINE Rolle spielen: Auf der Anlage war die
    # Liste leer, weil die Belege vor der Einfuehrung des Vermerks eingelesen
    # worden waren. Deshalb tragen die Testbelege hier auch keinen.
    _echt_e2 = opera.empfaenger
    opera.empfaenger = lambda bill_no: (
        [{"email": "da@beispiel.de"}] if bill_no == 950003 else [])
    _echt_pn = opera.profil_name
    opera.profil_name = lambda name_id: "Am Profil GmbH" if name_id == 4713 else ""
    try:
        _csv = klient.get("/pflegeliste.csv")
        pruefe(_csv.status_code == 200, "die Pflegeliste laesst sich abrufen")
        _zeilen = _csv.text.lstrip("\ufeff").strip().splitlines()
        pruefe(len(_zeilen) == 3,
               f"zwei Profile, zwei Zeilen — nicht je Rechnung ({_zeilen})")
        pruefe("950001 950002" in _zeilen[1],
               f"beide Rechnungen des Profils stehen zusammen ({_zeilen[1]})")
        pruefe(_zeilen[1].startswith("4711;"), "die Profilnummer steht dabei")
        pruefe(_zeilen[1].count(";") == 5,
               f"das Semikolon im Firmennamen verschiebt die Spalten nicht ({_zeilen[1]})")
        pruefe("357.00" in _zeilen[1], "die Summe der offenen Betraege stimmt")
        pruefe("2026-09-01" in _zeilen[1], "und das aelteste Datum zeigt, wie lange es liegt")
        pruefe("Hat Adresse GmbH" not in _csv.text,
               "wer eine Adresse hat, steht nicht drin — auch ohne Vermerk im Bestand")
        pruefe("950004" in _csv.text, "der Beleg ohne Kundennamen bleibt fuer sich")
        # Fehlt der Name auf dem Beleg, wird er am PROFIL nachgeschlagen —
        # sonst sucht der Empfang nach einer Nummer statt nach einem Kunden.
        pruefe("Am Profil GmbH" in _csv.text,
               f"der Name kommt dann vom Profil ({_zeilen})")
        pruefe(_csv.text.startswith("\ufeff"), "mit BOM, damit Excel die Umlaute anzeigt")
        # Eine Stoerung ist kein Pflegefall: Sie darf niemanden zu einem
        # Profil schicken, an dem nichts fehlt.
        opera.empfaenger = lambda bill_no: (_ for _ in ()).throw(
            RuntimeError("ORA-12170: TNS:Connect timeout"))
        _csv2 = klient.get("/pflegeliste.csv")
        pruefe("nicht geprüft" in _csv2.text and "4711" not in _csv2.text,
               f"bei gestoerter Datenbank meldet die Liste das, statt Profile zu nennen")
    finally:
        opera.empfaenger, opera.profil_name = _echt_e2, _echt_pn
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no >= 950001")
    _leer = klient.get("/")
    pruefe("ohne Adresse" not in _leer.text,
           "ist nichts zu pflegen, steht der Knopf auch nicht da")

    # Alte Befunde der Vorpruefung verschwinden, wenn sie heute nichts findet —
    # aber nie ein offener Versandvermerk.
    for _nr in (961001, 961002, 961003):
        store.rechnung_anlegen({"bill_no": _nr, "resort": "IHRHAUS", "invoice_no": "B",
                                "issuedate": "2026-11-01", "total_net": 1.0, "total_gross": 1.19,
                                "kunde": "Befund GmbH", "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    try:
        store.setzen(961003, status="pruefung", fehler="Firma hängt an der Reservierung — bitte prüfen")
        _sl = klient.get("/?tage=0").text
        _stelle = _sl[_sl.index("Firma hängt an der Reservierung — bitte prüfen") - 40:][:60]
        pruefe('class="klein grund"' in _stelle and 'class="klein fehler"' not in _stelle,
               "der Grund der Sichtpruefung steht in der Liste gelb, nicht rot")
        store.setzen(961001, status="fehler", fehler=ablauf.VORPRUEFUNG_FEHLGESCHLAGEN,
                     pruefbefund="Folio-Klammer: alt")
        pruefe(ablauf.vorpruefung_bereinigen(961001, []) and store.rechnung(961001)["status"] == "neu"
               and not store.rechnung(961001)["fehler"] and not store.rechnung(961001)["pruefbefund"],
               "ohne heutigen Befund: alter Befund weg, Status wieder neu")
        store.setzen(961002, status="fehler",
                     fehler=ablauf.hinweis_dazu(ablauf.VORPRUEFUNG_FEHLGESCHLAGEN, ablauf.VERSAND_OFFEN))
        ablauf.vorpruefung_bereinigen(961002, [])
        pruefe(store.rechnung(961002)["status"] == "fehler"
               and ablauf.VERSAND_OFFEN in store.rechnung(961002)["fehler"]
               and ablauf.VORPRUEFUNG_FEHLGESCHLAGEN not in store.rechnung(961002)["fehler"],
               "ein offener Versandvermerk bleibt — und mit ihm der Status fehler")
        store.setzen(961003, status="fehler", fehler=ablauf.VORPRUEFUNG_FEHLGESCHLAGEN)
        pruefe(not ablauf.vorpruefung_bereinigen(961003, ["Folio-Klammer: neu"])
               and store.rechnung(961003)["status"] == "fehler",
               "findet die Vorpruefung heute noch etwas, bleibt alles stehen")
    finally:
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no BETWEEN 961001 AND 961003")

    # Anzeige "letzte N Tage": filtert nur die ANSICHT. Eingelesenes bleibt,
    # die Suche geht ueber alles, die Reiter zaehlen dasselbe Fenster.
    from datetime import date as _d_anz, timedelta as _td_anz
    _heute = _d_anz.today()
    for _nr, _alter in ((960001, 2), (960002, 20), (960003, 60)):
        store.rechnung_anlegen({"bill_no": _nr, "resort": "IHRHAUS", "invoice_no": f"A{_nr}",
                                "issuedate": (_heute - _td_anz(days=_alter)).isoformat(),
                                "total_net": 10.0, "total_gross": 11.9, "kunde": f"Fenster {_alter} GmbH",
                                "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    try:
        _s7 = klient.get("/?tage=7").text
        pruefe("Fenster 2 GmbH" in _s7 and "Fenster 20 GmbH" not in _s7 and "Fenster 60 GmbH" not in _s7,
               "die Liste zeigt nur die Rechnungen der letzten 7 Tage")
        _s30 = klient.get("/?tage=30").text
        pruefe("Fenster 20 GmbH" in _s30 and "Fenster 60 GmbH" not in _s30,
               "mit 30 Tagen auch die aeltere, aber nicht die von vor 60 Tagen")
        _sa = klient.get("/?tage=0").text
        pruefe("Fenster 60 GmbH" in _sa, "0 zeigt alle — nichts wurde durch das Fenster entfernt")
        pruefe(store.rechnung(960003) is not None, "die ausgeblendete Rechnung bleibt in der Arbeitsliste")
        _ss = klient.get("/?tage=7&suche=Fenster 60").text
        pruefe("Fenster 60 GmbH" in _ss, "die Suche findet auch, was ausserhalb des Fensters liegt")
        pruefe('name="tage"' in _s7 and 'href="/?status=neu&tage=7"' in _s7.replace("&amp;", "&"),
               "das Fenster bleibt beim Wechsel des Reiters erhalten")
        _vor = config.laden()["auswahl"].get("anzeige_tage")
        klient.post("/konfiguration", data={"auswahl.anzeige_tage": "7"}, follow_redirects=False)
        _sv = klient.get("/").text
        pruefe(config.laden()["auswahl"].get("anzeige_tage") == 7
               and "Fenster 2 GmbH" in _sv and "Fenster 20 GmbH" not in _sv,
               "die Vorgabe aus der Konfiguration gilt, wenn auf der Liste nichts gewaehlt ist")
        pruefe("Fenster 20 GmbH" in klient.get("/?tage=").text,
               "ein geleertes Feld auf der Liste zeigt alle, auch gegen die Vorgabe")
        klient.post("/konfiguration", data={"auswahl.anzeige_tage": str(_vor if _vor is not None else 0)},
                    follow_redirects=False)
        # Reiter "Unter Mindestbetrag": nur mit eingestelltem Mindestbetrag
        _vor_mb = config.laden()["auswahl"].get("mindestbetrag_brutto")
        klient.post("/konfiguration", data={"auswahl.mindestbetrag_brutto": "0"}, follow_redirects=False)
        _ohne_mb = klient.get("/?tage=").text
        klient.post("/konfiguration", data={"auswahl.mindestbetrag_brutto": "100"}, follow_redirects=False)
        _mit_mb = klient.get("/?tage=").text
        _seite_mb = klient.get("/?status=mindestbetrag&tage=")
        klient.post("/konfiguration", data={"auswahl.mindestbetrag_brutto": str(_vor_mb or 0)},
                    follow_redirects=False)
        pruefe('status=mindestbetrag' in _mit_mb and _seite_mb.status_code == 200,
               "mit Mindestbetrag gibt es den Reiter 'Unter Mindestbetrag'")
        # Einrichtungsseite Zahlungsarten (ohne Datenbank: nur Anzeige und Speichern)
        _vor_za = json.loads(json.dumps(config.laden().get("auswahl") or {}))
        _za = klient.get("/einrichtung/zahlungsarten")
        pruefe(_za.status_code == 200 and "Zahlungsarten einrichten" in _za.text
               and "Gruppe" in _za.text, "die Seite Zahlungsarten laedt")
        pruefe("/einrichtung/zahlungsarten" in klient.get("/konfiguration").text,
               "die Konfiguration verweist auf die Seite Zahlungsarten")
        _echt_zc = opera.zahlungscodes_ermitteln
        opera.zahlungscodes_ermitteln = lambda cfg, tage=90: [
            {"trx_code": "9005", "bezeichnung": "SumUp - Visa", "gruppe": "PAY", "untergruppe": "CCARD", "buchungen": 10},
            {"trx_code": "9002", "bezeichnung": "City Ledger", "gruppe": "PAY", "untergruppe": "DB", "buchungen": 5},
            {"trx_code": "9050", "bezeichnung": "Direct Bill", "gruppe": "PAY", "untergruppe": "DB", "buchungen": 2,
             "parameter": "AR_SETTLE_CODE"},
            {"trx_code": "9280", "bezeichnung": "Loyalty Reward", "gruppe": "LRPAY", "untergruppe": None, "buchungen": 1}]
        try:
            _zt1 = klient.get("/einrichtung/zahlungsarten?pruefen=1").text
            pruefe('value="9005"\n          checked' in _zt1 or ('value="9005"' in _zt1 and _zt1.count("checked") == 1),
                   "Vorgabe: nur die echte Zahlung angekreuzt, nicht City Ledger und Loyalty")
            pruefe('placeholder="Visa"' in _zt1, "Namensvorschlag ohne Kassenvorsatz")
            pruefe("AR_SETTLE_CODE" in _zt1 and 'name="alle" value="9050"' in _zt1,
                   "die Seite zeigt den OPERA-Parameter und merkt sich alle Codes")
            _c0 = config.laden(); _c0["auswahl"]["zahlungscodes_bekannt"] = []; config.speichern(_c0)
            pruefe("noch nicht eingerichtet" in klient.get("/?tage=").text,
                   "Hinweis auf der Uebersicht, solange die Zahlungsarten nicht eingerichtet sind")
            klient.post("/einrichtung/zahlungsarten", data={"code": ["9005"], "aktion": "speichern"},
                        follow_redirects=False)
            pruefe(config.laden()["auswahl"].get("zahlungscodes") in ([], None, _vor_za.get("zahlungscodes", [])),
                   "ohne geladene Codes wird nichts gespeichert")
            klient.post("/einrichtung/zahlungsarten", data={"code": ["9005"], "eigene": "lrpay9280x",
                                                           "geladen": "1", "aktion": "speichern"},
                        follow_redirects=False)
            pruefe(config.laden()["auswahl"].get("zahlungscodes") == ["9005", "LRPAY9280X"],
                   "von Hand eingetippte Codes in Grossbuchstaben")
            klient.post("/einrichtung/zahlungsarten", data={"code": ["9005", "9280"], "name_9280": "Bonuspunkte",
                                                           "geladen": "1", "aktion": "speichern"}, follow_redirects=False)
            _a = config.laden()["auswahl"]
            klient.post("/einrichtung/zahlungsarten", data={"code": ["9005"], "alle": ["9005", "9002", "9050"],
                                                           "geladen": "1", "aktion": "speichern"}, follow_redirects=False)
            pruefe(config.laden()["auswahl"].get("zahlungscodes_bekannt") == ["9005", "9002", "9050"]
                   and "noch nicht eingerichtet" not in klient.get("/?tage=").text,
                   f"Speichern merkt alle gezeigten Codes, der Hinweis verschwindet "
                   f"({config.laden()['auswahl'].get('zahlungscodes_bekannt')})")
            klient.post("/einrichtung/zahlungsarten", data={"code": ["9005", "9280"], "name_9280": "Bonuspunkte",
                                                           "geladen": "1", "aktion": "speichern"}, follow_redirects=False)
            _a = config.laden()["auswahl"]
            pruefe(_a.get("zahlungscodes") == ["9005", "9280"] and _a.get("zahlart_namen", {}).get("9280") == "Bonuspunkte",
                   f"Auswahl und Name werden gespeichert ({_a.get('zahlungscodes')}, {_a.get('zahlart_namen')})")
            klient.post("/einrichtung/zahlungsarten", data={"code": ["9005"], "eigene": "1' OR '1",
                                                           "geladen": "1", "aktion": "speichern"}, follow_redirects=False)
            pruefe(config.laden()["auswahl"].get("zahlungscodes") == ["9005", "9280"],
                   "ein unzulaessiger Code wird abgewiesen, nichts gespeichert")
            klient.post("/einrichtung/zahlungsarten", data={"aktion": "vorgabe"}, follow_redirects=False)
            pruefe(config.laden()["auswahl"].get("zahlungscodes") == [], "zurueck auf die Vorgabe")
        finally:
            opera.zahlungscodes_ermitteln = _echt_zc
            _c = config.laden()
            _c["auswahl"]["zahlungscodes"] = _vor_za.get("zahlungscodes", [])
            _c["auswahl"]["zahlart_namen"] = _vor_za.get("zahlart_namen", {})
            _c["auswahl"]["zahlungscodes_bekannt"] = _vor_za.get("zahlungscodes_bekannt", [])
            config.speichern(_c)
        from app.main import reiter_reihe as _rr
        pruefe("mindestbetrag" not in _rr({"auswahl": {"mindestbetrag_brutto": 0}}, {}),
               "ohne Mindestbetrag und ohne Kleinbetraege kein Reiter")
        pruefe("mindestbetrag" in _rr({"auswahl": {"mindestbetrag_brutto": 0}}, {"mindestbetrag": 2}),
               "ohne Mindestbetrag, aber mit liegenden Kleinbetraegen: Reiter bleibt")
        pruefe("mindestbetrag" in _rr({"auswahl": {"mindestbetrag_brutto": "50"}}, {}),
               "mit Mindestbetrag: Reiter da")
        from app.main import _anzeige_tage as _at
        pruefe(_at("abc") == 0 and _at("-3") == 0 and _at(" 14 ") == 14, "Unsinn im Feld heisst: alle")
        # Zeitraum von/bis nach Rechnungsdatum: geht vor "letzte N Tage",
        # beide Grenzen einschliesslich, Reiter und Sortierung behalten ihn.
        _v = (_heute - _td_anz(days=30)).isoformat()
        _b = (_heute - _td_anz(days=10)).isoformat()
        _sz = klient.get(f"/?von={_v}&bis={_b}&tage=7").text
        pruefe("Fenster 20 GmbH" in _sz and "Fenster 2 GmbH" not in _sz and "Fenster 60 GmbH" not in _sz,
               "der Zeitraum von/bis zeigt nur, was dazwischen liegt - und geht vor den Tagen")
        _grenze = (_heute - _td_anz(days=20)).isoformat()
        pruefe("Fenster 20 GmbH" in klient.get(f"/?von={_grenze}&bis={_grenze}").text,
               "beide Grenzen zaehlen mit")
        pruefe("Fenster 20 GmbH" in klient.get(f"/?von={_b}&bis={_v}").text,
               "vertauschte Grenzen werden gedreht")
        _nur_bis = klient.get(f"/?bis={_b}").text
        pruefe("Fenster 60 GmbH" in _nur_bis and "Fenster 2 GmbH" not in _nur_bis,
               "eine Grenze allein genuegt")
        _tmj = (_heute - _td_anz(days=20)).strftime("%d.%m.%Y")
        pruefe("Fenster 20 GmbH" in klient.get(f"/?von={_tmj}&bis={_tmj}").text,
               "TT.MM.JJJJ von Hand getippt geht auch")
        _sz2 = _sz.replace("&amp;", "&")
        pruefe(f'href="/?status=neu&von={_v}&bis={_b}"' in _sz2
               and f"&von={_v}&bis={_b}" in _sz2.split("sortieren=issuedate", 1)[-1][:120]
               and 'type="date" name="von"' in _sz,
               "Reiter und Sortierung behalten den Zeitraum")
        from app.main import _datum as _dt_f
        pruefe(_dt_f("abc") == "" and _dt_f("2026-02-30") == "" and _dt_f("01.03.2026") == "2026-03-01",
               "Unsinn im Datumsfeld heisst: keine Grenze")
    finally:
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no BETWEEN 960001 AND 960003")

    # Eine VERSENDETE Rechnung darf nicht beilaeufig neu erzeugt werden. Vorher
    # schrieb jeder Aufruf die Datei neu — auch das blosse ANSEHEN des XML,
    # denn die Anzeige geht durch dieselbe Funktion. Danach lag dort etwas
    # anderes als beim Kunden, und niemand konnte es sehen.
    _echt_rd2 = ablauf.rechnungsdaten
    ablauf.rechnungsdaten = lambda cfg, bill_no: json.loads(json.dumps(rechnung))
    store.rechnung_anlegen({"bill_no": 980001, "resort": "IHRHAUS", "invoice_no": "V",
                            "issuedate": "2026-09-05", "total_net": 100.0,
                            "total_gross": 119.0, "kunde": "Versendet GmbH",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    try:
        _cfg_v = json.loads(json.dumps(cfg))
        _cfg_v["validierung"]["aktiv"] = False
        _xml1, _pfad1, _ = ablauf.xml_erzeugen(_cfg_v, 980001)
        pruefe(store.rechnung(980001).get("xrechnung_version") == "3.0.2",
               "die Erzeugung haelt fest, in welcher XRechnung-Version die Datei steht")
        _cfg_x = json.loads(json.dumps(_cfg_v))
        _cfg_x["xrechnung"] = {"version": "4.0"}
        _vorher_bytes = _pfad1.read_bytes()
        try:
            ablauf.xml_erzeugen(_cfg_x, 980001)
            pruefe(False, "mit einer unbekannten Version entsteht keine Datei")
        except xml_build.XmlFehler:
            pruefe(_pfad1.read_bytes() == _vorher_bytes,
                   "mit einer unbekannten Version entsteht keine Datei, die alte bleibt")
        # Den Ordner von der Anwendung nennen lassen, nicht selbst ausrechnen:
        # Der Test rechnete ihn gegen das PROGRAMM aus und lag daneben, sobald
        # Programm und Bestand auseinanderfallen — genau der Fehler, den die
        # Trennung verhindern soll.
        _archiv = ablauf._ordner(_cfg_v, "archiv_ordner")
        (_archiv / "980001.xml").write_bytes(b"<Invoice>so ging sie raus</Invoice>")
        store.setzen(980001, status="gesendet", gesendet_am="2026-09-09T16:13:00")
        # Ansehen darf die Datei nicht ersetzen — und muss zeigen, was raus ging.
        _xml2, _pfad2, _ = ablauf.xml_erzeugen(_cfg_v, 980001)
        pruefe(_xml2 == b"<Invoice>so ging sie raus</Invoice>",
               "eine versendete Rechnung kommt aus dem Archiv, nicht neu gebaut")
        pruefe(_pfad1.read_bytes() == _xml1,
               "und die abgelegte Datei bleibt unveraendert")
        _antwort = klient.post("/rechnung/980001/xml", follow_redirects=False)
        # Der Ort ist URL-kodiert, die Leerzeichen also nicht als solche da.
        _ort = _antwort.headers.get("location", "")
        pruefe("versendet" in _ort and "Heutigen" in _ort,
               f"der Knopf sagt es, statt stillschweigend zu ersetzen ({_ort[:80]})")
        pruefe(_pfad1.read_bytes() == _xml1, "auch nach dem Knopfdruck")
        # Wer es ausdruecklich will, kann es trotzdem.
        klient.post("/rechnung/980001/xml", data={"ersetzen": "1"}, follow_redirects=False)
        pruefe(_pfad1.exists(), "mit ausdruecklicher Bestaetigung wird neu erzeugt")
        _seite = klient.get("/rechnung/980001")
        pruefe("Heutigen Stand ablegen (nicht versenden)" in _seite.text,
               "und die Detailseite bietet genau diesen Weg an, ohne Versand zu versprechen")
        pruefe("Trotzdem neu erzeugen" not in _seite.text,
               "der alte, irrefuehrende Knopftext ist weg")
        pruefe("Versendete Fassung ansehen" in _seite.text and "xml.xml?fassung=aktuell" in _seite.text,
               "die Seite trennt die versendete Fassung vom heutigen Stand")
        # Die Ansicht: ohne Angabe die Archivfassung, mit fassung=aktuell neu gebaut.
        pruefe(klient.get("/rechnung/980001/xml.xml").content == b"<Invoice>so ging sie raus</Invoice>",
               "'Versendete Fassung ansehen' zeigt das Archiv")
        _aktuell = klient.get("/rechnung/980001/xml.xml?fassung=aktuell").content
        pruefe(_aktuell != b"<Invoice>so ging sie raus</Invoice>" and b"Invoice" in _aktuell,
               "'Heutigen Stand ansehen' baut neu statt das Archiv zu zeigen")
        pruefe((_archiv / "980001.xml").read_bytes() == b"<Invoice>so ging sie raus</Invoice>",
               "und das Archiv bleibt dabei unberuehrt")
    finally:
        ablauf.rechnungsdaten = _echt_rd2
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no = 980001")

    # Die Wahl der Darstellung auf der Detailseite: gespeichert, sichtbar, und
    # die Seite zeigt die Positionen, die auch hinausgehen.
    store.rechnung_anlegen({"bill_no": 970001, "resort": "IHRHAUS", "invoice_no": "P",
                            "issuedate": "2026-09-05", "total_net": 100.0,
                            "total_gross": 107.0, "kunde": "Gruppe GmbH",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    _echt_r3 = opera.rechnung
    _zwei_gaeste = json.loads(json.dumps(rechnung))
    _zwei_gaeste["header"]["gastname"] = "Musterfrau, Lena"
    _zwei_gaeste["lines"] = [
        {"trx_no": 1, "itemcode": "1000", "itemname": "Übernachtung", "invoicedquantity": 1,
         "lineextensionamountnet": 201.95, "lineextensionamount": 216.09,
         "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7,
         "bruttopreis": 216.09, "gast_resv_name_id": 501, "gast_zimmer": "214",
         "gast_name": "Musterfrau, Lena"},
        {"trx_no": 2, "itemcode": "1000", "itemname": "Übernachtung", "invoicedquantity": 1,
         "lineextensionamountnet": 201.95, "lineextensionamount": 216.09,
         "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7,
         "bruttopreis": 216.09, "gast_resv_name_id": 502, "gast_zimmer": "215",
         "gast_name": "Beispiel, Max"}]
    opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_zwei_gaeste))
    _echt_e3 = opera.empfaenger
    opera.empfaenger = lambda bill_no: []
    _echt_pr3, _echt_pf3, _echt_bf3 = opera.profil, opera.pruefung, opera.buchungsfirma
    opera.profil = lambda cfg, bill_no: {}
    opera.pruefung = lambda cfg, bill_no: {}
    opera.buchungsfirma = lambda bill_no: {}
    try:
        _s = klient.get("/rechnung/970001")
        pruefe("OPERA-Zugriff" not in _s.text,
               "Detailseite: die Rechnungsdaten sind gerechnet, nicht abgebrochen")
        pruefe("Zi. 214 · Musterfrau, Lena" in _s.text and "automatisch: 2 Reservierungen" in _s.text,
               "Detailseite: zwei Gaeste — je Gast vorbelegt, mit Begruendung")
        _a = klient.post("/rechnung/970001/positionen", data={"art": "B"}, follow_redirects=False)
        pruefe(_a.status_code == 303 and store.rechnung(970001)["positionen"] == "B",
               "die Wahl wird gespeichert")
        _s = klient.get("/rechnung/970001")
        pruefe("Zi. 214" not in _s.text and "von Hand gewählt" in _s.text
               and "Vorbelegung wiederherstellen" in _s.text,
               "und die Seite zeigt danach die zusammengefasste Fassung")
        _ablauf.rechnungsdaten(cfg, 970001)  # derselbe Weg wie die Erzeugung
        pruefe(len(_ablauf.rechnungsdaten(cfg, 970001)["lines"]) == 1,
               "die Erzeugung sieht dieselbe Wahl: eine Position")
        klient.post("/rechnung/970001/positionen", data={"art": "Z"}, follow_redirects=False)
        pruefe(store.rechnung(970001)["positionen"] == "B",
               "ein unbekannter Wert wird abgelehnt, die Wahl bleibt")
        klient.post("/rechnung/970001/positionen", data={"art": ""}, follow_redirects=False)
        pruefe(not store.rechnung(970001)["positionen"],
               "leer stellt die Vorbelegung wieder her")
        # Nur wer versenden darf, bestimmt, wie die Rechnung aussieht — und
        # welche Kaeuferreferenz darauf steht. Vorher durfte das jedes Konto.
        auth.anlegen("leser", "Nur-Lesen!42", "ansehen")
        _leser = {main.SITZUNG_COOKIE: auth.anmelden("leser", "Nur-Lesen!42", "127.0.0.1")}
        _a = klient.post("/rechnung/970001/positionen", data={"art": "A"},
                         cookies=_leser, follow_redirects=False)
        pruefe("Berechtigung" in _a.headers.get("location", "")
               and not store.rechnung(970001)["positionen"],
               "ein Konto mit Leserecht kann die Darstellung nicht umschalten")
        _a = klient.post("/rechnung/970001/buyerreference", data={"frei": "PO-LESER"},
                         cookies=_leser, follow_redirects=False)
        pruefe("Berechtigung" in _a.headers.get("location", "")
               and not store.rechnung(970001).get("buyerreference"),
               "und auch die Käuferreferenz nicht")
        _a = klient.post("/rechnung/970001/buyerreference", data={"frei": "PO-4711"},
                         follow_redirects=False)
        pruefe(store.rechnung(970001).get("buyerreference") == "PO-4711",
               "mit Verwaltungsrecht geht beides weiterhin")
        # Passwort eines anderen Zugangs neu setzen: nur mit Verwaltungsrecht,
        # nie fuer sich selbst, und die alten Anmeldungen enden dabei.
        from urllib.parse import unquote as _unq
        auth.anlegen("vergessen", "Altes-Passwort!1", "ansehen")
        _vtok = auth.anmelden("vergessen", "Altes-Passwort!1", "127.0.0.1")
        _a = klient.post("/benutzer/passwort_setzen", data={"name": "vergessen", "neu": "Vom-Leser-1234"},
                         cookies=_leser, follow_redirects=False)
        pruefe("Berechtigung" in _unq(_a.headers.get("location", ""))
               and auth.anmelden("vergessen", "Vom-Leser-1234", "127.0.0.1") is None,
               "ein Konto mit Leserecht kann kein fremdes Passwort setzen")
        _a = klient.post("/benutzer/passwort_setzen", data={"name": "vergessen", "neu": "kurz"},
                         follow_redirects=False)
        pruefe("10 Zeichen" in _unq(_a.headers.get("location", ""))
               and auth.anmelden("vergessen", "kurz", "127.0.0.1") is None,
               "ein zu kurzes Passwort wird abgelehnt")
        _a = klient.post("/benutzer/passwort_setzen", data={"name": "gibt-es-nicht", "neu": "Lang-genug-123"},
                         follow_redirects=False)
        pruefe("gibt es nicht" in _unq(_a.headers.get("location", "")),
               "ein unbekannter Zugang wird gemeldet, nicht angelegt")
        _a = klient.post("/benutzer/passwort_setzen", data={"name": "vergessen", "neu": "Neu-gesetzt-123"},
                         follow_redirects=False)
        pruefe("neu gesetzt" in _unq(_a.headers.get("location", ""))
               and auth.anmelden("vergessen", "Neu-gesetzt-123", "127.0.0.1") is not None
               and auth.anmelden("vergessen", "Altes-Passwort!1", "127.0.0.1") is None,
               "ein Verwalter setzt das Passwort eines anderen Zugangs, das alte gilt nicht mehr")
        pruefe(auth.sitzung(_vtok) is None, "die bisherige Anmeldung dieses Zugangs ist beendet")
        pruefe(any("vergessen" in (e.get("text") or "") and e.get("benutzer") == "pruefer" for e in store.protokoll_lesen(20)),
               "das Protokoll vermerkt, wessen Passwort gesetzt wurde")
        _a = klient.post("/benutzer/passwort_setzen", data={"name": "pruefer", "neu": "Selbst-gesetzt-1"},
                         follow_redirects=False)
        pruefe("eigene" in _unq(_a.headers.get("location", ""))
               and auth.anmelden("pruefer", "Selbst-gesetzt-1", "127.0.0.1") is None,
               "das eigene Passwort geht nur ueber den Weg mit dem bisherigen")
        _seite = klient.get("/benutzer").text
        pruefe("/benutzer/passwort_setzen" in _seite, "die Benutzerseite zeigt Verwaltern das Feld")
        pruefe("/benutzer/passwort_setzen" not in klient.get("/benutzer", cookies=_leser).text,
               "Konten mit Leserecht sehen es nicht")
        auth.loeschen("vergessen")
        auth.loeschen("leser")
        # Eine Rechnung, die nicht in der Arbeitsliste steht: keine Erfolgsmeldung
        # fuer eine Wahl, die nirgends gespeichert wird.
        _vorher = len(store.protokoll_lesen(500, 970099))
        _a = klient.post("/rechnung/970099/positionen", data={"art": "C"}, follow_redirects=False)
        pruefe("Arbeitsliste" in _a.headers.get("location", "")
               and len(store.protokoll_lesen(500, 970099)) == _vorher,
               "ausserhalb der Arbeitsliste: Hinweis statt Erfolgsmeldung, kein Protokolleintrag")
        # Versendet: Die Seite sagt, dass die Tabelle neu gerechnet ist.
        store.setzen(970001, status="gesendet", gesendet_am="2026-09-10T16:13:00",
                     xrechnung_version="3.0.2")
        _s = klient.get("/rechnung/970001")
        pruefe("neu gerechnet" in _s.text and "XRechnung 3.0.2" in _s.text,
               "bei einer versendeten Rechnung verweist die Seite auf die abgelegte Fassung")
        pruefe(any(p["aktion"] == "positionen" for p in store.protokoll_lesen(20, 970001)),
               "die Wahl steht im Verlauf der Rechnung")
    finally:
        opera.rechnung, opera.empfaenger = _echt_r3, _echt_e3
        opera.profil, opera.pruefung, opera.buchungsfirma = _echt_pr3, _echt_pf3, _echt_bf3
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no = 970001")

    # --- Befunde aus dem Code-Review vom 14.09.2026: Oberflaeche --------------
    from urllib.parse import unquote as _uq
    from app import automatik as _automatik, db
    _echt_r12, _echt_e12 = opera.rechnung, opera.empfaenger
    _echt_pr12, _echt_pf12, _echt_bf12 = opera.profil, opera.pruefung, opera.buchungsfirma
    opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(rechnung))
    opera.empfaenger = lambda bill_no: [{"email": "a@firma.example", "quelle": "Profil", "rolle": "Zahler"},
                                        {"email": "b@firma.example", "quelle": "Profil", "rolle": "Zahler"}]
    opera.profil = lambda cfg, bill_no: {}
    opera.pruefung = lambda cfg, bill_no: {}
    opera.buchungsfirma = lambda bill_no: {}
    store.rechnung_anlegen({"bill_no": 970020, "resort": "IHRHAUS", "kunde": "Formular GmbH",
                            "total_gross": 3688.57}, 0)
    auth.anlegen("leser2", "Nur-Lesen!42", "ansehen")
    _l2 = {main.SITZUNG_COOKIE: auth.anmelden("leser2", "Nur-Lesen!42", "127.0.0.1")}
    try:
        # Befund 3: Die Auswahl gewinnt gegen das (leere) Freitextfeld.
        store.setzen(970020, empfaenger="a@firma.example", status="neu")
        _s = klient.get("/rechnung/970020")
        pruefe('name="frei" value=""' in _s.text, "B3: das Freitextfeld ist nicht mit dem alten Empfaenger vorbelegt")
        klient.post("/rechnung/970020/empfaenger", data={"email": "b@firma.example", "frei": ""},
                    follow_redirects=False)
        pruefe(store.rechnung(970020)["empfaenger"] == "b@firma.example",
               "B3: eine andere Adresse anklicken speichert diese Adresse")
        klient.post("/rechnung/970020/empfaenger", data={"email": "", "frei": ""}, follow_redirects=False)
        pruefe(not store.rechnung(970020)["empfaenger"], "B3: der Empfaenger laesst sich entfernen")
        _a = klient.post("/rechnung/970020/empfaenger", data={"frei": "x@a.example; y@b.example"},
                         follow_redirects=False)
        pruefe(not store.rechnung(970020)["empfaenger"] and "gültige" in _uq(_a.headers.get("location", "")),
               "B19: zwei Adressen in einem Feld werden nicht gespeichert")
        klient.post("/rechnung/970020/buyerreference", data={"wert": "PO-1", "frei": ""}, follow_redirects=False)
        pruefe(store.rechnung(970020)["buyerreference"] == "PO-1", "B3: bei BT-10 gewinnt die Auswahl ebenso")
        klient.post("/rechnung/970020/buyerreference", data={"wert": "", "frei": ""}, follow_redirects=False)
        pruefe(not store.rechnung(970020)["buyerreference"], "B3: und 'automatisch' stellt BT-10 zurueck")
        # Befund 49: Ein Empfaenger gibt die Sichtpruefung nicht frei.
        store.setzen(970020, status="pruefung", fehler="Firma hängt an der Reservierung")
        klient.post("/rechnung/970020/empfaenger", data={"email": "a@firma.example"}, follow_redirects=False)
        _r = store.rechnung(970020)
        pruefe(_r["status"] == "pruefung" and _r["empfaenger"] == "a@firma.example",
               f"B49: ein Empfaenger holt den Beleg nicht aus der Pruefung ({_r['status']})")
        _a = klient.post("/rechnung/970020/freigeben", cookies=_l2, follow_redirects=False)
        pruefe(store.rechnung(970020)["status"] == "pruefung", "B49: Freigeben nur mit Verwaltungsrecht")
        klient.post("/rechnung/970020/freigeben", follow_redirects=False)
        pruefe(store.rechnung(970020)["status"] == "bereit" and any(
            p["aktion"] == "freigegeben" for p in store.protokoll_lesen(20, 970020)),
            "B49: 'Prüfung abgeschlossen' gibt frei und vermerkt es")
        store.setzen(970020, status="fehler", fehler=ablauf.VERSAND_OFFEN)
        klient.post("/rechnung/970020/freigeben", follow_redirects=False)
        pruefe(store.rechnung(970020)["status"] == "fehler",
               "B47: ein Versand mit offenem Ergebnis laesst sich nicht einfach freigeben")
        # Befund 9: Rechte je Aktion
        store.setzen(970020, status="bereit", fehler=None)
        for _pfad, _daten in (("/rechnung/970020/zuruecklegen", {}), ("/aufnehmen", {"bill_no": "970020"}),
                              ("/einlesen", {"tage": "365"}), ("/rechnung/970020/xml", {"ersetzen": "1"}),
                              ("/konfiguration/dbtest", {}), ("/update/pruefen", {})):
            _a = klient.post(_pfad, data=_daten, cookies=_l2, follow_redirects=False)
            pruefe("Berechtigung" in _uq(_a.headers.get("location", "")),
                   f"B9: {_pfad} braucht Verwaltungsrecht")
        pruefe(store.rechnung(970020)["status"] == "bereit", "B9: der Leser hat nichts zurueckgelegt")
        _s = klient.get("/", cookies=_l2)
        pruefe('action="/einlesen"' not in _s.text, "B9: der Leser sieht den Einlese-Knopf nicht")
        # Zuruecklegen und wieder aufnehmen
        store.setzen(970020, status="gesendet")
        klient.post("/rechnung/970020/zuruecklegen", follow_redirects=False)
        pruefe(store.rechnung(970020)["status"] == "gesendet", "B9: eine versendete Rechnung wird nicht zurueckgelegt")
        store.setzen(970020, status="bereit")
        klient.post("/rechnung/970020/zuruecklegen", follow_redirects=False)
        klient.post("/rechnung/970020/wieder_aufnehmen", follow_redirects=False)
        pruefe(store.rechnung(970020)["status"] == "pruefung", "eine zurueckgelegte Rechnung laesst sich wieder aufnehmen — in die Pruefung")
        # Befund 7: GET xml.xml schreibt nichts
        store.setzen(970020, fehler="Grund bleibt", pruefbefund=None, xml_pfad=None)
        klient.get("/rechnung/970020/xml.xml")
        _r = store.rechnung(970020)
        pruefe(_r["fehler"] == "Grund bleibt" and not _r["xml_pfad"], "B7: 'XML ansehen' veraendert nichts")
        # Befund 29: offene Weiterleitung
        from app.main import _zurueck
        pruefe(all(_zurueck(w) == "/" for w in ("/\\evil.example", "/\t/evil.example", "//evil", "/x:y")),
               "B29: keine Weiterleitung auf fremde Seiten")
        pruefe(_zurueck("/?status=pruefung&sortieren=kunde") == "/?status=pruefung&sortieren=kunde",
               "B29: eigene Listenadressen bleiben erlaubt")
        # Befund 39: Zugangsname im JavaScript
        _s = klient.get("/benutzer")
        pruefe("this.dataset.frage" in _s.text and "confirm('Zugang" not in _s.text,
               "B39: der Zugangsname steht nicht im JavaScript")
        # Befund 36: Konfigurationseingaben
        _vor = config.laden()
        _a = klient.post("/konfiguration", data={"automatik.wartezeit_minuten": "49,90x"}, follow_redirects=False)
        pruefe(_a.status_code == 303 and "keine Zahl" in _uq(_a.headers.get("location", "")),
               "B36: eine ungueltige Zahl gibt eine Meldung statt HTTP 500")
        klient.post("/konfiguration", data={"automatik.wartezeit_minuten": ""}, follow_redirects=False)
        pruefe(config.laden()["automatik"]["wartezeit_minuten"] == _vor["automatik"]["wartezeit_minuten"],
               "B36: eine geleerte Wartezeit wird nicht zu 0")
        _a = klient.post("/konfiguration", data={"server.erlaubte_netze": "10.0.0.0/33"}, follow_redirects=False)
        pruefe("kein gültiges Netz" in _uq(_a.headers.get("location", "")), "B36: ein ungueltiges Netz wird abgelehnt")
        _a = klient.post("/konfiguration", data={"server.erlaubte_netze": "10.0.0.0/8"}, follow_redirects=False)
        pruefe("ausgesperrt" in _uq(_a.headers.get("location", ""))
               and config.laden()["server"]["erlaubte_netze"] == _vor["server"]["erlaubte_netze"],
               "B36: wer sich selbst aussperren wuerde, speichert nicht")
        # Netzfilter abschaltbar (mehrere Haeuser, VPN). Der Test laeuft als
        # 127.0.0.1 — "10.0.0.0/8" schliesst ihn also aus.
        _s = klient.get("/konfiguration")
        pruefe('name="server.netzfilter_aktiv"' in _s.text and "server.netzfilter_aktiv" in _s.text.split('name="_schalter"')[1][:2000],
               "Netzfilter: Schalter steht auf der Seite und in der Schalterliste")
        _a = klient.post("/konfiguration", data={"_schalter": "server.netzfilter_aktiv",
                                                 "server.erlaubte_netze": "10.0.0.0/8"},
                         follow_redirects=False)
        _n = config.laden()["server"]
        pruefe("ausgesperrt" not in _uq(_a.headers.get("location", ""))
               and _n["netzfilter_aktiv"] is False and _n["erlaubte_netze"] == ["10.0.0.0/8"],
               "Netzfilter aus: eine Liste ohne die eigene Adresse wird gespeichert, nicht ausgesperrt")
        pruefe(klient.get("/konfiguration").status_code == 200,
               "Netzfilter aus: Zugriff von ausserhalb der Liste geht")
        pruefe("Netzfilter ausgeschaltet" in str(store.protokoll_lesen(20)),
               "Netzfilter aus: das Abschalten steht im Protokoll")
        _a = klient.post("/konfiguration", data={"_schalter": "server.netzfilter_aktiv",
                                                 "server.netzfilter_aktiv": "1"},
                         follow_redirects=False)
        pruefe("ausgesperrt" in _uq(_a.headers.get("location", ""))
               and config.laden()["server"]["netzfilter_aktiv"] is False,
               "Netzfilter: Einschalten, das den Speichernden aussperren wuerde, wird abgelehnt")
        _a = klient.post("/konfiguration", data={"_schalter": "server.netzfilter_aktiv",
                                                 "server.netzfilter_aktiv": "1",
                                                 "server.erlaubte_netze": ", ".join(_vor["server"]["erlaubte_netze"])},
                         follow_redirects=False)
        pruefe(config.laden()["server"]["netzfilter_aktiv"] is True
               and config.laden()["server"]["erlaubte_netze"] == _vor["server"]["erlaubte_netze"]
               and "Netzfilter eingeschaltet" in str(store.protokoll_lesen(20)),
               "Netzfilter: wieder eingeschaltet mit der alten Liste, steht im Protokoll")
        # Befund 16: Automatik folgt dem Schalter der Konfigurationsseite
        _automatik.stoppen()
        klient.post("/konfiguration", data={"_schalter": "automatik.aktiv", "automatik.aktiv": "1",
                                            "automatik.testlauf": "1"}, follow_redirects=False)
        pruefe(_automatik.zustand()["laeuft"], "B16: 'Automatik eingeschaltet' startet sie sofort")
        klient.post("/konfiguration", data={"_schalter": "automatik.aktiv"}, follow_redirects=False)
        pruefe(not _automatik.zustand()["laeuft"], "B16: und ausgeschaltet haelt sie an")
        # Ein laufender Automatiklauf: sichtbar, und die Knoepfe, die sonst
        # ins Leere liefen, sind gesperrt.
        _automatik._laeuft.set()
        try:
            _s = klient.get("/rechnung/970020")
            pruefe("Automatik arbeitet" in _s.text and "so lange gesperrt" in _s.text,
                   "ein laufender Automatiklauf steht in der Kopfzeile und im Hinweis")
            pruefe(_automatik.zustand()["arbeitet"], "und der Zustand sagt es ebenfalls")
            _a = klient.post("/einlesen", data={"tage": "30"}, follow_redirects=False)
            pruefe("Automatiklauf arbeitet gerade" in _uq(_a.headers.get("location", "")),
                   "Einlesen sagt, dass gerade ein Lauf arbeitet")
            _a = klient.post("/automatik/jetzt", follow_redirects=False)
            pruefe("Automatiklauf arbeitet gerade" in _uq(_a.headers.get("location", "")),
                   "ein zweiter Durchlauf wird nicht angestossen")
            store.setzen(970020, status="bereit", empfaenger="a@firma.example")
            _a = klient.post("/rechnung/970020/senden", follow_redirects=False)
            pruefe("Automatiklauf arbeitet gerade" in _uq(_a.headers.get("location", ""))
                   and store.rechnung(970020)["status"] == "bereit",
                   "und der Versand von Hand wartet nicht stumm, sondern sagt es")
        finally:
            _automatik._laeuft.clear()
        # Und ohne laufenden Lauf ist alles wieder frei.
        _s = klient.get("/rechnung/970020")
        pruefe("Automatik arbeitet" not in _s.text, "danach ist der Hinweis wieder weg")

        # N3: Ein Versand mit offenem Ergebnis laesst sich klaeren.
        store.setzen(970020, status="fehler", fehler=ablauf.VERSAND_OFFEN, empfaenger="a@firma.example")
        _s = klient.get("/rechnung/970020")
        pruefe("Ist die Mail hinausgegangen?" in _s.text, "N3: die Seite fragt nach dem Ergebnis")
        klient.post("/rechnung/970020/versand_klaeren", data={"ergebnis": "nicht_gesendet"},
                    follow_redirects=False)
        _r = store.rechnung(970020)
        pruefe(_r["status"] == "bereit" and ablauf.VERSAND_OFFEN not in (_r["fehler"] or ""),
               f"N3: 'nichts ging hinaus' gibt die Rechnung wieder frei ({_r['status']})")
        store.setzen(970020, status="fehler", fehler=ablauf.VERSAND_OFFEN)
        klient.post("/rechnung/970020/versand_klaeren", data={"ergebnis": "gesendet"},
                    follow_redirects=False)
        _r = store.rechnung(970020)
        pruefe(_r["status"] == "gesendet" and _r["gesendet_am"],
               "N3: 'die Mail ist raus' vermerkt sie als versendet, ohne sie erneut zu schicken")
        _a = klient.post("/rechnung/970020/versand_klaeren", data={"ergebnis": "gesendet"},
                         cookies=_l2, follow_redirects=False)
        pruefe("Berechtigung" in _uq(_a.headers.get("location", "")), "N3: nur mit Verwaltungsrecht")
        store.setzen(970020, status="neu", fehler=None, gesendet_am=None)
        # N9: Pflicht ohne Validierung ist eine Falle.
        _a = klient.post("/konfiguration", data={"_schalter": "validierung.aktiv,validierung.pflicht",
                                                 "validierung.pflicht": "1"}, follow_redirects=False)
        pruefe("NICHT GESPEICHERT" in _uq(_a.headers.get("location", ""))
               and config.laden()["validierung"]["aktiv"],
               "N9: 'Pflicht' ohne eingeschaltete Validierung wird nicht gespeichert")
        # N5: Kein Datenbanktest mitten im Automatiklauf.
        _automatik._laeuft.set()
        try:
            _a = klient.post("/konfiguration/dbtest", follow_redirects=False)
            pruefe("Automatiklauf arbeitet gerade" in _uq(_a.headers.get("location", "")),
                   "N5: der Datenbanktest wartet, statt dem Lauf die Verbindung wegzunehmen")
            _abbrueche = []
            _echt_stop = db.stop
            db.stop = lambda: _abbrueche.append(1)
            try:
                klient.post("/konfiguration", data={"mail.bcc": "kopie@haus.example"},
                            follow_redirects=False)
                pruefe(not _abbrueche, "N5: auch das Speichern trennt die Verbindung dann nicht")
            finally:
                db.stop = _echt_stop
        finally:
            _automatik._laeuft.clear()

        # Befund 40: Formeln in der Pflegeliste
        store.setzen(970020, status="neu", empfaenger=None, kunde="=HYPERLINK(\"http://x\")", name_id=5)
        opera.empfaenger = lambda bill_no: []
        _csv = klient.get("/pflegeliste.csv").text
        pruefe(";'=HYPERLINK" in _csv, "B40: ein Kundenname mit = wird in der Pflegeliste nicht als Formel ausgefuehrt")
    finally:
        opera.rechnung, opera.empfaenger = _echt_r12, _echt_e12
        opera.profil, opera.pruefung, opera.buchungsfirma = _echt_pr12, _echt_pf12, _echt_bf12
        auth.loeschen("leser2")
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no = 970020")

    # --- Suche: Arbeitsliste UND OPERA ------------------------------------
    # Wer eine Rechnungsnummer vom Kunden bekommt, sucht danach. Steht sie
    # nicht in der Arbeitsliste — zu alt fuers Zeitfenster, aussortiert oder nie
    # eingelesen —, waere sie in dieser Anwendung sonst unauffindbar.
    for _nr, _kunde, _empf in ((940001, "Suchbar GmbH", "a@suchbar.de"),
                               (940002, "Andere AG", "b@andere.de")):
        store.rechnung_anlegen({"bill_no": _nr, "resort": "IHRHAUS", "invoice_no": f"R-{_nr}",
                                "issuedate": "2026-09-07", "total_net": 100.0,
                                "total_gross": 119.0, "kunde": _kunde,
                                "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
        store.setzen(_nr, empfaenger=_empf)
    store.setzen(940001, gastname="Müller, Hans", zimmer="1412")
    store.setzen(940002, gastname="Schmidt, Eva", zimmer="207")
    _echt_such = opera.suchen
    _stub_such = lambda cfg, begriff: (
        [{"bill_no": 940003, "invoice_no": "R-940003", "issuedate": "2026-05-02",
          "document_type": "INVOICE", "beleg_status": "OK", "total_net": 500.0,
          "total_gross": 595.0, "account_code": 4711, "name_id": 8888,
          "company_name": "Alt GmbH", "city_ledger": 0.0, "empfaenger_typ": "COMPANY",
          "empfaenger_land": "DE", "kunde": "Alt GmbH", "firmenbezug": "EMPFAENGER"},
         {"bill_no": 940001, "invoice_no": "R-940001", "issuedate": "2026-09-07",
          "document_type": "INVOICE", "beleg_status": "OK", "total_net": 100.0,
          "total_gross": 119.0, "account_code": None, "name_id": 7777,
          "company_name": "Suchbar GmbH", "city_ledger": 0.0, "empfaenger_typ": "COMPANY",
          "empfaenger_land": "DE", "kunde": "Suchbar GmbH", "firmenbezug": "EMPFAENGER"}]
        if "94000" in begriff else [])
    opera.suchen = _stub_such
    try:
        pruefe([r["bill_no"] for r in store.liste(suche="Suchbar")] == [940001],
               "die Suche findet den Kunden in der Arbeitsliste")
        pruefe([r["bill_no"] for r in store.liste(suche="940002")] == [940002],
               "und die Rechnungsnummer")
        pruefe([r["bill_no"] for r in store.liste(suche="b@andere")] == [940002],
               "und die Empfängeradresse")
        pruefe(store.liste(suche="gibtesnicht") == [], "ein Fehlgriff liefert nichts")
        pruefe([r["bill_no"] for r in store.liste(suche="Schmidt")] == [940002],
               "die Suche findet den Gastnamen")
        pruefe([r["bill_no"] for r in store.liste(suche="Mueller")] == [940001],
               "auch in der anderen Umlautschreibweise")
        pruefe([r["bill_no"] for r in store.liste(suche="207")] == [940002],
               "und die Zimmernummer")
        pruefe(940001 not in [r["bill_no"] for r in store.liste(suche="412")],
               "das Zimmer wird genau verglichen: 412 trifft nicht Zimmer 1412")
        # Nachtrag fuer Altbestand: nur lesend, nichts anlegen.
        with store.verbindung() as con:
            con.execute("UPDATE rechnungen SET gast_gelesen = NULL, gastname = NULL, zimmer = NULL "
                        "WHERE bill_no IN (940001, 940002)")
            con.execute("UPDATE rechnungen SET gast_gelesen = '2026-01-01', anzeige_stand = ? "
                        "WHERE bill_no NOT IN (940001, 940002)", (store.ANZEIGE_STAND,))
        _gefragt = []

        def _such_nach(cfg, begriff):
            _gefragt.append(begriff)
            if begriff == "940001":
                return [{"bill_no": 940001, "gastname": "Müller, Hans", "zimmer": "1412",
                         "ersteller_id": 1876},
                        {"bill_no": 99940001, "gastname": "Falsch", "zimmer": "1"}]
            return []
        opera.suchen = _such_nach
        _vorher_n = len(store.liste(limit=100000))
        _n = ablauf.anzeige_nachholen(cfg)
        pruefe(_n == 2 and sorted(_gefragt) == ["940001", "940002"],
               f"der Nachtrag fragt je Beleg ohne Gast einmal nach ({_gefragt})")
        pruefe(store.rechnung(940001)["gastname"] == "Müller, Hans"
               and store.rechnung(940001)["zimmer"] == "1412",
               "und uebernimmt nur die Zeile mit genau dieser Nummer")
        pruefe(store.rechnung(940002)["gast_gelesen"] and not store.rechnung(940002)["gastname"],
               "ein Beleg, den OPERA nicht findet, wird vermerkt und nicht erneut gefragt")
        pruefe(len(store.liste(limit=100000)) == _vorher_n and store.rechnung(99940001) is None,
               "der Nachtrag legt nichts an")
        _gefragt.clear()
        pruefe(ablauf.anzeige_nachholen(cfg) == 0 and not _gefragt, "ein zweiter Lauf fragt nichts mehr")
        with store.verbindung() as con:
            con.execute("UPDATE rechnungen SET gast_gelesen = NULL WHERE bill_no IN (940001, 940002)")
        opera.suchen = lambda cfg, begriff: (_ for _ in ()).throw(RuntimeError("ORA-12170"))
        pruefe(ablauf.anzeige_nachholen(cfg) == 0
               and store.rechnung(940001)["gast_gelesen"] is None,
               "faellt OPERA aus, endet der Nachtrag und der naechste Lauf macht weiter")
        opera.suchen = _stub_such
        store.setzen(940002, gastname="Schmidt, Eva", zimmer="207")
        store.setzen(940001, zimmer="A12")
        pruefe(940001 in [r["bill_no"] for r in store.liste(suche="a12")],
               "Zimmer ohne Ruecksicht auf Gross- und Kleinschreibung")
        store.setzen(940001, zimmer="1412")
        opera.suchen = _stub_such
        store.setzen(940002, zimmer="940003")
        _sz = klient.get("/?suche=940003").text
        pruefe("gehören <strong>nicht</strong>" in _sz,
               "trifft der Begriff ein Zimmer, sagt der OPERA-Abschnitt, dass seine Treffer Nummern sind")
        pruefe("gehören <strong>nicht</strong>" not in klient.get("/?suche=940001").text,
               "ohne Zimmertreffer kein solcher Hinweis")
        store.setzen(940002, zimmer="207")
        # --- Erstellt von (1.11.0) ---
        pruefe(store.rechnung(940001)["ersteller_id"] == 1876,
               "der Nachtrag uebernimmt auch die Nummer des Erstellers")
        # Altbestand aus 1.10.0: Gast schon gelesen, Stand 1 -> wird erneut nachgeholt
        with store.verbindung() as con:
            con.execute("UPDATE rechnungen SET gast_gelesen = '2026-12-01', anzeige_stand = 1, "
                        "ersteller_id = NULL WHERE bill_no = 940002")
        opera.suchen = lambda cfg, begriff: ([{"bill_no": 940002, "gastname": "Schmidt, Eva",
                                               "zimmer": "207", "ersteller_id": 736}]
                                             if begriff == "940002" else [])
        ablauf.anzeige_nachholen(cfg)
        pruefe(store.rechnung(940002)["ersteller_id"] == 736
               and store.rechnung(940002)["anzeige_stand"] == store.ANZEIGE_STAND,
               "Belege aus 1.10.0 bekommen den Ersteller nachgetragen")
        _echt_bn = opera.benutzernamen
        _bn_gefragt = []
        def _bn(cfg, ids):
            _bn_gefragt.append(sorted(ids))
            return {1876: "Anna Ärmel"}
        opera.benutzernamen = _bn
        try:
            ablauf.namen_aufloesen(cfg)
            pruefe(_bn_gefragt == [[736, 1876]], f"Namen werden je Ersteller einmal gefragt ({_bn_gefragt})")
            pruefe(store.rechnung(940001)["erstellt_von"] == "Anna Ärmel"
                   and store.rechnung(940002)["erstellt_von"] is None,
                   "der aufloesbare bekommt den vollen Namen, der andere bleibt offen")
            _bn_gefragt.clear()
            ablauf.namen_aufloesen(cfg)
            pruefe(_bn_gefragt == [], "ein nicht aufloesbarer Ersteller wird nicht gleich wieder gefragt")
            ablauf._namen_versucht.clear()
            ablauf.namen_aufloesen(cfg)
            pruefe(_bn_gefragt == [[736]], "nach der Wartezeit wieder, ein Ersteller mit Namen nie")
            opera.benutzernamen = lambda cfg, ids: (_ for _ in ()).throw(RuntimeError("ORA-00942"))
            ablauf._namen_versucht.clear()
            pruefe(ablauf.namen_aufloesen(cfg) == 0, "fehlendes Recht haelt nichts an")
            _echt_eon = store.ersteller_ohne_namen
            store.ersteller_ohne_namen = lambda: (_ for _ in ()).throw(RuntimeError("database is locked"))
            try:
                pruefe(ablauf.namen_aufloesen(cfg) == 0, "auch ein Fehler der Arbeitsliste wirft nicht")
            finally:
                store.ersteller_ohne_namen = _echt_eon
        finally:
            opera.benutzernamen = _echt_bn
        _echt_abf = opera.db.abfrage
        opera.db.abfrage = lambda sql, p=None: (_ for _ in ()).throw(RuntimeError("ORA-01031: insufficient privileges"))
        try:
            pruefe(opera.benutzernamen(cfg, [1, 2]) == {}, "ohne Leserecht liefert benutzernamen nichts, ohne Fehler")
        finally:
            opera.db.abfrage = _echt_abf
        opera.db.abfrage = lambda sql, p=None: ([{"benutzer_id": 5, "login": "AMUELLER", "voller_name": "  "}]
                                                if p and p.get("benutzer_id") == 5 else
                                                [{"benutzer_id": 6, "login": "X", "voller_name": "Bernd  Brot"}])
        try:
            pruefe(opera.benutzernamen(cfg, [5, 6]) == {5: "AMUELLER", 6: "Bernd Brot"},
                   "ohne Namen am Profil steht der Login")
        finally:
            opera.db.abfrage = _echt_abf
        # Wechselt der Ersteller in OPERA, gilt der alte Name nicht mehr
        store.anzeige_nachtragen([{"bill_no": 940001, "gastname": "Müller, Hans", "zimmer": "1412",
                                   "ersteller_id": 1876}])
        pruefe(store.rechnung(940001)["erstellt_von"] == "Anna Ärmel",
               "gleicher Ersteller: der Name bleibt")
        opera.suchen = _stub_such
        _se = klient.get("/?suche=Ärmel").text
        pruefe("Anna Ärmel" in _se and "Erstellt von</a>" in _se,
               "die Uebersicht zeigt den Ersteller und findet ihn")
        pruefe(940001 in [r["bill_no"] for r in store.liste(suche="aermel")],
               "auch in der anderen Umlautschreibweise")
        pruefe("Benutzer 736" in klient.get("/?suche=940002").text,
               "ohne lesbaren Namen steht die Benutzernummer")
        pruefe([r["bill_no"] for r in store.liste(suche="Benutzer 736")] == [940002],
               "und sie ist so suchbar, wie sie dasteht")
        pruefe(940002 not in [r["bill_no"] for r in store.liste(suche="736")],
               "eine reine Zahl trifft nicht 'Benutzer 736'")
        # --- Filter "Erstellt von" (1.12.0) ---
        with store.verbindung() as con:
            _ich = (con.execute("SELECT benutzer FROM sitzungen ORDER BY laeuft_ab DESC LIMIT 1").fetchone()
                    or [""])[0]
        try:
            _f1r = klient.post("/ansicht/ersteller", data={"ersteller": "1876", "tage": "0"},
                               follow_redirects=False)
            pruefe(_f1r.status_code == 303 and _f1r.headers.get("location") == "/?tage=0",
                   f"Filter setzen leitet zur Liste mit derselben Ansicht ({_f1r.headers.get('location')})")
            _f1 = klient.get("/?tage=0").text
            pruefe("/rechnung/940001?" in _f1 and "/rechnung/940002?" not in _f1,
                   "der Filter zeigt nur die Rechnungen des gewaehlten Erstellers")
            pruefe("1 ausgewählt" in _f1 and "gefiltert nach" in _f1,
                   "die Auswahl steht im Filter, der Hinweis unter der Liste nennt ihn")
            klient.get("/?ersteller=736&ersteller_setzen=1&alle=1&tage=0")
            pruefe(store.ersteller_filter_lesen(_ich) == [1876],
                   "ein GET (Zurueck-Knopf, Lesezeichen) aendert die Auswahl nicht")
            pruefe("1 von " in _f1, "unter der Liste steht 'X von N', nicht 'alle N'")
            _f2 = klient.get("/?tage=0").text
            pruefe("/rechnung/940001?" in _f2 and "/rechnung/940002?" not in _f2,
                   "die Auswahl bleibt gespeichert, auch ohne Angabe in der Adresse")
            _f3 = klient.get("/?suche=Schmidt").text
            pruefe("/rechnung/940002?" in _f3 and "gilt gerade nicht" in _f3,
                   "eine Suche geht ueber alle und sagt es")
            pruefe(store.ersteller_filter_lesen("ein_anderer") == [],
                   "der Filter gilt je angemeldetem Benutzer")
            _ids = [r["bill_no"] for r in store.liste(ersteller=[1876, 736], limit=100000)]
            pruefe(940001 in _ids and 940002 in _ids and 900005 not in _ids,
                   "mehrere Ersteller zugleich (die eigene Schicht)")
            with store.verbindung() as con:
                _ohne = con.execute("SELECT bill_no FROM rechnungen WHERE ersteller_id IS NULL LIMIT 1").fetchone()
            if _ohne:
                pruefe(_ohne[0] in [r["bill_no"] for r in store.liste(ersteller=[store.OHNE_ERSTELLER], limit=100000)],
                       "'ohne Angabe' findet Rechnungen ohne bekannten Ersteller")
            _wahl = {e["id"]: e for e in store.ersteller_auswahl()}
            pruefe(_wahl.get(1876, {}).get("name") == "Anna Ärmel"
                   and _wahl.get(736, {}).get("name") == "Benutzer 736",
                   "die Auswahl nennt Namen, ohne Namen die Benutzernummer")
            # Ein gespeicherter Ersteller ohne Rechnungen filtert nicht unsichtbar
            store.ersteller_filter_setzen(_ich, [999999])
            _f5 = klient.get("/?tage=0").text
            pruefe("/rechnung/940001?" in _f5 and "<strong>alle</strong>" in _f5,
                   "ein Ersteller ohne Rechnungen in der Liste filtert nicht weiter")
            pruefe(store.ersteller_filter_lesen(_ich) == [],
                   "und er wird dauerhaft entfernt, damit er spaeter nicht unbemerkt wieder greift")
            # "ohne Angabe" = NULL und 0
            store.setzen(940002, ersteller_id=0)
            pruefe(940002 in [r["bill_no"] for r in store.liste(ersteller=[store.OHNE_ERSTELLER], limit=100000)],
                   "'ohne Angabe' findet auch eine gespeicherte 0")
            store.setzen(940002, ersteller_id=736)
            store.ersteller_filter_setzen("weg", [1876])
            store.ersteller_filter_loeschen("weg")
            pruefe(store.ersteller_filter_lesen("weg") == [], "der Filter faellt mit dem Zugang weg")
        finally:
            klient.post("/ansicht/ersteller", data={"alle": "1", "tage": "0"})
            _f4 = klient.get("/?tage=0").text
        pruefe("/rechnung/940002?" in _f4 and "/rechnung/940001?" in _f4,
               "'Alle Ersteller' hebt den Filter auf")
        _so2 = [r["bill_no"] for r in store.liste(sortieren="erstellt_von", richtung="auf")
                if r["bill_no"] in (940001, 940002)]
        pruefe(_so2 == [940001, 940002], f"sortiert nach Erstellt von, wie angezeigt ({_so2})")
        store.anzeige_nachtragen([{"bill_no": 940001, "gastname": "Müller, Hans", "zimmer": "1412"}])
        pruefe(store.rechnung(940001)["ersteller_id"] == 1876
               and store.rechnung(940001)["erstellt_von"] == "Anna Ärmel",
               "eine Zeile ohne Ersteller-Spalte laesst den Ersteller stehen")
        _sg = klient.get("/?suche=Schmidt").text
        pruefe("Gast</a>" in _sg and "Zimmer</a>" in _sg
               and "Schmidt, Eva" in _sg and ">207<" in _sg,
               "die Uebersicht zeigt Gast und Zimmer als eigene Spalten")
        _so = [r["bill_no"] for r in store.liste(sortieren="zimmer", richtung="auf")
               if r["bill_no"] in (940001, 940002)]
        pruefe(_so == [940002, 940001], f"nach Zimmer sortierbar, 207 vor 1412 ({_so})")
        _s = klient.get("/?suche=940001")
        pruefe("In OPERA gefunden" in _s.text, "die Seite zeigt auch die OPERA-Treffer")
        pruefe("steht schon in der Liste" in _s.text,
               "ein bereits bekannter Beleg wird als solcher gekennzeichnet")
        pruefe("940003" in _s.text and "In die Liste holen" in _s.text,
               "ein unbekannter bekommt einen Knopf")
        # Eine Suche ohne Ziffern fragt OPERA gar nicht erst — dort wird nach
        # Nummern gesucht, nicht nach Namen.
        _s2 = klient.get("/?suche=Suchbar")
        pruefe("In OPERA gefunden" not in _s2.text,
               "eine reine Namenssuche belastet OPERA nicht")
        # Und eine Stoerung in OPERA darf die Liste nicht mitreissen.
        opera.suchen = lambda cfg, begriff: (_ for _ in ()).throw(
            RuntimeError("ORA-12170: TNS:Connect timeout"))
        _s3 = klient.get("/?suche=940001")
        pruefe(_s3.status_code == 200 and "ORA-12170" in _s3.text,
               "faellt OPERA aus, bleibt die Arbeitsliste sichtbar und sagt es")
        # In die Liste holen: Anders als beim Einlesen wird NICHT gefiltert —
        # wer eine bestimmte Rechnung anfordert, soll sie bekommen. Wuerde sie
        # beim Einlesen durchfallen, kommt sie mit dem Grund in die
        # Sichtpruefung, statt stillschweigend zu verschwinden.
        opera.suchen = _stub_such
        opera.empfaenger = lambda bill_no: [{"email": "alt@altgmbh.de"}]
        _m = klient.post("/aufnehmen", data={"bill_no": "940003"}, follow_redirects=False)
        _neu = store.rechnung(940003)
        pruefe(_neu is not None, "die gefundene Rechnung landet in der Arbeitsliste")
        pruefe(_neu and _neu.get("empfaenger") == "alt@altgmbh.de",
               "samt gefundener Adresse")
        pruefe(_neu and _neu["status"] == "neu",
               f"eine unauffaellige Rechnung kommt normal an ({_neu and _neu['status']})")
        # Dieselbe Rechnung noch einmal: kein zweiter Datensatz.
        klient.post("/aufnehmen", data={"bill_no": "940003"}, follow_redirects=False)
        pruefe(len([r for r in store.liste() if r["bill_no"] == 940003]) == 1,
               "ein zweiter Versuch legt sie nicht doppelt an")
        # Und eine, die beim Einlesen durchgefallen waere: Ausland.
        opera.suchen = lambda cfg, begriff: [dict(_stub_such(cfg, begriff)[0],
                                                  bill_no=940004, empfaenger_land="US")]
        klient.post("/aufnehmen", data={"bill_no": "940004"}, follow_redirects=False)
        _aus = store.rechnung(940004)
        pruefe(_aus and _aus["status"] == "pruefung"
               and "Ausland" in (_aus.get("fehler") or ""),
               f"ein auslaendischer Beleg kommt in die Prüfung, nicht in den Versand "
               f"({_aus and _aus.get('fehler')})")
        pruefe(_aus and "Von Hand aufgenommen" in (_aus.get("fehler") or ""),
               "und es steht dabei, dass jemand ihn ausdruecklich geholt hat")
    finally:
        opera.suchen = _echt_such
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no >= 940001")

    # Filter: Beschriftung und Anzahl. Vorher stand dort der Datenbankwert.
    _f = klient.get("/")
    pruefe("Prüfung" in _f.text and ">pruefung<" not in _f.text,
           "der Filter ist richtig geschrieben")
    pruefe('class="anzahl"' in _f.text, "und nennt die Anzahl je Status")
    pruefe("Zurückgelegt" in _f.text, "auch 'ignoriert' heisst jetzt, was es bedeutet")

    # Sortierung: ueber Verweise, mit Positivliste. Der Spaltenname geht
    # unmaskiert in die Abfrage — alles andere waere eine Einschleusung.
    for _nr, _kunde, _datum in ((970001, "Zeta GmbH", "2026-09-01"),
                                (970002, "Alpha GmbH", "2026-09-03"),
                                (970003, "", "2026-09-02")):
        store.rechnung_anlegen({"bill_no": _nr, "resort": "IHRHAUS", "invoice_no": "S",
                                "issuedate": _datum, "total_net": 10.0,
                                "total_gross": 11.9, "kunde": _kunde,
                                "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    try:
        _auf = [r["bill_no"] for r in store.liste(sortieren="kunde", richtung="auf")]
        pruefe(_auf.index(970002) < _auf.index(970001),
               f"aufsteigend nach Kunde: Alpha vor Zeta ({_auf[:3]})")
        pruefe(_auf.index(970003) > _auf.index(970001),
               "und der leere Name steht hinten, nicht vorn")
        _ab = [r["bill_no"] for r in store.liste(sortieren="kunde", richtung="ab")]
        pruefe(_ab.index(970001) < _ab.index(970002), "absteigend andersherum")
        pruefe(_ab.index(970003) > _ab.index(970002),
               "der leere Name bleibt auch dann hinten")
        # Was nicht auf der Liste steht, wird ignoriert statt eingesetzt.
        _boese = store.liste(sortieren="kunde; DROP TABLE rechnungen--")
        pruefe(len(_boese) >= 3, "ein unbekannter Spaltenname sortiert nur nicht")
        pruefe(store.rechnung(970001) is not None,
               "und richtet keinen Schaden an")
        _seite = klient.get("/?sortieren=kunde&richtung=auf")
        pruefe("sortiert" in _seite.text and "▴" in _seite.text,
               "die Uebersicht zeigt, wonach gerade sortiert ist")
        pruefe(_seite.text.index("Alpha GmbH") < _seite.text.index("Zeta GmbH"),
               "und die Zeilen stehen wirklich in dieser Reihenfolge")
    finally:
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no >= 970001")

    # BT-10 von Hand: der einzige Weg fuer eine bereits abgerechnete Rechnung,
    # weil sich die Reservierung in OPERA nicht mehr aendern laesst.
    _echt_r2, _echt_e3 = opera.rechnung, opera.empfaenger
    _roh = json.loads(json.dumps(rechnung))
    _roh["header"].update(buyerreference="3000001", reservierungsnummer="3000001",
                          buyer_reference1=None, leitweg_id_vorhanden=None,
                          buyerreference_quelle="Ersatzwert: Reservierungsnummer")
    opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_roh))
    opera.empfaenger = lambda bill_no: [{"email": "a@beispiel.de"}]
    store.rechnung_anlegen({"bill_no": 960001, "resort": "IHRHAUS", "invoice_no": "X",
                            "issuedate": "2026-09-05", "total_net": 100.0,
                            "total_gross": 119.0, "kunde": "Beispiel GmbH",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    try:
        _vorher = ablauf.rechnungsdaten(cfg, 960001)["header"]
        pruefe(_vorher["buyerreference"] == "3000001",
               "ohne Eintrag greift die Kette aus OPERA")
        klient.post("/rechnung/960001/buyerreference",
                    data={"frei": "PO-2026-4711"}, follow_redirects=False)
        _kopf = ablauf.rechnungsdaten(cfg, 960001)["header"]
        pruefe(_kopf["buyerreference"] == "PO-2026-4711",
               f"der eingetragene Wert gewinnt ({_kopf['buyerreference']})")
        pruefe(_kopf["buyerreference_quelle"] == "von Hand eingetragen",
               "und wird als solcher ausgewiesen")
        pruefe(not _kopf["buyerreference_quelle"].startswith("Ersatzwert"),
               "die Detailseite weist ihn damit NICHT als Platzhalter aus")
        # Er gewinnt auch gegen die Leitweg-ID: Wer bei einer Behoerdenrechnung
        # von Hand etwas anderes eintraegt, hat einen Grund — und sieht in der
        # Herkunft, was passiert ist. Umgekehrt traegt jemand etwas ein, es
        # wirkt nicht, und er sieht nicht warum.
        _roh["header"].update(buyerreference="991-33333TEST-33", leitweg_id_vorhanden="991-33333TEST-33")
        pruefe(ablauf.rechnungsdaten(cfg, 960001)["header"]["buyerreference"]
               == "PO-2026-4711", "auch gegen eine vorhandene Leitweg-ID")
        # Dieselbe Laengenregel wie am Reservierungsfeld — sonst gaelte sie
        # ausgerechnet fuer den Weg nicht, den ein Mensch benutzt.
        klient.post("/rechnung/960001/buyerreference",
                    data={"frei": "Bestellung des Kunden vom 3. September\n" * 4},
                    follow_redirects=False)
        _kopf = ablauf.rechnungsdaten(cfg, 960001)["header"]
        pruefe(len(_kopf["buyerreference"]) <= opera.BT10_LAENGE
               and "\n" not in _kopf["buyerreference"],
               f"auch von Hand wird gekuerzt ({len(_kopf['buyerreference'])} Zeichen)")
        pruefe(_kopf.get("buyerreference_gekuerzt"), "und die Kuerzung wird gemeldet")
        # Leeren stellt die Ermittlung wieder her
        klient.post("/rechnung/960001/buyerreference", data={"frei": ""},
                    follow_redirects=False)
        pruefe(ablauf.rechnungsdaten(cfg, 960001)["header"]["buyerreference"]
               == "991-33333TEST-33", "leeren gibt die automatische Ermittlung frei")
        _seite = klient.get("/rechnung/960001")
        pruefe("Käuferreferenz übernehmen" in _seite.text,
               "die Detailseite bietet das Feld an")
        pruefe("Bestellnr." in _seite.text and "vor dem Check-out" in _seite.text,
               "und sagt, wo es eigentlich gepflegt gehoert")
    finally:
        opera.rechnung, opera.empfaenger = _echt_r2, _echt_e3
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no = 960001")

    # Erscheinungsbild: Die Anwendung wird NEUTRAL ausgeliefert. Das eigene
    # Erscheinungsbild gehoert in den Bestand (branding/), nicht ins
    # Programm — dort ueberlebt es eine Aktualisierung.
    #
    # Was hier geprueft wird, ist nicht Geschmack, sondern zweierlei: dass
    # nichts von aussen nachgeladen wird, und dass die Ueberlagerung traegt.
    _css = klient.get("/static/stil.css")
    pruefe(_css.status_code == 200, "das Stylesheet wird ausgeliefert")
    import re as _re2
    # Nichts von aussen: Der Server hat nicht zwingend einen Weg ins Internet,
    # und ein Abruf bei Google verriete die IP jedes Arbeitsplatzes.
    pruefe(not _re2.search(r"(?i)@import|url\(\s*https?:", _css.text)
           and "fonts.googleapis" not in _css.text and "fonts.gstatic" not in _css.text,
           "das Stylesheet laedt nichts von aussen nach")
    # Geprueft wird die WIRKUNG, nicht der Text: Kommentare raus, dann muss
    # jede Variable noch da sein.
    #
    # Anlass: Ein Skript sollte den Variablenblock ersetzen, suchte ":root{"
    # und fand das BEISPIEL im Kopfkommentar. Es ersetzte die falsche Stelle,
    # verschluckte dabei das Kommentarende — und die ganze Palette lag stumm
    # im Kommentar. Die Oberflaeche verlor Kartenhintergrund und die Farben
    # fuer Fehler, Warnung und Erfolg. Aufgefallen ist es im Betrieb, nicht
    # hier: Die alte Pruefung suchte die Variablennamen im Rohtext, und dort
    # standen sie ja — nur eben auskommentiert.
    _ohne_kommentar = _re2.sub(r"/\*.*?\*/", "", _css.text, flags=_re2.S)
    pruefe(":root{" in _ohne_kommentar,
           "der Variablenblock steht ausserhalb jedes Kommentars")
    _fehlende = [_v for _v in ("--rand", "--grund", "--karte", "--text", "--gedaempft",
                               "--akzent", "--akzent-hell", "--kopf",
                               "--warn", "--fehler", "--ok",
                               "--schrift", "--schrift-titel")
                 if f"{_v}:" not in _ohne_kommentar]
    pruefe(not _fehlende,
           f"jede Vorgabevariable ist wirklich definiert ({_fehlende})")
    # Und was die Vorlagen benutzen, muss es auch geben.
    _benutzt = set(_re2.findall(r"var\((--[a-z-]+)\)", _css.text))
    _unbekannt = sorted(_v for _v in _benutzt if f"{_v}:" not in _ohne_kommentar)
    pruefe(not _unbekannt,
           f"keine Variable wird benutzt, die nirgends definiert ist ({_unbekannt})")
    # Nicht nur die Variablen: Beim Kommentarfehler lagen auch die
    # Grundregeln still — Kopfzeile ohne Hintergrund, Seite ohne Grundfarbe.
    # branding/ konnte das nicht auffangen, weil es nur Variablen setzt und
    # die Regeln sie nicht mehr verwendeten.
    _tote = [_s for _s in ("*{box-sizing", "body{", "header{", ".marke{", ".pille{",
                           ".karte{", "table{", ".knopf")
             if _s not in _ohne_kommentar]
    pruefe(not _tote, f"die Grundregeln stehen ausserhalb der Kommentare ({_tote})")
    # Ein grober Zaehler gegen genau diesen Fehlertyp: Ein verlorenes
    # Kommentarende verschluckt Dutzende Regeln auf einmal.
    _regeln = _ohne_kommentar.count("{")
    pruefe(_regeln >= 60, f"das Stylesheet hat noch seine Regeln ({_regeln})")
    pruefe("/static/schriften/" not in _css.text,
           "keine Schriften des Hauses im Programm — die liegen im Bestand")
    # Die Statusfarben sind Bedeutung, keine Gestaltung. Wer sie ans Branding
    # bindet, nimmt der Liste die Lesbarkeit.
    pruefe(all(f"--{n}:" in _css.text for n in ("ok", "fehler", "warn")),
           "die Statusfarben stehen getrennt von den Markenfarben")
    # LIZENZ: Die GPL verlangt, dass das Programm sie nennt. Bei einer
    # Weboberflaeche ist die Fusszeile der Ort dafuer.
    _start = klient.get("/").text
    pruefe("GPL v3" in _start and "gnu.org/licenses/gpl-3.0" in _start,
           "die Oberflaeche nennt ihre Lizenz")
    pruefe("AHORN Hotels" in _start, "und den Rechteinhaber")
    pruefe(updater.version() in _start,
           f"und den Stand ({updater.version()}) — sonst wird bei Rueckfragen geraten")
    _lizenz = (BASE / "LICENSE").read_text(encoding="utf-8")
    pruefe("GNU GENERAL PUBLIC LICENSE" in _lizenz and "Version 3" in _lizenz,
           "die Lizenzdatei liegt bei und ist die GPLv3")
    _readme = (BASE / "README.md").read_text(encoding="utf-8")
    pruefe("Copyright (C) 2026 AHORN Hotels" in _readme
           and "BITTE EINTRAGEN" not in _readme,
           "die README nennt den Rechteinhaber, ohne Platzhalter")
    # Die Ueberlagerung: nur eingebunden, wenn es sie gibt.
    _seite = klient.get("/").text
    _gibt_es = (pfade.BRANDING_DIR / "stil.css").is_file()
    pruefe(('/branding/stil.css' in _seite) == _gibt_es,
           f"eigenes Erscheinungsbild wird eingebunden, wenn es vorliegt (vorhanden={_gibt_es})")
    if _gibt_es:
        _b = klient.get("/branding/stil.css")
        pruefe(_b.status_code == 200 and ":root" in _b.text,
               "die eigene stil.css wird aus dem Bestand ausgeliefert")
        for _f in sorted((pfade.BRANDING_DIR / "schriften").glob("*.woff2"))[:4]:
            _a = klient.get(f"/branding/schriften/{_f.name}")
            pruefe(_a.status_code == 200 and _a.content[:4] == b"wOF2",
                   f"{_f.name} wird aus dem Bestand ausgeliefert")
    _kopf = klient.get("/").text
    pruefe('class="haus"' in _kopf, "die Kopfzeile nennt das Haus")

    # Ist die Quelle in der Unit festgenagelt, darf die Oberflaeche sie nicht
    # zum Bearbeiten anbieten — ein Feld, das keine Wirkung hat, ist schlimmer
    # als keines. Und ein untergeschobenes Formularfeld muss folgenlos bleiben.
    os.environ["XRECHNUNG_UPDATE_REPO"] = "aus/der-unit"
    os.environ["XRECHNUNG_UPDATE_ZWEIG"] = "aus-der-unit"
    try:
        _k = klient.get("/konfiguration")
        pruefe("aus/der-unit" in _k.text and 'name="update.repo"' not in _k.text,
               "die Oberflaeche zeigt die festgenagelte Quelle an, ohne Eingabefeld")
        _vorher_repo = config.laden()["update"]["repo"]
        klient.post("/konfiguration", data={"update.repo": "angreifer/boeses-repo"},
                    follow_redirects=False)
        pruefe(config.laden()["update"]["repo"] == _vorher_repo,
               "ein untergeschobenes Formularfeld aendert die Quelle nicht")
    finally:
        for _var in ("XRECHNUNG_UPDATE_REPO", "XRECHNUNG_UPDATE_ZWEIG"):
            os.environ.pop(_var, None)

    # Der Zurueck-Knopf, oben und unten. Sein Ziel kommt aus der Adresszeile
    # und landet in einem href — ohne Pruefung waere die Anwendung ein
    # Sprungbrett auf eine fremde Seite.
    _z = klient.get("/rechnung/1400003?zurueck=%2F%3Fstatus%3Dpruefung").text
    pruefe(_z.count('class="knopf zurueck"') == 2,
           f"der Zurueck-Knopf steht oben UND unten ({_z.count('knopf zurueck')})")
    pruefe('href="/?status=pruefung"' in _z,
           "und fuehrt in die Ansicht zurueck, aus der man kam")
    for _boese in ("//example.com", "https://example.com", "/x?a=b:c"):
        _b = klient.get(f"/rechnung/1400003?zurueck={_boese}").text
        pruefe("example.com" not in _b,
               f"'{_boese}' wird nicht als Ziel uebernommen")
    _ohne = klient.get("/rechnung/1400003").text
    pruefe('class="knopf zurueck" href="/"' in _ohne,
           "ohne Angabe fuehrt er auf die Liste")
    # Und die Liste gibt ihre Ansicht ueberhaupt mit — geprueft an einer
    # Ansicht, in der auch wirklich eine Zeile steht, sonst gibt es keinen
    # Verweis, an dem etwas haengen koennte.
    store.rechnung_anlegen({"bill_no": 930001, "resort": "IHRHAUS", "invoice_no": "Z",
                            "issuedate": "2026-09-06", "total_net": 10.0,
                            "total_gross": 11.9, "kunde": "Ansicht GmbH",
                            "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
    try:
        _l = klient.get("/?sortieren=kunde&richtung=auf").text
        pruefe("zurueck=" in _l and "sortieren%3Dkunde" in _l,
               "die Liste haengt ihre Ansicht an die Verweise")
    finally:
        with store.verbindung() as con:
            con.execute("DELETE FROM rechnungen WHERE bill_no = 930001")

    # Aufbau der Detailseite: Was man am haeufigsten braucht, soll oben stehen,
    # und was zusammengehoert, nebeneinander — statt alles untereinander.
    _d = klient.get("/rechnung/1400003").text
    if "aktionsleiste" in _d:
        pruefe(_d.index("aktionsleiste") < _d.index("<h2>Beleg</h2>"),
               "die Versandknoepfe stehen vor den Angaben zum Beleg")
        pruefe(_d.index("Wohin soll die Rechnung gehen?") < _d.index("Käuferreferenz"),
               "Empfaenger und Kaeuferreferenz stehen im selben Block")
        # Bis zum SCHLIESSENDEN div des Blocks zaehlen, nicht bis zum naechsten
        # Wort — "Positionen" kommt auch in einem Hinweistext vor.
        _ab = _d.index("vor-versand")
        _block = _d[_ab:_d.index("</div>", _d.index("</section>", _ab))]
        pruefe(_block.count("<section") == 2,
               f"und zwar als zwei Karten nebeneinander ({_block.count('<section')})")

    # Die Einrichtungsseite fuer die Leitweg-ID. Sie ist der Ersatz dafuer,
    # dass jedes Haus sonst im Data Dictionary nachsehen muesste — und genau
    # dabei ist der Fehler entstanden, der uns zwei Tage gekostet hat: das Feld
    # an der falschen Kartei.
    _e = klient.get("/einrichtung/leitweg")
    pruefe(_e.status_code == 200, "die Einrichtungsseite laedt")
    for _muss in ("Firmenkartei", "Screen Painter", "ACC_MAIN", "46 Zeichen",
                  "Mitgliedschaften"):
        pruefe(_muss in _e.text, f"die Anleitung nennt {_muss}")
    pruefe("Gastkartei" in _e.text,
           "und warnt vor der Verwechslung mit der Gastkartei")
    # Ohne Datenbank darf die Pruefung nicht die Seite mitreissen.
    _e2 = klient.get("/einrichtung/leitweg?pruefen=1")
    pruefe(_e2.status_code == 200 and "ging nicht" in _e2.text,
           "ohne Datenbank meldet die Feldpruefung das, statt abzustuerzen")
    # Frei heisst: in KEINER Kartei belegt. NAME.UDFCnn teilen sich alle
    # Profiltypen; am 12.10.2026 zeigte die Seite zehn Felder als frei, die
    # an Gastkarteien mit bis zu 183.579 Werten belegt waren.
    import app.opera as _op
    _db_vorher = _op.db.abfrage
    _op.db.abfrage = lambda *a, **k: [
        {"spalte": "UDFC01", "beschriftung": None, "sichtbar": "N", "belegt": 0,
         "belegt_gesamt": 183579, "karteien": 201391, "profile_gesamt": 1100000},
        {"spalte": "UDFC05", "beschriftung": "Leitweg-ID", "sichtbar": "Y", "belegt": 1,
         "belegt_gesamt": 1, "karteien": 201391, "profile_gesamt": 1100000},
        {"spalte": "UDFC39", "beschriftung": "C/O Ref.", "sichtbar": "Y", "belegt": 0,
         "belegt_gesamt": 0, "karteien": 201391, "profile_gesamt": 1100000},
        {"spalte": "UDFC06", "beschriftung": None, "sichtbar": "N", "belegt": 0,
         "belegt_gesamt": 0, "karteien": 201391, "profile_gesamt": 1100000}]
    try:
        _u = {z["spalte"]: z for z in _op.udf_uebersicht()}
        _seite = klient.get("/einrichtung/leitweg?pruefen=1").text
    finally:
        _op.db.abfrage = _db_vorher
    pruefe(not _u["UDFC01"]["frei"] and not _u["UDFC01"]["empfohlen"],
           "ein Feld, das nur an Gastkarteien belegt ist, gilt nicht als frei")
    pruefe(_u["UDFC06"]["empfohlen"], "ein Feld ohne jeden Wert und ohne Beschriftung ist geeignet")
    pruefe(not _u["UDFC39"]["empfohlen"] and "in OPERA schon" in _seite,
           "ein beschriftetes Feld ohne Daten wird nicht vorgeschlagen")
    pruefe(_u["UDFC05"]["sichtbar"] and not _u["UDFC05"]["frei"],
           "das eingerichtete Leitweg-Feld erscheint sichtbar und belegt")
    pruefe("insgesamt" in _seite and "183579" in _seite,
           "die Seite nennt die Belegung an Gastkarteien")
    # Speichern: nur gueltige Feldnamen.
    for _feld, _gilt in (("UDFC05", True), ("udfc07", True),
                         ("UDFC99", False), ("NAME", False), ("", True)):
        klient.post("/einrichtung/leitweg", data={"feld": _feld},
                    follow_redirects=False)
        _ist = config.laden()["property"].get("udf_leitweg", "")
        pruefe((_ist == _feld.upper()) is _gilt,
               f"'{_feld}' {'wird uebernommen' if _gilt else 'wird abgelehnt'} "
               f"(gespeichert: '{_ist}')")
    klient.post("/einrichtung/leitweg", data={"feld": ""}, follow_redirects=False)

    # Seit dem 12.10.2026 auch als eigene Karte auf der Konfigurationsseite —
    # vorher nur ein Link in der Karte "Aktualisierung", und der wurde
    # uebersehen. Dieselben Regeln wie auf der Unterseite.
    _k = klient.get("/konfiguration").text
    pruefe('name="property.udf_leitweg"' in _k,
           "die Konfigurationsseite hat ein eigenes Feld fuer die Leitweg-ID")
    _karte = _k[_k.find("<h2>Leitweg-ID"):]
    _karte = _karte[:_karte.find("</section>")]
    pruefe('href="/einrichtung/leitweg"' in _karte,
           "und die Anleitung ist aus dieser Karte heraus verlinkt")
    pruefe("kein Feld eingestellt" in _karte,
           "ohne eingestelltes Feld sagt die Karte das ausdruecklich")
    for _feld, _gilt in (("udfc05", True), ("UDFC99", False), ("NAME", False),
                         ("UDFC05; DROP", False), ("", True)):
        klient.post("/konfiguration", data={"property.udf_leitweg": "UDFC07"},
                    follow_redirects=False)
        _a = klient.post("/konfiguration", data={"property.udf_leitweg": _feld},
                         follow_redirects=False)
        _ist = config.laden()["property"].get("udf_leitweg", "")
        if _gilt:
            pruefe(_ist == _feld.upper(),
                   f"Konfiguration: '{_feld}' wird uebernommen (gespeichert: '{_ist}')")
        else:
            pruefe(_ist == "UDFC07" and "NICHT GESPEICHERT" in _uq(_a.headers.get("location", "")),
                   f"Konfiguration: '{_feld}' wird abgelehnt, der alte Wert bleibt "
                   f"(gespeichert: '{_ist}')")
    klient.post("/konfiguration", data={"property.udf_leitweg": "UDFC05"},
                follow_redirects=False)
    _karte = klient.get("/konfiguration").text
    _karte = _karte[_karte.find("<h2>Leitweg-ID"):]
    pruefe("<strong>UDFC05</strong>" in _karte[:_karte.find("</section>")],
           "ein eingestelltes Feld nennt die Karte beim Namen")
    klient.post("/konfiguration", data={"property.udf_leitweg": ""},
                follow_redirects=False)

    # Einrichtungsseite fuer die Anzahlungen. Sie ersetzt einen Knopf, der das
    # Ergebnis in eine Meldungszeile schrieb — eine Zeile ist der falsche Ort
    # fuer eine Auswahl: nicht lesbar, nicht vergleichbar, nichts uebernehmbar.
    _az = klient.get("/einrichtung/anzahlungen")
    pruefe(_az.status_code == 200, "die Einrichtungsseite fuer Anzahlungen laedt")
    for _muss in ("Belegstatus", "DEPOSIT", "Kopfbetrag", "Nullbeleg"):
        pruefe(_muss in _az.text, f"sie erklaert {_muss}")
    pruefe("Normalfall ist hier nichts einzustellen" in _az.text,
           "und sagt, dass im Normalfall nichts zu tun ist")
    # Ohne Datenbank darf die Abfrage die Seite nicht mitreissen.
    _az2 = klient.get("/einrichtung/anzahlungen?pruefen=1")
    pruefe(_az2.status_code == 200 and "ging nicht" in _az2.text,
           "ohne Datenbank meldet die Abfrage das, statt abzustuerzen")
    # Uebernehmen: Auswahl und Freitext, gross geschrieben, ohne Doppelte.
    klient.post("/einrichtung/anzahlungen",
                data={"code": ["8990", "8997"], "eigene": "dep1, 8997 dep2"},
                follow_redirects=False)
    _ist = config.laden()["auswahl"]["anzahlungscodes"]
    pruefe(_ist == ["8990", "8997", "DEP1", "DEP2"],
           f"Auswahl und Freitext werden zusammengefuehrt, ohne Doppelte ({_ist})")
    # Und die Codes wirken auch wirklich in der Abfrage.
    _mit = opera._mit_anzahlungscodes(opera._sql("invoice_guard.sql", config.laden()),
                                      config.laden())
    pruefe("'8990', '8997', 'DEP1', 'DEP2'" in _mit,
           "die uebernommenen Codes stehen danach in der Abfrage")
    # Leeres Formular heisst: nur der Belegstatus. Das muss sich zuruecknehmen
    # lassen, sonst ist die Seite eine Einbahnstrasse.
    klient.post("/einrichtung/anzahlungen", data={}, follow_redirects=False)
    pruefe(config.laden()["auswahl"]["anzahlungscodes"] == [],
           "und die Auswahl laesst sich wieder leeren")

    seite = klient.get("/rechnung/1400003")
    pruefe(seite.status_code == 200, "/rechnung/... laedt auch ohne Datenbank")
    pruefe("Datenbankverbindung" in seite.text or "Rechnung 1400003" in seite.text,
           "Detailseite meldet den fehlenden DB-Zugriff sauber")

# --- Rechnung MIT Anzahlung und Gutschriftsposition -------------------------
# Der Fall, an dem die drei Befunde vom 08.09. haengen. Er wird hier
# nachgestellt, weil ohne Anzahlung der BillingReference-Block leer bleibt und
# ohne negative Position kein Abschlag entsteht — beides Voraussetzung dafuer,
# dass die Fehler ueberhaupt auftreten koennen.
anzahlungsfall = {
    "bill_no": 1400019,
    "header": dict(rechnung["header"], billno=1400019,
                   prepaidamount=2250.40, payableamount=186.78),
    "lines": [
        {"itemname": "Accommodation 7%", "itemcode": "1000", "invoicedquantity": 1,
         "lineextensionamountnet": 2160.92, "lineextensionamount": 2312.18,
         "priceamount": 2160.92, "classifiedtaxcategoryid": "S",
         "classifiedtaxcategorypercent": 7},
        {"itemname": "Parking 19%", "itemcode": "5200", "invoicedquantity": 1,
         "lineextensionamountnet": 150.00, "lineextensionamount": 178.50,
         "priceamount": 150.00, "classifiedtaxcategoryid": "S",
         "classifiedtaxcategorypercent": 19},
        {"itemname": "Rabatt Firmenkunde", "itemcode": "9100", "invoicedquantity": 1,
         "lineextensionamountnet": -50.00, "lineextensionamount": -53.50,
         "priceamount": -50.00, "classifiedtaxcategoryid": "S",
         "classifiedtaxcategorypercent": 7},
    ],
    "tax_breakdown": [
        {"taxcategorypercent": 7, "taxcategoryid": "S",
         "taxableamount": 2110.92, "taxamount": 147.76},
        {"taxcategorypercent": 19, "taxcategoryid": "S",
         "taxableamount": 150.00, "taxamount": 28.50},
    ],
    "totals": {"invoicenet": 2260.92, "invoicegross": 2437.18,
               "invoicetaxtotal": 176.26, "spay_cl": 0.0},
    "deposits": [{"billingreferenceid": 1400008,
                  "billingreferenceissuedate": "2026-06-30",
                  "total_net": 2103.18, "total_gross": 2250.40}],
    "kontrolle": {"kopf_netto": 157.74, "kopf_brutto": 186.78,
                  "anzahlung_netto": 2103.18, "anzahlung_brutto": 2250.40},
}

hinweise = xml_build.pruefsummen(anzahlungsfall)
pruefe(not hinweise, f"Anzahlungsfall: Vorpruefung sauber ({hinweise})")
xml_a = xml_build.bauen(anzahlungsfall).decode()

# Befund 10: UBL schreibt die Reihenfolge fest vor. Geprueft wird die
# Reihenfolge im erzeugten Dokument, nicht die im Template — sonst prueft man
# nur, dass man den Text so hingeschrieben hat, wie man ihn hinschreiben wollte.
pruefe("<cac:BillingReference>" in xml_a,
       "Anzahlungsfall: BillingReference wird ueberhaupt erzeugt")
pruefe("<cac:InvoicePeriod>" in xml_a,
       "Anzahlungsfall: InvoicePeriod wird ueberhaupt erzeugt")
pruefe(xml_a.index("<cac:InvoicePeriod>") < xml_a.index("<cac:BillingReference>"),
       "BT-10, BG-14, BG-3: InvoicePeriod steht vor BillingReference (UBL-Sequenz)")


def _betrag(text: str, tag: str):
    import re
    treffer = re.search(rf"<cbc:{tag}[^>]*>([-0-9.]+)</cbc:{tag}>", text)
    return float(treffer.group(1)) if treffer else None


line_ext = _betrag(xml_a, "LineExtensionAmount")
abzug = _betrag(xml_a, "AllowanceTotalAmount")
excl = _betrag(xml_a, "TaxExclusiveAmount")
incl = _betrag(xml_a, "TaxInclusiveAmount")
prepaid = _betrag(xml_a, "PrepaidAmount")
payable = _betrag(xml_a, "PayableAmount")

# Befund 11: BT-106 ist die Summe der PoSITIONEN. Steht dort weiter das
# Rechnungsnetto, enthaelt es den Abzug schon und BR-CO-13 geht nicht auf.
pruefe(line_ext == 2310.92,
       f"BR-CO-10: BT-106 ist die Summe der Positionen (2310.92, ist {line_ext})")
pruefe(abzug == 50.00,
       f"BR-CO-11: BT-107 wird ausgewiesen (50.00, ist {abzug})")
pruefe(excl == 2260.92,
       f"BR-CO-13: BT-109 = Positionen minus Abschlaege (2260.92, ist {excl})")
pruefe(incl is not None and round(incl - excl, 2) == 176.26,
       f"BR-CO-15: BT-112 - BT-109 ist die Steuersumme (ist {incl} / {excl})")
# Befund 9: prepaid und payable duerfen nicht aus verschiedenen Quellen kommen.
pruefe(prepaid == 2250.40, f"BT-113 ist der Anzahlungsbrutto (ist {prepaid})")
pruefe(payable is not None and round(incl - prepaid, 2) == payable,
       f"BR-CO-16: BT-115 = BT-112 - BT-113 (ist {payable})")

# Und derselbe Zusammenhang eine Ebene frueher, in der Datenaufbereitung:
# opera.rechnung() muss payableamount ableiten statt es getrennt zu bestimmen.
_quelle = (pathlib.Path(BASE / "app" / "opera.py")).read_text(encoding="utf-8")
pruefe('kopf["payableamount"] = round(totals["invoicegross"] - kopf["prepaidamount"], 2)'
       in _quelle,
       "opera.py leitet den Zahlbetrag aus Gesamtbetrag minus Anzahlung ab")

# --- Rundung und aufhebende Z-Positionen (Beleg 1400019) --------------------
# Nachgestellt nach den Zahlen der Beispiel Industrie-Rechnung: 20 krumme Positionen zu 7 %
# und ein Paar "Deposit Tax" in Kategorie Z, das sich aufhebt. Beides zusammen
# hat drei Schematron-Befunde erzeugt, und keiner davon war zu sehen, solange
# die Betraege glatt waren.
_rundungsfall = {
    "bill_no": 1400019,
    "header": dict(rechnung["header"], billno=1400019, prepaidamount=2419.18,
                   payableamount=0.0),
    "lines": (
        [{"itemname": f"Accommodation 7% Nacht {i+1}", "itemcode": "1000",
          "invoicedquantity": 1, "lineextensionamountnet": 113.0459,
          "lineextensionamount": 120.96, "priceamount": 113.0459,
          "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7}
         for i in range(20)]
        + [{"itemname": "Deposit Tax 7%", "itemcode": "8990", "invoicedquantity": 1,
            "lineextensionamountnet": 147.22, "lineextensionamount": 147.22,
            "priceamount": 147.22, "classifiedtaxcategoryid": "Z",
            "classifiedtaxcategorypercent": 7},
           {"itemname": "Deposit Tax 7%", "itemcode": "8990", "invoicedquantity": 1,
            "lineextensionamountnet": -147.22, "lineextensionamount": -147.22,
            "priceamount": -147.22, "classifiedtaxcategoryid": "Z",
            "classifiedtaxcategorypercent": 7}]),
    "tax_breakdown": [
        {"taxcategorypercent": 7, "taxcategoryid": "S",
         "taxableamount": 2260.92, "taxamount": 158.26},
    ],
    "totals": {"invoicenet": 2260.92, "invoicegross": 2419.18,
               "invoicetaxtotal": 158.26, "spay_cl": 0.0},
    "deposits": [{"billingreferenceid": 1400008,
                  "billingreferenceissuedate": "2026-06-30",
                  "total_net": 2103.18, "total_gross": 2250.40}],
    "kontrolle": {"kopf_netto": 157.74, "kopf_brutto": 168.78,
                  "anzahlung_netto": 2103.18, "anzahlung_brutto": 2250.40},
}
_hinweise = xml_build.pruefsummen(_rundungsfall)
pruefe(not _hinweise, f"Rundungsfall: Vorpruefung sauber ({_hinweise})")
_xml = xml_build.bauen(_rundungsfall).decode()

import re as _re
_positionen = [float(w) for w in _re.findall(
    r"<cac:InvoiceLine>.*?<cbc:LineExtensionAmount[^>]*>([-0-9.]+)<", _xml, _re.S)]
_bt106 = _betrag(_xml, "LineExtensionAmount")
# Der Kern des Befunds: BT-106 muss die Summe der GERUNDETEN Positionen sein,
# nicht der gerundete Wert der ungerundeten Summe. Frueher standen dort
# 2408.14, waehrend die 21 sichtbaren Positionen 2408.16 ergaben — zwei Cent,
# an denen BR-CO-10 haengenblieb.
pruefe(len(_positionen) == 21, f"Rundungsfall: 21 Positionen im XML ({len(_positionen)})")
pruefe(abs(sum(_positionen) - _bt106) < 0.005,
       f"BR-CO-10: BT-106 {_bt106} ist die Summe der sichtbaren Positionen {round(sum(_positionen), 2)}")

_basen = [float(w) for w in _re.findall(
    r"<cac:TaxSubtotal>\s*<cbc:TaxableAmount[^>]*>([-0-9.]+)<", _xml)]
_s_basis = _betrag(_xml.split("<cac:TaxSubtotal>")[1], "TaxableAmount")
pruefe(abs(round(sum(p for p in _positionen if p != 147.22), 2) - _s_basis) < 0.005,
       f"BR-S-08: Bemessungsgrundlage S {_s_basis} ist die Summe ihrer Positionen")

# BR-Z-01: Die Kategorie Z kommt in einer Position vor, also MUSS sie in der
# Steueraufteilung stehen — auch wenn sie sich zu null aufhebt.
pruefe(len(_basen) == 2, f"BR-Z-01: zwei Steuergruppen ausgewiesen ({len(_basen)})")
pruefe("<cbc:ID>Z</cbc:ID>" in _xml, "BR-Z-01: die Kategorie Z hat einen eigenen Block")
_z_teil = [teil for teil in _xml.split("<cac:TaxSubtotal>")[1:]
           if "<cbc:ID>Z</cbc:ID>" in teil.split("</cac:TaxSubtotal>")[0]]
pruefe(bool(_z_teil), "BR-Z-01: die Z-Gruppe ist eine eigene TaxSubtotal")
if _z_teil:
    pruefe(_betrag(_z_teil[0], "TaxableAmount") == 0.00
           and _betrag(_z_teil[0], "TaxAmount") == 0.00,
           f"BR-Z-08: die aufgehobene Z-Gruppe steht mit 0,00 / 0,00 "
           f"(ist {_betrag(_z_teil[0], 'TaxableAmount')} / {_betrag(_z_teil[0], 'TaxAmount')})")

# Und der Betrag darf sich durch das Runden nicht verschieben: Der Gast hat
# 2419.18 bezahlt, so viel muss die Rechnung ausweisen.
pruefe(_betrag(_xml, "TaxInclusiveAmount") == 2419.18,
       f"Gesamtbetrag bleibt der von OPERA ({_betrag(_xml, 'TaxInclusiveAmount')})")
pruefe(_betrag(_xml, "AllowanceTotalAmount") == 147.22, "BT-107: der Z-Abschlag steht drin")

# Die Grenze fuer den Rundungsausgleich: Sie muss den Rundungsrest fangen und
# eine echte Abweichung stehenlassen. Zwei Faelle, einer je Seite.
def _gruppe_mit_abweichung(abweichung):
    zeilen = [{"itemname": f"P{i}", "itemcode": "1000", "invoicedquantity": 1,
               "lineextensionamountnet": 10.00, "lineextensionamount": 11.90,
               "priceamount": 10.00, "classifiedtaxcategoryid": "S",
               "classifiedtaxcategorypercent": 19} for i in range(21)]
    basis = round(210.00 + abweichung, 2)
    return {"bill_no": 1, "header": dict(rechnung["header"], prepaidamount=0.0,
                                         payableamount=round(basis * 1.19, 2)),
            "lines": zeilen,
            "tax_breakdown": [{"taxcategorypercent": 19, "taxcategoryid": "S",
                               "taxableamount": basis,
                               "taxamount": round(basis * 0.19, 2)}],
            "totals": {"invoicenet": basis, "invoicegross": round(basis * 1.19, 2),
                       "invoicetaxtotal": round(basis * 0.19, 2), "spay_cl": 0.0},
            "deposits": [],
            "kontrolle": {"kopf_netto": basis, "kopf_brutto": round(basis * 1.19, 2),
                          "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0}}


# Echte Fehlbuchung: 15 Cent bei 21 Positionen. Frueher lag die Grenze bei
# 0,22 — der Betrag wurde stillschweigend auf die groesste Position geschoben,
# und die Gegenprobe verglich danach zwei gleiche Zahlen.
_falsch = _gruppe_mit_abweichung(0.15)
_h = xml_build.pruefsummen(_falsch)
pruefe(_h != [], f"eine Abweichung von 0,15 bei 21 Positionen faellt auf ({_h})")
_gebaut = xml_build.bauen(_falsch).decode()
pruefe("10.15" not in _gebaut,
       "und kein Positionsbetrag wird dafuer erfunden")
# Echter Rundungsrest: hoechstens ein halber Cent je Position.
_knapp = _gruppe_mit_abweichung(0.05)
pruefe(xml_build.pruefsummen(_knapp) == [],
       f"ein echter Rundungsrest wird weiterhin ausgeglichen "
       f"({xml_build.pruefsummen(_knapp)})")

# --- Steuerrundung und BT-114 (Beleg 1400010) -------------------------------
# Der Fall, in dem die Positionen aufgehen und die Steuerbloecke nicht: OPERA
# fuehrt beide Steuergrundlagen ungerundet, die Summe der einzeln gerundeten
# Steuerbetraege ist ein Cent von der gerundeten Gesamtsumme entfernt.
# City-Ledger-Rechnung mit Anzahlung — der Zahlbetrag ist die offene Forderung.
_steuerfall = {
    "bill_no": 1400010,
    "header": dict(rechnung["header"], billno=1400010,
                   prepaidamount=4841.94, payableamount=10.63),
    "lines": [
        {"itemname": "Accommodation 7% A", "itemcode": "1000", "invoicedquantity": 1,
         "lineextensionamountnet": 1500.148598, "lineextensionamount": 1605.16,
         "priceamount": 1500.148598, "classifiedtaxcategoryid": "S",
         "classifiedtaxcategorypercent": 7},
        {"itemname": "Accommodation 7% B", "itemcode": "1000", "invoicedquantity": 1,
         "lineextensionamountnet": 1499.65, "lineextensionamount": 1604.63,
         "priceamount": 1499.65, "classifiedtaxcategoryid": "S",
         "classifiedtaxcategorypercent": 7},
        {"itemname": "Accommodation 7% C", "itemcode": "1000", "invoicedquantity": 1,
         "lineextensionamountnet": 1497.65, "lineextensionamount": 1602.49,
         "priceamount": 1497.65, "classifiedtaxcategoryid": "S",
         "classifiedtaxcategorypercent": 7},
        {"itemname": "Parking 19%", "itemcode": "5200", "invoicedquantity": 1,
         "lineextensionamountnet": 33.865546, "lineextensionamount": 40.30,
         "priceamount": 33.865546, "classifiedtaxcategoryid": "S",
         "classifiedtaxcategorypercent": 19},
    ],
    "tax_breakdown": [
        {"taxcategorypercent": 7, "taxcategoryid": "S",
         "taxableamount": 4497.448598, "taxamount": 314.821402},
        {"taxcategorypercent": 19, "taxcategoryid": "S",
         "taxableamount": 33.865546, "taxamount": 6.434454},
    ],
    "totals": {"invoicenet": 4531.31, "invoicegross": 4852.57,
               "invoicetaxtotal": 321.26, "spay_cl": 10.63},
    "deposits": [{"billingreferenceid": 1400004,
                  "billingreferenceissuedate": "2026-07-17",
                  "total_net": 4069.70, "total_gross": 4841.94}],
    "kontrolle": {"kopf_netto": 461.61, "kopf_brutto": 10.63,
                  "anzahlung_netto": 4069.70, "anzahlung_brutto": 4841.94},
}
_hinweise = xml_build.pruefsummen(_steuerfall)
pruefe(not _hinweise, f"Steuerfall: Vorpruefung sauber ({_hinweise})")
_x = xml_build.bauen(_steuerfall).decode()

_steuerbetraege = [float(w) for w in _re.findall(
    r"<cac:TaxSubtotal>\s*<cbc:TaxableAmount[^>]*>[-0-9.]+</cbc:TaxableAmount>\s*"
    r"<cbc:TaxAmount[^>]*>([-0-9.]+)<", _x)]
_bt110 = float(_re.search(r"<cac:TaxTotal>\s*<cbc:TaxAmount[^>]*>([-0-9.]+)<", _x).group(1))
# BR-CO-14: BT-110 ist die Summe der ausgewiesenen Bloecke. Frueher kam der
# Wert aus OPERAs ungerundeter Gesamtsumme — 321.26 gegen 321.25.
pruefe(abs(sum(_steuerbetraege) - _bt110) < 0.005,
       f"BR-CO-14: BT-110 {_bt110} ist die Summe der Steuerbloecke {round(sum(_steuerbetraege), 2)}")

_bloecke = _x.split("<cac:TaxSubtotal>")[1:]
for _b in _bloecke:
    _basis = _betrag(_b, "TaxableAmount")
    _satz = float(_re.search(r"<cbc:Percent>([0-9.]+)<", _b).group(1))
    _soll = round(_basis * _satz / 100 + 1e-9, 2)
    pruefe(abs(_betrag(_b, "TaxAmount") - _soll) < 0.005,
           f"BR-S-09: {_satz} % auf {_basis} ergibt {_soll} (ist {_betrag(_b, 'TaxAmount')})")

# BT-114: der Cent, der sich nicht wegrechnen laesst. Entscheidend ist nicht,
# dass er dasteht, sondern dass der Zahlbetrag danach die Forderung des Hauses
# trifft — im City Ledger stehen 10,63 offen, nicht 10,64.
pruefe(_betrag(_x, "PayableRoundingAmount") == -0.01,
       f"BT-114: der Rundungsausgleich steht drin ({_betrag(_x, 'PayableRoundingAmount')})")
pruefe(_betrag(_x, "PayableAmount") == 10.63,
       f"BT-115 trifft die offene Forderung 10.63 (ist {_betrag(_x, 'PayableAmount')})")
pruefe(_betrag(_x, "PrepaidAmount") == 4841.94,
       "BT-113 ist die Anzahlung, nicht der City-Ledger-Betrag")
_incl = _betrag(_x, "TaxInclusiveAmount")
pruefe(abs(_incl - _betrag(_x, "TaxExclusiveAmount") - _bt110) < 0.005,
       f"BR-CO-15: BT-112 {_incl} = BT-109 + BT-110")

# Negative MENGE bei positivem Betrag: Der Einzelpreis wird als Betrag durch
# Menge gebildet und ist dann negativ — obwohl die Position dem Kunden
# berechnet wird. Frueher machte das eine Gutschrift daraus.
_negmenge = json.loads(json.dumps(rechnung))
_negmenge["lines"] = [
    {"itemname": "Normal", "itemcode": "1000", "invoicedquantity": 1,
     "lineextensionamountnet": 100.00, "lineextensionamount": 119.00,
     "priceamount": 100.00, "classifiedtaxcategoryid": "S",
     "classifiedtaxcategorypercent": 19},
    {"itemname": "Menge negativ", "itemcode": "1001", "invoicedquantity": -1,
     "lineextensionamountnet": 50.00, "lineextensionamount": 59.50,
     "priceamount": -50.00, "classifiedtaxcategoryid": "S",
     "classifiedtaxcategorypercent": 19}]
_negmenge["tax_breakdown"] = [{"taxcategorypercent": 19, "taxcategoryid": "S",
                               "taxableamount": 150.00, "taxamount": 28.50}]
_negmenge["totals"] = {"invoicenet": 150.00, "invoicegross": 178.50,
                       "invoicetaxtotal": 28.50, "spay_cl": 0.0}
_negmenge["kontrolle"] = {"kopf_netto": 150.00, "kopf_brutto": 178.50,
                          "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0}
_negmenge["header"]["payableamount"] = 178.50
_nm = xml_build.bauen(_negmenge).decode()
pruefe(_betrag(_nm, "LineExtensionAmount") == 150.00,
       f"eine negative Menge macht aus der Position keine Gutschrift "
       f"({_betrag(_nm, 'LineExtensionAmount')})")
pruefe("<cac:AllowanceCharge>" not in _nm, "und es entsteht kein Abschlag")
pruefe(xml_build.pruefsummen(_negmenge) == [],
       f"die Vorpruefung ist zufrieden ({xml_build.pruefsummen(_negmenge)})")

# Menge 0 bei einem Betrag: R120 rechnet 0 x Preis = 0 und vergleicht mit dem
# Betrag. Frueher fiel die Menge im Preis stillschweigend auf 1 zurueck,
# waehrend im Dokument 0 stand — und die eigene Gegenprobe benutzte denselben
# Rueckfall und war deshalb blind.
_nullmenge = json.loads(json.dumps(rechnung))
_nullmenge["lines"] = [{"itemname": "Menge fehlt", "itemcode": "1000",
                        "invoicedquantity": 0, "lineextensionamountnet": 100.00,
                        "lineextensionamount": 119.00, "priceamount": 100.00,
                        "classifiedtaxcategoryid": "S",
                        "classifiedtaxcategorypercent": 19}]
_nullmenge["tax_breakdown"] = [{"taxcategorypercent": 19, "taxcategoryid": "S",
                                "taxableamount": 100.00, "taxamount": 19.00}]
_nullmenge["totals"] = {"invoicenet": 100.00, "invoicegross": 119.00,
                        "invoicetaxtotal": 19.00, "spay_cl": 0.0}
_nullmenge["kontrolle"] = {"kopf_netto": 100.00, "kopf_brutto": 119.00,
                           "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0}
_nullmenge["header"]["payableamount"] = 119.00
_nu = xml_build.bauen(_nullmenge).decode()
pruefe("<cbc:InvoicedQuantity unitCode=\"C62\">0</cbc:InvoicedQuantity>" not in _nu,
       "eine Menge von 0 steht nicht mehr im Dokument")
_hn = xml_build.pruefsummen(_nullmenge)
pruefe(any("Menge 0" in h for h in _hn),
       f"und die Vorpruefung sagt, dass sie ersetzt wurde ({_hn})")

# --- Menge mal Einzelpreis (PEPPOL-EN16931-R120) ----------------------------
# Zwei Fruehstuecke zu 6.0748: auf zwei Stellen gerundet mal 2 ergibt 12.14,
# die Position lautet aber auf 12.15. An Beleg 1400010 auf 56 Positionen.
_preisfall = {
    "bill_no": 1400011,
    "header": dict(rechnung["header"], billno=1400011, prepaidamount=0.0,
                   payableamount=14.29),
    "lines": [
        {"itemname": "Wilsons breakfast food inclusive 7%", "itemcode": "2000",
         "invoicedquantity": 2, "lineextensionamountnet": 12.1496,
         "lineextensionamount": 13.00, "priceamount": 6.0748,
         "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7},
        {"itemname": "Wilsons breakfast beverages inclusive 19%", "itemcode": "2004",
         "invoicedquantity": 2, "lineextensionamountnet": 1.0952,
         "lineextensionamount": 1.30, "priceamount": 0.5476,
         "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19},
    ],
    "tax_breakdown": [
        {"taxcategorypercent": 7, "taxcategoryid": "S",
         "taxableamount": 12.1496, "taxamount": 0.850472},
        {"taxcategorypercent": 19, "taxcategoryid": "S",
         "taxableamount": 1.0952, "taxamount": 0.208088},
    ],
    "totals": {"invoicenet": 13.24, "invoicegross": 14.30,
               "invoicetaxtotal": 1.06, "spay_cl": 0.0},
    "deposits": [],
    "kontrolle": {"kopf_netto": 13.24, "kopf_brutto": 14.30,
                  "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0},
}
_p = xml_build.bauen(_preisfall).decode()
_zeilen = _re.findall(
    r"<cbc:InvoicedQuantity[^>]*>([0-9.]+)</cbc:InvoicedQuantity>.*?"
    r"<cbc:LineExtensionAmount[^>]*>([-0-9.]+)</cbc:LineExtensionAmount>.*?"
    r"<cbc:PriceAmount[^>]*>([-0-9.]+)</cbc:PriceAmount>", _p, _re.S)
pruefe(len(_zeilen) == 2, f"Preisfall: zwei Positionen im XML ({len(_zeilen)})")
for _menge, _betrag_z, _preis in _zeilen:
    # Genau so rechnet die Regel nach: beide Seiten auf zwei Stellen.
    pruefe(round(float(_menge) * float(_preis), 2) == round(float(_betrag_z), 2),
           f"R120: {_menge} x {_preis} = {round(float(_menge) * float(_preis), 2)} "
           f"= Positionsbetrag {_betrag_z}")
pruefe(any("." in p and len(p.split(".")[1]) > 2 for _, _, p in _zeilen),
       "BT-146 darf mehr als zwei Nachkommastellen tragen — und nutzt sie")

# Der Fall, in dem vier Stellen NICHT reichen. Bei Menge 3 reichen sie noch
# (9.9999 rundet auf 10.00); der Fehler je Stueck ist ein halber
# Zehntausendstel und faellt erst bei Mengen ueber rund hundert ins Gewicht.
# 10.01 auf 300 verteilt sind 0.0334, mal 300 ergibt 10.02.
_dreier = json.loads(json.dumps(_preisfall))
_dreier["lines"] = [{"itemname": "Tagungsgetraenk 7%", "itemcode": "1500",
                     "invoicedquantity": 300, "lineextensionamountnet": 10.01,
                     "lineextensionamount": 10.71, "priceamount": 0.0334,
                     "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7}]
_dreier["tax_breakdown"] = [{"taxcategorypercent": 7, "taxcategoryid": "S",
                             "taxableamount": 10.01, "taxamount": 0.70}]
_dreier["totals"] = {"invoicenet": 10.01, "invoicegross": 10.71,
                     "invoicetaxtotal": 0.70, "spay_cl": 0.0}
_dreier["kontrolle"] = {"kopf_netto": 10.01, "kopf_brutto": 10.71,
                        "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0}
_dreier["header"]["payableamount"] = 10.71
_hinweise = xml_build.pruefsummen(_dreier)
pruefe(not _hinweise, f"Grosse Menge: Vorpruefung sauber ({_hinweise})")
_d = xml_build.bauen(_dreier).decode()
pruefe("<cbc:BaseQuantity" in _d,
       "BT-149: reichen vier Stellen nicht, springt die Bezugsmenge ein")
_bq = float(_re.search(r"<cbc:BaseQuantity[^>]*>([0-9.]+)<", _d).group(1))
_pr = float(_re.search(r"<cbc:PriceAmount[^>]*>([0-9.]+)<", _d).group(1))
pruefe(round(300 * _pr / _bq, 2) == 10.01,
       f"R120 geht auch dann auf: 300 x {_pr} / {_bq} = {round(300 * _pr / _bq, 2)}")

# Und die Gegenprobe: bei Menge 3 wird die Bezugsmenge NICHT gebraucht.
_drei = json.loads(json.dumps(_dreier))
_drei["lines"][0].update(invoicedquantity=3, lineextensionamountnet=10.00,
                         lineextensionamount=10.70, priceamount=3.3333)
_drei["tax_breakdown"][0].update(taxableamount=10.00)
_drei["totals"].update(invoicenet=10.00, invoicegross=10.70)
_drei["kontrolle"].update(kopf_netto=10.00, kopf_brutto=10.70)
_drei["header"]["payableamount"] = 10.70
pruefe("<cbc:BaseQuantity" not in xml_build.bauen(_drei).decode(),
       "bei Menge 3 reichen vier Stellen — keine Bezugsmenge im Dokument")

# --- Darstellung der Positionen: A, B, C (Entscheidung vom 14.09.2026) ------
# Zwei Arten: Einzelrechnung zusammengefasst (B), Gruppe je Gast mit Zimmer und
# Name (C). Die Probe: DIESELBEN Buchungen in allen drei Darstellungen — die
# Vorpruefung muss jedes Mal sauber sein, und Gesamt- und Zahlbetrag duerfen
# sich um keinen Cent unterscheiden. Die Nettobetraege sind so ungerundet wie
# in OPERA (Brutto / 1,07), damit die Rundung wirklich etwas zu tun hat.
print("8) Darstellung der Positionen")


def _buchung(trx, code, name, brutto, satz, menge=1, gast=None, zimmer=None,
             gastname=None, von=None, bis=None, bemerkung=""):
    netto = brutto / (1 + satz / 100)
    return {"trx_no": trx, "itemcode": code, "itemname": name,
            "invoicedquantity": menge, "lineextensionamount": brutto,
            "lineextensionamountnet": netto,
            "priceamount": round(netto / menge, 2) if menge else None,
            "classifiedtaxcategoryid": "S" if satz else "Z",
            "classifiedtaxcategorypercent": satz,
            "bruttopreis": round(brutto / menge, 2) if menge else None,
            "gast_resv_name_id": gast, "gast_zimmer": zimmer, "gast_name": gastname,
            "gast_beginn": von, "gast_ende": bis, "bemerkung": bemerkung}


_riedel = dict(gast=501, zimmer="214", gastname="Musterfrau, Lena",
               von="2026-08-30", bis="2026-09-04")
# Bauer reist frueher an und spaeter ab als Musterfrau, dessen Aufenthalt am Kopf
# steht — der Fall, an dem PEPPOL-EN16931-R110/R111 haengen.
_bauer = dict(gast=502, zimmer="215", gastname="Beispiel, Max",
              von="2026-08-28", bis="2026-09-06")
_buchungen = []
_trx = 1000
# Bauer (Zimmer 215) ist ZUERST gebucht: Die Sortierung nach Zimmer muss etwas
# zu tun haben, sonst kann ihre Pruefung nicht rot werden.
for _preis in (189.00, 189.00, 216.09, 216.09, 216.09):   # Bauer: zwei Preise
    _buchungen.append(_buchung(_trx := _trx + 1, "1000", "Übernachtung", _preis, 7, **_bauer))
_buchungen.append(_buchung(_trx := _trx + 1, "5200", "Parken", 30.00, 19,
                           bemerkung="Tiefgarage", **_bauer))
# Inklusivleistungen ohne Betrag: fuenfmal 0,00. Bis zum 29.09.2026 sollten sie
# EINE Position werden; sie gehen jetzt gar nicht mehr hinaus. Grund, an einer
# echten Gruppenrechnung nachgesehen: Solche Buchungen stammen aus der
# Reservierung des GRUPPENKOPFS, waehrend die berechneten Leistungen aus den
# darauf gerouteten Reservierungen kommen — fuer den Empfaenger also kein
# Leistungsnachweis. Dazu kam, dass sie sich nur zusammenfassen liessen, wenn
# OPERA die Menge 1 fuehrt; bei Menge 0 gibt es keinen Stueckpreis, und dann
# standen zehn gleich benannte Zeilen "1 x 0,00" nebeneinander.
for _i in range(5):
    _buchungen.append(_buchung(_trx := _trx + 1, "2010", "Frühstück inklusive", 0.00, 7, **_bauer))
for _i in range(5):                        # Musterfrau: 5 Naechte zu 216,09 und Fruehstueck
    _buchungen.append(_buchung(_trx := _trx + 1, "1000", "Übernachtung", 216.09, 7, **_riedel))
    _buchungen.append(_buchung(_trx := _trx + 1, "2000", "Frühstück", 25.00, 7, **_riedel))
# Eine Nacht gebucht und wieder storniert — hebt sich in der Gruppe auf
_buchungen.append(_buchung(_trx := _trx + 1, "1000", "Übernachtung", 216.09, 7, **_riedel))
_buchungen.append(_buchung(_trx := _trx + 1, "1000", "Übernachtung", -216.09, 7, menge=-1, **_riedel))
# Minibar gebucht und storniert — die Position faellt ganz weg
_buchungen.append(_buchung(_trx := _trx + 1, "3000", "Minibar", 4.50, 19, **_riedel))
_buchungen.append(_buchung(_trx := _trx + 1, "3000", "Minibar", -4.50, 19, menge=-1, **_riedel))


def _rechnung_aus(buchungen):
    """Kopf, Steuergruppen und Summen so, wie OPERA sie fuehrt: Grundlage je
    Satz aus den ungerundeten Nettobetraegen, Brutto auf den Cent."""
    gruppen = {}
    for b in buchungen:
        gruppen.setdefault(b["classifiedtaxcategorypercent"], []).append(b)
    steuer = [{"taxcategoryid": "S", "taxcategorypercent": s,
               "taxableamount": round(sum(b["lineextensionamountnet"] for b in bs), 2),
               "taxamount": round(sum(b["lineextensionamount"] - b["lineextensionamountnet"]
                                      for b in bs), 2)}
              for s, bs in gruppen.items()]
    netto = round(sum(b["lineextensionamountnet"] for b in buchungen), 2)
    brutto = round(sum(b["lineextensionamount"] for b in buchungen), 2)
    return {"bill_no": 1399001,
            "header": dict(rechnung["header"], id=1399001, prepaidamount=0.0,
                           payableamount=brutto, gastname="Musterfrau, Lena",
                           startdate="2026-08-30", enddate="2026-09-04"),
            "lines": json.loads(json.dumps(buchungen)),
            "tax_breakdown": steuer,
            "totals": {"invoicenet": netto, "invoicegross": brutto,
                       "invoicetaxtotal": round(brutto - netto, 2), "spay_cl": 0.0},
            "deposits": [],
            "kontrolle": {"kopf_netto": netto, "kopf_brutto": brutto,
                          "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0}}


_gruppe = _rechnung_aus(_buchungen)
_dokumente = {}
# Ueber den ECHTEN Weg, den Detailseite und Erzeugung gehen — nicht ueber einen
# Nachbau der Aufrufe. Nur OPERA und die Adresssuche sind ersetzt.
_echt_r4, _echt_e4 = opera.rechnung, opera.empfaenger
opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_gruppe))
opera.empfaenger = lambda bill_no: [{"email": "rechnung@beispiel.de"}]
store.rechnung_anlegen({"bill_no": 1399001, "resort": "IHRHAUS", "invoice_no": "G",
                        "issuedate": "2026-09-04", "kunde": "Gruppe GmbH",
                        "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
try:
    for _art in ("A", "B", "C"):
        store.setzen(1399001, positionen=_art)
        _d = ablauf.rechnungsdaten(cfg, 1399001)
        _dokumente[_art] = (_d, xml_build.bauen(_d).decode())
finally:
    opera.rechnung, opera.empfaenger = _echt_r4, _echt_e4
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 1399001")
for _art, (_d, _x) in _dokumente.items():
    _h = xml_build.pruefsummen(_d)
    pruefe(_h == [], f"{_art}: Vorpruefung sauber ({_h})")
    pruefe(abs(sum(float(z["lineextensionamountnet"]) for z in _d["lines"])
               - sum(b["lineextensionamountnet"] for b in _buchungen)) < 1e-6,
           f"{_art}: die Summe der ungerundeten Nettobetraege bleibt dieselbe")
for _feld in ("TaxInclusiveAmount", "PayableAmount", "TaxExclusiveAmount"):
    _werte = {a: _betrag(x, _feld) for a, (_, x) in _dokumente.items()}
    pruefe(len(set(_werte.values())) == 1,
           f"{_feld} ist in allen drei Darstellungen gleich ({_werte})")
_steuer = {a: _re.findall(r"<cac:TaxSubtotal>\s*<cbc:TaxableAmount[^>]*>([-0-9.]+)<"
                          r".*?<cbc:TaxAmount[^>]*>([-0-9.]+)<", x, _re.S)
           for a, (_, x) in _dokumente.items()}
pruefe(_steuer["B"] == _steuer["C"],
       f"B und C weisen dieselben Steuergruppen aus ({_steuer['B']} / {_steuer['C']})")

_b_d, _b_x = _dokumente["B"]
_b_zeilen = [(z["itemname"], z["invoicedquantity"], z.get("bruttopreis")) for z in _b_d["lines"]]
_ohne = sum(1 for b in _buchungen if opera.ohne_betrag(b))
pruefe(len(_b_d["lines"]) == 4,
       f"B: 25 Buchungen werden 4 Positionen ({_b_zeilen})")
pruefe(("Übernachtung", 8, 216.09) in _b_zeilen and ("Übernachtung", 2, 189.00) in _b_zeilen,
       "B: gleicher Preis wird zusammengefasst, zwei Preise bleiben zwei Positionen")
pruefe(not any(n == "Frühstück inklusive" for n, _m, _p in _b_zeilen),
       f"B: Inklusivleistungen ohne Betrag gehen gar nicht hinaus ({_b_zeilen})")
pruefe(_b_d.get("ohne_betrag") == _ohne == 5,
       f"B: und die Seite sagt, wieviele weggelassen wurden ({_b_d.get('ohne_betrag')})")
# Das Weglassen darf die Rechnung nicht veraendern — sonst waere es keine
# Darstellungsfrage, sondern ein Betragsfehler.
pruefe(_betrag(_b_x, "TaxInclusiveAmount") == _betrag(_dokumente["A"][1], "TaxInclusiveAmount"),
       "B: der Gesamtbetrag bleibt, obwohl fuenf Positionen fehlen")
pruefe(not any(z["itemname"] == "Minibar" for z in _b_d["lines"])
       and "<cac:AllowanceCharge>" not in _b_x,
       "B: Buchung und Storno heben sich auf — keine Position, kein Abschlag")
pruefe("Zi. " not in _b_x and _b_x.count("<cac:InvoicePeriod>") == 1,
       "B: kein Gast und kein Zeitraum an den Positionen, nur der Kopfzeitraum")
pruefe("<cbc:Note>Tiefgarage</cbc:Note>" in _b_x,
       "B: eine Bemerkung an der Buchung bleibt erhalten")
# Der Einzelpreis entsteht erst in der Normalisierung — gegen DEREN Ergebnis
# pruefen, nicht gegen die gebuendelte Zeile davor (dort ist er noch leer).
_uebern = [z for z in xml_build._normalisieren(_b_d)["lines"]
           if z["itemname"] == "Übernachtung" and z["invoicedquantity"] == 8][0]
pruefe(_uebern.get("priceamount") and not _uebern.get("pricebasequantity")
       and round(8 * float(_uebern["priceamount"]), 2) == round(float(_uebern["lineextensionamountnet"]), 2),
       f"B: R120 geht auf — 8 x {_uebern.get('priceamount')} = {_uebern['lineextensionamountnet']}")

_c_d, _c_x = _dokumente["C"]
_c_notes = [z.get("bemerkung") for z in _c_d["lines"]]
pruefe(len(_c_d["lines"]) == 5,
       f"C: je Gast gebuendelt — 2 fuer Musterfrau, 3 fuer Bauer ({_c_notes})")
pruefe(_c_notes[0].startswith("Zi. 214 · Musterfrau, Lena"),
       f"C: die erste Position nennt Zimmer und Gast ({_c_notes[0]})")
pruefe("Zi. 215 · Beispiel, Max · Tiefgarage" in _c_notes,
       "C: die Bemerkung der Buchung steht hinter Zimmer und Name")
pruefe([z["gast_zimmer"] for z in _c_d["lines"]] == ["214", "214", "215", "215", "215"],
       "C: nach Zimmer geordnet, die Positionen eines Gastes stehen beieinander")
pruefe(_c_x.count("<cac:InvoicePeriod>") == 1 + len(_c_d["lines"]),
       "C: jede Position traegt den Aufenthalt (BT-134/135)")
_c_zeile = _c_x[_c_x.index("<cac:InvoiceLine>"):_c_x.index("</cac:InvoiceLine>")]
_reihe = ["<cbc:ID>", "<cbc:Note>", "<cbc:InvoicedQuantity", "<cbc:LineExtensionAmount",
          "<cac:InvoicePeriod>", "<cac:Item>", "<cac:Price>"]
pruefe(all(_t in _c_zeile for _t in _reihe)
       and [_c_zeile.index(_t) for _t in _reihe] == sorted(_c_zeile.index(_t) for _t in _reihe),
       "C: UBL-Reihenfolge in der Position — Note, Menge, Betrag, Zeitraum, Item, Preis")
pruefe("<cbc:StartDate>2026-08-30</cbc:StartDate>" in _c_zeile,
       "C: der Zeitraum ist der der Reservierung")
_kopfzeit = _c_x[_c_x.index("<cac:InvoicePeriod>"):_c_x.index("</cac:InvoicePeriod>")]
pruefe("<cbc:StartDate>2026-08-28</cbc:StartDate>" in _kopfzeit
       and "<cbc:EndDate>2026-09-06</cbc:EndDate>" in _kopfzeit,
       f"C: der Rechnungszeitraum umfasst alle Aufenthalte (R110/R111) ({_kopfzeit.split()[1:3]})")
_b_kopfzeit = _b_x[_b_x.index("<cac:InvoicePeriod>"):_b_x.index("</cac:InvoicePeriod>")]
pruefe("<cbc:StartDate>2026-08-30</cbc:StartDate>" in _b_kopfzeit,
       "B: ohne Positionszeitraum bleibt der Aufenthalt am Kopf, wie er ist")
# Und die Vorpruefung sieht einen Positionszeitraum ausserhalb selbst — der
# KoSIT-Validator laeuft nur auf dem Server.
_eng = json.loads(json.dumps(_c_d))
_eng["header"].update(startdate="2026-08-30", enddate="2026-09-04")
_he = xml_build.pruefsummen(_eng)
pruefe(any("R110" in h for h in _he) and any("R111" in h for h in _he),
       f"die Vorpruefung meldet R110 und R111, wenn der Kopf zu eng ist ({len(_he)} Befunde)")
from lxml import etree as _et3
_c_baum = _et3.fromstring(_c_x.encode())
_ns3 = {"cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"}
pruefe(len(_c_baum.findall("cac:InvoiceLine/cac:InvoicePeriod", _ns3)) == len(_c_d["lines"])
       and _c_baum.findtext("cac:InvoiceLine/cbc:Note", namespaces=_ns3) == "Zi. 214 · Musterfrau, Lena",
       "C: im geparsten Dokument hat jede Position Zeitraum und Gast")

_a_d, _ = _dokumente["A"]
pruefe(len(_a_d["lines"]) + len(_a_d.get("allowances") or [])
       == len(_buchungen) - _ohne,
       "A: jede Buchung MIT BETRAG bleibt einzeln — wie vor dem 14.09.")
pruefe(_a_d.get("ohne_betrag") == _ohne,
       f"A: auch einzeln dargestellt bleiben betragslose Buchungen draussen "
       f"({_a_d.get('ohne_betrag')})")

# Sonderfaelle: Menge null wird nie zusammengefasst; ein unvollstaendiger
# oder verkehrter Zeitraum bleibt ganz weg (BR-30).
_null = [_buchung(1, "1000", "X", 10.00, 7, menge=0), _buchung(2, "1000", "X", 10.00, 7, menge=0)]
# Den Preis ausdruecklich setzen: Mit Preis None fiele die Buchung schon
# deswegen in den Zweig "einzeln", und die Pruefung der Menge waere blind.
for _z in _null:
    _z["bruttopreis"] = 10.00
pruefe(len(opera.positionen_buendeln(_null, "B")) == 2,
       "eine Buchung mit Menge 0 wird nicht mit anderen verrechnet")

# Betragslose Buchungen: die Paketbestandteile. OPERA bucht eine Pauschale als
# Huelle plus Bestandteile; die Bestandteile, deren Erloes in der Huelle steckt,
# stehen mit 0,00 da und mit MENGE 0. Damit haben sie keinen Stueckpreis
# (NULLIF), fallen in den Zweig "einzeln" und wurden nie zusammengefasst — auf
# einer Gruppenrechnung standen zehn gleich benannte Zeilen "1 x 0,00"
# nebeneinander. Sie werden jetzt in ablauf.rechnungsdaten() ausgesondert.
#
# Die Gegenprobe ist wichtiger als die Probe: Die STEUERZEILEN (Codes 71xx)
# fuehren einen Nettobetrag und KEIN Brutto. Wer nur aufs Brutto sieht, wirft
# sie mit weg und verliert echtes Geld.
pruefe(opera.ohne_betrag({"lineextensionamountnet": 0, "lineextensionamount": 0}),
       "Paketbestandteil ohne Betrag wird als betragslos erkannt")
pruefe(not opera.ohne_betrag({"lineextensionamountnet": 3334.82, "lineextensionamount": 0}),
       "Steuerzeile mit Netto, aber ohne Brutto, gilt NICHT als betragslos")
pruefe(not opera.ohne_betrag({"lineextensionamountnet": -50.0, "lineextensionamount": -53.5}),
       "ein Storno gilt nicht als betragslos")
pruefe(opera.ohne_betrag({"lineextensionamountnet": None, "lineextensionamount": None}),
       "fehlende Betraege gelten als betragslos")
# Menge summiert sich auf null, der Betrag nicht: 3 x 10,00 und -3 x -9,99
# tragen beide den Preis 3,33. Zusammengefasst ergaebe das "0 x ... = 0,01" —
# nicht nachrechenbar. Die Buchungen muessen einzeln stehen bleiben.
_schief = [_buchung(1, "1000", "X", 10.00, 7, menge=3), _buchung(2, "1000", "X", -9.99, 7, menge=-3)]
_s = opera.positionen_buendeln(_schief, "B")
pruefe(len(_s) == 2 and {z["invoicedquantity"] for z in _s} == {3, -3},
       f"Menge null bei einem Betrag: die Buchungen bleiben einzeln ({[(z['invoicedquantity'], z['lineextensionamount']) for z in _s]})")
# Zimmerwechsel: EINE Reservierung, Buchungen aus zwei Zimmern.
_umzug = [_buchung(1, "1000", "Übernachtung", 216.09, 7, gast=9, zimmer="101", gastname="Umzug, Uwe"),
          _buchung(2, "1000", "Übernachtung", 216.09, 7, gast=9, zimmer="202", gastname="Umzug, Uwe")]
_u = opera.positionen_buendeln(_umzug, "C")
pruefe(sorted(z["bemerkung"] for z in _u) == ["Zi. 101 · Umzug, Uwe", "Zi. 202 · Umzug, Uwe"],
       f"C: ein Zimmerwechsel ergibt je Zimmer eine Position ({[z['bemerkung'] for z in _u]})")
pruefe(len(opera.positionen_buendeln(_umzug, "B")) == 1,
       "B: dort bleibt es eine Position — das Zimmer steht nicht daran")
# Ein Rabatt fuer einen Gast wird zum Abschlag — und traegt den Gast mit.
_rabatt = [_buchung(1, "1000", "Übernachtung", 216.09, 7, **_riedel),
           _buchung(2, "9100", "Rabatt", -20.00, 7, **_riedel)]
_ra = xml_build._normalisieren({"lines": opera.positionen_buendeln(_rabatt, "C"),
                                "tax_breakdown": [], "totals": {}})
pruefe([a["reason"] for a in _ra["allowances"]] == ["Rabatt · Zi. 214 · Musterfrau, Lena"],
       f"C: der Abschlag nennt Zimmer und Gast ({[a['reason'] for a in _ra['allowances']]})")
_rb = xml_build._normalisieren({"lines": opera.positionen_buendeln(_rabatt, "B"),
                                "tax_breakdown": [], "totals": {}})
pruefe([a["reason"] for a in _rb["allowances"]] == ["Rabatt"],
       "B: dort bleibt der Abschlag ohne Gast, wie bisher")
# Seit 1.5.5: BT-73/74 aus den Buchungstagen der Leistungen, nicht aus dem
# Aufenthalt — der Kopf wird also auch verengt.
_frueh = {"startdate": "2026-08-01", "enddate": "2026-08-31"}
opera.rechnungszeitraum(_frueh, [{"zeitraum_beginn": "2026-08-10", "zeitraum_ende": "2026-09-02"}])
pruefe(_frueh == {"startdate": "2026-08-10", "enddate": "2026-09-02"},
       f"der Rechnungszeitraum folgt den Positionen ({_frueh})")
_lz = {"startdate": "2026-11-01", "enddate": "2026-11-05"}
opera.rechnungszeitraum(_lz, [
    {"leistung_von": "2026-11-01", "leistung_bis": "2026-11-03", "lineextensionamountnet": 300},
    {"leistung_von": "2026-11-02", "leistung_bis": "2026-11-02", "lineextensionamountnet": 12.5},
    {"leistung_von": "2026-11-09", "leistung_bis": "2026-11-09", "lineextensionamountnet": -50}])
pruefe((_lz["startdate"], _lz["enddate"]) == ("2026-11-01", "2026-11-03"),
       f"BT-73/74: erster bis letzter Buchungstag, ein Storno danach dehnt nicht ({_lz})")
_lg = {"startdate": "2026-11-01", "enddate": "2026-11-05"}
opera.rechnungszeitraum(_lg, [{"leistung_von": "2026-11-09", "leistung_bis": "2026-11-09",
                               "lineextensionamountnet": -50}])
pruefe((_lg["startdate"], _lg["enddate"]) == ("2026-11-09", "2026-11-09"),
       f"BT-73/74: reine Gutschrift, dann zaehlen die negativen Buchungen ({_lg})")
_lo = {"startdate": "2026-11-01", "enddate": "2026-11-05"}
opera.rechnungszeitraum(_lo, [{"lineextensionamountnet": 10}])
pruefe((_lo["startdate"], _lo["enddate"]) == ("2026-11-01", "2026-11-05"),
       "BT-73/74: ohne Buchungstag bleibt der Aufenthalt")
_la = {"startdate": "2026-11-01", "enddate": "2026-11-05"}
opera.rechnungszeitraum(_la, [{"leistungsdatum": "2026-11-01", "lineextensionamountnet": 100},
                              {"leistungsdatum": "2026-11-03", "lineextensionamountnet": 100}])
pruefe((_la["startdate"], _la["enddate"]) == ("2026-11-01", "2026-11-03"),
       f"BT-73/74 auch bei Art A (nur Buchungsdatum) ({_la})")
_bs = opera.positionen_buendeln([
    {"trx_no": 1, "itemcode": "1000", "itemname": "Logis", "invoicedquantity": 1, "lineextensionamountnet": 100,
     "lineextensionamount": 107, "priceamount": 100, "classifiedtaxcategorypercent": 7, "leistungsdatum": "2026-11-01"},
    {"trx_no": 2, "itemcode": "1000", "itemname": "Logis", "invoicedquantity": 1, "lineextensionamountnet": 100,
     "lineextensionamount": 107, "priceamount": 100, "classifiedtaxcategorypercent": 7, "leistungsdatum": "2026-11-02"},
    {"trx_no": 3, "itemcode": "1000", "itemname": "Logis", "invoicedquantity": 1, "lineextensionamountnet": 100,
     "lineextensionamount": 107, "priceamount": 100, "classifiedtaxcategorypercent": 7, "leistungsdatum": "2026-11-03"},
    {"trx_no": 4, "itemcode": "1000", "itemname": "Logis", "invoicedquantity": -1, "lineextensionamountnet": -100,
     "lineextensionamount": -107, "priceamount": 100, "classifiedtaxcategorypercent": 7, "leistungsdatum": "2026-11-09"}], "B")
_ls = {"startdate": "2026-11-01", "enddate": "2026-11-05"}
opera.rechnungszeitraum(_ls, _bs)
pruefe(_ls["enddate"] == "2026-11-03",
       f"BT-74: ein mitgebuendelter Storno nach der Abreise dehnt nicht ({_ls}, {[z.get('leistung_bis') for z in _bs]})")
_lm = {"startdate": "2026-11-01", "enddate": "2026-11-05"}
opera.rechnungszeitraum(_lm, [{"leistung_von": "2026-11-01", "leistung_bis": "2026-11-03", "lineextensionamountnet": 100},
                              {"zeitraum_beginn": "2026-10-28", "zeitraum_ende": "2026-10-30",
                               "lineextensionamountnet": -0.004}])
pruefe(_lm["startdate"] == "2026-10-28",
       f"BT-73: eine auf 0,00 gerundete Position bleibt Position und zaehlt mit (R110) ({_lm})")
_lr = {"startdate": "2026-11-01", "enddate": "2026-11-05"}
opera.rechnungszeitraum(_lr, [{"leistung_von": "2026-11-02", "leistung_bis": "2026-11-02",
                               "lineextensionamountnet": 10},
                              {"zeitraum_beginn": "2026-10-30", "zeitraum_ende": "2026-11-03",
                               "lineextensionamountnet": 5}])
pruefe(_lr["startdate"] <= "2026-10-30" and _lr["enddate"] >= "2026-11-03",
       f"BT-73/74 umfasst jeden Positionszeitraum (R110/R111) ({_lr})")

# Rundungsrest mit Abschlaegen (Befund aus der Nachpruefung vom 14.09.2026):
# 8 Uebernachtungen, 6 verschiedene Rabatte. Einzeln 8 Positionen, gebuendelt
# 3 — die Grenze fuer den Rundungsausgleich zaehlte nur die Positionen und sank
# unter den echten Rest von 0,03. Die Rechnung wurde gesperrt.
_grenzfall = [_buchung(i + 1, "1000", "Übernachtung", p, 7, gast=1)
              for i, p in enumerate((189.00, 216.09, 149.50, 149.50, 216.09, 149.50, 149.50, 149.50))]
_grenzfall += [_buchung(20 + i, "9100", "Rabatt", r, 7, gast=1)
               for i, r in enumerate((-31.13, -15.39, -26.73, -38.31, -48.40, -31.76))]
_gf = _rechnung_aus(_grenzfall)
# Wie OPERA: Grundlage ungerundet summiert — _rechnung_aus rundet sie, das
# verschiebt genau den Rest, um den es geht.
_gf["tax_breakdown"][0]["taxableamount"] = sum(b["lineextensionamountnet"] for b in _grenzfall)
_gf["kontrolle"]["kopf_netto"] = sum(b["lineextensionamountnet"] for b in _grenzfall)
for _art in ("A", "B"):
    _d = json.loads(json.dumps(_gf))
    _d["lines"] = opera.positionen_buendeln(_d["lines"], _art)
    _h = xml_build.pruefsummen(_d)
    pruefe(_h == [], f"Rundungsrest mit sechs Abschlaegen, {_art}: Vorpruefung sauber ({_h})")
_verkehrt = [_buchung(1, "1000", "X", 10.00, 7, gast=1, zimmer="1", gastname="A",
                      von="2026-09-05", bis="2026-09-01")]
_v = opera.positionen_buendeln(_verkehrt, "C")[0]
pruefe("zeitraum_beginn" not in _v, "ein Zeitraum mit Ende vor Beginn wird nicht ausgegeben")
_ohne_gast = [_buchung(1, "1000", "X", 10.00, 7), _buchung(2, "1000", "X", 10.00, 7)]
_og = opera.positionen_buendeln(_ohne_gast, "C")
pruefe(len(_og) == 1 and not _og[0].get("bemerkung"),
       f"C ohne Gast an der Buchung: zusammengefasst, keine leere 'Zi.'-Bemerkung ({_og})")
pruefe(opera.positionen_buendeln(_buchungen, "A") is _buchungen,
       "A laesst die Buchungen unangetastet")

# Vorbelegung: mehrere Reservierungen -> C; ein Gast -> B; ein Gast an den
# Buchungen, aber keiner am Kopf -> C, sonst stuende der Name nirgends.
pruefe(opera.positionsart_vorschlag({"gastname": "Musterfrau"}, _buchungen)[0] == "C",
       "Vorbelegung: zwei Reservierungen ergeben C")
_einzel = [b for b in _buchungen if b["gast_resv_name_id"] == 501]
pruefe(opera.positionsart_vorschlag({"gastname": "Musterfrau, Lena"}, _einzel)[0] == "B",
       "Vorbelegung: ein Gast ergibt B")
pruefe(opera.positionsart_vorschlag({"gastname": None}, _einzel)[0] == "C",
       "Vorbelegung: Gast nur an den Buchungen ergibt C")
pruefe(opera.positionsart_vorschlag({"gastname": None}, _ohne_gast)[0] == "B",
       "Vorbelegung: gar kein Gast ergibt B")

# Reihenfolge der Entscheidung: Wahl von Hand, feste Vorgabe, Vorbelegung.
_cfg_p = json.loads(json.dumps(cfg))
_cfg_p["property"]["positionen"] = "automatisch"
pruefe(ablauf.positionsart(_cfg_p, {"positionen": "A"}, {"gastname": "R"}, _buchungen)
       == ("A", "von Hand gewählt"), "die Wahl auf der Detailseite gewinnt")
pruefe(ablauf.positionsart(_cfg_p, {}, {"gastname": "R"}, _buchungen)[0] == "C",
       "ohne Wahl gilt die Vorbelegung")
_cfg_p["property"]["positionen"] = "b"
pruefe(ablauf.positionsart(_cfg_p, {}, {"gastname": "R"}, _buchungen)
       == ("B", "feste Vorgabe der Konfiguration"), "eine feste Vorgabe gilt vor der Vorbelegung")
_cfg_p["property"]["positionen"] = "Gruppe"
pruefe(ablauf.positionsart(_cfg_p, {}, {"gastname": "R"}, _buchungen)[0] == "C",
       "ein unbekannter Wert faellt auf die Vorbelegung zurueck, nicht auf A")
_cfg_p["property"].pop("positionen")
pruefe(ablauf.positionsart(_cfg_p, {"positionen": "x"}, {"gastname": "R"}, _buchungen)[0] == "C",
       "ohne Eintrag und mit ungueltiger Wahl ebenso")
pruefe(_vorlage["property"]["positionen"] == "automatisch",
       "Vorlage: Vorbelegung ist 'automatisch'")

# Die Zuordnung zum Gast in der ABFRAGE: bei umgeleiteten Buchungen der
# Ursprung, nicht das Masterkonto. Ohne Kommentare gelesen.
_zeilen_sql = "\n".join(z.split("--")[0] for z in
                        (BASE / "sql" / "opera" / "invoice_lines.sql").read_text(encoding="utf-8").splitlines())
pruefe("NVL(ft.original_resv_name_id, ft.resv_name_id) AS gast_resv_name_id" in _zeilen_sql
       and "NVL(ft.original_room, ft.room)                 AS gast_zimmer" in _zeilen_sql,
       "die Abfrage ordnet die Buchung dem Ursprungszimmer zu")
pruefe("rn.resv_name_id = NVL(ft.original_resv_name_id, ft.resv_name_id)" in _zeilen_sql,
       "und holt Name und Aufenthalt von DIESER Reservierung")
pruefe("g.company" not in _zeilen_sql, "ohne Rueckfall auf den Firmennamen")

# --- Versionsschalter XRechnung ---------------------------------------------
# 4.0 gibt es am 14.09.2026 nicht. Der Schalter muss trotzdem wirken: Vorlage,
# CustomizationID und Regelwerk kommen aus EINER Angabe, und eine unbekannte
# Version erzeugt keine Datei, statt still auf 3.0.2 zu fallen.
print("8b) Kontakt des Hauses: Konfiguration vor OPERA")
# Entscheidung vom 14.09.2026. Geprueft ueber opera.rechnung() selbst, mit
# einer ersetzten Datenbank, die fuer das Resort eigene Werte liefert — nicht
# ueber einen Nachbau der Reihenfolge.
_echt_abfrage2 = opera.db.abfrage


def _db_mit_resortkontakt(sql, parameter=None):
    if "invoice_header.sql" in sql.splitlines()[0]:
        return [{"issuedate": "2026-09-10", "reservierungsnummer": "4711",
                 "suppliercontacttelephone": "+49 30 000000 (OPERA)",
                 "suppliercontactelectronicmail": "rezeption@opera.example"}]
    return []


opera.db.abfrage = _db_mit_resortkontakt
# --- 1.8.0: Codes fuer die Gegenprobe (Fall Aachen, Rechnung 125761) ---
# Positionen 250.58, Kopf netto 248.08, brutto 274.90; City Tax 2.50 (Code CTAX,
# Gruppe XX — nicht MI) und Paid Out 5.00 (Code POS, Gruppe YY — nicht PAIDOUTS).
def _fall_aachen(kontrolle_extra=None):
    def _z(code, gruppe, netto, pct, name):
        return {"itemcode": code, "tc_group": gruppe, "itemname": name, "invoicedquantity": 1,
                "lineextensionamountnet": netto, "lineextensionamount": round(netto * (1 + pct / 100), 2),
                "bruttopreis": round(netto * (1 + pct / 100), 2), "classifiedtaxcategorypercent": pct,
                "classifiedtaxcategoryid": "S" if pct else "Z", "taxschemeid": "VAT"}
    lines = [_z("BAR", "FB", 3.28, 19, "Bar 1 Soft Drinks"), _z("WINE", "FB", 37.81, 19, "Bar 1 Wine"),
             _z("POS", "YY", 5.00, 0, "POS Paid Out"), _z("ACC", "ACC", 165.88, 7, "Accommodation (1)"),
             _z("CTAX", "XX", 2.50, 0, "Accomodation Tax City of Aachen"), _z("BF7", "FB", 16.36, 7, "Breakfast 7%"),
             _z("BF19", "FB", 6.30, 19, "Breakfast 19%"), _z("PARK", "OT", 13.45, 19, "Parking")]
    r = json.loads(json.dumps(rechnung))
    r["lines"] = lines
    r["allowances"] = []
    r["tax_breakdown"] = [
        {"taxcategoryid": "Z", "taxcategorypercent": 0, "taxableamount": 7.50, "taxamount": 0},
        {"taxcategoryid": "S", "taxcategorypercent": 7, "taxableamount": 182.24, "taxamount": 12.76},
        {"taxcategoryid": "S", "taxcategorypercent": 19, "taxableamount": 60.84, "taxamount": 11.56}]
    r["totals"] = {"invoicenet": 250.58, "invoicegross": 274.90, "invoicetaxtotal": 24.32,
                   "prepaidamount": 0, "payableamount": 274.90}
    r["kontrolle"] = dict({"kopf_netto": 248.08, "kopf_brutto": 274.90, "anzahlung_netto": 0.0,
                           "anzahlung_brutto": 0.0}, **(kontrolle_extra or {}))
    return r
_fa = _fall_aachen()
pruefe(any(f.startswith("Folio-Klammer") for f in xml_build.pruefsummen(_fa)),
       "Fall Aachen ohne Codes: Folio-Klammer haelt an (Gruppen unbekannt) — wie gemeldet")
_fb = _fall_aachen({"codes_durchlauf": ["POS"], "codes_wie_steuer": ["ctax"]})
pruefe(not [f for f in xml_build.pruefsummen(_fb) if f.startswith(("Folio-Klammer", "Steuersatz"))],
       f"Fall Aachen mit Codes: Klammer und 0-%-Topf erklaert ({[f for f in xml_build.pruefsummen(_fb) if f.startswith(('Folio', 'Steuer'))]})")
pruefe(xml_build.bauen(_fa) == xml_build.bauen(_fb), "Codes aendern die XRechnung nicht (byte-gleich)")
_fc = _fall_aachen({"codes_durchlauf": ["POS"], "codes_wie_steuer": ["CTAX"]})
_fc["kontrolle"]["kopf_brutto"] = 272.40
pruefe(any(f.startswith("Folio-Klammer") for f in xml_build.pruefsummen(_fc)),
       "mit Codes, aber Brutto weicht von OPERA ab: weiter angehalten")
_fd = _fall_aachen({"codes_wie_steuer": ["CTAX", "POS"]})
pruefe(any(f.startswith("Folio-Klammer") for f in xml_build.pruefsummen(_fd)),
       "falscher Code in der Liste (Paid Out als Steuer): Klammer geht nicht auf, angehalten")
_f19 = _fall_aachen({"codes_durchlauf": ["POS", "PARK"], "codes_wie_steuer": ["CTAX"]})
pruefe(xml_build._netto_der(_f19, "durchlauf") == 5,
       "Code mit 19 % in codes_durchlauf zaehlt fuer den 0-%-Topf nicht mit")
pruefe(any(c["code"] == "PARK" and "zählt hier nicht" in c["einordnung"]
           for c in xml_build.codes_abgleich(_f19)["zeilen"]),
       "Abgleich zeigt einen Code mit Steuersatz als 'wirkt nicht'")
_fm = _fall_aachen({"codes_durchlauf": ["POS", "PARK"]})
_fm["lines"].append(dict(_fm["lines"][-1], lineextensionamountnet=3.0, lineextensionamount=3.0, bruttopreis=3.0,
                         classifiedtaxcategorypercent=0, classifiedtaxcategoryid="Z"))
_pk = [c for c in xml_build.codes_abgleich(_fm)["zeilen"] if c["code"] == "PARK"]
pruefe(len(_pk) == 2 and {(c["satz"], c["einordnung"]) for c in _pk}
       == {("0 %", "durchlaufender Posten"), ("mit USt", "zählt hier nicht (Steuersatz nicht 0 %)")}
       and xml_build._netto_der(_fm, "durchlauf") == 8,
       "Code mit 0 % und mit USt: zwei Zeilen mit Satz, nur der 0-%-Anteil zaehlt")
_fz = _fall_aachen({"codes_wie_steuer": ["CTAX"]})
for _l in _fz["lines"]:
    if _l["itemcode"] == "CTAX":
        _l["classifiedtaxcategorypercent"] = 7
pruefe(xml_build._netto_der(_fz, "wie_steuer") == 2.5, "Kategorie Z mit Altwert im Satz zaehlt als 0 % (wie in der XRechnung)")
pruefe(xml_build.codes_fuer_kontrolle({"codes_durchlauf": ["CTAX", "POS"], "codes_wie_steuer": "ctax"})
       == {"codes_durchlauf": ["POS"], "codes_wie_steuer": []},
       "Code in beiden Listen (von Hand) gilt fuer keine")
_ab = xml_build.codes_abgleich(_fb)
pruefe({(c["code"], c["einordnung"]) for c in _ab["zeilen"]} >= {("POS", "durchlaufender Posten"), ("CTAX", "wie eine Steuer")}
       and str(_ab["kopf_netto"]) == "248.08" and str(_ab["summe"]) == "250.58",
       "Abgleich-Anzeige: Codes, Einordnung, Kopf und Summe")
# Von Hand in app.json: Text statt Liste, leere Eintraege — leerer Code trifft nie.
pruefe(xml_build.trx_code_liste("POS, ctax") == ["CTAX", "POS"] and xml_build.trx_code_liste(["", " "]) == [],
       "Codeliste: Text an Kommas getrennt, leere Eintraege verworfen")
pruefe(not xml_build._ist({"itemcode": "", "tc_group": ""}, "durchlauf", _fall_aachen({"codes_durchlauf": [""]})),
       "leerer Code in der Liste trifft keine Buchung ohne Code")
_fw = _fall_aachen({"codes_durchlauf": "POS", "codes_wie_steuer": "CTAX"})
pruefe(not [f for f in xml_build.pruefsummen(_fw) if f.startswith(("Folio-Klammer", "Steuersatz"))],
       "Codes als Text (von Hand in app.json) wirken wie eine Liste")
_fanz = json.loads(json.dumps(_fb)); _fanz["kontrolle"]["anzahlung_netto"] = 100.0
pruefe(xml_build.codes_abgleich(_fanz)["mit_anzahlung"] and xml_build.codes_abgleich(dict(_fb, anzahlung_abzuege=[{"x": 1}]))["mit_anzahlung"]
       and not xml_build.codes_abgleich(_fb)["mit_anzahlung"],
       "Abgleich: Anzahlung (Folio oder Abzug) wird erkannt")
for _roh_c, _soll_c in ((None, []), (9900, ["9900"]), (["POS, 9900"], ["9900", "POS"]), ("a;b", ["A", "B"]), ([""], []),
                        (["CT;AX"], ["AX", "CT"]), ("9900 PO, CTAX", ["CTAX"])):
    pruefe(xml_build.trx_code_liste(_roh_c) == _soll_c, f"Codeliste aus {_roh_c!r} -> {_soll_c}")
for _cl, _ok in ((["POS", "9900", "PAID_OUT", "a-b", "CT.AC", "C/T"], True), (["X" * 21], False),
                 (["P\tO"], False), (["PO S"], False), (["P\x85O"], False), (["ß" * 10], True), (["ß" * 11], False),
                 ("CTAX;CITYTAX", True), ([], True)):
    pruefe((xml_build.trx_codes_pruefen(_cl) == "") is _ok, f"Transaktionscodes {_cl!r} — {'gueltig' if _ok else 'abgelehnt'}")

# --- BT-30 / BT-33: Registernummer und rechtliche Angaben (nur Konfiguration) ---
_v = json.loads(json.dumps(rechnung))
_v["header"].pop("supplierlegalregistrationid", None); _v["header"].pop("supplierlegalform", None)
_t_ohne = xml_build.bauen(_v).decode()
_vk = _t_ohne[_t_ohne.index("<cac:AccountingSupplierParty>"):_t_ohne.index("</cac:AccountingSupplierParty>")]
_vle = _vk[_vk.index("<cac:PartyLegalEntity>"):_vk.index("</cac:PartyLegalEntity>")]
pruefe("CompanyID" not in _vle and "CompanyLegalForm" not in _vle,
       "BT-30/BT-33 leer: PartyLegalEntity des Verkaeufers wie bisher (nur RegistrationName)")
_v["header"].update(supplierlegalregistrationid="HRB 12345 B",
                    supplierlegalform="GmbH & Co. KG; Sitz: Musterstadt; Amtsgericht Musterstadt <HRA 1>")
_t_mit = xml_build.bauen(_v).decode()
_vk = _t_mit[_t_mit.index("<cac:AccountingSupplierParty>"):_t_mit.index("</cac:AccountingSupplierParty>")]
_vle = _vk[_vk.index("<cac:PartyLegalEntity>"):_vk.index("</cac:PartyLegalEntity>")]
pruefe("<cbc:CompanyID>HRB 12345 B</cbc:CompanyID>" in _vle
       and "<cbc:CompanyLegalForm>GmbH &amp; Co. KG; Sitz: Musterstadt; Amtsgericht Musterstadt &lt;HRA 1&gt;</cbc:CompanyLegalForm>" in _vle
       and _vle.index("RegistrationName") < _vle.index("CompanyID") < _vle.index("CompanyLegalForm"),
       "BT-30/BT-33 in PartyLegalEntity des Verkaeufers, UBL-Reihenfolge, maskiert")
pruefe(_t_mit.count("<cbc:CompanyID>DE123456789</cbc:CompanyID>") == 1,
       "BT-31 (USt-IdNr.) bleibt unveraendert in PartyTaxScheme")
pruefe(not [f for f in xml_build.pruefsummen(_v) if f.startswith(("BT-30", "BT-33"))],
       "gueltige BT-30/BT-33: keine Meldung in der Vorpruefung")
for _hr, _ok in (("HRB 12345", True), ("HRA 1", True), ("GnR 77", True), ("GsR 5", True), ("PR 1234", True),
                 ("VR 9999", True), ("HRB 12345 B", True), ("HRB12345", True), ("  HRB   12345  ", True),
                 ("", True), ("DE123456789", False), ("HRB 0123", False), ("hrb 12345", False),
                 ("Amtsgericht Berlin HRB 12345", False), ("HRB 12345678", False), ("HRC 1", False),
                 ("HRB 12345 b", False), ("HRB 12345, AG Musterstadt", False), ("HRB\n12345\nX", True)):
    pruefe((xml_build.registernummer_pruefen(_hr) == "") is _ok, f"BT-30 {_hr!r} — {'gueltig' if _ok else 'abgelehnt'}")
for _roh, _soll in (("HRB12345", "HRB 12345"), ("  HRB   12345  B ", "HRB 12345 B"), ("VR 9", "VR 9"),
                    ("GenR 123", "GnR 123")):
    pruefe(xml_build.registernummer_normal(_roh) == _soll, f"BT-30 {_roh!r} -> {_soll!r}")
for _ra, _ok in (("GmbH; Sitz: Musterstadt", True), ("", True), ("a\nb", False), ("a\tb", False),
                 ("a\x00b", False), ("x" * 500, True), ("x" * 501, False), ("Ümlaut & Co. <KG>", True),
                 ("a\u2028b", False), ("a\u2029b", False), ("a\x85b", False), ("a\x9fb", False),
                 ("Geschäftsführerin: Zoë Ørsted", True), ("GmbH \ud800", False)):
    pruefe((xml_build.rechtliche_angaben_pruefen(_ra) == "") is _ok, f"BT-33 {_ra[:20]!r} — {'gueltig' if _ok else 'abgelehnt'}")
pruefe("ungültige Unicode" in xml_build.rechtliche_angaben_pruefen("GmbH \ud800"),
       "BT-33: defektes Unicode-Zeichen bekommt eine eigene Meldung")
_v["header"]["supplierlegalregistrationid"] = "DE123456789"
_v["header"]["supplierlegalform"] = "a\nb"
_vf = xml_build.pruefsummen(_v)
pruefe(any(f.startswith("BT-30") for f in _vf) and any(f.startswith("BT-33") for f in _vf),
       "von Hand falsch eingetragene BT-30/BT-33 halten die Rechnung in der Vorpruefung an")
try:
    for _tel, _mail, _soll_tel, _soll_mail, _fall in (
            ("+49 30 111111", "buchhaltung@haus.example", "+49 30 111111",
             "buchhaltung@haus.example", "beides konfiguriert: die Konfiguration gilt"),
            ("", "", "+49 30 000000 (OPERA)", "rezeption@opera.example",
             "nichts konfiguriert: OPERA ist der Rueckfall"),
            ("+49 30 111111", "  ", "+49 30 111111", "rezeption@opera.example",
             "nur Telefon konfiguriert: E-Mail aus OPERA")):
        _cfg_k = json.loads(json.dumps(cfg))
        _cfg_k["property"].update(kontakt_telefon=_tel, kontakt_email=_mail, udf_leitweg="")
        _kk = opera.rechnung(_cfg_k, 1)["header"]
        pruefe((_kk["suppliercontacttelephone"], _kk["suppliercontactelectronicmail"])
               == (_soll_tel, _soll_mail),
               f"{_fall} ({_kk['suppliercontacttelephone']}, {_kk['suppliercontactelectronicmail']})")
    # Von Hand in Vierergruppen eingetragen, wie auf dem Briefbogen
    _cfg_k = json.loads(json.dumps(cfg))
    _cfg_k["property"].update(ust_id="DE 123 456 789", iban="DE02 1203 0000 0000 2020 51",
                              bic=" BYLA DEM1001 ", udf_leitweg="")
    _kk = opera.rechnung(_cfg_k, 1)["header"]
    pruefe((_kk["suppliercompanyid"], _kk["payeefinancialaccountid"], _kk["payeefinancialaccountbic"])
           == ("DE123456789", "DE02120300000000202051", "BYLADEM1001"),
           f"USt-IdNr., IBAN und BIC gehen ohne Leerzeichen in die XRechnung "
           f"({_kk['suppliercompanyid']}, {_kk['payeefinancialaccountid']}, {_kk['payeefinancialaccountbic']})")
    # BT-30/BT-33 kommen nur aus der Konfiguration; fehlen die Schluessel, bleibt beides leer.
    _cfg_k = json.loads(json.dumps(cfg))
    _cfg_k["property"].update(handelsregister=" HRB12345 ", rechtliche_angaben="  GmbH; Sitz: Musterstadt  ",
                              udf_leitweg="")
    _kk = opera.rechnung(_cfg_k, 1)["header"]
    pruefe((_kk["supplierlegalregistrationid"], _kk["supplierlegalform"]) == ("HRB 12345", "GmbH; Sitz: Musterstadt"),
           f"BT-30/BT-33 aus der Konfiguration ({_kk['supplierlegalregistrationid']!r}, {_kk['supplierlegalform']!r})")
    _cfg_k = json.loads(json.dumps(cfg))
    _cfg_k["property"].pop("handelsregister", None); _cfg_k["property"].pop("rechtliche_angaben", None)
    _cfg_k["property"]["udf_leitweg"] = ""
    _kk = opera.rechnung(_cfg_k, 1)["header"]
    pruefe(not _kk["supplierlegalregistrationid"] and not _kk["supplierlegalform"],
           "BT-30/BT-33 ohne Eintrag: leer, nichts aus OPERA")
finally:
    opera.db.abfrage = _echt_abfrage2
_kx = xml_build.bauen(dict(json.loads(json.dumps(rechnung)), header=dict(
    rechnung["header"], suppliercontactelectronicmail="buchhaltung@haus.example"))).decode()
_verk = _kx[_kx.index("<cac:AccountingSupplierParty>"):_kx.index("</cac:AccountingSupplierParty>")]
pruefe('<cbc:EndpointID schemeID="EM">buchhaltung@haus.example</cbc:EndpointID>' in _verk
       and "<cbc:ElectronicMail>buchhaltung@haus.example</cbc:ElectronicMail>" in _verk,
       "die E-Mail steht als elektronische Adresse (BT-34) und als Kontakt (BT-43) beim Verkaeufer")

print("9) Versionsschalter")
from app import validate as _val
pruefe(xml_build.version_aus({}) == "3.0.2", "ohne Angabe gilt 3.0.2")
pruefe(xml_build.version_aus({"xrechnung": {"version": "3.0"}}) == "3.0.2",
       "der fruehere Name '3.0' meint 3.0.2")
try:
    xml_build.version_aus({"xrechnung": {"version": "4.0"}})
    pruefe(False, "eine nicht verfuegbare Version wird abgelehnt")
except xml_build.XmlFehler as e:
    pruefe("4.0" in str(e), f"eine nicht verfuegbare Version wird abgelehnt ({e})")
try:
    xml_build.bauen(json.loads(json.dumps(rechnung)), "4.0")
    pruefe(False, "bauen() erzeugt nichts in einer unbekannten Version")
except xml_build.XmlFehler:
    pruefe(True, "bauen() erzeugt nichts in einer unbekannten Version")
# Die Kennung kommt aus der Versionsliste. Mit einem verfaelschten Eintrag muss
# sie sich im Dokument aendern — sonst stuende sie weiter fest in der Vorlage.
_kennung = xml_build.VERSIONEN["3.0.2"]["customizationid"]
try:
    xml_build.VERSIONEN["3.0.2"]["customizationid"] = "urn:probe:versionsschalter"
    _vx = xml_build.bauen(json.loads(json.dumps(rechnung)), "3.0.2").decode()
finally:
    xml_build.VERSIONEN["3.0.2"]["customizationid"] = _kennung
pruefe("<cbc:CustomizationID>urn:probe:versionsschalter</cbc:CustomizationID>" in _vx,
       "die CustomizationID kommt aus der Versionsliste, nicht fest aus der Vorlage")
pruefe(f"<cbc:CustomizationID>{_kennung}</cbc:CustomizationID>"
       in xml_build.bauen(json.loads(json.dumps(rechnung))).decode()
       and _kennung.endswith("urn:xeinkauf.de:kosit:xrechnung_3.0"),
       "und fuer 3.0.2 ist es die Kennung, die der Validator angenommen hat")
# Regelwerk zur Version
_cfg_v2 = json.loads(json.dumps(cfg))
_cfg_v2["xrechnung"] = {"version": "3.0.2"}
_cfg_v2["validierung"]["kosit_szenarien"] = "validation/xrechnung-{version}/scenarios.xml"
pruefe(_val.szenarien_zur_version(_cfg_v2) == ("validation/xrechnung-3.0.2/scenarios.xml", ""),
       "{version} im Pfad waehlt das Regelwerk mit")
_cfg_v2["validierung"]["kosit_szenarien"] = "validation/xrechnung-3.0.2/scenarios.xml"
pruefe(_val.szenarien_zur_version(_cfg_v2)[1] == "",
       "ein fester Pfad aelterer Anlagen bleibt gueltig, solange er zur Version passt")
_cfg_v2["validierung"]["kosit_szenarien"] = "validation/xrechnung-3.0.1/scenarios.xml"
_befund = _val.szenarien_zur_version(_cfg_v2)[1]
pruefe("passt nicht" in _befund and _befund in _val.zustand(_cfg_v2)["fehlt"],
       f"ein Regelwerk, das nicht zur Version passt, ist ein Befund ({_befund[:60]})")
pruefe(_vorlage["xrechnung"]["version"] == "3.0.2"
       and "{version}" in _vorlage["validierung"]["kosit_szenarien"],
       "Vorlage: Version 3.0.2, Regelwerk ueber {version}")

# =============================================================================
# 10) Befunde aus dem Code-Review vom 14.09.2026
# Jede Pruefung hier stellt den gemeldeten Fall nach und waere ohne die
# Korrektur rot. Die Nummern verweisen auf die Befundliste.
# =============================================================================
print("10) Befunde aus dem Code-Review")
import smtplib as _smtplib
import ssl as _ssl
import threading as _threading
from app import mailer as _mailer, db as _db, automatik as _automatik, config as _config

# --- Mailversand ------------------------------------------------------------
_smtp_protokoll = []


class _FalscherServer:
    """Ersetzt smtplib.SMTP/SMTP_SSL. Haelt fest, was aufgerufen wurde, und
    lehnt Empfaenger ab, wie es ein echter Server tut."""
    ablehnen: set = set()

    def __init__(self, host, port, timeout=None, context=None):
        _smtp_protokoll.append(("verbinden", host, port, context))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        # Wie smtplib: QUIT beim Verlassen. Mitten in einer Anmeldung liest
        # ein echter Server das als Antwort und meldet 501 — das ersetzte die
        # eigene Meldung, wenn die Verbindung nicht vorher geschlossen wurde.
        if getattr(self, "mitten_in_auth", False) and not getattr(self, "geschlossen", False):
            raise _smtplib.SMTPResponseException(501, b"5.5.2 Cannot decode response")
        if _FalscherServer.quit_fehler is not None:
            raise _FalscherServer.quit_fehler
        return False

    quit_fehler = None

    def close(self):
        self.geschlossen = True

    ehlo_fehler = None

    def ehlo(self):
        if _FalscherServer.ehlo_fehler is not None:
            raise _FalscherServer.ehlo_fehler

    def starttls(self, context=None):
        _smtp_protokoll.append(("starttls", context))

    def login(self, benutzer, passwort):
        _smtp_protokoll.append(("login", benutzer))

    fehler_auth = None

    def auth(self, mechanismus, antwort, initial_response_ok=True):
        _smtp_protokoll.append(("auth", mechanismus, antwort(), antwort(b"challenge")))
        if _FalscherServer.fehler_auth is not None:
            raise _FalscherServer.fehler_auth
        return (235, b"2.7.0 Authentication successful")

    def send_message(self, nachricht, from_addr=None, to_addrs=None):
        # Wie smtplib: der Umschlag (RCPT TO) ist quoteaddr der Adresse.
        _smtp_protokoll.append(("senden", list(to_addrs)))
        _smtp_protokoll.append(("umschlag", [_smtplib.quoteaddr(a) for a in to_addrs]))
        _smtp_protokoll.append(("mail_from", _smtplib.quoteaddr(from_addr)))
        _smtp_protokoll.append(("nachricht", nachricht))
        return {a: (554, b"5.7.1 Relay access denied") for a in to_addrs if a in self.ablehnen}


_echt_smtp, _echt_smtp_ssl = _smtplib.SMTP, _smtplib.SMTP_SSL
_smtplib.SMTP = _smtplib.SMTP_SSL = _FalscherServer
_mcfg = json.loads(json.dumps(cfg))
_mcfg["mail"].update(aktiv=True, smtp_host="mail.example", smtp_port=587, verschluesselung="starttls",
                     benutzer="xrechnung", passwort="geheim", absender="rechnung@haus.example",
                     bcc="kopie@haus.example", bcc_city_ledger="", erlaubte_empfaenger=[],
                     betreff="Rechnung {bill_no}", text="Text {bill_no}")
try:
    # Befund 2: Der Kunde wird abgelehnt, die Blindkopie angenommen.
    _FalscherServer.ablehnen = {"kunde@firma.example"}
    try:
        _mailer.senden(_mcfg, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>",
                       xml_name="x.xml")
        pruefe(False, "B2: ein abgelehnter Kunde bei angenommener Blindkopie ist ein Fehler")
    except _mailer.MailFehler as e:
        pruefe("abgelehnt" in str(e), f"B2: ein abgelehnter Kunde bei angenommener Blindkopie ist ein Fehler ({str(e)[:60]})")
    # Umgekehrt: Der Kunde wird angenommen, nur die Blindkopie abgelehnt. Bis
    # zum 12.10.2026 stand das allein im technischen Log; die Oberflaeche
    # meldete Erfolg, und die Kopie im Haus blieb aus, ohne dass es jemand sah.
    _FalscherServer.ablehnen = {"kopie@haus.example"}
    _erg = _mailer.senden(_mcfg, an="kunde@firma.example", bill_no=1, issuedate="",
                          xml=b"<x/>", xml_name="x.xml")
    pruefe("kopie@haus.example" in getattr(_erg, "bcc_abgelehnt", {})
           and str(_erg).startswith("<"),
           "eine abgelehnte Blindkopie kommt beim Aufrufer an, die Kennung bleibt ein Text")
    pruefe("554" in _mailer.ablehnung_text(_erg.bcc_abgelehnt)
           and "Relay access denied" in _mailer.ablehnung_text(_erg.bcc_abgelehnt),
           "und der Grund des Servers steht im Text")
    _FalscherServer.ablehnen = set()
    _smtp_protokoll.clear()
    _mailer.senden(_mcfg, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
    # Befund 8: Das Zertifikat wird geprueft.
    _tls = [e for e in _smtp_protokoll if e[0] == "starttls"]
    pruefe(bool(_tls) and isinstance(_tls[0][1], _ssl.SSLContext)
           and _tls[0][1].verify_mode == _ssl.CERT_REQUIRED and _tls[0][1].check_hostname,
           "B8: STARTTLS mit Zertifikats- und Namenspruefung")
    _smtp_protokoll.clear()
    _mcfg["mail"]["verschluesselung"] = "ssl"
    _mailer.senden(_mcfg, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
    _verb = [e for e in _smtp_protokoll if e[0] == "verbinden"]
    pruefe(bool(_verb) and isinstance(_verb[0][3], _ssl.SSLContext)
           and _verb[0][3].verify_mode == _ssl.CERT_REQUIRED, "B8: SSL ebenso")
    _mcfg["mail"]["verschluesselung"] = "keine"
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mcfg, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "B8: keine Anmeldung ohne Verschluesselung")
    except _mailer.MailFehler:
        pruefe(not any(e[0] == "login" for e in _smtp_protokoll), "B8: keine Anmeldung ohne Verschluesselung")
    _mcfg["mail"]["verschluesselung"] = "starttls"
    # Befund 19: mehrere Adressen in einem Feld.
    _mcfg["mail"]["erlaubte_empfaenger"] = ["@kunde.example"]
    pruefe(not _mailer.empfaenger_erlaubt(_mcfg, "a@kunde.example; b@fremd.example"),
           "B19: 'a@kunde; b@fremd' passiert die Positivliste nicht")
    pruefe(not _mailer.empfaenger_erlaubt({"mail": {"erlaubte_empfaenger": []}}, "a@x.example, b@y.example"),
           "B19: auch ohne Positivliste ist das keine erlaubte Adresse")
    pruefe(_mailer.empfaenger_erlaubt(_mcfg, "rechnung@kunde.example"), "B19: eine einzelne Adresse geht")
    _mcfg["mail"]["erlaubte_empfaenger"] = []
    # Befund 26: Formatangabe im Betreff laesst den Versand nicht scheitern.
    _mcfg["mail"]["betreff"] = "Rechnung {bill_no!z} {"
    try:
        _mailer.senden(_mcfg, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(True, "B26: ein fehlerhafter Betreff laesst den Versand nicht scheitern")
    except Exception as e:
        pruefe(False, f"B26: ein fehlerhafter Betreff laesst den Versand nicht scheitern ({e})")
    _mcfg["mail"]["betreff"] = "Rechnung {bill_no}"
    # Eine Gutschrift geht nicht mit "anbei erhalten Sie die Rechnung" hinaus.
    _smtp_protokoll.clear()
    _mailer.senden(_mcfg, an="kunde@firma.example", bill_no=1400095, issuedate="2026-10-29",
                   xml=b"<x/>", xml_name="x.xml", gutschrift=True,
                   bezug=" zur Rechnung 1400094 vom 2026-10-29")
    _gs = [e[1] for e in _smtp_protokoll if e[0] == "nachricht"]
    _gs_text = _gs[0].get_body(("plain",)).get_content() if _gs else ""
    pruefe(bool(_gs) and _gs[0]["Subject"].startswith("Gutschrift 1400095")
           and "Gutschrift 1400095 vom 29.10.2026 zur Rechnung 1400094 vom 29.10.2026" in _gs_text
           and "Rechnung 1400095" not in _gs_text,
           f"eine Gutschrift geht mit eigener Vorlage hinaus, mit Bezug ({_gs[0]['Subject'] if _gs else '-'})")
    pruefe(bool(_gs) and "vom 29.10.2026" in _gs[0]["Subject"] and "2026-10-29" not in _gs[0]["Subject"]
           and "2026-10-29" not in _gs_text,
           f"Datum in Betreff und Text der Mail deutsch, nicht ISO ({_gs[0]['Subject'] if _gs else '-'})")
    pruefe(_mailer.datum_deutsch("2026-11-09") == "09.11.2026" and _mailer.datum_deutsch("ZA-2026-0001") == "ZA-2026-0001"
           and _mailer.datum_deutsch(1400095) == 1400095,
           "nur echte Datumsangaben werden umgestellt, Nummern bleiben")
    # --- 1.6.0: Microsoft 365 mit OAuth ------------------------------------
    # Erst der bisherige Weg: Ohne Eintrag und mit "passwort" meldet sich die
    # Anwendung genau wie vorher an, und es geht keine Anfrage an Microsoft.
    from app import m365 as _m365
    import urllib.error as _uerr
    _tok_anfragen = []
    _echt_abrufen = _m365._abrufen

    def _tok_ok(url, daten, sekunden):
        _tok_anfragen.append((url, daten.decode()))
        return {"access_token": f"TOKEN{len(_tok_anfragen)}", "expires_in": 3599, "token_type": "Bearer"}
    _m365._abrufen = _tok_ok
    _m365.vergessen()
    for _wert in (None, "passwort", "PASSWORT"):
        _mc = json.loads(json.dumps(_mcfg))
        if _wert is None:
            _mc["mail"].pop("anmeldung", None)
        else:
            _mc["mail"]["anmeldung"] = _wert
        _smtp_protokoll.clear()
        _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe([e[0] for e in _smtp_protokoll if e[0] in ("login", "auth")] == ["login"]
               and not _tok_anfragen,
               f"OAuth: Anmeldung {_wert!r} meldet sich wie bisher mit Passwort an, ohne Microsoft")
    _mc = json.loads(json.dumps(_mcfg))
    _mc["mail"].update(anmeldung="oauth_m365", smtp_host="smtp.office365.com",
                       benutzer="rechnung@haus.example", passwort="altes-passwort",
                       oauth_mandant="hotel.onmicrosoft.com",
                       oauth_client_id="11111111-2222-3333-4444-555555555555",
                       oauth_geheimnis="GEHEIM~wert")
    _smtp_protokoll.clear()
    _erg = _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
    _au = [e for e in _smtp_protokoll if e[0] == "auth"]
    pruefe(len(_tok_anfragen) == 1
           and _tok_anfragen[0][0] == "https://login.microsoftonline.com/hotel.onmicrosoft.com/oauth2/v2.0/token"
           and "grant_type=client_credentials" in _tok_anfragen[0][1]
           and "scope=https%3A%2F%2Foutlook.office365.com%2F.default" in _tok_anfragen[0][1]
           and "client_id=11111111-2222-3333-4444-555555555555" in _tok_anfragen[0][1],
           "OAuth: Token per Client Credentials fuer outlook.office365.com beim Mandanten")
    pruefe(len(_au) == 1 and _au[0][1] == "XOAUTH2"
           and _au[0][2] == "user=rechnung@haus.example\x01auth=Bearer TOKEN1\x01\x01"
           and _au[0][3] == "" and not any(e[0] == "login" for e in _smtp_protokoll),
           "OAuth: XOAUTH2 mit Postfach und Token, kein Passwort-Login, leere Antwort auf 334")
    pruefe(any(e[0] == "senden" for e in _smtp_protokoll) and str(_erg).startswith("<"),
           "OAuth: danach wird ganz normal gesendet")
    _smtp_protokoll.clear()
    _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
    pruefe(len(_tok_anfragen) == 1, "OAuth: das Token wird gemerkt, nicht bei jeder Mail neu geholt")
    _jetzt_spaeter = __import__("time").time() + 3599
    _m365.token(_mc["mail"], jetzt=lambda: _jetzt_spaeter)
    pruefe(len(_tok_anfragen) == 2, "OAuth: kurz vor Ablauf wird ein neues geholt")
    # Fehler beim Token: keine Verbindung zum Mailserver, klare Meldung.
    _m365.vergessen()

    def _tok_401(url, daten, sekunden):
        import io as _io
        raise _uerr.HTTPError(url, 401, "Unauthorized", {}, _io.BytesIO(
            b'{"error":"invalid_client","error_description":"AADSTS7000215: Invalid client secret provided.\r\nTrace ID: x"}'))
    _m365._abrufen = _tok_401
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "OAuth: falsches Geheimnis scheitert")
    except _mailer.MailFehler as e:
        pruefe("AADSTS7000215" in str(e) and "Wert" in str(e) and "Trace" not in str(e)
               and not _smtp_protokoll,
               f"OAuth: falsches Geheimnis — Ursache genannt, keine SMTP-Verbindung ({str(e)[:70]})")

    def _tok_netz(url, daten, sekunden):
        raise _uerr.URLError("timed out")
    _m365._abrufen = _tok_netz
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "OAuth: Microsoft nicht erreichbar scheitert")
    except _mailer.MailFehler as e:
        pruefe("nicht erreichbar" in str(e) and "443" in str(e) and not _smtp_protokoll,
               "OAuth: Microsoft nicht erreichbar — Hinweis auf HTTPS, keine SMTP-Verbindung")

    def _tok_leer(url, daten, sekunden):
        return {"token_type": "Bearer"}
    _m365._abrufen = _tok_leer
    try:
        _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "OAuth: Antwort ohne Token scheitert")
    except _mailer.MailFehler as e:
        pruefe("kein Token" in str(e), "OAuth: eine Antwort ohne Token ist ein Fehler, kein leeres Token")
    # Der Mailserver lehnt die Anmeldung ab: Hinweis auf die Postfachrechte,
    # gemerktes Token verworfen.
    _m365._abrufen = _tok_ok
    _FalscherServer.fehler_auth = _smtplib.SMTPAuthenticationError(
        535, b"5.7.3 Authentication unsuccessful")
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "OAuth: abgelehnte Anmeldung scheitert")
    except _mailer.MailFehler as e:
        pruefe("535" in str(e) and "Add-MailboxPermission" in str(e)
               and not any(x[0] == "senden" for x in _smtp_protokoll) and not _m365._cache,
               "OAuth: abgelehnte Anmeldung — nichts gesendet, Hinweis auf Postfachrechte, Token verworfen")
    _FalscherServer.fehler_auth = None
    # Unvollstaendig oder ohne Verschluesselung: gar nicht erst anfangen.
    _tok_anfragen.clear()
    for _feld, _wert, _text in (("oauth_geheimnis", "", "Geheimnis"),
                                ("oauth_client_id", "keine-guid", "keine GUID"),
                                ("oauth_mandant", "evil.example/../x?", "weder"),
                                ("benutzer", "a@b.example; c@d.example", "Postfachadresse"),
                                ("verschluesselung", "keine", "starttls"),
                                ("smtp_host", "mail.haus.example", "nicht Microsoft 365"),
                                ("smtp_host", "office365.com.evil.example", "nicht Microsoft 365")):
        _mx = json.loads(json.dumps(_mc))
        _mx["mail"][_feld] = _wert
        if _feld == "benutzer":
            _mx["mail"]["absender"] = "rechnung@haus.example"
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"OAuth: {_feld}={_wert!r} wird abgelehnt")
        except _mailer.MailFehler as e:
            pruefe(_text in str(e) and not _smtp_protokoll and not _tok_anfragen,
                   f"OAuth: {_feld}={_wert!r} — abgelehnt, bevor irgendetwas hinausgeht")
    _mx = json.loads(json.dumps(_mc))
    _mx["mail"]["anmeldung"] = "oauth"
    try:
        _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "eine unbekannte Anmeldung wird abgelehnt")
    except _mailer.MailFehler as e:
        pruefe("Unbekannte Anmeldung" in str(e), "eine unbekannte Anmeldung wird abgelehnt, nicht geraten")
    _ft = _m365._fehler_text(b'{"error_description":"AADSTS900023: Specified tenant identifier is invalid. Trace ID: t1 Correlation ID: c1"}')
    pruefe("ungültig" in _ft and "gibt es nicht" not in _ft and "Trace" not in _ft,
           "OAuth: Fehlercode exakt zugeordnet (AADSTS900023 ist nicht AADSTS90002), ohne Trace-ID")
    pruefe(_m365._fehler_text(b"<html>Proxy Error 502</html>") == "<html>Proxy Error 502</html>",
           "OAuth: eine Antwort ohne JSON (Proxy) wird gezeigt, nicht verschluckt")
    pruefe(_m365.einstellungen_pruefen(dict(_mc["mail"], oauth_mandant="12345678-aaaa-bbbb-cccc-1234567890ab")) == [],
           "OAuth: eine Verzeichnis-ID (GUID) als Mandant geht ebenso")
    # Mit dem ECHTEN smtplib: Die Antwortfunktion muss zu dessen Ablauf
    # passen (erste Antwort ohne Argument, auf 334 eine leere Zeile).
    import base64 as _b64
    _s = _echt_smtp()
    _dialog = []

    def _docmd_fehler(cmd, args=""):
        _dialog.append((cmd, args))
        return (334, _b64.b64encode(b'{"status":"401"}')) if cmd == "AUTH" else (535, b"5.7.3 Authentication unsuccessful")
    _s.docmd = _docmd_fehler
    try:
        _s.auth("XOAUTH2", _m365.xoauth2("rechnung@haus.example", "TOK"), initial_response_ok=True)
        pruefe(False, "echtes smtplib: abgelehnte XOAUTH2-Anmeldung wirft")
    except _smtplib.SMTPAuthenticationError as e:
        pruefe(e.smtp_code == 535
               and _dialog[0] == ("AUTH", "XOAUTH2 " + _b64.b64encode(
                   b"user=rechnung@haus.example\x01auth=Bearer TOK\x01\x01").decode())
               and _dialog[1][0] == "",
               "echtes smtplib: XOAUTH2 mit erster Antwort, auf 334 eine leere Zeile, dann 535")
    _s2 = _echt_smtp()
    _s2.docmd = lambda cmd, args="": (235, b"2.7.0 Authentication successful")
    pruefe(_s2.auth("XOAUTH2", _m365.xoauth2("rechnung@haus.example", "TOK"),
                    initial_response_ok=True)[0] == 235,
           "echtes smtplib: angenommene XOAUTH2-Anmeldung")
    # --- 1.6.1: Befunde aus dem Code-Review ---
    # Geheimnis mit Leerzeichen/Zeilenumbruch am Rand: ohne sie an Microsoft.
    _m365._abrufen = _tok_ok
    _m365.vergessen()
    _tok_anfragen.clear()
    _m365.token(dict(_mc["mail"], oauth_geheimnis="  GEHEIM~wert\r\n"))
    pruefe(len(_tok_anfragen) == 1 and "client_secret=GEHEIM~wert&" in _tok_anfragen[0][1],
           "OAuth: Geheimnis mit Leerzeichen am Rand geht ohne sie an Microsoft")
    # Unerwartete Fehler beim Token: immer MailFehler, nie eine Verbindung.
    import http.client as _hc

    def _tok_abbruch(url, daten, sekunden):
        raise _hc.IncompleteRead(b"{")

    def _tok_liste(url, daten, sekunden):
        return []

    def _tok_kaputt(url, daten, sekunden):
        raise RuntimeError("unerwartet")
    for _f, _name, _text in ((_tok_abbruch, "abgebrochene Antwort", "unvollständig"),
                             (_tok_liste, "JSON-Liste statt Objekt", "nicht lesbar"),
                             (_tok_kaputt, "unerwarteter Fehler", "Token nicht zu bekommen")):
        _m365._abrufen = _f
        _m365.vergessen()
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"OAuth: {_name} scheitert")
        except _mailer.MailFehler as e:
            pruefe(_text in str(e) and not _smtp_protokoll,
                   f"OAuth: {_name} — MailFehler, keine SMTP-Verbindung ({str(e)[:60]})")
        except Exception as e:
            pruefe(False, f"OAuth: {_name} — {type(e).__name__} statt MailFehler")
    _m365._abrufen = _tok_ok
    # SSL auf 465 bietet Microsoft 365 nicht: fuer OAuth nur starttls.
    pruefe(any("starttls" in f for f in _m365.einstellungen_pruefen(dict(_mc["mail"], verschluesselung="ssl")))
           and _m365.einstellungen_pruefen(dict(_mc["mail"], verschluesselung=" STARTTLS ")) == [],
           "OAuth: Verschluesselung ssl wird abgelehnt, starttls genommen")
    # Ein Mailserver, der nicht Microsoft 365 ist: Hinweis auf den Server,
    # nicht auf die Postfachrechte.
    pruefe(_m365.ist_m365_host("smtp.office365.com") and _m365.ist_m365_host("SMTP.Office365.com.")
           and not _m365.ist_m365_host("mail.haus.example") and not _m365.ist_m365_host("office365.com.evil.example")
           and not _m365.ist_m365_host("smtp.partner.outlook.cn") and not _m365.ist_m365_host(""),
           "OAuth: Microsoft-365-Server werden erkannt")
    for _host, _fehler, _erwartet, _nicht in (
            ("smtp.office365.com", _smtplib.SMTPAuthenticationError(504, b"5.7.4 Unrecognized authentication type"),
             "Set-TransportConfig", "gehört unter Konfiguration"),
            ("smtp.office365.com", _smtplib.SMTPAuthenticationError(535, b"5.7.3 Authentication unsuccessful"),
             "Add-MailboxPermission", "gehört unter Konfiguration")):
        _FalscherServer.fehler_auth = _fehler
        _mx = json.loads(json.dumps(_mc))
        _mx["mail"]["smtp_host"] = _host
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"OAuth: Ablehnung durch {_host} scheitert")
        except _mailer.MailFehler as e:
            pruefe(_erwartet in str(e) and _nicht not in str(e)
                   and not any(x[0] == "senden" for x in _smtp_protokoll),
                   f"OAuth: Ablehnung {_fehler.smtp_code} von {_host} — passender Hinweis")
        finally:
            _FalscherServer.fehler_auth = None
    # 503 wirft smtplib nicht — trotzdem nicht angemeldet, also nicht senden.
    _echt_auth = _FalscherServer.auth

    def _auth_503(self, mechanismus, antwort, initial_response_ok=True):
        _smtp_protokoll.append(("auth", mechanismus))
        return (503, b"5.5.1 Bad sequence of commands")
    _FalscherServer.auth = _auth_503
    _smtp_protokoll.clear()
    _m365.token(_mc["mail"])
    try:
        _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "OAuth: 503 auf AUTH scheitert")
    except _mailer.MailFehler as e:
        pruefe("503" in str(e) and not any(x[0] == "senden" for x in _smtp_protokoll) and not _m365._cache,
               "OAuth: 503 auf AUTH gilt nicht als angemeldet — nichts gesendet, Token verworfen")
    finally:
        _FalscherServer.auth = _echt_auth
    # Von Hand " starttls " eingetragen: Es wird verschluesselt, das Token
    # geht nie im Klartext.
    _mx = json.loads(json.dumps(_mc))
    _mx["mail"]["verschluesselung"] = " starttls "
    _smtp_protokoll.clear()
    _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
    _arten = [x[0] for x in _smtp_protokoll if x[0] in ("starttls", "auth")]
    pruefe(_arten == ["starttls", "auth"],
           "OAuth: ' starttls ' mit Leerzeichen — erst STARTTLS, dann das Token")
    for _v in ("keine", "ssl"):
        _mx["mail"]["verschluesselung"] = _v
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"OAuth mit {_v} wird abgelehnt")
        except _mailer.MailFehler:
            pruefe(not _smtp_protokoll, f"OAuth mit Verschluesselung {_v}: abgelehnt, keine Verbindung")
    # Unsinnige Laufzeit im Token: das Token gilt trotzdem.
    _m365.vergessen()
    _m365._abrufen = lambda url, daten, sekunden: {"access_token": "T-INF", "expires_in": float("inf")}
    pruefe(_m365.token(_mc["mail"]) == "T-INF", "OAuth: expires_in unendlich — Token trotzdem brauchbar")
    _m365.vergessen()
    _m365._abrufen = lambda url, daten, sekunden: {"access_token": "T-NEG", "expires_in": -5}
    _m365.token(_mc["mail"])
    pruefe(not any(v[0] == "T-NEG" and v[1] > __import__("time").time() for v in _m365._cache.values()),
           "OAuth: negative Laufzeit — kein abgelaufenes Token gemerkt")
    _m365.vergessen()
    _m365._abrufen = _tok_ok
    # Dritte Runde: Abbruch waehrend der Anmeldung, unbrauchbares Token,
    # Port keine Zahl, Passwort mit Umlaut — immer MailFehler.
    _m365.token(_mc["mail"])

    def _auth_weg(self, mechanismus, antwort, initial_response_ok=True):
        _smtp_protokoll.append(("auth", mechanismus))
        self.mitten_in_auth = True
        raise _smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
    _FalscherServer.auth = _auth_weg
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "OAuth: Verbindungsabbruch bei der Anmeldung scheitert")
    except _mailer.MailFehler as e:
        pruefe("abgebrochen" in str(e) and not _m365._cache
               and not any(x[0] == "senden" for x in _smtp_protokoll),
               "OAuth: Verbindungsabbruch bei der Anmeldung — MailFehler, Token verworfen")
    finally:
        _FalscherServer.auth = _echt_auth
    for _tokwert in ("ä-token", "zwei teile", 12345, "abc\x01user=x", "abc\n"):
        _m365.vergessen()
        _m365._abrufen = lambda url, daten, sekunden, _t=_tokwert: {"access_token": _t, "expires_in": 3599}
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mc, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"OAuth: Token {_tokwert!r} wird abgelehnt")
        except _mailer.MailFehler as e:
            pruefe("brauchbares Token" in str(e) and not _smtp_protokoll and not _m365._cache,
                   f"OAuth: unbrauchbares Token {_tokwert!r} — abgelehnt vor der Verbindung")
    _m365._abrufen = _tok_ok
    _m365.vergessen()
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"]["smtp_port"] = ""
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "Port ohne Zahl scheitert")
    except _mailer.MailFehler as e:
        pruefe("Port" in str(e) and not _smtp_protokoll, "Port ohne Zahl — MailFehler, keine Verbindung")
    _echt_login = _FalscherServer.login

    def _login_ascii(self, benutzer, passwort):
        self.mitten_in_auth = True   # CRAM-MD5: Herausforderung schon da
        (benutzer + "\0" + passwort).encode("ascii")
        _smtp_protokoll.append(("login", benutzer))
    _FalscherServer.login = _login_ascii
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"]["passwort"] = "Grüße§"
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "Passwort mit Umlaut scheitert")
    except _mailer.MailFehler as e:
        pruefe("Umlaute" in str(e) and not any(x[0] == "senden" for x in _smtp_protokoll),
               "Passwort mit Umlaut — MailFehler mit Hinweis, nichts gesendet")
    finally:
        _FalscherServer.login = _echt_login
    _smtp_protokoll.clear()
    _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1, issuedate="",
                   xml=b"<x/>", xml_name="x.xml")
    pruefe([x[0] for x in _smtp_protokoll if x[0] in ("starttls", "login", "senden")] == ["starttls", "login", "senden"],
           "Passwort-Versand wie bisher: STARTTLS, Anmeldung, Senden")
    # Passwort-Versand mit von Hand eingetragenem " starttls " ohne Benutzer
    # (interner Relay): genau wie in 1.6.0, ohne STARTTLS.
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"].update(verschluesselung=" starttls ", benutzer="")
    _smtp_protokoll.clear()
    _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
    pruefe([x[0] for x in _smtp_protokoll if x[0] in ("starttls", "login", "senden")] == ["senden"],
           "Passwort-Versand mit ' starttls ' ohne Benutzer: unveraendert wie 1.6.0")
    # Rechnername mit Umlaut: EHLO scheitert — MailFehler.
    _FalscherServer.ehlo_fehler = UnicodeEncodeError("ascii", "ehlo Büro-PC", 6, 7, "ordinal not in range")
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1, issuedate="",
                       xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "Rechnername mit Umlaut scheitert")
    except _mailer.MailFehler as e:
        pruefe("Rechnername" in str(e) and "mail.example" in str(e),
               "Rechnername mit Umlaut — MailFehler mit Hinweis auf Rechner- und Servername")
    finally:
        _FalscherServer.ehlo_fehler = None
    # Betreff mit Zeilenumbruch: bereinigt, nicht abgestuerzt.
    _smtp_protokoll.clear()
    _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1, issuedate="",
                   xml=b"<x/>", xml_name="x.xml", vorlage=("Rechnung {gast}", "Text"),
                   werte_dazu={"gast": "Müller\nGmbH"})
    _nachr = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
    pruefe(_nachr and _nachr[0]["Subject"] == "Rechnung Müller GmbH",
           "Betreff mit Zeilenumbruch wird zu einem Leerzeichen")
    for _umbruch in ("\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\u2029", "\r\n"):
        _smtp_protokoll.clear()
        try:
            _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1, issuedate="",
                           xml=b"<x/>", xml_name="x.xml", vorlage=("Rechnung {gast}", "Text"),
                           werte_dazu={"gast": f"Müller{_umbruch}GmbH"})
            _nachr = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
            _ok = bool(_nachr) and _nachr[0]["Subject"] == "Rechnung Müller GmbH"
        except Exception as e:
            _ok = False
        pruefe(_ok, f"Betreff mit Umbruch {_umbruch!r} wird zu einem Leerzeichen")
    _smtp_protokoll.clear()
    _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1, issuedate="",
                   xml=b"<x/>", xml_name="x.xml", vorlage=("  Rechnung  {gast} ", "Text"), werte_dazu={"gast": "X"})
    _nachr = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
    pruefe(_nachr and str(_nachr[0]["Subject"]) == "  Rechnung  X ",
           "Betreff ohne Umbruch bleibt Zeichen fuer Zeichen wie bisher")
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"]["absender_name"] = "Hotel\nX"
    try:
        _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        _ok = True
    except _mailer.MailFehler:
        _ok = True
    except Exception:
        _ok = False
    pruefe(_ok, "Absendername mit Zeilenumbruch: gesendet oder MailFehler, nie ein anderer Fehler")
    # Angenommen, erst QUIT scheitert: gilt als gesendet, kein zweiter Versand.
    _FalscherServer.quit_fehler = _smtplib.SMTPResponseException(421, b"4.4.2 closing")
    _smtp_protokoll.clear()
    try:
        _erg_q = _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                                issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(str(_erg_q).startswith("<") and any(x[0] == "senden" for x in _smtp_protokoll),
               "nach dem Einliefern gestoertes QUIT: gilt als gesendet, nicht als Fehler")
    except _mailer.MailFehler as e:
        pruefe(False, f"nach dem Einliefern gestoertes QUIT: faelschlich Fehler ({e})")
    finally:
        _FalscherServer.quit_fehler = None
    # Vor dem Einliefern bleibt ein Fehler ein Fehler.
    _FalscherServer.ablehnen = {"kunde@firma.example"}
    _alle_weg = _FalscherServer.send_message

    def _send_alle_abgelehnt(self, nachricht, from_addr=None, to_addrs=None):
        raise _smtplib.SMTPRecipientsRefused({a: (550, b"nein") for a in to_addrs})
    _FalscherServer.send_message = _send_alle_abgelehnt
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                       issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "alle Empfaenger abgelehnt scheitert")
    except _mailer.MailFehler:
        pruefe(True, "alle Empfaenger abgelehnt: weiterhin Versandfehler")
    finally:
        _FalscherServer.send_message = _alle_weg
        _FalscherServer.ablehnen = set()
    # Abgelehnte Passwort-Anmeldung: genau wie 1.6.0 ("SMTP-Fehler: 535 ...",
    # mit QUIT) — nicht in den neuen Zweig "abgebrochen" fallen.

    def _login_535(self, benutzer, passwort):
        raise _smtplib.SMTPAuthenticationError(535, b"5.7.139 Authentication unsuccessful")
    _FalscherServer.login = _login_535
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                       issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "falsches Passwort scheitert")
    except _mailer.MailFehler as e:
        pruefe(str(e).startswith("SMTP-Fehler: (535") and "abgebrochen" not in str(e),
               "Passwort-Versand: abgelehnte Anmeldung meldet wie 1.6.0 'SMTP-Fehler: (535 ...)'")
    finally:
        _FalscherServer.login = _echt_login
    # Server mit Leerzeichen beim Passwort-Versand: unveraendert an smtplib.
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"]["smtp_host"] = " mail.example "
    _smtp_protokoll.clear()
    _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
    pruefe(any(x[0] == "verbinden" and x[1] == " mail.example " for x in _smtp_protokoll),
           "Passwort-Versand: Servername geht unveraendert wie in 1.6.0 an smtplib")
    # Kaputte Herausforderung bei der Passwort-Anmeldung (kein Base64).
    import binascii as _binascii

    def _login_b64(self, benutzer, passwort):
        self.mitten_in_auth = True
        raise _binascii.Error("Incorrect padding")
    _FalscherServer.login = _login_b64
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                       issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "kaputte Herausforderung scheitert")
    except _mailer.MailFehler as e:
        pruefe("abgebrochen" in str(e), "kaputte Herausforderung bei der Anmeldung — MailFehler")
    finally:
        _FalscherServer.login = _echt_login
    # PDF-Ordner nicht lesbar: schon exists() wirft.

    class _PdfGesperrt:
        name = "4711.pdf"

        def exists(self):
            raise PermissionError(13, "Zugriff verweigert")
    _smtp_protokoll.clear()
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1, issuedate="",
                       xml=b"<x/>", xml_name="x.xml", pdf=_PdfGesperrt())
        pruefe(False, "gesperrter PDF-Ordner scheitert")
    except _mailer.MailFehler as e:
        pruefe("PDF" in str(e) and not _smtp_protokoll, "gesperrter PDF-Ordner — MailFehler, keine Verbindung")
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"]["smtp_host"] = " "
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "fehlender SMTP-Server scheitert")
    except _mailer.MailFehler as e:
        pruefe("kein SMTP-Server" in str(e) and not _smtp_protokoll, "fehlender SMTP-Server — klare Meldung")
    for _tlsfehler, _wort in ((_ssl.SSLCertVerificationError(1, "certificate verify failed"), "Zertifikat"),
                              (_ssl.SSLError(1, "unsupported protocol"), "TLS-Version")):
        _FalscherServer.ehlo_fehler = _tlsfehler
        try:
            _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                           issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"TLS-Fehler {_wort} scheitert")
        except _mailer.MailFehler as e:
            pruefe(_wort in str(e), f"TLS-Fehler: Meldung nennt {_wort}")
        finally:
            _FalscherServer.ehlo_fehler = None
    for _vwert in (True, 1):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["verschluesselung"] = _vwert
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"Verschluesselung {_vwert!r} scheitert")
        except _mailer.MailFehler as e:
            pruefe("kein gültiger Wert" in str(e) and not _smtp_protokoll,
                   f"Verschluesselung {_vwert!r} (kein Text) — MailFehler, keine Verbindung")
    # Was die Konfigurationsseite rot meldet, scheitert hier wirklich.
    for _feld, _wert in (("absender", None), ("absender", "rechnung@hotel-müller.example"),
                         ("absender", "rech\x0bnung@haus.example"), ("absender_name", "Hotel\x00"),
                         ("absender_name", "Hötel am See\x0b"), ("absender_name", "Hötel Am\x00See"),
                         ("absender_name", "Hotel \udcff"),
                         ("absender_name", True), ("absender_name", "Hotel\nAm See")):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"][_feld] = _wert
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"{_feld}={_wert!r} scheitert")
        except _mailer.MailFehler:
            pruefe(not _smtp_protokoll,
                   f"{_feld}={_wert!r} in der Konfiguration — MailFehler vor der Verbindung")
    try:
        _mailer.absender_kopf({"absender": "rechnung@haus.example", "absender_name": "Hotel \udcff"})
        pruefe(False, "Absendername mit ungueltigem Zeichen scheitert")
    except _mailer.MailFehler as e:
        pruefe("ungültige Zeichen" in str(e), "Absendername mit ungueltigem Zeichen — eigene Meldung")
    # Wie smtplib.send_message schreibt: BytesGenerator, CRLF, bei Adressen
    # ausser ASCII mit utf8=True.
    import io as _io_k
    from email.generator import BytesGenerator as _BG

    import copy as _copy_k

    def _kopf_sauber(nachricht, utf8):
        nachricht = _copy_k.copy(nachricht)
        del nachricht["Bcc"]   # wie smtplib: Bcc geht nicht mit hinaus
        _b = _io_k.BytesIO()
        _BG(_b, policy=nachricht.policy.clone(utf8=True) if utf8 else None).flatten(nachricht, linesep="\r\n")
        _k = _b.getvalue().split(b"\r\n\r\n", 1)[0].replace(b"\r\n ", b" ").replace(b"\r\n\t", b"\t")
        # Zeilen trennt CRLF; innerhalb einer Kopfzeile kein Steuerzeichen.
        return not any((c < 32 and c != 9) or c == 127 for _z in _k.split(b"\r\n") for c in _z)
    # Blindkopie mit Steuerzeichen: eigene Meldung, vor der Verbindung.
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"]["bcc"] = "haus\x01@hotel.example"
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "Blindkopie mit Steuerzeichen scheitert")
    except _mailer.MailFehler as e:
        pruefe("enthält ein Steuerzeichen" in str(e) and not _smtp_protokoll,
               "Blindkopie mit Steuerzeichen — eigene Meldung, keine Verbindung")
    # Empfaenger mit Umlaut-Domain (SMTPUTF8): Name mit Steuerzeichen, der
    # kodiert harmlos waere, stuende hier roh — abgelehnt; ein sauberer geht.
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"]["absender_name"] = "Hötel\x01"
    _mx["mail"]["erlaubte_empfaenger"] = []
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mx, an="kunde@müller.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "SMTPUTF8: Name mit Steuerzeichen scheitert")
    except _mailer.MailFehler as e:
        pruefe("Steuerzeichen" in str(e) and not _smtp_protokoll,
               "SMTPUTF8: Absendername mit Steuerzeichen — abgelehnt, keine Verbindung")
    _mx["mail"]["absender_name"] = "Hötel am Sée"
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mx, an="kunde@müller.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        _gesendet = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
        pruefe(_gesendet and _kopf_sauber(_gesendet[0], True),
               "SMTPUTF8: sauberer Absendername geht hinaus, Kopf ohne rohe Steuerzeichen")
    except _mailer.MailFehler as e:
        pruefe(False, f"SMTPUTF8: sauberer Absendername faelschlich abgelehnt ({e})")
    # Betreff mit anderen Steuerzeichen: wie Zeilenumbrueche, ein Leerzeichen.
    for _gast in ("Müller\x01GmbH", "Müller\x01\x01GmbH", "\x01Müller GmbH"):
        _smtp_protokoll.clear()
        try:
            _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1, issuedate="",
                           xml=b"<x/>", xml_name="x.xml", vorlage=("Rechnung {gast}", "Text"),
                           werte_dazu={"gast": _gast})
            _nachr = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
            pruefe(_nachr and _nachr[0]["Subject"] == "Rechnung Müller GmbH" and _kopf_sauber(_nachr[0], False),
                   f"Betreff mit {_gast!r} — ein Leerzeichen, Kopf sauber")
        except _mailer.MailFehler as e:
            pruefe(False, f"Betreff mit {_gast!r} — faelschlich abgelehnt ({e})")
    # Kodierte Textstuecke, die erst die Mailbibliothek zu Steuerzeichen macht:
    # die Pruefung der dekodierten Werte haelt sie auf (bei Adressen schon die
    # Pruefung auf kodierte Textstuecke, siehe unten).
    for _vorlage, _werte, _an in ((("Rechnung {gast}", "Text"), {"gast": "=?utf-8?q?A=01B?="}, "kunde@firma.example"),
                                  (("Rechnung {gast}", "Text"), {"gast": "=?utf-8?b?QQFC?="}, "kunde@firma.example"),
                                  (("Rechnung", "Text"), {}, "=?utf-8?q?a=01b?=@firma.example"),
                                  (("Rechnung {gast}", "Text"), {"gast": "=?utf-8?q?A=0D=0AReply-To:_x@evil.example?="},
                                   "kunde@firma.example"),
                                  (("Rechnung {gast}", "Text"), {"gast": "=?utf-8?q?A=0D=0AX1:_a=0D=0AX2:_b=0D=0AX3:_c"
                                                                          "=0D=0AX4:_d=0D=0A=0D=0Ahi?="},
                                   "kunde@firma.example"),
                                  # Mit den Namen der echten Folgekoepfe (Runde 22):
                                  (("Rechnung {gast}", "Text"), {"gast": "=?utf-8?q?A=0D=0ADate:_x=0D=0AMessage-ID:_<x@evil>"
                                                                          "=0D=0AMIME-Version:_1.0=0D=0AContent-Type:_text/html"
                                                                          "=0D=0A=0D=0A<b>pay_elsewhere</b>?="},
                                   "kunde@firma.example")):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["erlaubte_empfaenger"] = []
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an=_an, bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml",
                           vorlage=_vorlage, werte_dazu=_werte)
            _nachr = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
            pruefe(_nachr and _kopf_sauber(_nachr[0], False),
                   f"kodiertes Steuerzeichen {(_werte or _an)!r} — gesendet nur mit sauberem Kopf")
        except _mailer.MailFehler as e:
            pruefe(("nach dem Dekodieren" in str(e) or "kodiertes Textstück" in str(e)) and not _smtp_protokoll,
                   f"kodiertes Steuerzeichen {(_werte or _an)!r} — vor der Verbindung abgelehnt")
    # Kodiertes Textstueck in der Domain einer Adresse (Runde 23): str() des
    # Kopfs verschluckt den Umbruch — die Adresse wird vorher abgelehnt.
    for _an_k in ("k@=?utf-8?q?firma=0D=0ASubject=3A=20x=0D=0A=0D=0Ahi?=.example",
                  "k@=?utf-8?q?a=0D=0AX:y?=.example", "=?utf-8?q?a=0D=0Ab?=@firma.example",
                  "k@=?utf-8 ?q?a=0D=0AX:y?=.example"):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["erlaubte_empfaenger"] = []
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an=_an_k, bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"kodierte Empfaengeradresse {_an_k[:30]!r} scheitert")
        except _mailer.MailFehler as e:
            # Mit Leerraum lehnt schon die Adresspruefung ab (keine einzelne Adresse).
            pruefe(("kodiertes Textstück" in str(e) or "keine einzelne gültige" in str(e))
                   and not _smtp_protokoll,
                   f"kodierte Empfaengeradresse {_an_k[:30]!r} — abgelehnt, keine Verbindung")
    # Der Defektvermerk-Zweig direkt (die Adresspruefung oben faengt sonst alles vorher ab).
    from email.message import EmailMessage as _EM
    import email.errors as _eerr
    _dk = _EM()
    _dk["To"] = "k@=?utf-8?q?a=0D=0AX:y?=.example"
    _dk.set_content("t")
    pruefe(_mailer._dekodierter_kopf_fehler(_dk) == "To"
           and not _mailer._roh_steuerzeichen(str(_dk["To"]))
           and any(isinstance(_d, _eerr.NonPrintableDefect) for _d in _dk["To"].defects),
           "dekodierte Pruefung: Umbruch in der Adress-Domain ueber den Defektvermerk erkannt")
    # Schon der Anfang eines kodierten Textstuecks wird abgelehnt — auch ohne
    # schliessendes ?= (die Bibliothek dekodiert "?q?=XX" bis zum Kopfende).
    pruefe(all(_mailer._adresse_kodiert(_x) for _x in (
               "k@=?utf-8 ?q?a?=.example", "k@=?utf-8?q?=41bc.example",
               "=?utf-8?q?=0D=0Ax@firma.example", "a@=?utf-8?q?x.example, b@z?=.example")),
           "kodiertes Textstueck: auch offen (ohne ?=), mit Leerraum und ueber zwei Adressen erkannt")
    # IPv4-Domain in eckigen Klammern: ging schon immer, geht weiter.
    for _feld, _wert in (("an", "archiv@[10.0.0.5]"), ("bcc", "archiv@[10.0.0.5]"),
                         ("absender", "rechnung@[10.0.0.5]"), ("an", "archiv@[IPv6:::ffff:10.0.0.5]"),
                         ("bcc", "archiv@[mail.firma.example]"), ("absender", "r@[IPv6:::ffff:10.0.0.5]")):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["erlaubte_empfaenger"] = []
        if _feld != "an":
            _mx["mail"][_feld] = _wert
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an=_wert if _feld == "an" else "kunde@firma.example", bill_no=1,
                           issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(any(x[0] == "senden" for x in _smtp_protokoll), f"{_feld}={_wert!r} — wird versendet")
        except _mailer.MailFehler as e:
            pruefe(False, f"{_feld}={_wert!r} — faelschlich abgelehnt ({e})")
    # Wie 1.6.0: Klammer-Domain nur mit Punkt und ohne Trennzeichen.
    pruefe(not _mailer.adresse_gueltig("x@[kunde.example>,<gast@fremd.example]")
           and not _mailer.adresse_gueltig("a@[localhost]")
           and _mailer.adresse_gueltig("a@[IPv6:::ffff:10.0.0.5]"),
           "Klammer-Domain: mit Punkt erlaubt, Trennzeichen darin und ohne Punkt abgelehnt (wie 1.6.0)")
    # Von der Bibliothek anders gelesen (Kopf != Umschlag): abgelehnt, auf
    # jeder Python-Version. Was sie gleich liest, geht wie in 1.6.0.
    def _geschriebenes_to(nachricht, utf8):
        # Die gesendete Mail so schreiben wie smtplib, die To-Zeile (samt
        # Faltungen) herausnehmen und wie der Versand lesen.
        import io as _io_t
        import copy as _copy_t
        from email.generator import BytesGenerator as _BGt
        _n = _copy_t.copy(nachricht)
        del _n["Bcc"]
        _b = _io_t.BytesIO()
        _BGt(_b, policy=_n.policy.clone(utf8=True) if utf8 else None).flatten(_n, linesep="\r\n")
        _k = _b.getvalue().split(b"\r\n\r\n", 1)[0].decode("utf-8", "replace")
        _zeilen, _to = _k.split("\r\n"), []
        for _z in _zeilen:
            if _z.lower().startswith("to:"):
                _to = [_z]
            elif _to and _z[:1] in (" ", "\t"):
                _to.append(_z)
            elif _to:
                break
        # Unabhaengig vom Versand gelesen: der reine Text der Zeile, nur ein
        # in Anfuehrungszeichen gesetzter lokaler Teil wird entpackt.
        _t = " ".join(z.strip() for z in _to)[3:].strip()
        if _t.startswith('"') and '"@' in _t:
            _l, _d = _t[1:].rsplit('"@', 1)
            _t = _l.replace("\\\\", "\0").replace("\\", "").replace("\0", "\\") + "@" + _d
        return _t
    # Massstab: Kopf == Umschlag. Was so geschrieben wuerde, geht (wie 1.6.0);
    # sonst MailFehler vor der Verbindung. Und adresse_verwendbar sagt dasselbe.
    # Feste Erwartungen fuer bekannte Faelle (True = geht, False = abgelehnt,
    # None = je nach Python-Version, dann nur Einigkeit).
    _fest = {"a@[b.example": False, "fremd:kunde@firma.example": False, "a:@b.example": False,
             "a..b@x.example": True, "A@B.EXAMPLE": True, "kunde@firma.example.": True,
             "a@[10.0.0.5]": True, "a@[1.2]x.example": None, "a[1]@b.example": None}
    for _an_g in _fest:
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["erlaubte_empfaenger"] = []
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an=_an_g, bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            _umschlag = [x[1] for x in _smtp_protokoll if x[0] == "umschlag"]
            _nachr = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
            pruefe(_fest[_an_g] is not False and _umschlag and _umschlag[0][0] == f"<{_an_g}>"
                   and _geschriebenes_to(_nachr[0], not all(a.isascii() for a in
                                                         [_an_g, _mx["mail"].get("bcc") or "",
                                                          _mx["mail"]["absender"]])) == _umschlag[0][0][1:-1]
                   and _mailer.adresse_verwendbar(_an_g),
                   f"Empfaenger {_an_g!r} — RCPT TO genau diese Adresse, Kopf gleich, Auswahl einig")
        except _mailer.MailFehler as e:
            _grund = {"fremd:kunde@firma.example": "würde als", "a:@b.example": "würde als",
                      "a@[b.example": None}.get(_an_g)
            pruefe(_fest[_an_g] is not True and not _smtp_protokoll and not _mailer.adresse_verwendbar(_an_g)
                   and (_grund is None or _grund in str(e)),
                   f"Empfaenger {_an_g!r} — vor der Verbindung abgelehnt, Auswahl einig ({str(e)[:30]})")
    for _ab in ("r@[IPv6:2001:db8::1]", "r@[localhost]"):
        try:
            _mailer.absender_kopf({"absender": _ab, "absender_name": "Hotel"})
            pruefe(True, f"Absender {_ab!r} — geht wie in 1.6.0")
        except _mailer.MailFehler as e:
            pruefe(False, f"Absender {_ab!r} — faelschlich abgelehnt ({e})")
    # Versand und blindkopie_verwendbar (Konfigurationsseite) einig.
    for _bcc in ("a@[b.example", "a@b]x.example", "archiv@[10.0.0.5]", "a@=?utf-8?q?x.example",
                 "fremd:kunde@firma.example", "a:@b.example"):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"].update(bcc=_bcc, erlaubte_empfaenger=[])
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            _lehnt_ab = False
        except _mailer.MailFehler:
            _lehnt_ab = not _smtp_protokoll or None
        pruefe(_lehnt_ab is not None and _lehnt_ab == (not _mailer.blindkopie_verwendbar(_bcc)),
               f"Blindkopie {_bcc!r}: Versand und Seite einig ({'abgelehnt' if _lehnt_ab else 'gesendet'})")
    # Der Ausweg beim Setzen des Bcc-Kopfs (falls die Bibliothek dort wirft).
    _echt_em = _mailer.EmailMessage

    class _EMBcc(_echt_em):
        def __setitem__(self, k, v):
            if k == "Bcc":
                raise AttributeError("Bibliotheksfehler")
            return super().__setitem__(k, v)
    _mailer.EmailMessage = _EMBcc
    _smtp_protokoll.clear()
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                       issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "Fehler beim Bcc-Kopf scheitert")
    except _mailer.MailFehler as e:
        pruefe("nicht verwendbar" in str(e) and "Bibliotheksfehler" not in str(e) and not _smtp_protokoll,
               "Fehler der Bibliothek beim Bcc-Kopf — MailFehler ohne Interna, keine Verbindung")
    except Exception as e:
        pruefe(False, f"Fehler beim Bcc-Kopf — {type(e).__name__} statt MailFehler")
    finally:
        _mailer.EmailMessage = _echt_em
    # Zwei Blindkopien, die erst zusammen ein kodiertes Textstueck ergeben.
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"].update(bcc="a=?utf@b.example", bcc_city_ledger="c?q?@d.example", erlaubte_empfaenger=[])
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml",
                       city_ledger=True)
        pruefe(False, "zusammengesetzte Blindkopien scheitern")
    except _mailer.MailFehler as e:
        pruefe("ergeben zusammen" in str(e) and not _smtp_protokoll,
               "zwei Blindkopien, die erst zusammen ein kodiertes Textstueck ergeben — abgelehnt")
    # Eckige Klammern: auf jeder Python-Version vor der Verbindung abgelehnt
    # (Empfaenger, Blindkopie, Absender).
    for _ab_t, _erw in (("fremd:r@hotel.example", "würde als"), ("Rechnung <r@hotel.example>", "würde als")):
        try:
            _mailer.absender_kopf({"absender": _ab_t, "absender_name": "Hotel"})
            pruefe(False, f"Absender {_ab_t!r} scheitert")
        except _mailer.MailFehler as e:
            pruefe(_erw in str(e) and "reine Adresse" in str(e), f"Absender {_ab_t!r} — Meldung nennt die gelesene Adresse")
    for _bcc_t in ("fremd:archiv@firma.example",):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"].update(bcc=_bcc_t, erlaubte_empfaenger=[])
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"Blindkopie {_bcc_t!r} scheitert")
        except _mailer.MailFehler as e:
            pruefe("Blindkopie" in str(e) and "würde als" in str(e) and not _smtp_protokoll,
                   f"Blindkopie {_bcc_t!r} — eigene Meldung zur Gruppenschreibweise, nichts gesendet")
    for _ab_t, _erw in (("(x)", "keine Mailadresse"), ("<>", "keine Mailadresse"),
                        ("a@b.example, c@d.example", "keine einzelne Adresse"),
                        ("rechnung@localhost", None), ("rechnung", None), ("postmaster", None)):
        try:
            _mailer.absender_kopf({"absender": _ab_t, "absender_name": "Hotel"})
            pruefe(_erw is None, f"Absender {_ab_t!r} — {'geht wie in 1.6.0' if _erw is None else 'scheitert'}")
        except _mailer.MailFehler as e:
            pruefe(_erw is not None and _erw in str(e), f"Absender {_ab_t!r} — Meldung „{_erw}“ ({str(e)[:40]})")
    # MAIL FROM ist genau der eingetragene Absender.
    _smtp_protokoll.clear()
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1, issuedate="",
                       xml=b"<x/>", xml_name="x.xml")
        pruefe([x[1] for x in _smtp_protokoll if x[0] == "mail_from"] == [f"<{_mcfg['mail']['absender']}>"],
               "MAIL FROM ist genau der eingetragene Absender")
    except _mailer.MailFehler as e:
        pruefe(False, f"MAIL FROM: Versand faelschlich abgelehnt ({e})")
    for _feld, _wert in (("absender", "r@[hotel.example"), ("absender", "fremd:r@hotel.example")):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["erlaubte_empfaenger"] = []
        _mx["mail"][_feld] = _wert
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an=_wert if _feld == "an" else "kunde@firma.example", bill_no=1,
                           issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"{_feld}={_wert!r} scheitert")
        except _mailer.MailFehler as e:
            pruefe(not _smtp_protokoll and "all_defects" not in str(e),
                   f"{_feld}={_wert!r} — MailFehler vor der Verbindung, ohne Python-Interna")
        except Exception as e:
            pruefe(False, f"{_feld}={_wert!r} — {type(e).__name__} statt MailFehler")
    for _bcc in ("=?utf-8?q?=0D=0AX-Inj:y@firma.example", "a@=?utf-8?q?x.example"):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["bcc"] = _bcc
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"Blindkopie {_bcc!r} scheitert")
        except _mailer.MailFehler:
            pruefe(not _smtp_protokoll, f"Blindkopie {_bcc!r} — MailFehler, keine Verbindung")
        except Exception as e:
            pruefe(False, f"Blindkopie {_bcc!r} — {type(e).__name__} statt MailFehler")
    for _feld, _wert in (("absender", "r@=?utf-8 ?q?x=0D=0AX-Inj:y?=.example"),
                         ("absender", "r@=?utf-8?q?x=0D=0AX-Inj:y?=.example"),
                         ("bcc", "b@=?utf-8 ?q?x=0D=0AX-Inj:y?=.example"),
                         ("bcc", "b@=?utf-8?q?x=0D=0AX-Inj:y?=.example")):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"][_feld] = _wert
        _mx["mail"]["erlaubte_empfaenger"] = []
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"kodierte Adresse in {_feld} scheitert")
        except _mailer.MailFehler as e:
            pruefe("kodiertes Textstück" in str(e) and not _smtp_protokoll,
                   f"kodierte Adresse in {_feld} — abgelehnt mit passender Meldung")
    # Eingeschleuste Kopfzeile, wie aeltere Python-Versionen sie schreiben:
    # die Pruefung zaehlt die geschriebenen Kopfzeilen.
    _inj = _EM()
    _inj["Subject"] = "x"
    _inj.set_content("t")
    _inj._headers = [(k, ("A\r\nReply-To: x@evil.example" if k == "Subject" else v)) for k, v in _inj._headers]
    # Und die Variante mit Leerzeile, die nur das Zaehlen ueberlistete:
    _inj2 = _EM()
    _inj2["Subject"] = "x"
    _inj2["Date"] = "y"
    _inj2.set_content("t")
    _n = len(_inj2.keys())
    _inj2._headers = [(k, ("A\r\n" + "".join(f"X{i}: a\r\n" for i in range(_n - 1)) + "\r\nhi"
                           if k == "Subject" else v)) for k, v in _inj2._headers]
    try:
        _erg_inj2 = _mailer._geschriebener_kopf_fehler(_inj2, utf8=False)
    except _mailer.MailFehler as e:
        _erg_inj2 = f"MailFehler: {e}"
    pruefe(_erg_inj2 == _mailer.EINGESCHLEUST,
           "letzte Pruefung: eingeschleuste Leerzeile mit passender Zeilenzahl wird erkannt")
    try:
        _erg_inj = _mailer._geschriebener_kopf_fehler(_inj, utf8=False)
    except _mailer.MailFehler as e:
        _erg_inj = f"MailFehler: {e}"
    pruefe(_erg_inj == _mailer.EINGESCHLEUST,
           f"letzte Pruefung: eine eingeschleuste Kopfzeile wird erkannt ({_erg_inj})")
    # Rechnername mit Umlaut in der Message-ID: MailFehler, kein roher Fehler.
    _echt_msgid = _mailer.make_msgid
    _mailer.make_msgid = lambda *a, **k: "<1.2@BÜRO-PC>"
    _smtp_protokoll.clear()
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                       issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "Message-ID mit Umlaut scheitert")
    except _mailer.MailFehler as e:
        pruefe("Rechnername" in str(e) and not _smtp_protokoll, "Message-ID mit Umlaut — MailFehler, keine Verbindung")
    except Exception as e:
        pruefe(False, f"Message-ID mit Umlaut — {type(e).__name__} statt MailFehler")
    finally:
        _mailer.make_msgid = _echt_msgid
    # C1-Zeichen im Betreff (falsch dekodiert aus OPERA): Leerzeichen, auch bei SMTPUTF8.
    for _an in ("kunde@firma.example", "kunde@bücher.example"):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["erlaubte_empfaenger"] = []
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an=_an, bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml",
                           vorlage=("Rechnung {gast}", "Text"), werte_dazu={"gast": "Müller\x96GmbH"})
            _nachr = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
            pruefe(_nachr and _nachr[0]["Subject"] == "Rechnung Müller GmbH",
                   f"C1 im Betreff an {_an} — Leerzeichen, versendet")
        except _mailer.MailFehler as e:
            pruefe(False, f"C1 im Betreff an {_an} — faelschlich abgelehnt ({e})")
    # Gegenprobe: was die Seite NICHT rot meldet, geht hinaus.
    # NBSP am Rand des Absenders darf nicht SMTPUTF8 ausloesen (smtplib nimmt
    # den bereinigten Absender): ein Name, der nur ohne SMTPUTF8 geht, geht.
    _mx = json.loads(json.dumps(_mcfg))
    _mx["mail"].update(absender="rechnung@haus.example\xa0", absender_name="Hötel\u2028x")
    _smtp_protokoll.clear()
    try:
        _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(any(x[0] == "senden" for x in _smtp_protokoll), "Absender mit NBSP am Rand — kein SMTPUTF8, gesendet")
    except _mailer.MailFehler as e:
        pruefe(False, f"Absender mit NBSP am Rand — faelschlich abgelehnt ({e})")
    # Nur Leerraum (Leerzeichen, Tab, Zeilenumbruch, \x0b): wie ein leerer Absender.
    for _ab_l in ("   ", "\t", " \n", "\x0b"):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["absender"] = _ab_l
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe([x[1] for x in _smtp_protokoll if x[0] == "mail_from"] == ["<>"],
                   f"Absender nur aus Leerraum {_ab_l!r} — wie leer, MAIL FROM:<>")
        except _mailer.MailFehler as e:
            pruefe(False, f"Absender nur aus Leerraum {_ab_l!r} — faelschlich abgelehnt ({e})")
    # Leerraum am Rand des Absenders: entfernt, MAIL FROM und Kopf sauber.
    for _ab_r in ("rechnung@haus.example\n", " rechnung@haus.example", "rechnung@haus.example\xa0"):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"]["absender"] = _ab_r
        _smtp_protokoll.clear()
        try:
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe([x[1] for x in _smtp_protokoll if x[0] == "mail_from"] == ["<rechnung@haus.example>"],
                   f"Absender {_ab_r!r} — Rand entfernt, MAIL FROM sauber")
        except _mailer.MailFehler as e:
            pruefe(False, f"Absender {_ab_r!r} — faelschlich abgelehnt ({e})")
    for _feld, _wert in (("absender_name", "Hötel am Sée"), ("absender_name", ""),
                         ("absender_name", "Hotel\tAm See"), ("absender_name", "Hotel\xadname"),
                         ("absender_name", "Hötel\u2028x")):
        _mx = json.loads(json.dumps(_mcfg))
        _mx["mail"][_feld] = _wert
        _smtp_protokoll.clear()
        try:
            _mailer.absender_kopf(_mx["mail"])
            _mailer.senden(_mx, an="kunde@firma.example", bill_no=1, issuedate="", xml=b"<x/>", xml_name="x.xml")
            _gesendet = [x[1] for x in _smtp_protokoll if x[0] == "nachricht"]
            pruefe(_gesendet and _kopf_sauber(_gesendet[0], False),
                   f"{_feld}={_wert!r} — wird versendet, geschriebener Kopf ohne rohe Steuerzeichen")
        except _mailer.MailFehler as e:
            pruefe(False, f"{_feld}={_wert!r} — faelschlich abgelehnt ({e})")
    # Empfaenger mit Zeilenumbruch (Anfang, Ende): MailFehler, nichts gesendet.
    for _an in ("\nkunde@firma.example", "kunde@firma.example\n", "kunde@firma.example\r",
                "kunde@firma.example\x0b", "kunde@firma.example\x00"):
        _smtp_protokoll.clear()
        try:
            _mailer.senden(json.loads(json.dumps(_mcfg)), an=_an, bill_no=1,
                           issuedate="", xml=b"<x/>", xml_name="x.xml")
            pruefe(False, f"Empfaenger {_an!r} scheitert")
        except _mailer.MailFehler:
            pruefe(not _smtp_protokoll, f"Empfaenger {_an!r} — MailFehler, keine Verbindung")
        except Exception as e:
            pruefe(False, f"Empfaenger {_an!r} — {type(e).__name__} statt MailFehler")
    _echt_kontext = _mailer.ssl.create_default_context
    _mailer.ssl.create_default_context = lambda *a, **k: (_ for _ in ()).throw(_ssl.SSLError(1, "bad root"))
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                       issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "kaputter Zertifikatsspeicher scheitert")
    except _mailer.MailFehler as e:
        pruefe("Zertifikate des Rechners" in str(e), "kaputter Zertifikatsspeicher — MailFehler")
    finally:
        _mailer.ssl.create_default_context = _echt_kontext
    # Wie echtes smtplib: Zeitablauf wird zu SMTPServerDisconnected.
    # Passwort-Versand: Meldung wie 1.6.0.
    def _login_zeit(self, benutzer, passwort):
        raise _smtplib.SMTPServerDisconnected("Connection unexpectedly closed: timed out")
    _FalscherServer.login = _login_zeit
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                       issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "Zeitablauf bei der Anmeldung scheitert")
    except _mailer.MailFehler as e:
        pruefe(str(e).startswith("SMTP-Fehler:") and "timed out" in str(e),
               "Passwort-Versand: Zeitablauf bei der Anmeldung meldet wie 1.6.0 'SMTP-Fehler: ...'")
    finally:
        _FalscherServer.login = _echt_login
    # Kunde abgelehnt, Blindkopie angenommen: eigene Fehlerart.
    _FalscherServer.ablehnen = {"kunde@firma.example"}
    try:
        _mailer.senden(json.loads(json.dumps(_mcfg)), an="kunde@firma.example", bill_no=1,
                       issuedate="", xml=b"<x/>", xml_name="x.xml")
        pruefe(False, "Kunde abgelehnt scheitert")
    except _mailer.KundeAbgelehnt as e:
        pruefe(isinstance(e, _mailer.MailFehler), "Kunde abgelehnt, Blindkopie angekommen: KundeAbgelehnt (ein MailFehler)")
    finally:
        _FalscherServer.ablehnen = set()
    _m365._abrufen = _echt_abrufen
    _m365.vergessen()
    # Eine bestehende Konfiguration ohne die neuen Felder: ergaenzt um
    # "passwort", alle eigenen Werte bleiben, wie sie sind.
    _alt_m = {"mail": {"aktiv": True, "smtp_host": "mail.haus.example", "benutzer": "x", "passwort": "enc:abc"}}
    _erg_m, _neu_m = _config._ergaenzen(json.loads((BASE / "config" / "app.example.json").read_text(encoding="utf-8")), _alt_m)
    pruefe(_erg_m["mail"]["anmeldung"] == "passwort" and _erg_m["mail"]["smtp_host"] == "mail.haus.example"
           and _erg_m["mail"]["benutzer"] == "x" and _erg_m["mail"]["passwort"] == "enc:abc"
           and "mail.anmeldung" in _neu_m and ("mail", "oauth_geheimnis") in _config.GEHEIM,
           "Aktualisierung: bestehender Mailversand bekommt Anmeldung 'passwort', sonst unveraendert")
finally:
    _smtplib.SMTP, _smtplib.SMTP_SSL = _echt_smtp, _echt_smtp_ssl
# Befund 41: PDF-Ordner relativ zur Installation.
_pdfcfg = {"mail": {"pdf_ordner": "pdfablage", "pdf_muster": "{bill_no}.pdf"}}
(_config.CONFIG_DIR.parent / "pdfablage").mkdir(exist_ok=True)
(_config.CONFIG_DIR.parent / "pdfablage" / "4711.pdf").write_bytes(b"%PDF")
pruefe(_mailer.anhang_pdf(_pdfcfg, 4711) is not None,
       "B41: ein relativer PDF-Ordner gilt gegenueber der Installation")

# --- Anzahlung auf einem Folio mit mehreren Schlussrechnungen ----------------
# Ein Folio wie im Haus gesehen (Nummern erfunden, Betraege echt): Anzahlung 440,00,
# Hauptrechnung 470,85 in den Zeilen und 30,85 im Kopf, Nebenrechnung 80,00
# mit Karte bezahlt. OPERA rechnet die Anzahlung nur der Hauptrechnung an.
# Vorher zog die Anwendung sie von BEIDEN ab — die Nebenrechnung kam auf -360,00.
print("8c) Anzahlung nur auf der Schlussrechnung, der OPERA sie anrechnet")
_anz_fall = {}


def _db_anzahlung(sql, parameter=None):
    kopfzeile = sql.splitlines()[0]
    if "invoice_header.sql" in kopfzeile:
        return [{"issuedate": "2026-10-01", "reservierungsnummer": "4711",
                 "invoicegross": _anz_fall["kopf"], "invoicenet": _anz_fall["kopf"],
                 "prepaidamount": _anz_fall.get("gezahlt", 0)}]
    if "invoice_lines.sql" in kopfzeile:
        return [{"lineextensionamount": _anz_fall["zeilen"], "lineextensionamountnet": _anz_fall["zeilen"],
                 "invoicedquantity": 1, "itemname": "Logis", "classifiedtaxcategoryid": "Z",
                 "classifiedtaxcategorypercent": 0}]
    if "invoice_deposits.sql" in kopfzeile:
        return [{"billingreferenceid": 1400090, "billingreferenceissuedate": "2026-09-20",
                 "total_net": _anz_fall.get("anz_netto", 440.0),
                 "total_gross": _anz_fall.get("anz_brutto", 440.0),
                 "status": "DEPOSIT", "folio_no": 77}]
    if "invoice_tax_kopf.sql" in kopfzeile and (parameter or {}).get("bill_no") == 1400090:
        return list(_anz_fall.get("anz_buckets", [{"taxableamount": 440.0, "taxamount": 0.0,
                                                   "taxcategorypercent": 0}]))
    if "invoice_tax_kopf.sql" in kopfzeile:
        return list(_anz_fall.get("kopf_buckets", []))
    if "invoice_totals.sql" in kopfzeile:
        return [{"invoicenet": _anz_fall["kopf"], "invoicegross": _anz_fall["kopf"]}]
    # Seit 1.5.5 kommt BT-113 aus den Zahlungsbuchungen: dieselbe Kartenzahlung
    # wie im Kopf (CCPAY), als Buchung.
    if "invoice_payments.sql" in kopfzeile and _anz_fall.get("gezahlt"):
        return [{"datum": "2026-10-01", "code": "9005", "zahlart": "Visa", "betrag": _anz_fall["gezahlt"]}]
    return []


_echt_abf_anz = opera.db.abfrage
opera.db.abfrage = _db_anzahlung
try:
    _acfg = json.loads(json.dumps(cfg))
    _acfg["property"].update(udf_leitweg="")
    _anz_fall.update(kopf=30.85, zeilen=470.85, gezahlt=0)
    _haupt = opera.rechnung(_acfg, 1400097)
    # Seit die Anzahlungsrechnung selbst als XRechnung hinausgeht: Die
    # Anzahlung wird mit ihrer Steuer abgesetzt (Abschlag je Steuersatz),
    # nicht mehr als "bereits gezahlt" gefuehrt (§ 14 Abs. 5 UStG).
    pruefe(len(_haupt["deposits"]) == 1 and len(_haupt["anzahlung_abzuege"]) == 1
           and _haupt["header"]["prepaidamount"] == 0.0 and _haupt["header"]["payableamount"] == 30.85,
           f"die Hauptrechnung setzt die Anzahlung ab ({_haupt['header']['prepaidamount']} / "
           f"{_haupt['header']['payableamount']})")
    _hx = xml_build.bauen(_haupt).decode()
    pruefe("Abzüglich Anzahlungsrechnung 1400090 vom 2026-09-20" in _hx and "BillingReference" in _hx
           and _betrag(_hx, "PayableAmount") == 30.85 and _betrag(_hx, "AllowanceTotalAmount") == 440.0,
           "im XML: Abschlag mit Verweis, Zahlbetrag der Rest")
    # Nur die Rechenregeln: Haus und Empfaenger fehlen in diesen Testdaten absichtlich.
    _rechnerisch = lambda r: [h for h in xml_build.pruefsummen(r)
                              if not h.startswith(("BT-", "BR-DE-", "BG-17"))]
    pruefe(_rechnerisch(_haupt) == [],
           f"die Vorpruefung laesst die Hauptrechnung durch ({_rechnerisch(_haupt)})")
    _anz_fall.update(kopf=80.0, zeilen=80.0, gezahlt=80.0)
    _neben = opera.rechnung(_acfg, 1400098)
    pruefe(not _neben["deposits"] and _neben["header"]["prepaidamount"] == 80.0
           and _neben["header"]["payableamount"] == 0.0,
           f"die Nebenrechnung nicht: nur ihre Kartenzahlung ist abgezogen "
           f"({_neben['header']['prepaidamount']} / {_neben['header']['payableamount']})")
    pruefe("BillingReference" not in xml_build.bauen(_neben).decode(),
           "und sie verweist nicht auf den Anzahlungsbeleg")
    pruefe(not [h for h in xml_build.pruefsummen(_neben) if "Folio-Klammer" in h or "Anzahlung" in h],
           f"die Vorpruefung laesst die Nebenrechnung durch ({xml_build.pruefsummen(_neben)})")
    _anz_fall.update(kopf=250.0, zeilen=470.85, gezahlt=0)
    _teil = opera.rechnung(_acfg, 1400099)
    pruefe(any("teilweise angerechnet" in h for h in xml_build.pruefsummen(_teil)),
           "eine Teilanrechnung haelt den Beleg zur Pruefung an, statt zu raten")
    # Steuer der Anzahlung wird abgesetzt: Zeilen 1.190,00 (1.000 netto, 19 %),
    # Anzahlung 440,00 brutto = 369,75 netto + 70,25 Steuer. Rest 750,00.
    _anz_fall.update(kopf=750.0, zeilen=1190.0, gezahlt=0, anz_netto=369.75,
                     anz_buckets=[{"taxableamount": 369.75, "taxamount": 70.25, "taxcategorypercent": 19}])
    def _db_anz19(sql, parameter=None):
        kz = sql.splitlines()[0]
        if "invoice_lines.sql" in kz:
            return [{"lineextensionamount": 1190.0, "lineextensionamountnet": 1000.0, "invoicedquantity": 1,
                     "itemname": "Tagung", "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19}]
        if "invoice_tax.sql" in kz:
            return [{"taxcategoryid": "S", "taxcategorypercent": 19, "taxableamount": 1000.0, "taxamount": 190.0}]
        if "invoice_totals.sql" in kz:
            return [{"invoicenet": 630.25, "invoicegross": 750.0}]
        if "invoice_header.sql" in kz:
            return [{"issuedate": "2026-10-01", "reservierungsnummer": "4711", "invoicegross": 750.0,
                     "invoicenet": 630.25, "prepaidamount": 0}]
        return _db_anzahlung(sql, parameter)
    opera.db.abfrage = _db_anz19
    _r19 = opera.rechnung(_acfg, 1400100)
    _x19 = xml_build.bauen(_r19).decode()
    pruefe(_betrag(_x19, "TaxExclusiveAmount") == 630.25 and _betrag(_x19, "PayableAmount") == 750.0
           and ">119.75</cbc:TaxAmount>" in _x19,
           "die Endrechnung weist nur noch die Steuer auf den Rest aus (190,00 - 70,25 = 119,75)")
    pruefe(_rechnerisch(_r19) == [],
           f"und die Vorpruefung ist sauber ({_rechnerisch(_r19)})")
    # Der Kopf der Schlussrechnung, wie OPERA ihn fuehrt: Positionen in den
    # Buckets MIT Satz, der Abzug der Anzahlung negativ in Buckets OHNE Satz
    # (gemessen 30.10.2026; dort meist Bucket 7, den die Abfrage frueher
    # gar nicht las).
    _kopf19 = [{"bucket": 1, "taxableamount": 1000.0, "taxamount": 190.0, "taxcategorypercent": 19,
                "satz_fehlt": "N"},
               {"bucket": 7, "taxableamount": -369.75, "taxamount": -70.25, "taxcategorypercent": None,
                "satz_fehlt": "J"}]
    _anz_fall.update(kopf_buckets=_kopf19)
    _r19k = opera.rechnung(_acfg, 1400100)
    pruefe(_rechnerisch(_r19k) == [],
           f"Kopf mit Abzug ohne Satz: die Gegenprobe geht auf ({_rechnerisch(_r19k)})")
    _anz_fall.update(kopf_buckets=[_kopf19[0], dict(_kopf19[1], taxableamount=-300.0, taxamount=-57.0)])
    _r19f = opera.rechnung(_acfg, 1400100)
    pruefe(any(h.startswith("Anzahlung: abgesetzt") for h in xml_build.pruefsummen(_r19f)),
           "zieht der Kopf in OPERA etwas anderes ab als die Anzahlung, haelt der Beleg an")
    _anz_fall.update(kopf_buckets=[dict(_kopf19[0], taxableamount=1693.65, taxamount=321.79), _kopf19[1]])
    _r19w = opera.rechnung(_acfg, 1400100)
    pruefe(any(h.startswith("Steuersatz 19") for h in xml_build.pruefsummen(_r19w)),
           "fuehrt der Kopf je Satz andere Positionen (Betrag zwischen Belegen gewandert), haelt er an")
    _anz_fall.update(anz_buckets=[{"taxableamount": 369.75, "taxamount": 70.25, "taxcategorypercent": None,
                                   "satz_fehlt": "J"}], kopf_buckets=[])
    _r19s = opera.rechnung(_acfg, 1400100)
    pruefe(any("ohne Steuersatz" in h for h in xml_build.pruefsummen(_r19s)),
           "traegt der Anzahlungsbeleg einen Betrag ohne Satz, wird nicht geraten")
    _anz_fall.update(anz_buckets=[])
    _r19b = opera.rechnung(_acfg, 1400100)
    pruefe(any("Steueraufteilung der Anzahlungsrechnung" in h for h in xml_build.pruefsummen(_r19b)),
           "ohne lesbare Steueraufteilung der Anzahlung wird nicht geraten, der Beleg haelt an")
    # Eine Anzahlung unter der Rundungsgrenze darf nicht als Rundungsrest auf
    # die groesste Position wandern — sonst hoebe sich der Abzug still auf.
    # Zehn Positionen, damit die Rundungsgrenze (0,005 je Zeile) bei 0,06
    # liegt; 0,05 liegt darueber nicht, aber ueber der Anrechnungsgrenze 0,02.
    _anz_fall.update(anz_netto=0.05, anz_brutto=0.05,
                     anz_buckets=[{"taxableamount": 0.05, "taxamount": 0.0, "taxcategorypercent": 19}])
    def _db_klein(sql, parameter=None):
        kz = sql.splitlines()[0]
        if "invoice_lines.sql" in kz:
            return [{"lineextensionamount": 119.0, "lineextensionamountnet": 100.0, "invoicedquantity": 1,
                     "itemname": f"Tagung {i}", "classifiedtaxcategoryid": "S",
                     "classifiedtaxcategorypercent": 19} for i in range(10)]
        if "invoice_totals.sql" in kz:
            return [{"invoicenet": 999.95, "invoicegross": 1189.95}]
        if "invoice_header.sql" in kz:
            return [{"issuedate": "2026-10-01", "reservierungsnummer": "4711", "invoicegross": 1189.95,
                     "invoicenet": 999.95, "prepaidamount": 0}]
        return _db_anz19(sql, parameter)
    opera.db.abfrage = _db_klein
    _rk = opera.rechnung(_acfg, 1400101)
    _xk = xml_build.bauen(_rk).decode()
    pruefe(len(_rk["anzahlung_abzuege"]) == 1 and _betrag(_xk, "LineExtensionAmount") == 1000.0
           and _betrag(_xk, "TaxExclusiveAmount") == 999.95,
           f"eine Anzahlung von 0,05 bleibt ein Abzug und wird nicht weggerundet "
           f"({_betrag(_xk, 'LineExtensionAmount')} / {_betrag(_xk, 'TaxExclusiveAmount')})")

    # Voll angezahlt (0,00) und ueberzahlt (Guthaben) sind gewoehnliche
    # Schlussrechnungen — vorher als Nullbeleg bzw. negativ angehalten.
    def _db_kopf(netto, brutto):
        def _f(sql, parameter=None):
            kz = sql.splitlines()[0]
            if "invoice_totals.sql" in kz:
                return [{"invoicenet": netto, "invoicegross": brutto}]
            if "invoice_header.sql" in kz:
                return [{"issuedate": "2026-10-01", "reservierungsnummer": "4711", "invoicegross": brutto,
                         "invoicenet": netto, "prepaidamount": 0}]
            return _db_anz19(sql, parameter)
        return _f
    _pos19 = {"bucket": 1, "taxableamount": 1000.0, "taxamount": 190.0, "taxcategorypercent": 19,
              "satz_fehlt": "N"}
    opera.db.abfrage = _db_kopf(0.0, 0.0)
    _anz_fall.update(anz_netto=1000.0, anz_brutto=1190.0,
                     anz_buckets=[{"taxableamount": 1000.0, "taxamount": 190.0, "taxcategorypercent": 19}],
                     kopf_buckets=[_pos19, {"bucket": 7, "taxableamount": -1000.0, "taxamount": -190.0,
                                            "taxcategorypercent": None, "satz_fehlt": "J"}])
    _rv = opera.rechnung(_acfg, 1400102)
    _xv = xml_build.bauen(_rv).decode()
    pruefe(not [h for h in xml_build.pruefsummen(_rv) if h.startswith(("BT-113", "BR-CO-16"))],
           "voll angezahlt: kein BT-113-Befund")
    pruefe(_rechnerisch(_rv) == [] and _betrag(_xv, "PayableAmount") == 0.0
           and _betrag(_xv, "AllowanceTotalAmount") == 1000.0 and "<ubl:Invoice" in _xv,
           f"voll angezahlt: Schlussrechnung ueber 0,00 geht hinaus ({_rechnerisch(_rv)})")
    opera.db.abfrage = _db_kopf(-200.0, -238.0)
    _anz_fall.update(anz_netto=1200.0, anz_brutto=1428.0,
                     anz_buckets=[{"taxableamount": 1200.0, "taxamount": 228.0, "taxcategorypercent": 19}],
                     kopf_buckets=[_pos19, {"bucket": 7, "taxableamount": -1200.0, "taxamount": -228.0,
                                            "taxcategorypercent": None, "satz_fehlt": "J"}])
    _rue = opera.rechnung(_acfg, 1400103)
    _xue = xml_build.bauen(_rue).decode()
    pruefe(_rechnerisch(_rue) == [] and _betrag(_xue, "PayableAmount") == -238.0
           and "<ubl:Invoice" in _xue,
           f"ueberzahlt: Schlussrechnung mit Guthaben -238,00 geht hinaus ({_rechnerisch(_rue)})")
    _anz_fall.update(kopf_buckets=[_pos19, {"bucket": 7, "taxableamount": -1100.0, "taxamount": -209.0,
                                            "taxcategorypercent": None, "satz_fehlt": "J"}])
    pruefe(any(h.startswith("Anzahlung: abgesetzt") for h in xml_build.pruefsummen(opera.rechnung(_acfg, 1400103))),
           "ueberzahlt, aber der Kopf zieht anderes ab: angehalten")

    # Verrechnungsbeleg: keine Leistung, nur der Abzug der Anzahlung.
    def _db_verr(sql, parameter=None):
        kz = sql.splitlines()[0]
        if "invoice_lines.sql" in kz:
            return [{"lineextensionamount": 0.0, "lineextensionamountnet": 0.0, "invoicedquantity": 1,
                     "itemname": "Logis", "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7}]
        if "invoice_tax.sql" in kz:
            return []
        return _db_kopf(-369.75, -440.0)(sql, parameter)
    opera.db.abfrage = _db_verr
    _anz_fall.update(anz_netto=369.75, anz_brutto=440.0,
                     anz_buckets=[{"taxableamount": 369.75, "taxamount": 70.25, "taxcategorypercent": 19}],
                     kopf_buckets=[dict(_pos19, taxableamount=0.0, taxamount=0.0),
                                   {"bucket": 6, "taxableamount": -369.75, "taxamount": -70.25,
                                    "taxcategorypercent": None, "satz_fehlt": "J"}])
    _vb = opera.rechnung(_acfg, 1400104)
    _xvb = xml_build.bauen(_vb).decode()
    pruefe(_vb["header"]["invoicetypecode"] == "381" and _vb["header"].get("verrechnungsbeleg")
           and not _vb["anzahlung_abzuege"] and len(_vb["lines"]) == 1
           and _vb["lines"][0]["itemname"] == "Verrechnung Anzahlungsrechnung 1400090 vom 2026-09-20",
           f"Verrechnungsbeleg: Gutschrift, eine Position je Anzahlung und Satz ({_vb['lines']})")
    pruefe("<ubl:CreditNote" in _xvb and _betrag(_xvb, "PayableAmount") == 440.0
           and _betrag(_xvb, "TaxExclusiveAmount") == 369.75 and ">70.25</cbc:TaxAmount>" in _xvb
           and "<cbc:ID>1400090</cbc:ID>" in _xvb and "AllowanceCharge" not in _xvb,
           "im XML: CreditNote ueber 440,00 mit Steuer 70,25 und Verweis auf die Anzahlungsrechnung")
    pruefe(_rechnerisch(_vb) == [], f"Verrechnungsbeleg: Vorpruefung sauber ({_rechnerisch(_vb)})")
    # Ungefiltert: Nur die Befunde zu Haus und Empfaenger (Testdaten ohne
    # Leitweg-ID, Adresse) duerfen bleiben — der Filter oben verbarg einmal
    # einen BT-113-Befund, der am echten Beleg den Versand sperrte.
    _vb_alle = xml_build.pruefsummen(_vb)
    pruefe(not [h for h in _vb_alle if h.startswith(("BT-113", "BR-CO-16"))],
           f"Verrechnungsbeleg: keine Anzahlung als 'bereits gezahlt' verlangt ({_vb_alle})")
    # Ungefiltert gegen den sauberen Fall: Was dort wegen fehlender Testdaten
    # (Haus, Empfaenger) steht, darf auch hier stehen — sonst nichts.
    _art = lambda hs: {h.split(":")[0].split(" ")[0] for h in hs}
    _basis_art = _art(xml_build.pruefsummen(_haupt))
    for _name, _fall in (("voll angezahlt", _rv), ("ueberzahlt", _rue), ("Verrechnungsbeleg", _vb)):
        _mehr = _art(xml_build.pruefsummen(_fall)) - _basis_art
        pruefe(not _mehr, f"{_name}: ungefiltert keine Befunde ausser fehlenden Testdaten ({_mehr})")
    _anz_fall.update(kopf_buckets=[dict(_pos19, taxableamount=0.0, taxamount=0.0),
                                   {"bucket": 6, "taxableamount": -300.0, "taxamount": -57.0,
                                    "taxcategorypercent": None, "satz_fehlt": "J"}])
    pruefe(any(h.startswith("Anzahlung: abgesetzt") for h in xml_build.pruefsummen(opera.rechnung(_acfg, 1400104))),
           "Verrechnungsbeleg, dessen Kopf anderes abzieht: angehalten")
    _anz_fall.update(kopf_buckets=[])
    pruefe(any("Verrechnungsbeleg ohne Steueraufteilung" in h
               for h in xml_build.pruefsummen(opera.rechnung(_acfg, 1400104))),
           "Verrechnungsbeleg ohne Kopf: nicht gegenzupruefen, angehalten")
    _anz_fall.update(kopf_buckets=[])
finally:
    opera.db.abfrage = _echt_abf_anz
# Ohne Anzahlung bleibt ein Beleg ueber 0,00 angehalten.
_null = json.loads(json.dumps(rechnung))
_null["totals"].update(invoicegross=0.0)
pruefe(any(h.startswith("Nullbeleg") for h in xml_build.pruefsummen(_null)),
       "ohne Anzahlung bleibt ein Nullbeleg angehalten")
_neg = json.loads(json.dumps(rechnung))
_neg["totals"].update(invoicegross=-5.0)
pruefe(any(h.startswith("Negativer Gesamtbetrag") for h in xml_build.pruefsummen(_neg)),
       "ohne Anzahlung bleibt ein negativer Beleg angehalten")
_kopf_sql_anz = "\n".join(z.split("--")[0] for z in
                          (BASE / "sql" / "opera" / "invoice_header.sql").read_text(encoding="utf-8").splitlines())
pruefe(":anzahlung_status" not in _kopf_sql_anz and "AS prepaidamount" in _kopf_sql_anz,
       "der Rechnungskopf zaehlt die Anzahlungsbelege des Folios nicht mehr selbst dazu")

_folio_sql = "\n".join(z.split("--")[0] for z in
                       (BASE / "sql" / "opera" / "invoice_folio.sql").read_text(encoding="utf-8").splitlines())
pruefe(_folio_sql.index("'TSE_FOLIO' THEN 0") < _folio_sql.index("'INTERNAL' THEN 2")
       and "FETCH FIRST 1 ROW ONLY" in _folio_sql,
       "bei doppelter Belegnummer gilt die Kassenrechnung, eine interne Umbuchung nur notfalls")
pruefe("folio_type = 'TSE_FOLIO'" not in _folio_sql.replace(" ", " ")
       and "<> 'TSE_FOLIO'" not in _folio_sql,
       "TSE_FOLIO wird bevorzugt, aber weder verlangt noch ausgeschlossen — es ist der Normalfall")
_guard_sql = (BASE / "sql" / "opera" / "invoice_guard.sql").read_text(encoding="utf-8")
_dep_teil = _guard_sql[_guard_sql.index("AS anzahl_deposits"):_guard_sql.index(") dep")]
pruefe("d.bill_no <> :bill_no" in _dep_teil,
       "der Guard zaehlt den Beleg selbst nicht als eigene Anzahlung mit")
for _liste in ("invoice_list.sql", "invoice_suche.sql"):
    pruefe("<> 'INTERNAL'" in (BASE / "sql" / "opera" / _liste).read_text(encoding="utf-8"),
           f"{_liste}: interne Umbuchungen sind keine Rechnungen an Gaeste")

# --- Gutschrift (381) ---------------------------------------------------------
# Wie eine Gutschrift im Haus (Nummern erfunden): -10,00 Zimmer 7 %, Menge -1, keine
# Anzahlung, und an derselben Reservierung eine Rechnung ueber +10,00. Vorher
# wurde die einzige Position zum Abschlag, die Rechnung stand ohne Position da
# und wurde zurueckgelegt.
print("8d) Gutschrift (381)")
_gs_bezug = []


def _db_gutschrift(sql, parameter=None):
    kopfzeile = sql.splitlines()[0]
    if "invoice_header.sql" in kopfzeile:
        return [{"issuedate": "2026-10-29", "reservierungsnummer": "4711",
                 "invoicegross": -10.0, "invoicenet": -9.35, "prepaidamount": 0.0,
                 "city_ledger_betrag": -10.0}]
    if "invoice_lines.sql" in kopfzeile:
        return [{"lineextensionamount": -10.0, "lineextensionamountnet": -9.35,
                 "invoicedquantity": -1, "itemname": "Accommodation manual 7%",
                 "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 7}]
    if "invoice_tax.sql" in kopfzeile:
        return [{"taxcategoryid": "S", "taxcategorypercent": 7, "taxableamount": -9.35, "taxamount": -0.65}]
    if "invoice_totals.sql" in kopfzeile:
        return [{"invoicenet": -9.35, "invoicegross": -10.0, "spay_cl": -10.0}]
    if "invoice_gutschrift_bezug.sql" in kopfzeile:
        return list(_gs_bezug)
    return []


_echt_abf_gs = opera.db.abfrage
opera.db.abfrage = _db_gutschrift
try:
    _gcfg = json.loads(json.dumps(cfg))
    _gcfg["property"].update(udf_leitweg="")
    _gs_bezug[:] = [{"billingreferenceid": 1400094, "billingreferenceissuedate": "2026-10-29",
                     "total_gross": 10.0}]
    _g = opera.rechnung(_gcfg, 1400095)
    pruefe(_g["header"]["invoicetypecode"] == "381", "negative Positionen ohne Anzahlung: Typ 381")
    pruefe(_g["lines"][0]["lineextensionamount"] == 10.0 and _g["lines"][0]["invoicedquantity"] == 1
           and _g["totals"]["invoicegross"] == 10.0 and _g["header"]["payableamount"] == 10.0,
           f"die Betraege stehen positiv, wie es eine Gutschrift verlangt ({_g['totals']}, "
           f"{_g['header']['payableamount']})")
    pruefe(_g["bezug"] and _g["bezug"][0]["billingreferenceid"] == 1400094
           and "1400094" in (_g["header"].get("gutschrift_zu") or ""),
           "die berichtigte Rechnung wird als Bezug gefuehrt, wenn genau eine passt")
    _gs_bezug[:] = [{"billingreferenceid": 1400094, "billingreferenceissuedate": "2026-10-29"},
                    {"billingreferenceid": 1400093, "billingreferenceissuedate": "2026-10-28"}]
    _g2 = opera.rechnung(_gcfg, 1400095)
    pruefe(not _g2["bezug"] and "mehrere" in (_g2["header"].get("gutschrift_hinweis") or ""),
           "kommen mehrere in Frage, wird kein Bezug geraten")
    _gs_bezug[:] = []
    _g3 = opera.rechnung(_gcfg, 1400095)
    pruefe(not _g3["bezug"] and "ohne erkennbare" in (_g3["header"].get("gutschrift_hinweis") or ""),
           "ohne passende Rechnung: kein Bezug, aber ein Hinweis fuer die Sichtpruefung")
finally:
    opera.db.abfrage = _echt_abf_gs

# Anzahlungsbeleg: Typ 380 mit Vermerk, nicht 386. XRechnung 3.0.2 laesst 386
# nicht zu (BR-DE-17); der lokale Validator setzt dann das Gesamturteil auf
# ungueltig, und die Anwendung haette jede Anzahlungsrechnung gesperrt.
def _db_anzahlungsbeleg(sql, parameter=None):
    kopfzeile = sql.splitlines()[0]
    if "invoice_header.sql" in kopfzeile:
        return [{"issuedate": "2026-10-29", "invoicegross": 119.0, "invoicenet": 100.0,
                 "prepaidamount": 119.0, "beleg_status": "DEPOSIT", "document_type": "INVOICE", "invoicetypecode": "380",
                 "note": "Gast: Muster"}]
    if "invoice_lines.sql" in kopfzeile:
        return [{"lineextensionamount": 119.0, "lineextensionamountnet": 100.0, "invoicedquantity": 1,
                 "itemname": "Anzahlung", "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19}]
    if "invoice_tax.sql" in kopfzeile:
        return [{"taxcategoryid": "S", "taxcategorypercent": 19, "taxableamount": 100.0, "taxamount": 19.0}]
    if "invoice_totals.sql" in kopfzeile:
        return [{"invoicenet": 100.0, "invoicegross": 119.0, "spay_cl": 0.0}]
    return []


_echt_abf_ab = opera.db.abfrage
opera.db.abfrage = _db_anzahlungsbeleg
try:
    _ab = opera.rechnung(_gcfg, 1400096)
    pruefe(_ab["header"].get("ist_anzahlungsbeleg") and _ab["header"]["invoicetypecode"] == "380",
           f"ein Anzahlungsbeleg geht als Typ 380 hinaus ({_ab['header'].get('invoicetypecode')})")
    pruefe(str(_ab["header"].get("note") or "").startswith("Anzahlungsrechnung")
           and "Gast: Muster" in _ab["header"]["note"],
           f"mit dem Vermerk Anzahlungsrechnung vor der Gastzeile in BT-22 ({_ab['header'].get('note')})")
    _abx = xml_build.bauen(_ab).decode()
    pruefe("<cbc:InvoiceTypeCode>380</cbc:InvoiceTypeCode>" in _abx and "Anzahlungsrechnung" in _abx,
           "im XML: Typ 380 und der Vermerk")
    _ab_neg = [True]
    def _db_anzahlung_zurueck(sql, parameter=None):
        zeilen = _db_anzahlungsbeleg(sql, parameter)
        for z in zeilen:
            for f in ("invoicegross", "invoicenet", "lineextensionamount", "lineextensionamountnet",
                      "taxableamount", "taxamount"):
                if z.get(f) is not None:
                    z[f] = -z[f]
            if "invoicedquantity" in z:
                z["invoicedquantity"] = -1
            if "prepaidamount" in z:
                z["prepaidamount"] = 0.0
        return zeilen
    opera.db.abfrage = _db_anzahlung_zurueck
    _abz = opera.rechnung(_gcfg, 1400097)
    pruefe(_abz["header"]["invoicetypecode"] == "381" and _abz["header"].get("ist_anzahlungsbeleg")
           and "Anzahlungsrechnung" not in str(_abz["header"].get("note") or ""),
           f"die Rueckzahlung einer Anzahlung ist eine Gutschrift ohne den Vermerk ({_abz['header'].get('note')})")
    pruefe(not any("Status" in h for h in xml_build.pruefsummen(_abz)),
           "und sie wird nicht wegen ihres Status DEPOSIT gesperrt")
    pruefe(_abz["header"]["payableamount"] == 0.0 and _abz["header"]["prepaidamount"] == 119.0,
           "die Rueckzahlung ist ausgezahlt: zu zahlen 0,00")
    # Ein Anzahlungsbeleg ist bei Ausstellung bezahlt — gleich auf welchem Weg.
    # Vorher zaehlte das Feld DEPOSIT (= Belegbetrag) zur Karte dazu: -119,00.
    for _gezahlt, _weg in ((119.0, "Karte"), (0.0, "Ueberweisung")):
        def _db_weg(sql, parameter=None, _g=_gezahlt):
            zeilen = _db_anzahlungsbeleg(sql, parameter)
            for z in zeilen:
                if "prepaidamount" in z:
                    z["prepaidamount"] = _g
            return zeilen
        opera.db.abfrage = _db_weg
        _aw = opera.rechnung(_gcfg, 1400096)
        _awx = xml_build.bauen(_aw).decode()
        pruefe(_aw["header"]["prepaidamount"] == 119.0 and _aw["header"]["payableamount"] == 0.0
               and _betrag(_awx, "PayableAmount") == 0.0 and _betrag(_awx, "PrepaidAmount") == 119.0,
               f"Anzahlungsrechnung bezahlt per {_weg}: bereits gezahlt 119,00, zu zahlen 0,00 "
               f"({_aw['header']['prepaidamount']} / {_aw['header']['payableamount']})")
finally:
    opera.db.abfrage = _echt_abf_ab
_kopf_sql_dep = "\n".join(z.split("--")[0] for z in
                          (BASE / "sql" / "opera" / "invoice_header.sql").read_text(encoding="utf-8").splitlines())
pruefe("f.deposit" not in _kopf_sql_dep.lower(),
       "das Feld DEPOSIT (auf Anzahlungsbelegen der Belegbetrag) zaehlt nicht als gezahlt")

# Am 30.10.2026 an allen 134 negativen Belegen eines Quartals nachgerechnet:
# 57 echte Gutschriften, 76 ueberzahlte Rechnungen. 27 der Gutschriften haben
# eine Position mit 0,00 (Paketbestandteil), 4 eine Anzahlung am Folio, die
# einer ANDEREN Rechnung gehoert. Entscheidend ist die Summe der Positionen
# und der Anzahlungsanteil DIESES Belegs — nicht jede Position, nicht das Folio.
def _db_gs_fall(zeilen, anzahlung, kopf):
    def _abfrage(sql, parameter=None):
        k = sql.splitlines()[0]
        if "invoice_header.sql" in k:
            return [{"issuedate": "2026-10-29", "invoicegross": kopf, "invoicenet": kopf, "prepaidamount": 0.0}]
        if "invoice_lines.sql" in k:
            return [{"lineextensionamount": b, "lineextensionamountnet": b, "invoicedquantity": 1,
                     "itemname": "Paket", "classifiedtaxcategoryid": "Z", "classifiedtaxcategorypercent": 0}
                    for b in zeilen]
        if "invoice_deposits.sql" in k and anzahlung:
            return [{"billingreferenceid": 1400080, "billingreferenceissuedate": "2026-10-01",
                     "total_net": anzahlung, "total_gross": anzahlung, "status": "DEPOSIT"}]
        if "invoice_totals.sql" in k:
            return [{"invoicenet": kopf, "invoicegross": kopf}]
        return []
    return _abfrage


try:
    opera.db.abfrage = _db_gs_fall([-30.0, 0.0, 5.0], 440.0, -25.0)
    _gf = opera.rechnung(_gcfg, 1400096)
    pruefe(_gf["header"].get("invoicetypecode") == "381" and not _gf["deposits"],
           "Gutschrift trotz Position mit 0,00, einer positiven Position und einer Anzahlung, "
           "die einer anderen Rechnung des Folios gehoert")
    opera.db.abfrage = _db_gs_fall([150.0], 440.0, -290.0)
    _gu = opera.rechnung(_gcfg, 1400097)
    pruefe(_gu["header"].get("invoicetypecode") != "381" and _gu["deposits"],
           "eine ueberzahlte Rechnung (Positionen positiv, Kopf negativ) bleibt eine Rechnung")
    # Einmal im Haus gesehen: Positionen negativ UND eine angerechnete Anzahlung.
    # Beides zugleich laesst sich nicht sauber abbilden — anhalten, nicht raten.
    opera.db.abfrage = _db_gs_fall([-100.0], 440.0, -540.0)
    _gb = opera.rechnung(_gcfg, 1400098)
    pruefe(_gb["header"].get("invoicetypecode") != "381" and xml_build.pruefsummen(_gb),
           f"negative Positionen MIT angerechneter Anzahlung werden angehalten ({xml_build.pruefsummen(_gb)[-1:]})")
finally:
    opera.db.abfrage = _echt_abf_gs
pruefe(not [h for h in xml_build.pruefsummen(_g) if "BG-25" in h or "Gutschrift (381)" in h
            or "Folio-Klammer" in h or "Steuergruppe" in h],
       f"die Vorpruefung sieht eine gewoehnliche Rechnung ({xml_build.pruefsummen(_g)})")
# Das XML selbst, aus der vollstaendigen Musterrechnung als Gutschrift
_gx_daten = json.loads(json.dumps(rechnung))
_gx_daten["header"].update(invoicetypecode="381")
_gx_daten["bezug"] = [{"billingreferenceid": 1400094, "billingreferenceissuedate": "2026-07-01"}]
_gx = xml_build.bauen(_gx_daten).decode()
_gx_baum = _et2.fromstring(_gx.encode())
pruefe(_gx_baum.tag == "{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote",
       "eine Gutschrift ist ein UBL-CreditNote, kein Invoice")
pruefe("<cbc:CreditNoteTypeCode>381</cbc:CreditNoteTypeCode>" in _gx and "InvoiceTypeCode" not in _gx
       and "<cac:CreditNoteLine>" in _gx and "<cbc:CreditedQuantity" in _gx and "InvoiceLine" not in _gx,
       "mit CreditNoteTypeCode, CreditNoteLine und CreditedQuantity")
pruefe("<cbc:DueDate>" not in _gx and "<cbc:PaymentDueDate>" in _gx,
       "die Faelligkeit steht bei der Gutschrift in den Zahlungsangaben, nicht im Kopf")
pruefe("<cbc:PaymentMeansCode>97</cbc:PaymentMeansCode>" in _gx and "PayeeFinancialAccount" not in _gx,
       "Verrechnung statt Ueberweisung an das Haus — ohne die eigene IBAN")
pruefe("<cbc:ID>1400094</cbc:ID>" in _gx[_gx.index("<cac:BillingReference>"):],
       "die berichtigte Rechnung steht als Rechnungsbezug (BG-3)")
pruefe(not xml_build.pruefsummen(_gx_daten),
       f"die Musterrechnung als Gutschrift besteht die Vorpruefung ({xml_build.pruefsummen(_gx_daten)})")
(BASE / "data" / "beispiel_gutschrift.xml").write_text(_gx, encoding="utf-8")
_ix = xml_build.bauen(json.loads(json.dumps(rechnung))).decode()
pruefe("<ubl:Invoice " in _ix and "<cbc:InvoiceTypeCode>380" in _ix and "<cbc:PaymentMeansCode>30" in _ix
       and "PayeeFinancialAccount" in _ix and "CreditNote" not in _ix,
       "eine gewoehnliche Rechnung bleibt unveraendert ein Invoice mit 380")

# --- "Datenbank testen" prueft auch die Abfragen ------------------------------
# Bisher meldete der Test "Verbindung steht", auch wenn einer OPERA-Version eine
# Spalte fehlt, die die Anwendung braucht — gemerkt haette man es erst beim
# Einlesen. Nachgestellt: ein OPERA ohne FOLIO$_TAX.DOCUMENT_TYPE.
print("8e) Abfragen gegen die OPERA-Version pruefen")
_abgesetzt = []


def _db_ohne_doctype(sql, parameter=None):
    _abgesetzt.append((sql, dict(parameter or {})))
    ohne_kommentar = "\n".join(z.split("--")[0] for z in sql.splitlines())
    if "document_type" in ohne_kommentar.lower():
        raise RuntimeError('ORA-00904: "F"."DOCUMENT_TYPE": invalid identifier\nHelp: ...')
    return []


_echt_abf_pr = opera.db.abfrage
opera.db.abfrage = _db_ohne_doctype
try:
    _pcfg = json.loads(json.dumps(cfg))
    _pcfg["property"].update(udf_leitweg="UDFC05", udf_mail_reservierung="UDFC10")
    _befunde = opera.abfragen_pruefen(_pcfg)
finally:
    opera.db.abfrage = _echt_abf_pr
_alle_sql = sorted(f.name for f in (BASE / "sql" / "opera").glob("*.sql"))
pruefe(len(_abgesetzt) == len(_alle_sql),
       f"jede Abfrage der Anwendung wird geprueft ({len(_abgesetzt)} von {len(_alle_sql)})")
pruefe(all(q.startswith("SELECT * FROM (") and q.rstrip().endswith(") WHERE ROWNUM < 1") for q, _ in _abgesetzt),
       "eingepackt in WHERE ROWNUM < 1 — Oracle loest Tabellen und Spalten auf, bricht vor der ersten Zeile ab")
# WHERE 1 = 0 schob Oracle bei der UDF-Uebersicht unter ein Aggregat und zaehlte
# doch ueber alle Profile (gemessen 1,1 s). ROWNUM < 1 kollidiert nur, wenn eine
# Abfrage selbst ROWNUM benutzt — dann waere die Einpackung zu ueberdenken.
# Erlaubt ist genau eine Form: eine eigene Unterabfrage, die AUSSEN mit
# ") WHERE ROWNUM <= n" endet (erst sortieren, dann die ersten n Treffer). Darum noch einmal ROWNUM < 1 ist gueltiges Oracle und bricht
# ebenso vor der ersten Zeile ab. Jede andere Stelle schlaegt weiter an.
import re as _re_rn
_rownum_falsch = []
for _n in _alle_sql:
    _t = "\n".join(z.split("--")[0] for z in
                   (BASE / "sql" / "opera" / _n).read_text(encoding="utf-8").splitlines()).lower()
    _ohne_ende = _re_rn.sub(r"\)\s*where\s+rownum\s*<=\s*\d+\s*$", ")", _t.strip())
    if "rownum" in _ohne_ende:
        _rownum_falsch.append(_n)
pruefe(not _rownum_falsch,
       f"keine Abfrage benutzt ROWNUM ausser als Grenze ganz aussen ({_rownum_falsch})")
pruefe(_re_rn.sub(r"\)\s*where\s+rownum\s*<=\s*\d+\s*$", ")",
                  "select * from (select 1 from dual where rownum < 5) where rownum <= 50")
       .count("rownum") == 1, "und ROWNUM mitten in einer Abfrage faellt weiter auf")
pruefe(all(set(b) == set(opera._bindnamen(q)) for q, b in _abgesetzt),
       "jede Bindvariable bekommt einen Wert, keine zu viel (sonst lehnt oracledb ab)")
pruefe(not any("@SPALTE@" in q or "@SCHEMA@" in q for q, _ in _abgesetzt),
       "die Platzhalter sind ersetzt, wie im Betrieb")
_doctype_dateien = {n for n in _alle_sql
                    if "document_type" in "\n".join(z.split("--")[0] for z in
                       (BASE / "sql" / "opera" / n).read_text(encoding="utf-8").splitlines()).lower()}
pruefe({b.split(":")[0] for b in _befunde} == _doctype_dateien and _doctype_dateien,
       f"fehlt DOCUMENT_TYPE, nennt der Test genau die betroffenen Abfragen ({len(_befunde)}: "
       f"{sorted(b.split(':')[0] for b in _befunde)})")
pruefe(all("ORA-00904" in b and "Help" not in b for b in _befunde),
       "mit der Oracle-Meldung, auf eine Zeile gekuerzt")
pruefe(opera._bindnamen("SELECT TO_CHAR(d, 'HH24:MI') FROM t WHERE a = :eins -- :zwei\n /* :drei */") == ["eins"],
       "Doppelpunkte in Texten und Kommentaren sind keine Bindvariablen")

# --- opera: Leitweg, Bemerkung, Vorlagen, Suche, Firmenprofile, Resort -------
_gerufen = []


def _db_befund(sql, parameter=None):
    kopfzeile = sql.splitlines()[0]
    _gerufen.append((kopfzeile, dict(parameter or {}), sql))
    if "invoice_header.sql" in kopfzeile:
        return [{"issuedate": "2026-09-10", "customer_name_id": 777, "reservierungsnummer": "4711",
                 "beleg_status": "OK", "document_type": "INVOICE"}]
    if "profil_udf" in kopfzeile or "@SPALTE@" in sql or "UDFC05" in sql:
        return [{"wert": "991-33333TEST-33"}]
    return []


_echt_abf2 = opera.db.abfrage
opera.db.abfrage = _db_befund
try:
    _bcfg = json.loads(json.dumps(cfg))
    _bcfg["property"].update(udf_leitweg="UDFC05", resort="MUSTER")
    _kk = opera.rechnung(_bcfg, 1)
    _udf = [g for g in _gerufen if "UDFC05" in g[2]]
    pruefe(bool(_udf) and _udf[0][1].get("name_id") == 777 and _kk["header"]["buyerreference"] == "991-33333TEST-33",
           f"B6: die Leitweg-ID wird ueber customer_name_id gelesen ({_kk['header'].get('buyerreference')})")
    # Befund 42: Resort in allen Abfragen je Beleg
    _je_beleg = [g for g in _gerufen if "bill_no" in g[1]]
    pruefe(all(g[1].get("resort") == "MUSTER" and ":resort" in g[2] for g in _je_beleg) and len(_je_beleg) >= 5,
           f"B42: jede Abfrage je Beleg filtert nach Resort ({[g[0][:28] for g in _je_beleg if g[1].get('resort') != 'MUSTER']})")
    # BILL_NO ist nicht eindeutig (interne Umbuchungen verwenden Nummern echter
    # Rechnungen wieder). Ausser der Folio-Suche selbst grenzt jede Abfrage je
    # Beleg auf das Folio ein — sonst mischt sie zwei Aufenthalte.
    _ohne_folio = [g[0][:32] for g in _je_beleg
                   if "invoice_folio.sql" not in g[0] and (":folio_no" not in g[2] or "folio_no" not in g[1])]
    pruefe(not _ohne_folio and any("invoice_folio.sql" in g[0] for g in _je_beleg),
           f"jede Abfrage je Beleg grenzt auch auf das Folio ein ({_ohne_folio})")
    _gerufen.clear()
    opera.empfaenger(1); opera.buchungsfirma(1)
    pruefe(all(":resort" in g[2] and g[1].get("resort") for g in _gerufen),
           "B42: auch Empfaenger und Buchungsfirma")
    pruefe(all(":folio_no" in g[2] and "folio_no" in g[1] for g in _gerufen
               if "invoice_folio.sql" not in g[0]),
           "und beide grenzen auf das Folio ein")
    # Befund 37/45: Suche und Firmenprofile
    _gerufen.clear()
    _scfg = json.loads(json.dumps(cfg))
    _scfg["auswahl"]["firmenprofile"] = ["COMPANY", "TRAVEL_AGENT"]
    opera.suchen(_scfg, "RE-1400003")
    pruefe(_gerufen[0][1]["invoice_no"] is None and _gerufen[0][1]["bill_no"] is None,
           "B37: ein Suchbegriff mit Buchstaben wird nicht als INVOICE_NO gebunden")
    pruefe("('COMPANY', 'TRAVEL_AGENT')" in _gerufen[0][2] and "/*FIRMENPROFILE*/" not in _gerufen[0][2],
           "B45: auswahl.firmenprofile wirkt in der Suche")
    _gerufen.clear()
    opera.suchen(_scfg, "1400003")
    pruefe(_gerufen[0][1]["invoice_no"] == 1400003, "B37: eine Nummer wird als Zahl gebunden")
    _gerufen.clear()
    _scfg["auswahl"]["firmenprofile"] = ["COMPANY'); DROP"]
    opera.kandidaten(_scfg, 30)
    pruefe("('COMPANY', 'TRAVEL_AGENT', 'G', 'S')" in _gerufen[0][2],
           "B45: ein unzulaessiger Eintrag geht nicht in die Abfrage")
finally:
    opera.db.abfrage = _echt_abf2
# Befund 12
_bz = [{"bem_remark": "Kulanz nach Rücksprache GM", "bem_reference": ""}]
opera.positionsbemerkung(_bz, {"positionsbemerkung": []})
pruefe(_bz[0]["bemerkung"] == "", "B12: eine leere Liste schaltet die Positionsbemerkung ab")
opera.positionsbemerkung(_bz, {"positionsbemerkung": ["remark"]})
pruefe(_bz[0]["bemerkung"] == "Kulanz nach Rücksprache GM", "B12: ein gewaehltes Feld wird ausgegeben")
# TZ1: REMARK ist das Feld, das OPERA in der Maske "Supplement" nennt —
# belegt an Beleg 1400001. Diese Pruefung stand kurzzeitig auf dem Gegenteil
# ("ohne Eintrag KEIN Feld"), weil eine 30-Tage-Stichprobe REMARK als interne
# Notiz erscheinen liess. Die Stichprobe traf fast nur Uebernachtungen.
opera.positionsbemerkung(_bz, {})
pruefe(_bz[0]["bemerkung"] == "Kulanz nach Rücksprache GM",
       "TZ1: ohne Eintrag gilt remark — das Supplement-Feld aus der Buchungsmaske")
_konf = [{"bem_remark": "Beamer Raum Lissabon / Muster Pharma GmbH",
          "bem_reference": "CHECK# 1000001 [1]"},
         {"bem_remark": "Tagungspauschale inklusive Abendessen", "bem_reference": ""},
         {"bem_remark": "DDR 13.03.2019", "bem_reference": ""}]
opera.positionsbemerkung(_konf, {})
pruefe([z["bemerkung"] for z in _konf] == ["Beamer Raum Lissabon / Muster Pharma GmbH",
                                           "Tagungspauschale inklusive Abendessen",
                                           "DDR 13.03.2019"],
       f"TZ1: der echte Supplement-Text kommt unveraendert durch ({[z['bemerkung'] for z in _konf]})")

# TZ2: Der Name eines FREMDEN Gastes darf nicht auf die Rechnung.
# OPERA schreibt bei umgeleiteten Buchungen "Routed From <Name> Of Room <Nr>"
# in REFERENCE — an echten Daten in 14,9 % der belegten Werte ueber 30 Tage;
# betroffen waere jede zwoelfte Firmenrechnung.
_tz = [{"bem_reference": "[NA P.Room] [Routed From Mustermann Erika Of Room 412]"},
       {"bem_reference": "[NA Pkgs.BFST] [Against Pkg.: BFST]"},
       {"bem_reference": "Routed From Mustermann Erika Of Room 412"},
       {"bem_reference": "CHECK# 0 [33] Routed From Mustermann Erika"}]
opera.positionsbemerkung(_tz, {"positionsbemerkung": ["reference"]})
pruefe(all("Mustermann" not in z["bemerkung"] and "Routed" not in z["bemerkung"] for z in _tz),
       f"TZ2: kein fremder Gastname in der Positionsbemerkung ({[z['bemerkung'] for z in _tz]})")
pruefe(_tz[0]["bemerkung"] == "[NA P.Room]", f"TZ2: der Rest bleibt stehen ({_tz[0]['bemerkung']})")
pruefe(_tz[1]["bemerkung"] == "[NA Pkgs.BFST] [Against Pkg.: BFST]",
       "TZ2: eine Bemerkung ohne Routing bleibt unveraendert")
pruefe(_tz[2]["bemerkung"] == "", "TZ2: besteht der Wert nur aus dem Routing-Hinweis, bleibt nichts")
pruefe(_tz[3]["bemerkung"] == "CHECK# 0 [33]",
       f"TZ2: auch ohne 'Of Room' faellt der Hinweis weg ({_tz[3]['bemerkung']})")
_tz_roh = [{"bem_remark": "Routed From irgendwo anders her"}]
opera.positionsbemerkung(_tz_roh, {"positionsbemerkung": ["remark"]})
pruefe(_tz_roh[0]["bemerkung"] == "",
       "TZ2: ein unbekanntes Routing-Muster laesst den ganzen Wert wegfallen, auch aus remark")

# TZ4: GEWAEHLTE RUFNUMMERN. Bei Telefonbuchungen ist das OPERA-"Supplement"
# genau das REFERENCE-Feld (View FT_HBCALLS_VIEW: ft.reference AS supplement),
# und in IFC_CALL_HIST tragen 49.967 von 50.000 Zeilen eine Ziffernfolge ab
# fuenf Stellen — die angerufene Nummer. Verkehrsdaten wiegen schwerer als
# ein Name.
_tel = [{"bem_reference": "0301234567 12:44 03:21"},
        {"bem_reference": "CALL 00491701234567"},
        {"bem_reference": "[NA P.Room]"},
        {"bem_reference": "Zi. 412, 16.09.2026, 2 Nächte"},
        {"bem_reference": "CHECK# 0 [33]"}]
opera.positionsbemerkung(_tel, {"positionsbemerkung": ["reference"]})
pruefe(_tel[0]["bemerkung"] == "" and _tel[1]["bemerkung"] == "",
       f"TZ4: eine gewaehlte Rufnummer laesst die ganze Bemerkung wegfallen "
       f"({[z['bemerkung'] for z in _tel[:2]]})")
pruefe(_tel[2]["bemerkung"] == "[NA P.Room]" and _tel[4]["bemerkung"] == "CHECK# 0 [33]",
       "TZ4: kurze Zahlen bleiben — sonst kostet die Regel jede Bemerkung")
pruefe(_tel[3]["bemerkung"] == "Zi. 412, 16.09.2026, 2 Nächte",
       f"TZ4: Zimmernummer und Datum ueberstehen die Regel ({_tel[3]['bemerkung']})")
_tz_y = json.loads(json.dumps(rechnung))
_tz_y["lines"][0]["bemerkung"] = "Zi. 412 · Mustermann · 4111111111111111"
pruefe(any("Ziffernfolge" in f for f in xml_build.pruefsummen(xml_build.aufbereiten(_tz_y))),
       "TZ4: eine Karten- oder Auslandsrufnummer im Dokument haelt den Versand an")
_tz_z = json.loads(json.dumps(rechnung))
_tz_z["lines"][0]["bemerkung"] = "Zi. 4121 · Mustermann, Erika"
pruefe(not any("Ziffernfolge" in f for f in xml_build.pruefsummen(xml_build.aufbereiten(_tz_z))),
       "TZ4: eine vierstellige Zimmernummer haelt den Versand NICHT an")

# TZ5: Der Ziffernfilter haengt am FELD. Fuer REMARK ist er AUS — das Haus
# hat entschieden: ist das Supplement-Feld gefuellt, geht es vollstaendig auf
# die XRechnung (17.09.2026). Gekuerzt wird nichts. Fuer REFERENCE bleibt er
# scharf, dort stehen Rufnummern und Systemtext.
_v = [{"bem_remark": "Voucher 09000001"}, {"bem_remark": "Abr. CC'S 230626 HP"},
      {"bem_remark": "030552"}, {"bem_remark": "Karte 4111111111111111"}]
opera.positionsbemerkung(_v, {"positionsbemerkung": ["remark"]})
pruefe([z["bemerkung"] for z in _v] == ["Voucher 09000001", "Abr. CC'S 230626 HP",
                                        "030552", "Karte 4111111111111111"],
       f"TZ5: remark geht vollstaendig durch, auch mit Ziffern "
       f"({[z['bemerkung'] for z in _v]})")
_vr = [{"bem_reference": "Voucher 09000001"}]
opera.positionsbemerkung(_vr, {"positionsbemerkung": ["reference"]})
pruefe(_vr[0]["bemerkung"] == "",
       "TZ5: dieselbe Ziffernfolge faellt in reference weg — dort ist sie keine Kundenangabe")

# TZ6: Der Veranstaltername hinter dem Schraegstrich BLEIBT. Kurzzeitig fiel er
# weg, sobald ein Beleg mehrere verschiedene trug (1400001: Muster Pharma GmbH,
# Muster Technik AG, Reisedienst Nord, Beispiel Chemie GmbH). Das Haus hat dagegen entschieden: Der Text steht so
# auch auf der gedruckten Rechnung, und die XRechnung darf nichts anderes
# sagen als das Papier.
_sammel = [{"bem_remark": "Beamer Raum Lissabon / Muster Pharma GmbH"},
           {"bem_remark": "Beamer Raum Lissabon / Muster Technik AG"},
           {"bem_remark": "Raummiete / Reisedienst Nord"},
           {"bem_remark": "Tagungspauschale"}]
opera.positionsbemerkung(_sammel, {})
pruefe([z["bemerkung"] for z in _sammel] == ["Beamer Raum Lissabon / Muster Pharma GmbH",
                                             "Beamer Raum Lissabon / Muster Technik AG",
                                             "Raummiete / Reisedienst Nord", "Tagungspauschale"],
       f"TZ6: der Veranstaltername bleibt stehen, auch bei mehreren auf einem Beleg "
       f"({[z['bemerkung'] for z in _sammel]})")

# TZ7: Bei Gruppen steht vor dem Supplement-Text die Kennung des Gastes —
# BT-127 traegt beides, durch ' · ' getrennt. Der erfasste Text bleibt dabei
# unveraendert; er wird nur ergaenzt, nicht umgeschrieben.
_grp_b = opera.positionen_buendeln(
    [{"gast_resv_name_id": 7, "gast_zimmer": "412", "gast_name": "Mustermann, Erika",
      "itemcode": "2920", "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19,
      "bruttopreis": 230.0, "invoicedquantity": 1, "lineextensionamount": 230.0,
      "lineextensionamountnet": 193.28, "leistungsdatum": "2026-09-01",
      "bemerkung": "Beamer Raum Lissabon / Muster Pharma GmbH"}], "C")
pruefe(_grp_b[0]["bemerkung"] == "Zi. 412 · Mustermann, Erika · Beamer Raum Lissabon / Muster Pharma GmbH",
       f"TZ7: BT-127 traegt Gast, Zimmer UND den vollstaendigen Supplement-Text "
       f"({_grp_b[0]['bemerkung']})")
# TZ3: letzte Verteidigungslinie — kommt es doch bis ins Dokument, kein Versand.
_tz_x = json.loads(json.dumps(rechnung))
_tz_x["lines"][0]["bemerkung"] = "Routed From Mustermann Erika Of Room 412"
pruefe(any("fremden Gast" in f for f in xml_build.pruefsummen(xml_build.aufbereiten(_tz_x))),
       "TZ3: ein fremder Gastname im Dokument haelt den Versand an")
# Befund 13: halb gefuellte Vorlage
pruefe(opera._vorlage_fuellen("{kunde} / {debitor}", {"customername": "Firma GmbH"}, {}, 1) == "",
       "B13: eine halb gefuellte Vorlage wird nicht verwendet")
pruefe(opera._vorlage_fuellen("{kunde", {"customername": "Firma GmbH"}, {}, 1) == "",
       "B26: eine kaputte Vorlage wirft nicht")
# Absichtlich mit try: Wirft die Funktion doch, soll das hier als FEHL stehen
# und nicht den ganzen Selbsttest abbrechen — ein Abbruch sieht in der
# Gegenprobe wie "kein Fehler" aus.
try:
    _gz = opera.gastzeile({"gastname": "Mustermann"}, {"gastzeile": "Gast {gast!q}"})
    pruefe("note" not in _gz, "B26: eine kaputte Gastzeilen-Vorlage wirft nicht und faellt weg")
except Exception as _e:
    pruefe(False, f"B26: eine kaputte Gastzeilen-Vorlage wirft nicht und faellt weg ({_e})")
_kr = opera.kaeuferreferenz({"buyerreference": None, "reservierungsnummer": "3000001"},
                           {"haus": "Haus", "buyerreference_vorlage": "{haus} ReservNr.: {reservierungsnummer}"}, 1)
pruefe(_kr["buyerreference"] == "Haus ReservNr.: 3000001",
       "B13: ohne Referenz aus OPERA greift die Vorlage des Hauses")

# --- SQL-Texte (ohne Kommentare) --------------------------------------------
def _sql_ohne_kommentar(name):
    return "\n".join(z.split("--")[0] for z in
                     (BASE / "sql" / "opera" / name).read_text(encoding="utf-8").splitlines())


_empf_sql = _sql_ohne_kommentar("invoice_recipients.sql")
pruefe("b.payee_name_id IS NULL OR b.payee_name_id = b.name_id" in _empf_sql,
       "B4: das Folio-Profil (meist der Gast) nur, wenn es keinen anderen Zahler gibt")
pruefe("NVL(z.pct, 0)" in _sql_ohne_kommentar("invoice_tax.sql").split("GROUP BY")[1],
       "B18: Steuergruppen ohne Satz und mit 0 % werden zusammengefasst")
pruefe("beleg_status" in _sql_ohne_kommentar("invoice_header.sql"),
       "B7: der Belegstatus wird bei jedem Erzeugen gelesen")
pruefe("payee_name" in _sql_ohne_kommentar("invoice_list.sql"),
       "B38: die Einleseliste liefert den Zahlernamen")

# OE1: Das Datenbankschema ist konfigurierbar. Vorher stand "opera." in allen
# 15 Abfragen fest, waehrend die Konfiguration ein Feld "schema" anbot, das
# NIRGENDS gelesen wurde — eine Einstellung, die etwas verspricht und nichts
# tut. Ein Haus mit abweichendem Schemanamen konnte die Anwendung nicht
# betreiben.
_sql_dateien = sorted((BASE / "sql" / "opera").glob("*.sql"))
pruefe(all("@SCHEMA@" in d.read_text(encoding="utf-8") for d in _sql_dateien
           if "FROM " in d.read_text(encoding="utf-8").upper()),
       "OE1: jede Abfrage benutzt den Platzhalter fuer das Schema")
pruefe(not any(_re.search(r"(?i)\b(from|join)\s+opera\.", d.read_text(encoding="utf-8"))
               for d in _sql_dateien),
       "OE1: kein fest verdrahtetes Schema mehr in den Abfragen")
_cfg_schema = json.loads(json.dumps(cfg))
_cfg_schema["datenbank"]["schema"] = "PMS_PROD"
pruefe("FROM PMS_PROD.folio$_tax" in opera._sql("invoice_header.sql", _cfg_schema),
       "OE1: der konfigurierte Schemaname landet in der Abfrage")
pruefe("@SCHEMA@" not in opera._sql("invoice_header.sql", _cfg_schema),
       "OE1: es bleibt kein Platzhalter stehen")
_cfg_leer = json.loads(json.dumps(cfg))
_cfg_leer["datenbank"]["schema"] = ""
pruefe("FROM OPERA.folio$_tax" in opera._sql("invoice_header.sql", _cfg_leer),
       "OE1: ohne Eintrag gilt OPERA")
_cfg_boese = json.loads(json.dumps(cfg))
_cfg_boese["datenbank"]["schema"] = "x; DROP TABLE folios--"
pruefe("DROP TABLE" not in opera._sql("invoice_header.sql", _cfg_boese)
       and "FROM OPERA.folio$_tax" in opera._sql("invoice_header.sql", _cfg_boese),
       "OE1: ein unzulaessiger Schemaname kommt nicht in die Abfrage")

# OE2: Anzahlungen werden ueber die Folio-Klammer erkannt, nicht ueber eine
# Liste von Umsatzcodes. Die Liste war in jedem anderen Haus falsch — und in
# dem Haus, aus dem sie stammte, unvollstaendig: Die drei haeufigsten
# Anzahlungscodes fehlten (12.475 Vorkommen ueber ein Jahr). Eine nur darueber
# angezahlte Schlussrechnung galt damit als Nullbeleg.
for _n in ("invoice_guard.sql", "invoice_list.sql", "invoice_deposits.sql"):
    _q = _sql_ohne_kommentar(_n)
    pruefe(":anzahlung_status" in _q,
           f"OE2: {_n} erkennt Anzahlungen ueber den Belegstatus")
    pruefe(not _re.search(r"trx_code\s+IN\s*\(", _q),
           f"OE2: {_n} entscheidet nicht mehr ueber eine Umsatzcode-Liste")
pruefe("folios fo" in _sql_ohne_kommentar("invoice_guard.sql")
       and "folios fo" in _sql_ohne_kommentar("invoice_list.sql"),
       "OE2: beide gehen ueber FOLIOS auf das Folio — der Weg mit dem Index")
pruefe(opera.anzahlung_status({}) == "DEPOSIT", "OE2: ohne Eintrag gilt DEPOSIT")
pruefe(opera.anzahlung_status({"auswahl": {"anzahlung_status": "anzahlung"}}) == "ANZAHLUNG",
       "OE2: eine andere OPERA-Version laesst sich uebersteuern")
pruefe(json.loads((BASE / "config" / "app.example.json").read_text(encoding="utf-8"))
       ["auswahl"]["anzahlung_status"] == "DEPOSIT",
       "OE2: die Vorlage nennt den Wert, statt ihn zu verstecken")

# OE3: Die Codes sind nachpruefbar UND wirksam uebersteuerbar. Eine
# Einstellung, die nur dasteht, ist schlimmer als keine — siehe das tote
# Feld "schema" und "automatisch_pruefen".
_roh_g = opera._sql("invoice_guard.sql", cfg)
pruefe("/*ODER_CODES*/" in _roh_g and "/*ODER_CODES*/" in opera._sql("invoice_list.sql", cfg),
       "OE3: beide Abfragen haben den Einhaengepunkt fuer eigene Codes")
pruefe(opera._mit_anzahlungscodes(_roh_g, {}) == _roh_g,
       "OE3: ohne Eintrag bleibt die Abfrage unveraendert")
_mit_c = opera._mit_anzahlungscodes(_roh_g, {"auswahl": {"anzahlungscodes": ["8990", "dep1"]}})
pruefe("'8990', 'DEP1'" in _mit_c and "t.trx_code IN" in _mit_c
       and ":anzahlung_status" in _mit_c,
       f"OE3: eigene Codes kommen ZUSAETZLICH zur Statusregel hinzu")
pruefe("@SCHEMA@" not in _mit_c and "OPERA.financial_transactions t" in _mit_c,
       "OE3: im eingehaengten Teil ist das Schema eingesetzt (sonst ORA-00903)")
_mit_s = opera._mit_anzahlungscodes(opera._sql("invoice_list.sql", {"datenbank": {"schema": "HOTEL$1"}}),
                                    {"datenbank": {"schema": "HOTEL$1"}, "auswahl": {"anzahlungscodes": ["8990"]}})
pruefe("@SCHEMA@" not in _mit_s and "HOTEL$1.financial_transactions t" in _mit_s,
       "OE3: auch ein eigener Schemaname steht im eingehaengten Teil")
_boese_c = opera._mit_anzahlungscodes(_roh_g, {"auswahl": {"anzahlungscodes": ["x'); DROP--"]}})
pruefe("DROP" not in _boese_c and _boese_c == _roh_g,
       "OE3: ein unzulaessiger Code aendert die Abfrage nicht")
# Schalter in der Konfiguration: label.schalter ist ein Flex-Container. Jedes
# lose Textstueck, <code> und <span> darin wird ein eigenes Flex-Element und
# bricht nicht um — die Karte ragte ueber die Seite hinaus. Der Text gehoert
# deshalb in genau ein <span class="schalter-text">.
import re as _re_s
for _tpl in (BASE / "app" / "templates").glob("*.html"):
    for _lab in _re_s.findall(r'<label class="schalter(?: [^"]*)?">(.*?)</label>', _tpl.read_text(encoding="utf-8"), _re_s.S):
        pruefe('<span class="schalter-text">' in _lab,
               f"{_tpl.name}: Schaltertext in einem Element ({_lab.split('name=')[-1][:40]})")
pruefe("schalter-text" in (BASE / "app" / "static" / "stil.css").read_text(encoding="utf-8"),
       "stil.css: der Schaltertext darf umbrechen")
pruefe((BASE / "sql" / "opera" / "anzahlungscodes.sql").exists()
       and ":anzahlung_status" in _sql_ohne_kommentar("anzahlungscodes.sql")
       and "zahlungsart" in _sql_ohne_kommentar("anzahlungscodes.sql"),
       "OE3: die Abfrage zum Nachsehen liegt bereit und trennt die Zahlungsarten ab")
pruefe("/einrichtung/anzahlungen" in
       (BASE / "app" / "templates" / "konfiguration.html").read_text(encoding="utf-8"),
       "OE3: die Konfiguration verweist auf die Einrichtungsseite")

# --- xml_build --------------------------------------------------------------
_neg = json.loads(json.dumps(rechnung))
_neg["lines"] = [{"itemname": "Menge negativ", "itemcode": "1", "invoicedquantity": -1,
                  "lineextensionamountnet": 50.00, "lineextensionamount": 59.50,
                  "classifiedtaxcategoryid": "S", "classifiedtaxcategorypercent": 19}]
_neg["tax_breakdown"] = [{"taxcategorypercent": 19, "taxcategoryid": "S", "taxableamount": 50.00, "taxamount": 9.50}]
_neg["totals"] = {"invoicenet": 50.00, "invoicegross": 59.50, "invoicetaxtotal": 9.50}
_neg["kontrolle"] = {"kopf_netto": 50.00, "kopf_brutto": 59.50, "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0}
_neg["header"]["payableamount"] = 59.50
_nx = xml_build.bauen(_neg).decode()
pruefe(_betrag(_nx, "PriceAmount") == 50.00 and "<cbc:InvoicedQuantity unitCode=\"C62\">1<" in _nx,
       f"B14: negative Menge bei positivem Betrag ergibt Menge 1 zu 50,00 ({_betrag(_nx, 'PriceAmount')})")
_neg300 = json.loads(json.dumps(_neg))
_neg300["lines"][0].update(invoicedquantity=-300, lineextensionamountnet=10.01, lineextensionamount=11.91)
_neg300["tax_breakdown"][0].update(taxableamount=10.01, taxamount=1.90)
_neg300["totals"] = {"invoicenet": 10.01, "invoicegross": 11.91}
_neg300["kontrolle"].update(kopf_netto=10.01, kopf_brutto=11.91)
_n3 = xml_build.bauen(_neg300).decode()
pruefe("-" not in (_re.search(r"<cbc:BaseQuantity[^>]*>([^<]*)<", _n3) or [None, "x"])[1],
       "B14: auch die Bezugsmenge ist nie negativ")
_steuer = json.loads(json.dumps(rechnung))
_steuer["header"]["customername"] = "Meyer\x0c GmbH\x00"
pruefe(xml_build._leer_statt_none("Meyer\x0c GmbH\x00") == "Meyer GmbH",
       "B25: Steuerzeichen werden aus dem Wert entfernt")
try:
    _sx = xml_build.bauen(_steuer).decode()
    pruefe("\x0c" not in _sx and "\x00" not in _sx and "Meyer GmbH" in _sx,
           "B25: Steuerzeichen aus OPERA machen die Rechnung nicht unbaubar")
except Exception as _e:
    pruefe(False, f"B25: Steuerzeichen aus OPERA machen die Rechnung nicht unbaubar ({_e})")
_pre = json.loads(json.dumps(rechnung))
_pre["header"]["prepaidamount"] = -10.00
_px = xml_build.bauen(_pre).decode()
pruefe(_betrag(_px, "PrepaidAmount") == -10.00, "B24: eine negative Anzahlung wird ausgewiesen")
# BR-DE-6/BR-DE-7: Telefon und E-Mail des Hauses sind Pflicht. Ohne sie lehnt
# der KoSIT-Validator ab — gesehen an vier selbst gebauten Grenzfaellen, deren
# Vorpruefung "sauber" meldete.
for _feld, _regel in (("suppliercontacttelephone", "BR-DE-6"), ("suppliercontactelectronicmail", "BR-DE-7")):
    _ohne = json.loads(json.dumps(rechnung))
    _ohne["header"][_feld] = ""
    pruefe(any(_regel in h for h in xml_build.pruefsummen(_ohne)),
           f"{_regel}: fehlendes Pflichtfeld des Hauses faellt in der Vorpruefung auf ({_feld})")
_void = json.loads(json.dumps(rechnung))
_void["header"].update(beleg_status="VOID", document_type="INVOICE")
pruefe(any("storniert" in h for h in xml_build.pruefsummen(_void)), "B7: ein stornierter Beleg wird nicht versendet")
# Seit 30.10.2026: Jeder gueltige Beleg ist eine Rechnung, gleich welcher
# Belegart (docs/16). Die Vorausrechnung geht hinaus; gesperrt bleiben Kopie,
# interne Umbuchung und ein Anzahlungsbeleg, den opera.rechnung nicht als
# solchen erkannt hat.
_adv = json.loads(json.dumps(rechnung))
_adv["header"].update(beleg_status="OK", document_type="ADVANCE INVOICE")
pruefe(not any("storniert" in h or "Endrechnung" in h or "COPY" in h
               for h in xml_build.pruefsummen(_adv)),
       f"eine Vorausrechnung (Status OK) geht als Rechnung hinaus ({xml_build.pruefsummen(_adv)})")
_kop = json.loads(json.dumps(rechnung))
_kop["header"].update(beleg_status="DEPOSIT", document_type="COPY OF INVOICE", ist_anzahlungsbeleg=True)
pruefe(not any("COPY OF INVOICE" in h for h in xml_build.pruefsummen(_kop)),
       "eine 'COPY OF INVOICE' ist eine Anzahlungsrechnung, die Vorpruefung sperrt sie nicht")
pruefe(ablauf.HINWEIS_COPY_OF_INVOICE in ablauf.belegart_gruende(
           cfg, {"beleg_status": "DEPOSIT", "document_type": "COPY OF INVOICE", "fiscal_bill_no": "9003"}),
       "aber sie geht nie automatisch hinaus, sondern immer in die Sichtpruefung")
_int = json.loads(json.dumps(rechnung))
_int["header"].update(beleg_status="OK", folio_type="INTERNAL")
pruefe(any("interne Umbuchung" in h for h in xml_build.pruefsummen(_int)),
       "eine interne Umbuchung wird nicht versendet")
_dep = json.loads(json.dumps(rechnung))
_dep["header"].update(beleg_status="DEPOSIT", document_type="INVOICE")
pruefe(any("Status „DEPOSIT“" in h for h in xml_build.pruefsummen(_dep)),
       "ein Anzahlungsbeleg ohne Kennzeichen aus opera.rechnung wird gesperrt")
_dep["header"].update(ist_anzahlungsbeleg=True)
pruefe(not any("Status" in h for h in xml_build.pruefsummen(_dep)),
       "als Anzahlungsrechnung erkannt geht er hinaus")
_kb = json.loads(json.dumps(rechnung))
_kb["tax_kopf"] = [{"taxcategorypercent": 7, "taxableamount": 3094.04},
                   {"taxcategorypercent": 19, "taxableamount": 113.40},
                   {"taxcategorypercent": 0, "taxableamount": 243.00}]
pruefe(xml_build.pruefsummen(_kb) == [], f"B46: der Rechnungskopf bestaetigt die Steuergruppen ({xml_build.pruefsummen(_kb)})")
_kb["tax_kopf"] = [{"taxcategorypercent": 7, "taxableamount": 3000.00},
                   {"taxcategorypercent": 19, "taxableamount": 207.44},
                   {"taxcategorypercent": 0, "taxableamount": 243.00}]
pruefe(any("Rechnungskopf" in h for h in xml_build.pruefsummen(_kb)),
       "B46: weicht der Kopf bei einem Satz ab, faellt es auf")
# Fuehrte der Kopf die Saetze in einer anderen Einheit (0.19 statt 19), passte
# KEIN Satz zusammen — die Gegenprobe wuerde dann jede Rechnung sperren. In dem
# Fall bleibt sie aus; die uebrigen Pruefungen laufen weiter.
_kb2 = json.loads(json.dumps(rechnung))
_kb2["tax_kopf"] = [{"taxcategorypercent": 0.07, "taxableamount": 3094.04},
                    {"taxcategorypercent": 0.19, "taxableamount": 113.40},
                    {"taxcategorypercent": 0, "taxableamount": 243.00}]
pruefe(xml_build.pruefsummen(_kb2) == [],
       f"B46: eine andere Einheit im Kopf sperrt nicht jede Rechnung ({xml_build.pruefsummen(_kb2)})")
_kb3 = json.loads(json.dumps(_kb2))
_kb3["totals"]["invoicegross"] = 0.0
_kb3["lines"] = []
_kb3["tax_breakdown"] = []
_kb3["kontrolle"] = {"kopf_netto": 0.0, "kopf_brutto": 0.0, "anzahlung_netto": 0.0, "anzahlung_brutto": 0.0}
pruefe(any("Nullbeleg" in h for h in xml_build.pruefsummen(_kb3)),
       "und die Pruefungen danach laufen trotzdem")

# --- C: Zeitraum aus den Buchungstagen, Kopfgast bei Gruppen -----------------
_cz = [dict(_buchung(1, "1000", "Ü", 100.0, 7, gast=1, zimmer="1", gastname="A", von="2025-01-01", bis="2026-12-31"),
            leistungsdatum="2026-09-07"),
       dict(_buchung(2, "1000", "Ü", 100.0, 7, gast=1, zimmer="1", gastname="A", von="2025-01-01", bis="2026-12-31"),
            leistungsdatum="2026-09-08")]
_czb = opera.positionen_buendeln(_cz, "C")[0]
pruefe((_czb["zeitraum_beginn"], _czb["zeitraum_ende"]) == ("2026-09-07", "2026-09-08"),
       f"B33: der Positionszeitraum sind die berechneten Tage, nicht der Aufenthalt ({_czb.get('zeitraum_beginn')})")
_echt_r5, _echt_e5 = opera.rechnung, opera.empfaenger
_grp = json.loads(json.dumps(_gruppe))
_grp["header"].update(gastname="Musterfrau, Lena", note="Gast: Musterfrau", gastzeile_text="Gast: Musterfrau")
opera.rechnung = lambda cfg, bill_no: json.loads(json.dumps(_grp))
opera.empfaenger = lambda bill_no: []
store.rechnung_anlegen({"bill_no": 1399002, "resort": "IHRHAUS", "kunde": "G"}, 0)
try:
    store.setzen(1399002, positionen="C")
    _gd = ablauf.rechnungsdaten(cfg, 1399002)
    pruefe(not _gd["header"].get("gastname") and not _gd["header"].get("note"),
           "B33: eine Gruppenrechnung nennt am Kopf nicht nur den Gast der Kopfreservierung")
    store.setzen(1399002, positionen="B")
    pruefe(ablauf.rechnungsdaten(cfg, 1399002)["header"].get("gastname") == "Musterfrau, Lena",
           "B33: zusammengefasst bleibt der Gast am Kopf")
finally:
    opera.rechnung, opera.empfaenger = _echt_r5, _echt_e5
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 1399002")

# --- Einlesen: Gruende bleiben, Nullkopf mit Anzahlung ------------------------
_echt_k6, _echt_e6 = opera.kandidaten, opera.empfaenger
_kand = [
    {"bill_no": 960001, "issuedate": "2026-09-01", "total_gross": 300.0, "total_net": 260.0,
     "company_name": "Meyer AG", "payee_name": "Schulz", "empfaenger_typ": "D", "empfaenger_land": "DE",
     "firmenbezug": "RESERVIERUNG", "invoice_no": "1"},
    {"bill_no": 960002, "issuedate": "2026-09-01", "total_gross": 0.0, "total_net": 0.0,
     "company_name": "Vorkasse GmbH", "empfaenger_typ": "COMPANY", "empfaenger_land": "DE",
     "firmenbezug": "EMPFAENGER", "invoice_no": "2", "ohne_anzahlung": "N"},
]
_adr = {"960001": []}
opera.kandidaten = lambda cfg, tage=None: _kand
opera.empfaenger = lambda bill_no: [] if _adr.get(str(bill_no)) == [] else [{"email": "rechnung@firma.example"}]
_ecfg = json.loads(json.dumps(cfg))
_ecfg["automatik"]["empfaenger_automatisch"] = True
try:
    ablauf.einlesen(_ecfg)
    _r1 = store.rechnung(960001)
    pruefe("Reservierung" in (_r1["fehler"] or "") and "E-Mail-Adresse" in (_r1["fehler"] or ""),
           f"B1: beide Pruefgruende bleiben stehen ({_r1['fehler']})")
    _adr["960001"] = None                          # Adresse inzwischen gepflegt
    ablauf.einlesen(_ecfg)
    _r1 = store.rechnung(960001)
    pruefe(_r1["status"] == "pruefung" and "Reservierung" in (_r1["fehler"] or ""),
           f"B1: die gepflegte Adresse gibt den Beleg NICHT frei ({_r1['status']}: {_r1['fehler']})")
    _r2 = store.rechnung(960002)
    pruefe(_r2["status"] == "pruefung", f"B10: Kopf 0,00 mit Anzahlungen kommt in die Pruefung ({_r2['status']})")
    pruefe(_r1.get("kunde") == "Meyer AG", "B38: der Kunde steht in der Liste")
finally:
    opera.kandidaten, opera.empfaenger = _echt_k6, _echt_e6
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no IN (960001, 960002)")

# --- Aufnehmen: Belegart -----------------------------------------------------
# Eine Vorausrechnung ist eine Rechnung — sie bekommt keinen Pruefgrund mehr
# wegen ihrer Belegart. Eine Kopie, ein stornierter Beleg und ein Beleg ohne
# TSE-Nummer dagegen schon.
_echt_s7, _echt_e7 = opera.suchen, opera.empfaenger
_such7 = {"bill_no": 960003, "invoice_no": "3", "issuedate": "2026-09-01",
          "document_type": "ADVANCE INVOICE", "beleg_status": "OK", "fiscal_bill_no": "900000001",
          "total_net": 100.0, "total_gross": 119.0, "kunde": "Firma",
          "empfaenger_typ": "COMPANY", "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER"}
opera.suchen = lambda cfg, begriff: [dict(_such7)]
opera.empfaenger = lambda bill_no: [{"email": "rechnung@firma.example"}]
try:
    ablauf.aufnehmen(_ecfg, 960003)
    _r3 = store.rechnung(960003)
    pruefe("Belegart" not in (_r3["fehler"] or "") and "Dokumentart" not in (_r3["fehler"] or "")
           and "TSE" not in (_r3["fehler"] or ""),
           f"B11: eine Vorausrechnung aus der Suche hat keinen Pruefgrund wegen ihrer Art ({_r3['fehler']})")
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960003")
    _such7.update(document_type="COPY OF INVOICE", beleg_status="DEPOSIT", fiscal_bill_no=None)
    _tse_vorher = ablauf._tse_im_haus
    ablauf._tse_im_haus = True        # das Einlesen hat TSE-Nummern gesehen
    ablauf.aufnehmen(_ecfg, 960003)
    ablauf._tse_im_haus = _tse_vorher
    _r3 = store.rechnung(960003)
    pruefe(_r3["status"] == "pruefung" and "COPY OF INVOICE" in (_r3["fehler"] or "")
           and "TSE-Nummer" in (_r3["fehler"] or ""),
           f"eine Kopie ohne TSE-Nummer aus der Suche kommt mit beiden Gruenden in die Pruefung ({_r3['fehler']})")
finally:
    opera.suchen, opera.empfaenger = _echt_s7, _echt_e7
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960003")

# --- Belegart beim Einlesen ---------------------------------------------------
_bcfg = json.loads(json.dumps(_ecfg))
pruefe(ablauf.belegart_gruende(_bcfg, {"beleg_status": "OK", "document_type": "INTERIM INVOICE",
                                       "fiscal_bill_no": "9001"}) == [],
       "eine Zwischenrechnung mit TSE-Nummer ist eine Rechnung")
pruefe(ablauf.belegart_gruende(_bcfg, {"beleg_status": "DEPOSIT", "document_type": "INVOICE",
                                       "fiscal_bill_no": "9002"}) == [],
       "ein Anzahlungsbeleg mit TSE-Nummer ist eine Rechnung")
pruefe(any("VOID" in g for g in ablauf.belegart_gruende(_bcfg, {"beleg_status": "VOID"})),
       "ein stornierter Beleg nicht")
pruefe(ablauf.belegart_gruende(_bcfg, {"beleg_status": "OK", "fiscal_bill_no": None},
                               tse_im_haus=False) == [],
       "in einem Haus ohne TSE ist eine fehlende TSE-Nummer kein Befund")
pruefe(any("TSE" in g for g in ablauf.belegart_gruende(_bcfg, {"beleg_status": "OK", "fiscal_bill_no": ""})),
       "in einem Haus mit TSE schon")
_liste_sql = (BASE / "sql" / "opera" / "invoice_list.sql").read_text(encoding="utf-8")
_liste_ohne_k = "\n".join(z.split("--")[0] for z in _liste_sql.splitlines())
pruefe("document_type   = 'INVOICE'" not in _liste_ohne_k and ":anzahlung_status" in _liste_ohne_k
       and "'COPY OF INVOICE'" not in _liste_ohne_k,
       "invoice_list.sql waehlt nicht nach Belegart, nimmt Anzahlungsbelege und auch 'COPY OF INVOICE'")

# Aeltere OPERA ohne FOLIO$_TAX.DOCUMENT_TYPE / COMPANY_NAME: Die Abfragen
# laufen mit Ersatz (docs/16_OPERA_OHNE_DOCUMENT_TYPE.md).
_beide = frozenset({"DOCUMENT_TYPE", "COMPANY_NAME"})
_alt_sp = {}
for _p in sorted((BASE / "sql" / "opera").glob("*.sql")):
    _roh = _p.read_text(encoding="utf-8").replace("@SCHEMA@", "OPERA")
    _neu = opera.ohne_spalten(_roh, _beide, "OPERA")
    _ohne_k = "\n".join(z.split("--")[0] for z in _neu.splitlines())
    _alias = {a.lower() for a in opera._FOLIO_ALIAS.findall(_ohne_k)}
    _rest = [m.group(0) for m in _re0.finditer(r"(?i)\b(\w+)\.(document_type|company_name)\b", _ohne_k)
             if m.group(1).lower() in _alias]
    _alt_sp[_p.name] = (_roh, _neu, _rest)
pruefe(all(not r for _, _, r in _alt_sp.values()),
       "ohne die Spalten nennt keine Abfrage mehr FOLIO$_TAX.DOCUMENT_TYPE oder COMPANY_NAME: "
       + str({k: r for k, (_, _, r) in _alt_sp.items() if r}))
pruefe(all(opera.ohne_spalten(r, frozenset(), "OPERA") == r for r, _, _ in _alt_sp.values()),
       "mit beiden Spalten bleibt jede Abfrage unveraendert")
_gb = _alt_sp["invoice_gutschrift_bezug.sql"][1]
_gb_ohne_k = "\n".join(z.split("--")[0] for z in _alt_sp["invoice_gutschrift_bezug.sql"][0].splitlines())
pruefe("o.status        = 'OK'" in _gb and "document_type" not in _gb_ohne_k.lower(),
       "Gutschrift-Bezug filtert nicht nach Belegart (auch Voraus- und Zwischenrechnungen), "
       "nur nach Status")
_fol = _alt_sp["invoice_folio.sql"][1]
pruefe("CAST(NULL" not in _fol and "ORDER BY" in _fol and "f.folio_no DESC" in _fol,
       "Folio-Wahl ohne DOCUMENT_TYPE: das Kriterium faellt ganz weg, statt tot stehen zu bleiben")
_kopf_alt = _alt_sp["invoice_header.sql"][1]
pruefe("OPERA.name_reservation nr WHERE nr.resv_name_id = f.resv_name_id" in _kopf_alt
       and "CAST(NULL AS VARCHAR2(40)) " in _kopf_alt and "AS document_type" in _kopf_alt,
       "Kopf ohne die Spalten: Firma aus der Reservierung, Belegart leer, Spaltenname bleibt")
_nur_dt = opera.ohne_spalten(_alt_sp["invoice_list.sql"][0], frozenset({"DOCUMENT_TYPE"}), "OPERA")
pruefe("f.company_name" in _nur_dt and "f.document_type" not in _nur_dt,
       "fehlt nur DOCUMENT_TYPE, bleibt COMPANY_NAME die echte Spalte")
for _f in _alt_sp:
    if "@SPALTE@" in _alt_sp[_f][0]:
        continue
    pruefe(opera._bindnamen(_alt_sp[_f][1]) == opera._bindnamen(_alt_sp[_f][0]),
           f"{_f}: der Ersatz aendert die Bindvariablen nicht")

_db_vorher_sp = opera.db.abfrage
_gefragt_sp = []
def _katalog(spalten):
    def _f(sql, parameter=None):
        _gefragt_sp.append((sql, parameter))
        return [{"column_name": s} for s in spalten]
    return _f
opera._spaltenstand.clear()
opera.db.abfrage = _katalog(["BILL_NO", "STATUS", "RESV_NAME_ID"])
pruefe(opera.fehlende_spalten(_bcfg) == _beide, "Katalog ohne die Spalten: beide fehlen")
opera.fehlende_spalten(_bcfg)
pruefe(len(_gefragt_sp) == 1 and "all_tab_columns" in _gefragt_sp[0][0]
       and _gefragt_sp[0][1] == {"besitzer": opera._schema(_bcfg).upper()},
       "der Katalog wird einmal je Verbindung gefragt, mit dem Schema als Besitzer")
opera._spaltenstand.clear()
opera.db.abfrage = _katalog(["BILL_NO", "DOCUMENT_TYPE", "COMPANY_NAME"])
pruefe(opera.fehlende_spalten(_bcfg) == frozenset(), "Katalog mit den Spalten: nichts fehlt")
opera._spaltenstand.clear()
opera.db.abfrage = _katalog([])
pruefe(opera.fehlende_spalten(_bcfg) == frozenset(),
       "Katalog kennt die Tabelle nicht: kein Ersatz, ein echter Fehler bleibt sichtbar")
_gefragt_sp.clear()
pruefe(opera._umschreiben("SELECT 1 FROM dual") == "SELECT 1 FROM dual" and not _gefragt_sp,
       "eine Abfrage ohne die Spalten fragt den Katalog nicht")
opera._spaltenstand.clear()
opera.db.abfrage = _db_vorher_sp
pruefe(opera.db.umschreiben is opera._umschreiben, "der Haken in db.abfrage ist gesetzt")

_echt_k9, _echt_e9 = opera.kandidaten, opera.empfaenger
from datetime import date as _d9, timedelta as _tdd9
_morgen9 = (_d9.today() + _tdd9(days=1)).isoformat()
_gestern9 = (_d9.today() - _tdd9(days=1)).isoformat()
_kand9 = [{"bill_no": 960030, "issuedate": _morgen9, "total_net": 100.0, "total_gross": 119.0,
           "beleg_status": "OK", "document_type": "ADVANCE INVOICE", "fiscal_bill_no": "900001",
           "company_name": "Voraus GmbH", "name_id": 1, "empfaenger_typ": "COMPANY",
           "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER", "ohne_anzahlung": "J"},
          {"bill_no": 960031, "issuedate": _morgen9, "total_net": 100.0, "total_gross": 119.0,
           "beleg_status": "DEPOSIT", "document_type": "INVOICE", "fiscal_bill_no": None,
           "company_name": "Anzahlung GmbH", "name_id": 2, "empfaenger_typ": "COMPANY",
           "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER", "ohne_anzahlung": "J"},
          {"bill_no": 960032, "issuedate": _gestern9, "total_net": 100.0, "total_gross": 119.0,
           "beleg_status": "OK", "document_type": "ADVANCE INVOICE", "fiscal_bill_no": "900003",
           "company_name": "Alt GmbH", "name_id": 3, "empfaenger_typ": "COMPANY",
           "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER", "ohne_anzahlung": "J"},
          {"bill_no": 960033, "issuedate": _gestern9, "total_net": 100.0, "total_gross": 119.0,
           "beleg_status": "OK", "document_type": "INVOICE", "fiscal_bill_no": "900004",
           "company_name": "End GmbH", "name_id": 4, "empfaenger_typ": "COMPANY",
           "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER", "ohne_anzahlung": "J"}]
opera.kandidaten = lambda cfg, tage=None: [dict(k) for k in _kand9]
opera.empfaenger = lambda bill_no: [{"email": "rechnung@firma.example"}]
try:
    ablauf.einlesen(_bcfg)
    _v, _a = store.rechnung(960030), store.rechnung(960031)
    pruefe(_v and _v["status"] != "pruefung",
           f"eingelesene Vorausrechnung mit TSE-Nummer laeuft normal ({_v and _v['status']}: {_v and _v['fehler']})")
    pruefe(_a and _a["status"] == "pruefung" and "TSE-Nummer" in (_a["fehler"] or ""),
           f"ein Beleg ohne TSE-Nummer in einem Haus mit TSE kommt in die Pruefung ({_a and _a['fehler']})")
    _alt, _end = store.rechnung(960032), store.rechnung(960033)
    pruefe(_alt["status"] == "pruefung" and "vor der Umstellung" in (_alt["fehler"] or ""),
           f"eine Vorausrechnung von vor der Umstellung geht nicht automatisch hinaus ({_alt['fehler']})")
    pruefe("Umstellung" not in (_end["fehler"] or ""),
           "eine Endrechnung von vor der Umstellung laeuft wie bisher")
    # Die TSE-Nummer kommt nach: Hinweis weg, zurueck aus der Sichtpruefung.
    _kand9[1]["fiscal_bill_no"] = "900002"
    ablauf.einlesen(_bcfg)
    _a = store.rechnung(960031)
    pruefe(_a["status"] == "neu" and "TSE" not in (_a["fehler"] or ""),
           f"kommt die TSE-Nummer nach, faellt der Hinweis weg und der Beleg laeuft ({_a['status']}: {_a['fehler']})")
finally:
    opera.kandidaten, opera.empfaenger = _echt_k9, _echt_e9
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no IN (960030, 960031, 960032, 960033)")

# Aeltere OPERA ohne DOCUMENT_TYPE: Dort gilt jeder Beleg als "neue Belegart".
# Eine frische Rechnung von HEUTE, eingelesen nach dem ersten Lauf, ist kein
# Altbestand — vorher bekam sie den Hinweis "vor der Umstellung", wenn heute
# auch der Tag der Umstellung war.
_heute9 = _d9.today().isoformat()
_kand9[:] = [{"bill_no": 960034, "issuedate": _heute9, "total_net": 10.0, "total_gross": 11.9,
              "beleg_status": "OK", "document_type": None, "fiscal_bill_no": "900005",
              "company_name": "Frisch GmbH", "name_id": 5, "empfaenger_typ": "COMPANY",
              "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER", "ohne_anzahlung": "J"}]
opera.kandidaten = lambda cfg, tage=None: [dict(k) for k in _kand9]
opera.empfaenger = lambda bill_no: [{"email": "rechnung@firma.example"}]
_umst_vorher = store.erste_aktion(ablauf.UMSTELLUNG_BELEGARTEN)
try:
    # Den Tag der Umstellung auf heute legen, als waere der erste Lauf heute frueh gewesen.
    with store.verbindung() as con:
        con.execute("UPDATE protokoll SET zeit = ? WHERE aktion = ?",
                    (_heute9 + "T00:00:01", ablauf.UMSTELLUNG_BELEGARTEN))
    store.protokoll("einlesen", "erster Lauf (Test)")
    ablauf.einlesen(_bcfg)
    _fr = store.rechnung(960034)
    pruefe(_fr and "Umstellung" not in (_fr["fehler"] or ""),
           f"aeltere OPERA: eine frische Rechnung vom Tag der Umstellung ist kein Altbestand ({_fr and _fr['fehler']})")
    # Und was der Fehler schon markiert hat, wird beim naechsten Einlesen aufgeraeumt.
    store.setzen(960034, status="pruefung", fehler=ablauf.HINWEIS_VOR_UMSTELLUNG)
    ablauf.einlesen(_bcfg)
    _fr = store.rechnung(960034)
    pruefe(_fr["status"] == "neu" and "Umstellung" not in (_fr["fehler"] or ""),
           f"falsch markierte frische Rechnungen gehen zurueck auf neu ({_fr['status']}: {_fr['fehler']})")
    # Altbestand des ersten Laufs behaelt den Hinweis.
    store.setzen(960034, status="pruefung", fehler=ablauf.HINWEIS_VOR_UMSTELLUNG,
                 zuerst_gesehen=_heute9 + "T00:00:02")
    ablauf.vor_umstellung_aufraeumen(_heute9 + "T00:00:01")
    pruefe(store.rechnung(960034)["status"] == "pruefung",
           "was der erste Lauf vorfand, behaelt den Hinweis")
finally:
    opera.kandidaten, opera.empfaenger = _echt_k9, _echt_e9
    if _umst_vorher:
        with store.verbindung() as con:
            con.execute("UPDATE protokoll SET zeit = ? WHERE aktion = ?",
                        (_umst_vorher, ablauf.UMSTELLUNG_BELEGARTEN))
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960034")

# Der Text passt zur Lage. Ohne DOCUMENT_TYPE behauptete er eine Voraus-,
# Zwischen- oder Anzahlungsrechnung auch an gewoehnlichen Endrechnungen.
_ac = {"property": {}, "auswahl": {}}
pruefe(ablauf.hinweis_vor_umstellung(_ac, {"beleg_status": "OK", "document_type": "PROFORMA"}, True)
       == ablauf.HINWEIS_VOR_UMSTELLUNG, "Belegart bekannt: Text wie bisher")
pruefe(ablauf.hinweis_vor_umstellung(_ac, {"beleg_status": "OK", "document_type": None}, False)
       == ablauf.HINWEIS_VOR_ERSTEM_EINLESEN
       and "Voraus" not in ablauf.HINWEIS_VOR_ERSTEM_EINLESEN,
       "Belegart unbekannt: Beleg von vor dem ersten Einlesen, ohne Voraus/Zwischen zu behaupten")
pruefe(ablauf.hinweis_vor_umstellung(_ac, {"beleg_status": "DEPOSIT", "document_type": None}, False)
       == ablauf.HINWEIS_ANZAHLUNG_VOR_ERSTEM, "Belegart unbekannt, Status DEPOSIT: Anzahlungsrechnung")
pruefe(ablauf.belegart_bekannt([{"document_type": "INVOICE"}, {"document_type": None}])
       and not ablauf.belegart_bekannt([{"document_type": None}, {}]),
       "Belegart gilt als bekannt, sobald ein Beleg sie traegt")
# Erstlauf in einer OPERA ohne DOCUMENT_TYPE, und Umschreiben alter Texte
_gestern_a = (_d9.today() - _tdd9(days=3)).isoformat()
_kand9[:] = [{"bill_no": 960040, "issuedate": _gestern_a, "total_net": 100.0, "total_gross": 107.0,
              "beleg_status": "OK", "document_type": None, "fiscal_bill_no": "900040",
              "company_name": "Alt GmbH", "name_id": 6, "empfaenger_typ": "COMPANY",
              "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER", "ohne_anzahlung": "J"},
             {"bill_no": 960041, "issuedate": _gestern_a, "total_net": 50.0, "total_gross": 53.5,
              "beleg_status": "DEPOSIT", "document_type": None, "fiscal_bill_no": "900041",
              "company_name": "Alt GmbH", "name_id": 6, "empfaenger_typ": "COMPANY",
              "empfaenger_land": "DE", "firmenbezug": "EMPFAENGER", "ohne_anzahlung": "J"}]
opera.kandidaten = lambda cfg, tage=None: [dict(k) for k in _kand9]
opera.empfaenger = lambda bill_no: [{"email": "rechnung@firma.example"}]
try:
    ablauf.einlesen(_bcfg)
    _e40, _e41 = store.rechnung(960040), store.rechnung(960041)
    pruefe(_e40["status"] == "pruefung" and ablauf.HINWEIS_VOR_ERSTEM_EINLESEN in (_e40["fehler"] or "")
           and "Voraus" not in (_e40["fehler"] or ""),
           f"aeltere OPERA: Altbeleg mit ehrlichem Text in der Sichtpruefung ({_e40['fehler']})")
    pruefe(ablauf.HINWEIS_ANZAHLUNG_VOR_ERSTEM in (_e41["fehler"] or ""),
           f"aeltere OPERA: Anzahlungsbeleg als Anzahlungsrechnung benannt ({_e41['fehler']})")
    # Alte Texte, wie sie bis 1.4.0 gesetzt wurden, werden umgestellt —
    # andere Gruende daneben bleiben stehen.
    store.setzen(960040, status="pruefung",
                 fehler=ablauf.hinweis_dazu("Firma hängt an der Reservierung", ablauf.HINWEIS_VOR_UMSTELLUNG))
    store.setzen(960041, status="pruefung", fehler=ablauf.HINWEIS_VOR_UMSTELLUNG)
    ablauf.einlesen(_bcfg)
    _e40, _e41 = store.rechnung(960040), store.rechnung(960041)
    pruefe(ablauf.HINWEIS_VOR_ERSTEM_EINLESEN in _e40["fehler"] and ablauf.HINWEIS_VOR_UMSTELLUNG not in _e40["fehler"]
           and "Firma hängt an der Reservierung" in _e40["fehler"] and _e40["status"] == "pruefung",
           f"alter Text wird umgestellt, der andere Grund bleibt ({_e40['fehler']})")
    pruefe(_e41["fehler"] == ablauf.HINWEIS_ANZAHLUNG_VOR_ERSTEM,
           f"alter Text am Anzahlungsbeleg wird zur Anzahlungsrechnung ({_e41['fehler']})")
    # Mit bekannter Belegart bleibt der bisherige Text unangetastet.
    pruefe(ablauf.vor_umstellung_texte_angleichen(_ac, [{"bill_no": 960041, "document_type": "INVOICE"}], True) == 0,
           "bei bekannter Belegart wird nichts umgestellt")
finally:
    opera.kandidaten, opera.empfaenger = _echt_k9, _echt_e9
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no IN (960040, 960041)")

# --- Leistungszeitraum eines PM-Kontos ----------------------------------------
_pm = {"startdate": "2026-01-01", "enddate": "2026-12-31", "pseudozimmer": "Y"}
opera.rechnungszeitraum_erweitern(_pm, [{"zeitraum_beginn": "2026-10-20", "zeitraum_ende": "2026-10-23"},
                                        {"zeitraum_beginn": "2026-10-25", "zeitraum_ende": "2026-10-26"}])
pruefe((_pm["startdate"], _pm["enddate"]) == ("2026-10-20", "2026-10-26"),
       f"PM-Konto: der Leistungszeitraum kommt aus den Positionen, nicht aus der Jahresreservierung ({_pm})")
# Positionsart A/B: dort gibt es nur leistung_von/bis, kein zeitraum_beginn.
_pmb = {"startdate": "2026-01-01", "enddate": "2026-12-31", "pseudozimmer": "Y"}
opera.rechnungszeitraum_erweitern(_pmb, [{"leistung_von": "2026-10-20", "leistung_bis": "2026-10-21"},
                                         {"leistung_von": "2026-10-22", "leistung_bis": "2026-10-22"}])
pruefe((_pmb["startdate"], _pmb["enddate"]) == ("2026-10-20", "2026-10-22"),
       f"PM-Konto auch ohne Gastzuordnung (Art A/B): Zeitraum aus den Leistungstagen ({_pmb})")
_nor = {"startdate": "2026-10-21", "enddate": "2026-10-24"}
opera.rechnungszeitraum(_nor, [{"zeitraum_beginn": "2026-10-21", "zeitraum_ende": "2026-10-22"}])
pruefe((_nor["startdate"], _nor["enddate"]) == ("2026-10-21", "2026-10-22"),
       "seit 1.5.5 auch beim normalen Zimmer: Leistungstage statt Aufenthalt")

# --- Nachpruefung nach dem Versand ----------------------------------------------
from datetime import datetime as _dt9, timedelta as _td9
_jetzt9 = _dt9.now().isoformat(timespec="seconds")
for _nr9, _name9, _brutto9 in ((960040, 11, 288.02), (960041, 12, 100.0), (960042, 13, 50.0)):
    store.rechnung_anlegen({"bill_no": _nr9, "resort": "IHRHAUS", "kunde": f"Kunde {_nr9}",
                            "total_gross": _brutto9, "city_ledger": 0.0, "name_id": _name9,
                            "firmenbezug": "EMPFAENGER"}, 0)
    store.setzen(_nr9, status="gesendet", gesendet_am=_jetzt9)
store.setzen(960042, gesendet_am=(_dt9.now() - _td9(days=10)).isoformat(timespec="seconds"))
store.rechnung_anlegen({"bill_no": 960043, "resort": "IHRHAUS", "kunde": "Ersatz",
                        "total_gross": 288.02, "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
_heute9 = {960040: {"beleg_status": "VOID", "fiscal_bill_no": None, "total_gross": 0, "name_id": 11,
                    "spaetere_belege": "960043:288.02,960044:12.00"},
           960041: {"beleg_status": "OK", "fiscal_bill_no": "9", "total_gross": 100.0, "name_id": 99,
                    "spaetere_belege": None},
           960042: {"beleg_status": "VOID", "name_id": 13}}
_gefragt9 = []
_echt_np9, _echt_pn9 = opera.nachpruefung, opera.profil_name
opera.nachpruefung = lambda cfg, bill_no: (_gefragt9.append(bill_no), _heute9.get(bill_no))[1]
opera.profil_name = lambda name_id: f"Profil {name_id}"
try:
    _z9 = ablauf.nachpruefen(_bcfg)
    _s40, _s41 = store.rechnung(960040), store.rechnung(960041)
    pruefe(960042 not in _gefragt9, "die Nachpruefung laesst laenger zurueckliegende Versendungen aus")
    pruefe("storniert" in (_s40["nachpruefung"] or "") and "960043" in (_s40["nachpruefung"] or "")
           and "gleichem Betrag" in (_s40["nachpruefung"] or "") and "960044" not in (_s40["nachpruefung"] or ""),
           f"storniert: Aufgabe mit dem Ersatzbeleg gleichen Betrags ({_s40['nachpruefung']})")
    pruefe(_s40["status"] == "gesendet", "die Rechnung bleibt 'gesendet' — sie ist beim Kunden")
    pruefe("Profil 12" in (_s41["nachpruefung"] or "") and "Profil 99" in (_s41["nachpruefung"] or ""),
           f"anderer Rechnungsempfaenger: Aufgabe mit vorher und jetzt ({_s41['nachpruefung']})")
    pruefe(_z9["neu"] == 2 and {r["bill_no"] for r in store.offene_aufgaben()} >= {960040, 960041},
           f"beide stehen in der Aufgabenliste ({_z9})")
    _z9b = ablauf.nachpruefen(_bcfg)
    pruefe(_z9b["neu"] == 0, "ein schon gemeldeter Befund kommt nicht noch einmal")
    # Der Text aendert sich (Ersatzbeleg jetzt gesendet), der Befund nicht.
    store.setzen(960040, nachpruefung_erledigt=store.jetzt())
    store.setzen(960043, status="gesendet")
    _z9c = ablauf.nachpruefen(_bcfg)
    pruefe(_z9c["neu"] == 0 and store.rechnung(960040)["nachpruefung_erledigt"],
           "eine erledigte Aufgabe kommt nicht wieder, nur weil sich der Stand des Ersatzbelegs aendert")
    store.setzen(960040, nachpruefung_erledigt=None)
    store.setzen(960043, status="neu")
    # Vergleichswert ist der Empfaenger beim Versand, nicht der vom Einlesen.
    _vs = dict(store.rechnung(960041), name_id_versand=99)
    pruefe(not [k for k, _ in ablauf.nachpruefung_befunde(_bcfg, _vs, _heute9[960041]) if k.startswith("NAME")],
           "ein vor dem Versand berichtigter Zahler ist kein Befund")
    _heute9[960041] = {"beleg_status": "OK", "name_id": 12}
    pruefe(ablauf.nachpruefung_befunde(_bcfg, store.rechnung(960041), _heute9[960041]) == [],
           "unveraendert: kein Befund")
    pruefe("nicht mehr zu finden" in ablauf.nachpruefung_befunde(_bcfg, _s41, None)[0][1],
           "ein verschwundener Beleg ist ein Befund")
    # Faelligkeit, unabhaengig von der Uhrzeit des Testlaufs: Die Laeufe
    # werden mit festen Zeiten ins Protokoll geschrieben.
    _tag9 = _dt9(2031, 3, 4)
    with store.verbindung() as con:
        con.execute("INSERT INTO protokoll (zeit, aktion, erfolg, text) VALUES (?, 'nachpruefung', 0, 'Test')",
                    (_tag9.replace(hour=6).isoformat(timespec="seconds"),))
    pruefe(not ablauf.nachpruefung_faellig(_tag9.replace(hour=3)),
           "vor dem Ende des Nachtlaufs wird nicht nachgeprueft")
    pruefe(ablauf.nachpruefung_faellig(_tag9.replace(hour=9)),
           "ein fehlgeschlagener Lauf zaehlt nicht als erledigt")
    with store.verbindung() as con:
        con.execute("INSERT INTO protokoll (zeit, aktion, erfolg, text) VALUES (?, ?, 1, 'Test')",
                    (_tag9.replace(hour=3).isoformat(timespec="seconds"), ablauf.NACHPRUEFUNG_LAUF))
    pruefe(ablauf.nachpruefung_faellig(_tag9.replace(hour=9)),
           "ein Lauf von Hand um 3 Uhr ersetzt nicht den nach dem Tagesabschluss")
    with store.verbindung() as con:
        con.execute("INSERT INTO protokoll (zeit, aktion, erfolg, text) VALUES (?, ?, 1, 'Test')",
                    (_tag9.replace(hour=6).isoformat(timespec="seconds"), ablauf.NACHPRUEFUNG_LAUF))
    pruefe(not ablauf.nachpruefung_faellig(_tag9.replace(hour=9)),
           "einmal am Tag: nach dem Lauf ist sie nicht mehr faellig")
    pruefe(ablauf.nachpruefung_faellig((_tag9 + _td9(days=1)).replace(hour=9)),
           "am naechsten Tag wieder")
    with store.verbindung() as con:
        con.execute("DELETE FROM protokoll WHERE zeit LIKE '2031-03-0%'")
    with TestClient(app, client=("127.0.0.1", 50000)) as _k9:
        _k9.post("/login", data={"benutzer": "pruefer", "passwort": "Geheim!123"})
        _l9 = _k9.get("/")
        pruefe("Aufgabe(n) nach dem Versand" in _l9.text and "960040" in _l9.text,
               "die Liste zeigt die Aufgaben nach dem Versand oben")
        _d9 = _k9.get("/rechnung/960040")
        pruefe("Nach dem Versand geändert" in _d9.text and "Als erledigt markieren" in _d9.text,
               "die Detailseite zeigt den Befund mit Knopf")
        _k9.post("/rechnung/960040/nachpruefung_erledigt", follow_redirects=False)
        pruefe(960040 not in {r["bill_no"] for r in store.offene_aufgaben()}
               and store.rechnung(960040)["nachpruefung"],
               "erledigt: aus der Aufgabenliste heraus, der Befund bleibt am Beleg")
        _n9 = _k9.post("/nachpruefen", follow_redirects=False)
        pruefe(_n9.status_code == 303 and "Nachpr" in _n9.headers.get("location", ""),
               "der Knopf 'Versendete jetzt nachprüfen' laeuft")
        from app import automatik as _am9
        _am9._lauf_sperre.acquire()
        try:
            _n9b = _k9.post("/nachpruefen", follow_redirects=False)
        finally:
            _am9._lauf_sperre.release()
        pruefe("Nachpr" not in _n9b.headers.get("location", ""),
               "laeuft gerade ein Durchlauf, startet keine zweite Nachpruefung daneben")
finally:
    opera.nachpruefung, opera.profil_name = _echt_np9, _echt_pn9
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no IN (960040, 960041, 960042, 960043)")
_echt_e8 = opera.empfaenger
opera.empfaenger = lambda bill_no: [{"email": "a@firma.example; b@firma.example"}, {"email": "ok@firma.example"}]
try:
    pruefe([a["email"] for a in ablauf.empfaenger_kandidaten(1)] == ["ok@firma.example"],
           "B19: mehrere Adressen in einem OPERA-Feld werden nicht vorbelegt")
finally:
    opera.empfaenger = _echt_e8

# --- Versenden: Status, Doppelklick, Testlauf, Ergebnis offen ----------------
_gesendet = []
_echt_senden, _echt_rd9 = _mailer.senden, ablauf.rechnungsdaten
ablauf.rechnungsdaten = lambda cfg, bill_no: json.loads(json.dumps(dict(rechnung, positionsart="B")))
_vcfg = json.loads(json.dumps(cfg))
_vcfg["validierung"].update(aktiv=False, pflicht=False)
_vcfg["automatik"]["testlauf"] = False
_vcfg["mail"]["erlaubte_empfaenger"] = []


def _senden_zaehlen(cfg, **k):
    import time as _t
    _t.sleep(0.2)
    _gesendet.append(k["bill_no"])
    return "<id@test>"


_mailer.senden = _senden_zaehlen
store.rechnung_anlegen({"bill_no": 960010, "resort": "IHRHAUS", "kunde": "V", "total_gross": 119.0}, 0)
store.setzen(960010, empfaenger="rechnung@firma.example", status="bereit")
try:
    _faeden = [_threading.Thread(target=lambda: _versuch()) for _ in range(3)]
    _ergebnisse = []

    def _versuch():
        try:
            _ergebnisse.append(ablauf.versenden(_vcfg, 960010, benutzer="k"))
        except Exception as e:
            _ergebnisse.append(type(e).__name__)

    for f in _faeden:
        f.start()
    for f in _faeden:
        f.join()
    pruefe(_gesendet.count(960010) == 1 and _ergebnisse.count("BereitsVersendet") == 2,
           f"B5: drei gleichzeitige Klicks verschicken die Rechnung genau einmal ({_ergebnisse})")
    store.setzen(960010, status="ignoriert")
    try:
        ablauf.versenden(_vcfg, 960010)
        pruefe(False, "B5: eine zurueckgelegte Rechnung wird nicht versendet")
    except ValueError:
        pruefe(_gesendet.count(960010) == 1, "B5: eine zurueckgelegte Rechnung wird nicht versendet")
    # Testlauf
    store.setzen(960010, status="bereit", gesendet_am=None, testlauf_am=None)
    _vcfg["automatik"]["testlauf"] = True
    pruefe(ablauf.versenden(_vcfg, 960010) == "testlauf"
           and store.rechnung(960010)["status"] == "bereit" and store.rechnung(960010)["testlauf_am"],
           "B23: der Testlauf vermerkt den Beleg und laesst den Status")
    pruefe(not [s for s in store.faellige(20, city_ledger=True, testlauf=True) if s["bill_no"] == 960010]
           and [s for s in store.faellige(20, city_ledger=True, testlauf=False) if s["bill_no"] == 960010],
           "B23: im Testlauf wird er nicht erneut genommen, danach schon")
    _vcfg["automatik"]["testlauf"] = False
    # Ergebnis offen: der Mailer bricht unerwartet ab
    _mailer.senden = lambda cfg, **k: (_ for _ in ()).throw(RuntimeError("Verbindung weg nach DATA"))
    try:
        ablauf.versenden(_vcfg, 960010)
    except RuntimeError:
        pass
    _r10 = store.rechnung(960010)
    pruefe(_r10["status"] == "fehler" and ablauf.VERSAND_OFFEN in (_r10["fehler"] or ""),
           f"B47: bricht der Versand unklar ab, steht der Beleg auf 'fehler' mit Vermerk ({_r10['status']})")
    pruefe(not [s for s in store.faellige(20, city_ledger=True) if s["bill_no"] == 960010],
           "B47: und die Automatik nimmt ihn nicht wieder")
    _mailer.senden = lambda cfg, **k: (_ for _ in ()).throw(_mailer.MailFehler("abgelehnt"))
    store.setzen(960010, status="bereit", fehler=None)
    try:
        ablauf.versenden(_vcfg, 960010)
    except _mailer.MailFehler:
        pass
    pruefe(store.rechnung(960010)["status"] == "fehler", "B2: ein abgelehnter Versand steht auf 'fehler'")
    # Blindkopie abgelehnt, Kunde bedient: gesendet — und sichtbar im Protokoll.
    _mailer.senden = lambda cfg, **k: _mailer.Versandergebnis(
        "<id@test>", {"kopie@haus.example": (554, b"5.7.1 Relay access denied")})
    store.setzen(960010, status="bereit", fehler=None)
    ablauf.versenden(_vcfg, 960010)
    _p10 = store.protokoll_lesen(10, 960010)
    pruefe(store.rechnung(960010)["status"] == "gesendet"
           and any("Blindkopie vom Mailserver abgelehnt" in e["text"] and not e["erfolg"]
                   and "Relay access denied" in e["text"] for e in _p10),
           "eine abgelehnte Blindkopie steht als Fehler im Protokoll der Rechnung")
    # xml_erzeugen: Ansehen schreibt nichts, Befund getrennt von Gruenden
    store.setzen(960010, status="pruefung", fehler="Firma an der Reservierung", pruefbefund=None, xml_pfad=None)
    ablauf.xml_erzeugen(_vcfg, 960010, ablegen=False)
    _r11 = store.rechnung(960010)
    pruefe(_r11["fehler"] == "Firma an der Reservierung" and not _r11["xml_pfad"],
           "B7: XML ansehen schreibt nichts")
    ablauf.rechnungsdaten = lambda cfg, bill_no: json.loads(json.dumps(dict(ohne_leitweg, positionsart="B")))
    ablauf.xml_erzeugen(_vcfg, 960010)
    _r11 = store.rechnung(960010)
    pruefe(_r11["fehler"] == "Firma an der Reservierung" and "BR-DE-15" in (_r11["pruefbefund"] or ""),
           "B7: XML erzeugen legt den Befund ab, ohne den Pruefgrund zu ueberschreiben")
    # Befund 20: pflicht ohne aktiv
    ablauf.rechnungsdaten = lambda cfg, bill_no: json.loads(json.dumps(dict(rechnung, positionsart="B")))
    _vcfg["validierung"].update(aktiv=False, pflicht=True)
    _, _, _h20 = ablauf.xml_erzeugen(_vcfg, 960010)
    pruefe(any("Pflicht" in h for h in _h20), "B20: Pflicht wirkt auch bei abgeschalteter Validierung")
    _vcfg["validierung"].update(aktiv=False, pflicht=False)
    # Befund 33: Gruppenrechnung nicht automatisch vor der Datenprobe.
    # Der Schalter wird hier AUSDRUECKLICH gesetzt: Seit die Zuordnung an
    # Daten belegt ist, steht er in der Vorlage auf true — und die Pruefung
    # haette sonst geprueft, wie das Haus gerade eingestellt ist, statt ob
    # die Sperre funktioniert.
    ablauf.rechnungsdaten = lambda cfg, bill_no: json.loads(json.dumps(dict(rechnung, positionsart="C")))
    _mailer.senden = _senden_zaehlen
    _vcfg["property"]["gastzuordnung_bestaetigt"] = False
    store.setzen(960010, status="bereit", fehler=None)
    pruefe(ablauf.versenden(_vcfg, 960010, benutzer="automatik") == "pruefung"
           and store.rechnung(960010)["status"] == "pruefung" and _gesendet.count(960010) == 1,
           "B33: die Automatik schickt eine Rechnung je Gast nicht ohne bestaetigte Zuordnung")
finally:
    _mailer.senden, ablauf.rechnungsdaten = _echt_senden, _echt_rd9
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960010")

# --- Anmeldung ----------------------------------------------------------------
auth.anlegen("wird_geloescht", "Loeschen!123", "verwalten")
_tok = auth.anmelden("wird_geloescht", "Loeschen!123", "127.0.0.1")
pruefe(auth.sitzung(_tok)["rolle"] == "verwalten", "B9: Ausgangslage — Sitzung mit Verwaltungsrecht")
_ud = json.loads(auth.USER_DATEI.read_text(encoding="utf-8"))
_ud["wird_geloescht"]["rolle"] = "ansehen"
_config._schreiben(auth.USER_DATEI, json.dumps(_ud))
pruefe(auth.sitzung(_tok)["rolle"] == "ansehen", "B9: eine Herabstufung wirkt sofort")
auth.loeschen("wird_geloescht")
pruefe(auth.sitzung(_tok) is None, "B9: ein geloeschter Zugang hat keine Sitzung mehr")
pruefe(auth.neu_anlegen("pruefer", "Irgendwas!123", "ansehen") is not None,
       "B35: ein vorhandener Zugang wird nicht still ueberschrieben")
_alle = json.loads(auth.USER_DATEI.read_text(encoding="utf-8"))
_verw = [n for n, d in _alle.items() if d.get("rolle") == "verwalten"]
for _n in _verw[1:]:
    auth.loeschen(_n)
pruefe(auth.loeschen(_verw[0]) is not None, "B35: der letzte Verwalter laesst sich nicht loeschen")
for _n in _verw[1:]:
    auth.anlegen(_n, "Geheim!123", "verwalten")

# --- Validator-Daemon, Datenbank, Konfiguration, Automatik -------------------
_popen_args = []


class _FalscherProzess:
    returncode = 1

    def __init__(self, befehl, **kw):
        _popen_args.append(kw)

    def poll(self):
        return 1


import subprocess as _sp
_echt_popen = _sp.Popen
_sp.Popen = _FalscherProzess
try:
    _val._daemon["gescheitert_bis"] = 0.0
    _z = {"java": "java", "jar": "x.jar", "szenarien": str(BASE / "x" / "scenarios.xml")}
    pruefe(_val._daemon_starten(_z, wartezeit=1) == 0, "B12: ein Daemon, der sofort endet, wird nicht benutzt")
    pruefe(_popen_args and _popen_args[0].get("stdout") == _sp.DEVNULL,
           "B12: die Ausgabe des Daemons geht nicht in eine ungelesene Pipe")
    _val._daemon_starten(_z, wartezeit=1)
    pruefe(len(_popen_args) == 1, "B12: nach einem Fehlstart wird nicht bei jeder Rechnung neu gestartet")
finally:
    _sp.Popen = _echt_popen
    _val._daemon["gescheitert_bis"] = 0.0


class _FalscheVerbindung:
    call_timeout = 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        class _C:
            description = None

            def execute(self, *a):
                pass
        return _C()


class _FalscherPool:
    def __init__(self):
        self.con = _FalscheVerbindung()

    def acquire(self):
        return self.con


_echt_pool = _db._pool
_db._pool = _FalscherPool()
try:
    _db.abfrage("SELECT 1 FROM dual")
    pruefe(_db._pool.con.call_timeout > 0, "B21: jede Oracle-Abfrage hat eine Zeitgrenze")
finally:
    _db._pool = _echt_pool

_c1 = _config.laden()
_c1["mail"]["bcc"] = "veraendert@nur.hier"
pruefe(_config.laden()["mail"]["bcc"] != "veraendert@nur.hier",
       "B51: der Konfigurations-Zwischenspeicher gibt Kopien heraus")

_echt_einl = ablauf.einlesen
_tage_gesehen = []
_waehrend = []


def _einlesen_stub(cfg, tage=None):
    _tage_gesehen.append(tage)
    # Waehrend des Laufs MUSS die Flagge stehen. Vorher prueften wir sie nur
    # danach — und das galt auch ohne jedes _laeuft.set().
    _waehrend.append(_automatik.laeuft_gerade())
    import time as _t
    _t.sleep(0.4)
    return {"gelesen": 0}


ablauf.einlesen = _einlesen_stub
_echt_fae = store.faellige
store.faellige = lambda *a, **k: []
try:
    _zweiter = []
    _f2 = _threading.Thread(target=lambda: _zweiter.append(_automatik._durchlauf_sync()))
    _f1 = _threading.Thread(target=_automatik._durchlauf_sync)
    _f1.start()
    import time as _zeit
    _zeit.sleep(0.15)
    _f2.start()
    _f1.join(); _f2.join()
    pruefe(_tage_gesehen == [None], "B34: die Automatik liest mit dem Zeitraum der Konfiguration ein")
    pruefe(_waehrend == [True], "waehrend des Laufs steht die Flagge — und ein zweiter Lauf startet nicht")
    pruefe(not _automatik.laeuft_gerade(), "danach ist sie wieder frei")
finally:
    ablauf.einlesen, store.faellige = _echt_einl, _echt_fae

# --- Folgefehler aus der Nachpruefung vom 16.09.2026 ------------------------
print("10b) Nachpruefung der Korrekturen")
_echt_einl2, _echt_fae2, _echt_send2 = ablauf.einlesen, store.faellige, ablauf.versenden
store.rechnung_anlegen({"bill_no": 960020, "resort": "IHRHAUS", "kunde": "Besetzt GmbH",
                        "total_gross": 119.0}, 0)
store.setzen(960020, status="bereit", empfaenger="rechnung@firma.example", fehler=None)
try:
    # N1: Ein besetzter Versand ist kein Fehler DES BELEGS.
    ablauf.einlesen = lambda cfg, tage=None: {"gelesen": 0}
    store.faellige = lambda *a, **k: [dict(store.rechnung(960020))]
    ablauf.versenden = lambda cfg, bill_no, benutzer="system": (_ for _ in ()).throw(
        ablauf.Beschaeftigt("Gerade wird eine andere Rechnung versendet"))
    _automatik._durchlauf_sync()
    _r = store.rechnung(960020)
    pruefe(_r["status"] == "bereit" and [s for s in store.faellige(20, city_ledger=True)],
           f"N1: ein besetzter Versand laesst den Beleg faellig, statt ihn auf 'fehler' zu legen ({_r['status']})")
    pruefe(any("uebersprungen" in (p["text"] or "") for p in store.protokoll_lesen(10, 960020)),
           "N1: und es steht im Verlauf")
finally:
    ablauf.einlesen, store.faellige, ablauf.versenden = _echt_einl2, _echt_fae2, _echt_send2
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960020")

# N4: Eine freigegebene Gruppenrechnung nimmt die Automatik nicht zurueck.
_echt_rd4, _echt_send4 = ablauf.rechnungsdaten, _mailer.senden
_geschickt4 = []
ablauf.rechnungsdaten = lambda cfg, bill_no: json.loads(json.dumps(dict(rechnung, positionsart="C")))
_mailer.senden = lambda cfg, **k: _geschickt4.append(k["bill_no"]) or "<id@test>"
_ncfg = json.loads(json.dumps(cfg))
_ncfg["validierung"].update(aktiv=False, pflicht=False)
_ncfg["automatik"]["testlauf"] = False
_ncfg["mail"]["erlaubte_empfaenger"] = []
_ncfg["property"]["gastzuordnung_bestaetigt"] = False
store.rechnung_anlegen({"bill_no": 960021, "resort": "IHRHAUS", "kunde": "Gruppe GmbH",
                        "total_gross": 119.0}, 0)
store.setzen(960021, status="bereit", empfaenger="rechnung@firma.example")
try:
    pruefe(ablauf.versenden(_ncfg, 960021, benutzer="automatik") == "pruefung",
           "N4: ohne Freigabe legt die Automatik die Gruppenrechnung in die Pruefung")
    store.setzen(960021, status="bereit", fehler=None, freigabe_am=store.jetzt())
    pruefe(ablauf.versenden(_ncfg, 960021, benutzer="automatik") != "pruefung"
           and _geschickt4 == [960021],
           "N4: nach 'Prüfung abgeschlossen' nimmt sie die Freigabe nicht zurueck")
    # TZ8: Seit die Gastzuordnung an Daten belegt ist (ORIGINAL_RESV_NAME_ID
    # immer gefuellt, 17,9 % abweichend), steht der Schalter auf true — dann
    # braucht eine Gruppenrechnung keine Freigabe mehr.
    _geschickt4.clear()
    _ncfg["property"]["gastzuordnung_bestaetigt"] = True
    store.setzen(960021, status="bereit", fehler=None, freigabe_am=None)
    pruefe(ablauf.versenden(_ncfg, 960021, benutzer="automatik") != "pruefung"
           and _geschickt4 == [960021],
           "TZ8: mit bestaetigter Gastzuordnung geht die Gruppenrechnung ohne Freigabe")
finally:
    ablauf.rechnungsdaten, _mailer.senden = _echt_rd4, _echt_send4
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960021")

# 1.5.6: Ein noch nicht eingeordneter Zahlungscode haelt die Automatik an.
_echt_rd5, _echt_send5 = ablauf.rechnungsdaten, _mailer.senden
_geschickt5 = []
def _rd5(cfg, bill_no):
    _d = json.loads(json.dumps(rechnung))
    _d["header"]["zahlungscodes_unbekannt"] = ["9777"]
    return _d
ablauf.rechnungsdaten = _rd5
_mailer.senden = lambda cfg, **k: _geschickt5.append(k["bill_no"]) or "<id@test>"
store.rechnung_anlegen({"bill_no": 960022, "resort": "IHRHAUS", "kunde": "Beispiel GmbH",
                        "total_gross": 119.0}, 0)
store.setzen(960022, status="bereit", empfaenger="rechnung@firma.example")
try:
    _ncfg["property"]["gastzuordnung_bestaetigt"] = True
    pruefe(ablauf.versenden(_ncfg, 960022, benutzer="automatik") == "pruefung" and not _geschickt5
           and "9777" in (store.rechnung(960022)["fehler"] or ""),
           "1.5.6: unbekannter Zahlungscode -> Automatik legt die Rechnung in die Pruefung")
    store.setzen(960022, status="bereit", fehler=None, freigabe_am=store.jetzt())
    pruefe(ablauf.versenden(_ncfg, 960022, benutzer="automatik") != "pruefung" and _geschickt5 == [960022],
           "1.5.6: nach Freigabe geht sie trotzdem")
finally:
    ablauf.rechnungsdaten, _mailer.senden = _echt_rd5, _echt_send5
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960022")

# N6: Eine unbrauchbare Adresse ist etwas anderes als gar keine.
_echt_e13 = opera.empfaenger
opera.empfaenger = lambda bill_no: [{"email": "a@firma.example; b@firma.example"}]
try:
    pruefe(ablauf.adresshinweis(1) == ablauf.HINWEIS_ADRESSE_UNBRAUCHBAR,
           "N6: mehrere Adressen in einem Feld werden als solche benannt")
    opera.empfaenger = lambda bill_no: []
    pruefe(ablauf.adresshinweis(1) == ablauf.HINWEIS_OHNE_ADRESSE,
           "N6: gar keine Adresse bleibt der andere Grund")
finally:
    opera.empfaenger = _echt_e13

# N8: Ein Beleg mit zwei Gruenden zaehlt einmal.
_echt_k8, _echt_e8b = opera.kandidaten, opera.empfaenger
opera.kandidaten = lambda cfg, tage=None: [
    {"bill_no": 960022, "issuedate": "2026-09-01", "total_gross": 300.0, "total_net": 260.0,
     "company_name": "Meyer AG", "empfaenger_typ": "D", "empfaenger_land": None,
     "firmenbezug": "RESERVIERUNG", "invoice_no": "1"},
    # Zweiter Beleg: KEIN frueher Grund (Firma am Zahler, Land gepflegt),
    # nur der spaete Grund "keine Mailadresse". Er muss ebenfalls genau
    # einmal zaehlen — sonst zaehlt jeder eingelesene Beleg als Sichtpruefung.
    {"bill_no": 960023, "issuedate": "2026-09-01", "total_gross": 300.0, "total_net": 260.0,
     "company_name": "Mustermann GmbH", "empfaenger_typ": "D", "empfaenger_land": "DE",
     "firmenbezug": "ZAHLER", "invoice_no": "2"}]
opera.empfaenger = lambda bill_no: []
try:
    _z = ablauf.einlesen(json.loads(json.dumps(cfg)))
    pruefe(_z["pruefung"] == 2, f"N8: zwei Belege mit mehreren Gruenden zaehlen zweimal ({_z['pruefung']})")
    _r = store.rechnung(960022)
    pruefe(all(g in (_r["fehler"] or "") for g in ("Reservierung", "Land", "E-Mail")),
           f"N8: und alle Gruende stehen dran ({_r['fehler']})")
finally:
    opera.kandidaten, opera.empfaenger = _echt_k8, _echt_e8b
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no IN (960022, 960023)")

# --- Stornorechnung aus der versendeten Fassung (app/storno.py) -------------
from app import storno as _storno
from lxml import etree as _et_st
_NS_ST = {"cbc": _storno.CBC, "cac": _storno.CAC}
_orig_st = xml_build.bauen(json.loads(json.dumps(rechnung)), xml_build.STANDARD_VERSION)
_alt_st = _et_st.fromstring(_orig_st)
_neu_st = _et_st.fromstring(_storno.aus_rechnung(_orig_st, "2031-01-02"))
_alt_id = _alt_st.findtext("cbc:ID", namespaces=_NS_ST)
pruefe(_neu_st.tag == f"{{{_storno.NS_CREDIT}}}CreditNote"
       and _neu_st.findtext("cbc:CreditNoteTypeCode", namespaces=_NS_ST) == "381",
       "Stornorechnung: eine Gutschrift (CreditNote, Typ 381)")
pruefe(_neu_st.findtext("cbc:ID", namespaces=_NS_ST) == f"{_alt_id}-S"
       and _neu_st.findtext("cbc:IssueDate", namespaces=_NS_ST) == "2031-01-02",
       "Stornorechnung: Nummer mit -S, Datum der Stornierung")
_verweise_st = _neu_st.findall("cac:BillingReference", _NS_ST)
pruefe(_verweise_st and _verweise_st[0].findtext("cac:InvoiceDocumentReference/cbc:ID", namespaces=_NS_ST) == _alt_id
       and _verweise_st[0].findtext("cac:InvoiceDocumentReference/cbc:IssueDate", namespaces=_NS_ST)
       == _alt_st.findtext("cbc:IssueDate", namespaces=_NS_ST),
       "Stornorechnung: verweist zuerst auf die stornierte Rechnung (BG-3)")
_kinder_st = [_et_st.QName(k).localname for k in _neu_st if isinstance(k.tag, str)]
pruefe(_kinder_st.index("BillingReference") < _kinder_st.index("AccountingSupplierParty")
       and _kinder_st.index("CreditNoteTypeCode") < _kinder_st.index("Note")
       < _kinder_st.index("DocumentCurrencyCode") and "DueDate" not in _kinder_st,
       f"Stornorechnung: UBL-Reihenfolge stimmt, kein DueDate ({_kinder_st[:12]})")
pruefe(len(_neu_st.findall("cac:CreditNoteLine", _NS_ST)) == len(_alt_st.findall("cac:InvoiceLine", _NS_ST)) > 0
       and not _neu_st.findall(".//cbc:InvoicedQuantity", _NS_ST)
       and len(_neu_st.findall(".//cbc:CreditedQuantity", _NS_ST)) == len(_alt_st.findall(".//cbc:InvoicedQuantity", _NS_ST)),
       "Stornorechnung: dieselben Positionen, als CreditNoteLine mit CreditedQuantity")
def _werte_st(el):
    return [(_et_st.QName(e).localname, (e.text or "").strip(), dict(e.attrib))
            for e in el.iter() if isinstance(e.tag, str)]
pruefe(all(_werte_st(_neu_st.find(t, _NS_ST)) == _werte_st(_alt_st.find(t, _NS_ST))
           for t in ("cac:LegalMonetaryTotal", "cac:TaxTotal")),
       "Stornorechnung: Summen und Steuer unveraendert (positiv, wie in jeder Gutschrift)")
pruefe(_neu_st.findtext("cac:PaymentMeans/cbc:PaymentMeansCode", namespaces=_NS_ST) == "97"
       and _neu_st.find("cac:PaymentMeans/cac:PayeeFinancialAccount", _NS_ST) is None,
       "Stornorechnung: Verrechnung (97), ohne die eigene Kontoverbindung")
pruefe(_alt_id in (_neu_st.findtext("cbc:Note", namespaces=_NS_ST) or ""),
       "Stornorechnung: Vermerk nennt die aufgehobene Rechnung")
try:
    _storno.aus_rechnung(_storno.aus_rechnung(_orig_st, "2031-01-02"), "2031-01-03")
    pruefe(False, "eine Gutschrift wird nicht storniert")
except _storno.KeinStorno:
    pruefe(True, "eine Gutschrift wird nicht storniert (von Hand klaeren)")

# Ablauf: nur zu einer versendeten, in OPERA stornierten Rechnung; einmal.
_scfg = json.loads(json.dumps(_vcfg))
_archiv_st = ablauf._ordner(_scfg, "archiv_ordner")
store.rechnung_anlegen({"bill_no": 960090, "resort": "IHRHAUS", "kunde": "S",
                        "total_gross": 119.0, "city_ledger": 0.0, "issuedate": "2031-01-01"}, 0)
store.setzen(960090, status="gesendet", gesendet_am="2031-01-01T10:00:00",
             empfaenger="rechnung@firma.example")
(_archiv_st / "960090.xml").write_bytes(_orig_st)
pruefe("keinen Storno" in (ablauf.storno_hindernis(_scfg, 960090) or ""),
       "ohne Storno-Befund der Nachpruefung keine Stornorechnung")
store.setzen(960090, nachpruefung="storniert", nachpruefung_schluessel="STORNO>960091")
pruefe(ablauf.storno_hindernis(_scfg, 960090) is None, "mit Storno-Befund: Stornorechnung moeglich")
_st_mails = []
_echt_send_st = _mailer.senden
try:
    _mailer.senden = lambda cfg, **k: (_ for _ in ()).throw(_mailer.MailFehler("abgelehnt"))
    try:
        ablauf.storno_versenden(_scfg, 960090, "k")
        pruefe(False, "Mailfehler: Stornorechnung nicht als versendet vermerkt")
    except _mailer.MailFehler:
        pruefe(not store.rechnung(960090).get("storno_versand"),
               "Mailfehler: nichts vermerkt, ein neuer Versuch bleibt moeglich")
    _scfg["automatik"]["testlauf"] = True
    _mailer.senden = lambda cfg, **k: _st_mails.append(k) or "<id@st>"
    pruefe(ablauf.storno_versenden(_scfg, 960090, "k") == "testlauf" and not _st_mails
           and not store.rechnung(960090).get("storno_versand"),
           "Testlauf: geprueft, nicht versendet")
    _scfg["automatik"]["testlauf"] = False
    ablauf.storno_versenden(_scfg, 960090, "k")
    _s90 = store.rechnung(960090)
    pruefe(len(_st_mails) == 1 and _st_mails[0].get("storno") is True
           and _st_mails[0]["an"] == "rechnung@firma.example"
           and _st_mails[0]["xml_name"] == "960090-S.xml"
           and b"CreditNote" in _st_mails[0]["xml"],
           "Stornorechnung geht an den Empfaenger der Rechnung, als eigene Datei")
    pruefe(_s90["storno_versand"] == "gesendet" and _s90["nachpruefung_erledigt"]
           and (_archiv_st / "960090-S.xml").exists() and _s90["status"] == "gesendet",
           "danach: vermerkt, archiviert, Aufgabe erledigt, die Rechnung bleibt 'gesendet'")
    try:
        ablauf.storno_versenden(_scfg, 960090, "k")
        pruefe(False, "kein zweiter Versand der Stornorechnung")
    except ValueError as e:
        pruefe("bereits" in str(e) and len(_st_mails) == 1, "kein zweiter Versand der Stornorechnung")
    store.setzen(960090, storno_versand="begonnen")
    pruefe("nicht bestätigt" in (ablauf.storno_hindernis(_scfg, 960090) or ""),
           "Versand begonnen ohne Ergebnis: kein neuer Versuch, ein Mensch sieht nach")
finally:
    _mailer.senden = _echt_send_st
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960090")
    for _f in ("960090.xml", "960090-S.xml"):
        (_archiv_st / _f).unlink(missing_ok=True)
_werte_st = {"bill_no": 960090, "issuedate": "2031-01-01", "absender_name": "Haus"}
pruefe("960090-S" in _mailer._text(_mailer.STORNO_BETREFF, _werte_st)
       and "960090 vom 2031-01-01" in _mailer._text(_mailer.STORNO_TEXT, _werte_st),
       "Mail zur Stornorechnung nennt beide Nummern")

# --- Schlussrechnung wartet auf ihre Anzahlungsrechnung ---------------------
_daten_w = {"deposits": [{"billingreferenceid": 960096}, {"billingreferenceid": 960097},
                         {"billingreferenceid": 960098}]}
for _nr, _st in ((960096, "bereit"), (960097, "gesendet")):
    store.rechnung_anlegen({"bill_no": _nr, "resort": "IHRHAUS", "kunde": "A", "total_gross": 1.0}, 0)
    store.setzen(_nr, status=_st)
pruefe(ablauf.anzahlungen_offen(_daten_w) == ([960096], []),
       "offen ist nur die Anzahlungsrechnung in der Arbeitsliste, die noch nicht gesendet ist")
_echt_rd_w, _echt_send_w = ablauf.rechnungsdaten, _mailer.senden
_mails_w = []
ablauf.rechnungsdaten = lambda cfg, bill_no: json.loads(json.dumps(
    dict(rechnung, positionsart="B", deposits=_daten_w["deposits"])))
_mailer.senden = lambda cfg, **k: _mails_w.append(k["bill_no"]) or "<id@w>"
store.rechnung_anlegen({"bill_no": 960095, "resort": "IHRHAUS", "kunde": "S", "total_gross": 119.0}, 0)
store.setzen(960095, empfaenger="rechnung@firma.example", status="bereit")
try:
    _wcfg = json.loads(json.dumps(_vcfg))
    _vorher_w = store.rechnung(960095)["faellig_ab"]
    pruefe(ablauf.versenden(_wcfg, 960095, benutzer="automatik") == "wartet" and not _mails_w
           and store.rechnung(960095)["faellig_ab"] > (_vorher_w or "")
           and ablauf.WARTET_AUF_ANZAHLUNG in (store.rechnung(960095)["fehler"] or "")
           and store.rechnung(960095)["status"] == "bereit",
           "die Automatik wartet auf die Anzahlungsrechnung und versucht es spaeter wieder")
    store.setzen(960096, status="ignoriert")
    pruefe(ablauf.versenden(_wcfg, 960095, benutzer="automatik") == "pruefung" and not _mails_w
           and "960096 ist zurückgelegt" in (store.rechnung(960095)["fehler"] or ""),
           "ist die Anzahlungsrechnung zurueckgelegt, geht die Schlussrechnung in die Sichtpruefung")
    store.setzen(960096, status="bereit")
    store.setzen(960095, status="bereit", fehler=None)
    ablauf.versenden(_wcfg, 960095, benutzer="k")
    pruefe(_mails_w == [960095] and store.rechnung(960095)["status"] == "gesendet",
           "von Hand geht sie trotzdem hinaus — wer sendet, hat es gesehen")
finally:
    ablauf.rechnungsdaten, _mailer.senden = _echt_rd_w, _echt_send_w
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no IN (960095, 960096, 960097)")

# B51: Seiten, die auf OPERA, den Validator oder den Mailserver warten, duerfen
# nicht auf der Ereignisschleife laufen — sonst steht die ganze Oberflaeche.
# Geprueft werden ALLE diese Wege, nicht nur einer.
_main_quelle = (BASE / "app" / "main.py").read_text(encoding="utf-8")
_blockierend = ("uebersicht", "detail", "pflegeliste", "einlesen", "aufnehmen", "senden",
                "xml_bauen", "xml_anzeigen", "dbtest", "mailtest", "konfiguration",
                "update_pruefen", "update_anwenden", "einrichtung_leitweg",
                "storno_anzeigen", "storno_senden")
_noch_async = [n for n in _blockierend if f"async def {n}(" in _main_quelle]
pruefe(not _noch_async and all(f"def {n}(" in _main_quelle for n in _blockierend),
       f"B51: Seiten mit Datenbank-, Validator- oder Mailzugriff laufen im Faden ({_noch_async})")
# Und die beiden, die eine laufende Ereignisschleife BRAUCHEN, bleiben async.
pruefe("async def automatik_jetzt(" in _main_quelle and "async def automatik_schalten(" in _main_quelle,
       "B51: die Automatik-Knoepfe bleiben asynchron — sie starten die Schleifenaufgabe")

# --- Betrieb: Aktualisierung, Installation, Freigaben ----------------------
# Eigene Datei, weil sie einen anderen Sandkasten braucht (Freigabebaeume,
# Dienstdateien). Sie laeuft hier mit, damit EIN Lauf alles prueft.
print("11) Betrieb (tools/smoketest_betrieb.py)")
import subprocess as _subp
_betrieb = _subp.run([sys.executable, str(BASE / "tools" / "smoketest_betrieb.py")],
                     capture_output=True, text=True)
for _zeile in _betrieb.stdout.splitlines():
    if _zeile.startswith("  FEHL"):
        fehler.append("Betrieb: " + _zeile[7:])
pruefe(_betrieb.returncode == 0,
       f"tools/smoketest_betrieb.py laeuft durch ({_betrieb.stdout.strip().splitlines()[-1] if _betrieb.stdout.strip() else _betrieb.stderr[:200]})")

import subprocess as _sp12
# Jede Einstellung muss beschrieben sein.
#
# Anlass: Beim Nachzaehlen waren neun Einstellungen in KEINER Dokumentation
# erklaert, darunter drei am selben Tag dazugekommene. Eine Einstellung, die
# niemand erklaert, wird entweder nie benutzt oder falsch — und bei einer
# Anwendung, die in fremden Haeusern laufen soll, ist das Zweite das
# Wahrscheinlichere.
#
# Die Uebersicht ist docs/15_EINSTELLUNGEN.md. Wer eine Einstellung ergaenzt,
# ergaenzt sie dort — sonst wird dieser Punkt rot.
_vorlage_cfg = json.loads((BASE / "config" / "app.example.json").read_text(encoding="utf-8"))
_uebersicht = (BASE / "docs" / "15_EINSTELLUNGEN.md").read_text(encoding="utf-8")
_unbeschrieben = []
for _abschnitt, _werte in _vorlage_cfg.items():
    if not isinstance(_werte, dict):
        continue
    for _k in _werte:
        if _k.startswith("_"):
            continue
        if f"`{_k}`" not in _uebersicht:
            _unbeschrieben.append(f"{_abschnitt}.{_k}")
pruefe(not _unbeschrieben,
       f"jede Einstellung steht in docs/15_EINSTELLUNGEN.md ({_unbeschrieben[:5]})")
# Und andersherum: keine Beschreibung fuer etwas, das es nicht mehr gibt.
_alle = {_k for _a, _w in _vorlage_cfg.items() if isinstance(_w, dict)
         for _k in _w if not _k.startswith("_")}
_erfunden = [_n for _n in _re.findall(r"^\| `([a-z_]+)`", _uebersicht, _re.M)
             if _n not in _alle]
pruefe(not _erfunden,
       f"die Uebersicht beschreibt nichts, was es nicht gibt ({_erfunden[:5]})")

print("12) Nichts Echtes im Repository")
# Diese Anwendung soll oeffentlich werden. Echte Daten Dritter — Kundennamen,
# Gastnamen, Belegnummern, Hausadressen, interne Hostnamen — haben im
# Quelltext nichts zu suchen, auch nicht als Testdaten und auch nicht in
# einem Kommentar, der erklaert, warum etwas so gebaut ist.
#
# 351 solcher Stellen waren es beim Aufraeumen. Ohne eine Pruefung kommen sie
# zurueck: Beim naechsten Fehler nimmt jemand wieder den Beleg zur Hand, an
# dem er ihn gesehen hat, und schreibt die Nummer dazu. Deshalb steht die
# Regel hier und nicht in einer Anweisung, die niemand liest.
# Die Muster enthalten die gesuchten Woerter NICHT im Klartext — eine
# Zeichenklasse um einen Buchstaben (alb[e]ck) trifft dasselbe, steht aber
# nicht als Zeichenkette in der Datei. Sonst faende die Pruefung sich selbst,
# und man muesste ausgerechnet die am staerksten belastete Datei von der
# Pruefung ausnehmen.
_VERBOTEN = [
    (r"(?i)\bcp-berli[n]\.com\b", "Domain des Hauses"),
    (r"(?i)\bahorn-hotel[s]\.de\b", "Domain der Gruppe"),
    (r"(?i)\bbsh[g]\.com\b", "Domain eines Kunden"),
    (r"(?i)\b(crown[e]\s*plaza|alb[e]ck|zehde[n])\b", "Name des Hauses oder Rechtstraegers"),
    (r"(?i)\b(sophi[a]\s+genetics|dertou[r]|pfize[r])\b", "Name eines Kunden"),
    (r"(?i)\brocky\.berc[c]|heberccsvrdb[0]", "interner Hostname"),
    (r"\b10\.49\.\d{1,3}\.\d{1,3}\b", "interne IP-Adresse"),
    (r"\bBEVODEB[B]\b", "BIC des Hauses"),
    (r"\bDE81\s?1009\s?00", "IBAN des Hauses"),
    (r"\b1(2[6-9]|3[01])\d{4}\b", "Belegnummer aus dem Produktivbestand"),
    (r"\b199[5-6]\d{4}\b", "Buchungsnummer aus dem Produktivbestand"),
]
# Binaerdateien werden uebersprungen — bis auf pptx und docx: Das sind
# ZIP-Archive mit XML darin, und ihr Text ist damit erreichbar. Sie wurden
# frueher uebersprungen, und genau darin ueberlebten die Namen von vier
# Tagungskunden eine Bereinigung, die alle Textdateien erwischt hatte.
_PRUEFE_NICHT = {".pdf", ".png", ".jpg", ".ico", ".woff2"}
_ALS_ZIP = {".pptx", ".docx", ".xlsx"}


def _text_von(pfad):
    """Den lesbaren Text einer Datei — auch aus einem Office-Archiv."""
    if pfad.suffix in _ALS_ZIP:
        import zipfile
        try:
            with zipfile.ZipFile(pfad) as z:
                roh = "".join(z.read(n).decode("utf-8", "ignore")
                              for n in z.namelist() if n.endswith(".xml"))
        except (zipfile.BadZipFile, OSError):
            return ""
        # NUR den Text, nicht das rohe XML. Eine Spaltenbreite wie
        # <a:gridCol w="..."/> steht dort als siebenstellige Zahl und sah
        # wie eine Belegnummer aus. Eine Pruefung, die Fehlalarm gibt, wird
        # frueher oder spaeter abgeschaltet — und das ist schlimmer als gar
        # keine Pruefung.
        #
        # (Die Zahl steht hier bewusst nicht ausgeschrieben: Sie faellt sonst
        # der eigenen Suche zum Opfer. Derselbe Grund wie bei den Mustern in
        # Abschnitt 12 des Selbsttests.)
        return " ".join(_re.findall(r"<(?:a|w):t[^>]*>([^<]*)</(?:a|w):t>", roh))
    try:
        return pfad.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return ""

print("8z) Zahlungsanforderung fuer Anzahlungen (app/zahlungsanforderung.py)")
from decimal import Decimal as _D
from datetime import date as _date
from app import zahlungsanforderung as _za
pruefe([_za.betrag(x) for x in ("1.234,56", "1234,5", "1234.50", "", "9.876.543")]
       == [_D("1234.56"), _D("1234.5"), _D("1234.50"), _D(0), _D("9876543")],
       "Betraege mit Komma, Punkt und Tausenderpunkt werden gelesen")
for _x in ("-5", "abc", "1,234", "NaN", "Infinity"):
    try:
        _za.betrag(_x)
        pruefe(False, f"'{_x}' wird abgelehnt")
    except _za.Eingabefehler:
        pruefe(True, f"'{_x}' wird abgelehnt")
pruefe(_za.euro(_D("1234.5")) == "1.234,50 EUR" and _za.datum("2031-05-04") == "04.05.2031",
       "Betrag und Datum in deutscher Schreibweise")
pruefe(_za._pdf_text("Łódź – „Grüße“ 5 € 北京") == 'Lódz - "Grüße" 5 EUR ??',
       "Zeichen ausserhalb der PDF-Schrift werden vereinfacht, Latin-1 (ó, ü, ß) bleibt")

_zcfg = json.loads(json.dumps(cfg))
_zcfg["property"].update(ust_id="DE123456789", kontakt_telefon="+49 30 1",
                         kontakt_email="buha@beispiel.de", iban="DE02120300000000202051",
                         bic="BYLADEM1001", kontoinhaber="Musterhotel GmbH", zahlungsziel_tage=14)
_zk = {"name_id": 77, "name": "Muster & Söhne AG", "legal_company": None, "address1": "Hauptstr. 1",
       "address2": None, "zip_code": "10115", "city": "Berlin", "country": "DE",
       "debitorennummer": "4711", "mails": [{"email": "rechnung@beispiel.de", "quelle": "Profil",
                                              "primaer": "Y"}]}
_zh = {"suppliername": "Musterhotel", "supplierregistrationname": "Musterhotel GmbH",
       "supplierstreetname": "Allee 2", "suppliercityname": "Berlin", "supplierpostalzone": "10117",
       "supplieridentificationcode": "DE", "suppliercontacttelephone": "030 0",
       "suppliercontactelectronicmail": "info@beispiel.de", "documentcurrencycode": "EUR"}
_heute = _date(2031, 5, 4)
_ze = _za.eingabe_pruefen({"nummer": "ZA-31-001", "brutto_7": "1.234,56", "brutto_19": "1,03",
                           "grund": "Tagung  Frühjahr\n2032", "faellig": "2031-05-18",
                           "referenz": "PO 99", "von": "2031-06-01", "bis": "2031-06-02",
                           "empfaenger": "rechnung@beispiel.de"}, heute=_heute)
_ze["nummer"] = "ZA-31-001"   # sonst vergibt sie der Nummernkreis beim Senden
pruefe(_ze["grund"] == "Tagung Frühjahr 2032" and _ze["gesamt"] == _D("1235.59"),
       "Grund auf einer Zeile, Gesamtbetrag ist die Summe der Eingaben")
pruefe(_za.maengel(_zcfg, _zk, _zh) == [], "vollstaendige Stammdaten: kein Mangel")
pruefe(_za.maengel(_zcfg, dict(_zk, city=None), _zh) and
       _za.maengel(dict(_zcfg, property=dict(_zcfg["property"], iban="")), _zk, _zh),
       "fehlender Ort am Profil oder fehlende IBAN werden gemeldet")
_zp = _za.pdf(_zcfg, _ze, _zk, _zh, heute=_heute, komprimieren=False)
pruefe(_zp.startswith(b"%PDF-") and _zp.rstrip().endswith(b"%%EOF"), "ein PDF entsteht")
_zt = _zp.decode("latin-1")
for _wort in ("Zahlungsanforderung", "ZA-31-001", "04.05.2031", "18.05.2031", "1.235,59 EUR",
              "1.234,56 EUR", "1,03 EUR", "7 % Umsatzsteuer", "19 % Umsatzsteuer", "Dies ist keine Rechnung",
              "DE02120300000000202051", "Zahlungsanforderung ZA-31-001, Kunde 4711", "PO 99",
              "Tagung Frühjahr 2032", "01.06.2031 bis 02.06.2031", "USt-IdNr. DE123456789"):
    pruefe(_wort in _zt, f"im PDF steht: {_wort}")
pruefe("Rechnungsnummer" not in _zt and "Steuerbetrag" not in _zt,
       "das PDF nennt sich nirgends Rechnung und weist keinen Steuerbetrag aus")
# Angaben fuer die Rechnung: Felder zum Ausfuellen (AcroForm)
pruefe(b"/AcroForm" in _zp and all(b"/T (%s)" % n in _zp for n in
       (b"firmierung", b"ust_id", b"email", b"referenz", b"hinweise"))
       and "Angaben für Ihre Rechnung" in _zt and "Leitweg-ID" in _zt,
       "Angaben fuer die Rechnung: fuenf ausfuellbare Felder, Leitweg-ID genannt")
pruefe(b"/T (referenz)" in _zp and b"/V (PO 99)" in _zp and b"/V (Muster" not in _zp,
       "vorbelegt: die eingetragene Referenz; kein Firmenname ohne Firmenprofil")
_zpf = _za.pdf(_zcfg, _ze, dict(_zk, name_type="COMPANY"), _zh, heute=_heute, komprimieren=False)
pruefe(b"/V (Muster & S\xf6hne AG)" in _zpf,
       "Firmenprofil: die Firmierung ist vorbelegt, zum Pruefen durch den Kunden")
pruefe(b"/V (Muster Holding GmbH)" in _za.pdf(
           _zcfg, _ze, dict(_zk, name_type="D", legal_company="Muster Holding GmbH"), _zh,
           heute=_heute, komprimieren=False),
       "eine gepflegte Firmierung (LEGAL_COMPANY) geht vor dem Namen")
_zpn = _za.pdf(_zcfg, _ze, _zk, _zh, heute=_heute, komprimieren=False,
               vorlage=dict(_za.VORLAGE_VORGABE, angaben_zeigen="nein"))
pruefe(b"/AcroForm" not in _zpn and b"/Annots" not in _zpn
       and "Angaben für Ihre Rechnung" not in _zpn.decode("latin-1"),
       "Angaben abgeschaltet: keine Felder, kein Abschnitt")
try:
    _za.pdf(_zcfg, _ze, _zk, _zh, heute=_heute,
            vorlage=dict(_za.VORLAGE_VORGABE, abstand_angaben=40, schlusstext="Gruß\n" * 6))
    pruefe(False, "passen die Angaben nicht mehr, wird es gemeldet")
except _za.ZuLang as _e:
    pruefe("Angaben für die Rechnung abschalten" in str(_e),
           "passen die Angaben nicht mehr, nennt die Meldung den Ausweg")
# Die Vorgabe mit voller Belegung muss auf eine Seite passen: Leistungszeitraum,
# Referenz, Kundennummer, zweizeiliger Gruss, eine weitere Fusszeile.
try:
    _za.pdf(_zcfg, _ze, dict(_zk, name_type="COMPANY"), _zh, heute=_heute,
            vorlage=dict(_za.VORLAGE_VORGABE, schlusstext="Mit freundlichen Grüßen\nIhr Team",
                         fusszeile="Amtsgericht Charlottenburg HRB 12345 · Geschäftsführung: E. Muster"))
    pruefe(True, "Vorgabe mit Angaben und voller Belegung passt auf eine Seite")
except _za.ZuLang:
    pruefe(False, "Vorgabe mit Angaben und voller Belegung passt auf eine Seite")
for _bad, _wort in (({"brutto_7": ""}, "kein Betrag"), ({"grund": " "}, "Grund"),
                    ({"faellig": "2031-05-01"}, "Vergangenheit"), ({"von": "2031-06-01"}, "beide Daten")):
    _eing = dict({"nummer": "ZA-9", "brutto_7": "10", "grund": "x", "faellig": "2031-05-18"}, **_bad)
    try:
        _za.eingabe_pruefen(_eing, heute=_heute)
        pruefe(False, f"Eingabe {_bad} wird abgelehnt")
    except _za.Eingabefehler as _e:
        pruefe(_wort in str(_e), f"Eingabe {_bad} wird abgelehnt ({_wort})")

# --- PDF-Baustein ohne fremde Bibliothek (app/pdf_einfach.py) ---------------
import struct as _st, zlib as _zl
from app import pdf_einfach as _pe
# Von Hand aus der Adobe-Metrik: Z611 a556 h556 l222 u556 n556 g556 s500 a556 n556
# f278 o556 r333 d556 e556 r333 u556 n556 g556 = 9505/1000 x 10 pt = 33,53 mm.
pruefe(abs(_pe.breite("Zahlungsanforderung", 10) - 33.53) < 0.01,
       f"Textbreite nach Helvetica-Metrik ({_pe.breite('Zahlungsanforderung', 10):.2f} mm)")
_umb = _pe.umbrechen("eins zwei drei vier fünf sechs sieben acht neun zehn", 30, 10)
pruefe(len(_umb) > 1 and all(_pe.breite(z, 10) <= 30 for z in _umb)
       and " ".join(_umb) == "eins zwei drei vier fünf sechs sieben acht neun zehn",
       "Zeilenumbruch: keine Zeile zu breit, kein Wort verloren")
pruefe(_pe.umbrechen("a\nb", 100, 10) == ["a", "b"], "Zeilenumbrueche im Text bleiben")


def _png_bauen(b, h, typ, pixel, filter_je_zeile, extra=b""):
    """Kleiner PNG-Kodierer fuer den Test, mit allen fuenf Zeilenfiltern."""
    bpp = {0: 1, 2: 3, 4: 2, 6: 4}[typ]
    zeile = b * bpp
    roh, vorige = bytearray(), bytes(zeile)
    for y in range(h):
        akt = pixel[y * zeile:(y + 1) * zeile]
        f = filter_je_zeile[y % len(filter_je_zeile)]
        aus = bytearray()
        for x in range(zeile):
            a = akt[x - bpp] if x >= bpp else 0
            c = vorige[x - bpp] if x >= bpp else 0
            o = vorige[x]
            if f == 0: v = 0
            elif f == 1: v = a
            elif f == 2: v = o
            elif f == 3: v = (a + o) >> 1
            else:
                pp = a + o - c
                v = a if abs(pp - a) <= abs(pp - o) and abs(pp - a) <= abs(pp - c) else o if abs(pp - o) <= abs(pp - c) else c
            aus.append((akt[x] - v) & 0xFF)
        roh += bytes([f]) + aus
        vorige = akt

    def teil(art, daten):
        return _st.pack(">I", len(daten)) + art + daten + _st.pack(">I", _zl.crc32(art + daten))
    return (b"\x89PNG\r\n\x1a\n" + teil(b"IHDR", _st.pack(">IIBBBBB", b, h, 8, typ, 0, 0, 0))
            + extra + teil(b"IDAT", _zl.compress(bytes(roh))) + teil(b"IEND", b""))


_rgba = bytes((x * 7 + y * 13 + k * 31) & 0xFF for y in range(9) for x in range(11) for k in range(4))
_bild = _pe.bild_lesen(_png_bauen(11, 9, 6, _rgba, [0, 1, 2, 3, 4]))
_farbe = _zl.decompress(_bild["daten"])
_soll_farbe = b"".join(_rgba[i:i + 3] for i in range(0, len(_rgba), 4))
pruefe(_bild["breite"] == 11 and _bild["hoehe"] == 9 and _farbe == _soll_farbe
       and _zl.decompress(_bild["maske"]) == _rgba[3::4],
       "PNG mit Alphakanal: alle fuenf Zeilenfilter richtig entpackt, Transparenz als Maske")
_grau = bytes(range(0, 200, 2))
_g = _pe.bild_lesen(_png_bauen(10, 10, 0, _grau, [4, 3]))
pruefe(_zl.decompress(_g["daten"]) == _grau and _g["maske"] is None and _g["farbraum"] == b"/DeviceGray",
       "PNG in Graustufen ohne Transparenz: keine Maske")
_jpg = (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xc0\x00\x11\x08\x00\x40\x00\xc8\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01")
_j = _pe.bild_lesen(_jpg)
pruefe((_j["breite"], _j["hoehe"], _j["farbraum"], _j["filter"]) == (200, 64, b"/DeviceRGB", b"/DCTDecode"),
       "JPEG: Groesse und Farbraum aus dem Kopf, Daten unveraendert")
for _kaputt, _was in ((b"GIF89a....", "fremdes Format"), (b"\x89PNG\r\n\x1a\n" + b"\x00" * 20, "kaputtes PNG")):
    try:
        _pe.bild_lesen(_kaputt)
        pruefe(False, f"{_was} wird abgelehnt")
    except _pe.BildFehler:
        pruefe(True, f"{_was} wird abgelehnt")
_seite = _pe.Seite()
_seite.text(20, 20, "Klammer (auf) und \\ Rückstrich", 10)
_seite.bild(_bild, 10, 10, 20, 15)
_roh = _seite.pdf(titel="T", komprimieren=False)
pruefe(_roh.startswith(b"%PDF-1.4") and _roh.endswith(b"%%EOF\n") and b"/SMask" in _roh
       and b"(Klammer \\(auf\\) und \\\\ R\xfcckstrich)" in _roh,
       "PDF: Klammern und Rueckstrich maskiert, Umlaut in WinAnsi, Logo mit Maske")
_fs = _pe.Seite()
_fs.text(20, 20, "Formular", 10)
_fs.feld("eins", 20, 30, 80, 6, "Vorbelegt (mit Klammer)")
_fs.feld("zwei", 20, 40, 80, 12, mehrzeilig=True)
for _name in ("eins", "mit leer", "ä"):
    try:
        _fs.feld(_name, 20, 60, 10, 6)
        pruefe(False, f"Feldname {_name!r} wird abgelehnt")
    except ValueError:
        pruefe(True, f"Feldname {_name!r} wird abgelehnt (doppelt oder unzulaessig)")
_fr = _fs.pdf(komprimieren=False)
_fx = int(_fr.rsplit(b"startxref\n", 1)[1].split(b"\n")[0])
_fst = [int(z[:10]) for z in _fr[_fx:].split(b"\n")[3:] if len(z) >= 18 and z[:10].isdigit()]
_fseite = [n + 1 for n, st in enumerate(_fst) if _fr[st:].split(b"endobj")[0].count(b"/Type /Page ")]
pruefe(_fst and all(_fr[st:].startswith(b"%d 0 obj" % (n + 1)) for n, st in enumerate(_fst))
       and len(_fseite) == 1 and _fr.count(b"/P %d 0 R" % _fseite[0]) == 2
       and b"/Ff 4096" in _fr and b"/V (Vorbelegt \\(mit Klammer\\))" in _fr
       and b"/AcroForm << /Fields [" in _fr and b"/Annots [" in _fr,
       "PDF mit Feldern: Objekttabelle stimmt, Felder zeigen auf ihre Seite, Wert maskiert")
_xref = int(_roh.rsplit(b"startxref\n", 1)[1].split(b"\n")[0])
pruefe(_roh[_xref:_xref + 4] == b"xref", "PDF: der Verweis auf die Objekttabelle stimmt")
_stellen = [int(z[:10]) for z in _roh[_xref:].split(b"\n")[3:] if len(z) >= 18 and z[:10].isdigit()]
pruefe(_stellen and all(_roh[st:].startswith(b"%d 0 obj" % (n + 1)) for n, st in enumerate(_stellen)),
       f"PDF: jeder Eintrag der Objekttabelle zeigt auf sein Objekt ({len(_stellen)})")

# --- Vorlage -----------------------------------------------------------------
pruefe(_za.vorlage_pruefen(_za.VORLAGE_VORGABE) == _za.VORLAGE_VORGABE
       and _za.vorlage_pruefen(_za.VORGABE) == _za.VORLAGE_VORGABE,
       "die Vorgaben bestehen die eigene Pruefung; fehlende Anordnung heisst Vorgabe")
for _aend, _wort in (({"logo_breite": "200"}, "zwischen 15 und 90"),
                     ({"logo_position": "unten"}, "nicht möglich"),
                     ({"titel_groesse": "gross"}, "keine Zahl"),
                     ({"reihe_hinweis": "1"}, "genau einmal"),
                     ({"reihe_angaben": "4"}, "von 1 bis 5"),
                     ({"angaben_zeigen": "vielleicht"}, "nicht möglich")):
    try:
        _za.vorlage_pruefen(dict(_za.VORLAGE_VORGABE, **_aend))
        pruefe(False, f"Anordnung {_aend}: wird abgelehnt")
    except _za.Eingabefehler as _e:
        pruefe(_wort in str(_e), f"Anordnung {_aend}: wird abgelehnt ({_wort})")
pruefe(_za.vorlage_pruefen(dict(_za.VORLAGE_VORGABE, hinweis_groesse="8,5"))["hinweis_groesse"] == 8.5,
       "Schriftgroesse mit Komma wird gelesen")
for _aend, _wort in (({"einleitung": "Bitte bis {gestern}"}, "{gestern}"),
                     ({"hinweis": "Bitte zahlen Sie."}, "keine Rechnung"),
                     ({"zahlungstext": "Kosten { offen"}, "Klammern"),
                     ({"titel": ""}, "leer"),
                     ({"schlusstext": "x" * 501}, "höchstens")):
    try:
        _za.vorlage_pruefen(dict(_za.VORGABE, **_aend))
        pruefe(False, f"Vorlage {list(_aend)[0]}: wird abgelehnt")
    except _za.Eingabefehler as _e:
        pruefe(_wort in str(_e), f"Vorlage {list(_aend)[0]}: wird abgelehnt ({_wort})")
pruefe(_za.fuellen("Bis {faellig}, {{wörtlich}}", {"faellig": "01.01.2032"}) == "Bis 01.01.2032, {wörtlich}",
       "Platzhalter werden eingesetzt, doppelte Klammern bleiben als Klammer")
try:
    _za.pdf(_zcfg, _ze, _zk, _zh, heute=_heute, vorlage=dict(_za.VORGABE, einleitung="Lang. " * 900))
    pruefe(False, "zu viel Text fuer eine Seite wird gemeldet")
except _za.ZuLang:
    pruefe(True, "zu viel Text fuer eine Seite wird gemeldet")
_mt = _za.mail(dict(_zcfg, mail={"absender_name": "Musterhotel"}),
               dict(_ze, grund="Raum {A}"), _zk, heute=_heute)
pruefe(_mt[0] == "Zahlungsanforderung ZA-31-001 vom 04.05.2031" and "Musterhotel" in _mt[1]
       and "Raum {{A}}" in _mt[1] and mailer._text(_mt[1], {}) .count("Raum {A}") == 1,
       "Mail aus der Vorlage; Klammern im Grund ueberstehen das Einsetzen im Mailer")


def _db_za(sql, parameter=None):
    if "profil_suche" in sql:
        return [dict(_zk, name_type="COMPANY")]
    if "profil_anschrift" in sql:
        return [{k: v for k, v in _zk.items() if k != "mails"}]
    if "profil_mails" in sql:
        return _zk["mails"]
    if "resort_stammdaten" in sql:
        return [_zh]
    return []


_hcfg = json.loads(json.dumps(_zcfg))
_hcfg["automatik"]["testlauf"] = False
_hcfg["mail"].update(aktiv=True, erlaubte_empfaenger=[])
_hcfg["ablage"]["archiv_ordner"] = str(_sandkasten / "data" / "archiv_za")
_zablage = _sandkasten / "data" / "archiv_za" / "zahlungsanforderungen"
_hgesendet = []
_echt_h = (opera.db.abfrage, config.laden, _mailer.senden)
opera.db.abfrage = _db_za
config.laden = lambda: _hcfg
_mailer.senden = lambda cfg, **k: (_hgesendet.append(k), "<za@test>")[1]
_hform = {"name_id": "77", "brutto_7": "100", "brutto_19": "",
          "grund": "Tagung", "faellig": "2099-01-31", "empfaenger": "rechnung@beispiel.de"}
try:
    with TestClient(app, client=("127.0.0.1", 50000)) as _ka:
        _ka.post("/login", data={"benutzer": "pruefer", "passwort": "Geheim!123"})
        pruefe(_ka.get("/zahlungsanforderung").status_code == 200
               and 'href="/zahlungsanforderung"' in _ka.get("/").text,
               "/zahlungsanforderung laedt und steht im Menue")
        _s = _ka.get("/zahlungsanforderung?suche=mu")
        pruefe("Muster &amp; Söhne AG" in _s.text and "name_id=77" in _s.text,
               "die Namenssuche zeigt Treffer")
        _m = _ka.get("/zahlungsanforderung?name_id=77")
        pruefe('value="rechnung@beispiel.de"' in _m.text and 'name="faellig" value="' in _m.text,
               "nach der Auswahl: Empfaenger und Zahlungsziel vorbelegt")
        from datetime import date as _dt
        _jahr = _dt.today().year
        _nr = lambda n: f"ZA-{_jahr}-{n:04d}"
        pruefe(_za.naechste_nummer(_hcfg) == _nr(1) and _nr(1) in _m.text,
               "ohne Vorgeschichte beginnt der Kreis bei ZA-<Jahr>-0001, die Maske zeigt sie")
        _v = _ka.post("/zahlungsanforderung/pruefen", data=_hform)
        pruefe("Ablegen und senden" in _v.text and "100,00 EUR" in _v.text
               and "keine Rechnung" in _v.text and "voraussichtlich " + _nr(1) in _v.text,
               "Pruefen zeigt die Zusammenfassung mit voraussichtlicher Nummer")
        _x = _ka.post("/zahlungsanforderung/pdf", data=_hform)
        pruefe(_x.status_code == 200 and _x.content.startswith(b"%PDF-")
               and _x.headers["content-type"] == "application/pdf"
               and _za.naechste_nummer(_hcfg) == _nr(1), "PDF ansehen vergibt keine Nummer")
        _o = _ka.post("/zahlungsanforderung/senden", data=dict(_hform, aktion="senden"),
                      follow_redirects=False)
        _sa = _za.satz_lesen(_nr(1)) or {}
        pruefe(_o.status_code == 303 and _sa.get("status") == "gesendet" and len(_hgesendet) == 1
               and _hgesendet[0]["xml"] is None and _hgesendet[0]["pdf"].name == _nr(1) + ".pdf"
               and _hgesendet[0]["vorlage"][0].startswith(f"Zahlungsanforderung {_nr(1)} vom ")
               and "100,00 EUR" in _hgesendet[0]["vorlage"][1]
               and (_zablage / (_nr(1) + ".pdf")).is_file(),
               "Senden: Nummer vergeben, PDF abgelegt und als einziger Anhang verschickt")
        _ka.post("/zahlungsanforderung/senden", data=dict(_hform, aktion="senden"))
        pruefe((_za.satz_lesen(_nr(2)) or {}).get("status") == "gesendet" and len(_hgesendet) == 2,
               "die zweite bekommt die naechste Nummer")
        _mailer.senden = lambda cfg, **k: (_ for _ in ()).throw(_mailer.MailFehler("Server weg"))
        _z4 = _ka.post("/zahlungsanforderung/senden", data=dict(_hform, aktion="senden"))
        pruefe("Server weg" in _z4.text and not _za.satz_lesen(_nr(3))
               and not (_zablage / (_nr(3) + ".pdf")).exists()
               and _za.naechste_nummer(_hcfg) == _nr(3),
               "Versand scheitert: Nummer und Ablage wieder frei, keine Luecke im Kreis")
        _z5 = _ka.post("/zahlungsanforderung/senden", data=dict(_hform, aktion="ablegen",
                                                                 referenz="PO-0815"),
                       follow_redirects=False)
        pruefe(_z5.status_code == 303 and (_za.satz_lesen(_nr(3)) or {}).get("status") == "abgelegt",
               "Nur ablegen: abgelegt, ohne Mail, mit der freigewordenen Nummer")
        _l = _ka.get("/zahlungsanforderung")
        pruefe(_nr(1) in _l.text and f"/zahlungsanforderung/ablage/{_nr(1)}.pdf" in _l.text
               and _ka.get(f"/zahlungsanforderung/ablage/{_nr(1)}.pdf").content.startswith(b"%PDF-"),
               "die Liste zeigt die erstellten, das PDF ist abrufbar")
        pruefe(_ka.get("/zahlungsanforderung/ablage/..%2Fapp.pdf").status_code == 404,
               "die Ablage gibt nur eigene Nummern heraus")
        # Suche in der Ablage (04.11.2026)
        _q = lambda **p: _ka.get("/zahlungsanforderung/suche", params=p)
        _alle = _q()
        pruefe(_alle.status_code == 200 and all(_nr(i) in _alle.text for i in (1, 2, 3))
               and f"/zahlungsanforderung/ablage/{_nr(3)}.pdf" in _alle.text
               and 'href="/zahlungsanforderung/suche"' in _l.text,
               "die Suche zeigt ohne Begriff alle mit PDF, die Maske verweist auf sie")
        pruefe((_za.satz_lesen(_nr(3)) or {}).get("referenz") == "PO-0815",
               "die Referenz wird mit abgelegt")
        _t = _q(q="po-0815 TAGUNG").text
        pruefe(_nr(3) in _t and _nr(1) not in _t and _nr(2) not in _t and "1 Treffer" in _t,
               "Suchwoerter: alle muessen vorkommen, Gross- und Kleinschreibung egal")
        pruefe(all(_nr(i) in _q(q="söhne").text for i in (1, 2, 3)),
               "Umlaute: 'söhne' findet 'Söhne' (SQLite-LIKE faltet das nicht)")
        pruefe(all(_nr(i) in _q(q="100,00").text for i in (1, 2, 3))
               and _nr(1) not in _q(q="99,00").text, "ein Betrag findet den Gesamtbetrag")
        pruefe(_nr(1) in _q(q="77").text, "die Kundennummer aus OPERA findet ihre Anforderungen")
        _t = _q(status="abgelegt").text
        pruefe(_nr(3) in _t and _nr(1) not in _t, "Filter nach Status")
        from datetime import timedelta as _td
        _morgen = (_dt.today() + _td(days=1)).isoformat()
        _t = _q(von=_morgen).text
        pruefe(_nr(1) not in _t and "Keine Zahlungsanforderung passt" in _t, "Filter nach Datum")
        _t = _q(von="kaputt")
        pruefe(_t.status_code == 200 and "Die Suche ging nicht" in _t.text,
               "ein unbrauchbares Datum meldet sich, statt still nichts zu finden")
        # Bestand umgezogen: gespeicherter Pfad stimmt nicht mehr, Datei liegt unter der Nummer
        _za._setzen(_nr(1), pdf_pfad="/gibt/es/nicht/" + _nr(1) + ".pdf")
        pruefe(_ka.get(f"/zahlungsanforderung/ablage/{_nr(1)}.pdf").content.startswith(b"%PDF-"),
               "das PDF wird auch nach einem Umzug des Bestands unter seiner Nummer gefunden")
        _weg = _zablage / (_nr(2) + ".pdf")
        _weg.rename(_weg.with_suffix(".weg"))
        try:
            _t = _q(q=_nr(2)).text
            pruefe("PDF fehlt in der Ablage" in _t
                   and _ka.get(f"/zahlungsanforderung/ablage/{_nr(2)}.pdf").status_code == 404,
                   "eine fehlende Datei wird gemeldet statt als toter Link gezeigt")
        finally:
            _weg.with_suffix(".weg").rename(_weg)
        # Ein Bestand aus der ersten Fassung hat die Spalte noch nicht
        with _za.store.verbindung() as _con:
            _con.execute("ALTER TABLE zahlungsanforderungen DROP COLUMN referenz")
        pruefe(_za.liste(5) and "referenz" in _za.liste(5)[0]
               and _za.suchen("tagung")[0], "fehlende Spalte referenz wird nachgetragen")
        # Belegte Nummern werden uebersprungen, auch nach Zuruecksetzen
        _ka.post("/zahlungsanforderung/vorlage/nummer", data={"naechste": "2"})
        pruefe(_za.naechste_nummer(_hcfg) == _nr(4),
               "ein zurueckgesetzter Zaehler ueberspringt vergebene Nummern")
        _ka.post("/zahlungsanforderung/vorlage/nummer", data={"naechste": "120"})
        pruefe(_za.naechste_nummer(_hcfg) == _nr(120) and _nr(120) in _ka.get("/zahlungsanforderung/vorlage").text,
               "die naechste Nummer laesst sich setzen, etwa zum Anschluss an eine bisherige Zaehlung")
        _nf = _ka.post("/zahlungsanforderung/vorlage/nummer", data={"naechste": "0"})
        pruefe("zwischen 1 und 9999" in _nf.text, "eine unmoegliche naechste Nummer wird abgelehnt")
        # Gleichzeitig: nie dieselbe Nummer
        _gezogen = []
        def _ziehen_parallel():
            _gezogen.append(_za.nummer_ziehen(_hcfg, {"status": "abgelegt", "kunde": "P"})[0])
        _fd = [_threading.Thread(target=_ziehen_parallel) for _ in range(6)]
        for _f in _fd: _f.start()
        for _f in _fd: _f.join()
        pruefe(len(set(_gezogen)) == 6 and sorted(_gezogen) == [_nr(n) for n in range(120, 126)],
               f"sechs gleichzeitige Vergaben: sechs verschiedene, lueckenlose Nummern")
        # Jahreswechsel und Muster
        _v26 = dict(_za.vorlage_laden())
        pruefe(_za.nummer_bilden(_v26, _dt(2031, 1, 2), 7) == "ZA-2031-0007"
               and _za._kreis(_v26, _dt(2031, 1, 2)) != _za._kreis(_v26, _dt(2032, 1, 2)),
               "jedes Jahr ein eigener Kreis")
        pruefe(_za._kreis(dict(_v26, nk_jaehrlich="nein"), _dt(2031, 1, 2)) == "fortlaufend",
               "oder fortlaufend ueber die Jahre")
        for _nk, _wort in (({"nk_muster": "ZA-{jahr}"}, "genau einmal {nr}"),
                           ({"nk_muster": "ZA {nr}"}, "Buchstaben, Ziffern"),
                           ({"nk_muster": "ZA-{monat}-{nr}"}, "nur {jahr} und {nr}"),
                           ({"nk_muster": "ZA-{nr}", "nk_jaehrlich": "ja"}, "braucht das Muster {jahr}"),
                           ({"nk_stellen": "12"}, "Stellen")):
            try:
                _za.vorlage_pruefen(dict(_za.VORLAGE_VORGABE, **_nk))
                pruefe(False, f"Nummernkreis {_nk}: wird abgelehnt")
            except _za.Eingabefehler as _e:
                pruefe(_wort in str(_e), f"Nummernkreis {_nk}: wird abgelehnt")
        _mailer.senden = lambda cfg, **k: (_hgesendet.append(k), "<za@test>")[1]
        _hcfg["automatik"]["testlauf"] = True
        _vor = _za.naechste_nummer(_hcfg)
        _z6 = _ka.post("/zahlungsanforderung/senden", data=dict(_hform, aktion="senden"),
                       follow_redirects=False)
        pruefe(_z6.status_code == 303 and not _za.satz_lesen(_vor) and _za.naechste_nummer(_hcfg) == _vor,
               "Testlauf: keine Nummer vergeben, nichts abgelegt, nichts versendet")
        _hcfg["automatik"]["testlauf"] = False
        # Kunde abgelehnt, Blindkopie angekommen: Nummer und PDF bleiben.
        _vor_ka = _za.naechste_nummer(_hcfg)
        _mailer.senden = lambda cfg, **k: (_ for _ in ()).throw(
            _mailer.KundeAbgelehnt("Empfaenger abgelehnt, Blindkopie angekommen"))
        _zka = _ka.post("/zahlungsanforderung/senden", data=dict(_hform, aktion="senden"))
        pruefe(f"{_vor_ka} ging NICHT an den Kunden" in _zka.text and "neue" in _zka.text,
               "Zahlungsanforderung: Meldung nennt die vergebene Nummer und den Weg")
        pruefe((_za.satz_lesen(_vor_ka) or {}).get("status") == "abgelegt"
               and (_zablage / (_vor_ka + ".pdf")).exists()
               and _za.naechste_nummer(_hcfg) != _vor_ka,
               "Zahlungsanforderung: Kunde abgelehnt, Blindkopie da — Nummer und PDF bleiben, abgelegt")
        _mailer.senden = lambda cfg, **k: (_hgesendet.append(k), "<za@test>")[1]
        # Vorlage: Seite, Speichern, Muster, Logo
        pruefe(_ka.get("/zahlungsanforderung/vorlage").status_code == 200
               and "Vorlage anpassen" in _ka.get("/zahlungsanforderung").text,
               "die Vorlage ist fuer Verwalter erreichbar und verlinkt")
        _vt = dict(_za.VORGABE, schlusstext="Herzliche Grüße\nIhr Team", fusszeile="HRB 000 Musterstadt")
        _vs = _ka.post("/zahlungsanforderung/vorlage", data=_vt, follow_redirects=False)
        pruefe(_vs.status_code == 303 and _za.vorlage_laden()["schlusstext"] == "Herzliche Grüße\nIhr Team"
               and (_sandkasten / "data" / _za.VORLAGE_DATEI).is_file(),
               "die Vorlage wird im Bestand gespeichert und geladen")
        _vf = _ka.post("/zahlungsanforderung/vorlage", data=dict(_vt, hinweis="Bitte zahlen."))
        pruefe("keine Rechnung" in _vf.text and _za.vorlage_laden()["hinweis"] == _za.VORGABE["hinweis"],
               "ein Hinweis ohne 'keine Rechnung' wird nicht gespeichert")
        _vm = _ka.post("/zahlungsanforderung/vorlage/muster", data=dict(_vt, titel="Anforderung"))
        pruefe(_vm.status_code == 200 and _vm.content.startswith(b"%PDF-")
               and _za.vorlage_laden()["titel"] == "Zahlungsanforderung",
               "Muster-PDF mit den Formulartexten, ohne zu speichern")
        _lp = _png_bauen(11, 9, 6, _rgba, [0, 1, 2, 3, 4])
        _lo = _ka.post("/zahlungsanforderung/vorlage/logo", files={"logo": ("logo.png", _lp, "image/png")},
                       follow_redirects=False)
        pruefe(_lo.status_code == 303 and _za.logo_pfad() and _za.logo_pfad().read_bytes() == _lp
               and _ka.get("/zahlungsanforderung/vorlage/logo").content == _lp,
               "Logo hochladen: im Bestand abgelegt und abrufbar")
        _zp2 = _za.pdf(_zcfg, _ze, _zk, _zh, heute=_heute, komprimieren=False)
        pruefe(b"/Im1 Do" in _zp2 and b"/SMask" in _zp2 and b"HRB 000 Musterstadt" in _zp2
               and b"Herzliche Gr\xfc\xdfe" in _zp2,
               "das PDF traegt Logo, Fusszeile und Schlusstext der Vorlage")
        # Anordnung: Logo links, Anschrift rechts, Hinweis zuerst
        _anord = dict(_vt, logo_position="links", kopf_position="rechts", anschrift_seite="rechts",
                      reihe_hinweis="1", reihe_betraege="2", reihe_zahlung="3", reihe_schluss="4",
                      titel_ausrichtung="mitte", fuss_ausrichtung="links")
        _ka.post("/zahlungsanforderung/vorlage", data=_anord, follow_redirects=False)
        _gel = _za.vorlage_laden()
        pruefe(_gel["logo_position"] == "links" and _gel["reihe_hinweis"] == 1
               and isinstance(_gel["logo_breite"], int), "die Anordnung wird gespeichert und geladen")
        _zp3 = _za.pdf(_zcfg, _ze, _zk, _zh, heute=_heute, komprimieren=False)
        _logo_x = float(_zp3.split(b" cm /Im1 Do")[0].rsplit(b"q ", 1)[1].split()[4])
        _anschrift_x = float(_zp3.split(b" Td (Muster & S")[0].rsplit(b"Tf ", 1)[1].split()[0])
        pruefe(abs(_logo_x - 22 * 72 / 25.4) < 0.1 and abs(_anschrift_x - 118 * 72 / 25.4) < 0.1,
               f"Logo links oben, Anschrift rechts ({_logo_x:.1f} / {_anschrift_x:.1f} pt)")
        pruefe(_zp3.index(b"(Dies ist keine Rechnung") < _zp3.index(b"(Zu zahlen)"),
               "der Hinweis steht vor den Betraegen, wie eingestellt")
        pruefe(_ka.get("/zahlungsanforderung/vorlage").text.count('selected') >= 6,
               "die Seite zeigt die gespeicherte Anordnung")
        _lf = _ka.post("/zahlungsanforderung/vorlage/logo", files={"logo": ("x.gif", b"GIF89a", "image/gif")})
        pruefe("Nur PNG oder JPG" in _lf.text and _za.logo_pfad().read_bytes() == _lp,
               "ein fremdes Format wird abgelehnt, das bisherige Logo bleibt")
        # Nicht beschreibbare Ablage (Rocky: branding/ fehlte in ReadWritePaths):
        # Klartext statt 500, das bisherige Logo bleibt. Ein Pfad unter einer
        # DATEI scheitert auf jedem System mit OSError, auch als root.
        _br_alt = pfade.BRANDING_DIR
        _br_sperre = _sandkasten / "branding_ist_datei"
        _br_sperre.write_text("x")
        pfade.BRANDING_DIR = _br_sperre / "branding"
        try:
            _lr = _ka.post("/zahlungsanforderung/vorlage/logo", files={"logo": ("logo.png", _lp, "image/png")})
            _le = _ka.post("/zahlungsanforderung/vorlage/logo", data={"aktion": "entfernen"})
        finally:
            pfade.BRANDING_DIR = _br_alt
        pruefe(_lr.status_code == 200 and "nicht beschreibbar" in _lr.text
               and _le.status_code == 200 and "nicht beschreibbar" in _le.text
               and _za.logo_pfad().read_bytes() == _lp,
               "Logo-Ablage nicht beschreibbar: Meldung statt Internal Server Error")
        _ka.post("/zahlungsanforderung/vorlage/logo", data={"aktion": "entfernen"})
        _ka.post("/zahlungsanforderung/vorlage", data={"aktion": "vorgabe"})
        pruefe(_za.logo_pfad() is None and _za.vorlage_laden() == _za.VORLAGE_VORGABE,
               "Logo entfernen und Vorgaben wiederherstellen")
        auth.anlegen("seher", "Geheim!123", "ansehen")
    with TestClient(app, client=("127.0.0.1", 50000)) as _kb:
        _kb.post("/login", data={"benutzer": "seher", "passwort": "Geheim!123"})
        _vor7 = _za.naechste_nummer(_hcfg)
        _z7 = _kb.post("/zahlungsanforderung/senden", data=dict(_hform, aktion="senden"))
        pruefe("Keine Berechtigung" in _z7.text and _za.naechste_nummer(_hcfg) == _vor7,
               "Versenden duerfen nur Verwalter")
        pruefe(_kb.get("/zahlungsanforderung/vorlage", follow_redirects=False).status_code == 303
               and _kb.post("/zahlungsanforderung/vorlage", data=_za.VORGABE,
                            follow_redirects=False).status_code == 303
               and _kb.post("/zahlungsanforderung/vorlage/logo", data={"aktion": "entfernen"},
                            follow_redirects=False).status_code == 303
               and _kb.post("/zahlungsanforderung/vorlage/nummer", data={"naechste": "1"},
                            follow_redirects=False).status_code == 303
               and _za.naechste_nummer(_hcfg) == _vor7,
               "die Vorlage aendern duerfen nur Verwalter")
finally:
    opera.db.abfrage, config.laden, _mailer.senden = _echt_h
    with _za._verbindung() as con:
        con.execute("DELETE FROM zahlungsanforderungen")
        con.execute("DELETE FROM za_nummernkreis")

print("8x) Storno eines Anzahlungsbelegs: negativer DEPOSIT-Beleg am selben Folio")
_dep = lambda nr, betrag, tag: {"billingreferenceid": nr, "total_gross": betrag,
                                "billingreferenceissuedate": f"2031-01-{tag:02d}"}
_s1 = opera.stornos_aufheben([_dep(1, 100.0, 1), _dep(2, -100.0, 2)])
pruefe(_s1 == [], "Anzahlung und ihr Storno heben sich auf")
_s2 = opera.stornos_aufheben([_dep(1, 100.0, 1), _dep(2, -100.0, 2), _dep(3, 100.0, 3)])
pruefe([a["billingreferenceid"] for a in _s2] == [3],
       "Storno und Neuausgabe (etwa auf die Firma): nur der neue Beleg bleibt")
_s3 = opera.stornos_aufheben([_dep(1, 100.0, 1), _dep(2, 50.0, 2), _dep(3, -50.0, 3)])
pruefe([a["billingreferenceid"] for a in _s3] == [1], "nur der betragsgleiche wird aufgehoben")
_s4 = opera.stornos_aufheben([_dep(1, 100.0, 1), _dep(2, -30.0, 2)])
pruefe([a["billingreferenceid"] for a in _s4] == [1, 2],
       "ein Storno ohne Gegenstueck bleibt stehen — die Vorpruefung haelt die Rechnung dann an")
_s5 = opera.stornos_aufheben([_dep(1, 853.02, 1), _dep(2, 853.02, 1), _dep(3, -853.02, 1)])
pruefe([a["billingreferenceid"] for a in _s5] == [1],
       "1:1: ein Storno gegen zwei gleich hohe hebt nur EINEN auf, den letzten davor")
_s6 = opera.stornos_aufheben([_dep(5, -100.0, 1), _dep(7, 100.0, 1)])
pruefe([a["billingreferenceid"] for a in _s6] == [5, 7],
       "ein Beleg NACH dem Storno wird nicht aufgehoben, gleiches Datum hin oder her")
pruefe(opera.anzahlung_zuordnen(opera.stornos_aufheben(
           [_dep(1, 100.0, 1), _dep(2, -100.0, 2), _dep(3, 100.0, 3)]), 300.0, 200.0)
       == ([_dep(3, 100.0, 3)], ""),
       "zugeordnet wird nur, was nach dem Storno bleibt, ohne Befund")

print("8y) Versandadresse aus den Mailfeldern (Profil, Reservierung)")
from app import ablauf as _ab
_mcfg = json.loads(json.dumps(cfg))
_mcfg["property"].update(udf_mail_profil="UDFC06", udf_mail_reservierung="UDFC10")
_werte = {"profil": "", "resv": "", "fehler": False}


def _p_udf(name_id, spalte):
    if _werte["fehler"]:
        raise RuntimeError("ORA-12170")
    return _werte["profil"] if spalte == "UDFC06" else "X"


def _r_udf(bill_no, spalte):
    return _werte["resv"]


_echt_m = (opera.profil_udf_streng, opera.reservierung_udf, opera.empfaenger, opera.gast_mails)
opera.profil_udf_streng, opera.reservierung_udf = _p_udf, _r_udf
try:
    pruefe(not _ab.mailfelder_aktiv(cfg) and _ab.mailfelder_aktiv(_mcfg),
           "ohne eingestellte Felder bleibt die bisherige Auswahl")
    _werte.update(profil="rechnung@firma.example", resv="empfang@firma.example")
    pruefe(_ab.versandadresse(_mcfg, 1, 7) == ("empfang@firma.example", "Mailfeld an der Reservierung"),
           "das Mailfeld an der Reservierung hat Vorrang vor dem am Profil")
    _werte.update(resv="")
    pruefe(_ab.versandadresse(_mcfg, 1, 7) == ("rechnung@firma.example", "Mailfeld am Profil"),
           "ist es leer, gilt das am Profil")
    _werte.update(profil="")
    _werte.update(resv="")
    pruefe(_ab.versandadresse(_mcfg, 1, 7) == (None, _ab.HINWEIS_MAILFELD_LEER),
           "sind beide leer: Sichtpruefung, keine eigene Wahl")
    _werte.update(profil="a@firma.example; b@firma.example", resv="")
    _adr, _grund = _ab.versandadresse(_mcfg, 1, 7)
    pruefe(_adr is None and _grund.startswith(_ab.HINWEIS_MAILFELD_UNGUELTIG) and "am Profil" in _grund,
           "ein gefuelltes, unbrauchbares Profilfeld wird nicht still uebergangen")
    _werte.update(profil="rechnung@firma.example", resv="empfang@firma.example; x@firma.example")
    _adr, _grund = _ab.versandadresse(_mcfg, 1, 7)
    pruefe(_adr is None and "an der Reservierung" in (_grund or ""),
           "ein unbrauchbares Reservierungsfeld faellt nicht still auf das Profil zurueck")
    _werte.update(fehler=True)
    pruefe(_ab.versandadresse(_mcfg, 1, 7) == (None, None),
           "nicht lesbar ist nicht leer: keine Sichtpruefung wegen eines Aussetzers")
    _werte.update(fehler=False, profil="Rechnung@Firma.example", resv="empfang@firma.example")
    opera.empfaenger = lambda bill_no: [{"email": "rechnung@firma.example", "quelle": "Profil", "rolle": "Zahler"},
                                        {"email": "ap@firma.example", "quelle": "Profil", "rolle": "Zahler"}]
    opera.gast_mails = lambda bill_no: [{"email": "gast@privat.example", "quelle": "Gast an der Reservierung",
                                         "rolle": "Gast"}]
    _liste = [x["email"].lower() for x in _ab.adressen_zur_auswahl(_mcfg, 1, 7)]
    pruefe(_liste == ["empfang@firma.example", "rechnung@firma.example", "ap@firma.example",
                      "gast@privat.example"],
           f"zur Auswahl: Mailfelder zuerst, dann die bisherigen, zuletzt der Gast, ohne Doppelte ({_liste})")
    pruefe("gast@privat.example" not in [x["email"] for x in _ab.adressen_zur_auswahl(cfg, 1, 7)],
           "ohne Mailfelder bleibt der Gast aus der Auswahl wie bisher")
    # Auffrischen: Feld nachtraeglich gefuellt -> raus aus der Sichtpruefung
    store.rechnung_anlegen({"bill_no": 960200, "resort": "IHRHAUS", "kunde": "M", "total_gross": 50.0}, 0)
    store.setzen(960200, status="pruefung", fehler=_ab.HINWEIS_MAILFELD_LEER, name_id=7)
    _werte.update(profil="", resv="")
    _z = {"pruefung": 0}
    _ab._auffrischen({"bill_no": 960200, "name_id": 7}, cfg["automatik"], cfg["auswahl"], _z, _mcfg)
    pruefe(store.rechnung(960200)["status"] == "pruefung" and not store.rechnung(960200)["empfaenger"],
           "leer bleibt leer: weiter in der Sichtpruefung")
    _werte.update(resv="empfang@firma.example")
    _ab._auffrischen({"bill_no": 960200, "name_id": 7}, cfg["automatik"], cfg["auswahl"], _z, _mcfg)
    _r = store.rechnung(960200)
    pruefe(_r["empfaenger"] == "empfang@firma.example" and _r["status"] == "neu" and not _r["fehler"],
           "nachtraeglich gefuellt: Empfaenger gesetzt, Hinweis weg, zurueck aus der Sichtpruefung")
    store.setzen(960200, empfaenger=None, status="pruefung",
                 fehler=_ab.hinweis_dazu("Firma hängt an der Reservierung", _ab.HINWEIS_MAILFELD_LEER))
    _ab._auffrischen({"bill_no": 960200, "name_id": 7}, cfg["automatik"], cfg["auswahl"], _z, _mcfg)
    _r = store.rechnung(960200)
    pruefe(_r["empfaenger"] == "empfang@firma.example" and _r["status"] == "pruefung"
           and _r["fehler"] == "Firma hängt an der Reservierung",
           "steht ein anderer Grund daneben, bleibt die Sichtpruefung")
finally:
    opera.profil_udf_streng, opera.reservierung_udf, opera.empfaenger, opera.gast_mails = _echt_m
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no = 960200")
# Konfiguration: nur gueltige Felder, nicht das Leitweg-Feld
with TestClient(app, client=("127.0.0.1", 50000)) as _km:
    _km.post("/login", data={"benutzer": "pruefer", "passwort": "Geheim!123"})
    _seite_k = _km.get("/konfiguration").text
    pruefe('name="property.udf_mail_profil"' in _seite_k and 'name="property.udf_mail_reservierung"' in _seite_k,
           "die Konfigurationsseite hat beide Mailfelder")
    _km.post("/konfiguration", data={"property.udf_mail_profil": "udfc06",
                                     "property.udf_mail_reservierung": "UDFC10"}, follow_redirects=False)
    _p = config.laden()["property"]
    pruefe(_p.get("udf_mail_profil") == "UDFC06" and _p.get("udf_mail_reservierung") == "UDFC10",
           "gueltige Felder werden gespeichert, gross geschrieben")
    _a = _km.post("/konfiguration", data={"property.udf_mail_profil": "UDFC99"}, follow_redirects=False)
    pruefe("NICHT GESPEICHERT" in _uq(_a.headers.get("location", ""))
           and config.laden()["property"]["udf_mail_profil"] == "UDFC06",
           "ein unzulaessiges Feld wird abgelehnt")
    _a = _km.post("/konfiguration", data={"property.udf_mail_profil": "UDFC05",
                                          "property.udf_leitweg": "UDFC05"}, follow_redirects=False)
    pruefe("NICHT GESPEICHERT" in _uq(_a.headers.get("location", "")),
           "Mailfeld und Leitweg-Feld duerfen nicht dasselbe sein")
    _km.post("/konfiguration", data={"property.udf_mail_profil": "", "property.udf_mail_reservierung": "",
                                     "property.udf_leitweg": ""}, follow_redirects=False)

print("8w) Rolle bearbeiten: versenden ja, Konfiguration nein; Rolle aendern")
_quelle_r = (BASE / "app" / "main.py").read_text(encoding="utf-8")
for _route in ("/aufnehmen", "/einlesen", "/automatik/jetzt", "/nachpruefen", "/rechnung/{bill_no}/senden",
               "/rechnung/{bill_no}/freigeben", "/rechnung/{bill_no}/empfaenger", "/rechnung/{bill_no}/zuruecklegen",
               "/rechnung/{bill_no}/storno", "/rechnung/{bill_no}/buyerreference"):
    _stueck = _quelle_r.split(f'@app.post("{_route}")', 1)[1].split("@app.", 1)[0]
    pruefe("_darf_bearbeiten(request)" in _stueck and "_darf_verwalten(request)" not in _stueck,
           f"{_route} duerfen bearbeiten und verwalten")
for _route in ("/konfiguration", "/automatik", "/update/anwenden", "/neustart", "/benutzer/anlegen",
               "/benutzer/rolle_setzen", "/benutzer/loeschen", "/benutzer/passwort_setzen"):
    _stueck = _quelle_r.split(f'@app.post("{_route}")', 1)[1].split("@app.", 1)[0]
    pruefe("_darf_verwalten(request)" in _stueck, f"{_route} bleibt den Verwaltern vorbehalten")
auth.anlegen("sachbearbeiter", "Geheim!123", "bearbeiten")
auth.anlegen("zweiter_verw", "Geheim!123", "verwalten")
try:
    with TestClient(app, client=("127.0.0.1", 50000)) as _kr:
        _kr.post("/login", data={"benutzer": "sachbearbeiter", "passwort": "Geheim!123"})
        _start = _kr.get("/").text
        pruefe("Jetzt einlesen" in _start and "Durchlauf starten" in _start,
               "bearbeiten sieht Einlesen und Durchlauf")
        pruefe('action="/automatik"' not in _start, "bearbeiten sieht den Automatik-Schalter nicht")
        _a = _kr.post("/konfiguration", data={"property.udf_leitweg": "UDFC07"}, follow_redirects=False)
        pruefe("Keine Berechtigung" in _uq(_a.headers.get("location", ""))
               and config.laden()["property"].get("udf_leitweg") != "UDFC07",
               "bearbeiten darf die Konfiguration nicht aendern")
        _a = _kr.post("/benutzer/rolle_setzen", data={"name": "sachbearbeiter", "rolle": "verwalten"},
                      follow_redirects=False)
        pruefe(auth.benutzer_laden()["sachbearbeiter"]["rolle"] == "bearbeiten",
               "bearbeiten kann sich nicht selbst hochstufen")
        _a = _kr.post("/rechnung/1/zuruecklegen", follow_redirects=False)
        pruefe("Keine Berechtigung" not in _uq(_a.headers.get("location", "")),
               "bearbeiten wird beim Zuruecklegen nicht abgewiesen")
    with TestClient(app, client=("127.0.0.1", 50000)) as _kv:
        _kv.post("/login", data={"benutzer": "pruefer", "passwort": "Geheim!123"})
        _seite_b = _kv.get("/benutzer").text
        pruefe('action="/benutzer/rolle_setzen"' in _seite_b and 'value="bearbeiten"' in _seite_b,
               "die Benutzerseite bietet den Rollenwechsel und die Rolle bearbeiten")
        _tok_r = auth.anmelden("sachbearbeiter", "Geheim!123", "127.0.0.1")
        _kv.post("/benutzer/rolle_setzen", data={"name": "sachbearbeiter", "rolle": "ansehen"},
                 follow_redirects=False)
        pruefe(auth.benutzer_laden()["sachbearbeiter"]["rolle"] == "ansehen"
               and auth.sitzung(_tok_r)["rolle"] == "ansehen",
               "Rollenwechsel wird gespeichert und wirkt sofort auf die offene Sitzung")
        _kv.post("/benutzer/rolle_setzen", data={"name": "sachbearbeiter", "rolle": "chef"},
                 follow_redirects=False)
        pruefe(auth.benutzer_laden()["sachbearbeiter"]["rolle"] == "ansehen", "unbekannte Rolle wird abgelehnt")
        _kv.post("/benutzer/rolle_setzen", data={"name": "pruefer", "rolle": "ansehen"}, follow_redirects=False)
        pruefe(auth.benutzer_laden()["pruefer"]["rolle"] == "verwalten", "die eigene Rolle aendert man nicht selbst")
    _ud_r = auth.benutzer_laden()
    _verw_r = [n for n, d in _ud_r.items() if d.get("rolle") == "verwalten"]
    for _n in _verw_r[1:]:
        _ud_r[_n]["rolle"] = "ansehen"
    _config._schreiben(auth.USER_DATEI, json.dumps(_ud_r))
    pruefe(auth.rolle_setzen(_verw_r[0], "bearbeiten") is not None
           and auth.benutzer_laden()[_verw_r[0]]["rolle"] == "verwalten",
           "der letzte Verwalter laesst sich nicht herabstufen")
    for _n in _verw_r[1:]:
        auth.rolle_setzen(_n, "verwalten")
finally:
    auth.loeschen("sachbearbeiter")
    auth.loeschen("zweiter_verw")

print("8v) Oracle-Client fuer DPY-3015 suchen, laden, probieren, eintragen")
import time as _time_up
from app import oracle_client as _oc
import struct as _struct, tempfile as _tf_oc
from pathlib import Path as _P_oc
def _pe(maschine):
    kopf = bytearray(512); kopf[:2] = b"MZ"; _struct.pack_into("<I", kopf, 0x3C, 0x80)
    kopf[0x80:0x84] = b"PE\0\0"; _struct.pack_into("<H", kopf, 0x84, maschine); return bytes(kopf)
with _tf_oc.TemporaryDirectory() as _d_oc:
    _d_oc = _P_oc(_d_oc)
    for _n, _inhalt in (("x64.dll", _pe(0x8664)), ("x86.dll", _pe(0x14C)),
                        ("elf64.so", b"\x7fELF\x02" + bytes(60)), ("elf32.so", b"\x7fELF\x01" + bytes(60)),
                        ("murks.dll", b"kein Programm")):
        (_d_oc / _n).write_bytes(_inhalt)
    pruefe(_oc.ist_64bit(_d_oc / "x64.dll") and _oc.ist_64bit(_d_oc / "elf64.so"),
           "64-Bit-Client wird am Dateikopf erkannt (PE x64, ELF 64)")
    pruefe(not _oc.ist_64bit(_d_oc / "x86.dll") and not _oc.ist_64bit(_d_oc / "elf32.so")
           and not _oc.ist_64bit(_d_oc / "murks.dll") and not _oc.ist_64bit(_d_oc / "fehlt.dll"),
           "32-Bit-Client, fremde und fehlende Dateien gelten nicht als brauchbar")
    # Suche: der eigene Ordner unter BASIS/oracle kommt zuerst
    _echt_ziel = _oc.ZIEL
    try:
        _oc.ZIEL = _d_oc / "oracle"
        (_oc.ZIEL / "instantclient_23_0").mkdir(parents=True)
        (_oc.ZIEL / "instantclient_23_0" / _oc.BIBLIOTHEK).write_bytes(
            _pe(0x8664) if _oc.WINDOWS else b"\x7fELF\x02" + bytes(60))
        _gef = _oc.suchen()
        pruefe(bool(_gef) and _gef[0][0].name == "instantclient_23_0" and _gef[0][1],
               "die Suche findet den eigenen Client unter BASIS/oracle zuerst, als 64 Bit")
    finally:
        _oc.ZIEL = _echt_ziel
    # Probe in eigenem Prozess: ein Ordner ohne Client scheitert mit Grund,
    # ohne den laufenden Prozess auf den Thick-Modus festzulegen.
    try:
        _oc.probieren({"datenbank": {"host": "127.0.0.1", "port": 1, "service_name": "X",
                                     "benutzer": "u", "passwort": "p"}}, _d_oc / "leer")
        pruefe(False, "Probe mit leerem Ordner muss scheitern")
    except RuntimeError as _e_oc:
        pruefe(bool(str(_e_oc)), f"Probe mit leerem Ordner scheitert mit Grund ({str(_e_oc)[:60]})")
    from app import db as _db_oc
    pruefe(not _db_oc._thick, "die Probe legt den Dienst selbst nicht auf den Thick-Modus fest")
# Ablauf: 32 Bit wird uebergangen, der erste 64-Bit-Client mit gelungener
# Anmeldung gewinnt; ohne Client unter Linux kommt die Anleitung.
_echt_suchen, _echt_prob, _echt_vc = _oc.suchen, _oc.probieren, _oc.vc_laufzeit_da
try:
    _oc.vc_laufzeit_da = lambda: True
    _oc.suchen = lambda: [(_P_oc("/x/client32"), False), (_P_oc("/x/kaputt"), True), (_P_oc("/x/gut"), True)]
    def _prob(cfg, p):
        if p.name == "kaputt":
            raise RuntimeError("DPI-1047: Cannot locate a 64-bit Oracle Client library")
        return "19.0.0.0.0"
    _oc.probieren = _prob
    _ord, _schr = _oc.einrichten({})
    pruefe(_ord == _P_oc("/x/gut") and any("32 Bit" in s for s in _schr) and any("DPI-1047" in s for s in _schr),
           "einrichten nimmt den ersten 64-Bit-Client, mit dem die Anmeldung gelingt, und nennt die anderen")
    if not _oc.WINDOWS:
        _oc.suchen = lambda: []
        _ord, _schr = _oc.einrichten({})
        pruefe(_ord is None and any("dnf install" in s for s in _schr),
               "ohne Client unter Linux: nichts geladen, die Meldung sagt, was zu tun ist")
finally:
    _oc.suchen, _oc.probieren, _oc.vc_laufzeit_da = _echt_suchen, _echt_prob, _echt_vc
# Zip-Pruefung: Oracle signiert das Zip (JAR-Signatur), nicht die DLLs.
import base64 as _b64, hashlib as _hl, zipfile as _zf
def _zip_bauen(pfad, dateien, extra=None, sf_falsch=False):
    mf = "Manifest-Version: 1.0\r\n\r\n" + "".join(
        f"Name: {n}\r\nSHA-256-Digest: {_b64.b64encode(_hl.sha256(d).digest()).decode()}\r\n\r\n"
        for n, d in dateien.items())
    sfd = _b64.b64encode(_hl.sha256(mf.encode()).digest()).decode()
    sf = f"Signature-Version: 1.0\r\nSHA-256-Digest-Manifest: {'AAAA' if sf_falsch else sfd}\r\n\r\n"
    with _zf.ZipFile(pfad, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", mf); z.writestr("META-INF/X.SF", sf); z.writestr("META-INF/X.RSA", b"p7")
        for n, d in {**dateien, **(extra or {})}.items():
            z.writestr(n, d)
_cms_ok = lambda sf, p7: None
with _tf_oc.TemporaryDirectory() as _d_z:
    _d_z = _P_oc(_d_z); _inh = {"ic/oci.dll": _pe(0x8664), "ic/oraociei.dll": b"x" * 5000}
    _zip_bauen(_d_z / "gut.zip", _inh)
    try:
        _oc._zip_pruefen(_d_z / "gut.zip", _cms_ok); _ok_z = True
    except Exception as _e_z:
        _ok_z = str(_e_z)
    pruefe(_ok_z is True, f"signiertes Zip mit passendem Manifest wird angenommen ({_ok_z})")
    for _art, _kw, _erw in (("veraendert", {"extra": {"ic/oci.dll": _pe(0x14C)}}, "veraendert"),
                            ("dazu", {"extra": {"ic/boese.dll": b"MZ"}}, "nicht im signierten Manifest"),
                            ("sf", {"sf_falsch": True}, "passt nicht zur Signaturdatei")):
        _zip_bauen(_d_z / f"{_art}.zip", _inh, **_kw)
        try:
            _oc._zip_pruefen(_d_z / f"{_art}.zip", _cms_ok); _m_z = ""
        except Exception as _e_z:
            _m_z = str(_e_z)
        pruefe(_erw in _m_z, f"Zip abgelehnt: {_art} ({_m_z[:50]})")
    with _zf.ZipFile(_d_z / "ohne.zip", "w") as _z:
        _z.writestr("ic/oci.dll", _pe(0x8664))
    try:
        _oc._zip_pruefen(_d_z / "ohne.zip", _cms_ok); _m_z = ""
    except Exception as _e_z:
        _m_z = str(_e_z)
    pruefe("nicht signiert" in _m_z, "unsigniertes Zip wird abgelehnt")
pruefe(_oc.unterzeichner_ok('CN="Oracle America, Inc.", O="Oracle America, Inc.", L=Redwood City, C=US')
       and _oc.unterzeichner_ok("CN=Oracle America, Inc., O=Oracle America, Inc., C=US"),
       "Unterzeichner Oracle America wird erkannt (mit und ohne Anfuehrungszeichen)")
pruefe(not _oc.unterzeichner_ok("CN=x, O=Oracle America Fake Ltd")
       and not _oc.unterzeichner_ok("CN=x, O=Evil, OU=Oracle America, Inc."),
       "fremde Unterzeichner mit aehnlichem Namen werden abgelehnt")
# Route und Seite
_quelle_oc = (BASE / "app" / "main.py").read_text(encoding="utf-8")
_stueck_oc = _quelle_oc.split('@app.post("/konfiguration/oracle_client")', 1)[1].split("@app.", 1)[0]
pruefe("_darf_verwalten(request)" in _stueck_oc and "laeuft_gerade()" in _stueck_oc,
       "Oracle-Client einrichten nur fuer Verwalter und nicht waehrend eines Automatiklaufs")
_stueck_db = _quelle_oc.split('@app.post("/konfiguration/dbtest")', 1)[1].split("@app.", 1)[0]
pruefe("ist_dpy3015" in _stueck_db and "Oracle-Client einrichten" in _stueck_db,
       "Datenbank testen verweist bei DPY-3015 auf den Knopf")
_echt_einr, _echt_ns_oc = _oc.einrichten, updater.neustart
_vorher_db = dict(config.laden()["datenbank"])
_ns_oc = []
try:
    updater.neustart = lambda *a, **k: _ns_oc.append(1)
    with TestClient(app, client=("127.0.0.1", 50000)) as _ko:
        _ko.post("/login", data={"benutzer": "pruefer", "passwort": "Geheim!123"})
        _seite_oc = _ko.get("/konfiguration?meldung=Fehler: DPY-3015: password verifier type 0x939").text
        pruefe('action="/konfiguration/oracle_client"' in _seite_oc and "Visual-C++" in _seite_oc,
               "die Konfigurationsseite bietet Oracle-Client einrichten mit Ansage (auch Visual C++)")
        _oc.einrichten = lambda cfg: (None, ["/x/client32: 32 Bit, nicht verwendbar"])
        _a = _ko.post("/konfiguration/oracle_client", follow_redirects=False)
        _time_up.sleep(1.2)
        pruefe(_a.status_code == 303 and "nicht eingerichtet" in _uq(_a.headers.get("location", ""))
               and config.laden()["datenbank"].get("thick_mode") == _vorher_db.get("thick_mode")
               and not _ns_oc, "scheitert die Probe, bleibt die Konfiguration unveraendert und kein Neustart")
        _oc.einrichten = lambda cfg: (_P_oc("C:/XRechnung/oracle/instantclient_23_0"), ["Anmeldung gelungen"])
        _a = _ko.post("/konfiguration/oracle_client", follow_redirects=False)
        _time_up.sleep(1.5)
        _db_neu = config.laden()["datenbank"]
        pruefe(_a.status_code == 200 and "startet jetzt neu" in _a.text and _db_neu.get("thick_mode") is True
               and _db_neu.get("oracle_client_pfad", "").endswith("instantclient_23_0") and _ns_oc == [1],
               "gelingt die Probe: Thick-Modus und Pfad eingetragen, Dienst startet neu")
        pruefe(_db_neu.get("passwort") == _vorher_db.get("passwort"), "das DB-Passwort bleibt dabei erhalten")
finally:
    _oc.einrichten, updater.neustart = _echt_einr, _echt_ns_oc
    _cfg_oc = config.laden()
    _cfg_oc["datenbank"]["thick_mode"] = _vorher_db.get("thick_mode", False)
    _cfg_oc["datenbank"]["oracle_client_pfad"] = _vorher_db.get("oracle_client_pfad", "")
    config.speichern(_cfg_oc)

# --------------------------------------------------------- Monatsbericht
# Einmal im Monat eine Mail ueber den VORMONAT: erstellt, versendet, Name des
# Betriebs. Gezaehlt aus der Arbeitsliste; jede Rechnung einmal.
from app import monatsbericht as _mb
from datetime import date as _d_mb, datetime as _dt_mb
pruefe(_mb.vormonat(_d_mb(2031, 1, 15)) == (_d_mb(2030, 12, 1), _d_mb(2030, 12, 31))
       and _mb.vormonat(_d_mb(2031, 3, 1)) == (_d_mb(2031, 2, 1), _d_mb(2031, 2, 28)),
       "Monatsbericht: berichtet wird immer der vorhergehende Kalendermonat")
_mb_nr = (971001, 971002, 971003, 971004, 971005)
def _mb_aufraeumen():
    with store.verbindung() as con:
        con.execute("DELETE FROM rechnungen WHERE bill_no BETWEEN 971001 AND 971005")
        con.execute("DELETE FROM protokoll WHERE bill_no BETWEEN 971001 AND 971005")
        con.execute("DELETE FROM protokoll WHERE aktion LIKE 'monatsbericht%' AND text LIKE '2031-%'")
_mb_aufraeumen()
for _nr in _mb_nr:
    store.rechnung_anlegen({"bill_no": _nr, "resort": "IHRHAUS", "invoice_no": f"M{_nr}",
                            "issuedate": "2031-02-10", "total_net": 10.0, "total_gross": 11.9,
                            "kunde": "Bericht GmbH", "city_ledger": 0.0, "firmenbezug": "EMPFAENGER"}, 0)
store.setzen(971001, status="gesendet", gesendet_am="2031-02-11T10:00:00", zuerst_gesehen="2031-02-10T09:00:00")
store.setzen(971002, status="gesendet", gesendet_am="2031-02-28T23:59:00", zuerst_gesehen="2031-02-10T09:00:00")
store.setzen(971003, status="pruefung", zuerst_gesehen="2031-02-10T09:00:00")
store.setzen(971004, status="gesendet", gesendet_am="2031-03-01T00:00:01", zuerst_gesehen="2031-01-31T09:00:00")
store.setzen(971005, status="bereit", issuedate="2031-01-20", zuerst_gesehen="2031-01-20T09:00:00")
with store.verbindung() as con:
    for _z, _nr, _ben, _akt, _txt in (
            ("2031-02-11T09:59:00", 971001, "system", "xml_erzeugt", "XRechnung 3.0.2 abgelegt"),
            ("2031-02-11T10:00:00", 971001, "automatik", "versand", "XRechnung 3.0.2 an a@b.example"),
            ("2031-02-28T23:59:00", 971002, "pruefer", "versand", "XRechnung 3.0.2 an a@b.example"),
            ("2031-02-12T08:00:00", 971003, "system", "xml_erzeugt", "XRechnung 3.0.2 abgelegt"),
            ("2031-02-13T08:00:00", 971003, "system", "xml_erzeugt", "XRechnung 3.0.2 abgelegt"),
            ("2031-02-14T08:00:00", 971005, "system", "geprueft", "alt"),
            ("2031-03-01T00:00:00", 971004, "system", "xml_erzeugt", "XRechnung 3.0.2 abgelegt")):
        con.execute("INSERT INTO protokoll (zeit, bill_no, benutzer, aktion, erfolg, text) "
                    "VALUES (?,?,?,?,1,?)", (_z, _nr, _ben, _akt, _txt))
try:
    _zmb = _mb.zahlen(_d_mb(2031, 2, 1), _d_mb(2031, 2, 28))
    pruefe(_zmb["erstellt"] == 4, f"Monatsbericht: erstellt zaehlt jede Rechnung einmal, ohne Folgemonat ({_zmb})")
    pruefe(_zmb["versendet"] == 2 and _zmb["automatisch"] == 1 and _zmb["von_hand"] == 1,
           f"Monatsbericht: versendet mit Monatsgrenzen, automatisch und von Hand getrennt ({_zmb})")
    pruefe(_zmb["offen"] == 1 and _zmb["eingelesen"] == 3,
           f"Monatsbericht: noch offen und eingelesen ({_zmb})")
    _cfg_mb = json.loads(json.dumps(config.laden()))
    _cfg_mb["bericht"] = {"aktiv": True, "empfaenger": ["chef@haus.example", "buero@haus.example"],
                          "tag": 5, "stunde": 6, "betriebsname": "Musterhotel Mitte"}
    _jetzt_mb = _dt_mb(2031, 3, 5, 7, 0)
    pruefe(_mb.faellig(_cfg_mb, _jetzt_mb) == (_d_mb(2031, 2, 1), _d_mb(2031, 2, 28))
           and _mb.faellig(_cfg_mb, _dt_mb(2031, 3, 5, 5, 0)) is None
           and _mb.faellig(_cfg_mb, _dt_mb(2031, 3, 4, 23, 0)) is None
           and _mb.faellig(_cfg_mb, _dt_mb(2031, 3, 20, 3, 0)) is not None,
           "Monatsbericht: faellig ab Tag und Stunde, danach bis Monatsende nachgeholt")
    pruefe(_mb.faellig(dict(_cfg_mb, bericht=dict(_cfg_mb["bericht"], aktiv=False)), _jetzt_mb) is None,
           "Monatsbericht: abgeschaltet geht nichts")
    _mb_mails = []
    _echt_send_mb = _mailer.senden
    _mailer.senden = lambda cfg, **k: _mb_mails.append(k) or "<id@mb>"
    try:
        _mb.senden(_cfg_mb, _d_mb(2031, 2, 1), _d_mb(2031, 2, 28), an=["probe@haus.example"])
        pruefe(len(_mb_mails) == 1 and _mb.faellig(_cfg_mb, _jetzt_mb) is not None,
               "Monatsbericht: eine Probe an eine Adresse zaehlt nicht als versendet")
        _mb_mails.clear()
        pruefe(_mb.pruefen_und_senden(_cfg_mb, _jetzt_mb) is True
               and [m["an"] for m in _mb_mails] == ["chef@haus.example", "buero@haus.example"],
               "Monatsbericht: geht an alle eingetragenen Empfaenger")
        _b0 = _mb_mails[0]
        pruefe(_b0.get("ohne_bcc") is True and _b0.get("xml") is None
               and "Februar 2031" in _b0["vorlage"][0] and "Musterhotel Mitte" in _b0["vorlage"][0]
               and "XRechnungen erstellt:" in _b0["vorlage"][1] and "01.02.2031 bis 28.02.2031" in _b0["vorlage"][1],
               "Monatsbericht: Betreff mit Monat und Betrieb, Zahlen im Text, ohne Blindkopie und Anhang")
        _mb_mails.clear()
        pruefe(_mb.pruefen_und_senden(_cfg_mb, _dt_mb(2031, 3, 6, 7, 0)) is False and not _mb_mails,
               "Monatsbericht: derselbe Monat geht nicht ein zweites Mal")
        # Scheitert der Versand (Januar, gemeldet im Februar), nicht bei jedem Takt erneut.
        _mailer.senden = lambda cfg, **k: (_ for _ in ()).throw(_mailer.MailFehler("Server weg"))
        _gescheitert = (_mb.pruefen_und_senden(_cfg_mb, _dt_mb(2031, 2, 5, 7, 0)) is False
                        and _mb.faellig(_cfg_mb, _dt_mb(2031, 2, 5, 8, 0)) is None)
        from datetime import timedelta as _td_mb
        with store.verbindung() as con:
            con.execute("UPDATE protokoll SET zeit = ? WHERE aktion = 'monatsbericht' AND erfolg = 0 "
                        "AND text LIKE '2031-01:%'",
                        ((_dt_mb.now() - _td_mb(hours=7)).isoformat(timespec="seconds"),))
        pruefe(_gescheitert and _mb.faellig(_cfg_mb, _dt_mb(2031, 2, 5, 9, 0)) is not None,
               "Monatsbericht: nach einem Fehlschlag erst nach einigen Stunden erneut")
    finally:
        _mailer.senden = _echt_send_mb
    _cfg_mb2 = json.loads(json.dumps(_cfg_mb))
    _cfg_mb2["bericht"].update(tag=29, empfaenger=["kein-mail"])
    _fmb = _mb.pruefen(_cfg_mb2)
    pruefe(any("1 bis 28" in f for f in _fmb) and any("kein-mail" in f for f in _fmb),
           f"Monatsbericht: Tag ueber 28 und ungueltige Adresse werden abgelehnt ({_fmb})")
    _cfg_mb2["bericht"].update(tag=3, empfaenger=[])
    pruefe(any("kein Empfänger" in f for f in _mb.pruefen(_cfg_mb2)),
           "Monatsbericht: eingeschaltet ohne Empfaenger wird abgelehnt")
    _cfg_mb3 = json.loads(json.dumps(_cfg_mb)); _cfg_mb3["bericht"]["betriebsname"] = ""
    _cfg_mb3["property"]["haus"] = "Haus aus der Konfiguration"
    pruefe(_mb.betriebsname(_cfg_mb3) == "Haus aus der Konfiguration",
           "Monatsbericht: ohne eigenen Namen gilt der Name des Hauses")
    # Ohne Blindkopie auch wirklich: durch den echten Mailer, mit falschem Server.
    _smtp_protokoll.clear()
    _smtplib.SMTP = _smtplib.SMTP_SSL = _FalscherServer
    _FalscherServer.ablehnen = set()
    try:
        _mcfg_mb = json.loads(json.dumps(_mcfg)); _mcfg_mb["mail"]["erlaubte_empfaenger"] = []
        _mailer.senden(_mcfg_mb, an="chef@haus.example", bill_no=0, issuedate="", xml=None, xml_name="",
                       vorlage=("Betreff", "Text"), ohne_bcc=True)
    finally:
        _smtplib.SMTP, _smtplib.SMTP_SSL = _echt_smtp, _echt_smtp_ssl
    pruefe([e[1] for e in _smtp_protokoll if e[0] == "senden"] == [["chef@haus.example"]],
           "Monatsbericht: der Mailer laesst die Blindkopie des Rechnungspostfachs weg")
    with store.verbindung() as con:
        _xe = con.execute("SELECT COUNT(*) FROM protokoll WHERE aktion = 'xml_erzeugt' "
                          "AND bill_no NOT BETWEEN 971001 AND 971005").fetchone()[0]
    pruefe(_xe > 0, "Monatsbericht: das Ablegen einer XRechnung steht als xml_erzeugt im Protokoll")
    with TestClient(app, client=("127.0.0.1", 50000)) as _kmb:
        _kmb.post("/login", data={"benutzer": "pruefer", "passwort": "Geheim!123"})
        _smb = _kmb.get("/konfiguration").text
        pruefe('name="bericht.tag"' in _smb and 'name="bericht.empfaenger"' in _smb
               and 'action="/bericht/senden"' in _smb, "Monatsbericht: Einstellungen auf der Konfigurationsseite")
        _rmb = _kmb.post("/konfiguration", data={"bericht.tag": "31", "_schalter": "bericht.aktiv"},
                         follow_redirects=False)
        pruefe("NICHT GESPEICHERT" in _uq(_rmb.headers.get("location", "")),
               "Monatsbericht: Versandtag 31 wird nicht gespeichert")
        _vmb = _kmb.get("/bericht/vorschau")
        pruefe(_vmb.status_code == 200 and "XRechnungen versendet:" in _vmb.text,
               "Monatsbericht: Vorschau zeigt den Bericht ueber den Vormonat")
finally:
    _mb_aufraeumen()
# Erlaubte Empfaenger: Die Vorlage traegt keine Beispieladresse mehr als
# echten Wert — "@beispiel.de" stand bis 1.5.2 drin und sperrte in jeder neuen
# Installation den Versand an Kunden, ohne dass es nach einer Einstellung aussah.
_vorlage_ee = json.loads((BASE / "config" / "app.example.json").read_text(encoding="utf-8"))
pruefe(_vorlage_ee["mail"]["erlaubte_empfaenger"] == [],
       "erlaubte Empfaenger: die Vorlage ist leer, kein Beispielwert als echte Adresse")
_vor_ee = list(config.laden()["mail"].get("erlaubte_empfaenger") or [])
try:
    with TestClient(app, client=("127.0.0.1", 50000)) as _kee:
        _kee.post("/login", data={"benutzer": "pruefer", "passwort": "Geheim!123"})
        _c = config.laden(); _c["mail"]["erlaubte_empfaenger"] = []; config.speichern(_c)
        _see = _kee.get("/konfiguration").text
        pruefe('placeholder="z. B. @ihr-hotel.de' in _see and "Hier steht noch der Beispielwert" not in _see,
               "erlaubte Empfaenger: das Beispiel steht nur als Hinweis im leeren Feld")
        _c = config.laden(); _c["mail"]["erlaubte_empfaenger"] = ["@beispiel.de"]; config.speichern(_c)
        pruefe("Beispielwert „@beispiel.de“" in _kee.get("/konfiguration").text,
               "erlaubte Empfaenger: der alte Beispielwert in einer bestehenden Anlage wird angesagt")
finally:
    _c = config.laden(); _c["mail"]["erlaubte_empfaenger"] = _vor_ee; config.speichern(_c)

# ── Update ohne Internet (tools/offline_update.py, tools/offline_paket.py) ──
import zipfile as _zf_off, io as _io_off, subprocess as _sp_off
sys.path.insert(0, str(BASE / "tools"))
import offline_update as _ou, offline_paket as _op
from app import austausch as _aus
pruefe(updater.PROGRAMM is _aus.PROGRAMM and updater._austausch_an_ort.__module__ == "app.updater",
       "Online- und Offline-Update tauschen nach derselben Liste aus (app/austausch.py)")
_off = pathlib.Path(tempfile.mkdtemp(prefix="offline-"))


def _off_baum(wurzel, version, extra=None, req=None):
    for bereich in ("app", "sql"):
        for rel in _aus.dateien(BASE, bereich):
            d = wurzel / rel; d.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(BASE / rel, d)
    (wurzel / "VERSION").write_text(version + "\n", encoding="utf-8")
    (wurzel / "requirements.txt").write_text(req if req is not None else (BASE / "requirements.txt").read_text(encoding="utf-8"), encoding="utf-8")
    for rel, inhalt in (extra or {}).items():
        d = wurzel / rel; d.parent.mkdir(parents=True, exist_ok=True); d.write_text(inhalt, encoding="utf-8")


def _off_zip(version, extra=None, req=None, ohne=(), boese=False):
    q = pathlib.Path(tempfile.mkdtemp(dir=_off)); _off_baum(q, version, extra, req)
    z = _off / f"r-{version}-{len(list(_off.iterdir()))}.zip"
    with _zf_off.ZipFile(z, "w") as zz:
        for f in sorted(q.rglob("*")):
            rel = f.relative_to(q).as_posix()
            if f.is_file() and rel not in ohne and "__pycache__" not in rel:
                zz.write(f, "OPERA-XRechnung-main/" + rel)
        if boese:
            zz.writestr("OPERA-XRechnung-main/../boese.txt", "x")
    return z


_inst = _off / "inst"
_off_baum(_inst, "1.0.0", {"app/alt_entfallen.py": "# alt\n", "config/app.json": '{"update": {"zweig": "TBH"}}',
                           "data/rechnungen.db": "BESTAND", "logs/a.log": "LOG", "install/nssm.exe": "NSSM",
                           ".venv/pyvenv.cfg": "home = x", "branding/stil.css": "body{}", "validation/v.jar": "JAR"})
_ou.python_der_installation = lambda ziel: pathlib.Path(sys.executable)
_unberuehrt = {r: (_inst / r).read_bytes() for r in ("config/app.json", "data/rechnungen.db", "logs/a.log",
               "install/nssm.exe", ".venv/pyvenv.cfg", "branding/stil.css", "validation/v.jar")}


def _off_lauf(*args):
    _puf = _io_off.StringIO(); _alt_out = sys.stdout; sys.stdout = _puf
    try:
        rc = _ou.main([*args, "--ziel", str(_inst), "--ja"])
    finally:
        sys.stdout = _alt_out
    return rc, _puf.getvalue()


_rc, _txt = _off_lauf(str(_off_zip("9.9.9", {"app/neu_offline.py": "# neu\n"})))
pruefe(_rc == 0 and (_inst / "VERSION").read_text().strip() == "9.9.9" and (_inst / "app/neu_offline.py").exists()
       and not (_inst / "app/alt_entfallen.py").exists(), "Offline-Update: eingespielt, Neues da, Entfallenes weg")
pruefe(all((_inst / r).read_bytes() == b for r, b in _unberuehrt.items()),
       "Offline-Update: config, data, logs, .venv, branding, validation und nssm.exe unberuehrt")
_sich = sorted((_inst / "data").glob("sicherung-*"))
pruefe(len(_sich) == 1 and (_sich[0] / "app/alt_entfallen.py").exists() and (_sich[0] / "app.json").exists()
       and (_sich[0] / "VERSION").read_text().strip() == "1.0.0",
       "Offline-Update: altes Programm und app.json gesichert")
_st = json.loads((_inst / "data/update_stand.json").read_text())
pruefe(_st.get("sha") == "" and _st.get("quelle") == "offline" and _st.get("version") == "9.9.9",
       "Offline-Update: Stand vermerkt, alte Commit-Kennung verworfen")
pruefe(not any(p.name.startswith((".offline-update", ".aktualisierung")) for p in _inst.iterdir()),
       "Offline-Update: keine Arbeitsordner bleiben liegen")
pruefe("Es lief kein Dienst" in _txt, "Offline-Update: ohne Dienst der Hinweis zum Neustart")

_vorher = {p.relative_to(_inst).as_posix(): p.read_bytes() for p in _inst.rglob("*") if p.is_file()}


def _off_unveraendert():
    return {p.relative_to(_inst).as_posix(): p.read_bytes() for p in _inst.rglob("*") if p.is_file()} == _vorher


_rc, _txt = _off_lauf(str(_off_zip("2.0.0")))
pruefe(_rc == 1 and "aelter" in _txt and _off_unveraendert(), "Offline-Update: aelteres Paket abgelehnt, nichts geaendert")
_rc, _txt = _off_lauf(str(_off_zip("9.9.10", boese=True)))
pruefe(_rc == 1 and "unzulaessigen Pfad" in _txt and _off_unveraendert() and not (_off / "boese.txt").exists(),
       "Offline-Update: Pfad aus dem Ordner heraus abgelehnt")
_rc, _txt = _off_lauf(str(_off_zip("9.9.10", req="fastapi>=0.1\ngibtsnicht-paket-xyz>=1.0\n")))
pruefe(_rc == 1 and "gibtsnicht-paket-xyz" in _txt and _off_unveraendert(),
       "Offline-Update: fehlendes Python-Paket bricht vor jeder Aenderung ab")
_rc, _txt = _off_lauf(str(_off_zip("9.9.10", req="fastapi>=999.0\n")))
pruefe(_rc == 1 and "gebraucht: ab 999.0" in _txt and _off_unveraendert(), "Offline-Update: zu altes Python-Paket ebenso")
_kaputt = _off / "kaputt.zip"; _kaputt.write_bytes(b"PK\x03\x04kein zip")
_rc, _txt = _off_lauf(str(_kaputt))
pruefe(_rc == 1 and "nicht lesbar" in _txt and _off_unveraendert(), "Offline-Update: beschaedigtes ZIP abgelehnt")
_rc, _txt = _off_lauf(str(_off_zip("9.9.10", ohne=("app/austausch.py",))))
pruefe(_rc == 0 and (_inst / "VERSION").read_text().strip() == "9.9.10",
       "Offline-Update: ZIP ohne Austausch-Logik nimmt die neben dem Programm")
(_inst / ".git").mkdir()
_rc, _txt = _off_lauf(str(_off_zip("9.9.11")))
pruefe(_rc == 1 and "Entwicklungsordner" in _txt and (_inst / "VERSION").read_text().strip() == "9.9.10",
       "Offline-Update: Ordner mit .git wird nicht ueberschrieben")
(_inst / ".git").rmdir()
_rel = _off / "releases"; _rel.mkdir()
for _z in ("main", "TBH", "NoNetworkCheck_dangerous"):
    (_rel / f"OPERA-XRechnung-9.9.12-{_z}.zip").write_bytes(b"")
_echt_frage = _ou._frage
_ou._frage = lambda text: ""
try:
    pruefe(_ou.paket_waehlen(_rel, "", "TBH")[1] == "TBH" and _ou.paket_waehlen(_rel, "3", "TBH")[1] == "NoNetworkCheck_dangerous",
           "Offline-Update: schlaegt die installierte Ausgabe vor, Ziffer waehlt")
    try:
        _ou.paket_waehlen(_rel, "", "")
        pruefe(False, "Offline-Update: ohne Vorschlag und ohne Eingabe keine Auswahl")
    except _ou.OfflineFehler:
        pruefe(True, "Offline-Update: ohne Vorschlag und ohne Eingabe keine Auswahl")
finally:
    _ou._frage = _echt_frage

_rest = _off / "rest"; (_rest / ".aktualisierung.alt" / "a" / "b").mkdir(parents=True)
(_rest / ".aktualisierung.alt" / "a" / "x.py").write_text("x")
_ou.leere_reste_entfernen(_rest)
pruefe((_rest / ".aktualisierung.alt" / "a" / "x.py").exists() and not (_rest / ".aktualisierung.alt" / "a" / "b").exists(),
       "Offline-Update: Aufraeumen entfernt nur leere Ordner, keine Dateien")
if os.name != "nt" and os.geteuid() != 0:
    (_rest / ".aktualisierung.alt" / "a" / "x.py").unlink()
    (_rest / ".aktualisierung.alt" / "a" / "z").mkdir(); (_rest / ".aktualisierung.alt" / "a" / "z" / "y.py").write_text("y")
    os.chmod(_rest / ".aktualisierung.alt" / "a" / "z", 0)
    try:
        pruefe(_ou.altdateien_liegen(_rest), "Offline-Update: unlesbarer Ordner zaehlt als Altdateien")
    finally:
        os.chmod(_rest / ".aktualisierung.alt" / "a" / "z", 0o755)
_echt_d0 = _ou.dienst_der_installation
_ed = _off / "ed"; (_ed / "app").mkdir(parents=True)
(_ed / "app/auth.py").write_text("def x(): pass\n")
_e1 = _ou.ausgabe_der_installation(_ed)
(_ed / "app/monatsbericht.py").write_text("#\n")
_e2 = _ou.ausgabe_der_installation(_ed)
(_ed / "app/auth.py").write_text("def netzfilter_aktiv(server):\n    return True\n")
pruefe((_e1, _e2, _ou.ausgabe_der_installation(_ed)) == ("main", "TBH", "NoNetworkCheck_dangerous"),
       "Offline-Update: Ausgabe an den Dateien erkannt (Standard, TBH, NoNetworkCheck)")
_echt_sp = _ou.subprocess.run
for _aus_sc, _soll in ((b"SERVICE_NAME: X\r\n        STATE              : 4  RUNNING\r\n", 4),
                       (b"SERVICE_NAME: X\r\n        STATUS             : 1  STOPPED\r\n", 1),
                       (b"Fehler", 0)):
    _ou.subprocess.run = lambda *a, _o=_aus_sc, **k: type("R", (), {"stdout": _o, "returncode": 0})()
    pruefe(_ou.zustand("X") == _soll, f"Offline-Update: sc-Zustand erkannt ({_aus_sc[:40]!r})")
_ou.subprocess.run = _echt_sp
(_inst / "config/app.json").write_text('{"update": {"zweig": "TBH"}}')
_echt_ad = _ou.ausgabe_der_installation
_ou.ausgabe_der_installation = lambda ziel: "main"      # Stand ohne Merkmale, wie vor 1.4.2/1.5.1
try:
    _rc, _txt = _off_lauf("--paket-ordner", str(_off / "leer"), "--ausgabe", "1")
finally:
    _ou.ausgabe_der_installation = _echt_ad
pruefe("Ausgabe TBH" in _txt, "Offline-Update: alte TBH-Anlage ohne Merkmal an der Konfiguration erkannt")
(_inst / ".aktualisierung.alt" / "app").mkdir(parents=True)
(_inst / ".aktualisierung.alt" / "app" / "alt.py").write_text("# alt\n")
_ou.dienst_der_installation = lambda ziel: (_ for _ in ()).throw(AssertionError("Dienst angefasst"))
try:
    _rc, _txt = _off_lauf(str(_off_zip("9.9.11")))
    pruefe(_rc == 1 and "abgebrochenen Austausch" in _txt and "nicht angehalten" in _txt,
           "Offline-Update: liegengebliebenes .aktualisierung.alt -> Abbruch vor dem Dienststopp")
finally:
    _ou.dienst_der_installation = _echt_d0
    shutil.rmtree(_inst / ".aktualisierung.alt")
_echt_code = _ou._PRUEF_CODE
_ou._PRUEF_CODE = "import sys; sys.exit(3)"
try:
    _ou.abhaengigkeiten_fehlen({"requirements.txt": b"fastapi\n"}, pathlib.Path(sys.executable))
    pruefe(False, "Offline-Update: scheiternde Paketpruefung bricht ab")
except _ou.OfflineFehler:
    pruefe(True, "Offline-Update: scheiternde Paketpruefung bricht ab")
finally:
    _ou._PRUEF_CODE = _echt_code
import signal as _sig_off
_sigint_vorher = _sig_off.getsignal(_sig_off.SIGINT)
_echt_d = (_ou.dienst_der_installation, _ou.dienst_aktiv, _ou.dienst_anhalten, _ou.dienst_starten)
_gestartet = []
_ou.dienst_der_installation = lambda ziel: "OperaXRechnung-T"
_ou.dienst_aktiv = lambda d: True
_ou.dienst_anhalten = lambda d: None
try:
    _ou.dienst_starten = lambda d: (_gestartet.append(d), True)[1]
    _boes = ('def sichern(b, q, s):\n    s.mkdir(parents=True, exist_ok=True)\n'
             'def austausch_an_ort(b, q):\n    (b / ".aktualisierung.alt").mkdir()\n    return [], "Rueckweg ist nur teilweise gelungen"\n')
    _rc, _txt = _off_lauf(str(_off_zip("9.9.11", {"app/austausch.py": _boes})))
    pruefe(_rc == 1 and not _gestartet and "bleibt deshalb angehalten" in _txt,
           "Offline-Update: nach gescheitertem Rueckweg bleibt der Dienst aus")
    shutil.rmtree(_inst / ".aktualisierung.alt", ignore_errors=True)
    for _boes2, _was in (('def sichern(b, q, s):\n    s.mkdir(parents=True, exist_ok=True)\n'
                          'def austausch_an_ort(b, q):\n    (b / ".aktualisierung.alt").mkdir()\n'
                          '    (b / ".aktualisierung.alt" / "alt.py").write_text("x")\n    return [], "anders formuliert"\n',
                          "andere Meldung"),
                         ('def sichern(b, q, s):\n    s.mkdir(parents=True, exist_ok=True)\n'
                          'def austausch_an_ort(b, q):\n    (b / ".aktualisierung.alt").mkdir()\n    raise TypeError("kaputt")\n',
                          "Ausnahme")):
        _gestartet.clear()
        _rc, _txt = _off_lauf(str(_off_zip("9.9.11", {"app/austausch.py": _boes2})))
        pruefe(_rc == 1 and not _gestartet and "bleibt deshalb angehalten" in _txt,
               f"Offline-Update: liegengebliebene Altdateien ({_was}) -> Dienst bleibt aus")
        shutil.rmtree(_inst / ".aktualisierung.alt", ignore_errors=True)
    _leer = ('def sichern(b, q, s):\n    s.mkdir(parents=True, exist_ok=True)\n'
             'def austausch_an_ort(b, q):\n    (b / ".aktualisierung.alt" / "leer").mkdir(parents=True)\n'
             '    return [], "Aktualisierung abgebrochen (x). Alles wurde zurueckgerollt"\n')
    _gestartet.clear()
    _rc, _txt = _off_lauf(str(_off_zip("9.9.11", {"app/austausch.py": _leer})))
    pruefe(_rc == 1 and _gestartet == ["OperaXRechnung-T"] and "bleibt deshalb angehalten" not in _txt,
           "Offline-Update: nur leere Ordner zurueckgeblieben -> Dienst startet wieder")
    _gestartet.clear()
    _rc, _txt = _off_lauf(str(_off_zip("9.9.11")))
    pruefe(_rc == 0 and not (_inst / ".aktualisierung.alt").exists(),
           "Offline-Update: leerer Rest von .aktualisierung.alt wird weggeraeumt")
    _gestartet.clear()
    pruefe(_sig_off.getsignal(_sig_off.SIGINT) is _sigint_vorher, "Offline-Update: Strg+C danach wieder wie vorher")
    _rc, _txt = _off_lauf(str(_off_zip("9.9.11")))
    pruefe(_rc == 0 and _gestartet == ["OperaXRechnung-T"] and "gestartet" in _txt,
           "Offline-Update: Dienst angehalten und wieder gestartet")
    _ou.dienst_starten = lambda d: False
    _rc, _txt = _off_lauf(str(_off_zip("9.9.11")))
    pruefe(_rc == 3 and "laeuft nicht" in _txt, "Offline-Update: eingespielt, Dienst startet nicht -> Rueckgabe 3")
finally:
    _ou.dienst_der_installation, _ou.dienst_aktiv, _ou.dienst_anhalten, _ou.dienst_starten = _echt_d
pruefe('"%CODE%"=="3"' in (BASE / "install/offline/update.cmd").read_text(encoding="utf-8"),
       "update.cmd meldet Rueckgabe 3 eigens")

# Paketbau aus einem git-Klon mit drei Zweigen
_grepo = _off / "repo"; _off_baum(_grepo, "9.9.12")
for _rel2 in ("install/offline/update.cmd", "install/offline/ANLEITUNG.txt", "tools/offline_update.py"):
    (_grepo / _rel2).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(BASE / _rel2, _grepo / _rel2)
_g = ["git", "-C", str(_grepo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
try:
    _sp_off.run(["git", "init", "-q", "-b", "main", str(_grepo)], check=True, capture_output=True)
    _sp_off.run(_g + ["add", "-A"], check=True, capture_output=True)
    _sp_off.run(_g + ["commit", "-q", "-m", "t"], check=True, capture_output=True)
    for _z in ("TBH", "NoNetworkCheck_dangerous"):
        _sp_off.run(_g + ["branch", _z], check=True, capture_output=True)
    _pak = _op.bauen(_grepo, _off / "paket", lokal=True)
    with _zf_off.ZipFile(_pak) as _zp:
        _nm = set(_zp.namelist()); _kopf = "OPERA-XRechnung-Offline-Update-9.9.12/"
        _cmd = _zp.read(_kopf + "update.cmd")
        _anl = _zp.read(_kopf + "ANLEITUNG.txt").decode("utf-8-sig")
    pruefe({_kopf + f"releases/OPERA-XRechnung-9.9.12-{z}.zip" for z in ("main", "TBH", "NoNetworkCheck_dangerous")} <= _nm
           and _kopf + "werkzeug/tools/offline_update.py" in _nm and _kopf + "werkzeug/app/austausch.py" in _nm,
           "Offline-Paket: drei Ausgaben und das Werkzeug")
    pruefe(b"\r\n" in _cmd and b"\n" not in _cmd.replace(b"\r\n", b"") and b"9.9.12" in _cmd and b"{VERSION}" not in _cmd,
           "Offline-Paket: update.cmd mit Windows-Zeilenenden und Version")
    pruefe("9.9.12" in _anl and "{" not in _anl and "OPERA-XRechnung-9.9.12-TBH.zip" in _anl,
           "Offline-Paket: Anleitung ausgefuellt")
    _rc, _txt = _off_lauf("--paket-ordner", str(_off / "paket" / "OPERA-XRechnung-Offline-Update-9.9.12" / "releases"),
                          "--ausgabe", "2")
    pruefe(_rc == 0 and (_inst / "VERSION").read_text().strip() == "9.9.12",
           "Offline-Paket: das gebaute Paket laesst sich einspielen")
except (OSError, _sp_off.CalledProcessError) as _e:
    pruefe(False, f"Offline-Paket liess sich nicht bauen: {_e}")
shutil.rmtree(_off, ignore_errors=True)

print()
if fehler:
    print(f"{len(fehler)} Punkt(e) offen:")
    for f in fehler:
        print("  -", f)
    sys.exit(1)
print("Alles in Ordnung. Beispiel-XML: data/beispiel.xml")
print("Die echte Konfiguration blieb unberuehrt; die Testkopien sind entfernt.")
