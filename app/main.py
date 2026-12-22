"""OPERA XRechnung — Weboberflaeche und Dienst.

Erreichbar im lokalen Netz, geschuetzt durch Anmeldung. Die App liest
ausschliesslich aus OPERA; geschrieben wird nur in die eigene SQLite-Datei
und in die Ablageordner.

Copyright (C) 2026 AHORN Hotels
Freie Software unter der GNU General Public License v3 — siehe LICENSE.
Ohne jede Gewaehrleistung, auch nicht fuer die Richtigkeit der erzeugten
Rechnungen; dafuer ist der Betreiber verantwortlich."""
from __future__ import annotations
import logging
import asyncio
import ipaddress
import json
import re
from urllib.parse import urlencode
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import ablauf, auth, automatik, config, db, einstellungen, m365, mailer, markdown, monatsbericht, opera, store, updater, validate, xml_build

from . import pfade
from . import oracle_client
# Programm: Handbuch und Vorlagen wechseln mit jeder Aktualisierung.
BASE = pfade.PROGRAMM
# Das Verzeichnis muss VOR der Protokollierung stehen — sie wird beim Import
# eingerichtet, nicht beim Start. Bei einer frischen Installation oder einem
# umgelenkten Bestand gibt es es sonst noch nicht, und der Dienst kommt mit
# einem FileNotFoundError gar nicht erst hoch.
pfade.LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    handlers=[logging.FileHandler(pfade.LOG_DIR / "app.log", encoding="utf-8"),
              logging.StreamHandler()],
)
log = logging.getLogger("xrechnung")

# Name des Anmelde-Cookies, eigens fuer DIESE Installation. Browser trennen
# Cookies nach Rechnername, nicht nach Port: Laufen zwei Installationen auf
# einem Rechner (je Hotelcode eine, auf 8022 und 8023), ueberschrieb die
# Anmeldung an der einen das Cookie der anderen, und man flog dort hinaus.
# Abgeleitet aus dem Installationsordner - der bleibt ueber Aktualisierungen
# gleich (im Freigabenbetrieb ist es der Bestand, nicht die Freigabe).
import hashlib as _hashlib  # noqa: E402
SITZUNG_COOKIE = "sitzung_" + _hashlib.sha256(
    str(pfade.BASIS.resolve()).encode("utf-8")).hexdigest()[:10]
seiten = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))
# Codelisten aus app.json (Liste, Text, Zahl oder null) einheitlich anzeigen.
seiten.env.filters["codeliste"] = lambda wert: ", ".join(xml_build.trx_code_liste(wert))
seiten.env.filters["codefehler"] = lambda wert: xml_build.trx_codes_pruefen(wert)
seiten.env.filters["codes_doppelt"] = lambda p: ", ".join(xml_build.codes_doppelt(p or {}))

OEFFENTLICH = {"/login", "/health", "/static", "/favicon.ico"}


@asynccontextmanager
async def lebenszyklus(app: FastAPI):
    # Beim Start alles in config/ zuziehen — auch Sicherungen, die jemand von
    # Hand daneben gelegt hat.
    angefasst = config.ordner_absichern()
    if angefasst:
        log.warning("Dateirechte in config/ nachgezogen: %s", ", ".join(angefasst))
    store.init()
    auth.benutzer_laden()
    cfg = config.laden()
    try:
        db.start(cfg)
    except Exception as e:
        log.error("Datenbankverbindung beim Start nicht möglich: %s", e)
    # Den Hotelnamen aus OPERA gleich beim Start holen, im Hintergrund. Sonst
    # stand oben links bis zum ersten Aufruf der Konfigurationsseite das
    # Resortkuerzel — die Kopfzeile selbst fragt die Datenbank nie.
    import threading as _thr
    _thr.Thread(target=_hotel_aus_opera, args=(cfg,), daemon=True, name="hotelname").start()
    if cfg["automatik"].get("aktiv"):
        automatik.starten()
    # Der Monatsbericht hat einen eigenen Takt: Er soll auch in einem Haus
    # hinausgehen, das von Hand versendet.
    monatsbericht.starten()
    # Nachsehen, ob ein neuerer Stand bereitliegt — unabhaengig von der
    # Automatik, weil auch ein Haus ohne Automatik davon erfahren soll.
    # Eingespielt wird weiterhin nur auf Knopfdruck.
    wache = asyncio.create_task(updater.wache())
    yield
    wache.cancel()
    automatik.stoppen()
    monatsbericht.stoppen()
    # Der Validator-Daemon ist ein Kindprozess. Ohne dieses Beenden bliebe er
    # nach einem Neustart des Dienstes stehen und haelt seinen Port besetzt.
    validate.daemon_stoppen()
    db.stop()


app = FastAPI(title="OPERA XRechnung", lifespan=lebenszyklus)
@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Browser fragen das Symbol auch ohne Verweis im Kopf am Wurzelpfad ab;
    ohne diese Route bekamen sie die Umleitung zur Anmeldung."""
    return RedirectResponse("/static/favicon.ico", status_code=301)


app.mount("/static", StaticFiles(directory=str(Path(__file__).resolve().parent / "static")), name="static")

# Das Erscheinungsbild des Hauses liegt im BESTAND, nicht im Programm — es
# gehoert dem Haus und soll eine Aktualisierung ueberstehen. Das Verzeichnis
# wird angelegt, damit die Einbindung immer traegt; ist es leer, sieht die
# Anwendung so aus, wie sie ausgeliefert wird.
# Laesst sich der Ordner nicht anlegen (Unit ohne branding/ in ReadWritePaths,
# bis 1.5.0), soll der Dienst trotzdem starten: check_dir=False, sonst
# bricht StaticFiles den Start ab.
try:
    pfade.BRANDING_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass
app.mount("/branding", StaticFiles(directory=str(pfade.BRANDING_DIR), check_dir=False),
          name="branding")


def eigenes_branding() -> bool:
    """Liegt im Bestand eine eigene stil.css? Nur dann wird sie eingebunden —
    ein Verweis auf eine fehlende Datei kostet bei jedem Seitenaufbau einen
    vergeblichen Abruf."""
    return (pfade.BRANDING_DIR / "stil.css").is_file()


@app.middleware("http")
async def zugang(request: Request, call_next):
    cfg = config.laden()
    ip = request.client.host if request.client else ""
    # Der Netzfilter ist abschaltbar (server.netzfilter_aktiv) — fuer
    # Haeuser, deren Kollegen aus wechselnden Netzen oder per VPN kommen. Die
    # Anmeldung samt Sperre nach Fehlversuchen gilt davon unberuehrt immer.
    if not auth.zugang_aus_netz(ip, cfg["server"]):
        return HTMLResponse("Zugriff aus diesem Netz ist nicht erlaubt.", status_code=403)
    pfad = request.url.path
    if any(pfad.startswith(p) for p in OEFFENTLICH):
        return await call_next(request)
    sitzung = auth.sitzung(request.cookies.get(SITZUNG_COOKIE))
    if not sitzung:
        return RedirectResponse("/login", status_code=303)
    request.state.benutzer = sitzung["benutzer"]
    request.state.rolle = sitzung["rolle"]
    return await call_next(request)


BESCHAEFTIGT = ("Ein Automatiklauf arbeitet gerade — Einlesen, Versenden und ein "
                "zweiter Durchlauf sind so lange gesperrt. Bitte kurz warten.")


def _darf_verwalten(request: Request) -> bool:
    """Konfiguration, Zugaenge, Aktualisierung, Automatik schalten."""
    return getattr(request.state, "rolle", "") == "verwalten"


def _darf_bearbeiten(request: Request) -> bool:
    """Die Arbeit an den Rechnungen: einlesen, aufnehmen, Empfaenger und
    Referenz waehlen, freigeben, senden, zuruecklegen, Stornorechnung. Das
    duerfen "bearbeiten" und "verwalten" — die Rolle "bearbeiten" gibt es seit
    1.3.0 fuer Mitarbeiter, die versenden, aber nichts einstellen sollen."""
    return getattr(request.state, "rolle", "") in ROLLEN_BEARBEITEN


ROLLEN = ("ansehen", "bearbeiten", "verwalten")
ROLLEN_BEARBEITEN = ("bearbeiten", "verwalten")


def _ansicht(status: str, suche: str, sortieren: str, richtung: str, tage: str = "",
             von: str = "", bis: str = "") -> str:
    """Die aktuelle Ansicht der Liste als Adresse — Filter, Suche, Sortierung."""
    teile = [(name, wert) for name, wert in
             (("status", status), ("suche", suche),
              ("sortieren", sortieren), ("richtung", richtung), ("tage", tage),
              ("von", von), ("bis", bis)) if wert]
    return "/" + ("?" + urlencode(teile) if teile else "")


def _zurueck(wert: str) -> str:
    """Das Ziel des Zurueck-Knopfes. Nur eigene Adressen.

    Der Wert kommt aus der Adresszeile und landet in einem href. Ohne diese
    Pruefung liesse sich die Anwendung als Sprungbrett auf eine fremde Seite
    benutzen — '//example.com' ist fuer den Browser eine vollstaendige
    Adresse, obwohl es mit einem Schraegstrich beginnt."""
    ziel = (wert or "").strip()
    # Positivliste statt Ausschluss: Browser machen aus "/\\host" und
    # "/<Tab>/host" ebenfalls "//host". Erlaubt sind nur Zeichen, die in den
    # eigenen Listenadressen vorkommen.
    if (not ziel.startswith("/") or ziel.startswith("//")
            or not _EIGENE_ADRESSE.match(ziel)):
        return "/"
    return ziel


_EIGENE_ADRESSE = re.compile(r"^/[A-Za-z0-9/?=&%._\-+~]*$")


def _hausname() -> str:
    """Der Name des Hauses fuer die Kopfzeile. Faellt auf das Resortkuerzel
    zurueck — ein Kuerzel ist immer da, ein Name nicht."""
    try:
        p = config.laden().get("property") or {}
    except Exception:
        return ""
    # Kein Datenbankzugriff hier: Die Kopfzeile steht auf JEDER Seite, auch auf
    # der Anmeldung. Der Name aus OPERA kommt aus dem Merker, den die
    # Konfigurationsseite fuellt; bis dahin steht das Resortkuerzel da.
    gemerkt = next((w[1] for w in _hotel_gemerkt.values() if w[1]), "")
    return opera.hausname(p, gemerkt)


def _kontext(request: Request, **extra) -> dict:
    return {"request": request,
            "version": updater.version(),
            "eigenes_branding": eigenes_branding(),
            "update_hinweis": updater.hinweis(),
            "benutzer": getattr(request.state, "benutzer", ""),
            "rolle": getattr(request.state, "rolle", ""),
            "verwalten": _darf_verwalten(request),
            "bearbeiten": _darf_bearbeiten(request),
            "automatik": automatik.zustand(),
            "haus": _hausname(),
            **extra}


# ---------------------------------------------------------------- Anmeldung
@app.get("/login", response_class=HTMLResponse)
def login_seite(request: Request, fehler: str = ""):
    return seiten.TemplateResponse(request, "login.html", {"fehler": fehler})


@app.post("/login")
def login(request: Request, benutzer: str = Form(...), passwort: str = Form(...)):
    ip = request.client.host if request.client else ""
    rest = auth.gesperrt(f"{benutzer}|{ip}")
    if rest:
        return RedirectResponse(f"/login?fehler=Gesperrt, bitte {rest} Sekunden warten", status_code=303)
    token = auth.anmelden(benutzer, passwort, ip)
    if not token:
        return RedirectResponse("/login?fehler=Benutzer oder Passwort falsch", status_code=303)
    antwort = RedirectResponse("/", status_code=303)
    antwort.set_cookie(SITZUNG_COOKIE, token, httponly=True, samesite="strict", max_age=8 * 3600)
    return antwort


@app.get("/logout")
def logout(request: Request):
    token = request.cookies.get(SITZUNG_COOKIE)
    if token:
        auth.abmelden(token)
    antwort = RedirectResponse("/login", status_code=303)
    antwort.delete_cookie(SITZUNG_COOKIE)
    return antwort


@app.get("/health")
def health():
    return {"status": "ok", "automatik": automatik.zustand()}


# ------------------------------------------------------------------ Uebersicht
# Mehr Zeilen zeigt die Liste nicht. Vorher waren es stillschweigend 300 —
# wer 30 Tage einlas, sah bei mehr Rechnungen nicht alle und erfuhr es nicht.
ANZEIGE_HOECHSTENS = 2000


def _anzeige_tage(wert) -> int:
    """'30' -> 30; leer, 0, Unsinn oder negativ -> 0 (= alle)."""
    try:
        return max(0, int(str(wert).strip()))
    except (TypeError, ValueError):
        return 0


def _datum(wert) -> str:
    """Ein Datum aus dem Feld als JJJJ-MM-TT, sonst "". Das Datumsfeld des
    Browsers schickt JJJJ-MM-TT; von Hand getippt kommt auch TT.MM.JJJJ."""
    from datetime import datetime as _dt
    text = str(wert or "").strip()
    for muster in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y"):
        try:
            return _dt.strptime(text, muster).date().isoformat()
        except ValueError:
            pass
    return ""



def reiter_reihe(cfg: dict, zaehler: dict, status: str = "") -> list[str]:
    """Die Reiter der Uebersicht. "Unter Mindestbetrag" nur, wenn ein
    Mindestbetrag eingestellt ist oder dort noch Rechnungen liegen."""
    try:
        grenze = float((cfg.get("auswahl") or {}).get("mindestbetrag_brutto") or 0)
    except (TypeError, ValueError):
        grenze = 0
    return [s for s in store.REITER_REIHE
            if s != store.MINDESTBETRAG or grenze > 0
            or zaehler.get(store.MINDESTBETRAG) or status == store.MINDESTBETRAG]


# Was beim Setzen des Filters "Erstellt von" von der Ansicht erhalten bleibt.
_ANSICHT_FELDER = ("status", "suche", "sortieren", "richtung", "tage", "von", "bis")


@app.post("/ansicht/ersteller")
async def ersteller_filter(request: Request):
    """Filter "Erstellt von" speichern (1.12.0), dann zurueck zur Liste.

    Als POST mit Weiterleitung, nicht als GET-Parameter: Sonst stellte der
    Zurueck-Knopf, ein Lesezeichen oder der Verlauf eine alte Auswahl wieder
    her — dauerhaft, bis zur naechsten Aenderung."""
    form = await request.form()
    gewaehlt: list[int] = []
    if not form.get("alle"):
        for w in form.getlist("ersteller"):
            try:
                gewaehlt.append(int(w))
            except (TypeError, ValueError):
                pass
    store.ersteller_filter_setzen(getattr(request.state, "benutzer", "") or "", gewaehlt)
    teile = [(k, str(form.get(k))) for k in _ANSICHT_FELDER if form.get(k)]
    return RedirectResponse("/" + ("?" + urlencode(teile) if teile else ""), status_code=303)


@app.get("/", response_class=HTMLResponse)
def uebersicht(request: Request, status: str = "", meldung: str = "",
                     sortieren: str = "", richtung: str = "", suche: str = "",
                     tage: str | None = None, von: str = "", bis: str = ""):
    cfg = config.laden()
    suche = (suche or "").strip()
    # Ein Zeitraum von/bis geht vor "letzte N Tage". Vertauschte Grenzen
    # werden gedreht, statt eine leere Liste zu zeigen.
    von, bis = _datum(von), _datum(bis)
    if von and bis and von > bis:
        von, bis = bis, von
    zeitraum_gesetzt = bool(von or bis)
    if zeitraum_gesetzt:
        tage = "0"
    # Wie weit zurueck die Liste ANZEIGT (nicht: einliest). Ohne Angabe gilt
    # die Vorgabe der Konfiguration; "0" oder leer im Feld heisst: alle.
    # Eine Suche geht immer ueber den ganzen Bestand — wer eine Nummer hat,
    # soll sie finden, auch wenn sie aelter ist als das Anzeigefenster.
    if tage is None:
        tage_wert = _anzeige_tage((cfg.get("auswahl") or {}).get("anzeige_tage"))
    else:
        tage_wert = _anzeige_tage(tage)
    from datetime import date as _date, timedelta as _td
    ab_datum = ((_date.today() - _td(days=tage_wert)).isoformat()
                if tage_wert and not suche else "")
    bis_datum = ""
    if zeitraum_gesetzt and not suche:
        ab_datum, bis_datum = von, bis
    # Filter "Erstellt von" (1.12.0): je angemeldetem Benutzer gemerkt. Gesetzt
    # wird er nur ueber das Filterformular (POST /ansicht/ersteller) — Reiter,
    # Sortierung und Zurueck-Verweise brauchen ihn deshalb nicht mitzutragen.
    # Eine Suche geht wie beim Zeitraum ueber alles: Wer eine Nummer hat,
    # soll sie finden, auch wenn eine Kollegin der anderen Schicht sie erstellt hat.
    benutzer = getattr(request.state, "benutzer", "") or ""
    ersteller_auswahl = store.ersteller_auswahl()
    # Nur Ersteller, die es in der Arbeitsliste gibt: Ein gespeicherter, dessen
    # Rechnungen alle weg sind, filterte sonst unsichtbar weiter — ohne Haken,
    # den man abwaehlen koennte, und mit leerer Liste.
    vorhanden = {e["id"] for e in ersteller_auswahl}
    gespeichert = store.ersteller_filter_lesen(benutzer)
    ersteller_filter = [i for i in gespeichert if i in vorhanden]
    if ersteller_filter != gespeichert:
        # Auch dauerhaft weg: Sonst griffe ein ausgeblendeter Ersteller wieder,
        # sobald er eine Rechnung hat — bei einer Liste, die "alle" anzeigte.
        store.ersteller_filter_setzen(benutzer, ersteller_filter)
    filter_wirkt = ersteller_filter if not suche else []
    alle = store.liste(status or None, reiter=True, sortieren=sortieren, richtung=richtung, suche=suche,
                       ab_datum=ab_datum, bis_datum=bis_datum, limit=ANZEIGE_HOECHSTENS,
                       ersteller=filter_wirkt)

    # Die Suche geht ueber die Arbeitsliste UND ueber OPERA. Sonst waere eine
    # Rechnung, die nie eingelesen wurde, in dieser Anwendung unauffindbar —
    # und genau nach so einer sucht jemand, der eine Nummer vom Kunden bekommen
    # hat. Gefragt wird nur bei einem Begriff, der eine Nummer sein kann.
    in_opera: list[dict] = []
    opera_fehler = ""
    bestand = store.liste(limit=5000)
    bekannt = {int(r["bill_no"]) for r in bestand}
    # Anzahl je Status fuer die Reiter. Ohne sie muss man jeden einzeln
    # anklicken, um zu sehen, ob dort etwas liegt.
    # Die Zahlen an den Reitern gelten fuer dasselbe Fenster wie die Liste —
    # sonst stuende "Neu 40" ueber einer Liste mit drei Zeilen.
    ausgewaehlt = set(filter_wirkt)
    im_fenster = [r for r in bestand
                  if (not ab_datum or (r.get("issuedate") or "") >= ab_datum)
                  and (not bis_datum or (r.get("issuedate") or "")[:10] <= bis_datum)
                  and (not ausgewaehlt
                       or int(r.get("ersteller_id") or store.OHNE_ERSTELLER) in ausgewaehlt)]
    zaehler = {"": len(im_fenster)}
    for r in im_fenster:
        k = store.kategorie(r)
        zaehler[k] = zaehler.get(k, 0) + 1
    if suche and any(z.isdigit() for z in suche):
        try:
            in_opera = [dict(r, bekannt=int(r["bill_no"]) in bekannt)
                        for r in opera.suchen(cfg, suche)]
        except Exception as e:
            log.exception("Suche in OPERA fehlgeschlagen (%s)", suche)
            opera_fehler = str(e)
    # Gezaehlt wird die Spalte, nicht der Hinweistext: Ein Beleg kann aus
    # mehreren Gruenden in der Sichtpruefung stehen, und dann stand die
    # Adressfrage nicht mehr im Text.
    ohne_adresse = sum(1 for r in store.liste(limit=5000)
                       if r.get("adresse_fehlt")
                       and not (r.get("empfaenger") or "").strip()
                       and r.get("status") not in ("gesendet", "ignoriert"))
    return seiten.TemplateResponse(request, "liste.html", _kontext(
        request, rechnungen=alle, status=status, meldung=meldung,
        suche=suche, in_opera=in_opera, opera_fehler=opera_fehler, zaehler=zaehler,
        zurueck_ziel=_ansicht(status, suche, sortieren, richtung,
                              "" if tage is None or zeitraum_gesetzt else str(tage_wert),
                              von, bis),
        anzeige_tage=0 if zeitraum_gesetzt else tage_wert, anzeige_ab=ab_datum,
        anzeige_bis=bis_datum, anzeige_hoechstens=ANZEIGE_HOECHSTENS,
        tage_gesetzt=tage is not None, gesamt=len(bestand),
        von=von, bis=bis, zeitraum_gesetzt=zeitraum_gesetzt,
        # Das Anzeigefenster als Teil einer Adresse — fuer Reiter und Sortierung,
        # damit ein Klick dort den gewaehlten Zeitraum nicht verliert.
        fenster_param=urlencode([(k, v) for k, v in (("von", von), ("bis", bis)) if v])
                      if zeitraum_gesetzt else
                      (f"tage={tage_wert}" if tage is not None else ""),
        status_namen=store.STATUS_NAMEN_ANZEIGE,
        # Der Reiter "Unter Mindestbetrag" nur, wenn ein Mindestbetrag
        # eingestellt ist oder dort noch Rechnungen liegen.
        status_reihe=reiter_reihe(cfg, zaehler, status),
        sortieren=sortieren if sortieren in store.SORTIERBAR else "",
        richtung=("auf" if (richtung or "").lower() == "auf" else "ab"),
        ohne_adresse=ohne_adresse,
        ersteller_auswahl=ersteller_auswahl,
        ersteller_filter=ersteller_filter, ersteller_filter_wirkt=bool(filter_wirkt),
        zahlungsarten_offen=not opera.zahlungscodes_bekannt(cfg),
        # Aufgaben aus der Nachpruefung: versendete Rechnungen, die in OPERA
        # inzwischen storniert sind oder einen anderen Empfaenger haben.
        aufgaben=store.offene_aufgaben(),
        zeitraum=(cfg.get("auswahl") or {}).get("zeitraum_tage", 30)))


@app.post("/aufnehmen")
def aufnehmen(request: Request, bill_no: int = Form(...), suche: str = Form("")):
    """Eine in OPERA gefundene Rechnung in die Arbeitsliste holen."""
    if not _darf_bearbeiten(request):
        return RedirectResponse("/?meldung=Keine Berechtigung", status_code=303)
    cfg = config.laden()
    try:
        meldung = ablauf.aufnehmen(cfg, bill_no)
        store.protokoll("aufgenommen", meldung, benutzer=request.state.benutzer)
    except Exception as e:
        meldung = f"Fehler: {e}"
    ziel = f"/?meldung={meldung}"
    if suche:
        ziel += f"&suche={suche}"
    return RedirectResponse(ziel, status_code=303)


@app.get("/pflegeliste.csv")
def pflegeliste(request: Request):
    """Die Rechnungen, deren Empfaengerprofil keine E-Mail-Adresse traegt.

    An knapp einem Drittel der Firmenprofile ist nirgends eine Adresse
    hinterlegt — weder am Profil noch an der Rechnungsanschrift noch am
    Debitorenkonto. Das laesst sich nicht programmieren, das muss jemand im
    Haus pflegen. Damit das nicht Rechnung fuer Rechnung geschieht, hier die
    Liste zum Abarbeiten, nach PROFIL gebuendelt. Das lohnt sich: Die Belege
    entfallen auf deutlich weniger Profile als Rechnungen, und eine Handvoll
    grosser Profile erledigt einen erheblichen Teil davon.

    Gefragt wird dabei LIVE, nicht der Vermerk im Bestand. Der stammt vom Tag
    des Einlesens und sagt nichts darueber, ob inzwischen jemand die Adresse
    gepflegt hat — bei der Einfuehrung war die Liste leer, waehrend die
    Rechnungen dalagen: Sie waren eingelesen worden, bevor es den Vermerk
    ueberhaupt gab.
    """
    betroffen: dict[object, list[dict]] = {}
    ungeklaert = 0
    for r in store.liste(limit=5000):
        if (r.get("empfaenger") or "").strip() or r.get("status") in ("gesendet", "ignoriert"):
            continue
        adressen = ablauf.empfaenger_kandidaten(r["bill_no"])
        if adressen is None:
            ungeklaert += 1        # Stoerung, kein Pflegefall
            continue
        if adressen:
            continue
        # Gebuendelt wird ueber die Profilnummer, nicht ueber den Namen:
        # Belege ohne Kundennamen kaemen sonst alle in einen Topf — auf der
        # Anlage 28 Stueck von verschiedenen Kunden, und die Liste schickte
        # jemanden zu einem Profil, das es nicht gibt.
        schluessel = r.get("name_id") or f"beleg:{r['bill_no']}"
        betroffen.setdefault(schluessel, []).append(r)

    zeilen = ["Profil;Kunde;Rechnungen;Nummern;ältestes Datum;Summe brutto"]
    for schluessel in sorted(betroffen, key=lambda k: (-len(betroffen[k]), str(k))):
        gruppe = betroffen[schluessel]
        namen = {(r.get("kunde") or "").strip() for r in gruppe} - {""}
        kunde = sorted(namen)[0] if namen else ""
        if not kunde and isinstance(schluessel, int):
            # Auf dem Beleg fehlt der Firmenname haeufig, am Profil steht er
            # trotzdem. Ohne dieses Nachschlagen suchte der Empfang nach einer
            # Nummer statt nach einem Kunden.
            kunde = opera.profil_name(schluessel)
        kunde = kunde or "(kein Name am Beleg)"
        nummern = " ".join(str(r["bill_no"]) for r in sorted(
            gruppe, key=lambda r: r["bill_no"])[:20])
        if len(gruppe) > 20:
            nummern += f" (+{len(gruppe) - 20} weitere)"
        summe = sum(float(r.get("total_gross") or 0) for r in gruppe)
        aeltestes = min((str(r.get("issuedate") or "") for r in gruppe), default="")
        profil = schluessel if isinstance(schluessel, int) else ""
        # Semikolon im Firmennamen wuerde die Spalten verschieben
        zeilen.append(f"{profil};{_csv_zelle(kunde.replace(';', ','))};{len(gruppe)};{nummern};"
                      f"{aeltestes};{summe:.2f}")
    if ungeklaert:
        zeilen.append(f";{ungeklaert} Belege nicht geprüft (Datenbank nicht erreichbar);;;;")
    inhalt = "\r\n".join(zeilen) + "\r\n"
    store.protokoll("pflegeliste", f"{len(betroffen)} Profile ohne Adresse abgerufen",
                    benutzer=request.state.benutzer)
    return Response(
        # BOM, damit Excel die Umlaute richtig anzeigt — ohne das steht dort
        # "GmbH & Co. KG" mit zerlegten Umlauten, und die Liste wird von Hand
        # in Excel abgearbeitet.
        content="\ufeff" + inhalt,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="profile-ohne-adresse.csv"'})


def _csv_zelle(text: str) -> str:
    """Eine Zelle, die Excel nicht als Formel ausfuehrt. Der Kundenname kommt
    aus OPERA; beginnt er mit = + - @ oder einem Steuerzeichen, rechnete Excel
    ihn beim Oeffnen der Liste — genau so wird sie benutzt."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@app.post("/einlesen")
def einlesen(request: Request, tage: str = Form("")):
    if automatik.laeuft_gerade():
        return RedirectResponse("/?meldung=" + BESCHAEFTIGT, status_code=303)
    # Einlesen nimmt Rechnungen in den Lauf — mit einem grossen Zeitraum auch
    # alte, die nach der Wartezeit automatisch hinausgehen. Das ist eine
    # Entscheidung fuer Verwalter, kein Lesevorgang.
    if not _darf_bearbeiten(request):
        return RedirectResponse("/?meldung=Keine Berechtigung", status_code=303)
    cfg = config.laden()
    try:
        zeitraum = int(tage) if str(tage).strip().isdigit() else None
        zahlen = ablauf.einlesen(cfg, tage=zeitraum)
        meldung = ablauf.bericht(zahlen)
        grenze = zahlen.get("grenze_erreicht")
        if grenze:
            warnung = (f"ACHTUNG: Obergrenze von {grenze} erreicht — es wurden nur die "
                       "neuesten Rechnungen gelesen, ältere fehlen. Zeitraum verkleinern "
                       "oder unter Konfiguration → Auswahl die Obergrenze erhöhen. "
                       "Anlagen, die vor September 2026 eingerichtet wurden, tragen dort "
                       "oft noch 500 aus einer Zeit, in der die Grenze etwas anderes "
                       "bedeutete.")
            meldung += " — " + warnung
    except Exception as e:
        meldung = f"Fehler: {e}"
    return RedirectResponse(f"/?meldung={meldung}", status_code=303)


@app.post("/automatik")
async def automatik_schalten(request: Request, an: str = Form("")):
    if not _darf_verwalten(request):
        return RedirectResponse("/?meldung=Keine Berechtigung", status_code=303)
    cfg = config.laden()
    cfg["automatik"]["aktiv"] = (an == "1")
    config.speichern(cfg)
    if cfg["automatik"]["aktiv"]:
        automatik.starten()
        meldung = "Automatik eingeschaltet"
    else:
        automatik.stoppen()
        meldung = "Automatik ausgeschaltet"
    store.protokoll("automatik", meldung, benutzer=request.state.benutzer)
    return RedirectResponse(f"/?meldung={meldung}", status_code=303)


@app.post("/automatik/jetzt")
async def automatik_jetzt(request: Request):
    """Ein Durchlauf von Hand. Verschickt echte Rechnungen — deshalb nur fuer
    Verwalter. Vorher konnte jedes angemeldete Konto ihn ausloesen, und der
    Schalter 'Automatik aus' half nicht: Er wird nur in der Schleife geprueft,
    nicht beim Knopf."""
    if not _darf_bearbeiten(request):
        return RedirectResponse("/?meldung=Keine Berechtigung", status_code=303)
    if automatik.laeuft_gerade():
        return RedirectResponse("/?meldung=" + BESCHAEFTIGT, status_code=303)
    cfg = config.laden()
    store.protokoll("automatik", "Durchlauf von Hand ausgelöst"
                    + (" (Automatik ist abgeschaltet)"
                       if not cfg["automatik"].get("aktiv") else ""),
                    benutzer=request.state.benutzer)
    await automatik.einmal_jetzt()
    return RedirectResponse("/?meldung=Durchlauf ausgeführt", status_code=303)


@app.post("/nachpruefen")
def nachpruefen(request: Request):
    """Die Nachpruefung der versendeten Belege sofort, statt erst nach dem
    naechsten Tagesabschluss. Liest nur aus OPERA und schreibt Aufgaben."""
    if not _darf_bearbeiten(request):
        return RedirectResponse("/?meldung=Keine Berechtigung", status_code=303)
    try:
        z = automatik.nachpruefen_jetzt(config.laden())
        if z is None:
            return RedirectResponse("/?meldung=" + BESCHAEFTIGT, status_code=303)
        meldung = (f"Nachprüfung: {z['geprueft']} versendete Rechnung(en) geprüft, "
                   f"{z['neu']} neue Aufgabe(n)"
                   + (f", {z['fehler']} nicht prüfbar" if z["fehler"] else ""))
    except Exception as e:
        meldung = f"Fehler: {e}"
    return RedirectResponse(f"/?meldung={meldung}", status_code=303)


@app.post("/rechnung/{bill_no}/nachpruefung_erledigt")
def nachpruefung_erledigt(request: Request, bill_no: int):
    """Eine Aufgabe aus der Nachpruefung abhaken. Der Befund bleibt stehen —
    er erscheint nur nicht mehr in der Aufgabenliste."""
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung", status_code=303)
    satz = store.rechnung(bill_no) or {}
    if not (satz.get("nachpruefung") or "").strip():
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine offene Aufgabe", status_code=303)
    store.setzen(bill_no, nachpruefung_erledigt=store.jetzt())
    store.protokoll("nachpruefung erledigt", satz["nachpruefung"], bill_no=bill_no,
                    benutzer=request.state.benutzer)
    return RedirectResponse(f"/rechnung/{bill_no}?meldung=Aufgabe erledigt", status_code=303)


# -------------------------------------------------------------------- Detail
@app.get("/rechnung/{bill_no}", response_class=HTMLResponse)
def detail(request: Request, bill_no: int, meldung: str = "",
                 zurueck: str = ""):
    cfg = config.laden()
    satz = store.rechnung(bill_no) or {"bill_no": bill_no}
    fehler = None
    profil = pruefung = {}
    adressen: list = []
    daten: dict = {}
    buchung: dict = {}
    try:
        profil = opera.profil(cfg, bill_no)
        # Mit Mailfeldern auch diese und die Adressen des Gastes — wer von Hand
        # waehlt, soll alles sehen, was es an Profil und Reservierung gibt.
        adressen = ablauf.adressen_zur_auswahl(cfg, bill_no,
                                               satz.get("name_id") or profil.get("name_id"))
        pruefung = opera.pruefung(cfg, bill_no)
        # ueber ablauf, damit die Seite genau das sieht, was auch erzeugt
        # wird — sonst sperrt sie den Versand wegen eines Befunds, den die
        # Erzeugung gar nicht hat.
        daten = ablauf.rechnungsdaten(cfg, bill_no)
        buchung = opera.buchungsfirma(bill_no)
    except Exception as e:
        fehler = str(e)
    hinweise = xml_build.pruefsummen(daten) if daten else []
    # Versendet ist versendet: Der Vermerk zur verdraengten Leitweg-ID (seit
    # 1.7.1) entsteht aus den OPERA-Daten jedes Mal neu — bei einem Beleg, der
    # schon draussen ist, waere "wird nicht versendet" falsch.
    if satz.get("status") == "gesendet":
        hinweise = [h for h in hinweise if not h.startswith("BT-10")]
        if daten and daten.get("header"):
            _q = str(daten["header"].get("buyerreference_quelle") or "")
            daten["header"]["buyerreference_quelle"] = _q.replace(" (bitte prüfen)", "")
    # Findet die Vorpruefung heute nichts mehr, verschwinden alte Befunde aus
    # Liste und Sichtpruefung — nur wenn die Daten wirklich geladen wurden.
    if daten and not fehler and satz.get("status") and ablauf.vorpruefung_bereinigen(
            bill_no, hinweise, benutzer=getattr(request.state, "benutzer", "system")):
        satz = store.rechnung(bill_no) or satz
    # Die Positionen so, wie sie im XML stehen — gerundet, Abschlaege getrennt.
    aufbereitet = xml_build.aufbereiten(daten) if daten else {}
    # OPERA-Codes und Kopf zum Abgleich (1.8.0) — nur Anzeige.
    abgleich = xml_build.codes_abgleich(daten) if daten else {}
    erlaubt = mailer.empfaenger_erlaubt(cfg, satz.get("empfaenger") or "")
    return seiten.TemplateResponse(request, "detail.html", _kontext(
        request, satz=satz, profil=profil, adressen=adressen, pruefung=pruefung,
        daten=daten, hinweise=hinweise, fehler=fehler, meldung=meldung,
        zurueck=_zurueck(zurueck),
        referenzen=(ablauf.buyerreference_vorschlaege(daten.get("header") or {})
                    if daten and satz.get("status") != "gesendet" else []),
        empfaenger_erlaubt=erlaubt, buchung=buchung,
        bezahlt_mit=xml_build.zahlarten_uebersicht((daten or {}).get("zahlungen")),
        positionsarten=opera.POSITIONSARTEN,
        versand_offen=ablauf.VERSAND_OFFEN in (satz.get("fehler") or ""),
        aufbereitet=aufbereitet,
        abgleich=abgleich,
        blindkopien=mailer.blindkopien(cfg, float(satz.get("city_ledger") or 0) != 0),
        protokoll=store.protokoll_lesen(30, bill_no)))


@app.post("/rechnung/{bill_no}/buyerreference")
def buyerreference_setzen(request: Request, bill_no: int,
                                wert: str = Form(""), frei: str = Form("")):
    """BT-10 von Hand setzen. Eine abgerechnete Reservierung laesst sich in
    OPERA nicht mehr aendern — ohne diesen Weg waere die Kaeuferreferenz fuer
    jede bereits erstellte Rechnung endgueltig, und gerade die Bestellnummer
    meldet der Kunde meist erst, wenn er die Rechnung in der Hand hat."""
    # BT-10 geht an den Kunden — nur wer versenden darf, darf ihn setzen.
    # Vorher ging das mit jedem angemeldeten Konto.
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung",
                                status_code=303)
    if not store.rechnung(bill_no):
        return RedirectResponse(
            f"/rechnung/{bill_no}?meldung=Die Rechnung steht nicht in der Arbeitsliste — "
            "erst aufnehmen, dann lässt sich die Käuferreferenz setzen", status_code=303)
    # Das Freitextfeld ist nicht mehr vorbelegt; es gewinnt nur, wenn jemand
    # etwas hineinschreibt. Vorher trug es den bisherigen Wert und schlug damit
    # jede andere Auswahl — die gewaehlte Referenz wurde verworfen.
    eingabe = (frei.strip() or wert).strip()
    gekuerzt = opera.kuerzen(eingabe)[1] if eingabe else 0
    store.setzen(bill_no, buyerreference=eingabe or None)
    store.protokoll("kaeuferreferenz", f"gesetzt auf {eingabe or '-'}", bill_no=bill_no,
                    benutzer=request.state.benutzer)
    # Der Status bleibt, wie er ist: Eine geaenderte Kaeuferreferenz sagt
    # nichts darueber, ob die Rechnung versandfertig ist.
    meldung = "Käuferreferenz gespeichert"
    if gekuerzt:
        meldung += f" — von {gekuerzt} auf {opera.BT10_LAENGE} Zeichen gekürzt"
    return RedirectResponse(f"/rechnung/{bill_no}?meldung={meldung}", status_code=303)


@app.post("/rechnung/{bill_no}/positionen")
def positionen_setzen(request: Request, bill_no: int, art: str = Form("")):
    """Die Darstellung der Positionen fuer diese eine Rechnung waehlen. Leer
    stellt die Vorbelegung wieder her.

    Eine versendete Rechnung aendert sich dadurch nicht: Angezeigt und
    zurueckgegeben wird die archivierte Fassung (ablauf.xml_erzeugen)."""
    # Wie die Rechnung aussieht, die hinausgeht, ist eine Entscheidung vor dem
    # Versand — dieselbe Berechtigung wie beim Empfaenger.
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung",
                                status_code=303)
    if not store.rechnung(bill_no):
        return RedirectResponse(
            f"/rechnung/{bill_no}?meldung=Die Rechnung steht nicht in der Arbeitsliste — "
            "erst aufnehmen, dann lässt sich die Darstellung wählen", status_code=303)
    art = (art or "").strip().upper()
    if art and art not in opera.POSITIONSARTEN:
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Unbekannte Darstellung „{art}“",
                                status_code=303)
    store.setzen(bill_no, positionen=art or None)
    text = opera.POSITIONSARTEN[art] if art else "Vorbelegung"
    store.protokoll("positionen", f"Darstellung: {text}", bill_no=bill_no,
                    benutzer=request.state.benutzer)
    meldung = f"Darstellung der Positionen: {text}"
    if (store.rechnung(bill_no) or {}).get("status") == "gesendet":
        meldung += (" — die Rechnung ist bereits versendet; die abgelegte Fassung "
                    "bleibt, wie sie ist")
    return RedirectResponse(f"/rechnung/{bill_no}?meldung={meldung}", status_code=303)


@app.post("/rechnung/{bill_no}/empfaenger")
def empfaenger_setzen(request: Request, bill_no: int, email: str = Form(""),
                            frei: str = Form("")):
    # Wer den Empfaenger setzen darf, bestimmt, wohin eine Rechnung geht. Ohne
    # diese Pruefung konnte ein Konto mit Leserecht jede Rechnung auf eine frei
    # eingetippte Adresse umleiten.
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung",
                                status_code=303)
    # Siehe Kaeuferreferenz: Das Freitextfeld ist leer vorbelegt und gewinnt
    # nur, wenn es gefuellt ist. Vorher trug es den bisherigen Empfaenger und
    # ueberstimmte die Auswahl — eine andere Adresse anzuklicken speicherte die
    # alte, und die Rechnung stand auf 'bereit'.
    ziel = (frei.strip() or email).strip()
    satz = store.rechnung(bill_no) or {}
    if not satz:
        return RedirectResponse(
            f"/rechnung/{bill_no}?meldung=Die Rechnung steht nicht in der Arbeitsliste", status_code=303)
    if ziel and not mailer.adresse_verwendbar(ziel.strip()):
        return RedirectResponse(
            f"/rechnung/{bill_no}?meldung=„{ziel}“ ist keine einzelne gültige E-Mail-Adresse",
            status_code=303)
    # Eine versendete oder zurueckgelegte Rechnung wird durch eine geaenderte
    # Adresse NICHT wieder versandbereit. Sonst holt der naechste
    # Automatiklauf sie aus store.faellige() heraus und schickt sie ein
    # zweites Mal — und die abgelegte Fassung wird dabei ueberschrieben.
    if satz.get("status") in ("gesendet", "ignoriert"):
        store.setzen(bill_no, empfaenger=ziel)
        store.protokoll("empfaenger", f"gesetzt auf {ziel or '-'} (Status bleibt "
                        f"{store.status_name(satz.get('status'))})",
                        bill_no=bill_no, benutzer=request.state.benutzer)
        return RedirectResponse(
            f"/rechnung/{bill_no}?meldung=Empfänger gespeichert. Der Status "
            f"„{store.status_name(satz.get('status'))}“ bleibt — die Rechnung wird "
            "dadurch nicht erneut versendet.", status_code=303)
    if satz.get("status") in ("pruefung", "fehler"):
        # Ein Empfaenger ist keine Freigabe. Vorher holte das Speichern einer
        # Adresse JEDEN Beleg aus der Sichtpruefung auf 'bereit' — egal, aus
        # welchem Grund er dort stand —, und die Automatik schickte ihn.
        store.setzen(bill_no, empfaenger=ziel)
        store.protokoll("empfaenger", f"gesetzt auf {ziel or '-'} (Status bleibt "
                        f"{store.status_name(satz.get('status'))})",
                        bill_no=bill_no, benutzer=request.state.benutzer)
        return RedirectResponse(
            f"/rechnung/{bill_no}?meldung=Empfänger gespeichert. Die Rechnung bleibt in "
            f"„{store.status_name(satz.get('status'))}“ — nach dem Prüfen „Prüfung abgeschlossen“ "
            "drücken oder von Hand versenden.", status_code=303)
    store.setzen(bill_no, empfaenger=ziel, status="bereit" if ziel else "neu")
    store.protokoll("empfaenger", f"gesetzt auf {ziel or '-'}", bill_no=bill_no,
                    benutzer=request.state.benutzer)
    return RedirectResponse(f"/rechnung/{bill_no}?meldung=Empfänger gespeichert", status_code=303)


@app.post("/rechnung/{bill_no}/freigeben")
def freigeben(request: Request, bill_no: int):
    """Die Sichtpruefung ausdruecklich abschliessen. Danach darf die
    Automatik die Rechnung versenden — vorausgesetzt, ein Empfaenger steht fest.
    Die Gruende bleiben im Verlauf nachlesbar."""
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung", status_code=303)
    satz = store.rechnung(bill_no) or {}
    if satz.get("status") not in ("pruefung", "fehler"):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Die Rechnung steht nicht in der Prüfung",
                                status_code=303)
    if not (satz.get("empfaenger") or "").strip():
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Erst einen Empfänger wählen",
                                status_code=303)
    if ablauf.VERSAND_OFFEN in (satz.get("fehler") or ""):
        return RedirectResponse(
            f"/rechnung/{bill_no}?meldung=Hier ist ein Versand begonnen worden, dessen Ergebnis "
            "offen ist. Erst im Postfach der Blindkopie nachsehen, ob die Mail hinausging — "
            "freigeben würde sie womöglich ein zweites Mal schicken.", status_code=303)
    store.setzen(bill_no, status="bereit", fehler=None, freigabe_am=store.jetzt())
    store.protokoll("freigegeben", f"Sichtprüfung abgeschlossen (Gründe waren: {satz.get('fehler') or '-'})",
                    bill_no=bill_no, benutzer=request.state.benutzer)
    return RedirectResponse(f"/rechnung/{bill_no}?meldung=Prüfung abgeschlossen — die Rechnung ist bereit",
                            status_code=303)


@app.post("/rechnung/{bill_no}/versand_klaeren")
def versand_klaeren(request: Request, bill_no: int, ergebnis: str = Form("")):
    """Einen Versand mit offenem Ergebnis abschliessen.

    Bricht ein Versand unklar ab, steht der Beleg auf 'fehler' mit dem Vermerk.
    Wer im Postfach der Blindkopie nachgesehen hat, weiss es — und braucht
    dafuer einen Knopf. Ohne ihn war der einzige Ausweg ein zweiter Versand,
    also genau das, wovor der Vermerk warnt."""
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung", status_code=303)
    satz = store.rechnung(bill_no) or {}
    if ablauf.VERSAND_OFFEN not in (satz.get("fehler") or ""):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Für diese Rechnung ist kein Versand offen",
                                status_code=303)
    rest = ablauf.hinweis_weg(satz.get("fehler"), ablauf.VERSAND_OFFEN)
    if ergebnis == "gesendet":
        store.setzen(bill_no, status="gesendet", gesendet_am=satz.get("gesendet_am") or store.jetzt(),
                     fehler=rest)
        store.protokoll("versand", "von Hand als versendet vermerkt (Ergebnis war offen)",
                        bill_no=bill_no, benutzer=request.state.benutzer)
        meldung = "Als versendet vermerkt — die Rechnung geht nicht noch einmal hinaus."
    elif ergebnis == "nicht_gesendet":
        store.setzen(bill_no, status="pruefung" if rest else "bereit", fehler=rest)
        store.protokoll("versand", "von Hand als NICHT versendet vermerkt — erneuter Versand möglich",
                        bill_no=bill_no, benutzer=request.state.benutzer)
        meldung = "Vermerkt: nichts ist hinausgegangen. Die Rechnung lässt sich wieder versenden."
    else:
        meldung = "Bitte angeben, ob die Mail hinausgegangen ist."
    return RedirectResponse(f"/rechnung/{bill_no}?meldung={meldung}", status_code=303)


@app.post("/rechnung/{bill_no}/xml")
def xml_bauen(request: Request, bill_no: int, ersetzen: str = Form("")):
    cfg = config.laden()
    satz = store.rechnung(bill_no) or {}
    if ersetzen and not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung", status_code=303)
    if not ersetzen and ablauf.versendete_fassung(cfg, bill_no):
        # Nicht stillschweigend ersetzen: Danach laege dort etwas anderes als
        # beim Kunden, und niemand saehe es.
        gesendet = (satz.get("gesendet_am") or "")[:10]
        return RedirectResponse(
            f"/rechnung/{bill_no}?meldung=Diese Rechnung ist am {gesendet} versendet worden. "
            "Die versendete Fassung bleibt liegen — für den heutigen Stand den Knopf "
            "'Heutigen Stand ablegen' verwenden.", status_code=303)
    try:
        _, pfad, hinweise = ablauf.xml_erzeugen(cfg, bill_no, ersetzen=bool(ersetzen))
        meldung = f"XML erzeugt: {pfad.name}" + (f" — Hinweise: {'; '.join(hinweise)}" if hinweise else "")
        if ersetzen and satz.get("status") == "gesendet":
            # Sonst glaubt man, der Kunde habe jetzt die neue Fassung.
            meldung += (" — NICHT versendet. Der Kunde hat weiter die versendete Fassung; "
                        "den neuen Inhalt zeigt 'Heutigen Stand aus OPERA ansehen'.")
    except Exception as e:
        meldung = f"Fehler: {e}"
    return RedirectResponse(f"/rechnung/{bill_no}?meldung={meldung}", status_code=303)


@app.get("/rechnung/{bill_no}/storno.xml")
def storno_anzeigen(request: Request, bill_no: int):
    """Die Stornorechnung, wie sie hinausginge. Schreibt nichts; ohne KoSIT,
    damit das Ansehen schnell bleibt — geprueft wird beim Senden."""
    try:
        xml, _ = ablauf.storno_erzeugen(config.laden(), bill_no, pruefen=False)
    except Exception as e:
        from xml.sax.saxutils import escape
        return Response(f"<fehler>{escape(str(e))}</fehler>", media_type="application/xml",
                        status_code=409)
    return Response(xml, media_type="application/xml")


@app.post("/rechnung/{bill_no}/storno")
def storno_senden(request: Request, bill_no: int):
    """Die Stornorechnung erzeugen, pruefen und an den Empfaenger der Rechnung
    senden. Nur von Hand, nie durch die Automatik."""
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung",
                                status_code=303)
    try:
        ergebnis = ablauf.storno_versenden(config.laden(), bill_no, request.state.benutzer)
        meldung = ("Testlauf aktiv — die Stornorechnung wurde geprüft, aber nicht versendet"
                   if ergebnis == "testlauf" else "Stornorechnung versendet")
    except Exception as e:
        meldung = f"Fehler: {e}"
    return RedirectResponse(f"/rechnung/{bill_no}?meldung={meldung}", status_code=303)


@app.get("/rechnung/{bill_no}/xml.xml")
def xml_anzeigen(request: Request, bill_no: int, fassung: str = ""):
    """Ohne Angabe: bei einer versendeten Rechnung die Archivfassung, sonst der
    heutige Stand. fassung=aktuell baut immer aus dem heutigen Stand in OPERA —
    bei einer versendeten Rechnung der einzige Weg, eine Korrektur in OPERA zu
    sehen."""
    cfg = config.laden()
    try:
        # Ansehen schreibt nichts: keine Datei, kein Befund, kein Protokoll.
        xml, _, _ = ablauf.xml_erzeugen(cfg, bill_no, ablegen=False,
                                        ersetzen=(fassung == "aktuell"))
    except Exception as e:
        from xml.sax.saxutils import escape
        return Response(f"<fehler>{escape(str(e))}</fehler>", media_type="application/xml",
                        status_code=500)
    return Response(xml, media_type="application/xml")


@app.post("/rechnung/{bill_no}/senden")
def senden(request: Request, bill_no: int):
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung", status_code=303)
    if automatik.laeuft_gerade():
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=" + BESCHAEFTIGT, status_code=303)
    cfg = config.laden()
    try:
        ergebnis = ablauf.versenden(cfg, bill_no, benutzer=request.state.benutzer)
        meldung = ("Testlauf: nicht wirklich versendet" if ergebnis == "testlauf"
                   else "Versendet")
    except Exception as e:
        meldung = f"Fehler: {e}"
    return RedirectResponse(f"/rechnung/{bill_no}?meldung={meldung}", status_code=303)


@app.post("/rechnung/{bill_no}/zuruecklegen")
def zuruecklegen(request: Request, bill_no: int):
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung", status_code=303)
    satz = store.rechnung(bill_no) or {}
    if not satz:
        return RedirectResponse("/?meldung=Die Rechnung steht nicht in der Arbeitsliste", status_code=303)
    if satz.get("status") == "gesendet":
        # Eine versendete Rechnung zurueckzulegen, wuerde verschleiern, dass
        # sie beim Kunden liegt.
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Die Rechnung ist bereits versendet",
                                status_code=303)
    store.setzen(bill_no, status="ignoriert")
    store.protokoll("zurueckgelegt", f"vorher {store.status_name(satz.get('status'))}",
                    bill_no=bill_no, benutzer=request.state.benutzer)
    return RedirectResponse("/?meldung=Rechnung zurückgelegt", status_code=303)


@app.post("/rechnung/{bill_no}/wieder_aufnehmen")
def wieder_aufnehmen(request: Request, bill_no: int):
    """Eine zurueckgelegte Rechnung zurueck in die Pruefung holen. Bewusst in
    die PRUEFUNG, nicht auf 'bereit': Wer zuruecklegt, hatte einen Grund."""
    if not _darf_bearbeiten(request):
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Keine Berechtigung", status_code=303)
    satz = store.rechnung(bill_no) or {}
    if satz.get("status") != "ignoriert":
        return RedirectResponse(f"/rechnung/{bill_no}?meldung=Die Rechnung ist nicht zurückgelegt",
                                status_code=303)
    ablauf.zur_pruefung(bill_no, "Wieder aufgenommen — bitte prüfen")
    store.protokoll("wieder aufgenommen", "", bill_no=bill_no, benutzer=request.state.benutzer)
    return RedirectResponse(f"/rechnung/{bill_no}?meldung=Wieder aufgenommen, liegt in der Prüfung",
                            status_code=303)


# ------------------------------------------------------------- Konfiguration
# Der Hotelname aus OPERA fuer die Vorschau der BT-10-Vorlage, gemerkt fuer
# zehn Minuten — auch ein Fehlschlag. Ohne das wartete JEDER Aufruf der
# Konfigurationsseite auf die Datenbank, und ist sie nicht erreichbar, bis zum
# Verbindungs-Timeout: Die Seite, auf der man die Datenbank einstellt, waere
# genau dann zaeh, wenn man sie braucht.
_HOTEL_MERKEN_S = 600
_hotel_gemerkt: dict = {}


def _hotel_aus_opera(cfg: dict) -> str:
    import time as _time
    schluessel = ((cfg.get("datenbank") or {}).get("host"), (cfg.get("property") or {}).get("resort"))
    alt = _hotel_gemerkt.get(schluessel)
    if alt and _time.monotonic() - alt[0] < _HOTEL_MERKEN_S:
        return alt[1]
    try:
        from . import zahlungsanforderung as _za
        name = str(_za.haus(cfg).get("suppliername") or "").strip()
    except Exception:
        name = ""
    _hotel_gemerkt[schluessel] = (_time.monotonic(), name)
    return name


def _versand_hindernisse(m: dict) -> tuple[list[str], list[str]]:
    """Fuer die Konfigurationsseite: (hindernisse, warnungen).

    hindernisse — Einstellungen, mit denen mailer.senden sicher nichts
    versendet (Anmeldung, Verschluesselung, Server, Port, Absender und
    Absendername — diese ueber mailer.absender_kopf, also genau wie dort);
    dieselben Regeln wie dort. warnungen — es wird versendet, aber anders als
    vermutlich gewollt: unverschluesselt (unbekannter Wert) oder ohne Absender.
    Alles mit str(): Von Hand kann in app.json auch true oder 1 stehen, und
    die Seite muss trotzdem erscheinen, damit man es berichtigen kann."""
    hindernisse: list[str] = []
    warnungen: list[str] = []
    anmeldung = m365.art(m)
    if anmeldung == m365.OAUTH:
        hindernisse += m365.einstellungen_pruefen(m)
    elif anmeldung not in m365.ARTEN:
        hindernisse.append(f"Anmeldung „{m.get('anmeldung')}“ ist unbekannt — „Benutzer und "
                           "Passwort“ oder „Microsoft 365 (OAuth)“ wählen")
    if not m.get("aktiv"):
        return hindernisse, warnungen
    # Absender: dieselbe Pruefung wie beim Versand (mailer.absender_kopf).
    try:
        mailer.absender_kopf(m)
        absender_ok = True
    except mailer.MailFehler as e:
        hindernisse.append(str(e).rstrip("."))
        absender_ok = False
    if absender_ok and not str(m.get("absender") or "").strip():
        # mailer.senden lehnt leer oder nur Leerraum nicht ab (MAIL FROM:<>) — manche Server
        # nehmen es an. Deshalb Warnung, kein Hindernis.
        warnungen.append("Absender fehlt — die Mails gehen ohne Absender hinaus, und viele "
                         "Server lehnen sie ab.")
    # Blindkopien: dieselben Pruefungen wie in mailer.senden. Die allgemeine
    # geht mit jeder Rechnung (Hindernis), die City-Ledger-Kopie nur mit
    # Rechnungen ueber das Debitorenkonto (Warnung — die uebrigen gehen).
    def _bcc_fehler(wert: str) -> str:
        # Reihenfolge wie in mailer.senden: erst Steuerzeichen und kodierte
        # Textstuecke, dann Gueltigkeit, dann Gruppenschreibweise.
        if mailer._roh_steuerzeichen(wert) or mailer._adresse_kodiert(wert):
            return "enthält ein Steuerzeichen oder ein kodiertes Textstück"
        if mailer.adresse_gueltig(wert) and not mailer.umschlag_wie_eingetragen(wert):
            return (f"würde als „{mailer._umschlag(wert)}“ gelesen — sie ginge an eine andere "
                    "Adresse als eingetragen (etwa Gruppenschreibweise mit Doppelpunkt)")
        if not mailer.blindkopie_verwendbar(wert):
            return "ist keine einzelne gültige Adresse"
        if not mailer.empfaenger_erlaubt({"mail": m}, wert):
            return "steht nicht auf der Liste erlaubter Empfänger"
        return ""
    bcc = str(m.get("bcc") or "").strip()
    if bcc and _bcc_fehler(bcc):
        hindernisse.append(f"Blindkopie „{bcc}“ {_bcc_fehler(bcc)}")
    bcc_cl = str(m.get("bcc_city_ledger") or "").strip()
    alle_bcc = mailer.blindkopien({"mail": m}, True)
    if bcc_cl and _bcc_fehler(bcc_cl):
        warnungen.append(f"Blindkopie City Ledger „{bcc_cl}“ {_bcc_fehler(bcc_cl)} — Rechnungen "
                         "über das Debitorenkonto werden so nicht versendet")
    elif bcc_cl and not (bcc and _bcc_fehler(bcc)):
        if mailer._adresse_kodiert(", ".join(alle_bcc)):
            warnungen.append("Die beiden Blindkopien ergeben zusammen ein kodiertes Textstück — "
                             "Rechnungen über das Debitorenkonto werden so nicht versendet")
        elif not mailer.blindkopien_setzbar(alle_bcc):
            warnungen.append("Die beiden Blindkopien lassen sich zusammen nicht in die Mail "
                             "setzen — Rechnungen über das Debitorenkonto werden so nicht versendet")
    # Adressen mit Zeichen ausser ASCII (Blindkopie oder Gast): Der Versand
    # schreibt dann mit SMTPUTF8 und prueft den Absender auch so. Hindernis nur,
    # wenn die allgemeine Blindkopie Umlaute hat (dann betrifft es jede Mail).
    if absender_ok:
        try:
            mailer.absender_kopf(m, utf8=True)
        except mailer.MailFehler as e:
            if bcc and not bcc.isascii():
                hindernisse.append(str(e).rstrip("."))
            else:
                warnungen.append(f"{str(e).rstrip('.')} — Mails an Adressen mit Umlauten"
                                 + (" und Rechnungen über das Debitorenkonto"
                                    if bcc_cl and not bcc_cl.isascii() else "")
                                 + " werden so nicht versendet")
    if not str(m.get("smtp_host") or "").strip():
        hindernisse.append("SMTP-Server fehlt")
    port = m.get("smtp_port")
    if port is None or str(port).strip() == "":
        hindernisse.append("Port fehlt")
    else:
        try:
            int(port)
        except (TypeError, ValueError):
            hindernisse.append(f"Port „{port}“ ist keine Zahl")
    if anmeldung == m365.PASSWORT:
        # Wie mailer.senden: ohne strip; ein Nicht-Text wird dort abgelehnt.
        roh = m.get("verschluesselung")
        art = str(roh or "starttls").lower()
        if not isinstance(roh or "starttls", str):
            hindernisse.append(f"Verschlüsselung „{roh}“ ist kein gültiger Wert")
        elif art not in ("ssl", "starttls"):
            if m.get("benutzer"):
                hindernisse.append(f"Verschlüsselung „{roh}“ mit Benutzer — angemeldet wird nur "
                                   "mit starttls oder ssl")
            elif art != "keine":
                warnungen.append(f"Verschlüsselung „{roh}“ ist unbekannt — die Rechnungen gehen "
                                 "UNVERSCHLÜSSELT hinaus. starttls oder ssl wählen, oder „keine“, "
                                 "wenn das so gewollt ist.")
    return hindernisse, warnungen


@app.get("/konfiguration", response_class=HTMLResponse)
def konfiguration(request: Request, meldung: str = ""):
    cfg = config.laden()
    _quelle = updater.quelle(cfg)
    schreibbar, schreibgrund = config.schreibbar()
    hotel_opera = _hotel_aus_opera(cfg)
    p = cfg.get("property") or {}
    vorlage_beispiel = opera._vorlage_fuellen(
        (p.get("buyerreference_vorlage") or "").strip(),
        {"suppliername": hotel_opera, "reservierungsnummer": "3000001",
         "debitorennummer": "10001", "customername": "Beispiel GmbH"}, p, 1400001)
    # Was mailer.senden ablehnen wuerde, hier sagen — nicht erst beim Versand.
    _hindernisse, _warnungen = _versand_hindernisse(cfg.get("mail") or {})
    return seiten.TemplateResponse(request, "konfiguration.html", _kontext(
        request, cfg=config.oeffentlich(cfg), meldung=meldung,
        hotel_opera=hotel_opera, vorlage_beispiel=vorlage_beispiel,
        zahlungsarten_offen=not opera.zahlungscodes_bekannt(cfg),
        haus_eigen=opera.eigener_hausname(p),
        vorlage_platzhalter=opera.VORLAGE_PLATZHALTER,
        schalter=[f"{s}.{f}" for s, f in SCHALTER],
        bericht_zuletzt=store.letzte_aktion(monatsbericht.AKTION),
        bericht_monat=monatsbericht.monat_text(monatsbericht.vormonat()[0]),
        # Tooltips aus docs/15_EINSTELLUNGEN.md, siehe app/einstellungen.py
        erklaerungen=einstellungen.erklaerungen(),
        schreibbar=schreibbar, schreibgrund=schreibgrund,
        validator=validate.zustand(cfg), version=updater.version(),
        versand_hindernisse=_hindernisse, versand_warnungen=_warnungen,
        oracle_ansage=oracle_client.ANSAGE,
        xrechnung_versionen=list(xml_build.VERSIONEN),
        quelle_repo=_quelle[0], quelle_zweig=_quelle[1], quelle_festgenagelt=_quelle[2],
        freigaben=[f.name for f in updater.freigaben()],
        freigabe_aktiv=(updater.AKTUELL.resolve().name
                        if updater.AKTUELL.is_symlink() else ""),
        update_stand=updater.stand().get("eingespielt", "noch nie aktualisiert")))


# ------------------------------------------------------------ Aktualisierung
@app.post("/update/pruefen")
def update_pruefen(request: Request):
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    p = updater.pruefen(config.laden())
    if p.get("moeglich"):
        meldung = (f"Neuer Stand {p['kurz']} vom {p.get('datum','')[:10]}: "
                   f"{p.get('betreff','')} (aktuell: {p.get('aktuell')})")
    else:
        meldung = p.get("text", "Keine Aussage möglich")
    return _zur_konfiguration(str(meldung))


@app.post("/update/anwenden")
def update_anwenden(request: Request):
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    meldung = updater.anwenden(config.laden(), benutzer=request.state.benutzer)
    if not updater.neustart_noetig(meldung):
        return _zur_konfiguration(str(meldung))
    # Nach dem Einspielen SOFORT neu starten. Vorher stand nur "Der Dienst muss
    # neu starten" in der Meldung — und die Weiterleitung auf /konfiguration
    # endete mit "Internal Server Error": Der laufende Prozess hatte noch den
    # alten Code im Speicher, las aber Vorlagen (und nachgeladene Module) schon
    # aus dem neuen Stand. Die neue Seite erwartete Werte, die der alte Code
    # nicht lieferte. Erst ein Neustart von Hand auf dem Server half — und an
    # den Knopf "Neustart" kam man nicht mehr, weil die Seite selbst ausfiel.
    #
    # Deshalb hier keine Vorlage: Diese Antwort kommt noch vom alten Prozess.
    # Die Seite laedt sich selbst neu, bis der neue Prozess antwortet.
    store.protokoll("neustart", "nach Aktualisierung automatisch ausgelöst",
                    benutzer=request.state.benutzer)
    from threading import Timer
    from html import escape
    Timer(1.0, updater.neustart).start()
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><meta http-equiv=refresh content='8;url=/konfiguration'>"
        "<title>Neustart</title><body style='font-family:sans-serif;max-width:40rem;margin:3rem auto'>"
        f"<h1>Aktualisierung eingespielt</h1><p>{escape(meldung)}</p>"
        "<p><strong>Der Dienst startet jetzt neu.</strong> Diese Seite lädt in einigen Sekunden "
        "die Konfiguration. Läuft gerade ein Automatiklauf, wartet der Neustart, bis er fertig "
        "ist (höchstens zwei Minuten) — bis dahin kann die Seite noch einen Fehler zeigen; dann "
        "einfach erneut laden.</p><p><a href='/konfiguration'>Zur Konfiguration</a></p>")


@app.post("/neustart")
def neustart(request: Request):
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    store.protokoll("neustart", "von Hand ausgelöst", benutzer=request.state.benutzer)
    from threading import Timer
    Timer(1.0, updater.neustart).start()
    return RedirectResponse("/konfiguration?meldung=Dienst startet neu — Seite in einigen Sekunden neu laden",
                            status_code=303)


# ------------------------------------------------------------------ Benutzer
@app.get("/benutzer", response_class=HTMLResponse)
def benutzer(request: Request, meldung: str = ""):
    return seiten.TemplateResponse(request, "benutzer.html", _kontext(
        request, meldung=meldung, benutzerliste=auth.benutzer_laden()))


@app.post("/benutzer/passwort")
def passwort(request: Request, alt: str = Form(...), neu: str = Form(...),
                   wiederholung: str = Form(...)):
    if neu != wiederholung:
        return RedirectResponse("/benutzer?meldung=Die beiden neuen Passwörter stimmen nicht überein",
                                status_code=303)
    fehler = auth.passwort_aendern(request.state.benutzer, alt, neu)
    if fehler:
        return RedirectResponse(f"/benutzer?meldung={fehler}", status_code=303)
    antwort = RedirectResponse("/login?fehler=Passwort geändert, bitte neu anmelden", status_code=303)
    antwort.delete_cookie(SITZUNG_COOKIE)
    return antwort


@app.post("/benutzer/anlegen")
def benutzer_anlegen(request: Request, name: str = Form(...),
                           passwort: str = Form(...), rolle: str = Form("ansehen")):
    if not _darf_verwalten(request):
        return RedirectResponse("/benutzer?meldung=Keine Berechtigung", status_code=303)
    if len(passwort) < 10:
        return RedirectResponse("/benutzer?meldung=Das Passwort muss mindestens 10 Zeichen haben",
                                status_code=303)
    fehler = auth.neu_anlegen(name.strip(), passwort,
                              rolle if rolle in ROLLEN else "ansehen")
    if fehler:
        return RedirectResponse(f"/benutzer?meldung={fehler}", status_code=303)
    store.protokoll("benutzer", f"'{name}' angelegt ({rolle})", benutzer=request.state.benutzer)
    return RedirectResponse(f"/benutzer?meldung=Benutzer {name} angelegt", status_code=303)


@app.post("/benutzer/passwort_setzen")
def benutzer_passwort_setzen(request: Request, name: str = Form(...), neu: str = Form("")):
    """Ein Verwalter setzt das Passwort eines anderen Zugangs neu."""
    if not _darf_verwalten(request):
        return RedirectResponse("/benutzer?meldung=Keine Berechtigung", status_code=303)
    if name == request.state.benutzer:
        # Fuer den eigenen Zugang gilt der Weg mit dem bisherigen Passwort:
        # Eine offen gelassene Sitzung soll es nicht ohne Weiteres aendern koennen.
        return RedirectResponse("/benutzer?meldung=Das eigene Passwort bitte oben mit dem "
                                "bisherigen Passwort ändern", status_code=303)
    fehler = auth.passwort_setzen(name, neu)
    if fehler:
        return RedirectResponse(f"/benutzer?meldung={fehler}", status_code=303)
    store.protokoll("benutzer", f"Passwort von '{name}' neu gesetzt", benutzer=request.state.benutzer)
    return RedirectResponse(f"/benutzer?meldung=Passwort von {name} neu gesetzt — "
                            "bisherige Anmeldungen dieses Zugangs sind beendet", status_code=303)


@app.post("/benutzer/rolle_setzen")
def benutzer_rolle_setzen(request: Request, name: str = Form(...), rolle: str = Form(...)):
    """Ein Verwalter aendert die Rolle eines anderen Zugangs. Wirkt sofort,
    auch auf eine offene Sitzung (die Rolle kommt bei jeder Anfrage aus der
    Benutzerdatei)."""
    if not _darf_verwalten(request):
        return RedirectResponse("/benutzer?meldung=Keine Berechtigung", status_code=303)
    if name == request.state.benutzer:
        return RedirectResponse("/benutzer?meldung=Die eigene Rolle lässt sich nicht ändern — "
                                "das macht ein anderer Verwalter", status_code=303)
    if rolle not in ROLLEN:
        return RedirectResponse("/benutzer?meldung=Unbekannte Rolle", status_code=303)
    alt = (auth.benutzer_laden().get(name) or {}).get("rolle")
    fehler = auth.rolle_setzen(name, rolle)
    if fehler:
        return RedirectResponse(f"/benutzer?meldung={fehler}", status_code=303)
    store.protokoll("benutzer", f"Rolle von '{name}' geändert: {alt} → {rolle}",
                    benutzer=request.state.benutzer)
    return RedirectResponse(f"/benutzer?meldung=Rolle von {name} ist jetzt „{rolle}“", status_code=303)


@app.post("/benutzer/loeschen")
def benutzer_loeschen(request: Request, name: str = Form(...)):
    if not _darf_verwalten(request):
        return RedirectResponse("/benutzer?meldung=Keine Berechtigung", status_code=303)
    if name == request.state.benutzer:
        return RedirectResponse("/benutzer?meldung=Der eigene Zugang lässt sich nicht löschen",
                                status_code=303)
    fehler = auth.loeschen(name)
    if fehler:
        return RedirectResponse(f"/benutzer?meldung={fehler}", status_code=303)
    store.protokoll("benutzer", f"'{name}' gelöscht", benutzer=request.state.benutzer)
    return RedirectResponse(f"/benutzer?meldung=Benutzer {name} gelöscht", status_code=303)


# Alle Ja/Nein-Schalter der Konfigurationsseite, in der Reihenfolge der Seite.
# Die Vorlage bekommt dieselbe Liste, damit beide nicht auseinanderlaufen.
SCHALTER = (("datenbank", "thick_mode"), ("mail", "aktiv"),
            ("auswahl", "reservierungsfirma_aufnehmen"),
            ("auswahl", "reservierungsfirma_pruefen"),
            ("auswahl", "nur_inland"),
            ("automatik", "aktiv"), ("automatik", "testlauf"),
            ("automatik", "nur_mit_firmenbezug"),
            ("automatik", "city_ledger_versenden"),
            ("automatik", "empfaenger_automatisch"),
            ("validierung", "aktiv"), ("validierung", "pflicht"),
            ("update", "aktiv"), ("server", "netzfilter_aktiv"), ("bericht", "aktiv"),
            ("property", "alternativname"), ("property", "kaeufer_handelsname"))


def _zur_konfiguration(meldung: str) -> RedirectResponse:
    """Zurueck zur Konfiguration mit einer Meldung. Die Zeichen, die
    RedirectResponse durchlaesst und die den Wert im Query zerlegen
    (% & # +), werden kodiert — "HRB 1 #B", "10.0.0.0/8 # Buero" oder eine
    Testmail an "buchhaltung+xr@..." kamen sonst verstuemmelt an. Der Rest
    bleibt wie bisher."""
    for z, k in (("%", "%25"), ("&", "%26"), ("#", "%23"), ("+", "%2B")):
        meldung = meldung.replace(z, k)
    return RedirectResponse("/konfiguration?meldung=" + meldung, status_code=303)


def _nicht_gespeichert(text: str) -> RedirectResponse:
    return _zur_konfiguration("NICHT GESPEICHERT — " + text)


@app.post("/konfiguration")
async def konfiguration_speichern(request: Request):
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    formular = await request.form()
    cfg = config.laden()
    vorher_mail = ((cfg.get("mail") or {}).get("smtp_host"),
                   (cfg.get("mail") or {}).get("smtp_port"))
    vorher_update = dict(cfg.get("update") or {})
    vorher_automatik = bool(cfg["automatik"].get("aktiv"))
    vorher_netzfilter = auth.netzfilter_aktiv(cfg["server"])
    vorher_udf = cfg["property"].get("udf_leitweg") or ""
    vorher_oauth_geheimnis = (cfg.get("mail") or {}).get("oauth_geheimnis") or ""
    vorher_anmeldung = str((cfg.get("mail") or {}).get("anmeldung") or "")
    ungueltig: list[str] = []
    # Felder, die ohne Inhalt wertlos sind: Ein leeres Feld laesst den
    # bisherigen Wert stehen, statt ihn zu loeschen. Guertel neben dem
    # Hosentraeger — ein Anzeigefehler in der Vorlage soll nicht die
    # Konfiguration kosten.
    NICHT_LEEREN = {("update", "repo"), ("update", "zweig"),
                    ("property", "resort"), ("ablage", "xml_ordner"),
                    ("ablage", "archiv_ordner")}
    for schluessel, wert in formular.items():
        if "." not in schluessel:
            continue
        sektion, feld = schluessel.split(".", 1)
        if sektion not in cfg:
            continue
        alt = cfg[sektion].get(feld)
        # Codelisten (1.8.0) haben ihre eigene Pruefung weiter unten — die
        # allgemeine Typbehandlung hielte eine von Hand eingetragene Zahl fuer
        # ein Zahlenfeld und lehnte "9900, PO" als "keine Zahl" ab.
        if sektion == "property" and feld in ("codes_durchlauf", "codes_wie_steuer"):
            continue
        if (sektion, feld) in NICHT_LEEREN and not str(wert).strip():
            continue
        if isinstance(alt, bool):
            cfg[sektion][feld] = (wert == "1")
        elif isinstance(alt, (int, float)) and not isinstance(alt, bool):
            # Vorher int(wert or 0): "49,90" ergab HTTP 500 und eine geleerte
            # Wartezeit wurde 0 — die Automatik verschickte dann sofort.
            roh = str(wert).strip().replace(",", ".")
            if not roh:
                continue
            try:
                zahl = float(roh)
            except ValueError:
                ungueltig.append(f"{sektion}.{feld}: „{wert}“ ist keine Zahl")
                continue
            if zahl < 0:
                ungueltig.append(f"{sektion}.{feld}: darf nicht negativ sein")
                continue
            cfg[sektion][feld] = int(zahl) if isinstance(alt, int) and zahl == int(zahl) else zahl
        elif isinstance(alt, list):
            cfg[sektion][feld] = [t.strip() for t in wert.split(",") if t.strip()]
        else:
            cfg[sektion][feld] = wert
    # Ein nicht angehakter Schalter wird vom Browser nicht mitgeschickt — sein
    # Fehlen bedeutet "aus". Zurueckgesetzt werden aber nur die Schalter, die
    # das abgeschickte Formular auch enthielt (verstecktes Feld _schalter).
    # Ohne diese Einschraenkung schaltete ein Formular mit Teilinhalt alles ab,
    # was es nicht kannte: Auslandsfilter, Pruefweg, Validierungspflicht — und
    # zwar ohne Meldung. Genau das ist im Selbsttest passiert.
    # Ist die Quelle in der Unit festgenagelt, kommen repo und zweig gar nicht
    # erst aus dem Formular — das Feld ist dort nur zur Anzeige.
    if updater.quelle(cfg)[2]:
        for feld in ("repo", "zweig"):
            cfg["update"][feld] = vorher_update.get(feld, cfg["update"].get(feld))

    # Das Leitweg-Feld steht seit dem 12.10.2026 auch hier und nicht nur auf
    # /einrichtung/leitweg. Es gelten dieselben Regeln wie dort: Der Name wird
    # in die Abfrage eingesetzt, nicht gebunden — nur UDFC01..UDFC40 kommen
    # durch. Die Schleife oben hat den Rohwert schon eingetragen; hier wird er
    # normalisiert oder abgelehnt.
    if "property.udf_leitweg" in formular:
        udf = str(formular["property.udf_leitweg"]).strip().upper()
        if udf and udf not in opera.UDF_SPALTEN:
            ungueltig.append(f"Leitweg-ID-Feld: „{udf}“ ist kein gültiges Feld — "
                             "erlaubt sind UDFC01 bis UDFC40")
        else:
            cfg["property"]["udf_leitweg"] = udf

    # Die Mailfelder: dieselben Regeln wie beim Leitweg-Feld.
    for schluessel, name in (("udf_mail_profil", "Mailfeld am Profil"),
                             ("udf_mail_reservierung", "Mailfeld an der Reservierung")):
        if f"property.{schluessel}" in formular:
            udf = str(formular[f"property.{schluessel}"]).strip().upper()
            if udf and udf not in opera.UDF_SPALTEN:
                ungueltig.append(f"{name}: „{udf}“ ist kein gültiges Feld — erlaubt sind "
                                 "UDFC01 bis UDFC40")
            else:
                cfg["property"][schluessel] = udf
    # Die BT-10-Vorlage: Eine fehlerhafte griffe nie, und das stuende nur im
    # Protokoll. Deshalb beim Speichern ablehnen.
    if "property.buyerreference_vorlage" in formular:
        cfg["property"]["buyerreference_vorlage"] = str(
            formular["property.buyerreference_vorlage"]).strip()
        fehler_vorlage = opera.vorlage_pruefen(cfg["property"]["buyerreference_vorlage"])
        if fehler_vorlage:
            ungueltig.append(f"Vorlage für BT-10: {fehler_vorlage}")
    # Codes fuer die Gegenprobe (1.8.0): beim Speichern pruefen, gross schreiben.
    for _feld in ("codes_durchlauf", "codes_wie_steuer"):
        if f"property.{_feld}" in formular:
            _roh = str(formular[f"property.{_feld}"])
            _cf = xml_build.trx_codes_pruefen(_roh)
            if _cf:
                ungueltig.append(f"{_feld}: {_cf}")
            else:
                cfg["property"][_feld] = xml_build.trx_code_liste(_roh)
    _doppelt = xml_build.codes_doppelt(cfg["property"])
    if _doppelt:
        ungueltig.append("Ein Code kann nicht zugleich durchlaufender Posten und „wie eine Steuer“ sein: "
                         + ", ".join(_doppelt))
    # BT-30/BT-33: nur von Hand; beim Speichern pruefen und vereinheitlichen.
    if "property.handelsregister" in formular:
        _hr = " ".join(str(formular["property.handelsregister"]).split())
        _hr_fehler = xml_build.registernummer_pruefen(_hr)
        if _hr_fehler:
            ungueltig.append(f"Registernummer (BT-30): {_hr_fehler}")
        else:
            cfg["property"]["handelsregister"] = xml_build.registernummer_normal(_hr)
    if "property.rechtliche_angaben" in formular:
        _ra = str(formular["property.rechtliche_angaben"])
        _ra_fehler = xml_build.rechtliche_angaben_pruefen(_ra)
        if _ra_fehler:
            ungueltig.append(f"Rechtliche Angaben (BT-33): {_ra_fehler}")
        else:
            cfg["property"]["rechtliche_angaben"] = _ra.strip()
    if (cfg["property"].get("udf_mail_profil") and
            cfg["property"].get("udf_mail_profil") == cfg["property"].get("udf_leitweg")):
        ungueltig.append("Mailfeld am Profil und Leitweg-Feld dürfen nicht dasselbe Feld sein")

    if any(k.startswith("bericht.") for k in formular):
        # Der Schalter wird erst weiter unten ausgewertet; fuer die Pruefung
        # zaehlt, was das Formular sagt.
        probe = json.loads(json.dumps(cfg))
        if "bericht.aktiv" in (formular.get("_schalter") or "") and "bericht.aktiv" not in formular:
            probe["bericht"]["aktiv"] = False
        ungueltig += monatsbericht.pruefen(probe)

    # Anmeldung am Mailserver: Passwort oder Microsoft 365 (OAuth). Auf OAuth
    # umgestellt wird nur, wenn die Einrichtung vollstaendig ist — sonst
    # stuende der Versand nach dem Speichern still, und das erst beim
    # naechsten Rechnungslauf sichtbar.
    # Das Geheimnis ohne Leerzeichen am Rand: Aus dem Entra-Portal kopiert,
    # rutscht leicht eines mit. Nur Leerzeichen gilt als leer — dann bleibt
    # das gespeicherte stehen, statt von Leerzeichen ueberschrieben zu werden.
    if "mail.oauth_geheimnis" in formular:
        cfg["mail"]["oauth_geheimnis"] = str(formular["mail.oauth_geheimnis"] or "").strip()
    if "mail.anmeldung" in formular:
        anmeldung = str(formular["mail.anmeldung"]).strip().lower()
        if anmeldung not in m365.ARTEN and str(formular["mail.anmeldung"]) == vorher_anmeldung:
            # Der von Hand eingetragene, unbekannte Wert kam unveraendert
            # zurueck: stehen lassen (die Seite warnt), damit sich andere
            # Einstellungen trotzdem speichern lassen.
            cfg["mail"]["anmeldung"] = vorher_anmeldung
        elif anmeldung not in m365.ARTEN:
            ungueltig.append(f"Anmeldung am Mailserver: „{anmeldung}“ ist unbekannt")
        else:
            cfg["mail"]["anmeldung"] = anmeldung
            for feld in ("oauth_mandant", "oauth_client_id"):
                cfg["mail"][feld] = str(cfg["mail"].get(feld) or "").strip()
            if anmeldung == m365.OAUTH:
                probe = dict(cfg["mail"])
                probe["oauth_geheimnis"] = probe.get("oauth_geheimnis") or vorher_oauth_geheimnis
                fehler_oauth = m365.einstellungen_pruefen(probe)
                if fehler_oauth:
                    ungueltig.append("Microsoft 365 (OAuth): " + "; ".join(fehler_oauth))

    if ungueltig:
        return _nicht_gespeichert("; ".join(ungueltig))
    # Erlaubte Netze: jeder Eintrag muss ein Netz sein. Ob das Netz, aus dem
    # gerade gespeichert wird, darin liegt, prueft dieser Zweig erst weiter
    # unten nach den Schaltern (Netzfilter an/aus steht erst dann fest).
    netze = cfg["server"].get("erlaubte_netze") or []
    for netz in netze:
        try:
            ipaddress.ip_network(netz, strict=False)
        except ValueError:
            return _nicht_gespeichert(f"„{netz}“ ist kein gültiges Netz (z. B. 10.0.0.0/8)")

    # Eine unbekannte XRechnung-Version wird nicht gespeichert: Ab dem naechsten
    # Lauf liesse sich sonst keine einzige Rechnung mehr erzeugen.
    try:
        xml_build.version_aus(cfg)
    except xml_build.XmlFehler as e:
        return _nicht_gespeichert(str(e))

    gezeigt = {s.strip() for s in (formular.get("_schalter") or "").split(",") if s.strip()}
    for sektion, feld in SCHALTER:
        name = f"{sektion}.{feld}"
        if name in gezeigt and name not in formular:
            cfg[sektion][feld] = False

    # Selbst aussperren: ERST NACH den Schaltern pruefen. Ob der Netzfilter
    # an ist, steht erst jetzt fest — wer ihn im selben Zug einschaltet und
    # von ausserhalb der Liste kommt, wuerde sich sonst aussperren. Ist er
    # aus, gibt es nichts auszusperren; die Liste wird trotzdem auf gueltige
    # Netze geprueft (oben), damit sie beim Wiedereinschalten traegt.
    ip = request.client.host if request.client else ""
    if not auth.zugang_aus_netz(ip, cfg["server"]):
        return _nicht_gespeichert(f"Ihre Adresse {ip} läge außerhalb der erlaubten Netze; "
                                  "Sie hätten sich ausgesperrt")

    # ERST NACH dem Auswerten der Schalter: Ein nicht angehakter Schalter kommt
    # gar nicht im Formular an; davor stand hier noch der alte Wert, und die
    # Pruefung lief ins Leere.
    # Pflicht ohne eingeschaltete Validierung sperrt jede Rechnung — und zwar
    # dauerhaft und ohne dass die Seite es sagt.
    if cfg["validierung"].get("pflicht") and not cfg["validierung"].get("aktiv"):
        return _nicht_gespeichert("„Pflicht“ ohne eingeschaltete Validierung würde jeden Versand "
                                  "sperren. Entweder die Validierung einschalten oder die Pflicht abwählen.")

    try:
        config.speichern(cfg)
    except config.KonfigFehler as e:
        store.protokoll("konfiguration", f"nicht gespeichert: {e}",
                        benutzer=request.state.benutzer, erfolg=False)
        return _nicht_gespeichert(str(e))
    store.protokoll("konfiguration", "geaendert", benutzer=request.state.benutzer)
    # Das Oeffnen fuer alle Netze ist eine Sicherheitsentscheidung — wer sie
    # wann getroffen hat, soll sich nachlesen lassen.
    if auth.netzfilter_aktiv(cfg["server"]) != vorher_netzfilter:
        store.protokoll("konfiguration", "Netzfilter " + (
            "eingeschaltet — nur erlaubte Netze" if auth.netzfilter_aktiv(cfg["server"])
            else "ausgeschaltet — Zugriff aus allen Netzen, nur die Anmeldung schützt"),
            benutzer=request.state.benutzer)
    if (cfg["property"].get("udf_leitweg") or "") != vorher_udf:
        store.protokoll("einrichtung", "Leitweg-Feld gesetzt auf "
                        f"{cfg['property'].get('udf_leitweg') or '(keines)'}",
                        benutzer=request.state.benutzer)
    # Die Automatik folgt dem Schalter sofort. Vorher zeigte die Kopfzeile nach
    # dem Speichern "Automatik an", waehrend bis zum Neustart nichts lief.
    if bool(cfg["automatik"].get("aktiv")) != vorher_automatik:
        if cfg["automatik"].get("aktiv"):
            automatik.starten()
        else:
            automatik.stoppen()
    # Verbindung verwerfen: Beim naechsten Zugriff wird sie mit den neuen
    # Zugangsdaten neu aufgebaut. VOR der Mailprobe — deren Warnung kehrte
    # vorher frueh zurueck, und die alte Verbindung blieb stehen.
    #
    # Nicht mitten in einen Automatiklauf hinein: Dort haengt eine Abfrage
    # daran. Der Lauf benutzt dann noch die alte Verbindung; die naechste
    # Anfrage baut sie ohnehin neu auf.
    if not automatik.laeuft_gerade():
        db.stop()
    else:
        store.protokoll("konfiguration", "Datenbankverbindung bleibt vorerst stehen — "
                        "ein Automatiklauf arbeitet gerade", benutzer=request.state.benutzer)
    # Geprueft wird, wenn der Versand eingeschaltet ist ODER der Servername
    # gerade geaendert wurde — sonst bekaeme niemand eine Warnung, der den
    # Server einrichtet, waehrend der Versand noch aus ist. Und wer an anderen
    # Feldern arbeitet, wartet nicht jedes Mal auf den Zeitablauf: Bei einem
    # gefilterten Namen dauert die Probe die vollen drei Sekunden, weil kein
    # "Connection refused" zurueckkommt, sondern gar nichts.
    geaendert = (cfg["mail"].get("smtp_host"), cfg["mail"].get("smtp_port")) != vorher_mail
    warnung = (await asyncio.to_thread(mailer.host_pruefen, cfg)
               if (cfg["mail"].get("aktiv") or geaendert) else "")
    if warnung:
        store.protokoll("konfiguration", warnung,
                        benutzer=request.state.benutzer, erfolg=False)
        return _zur_konfiguration(f"Gespeichert — ACHTUNG: {warnung}")
    return RedirectResponse("/konfiguration?meldung=Gespeichert", status_code=303)


@app.post("/update/zuruecksetzen")
def update_zuruecksetzen(request: Request, freigabe: str = Form("")):
    """Auf eine frühere Freigabe zurückgehen — ein Umhängen, kein Rückspielen."""
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    meldung = updater.zuruecksetzen(freigabe.strip(), benutzer=request.state.benutzer)
    return _zur_konfiguration(str(meldung))


@app.get("/einrichtung/leitweg", response_class=HTMLResponse)
def einrichtung_leitweg(request: Request, pruefen: str = "", meldung: str = ""):
    """Einrichtungsseite fuer das Leitweg-ID-Feld.

    Sie beantwortet die drei Fragen, die bei jeder neuen Installation
    dieselben sind: Welches Feld ist frei? Welches nehmen wir? Und wie bekommt
    man es in OPERA sichtbar? Ohne diese Seite muss jedes Haus im Data
    Dictionary nachsehen — und dabei ist genau der Fehler entstanden, der uns
    zwei Tage gekostet hat: das Feld an der falschen Kartei."""
    cfg = config.laden()
    felder: list = []
    fehler = ""
    if pruefen:
        try:
            felder = opera.udf_uebersicht()
        except Exception as e:
            log.exception("UDF-Uebersicht nicht lesbar")
            fehler = str(e)
    return seiten.TemplateResponse(request, "einrichtung_leitweg.html", _kontext(
        request, cfg=config.oeffentlich(cfg), felder=felder, fehler=fehler,
        meldung=meldung, geprueft=bool(pruefen)))


@app.post("/einrichtung/leitweg")
def einrichtung_leitweg_speichern(request: Request, feld: str = Form(""),
                                        bedeutung: str = Form("")):
    if not _darf_verwalten(request):
        return RedirectResponse("/einrichtung/leitweg?meldung=Keine Berechtigung",
                                status_code=303)
    cfg = config.laden()
    feld = (feld or "").strip().upper()
    if feld and feld not in opera.UDF_SPALTEN:
        return RedirectResponse(
            f"/einrichtung/leitweg?meldung=„{feld}“ ist kein gültiges Feld. "
            "Erlaubt sind UDFC01 bis UDFC40.", status_code=303)
    cfg["property"]["udf_leitweg"] = feld
    if bedeutung in ("erlaubt", "schliesst_aus"):
        cfg["property"]["udf_erechnung_bedeutung"] = bedeutung
    try:
        config.speichern(cfg)
    except config.KonfigFehler as e:
        return RedirectResponse(f"/einrichtung/leitweg?meldung=NICHT GESPEICHERT — {e}",
                                status_code=303)
    store.protokoll("einrichtung", f"Leitweg-Feld gesetzt auf {feld or '(keines)'}",
                    benutzer=request.state.benutzer)
    return RedirectResponse(
        "/einrichtung/leitweg?meldung=" + (
            f"Gespeichert. Die Anwendung liest die Leitweg-ID ab jetzt aus {feld}."
            if feld else "Gespeichert. Es wird kein Feld ausgelesen."),
        status_code=303)


def hotelcode_pruefen(cfg: dict) -> str:
    """Gibt es den eingetragenen Hotelcode in dieser OPERA-Datenbank?

    Jede Abfrage der Anwendung grenzt auf ihn ein. Ein falscher Code liefert
    keine Fehlermeldung, sondern einfach keine Rechnungen - und in einer
    Multiproperty-Datenbank mit dem Code des Nachbarhauses die Rechnungen
    des Nachbarhauses. Deshalb sagt der Verbindungstest, welches Haus der
    Code bezeichnet, und nennt bei einem unbekannten die vorhandenen."""
    code = str((cfg.get("property") or {}).get("resort") or "").strip()
    try:
        haeuser = db.abfrage(opera._sql("resort_liste.sql", cfg), {})
    except Exception as e:
        return f" Hotelcode nicht geprüft: {e}"
    namen = {str(h.get("resort") or ""): str(h.get("name") or "") for h in haeuser}
    if code in namen:
        andere = len(namen) - 1
        return (f" Hotelcode {code}: {namen[code]}"
                + (f" (in dieser Datenbank gibt es {andere} weitere)." if andere else "."))
    liste = ", ".join(f"{k} ({v})" if v else k for k, v in namen.items())
    return (f" ACHTUNG: Den Hotelcode „{code or 'leer'}“ gibt es in dieser OPERA-Datenbank nicht. "
            f"Vorhanden: {liste or 'keiner'}.")


@app.post("/konfiguration/dbtest")
def dbtest(request: Request):
    # Baut die Datenbankverbindung ab und neu. Waehrend ein Automatiklauf sie
    # benutzt, risse das ihm die Verbindung mitten in einer Abfrage weg.
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    if automatik.laeuft_gerade():
        return RedirectResponse("/konfiguration?meldung=" + BESCHAEFTIGT, status_code=303)
    try:
        db.stop()
        cfg = config.laden()
        banner = db.pruefen(cfg)
        # Nicht nur die Verbindung: Passen die Abfragen zu dieser OPERA-Version?
        opera._spaltenstand.clear()
        befunde = opera.abfragen_pruefen(cfg)
        fehlt = opera.fehlende_spalten(cfg)
        modus = (" Ältere OPERA-Version ohne " + " und ".join(sorted(fehlt))
                 + " in FOLIO$_TAX — die Anwendung arbeitet mit Ersatz "
                 "(Firma aus der Reservierung, ohne Belegart)." if fehlt else "")
        modus += hotelcode_pruefen(cfg)
        if befunde:
            meldung = (f"Verbindung steht ({banner}), aber {len(befunde)} Abfrage(n) passen nicht "
                       f"zu dieser OPERA-Datenbank — in diesem Punkt wird sie nicht unterstützt: "
                       + " · ".join(befunde) + modus)
        else:
            meldung = (f"Verbindung steht: {banner}. Alle Abfragen passen zu dieser "
                       f"OPERA-Datenbank.{modus}")
    except Exception as e:
        meldung = f"Fehler: {e}"
        if oracle_client.ist_dpy3015(str(e)):
            meldung += (" — Die Datenbank nutzt ein altes Passwortverfahren. Abhilfe: unten "
                        "„Oracle-Client einrichten“ drücken.")
    return _zur_konfiguration(str(meldung))


@app.post("/konfiguration/oracle_client")
def oracle_client_einrichten(request: Request):
    """Fehler DPY-3015 beheben: Client suchen oder laden, mit echter Anmeldung
    probieren, erst dann Thick-Modus und Pfad eintragen und neu starten.
    Siehe app/oracle_client.py."""
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    if automatik.laeuft_gerade():
        return RedirectResponse("/konfiguration?meldung=" + BESCHAEFTIGT, status_code=303)
    cfg = config.laden()
    try:
        ordner, schritte = oracle_client.einrichten(cfg)
    except Exception as e:  # noqa: BLE001 — Grund in die Meldung
        log.exception("Oracle-Client einrichten")
        ordner, schritte = None, [str(e)]
    verlauf = " · ".join(schritte) or "kein Oracle-Client gefunden"
    if not ordner:
        store.protokoll("konfiguration", "Oracle-Client nicht eingerichtet: " + verlauf,
                        benutzer=request.state.benutzer, erfolg=False)
        return _zur_konfiguration("Oracle-Client nicht eingerichtet: " + verlauf)
    cfg.setdefault("datenbank", {})["thick_mode"] = True
    cfg["datenbank"]["oracle_client_pfad"] = str(ordner)
    try:
        config.speichern(cfg)
    except config.KonfigFehler as e:
        return _zur_konfiguration(f"Fehler: {e}")
    store.protokoll("konfiguration", f"Oracle-Client eingerichtet, Thick-Modus mit {ordner}: "
                    + verlauf, benutzer=request.state.benutzer)
    store.protokoll("neustart", "nach Einrichten des Oracle-Clients ausgelöst",
                    benutzer=request.state.benutzer)
    from threading import Timer
    from html import escape
    Timer(1.0, updater.neustart).start()
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><meta http-equiv=refresh content='8;url=/konfiguration'>"
        "<title>Neustart</title><body style='font-family:sans-serif;max-width:40rem;margin:3rem auto'>"
        "<h1>Oracle-Client eingerichtet</h1>"
        f"<p>{escape(verlauf)}</p><p>Thick-Modus ist eingetragen mit <code>{escape(str(ordner))}</code>.</p>"
        "<p><strong>Der Dienst startet jetzt neu.</strong> Diese Seite lädt in einigen Sekunden die "
        "Konfiguration; danach „Datenbank testen“.</p><p><a href='/konfiguration'>Zur Konfiguration</a></p>")


@app.get("/einrichtung/anzahlungen", response_class=HTMLResponse)
def einrichtung_anzahlungen(request: Request, pruefen: str = "", meldung: str = ""):
    """Einrichtungsseite fuer die Anzahlungserkennung.

    Sie beantwortet die Frage, die sich in jedem Haus anders beantwortet:
    Fuehrt dieses Haus Anzahlungen als eigene Belege — dann erkennt die
    Anwendung sie am Belegstatus und braucht keine Codes — oder bucht es sie
    innerhalb desselben Belegs um? Im zweiten Fall greift die Statusregel
    nicht, und dann muessen die Umsatzcodes hier hinein.

    Fruher stand dahinter ein Knopf, der das Ergebnis in eine Meldungszeile
    schrieb. Eine Zeile ist der falsche Ort fuer eine Auswahl: Man kann sie
    nicht lesen, nicht vergleichen und nichts daraus uebernehmen."""
    cfg = config.laden()
    zeilen: list = []
    fehler = ""
    if pruefen:
        try:
            zeilen = opera.anzahlungscodes_ermitteln(cfg)
        except Exception as e:
            log.exception("Anzahlungscodes nicht ermittelbar")
            fehler = str(e)
    gewaehlt = [str(c).upper() for c in ((cfg.get("auswahl") or {}).get("anzahlungscodes") or [])]
    # Zahlungsarten getrennt: Sie stehen zwar auf dem Anzahlungsbeleg, sind
    # aber das MITTEL, mit dem gezahlt wurde — Karte, Ueberweisung, PayPal.
    # Genau diese Vermischung liess die frueher fest verdrahtete Codeliste
    # unbrauchbar werden.
    echte = [z for z in zeilen if str(z.get("zahlungsart") or "N").upper() != "J"]
    zahlarten = [z for z in zeilen if str(z.get("zahlungsart") or "N").upper() == "J"]
    return seiten.TemplateResponse(request, "einrichtung_anzahlungen.html", _kontext(
        request, echte=echte, zahlarten=zahlarten, fehler=fehler,
        geprueft=bool(pruefen), gewaehlt=gewaehlt, meldung=meldung,
        status=opera.anzahlung_status(cfg)))


@app.post("/einrichtung/anzahlungen")
async def einrichtung_anzahlungen_speichern(request: Request):
    if not _darf_verwalten(request):
        return RedirectResponse("/einrichtung/anzahlungen?meldung=Keine Berechtigung",
                                status_code=303)
    form = await request.form()
    codes = [w.strip().upper() for w in form.getlist("code") if w.strip()]
    # Von Hand ergaenzte Codes: Ein Haus kann einen benutzen, der im
    # gemessenen Zeitraum nicht vorkam.
    for w in re.split(r"[\s,;]+", form.get("eigene", "") or ""):
        if w.strip() and w.strip().upper() not in codes:
            codes.append(w.strip().upper())
    cfg = config.laden()
    cfg.setdefault("auswahl", {})["anzahlungscodes"] = codes
    try:
        config.speichern(cfg)
    except config.KonfigFehler as e:
        return RedirectResponse(f"/einrichtung/anzahlungen?meldung=Fehler: {e}", status_code=303)
    store.protokoll("konfiguration", "Anzahlungscodes gesetzt: "
                    + (", ".join(codes) if codes else "keine (nur Belegstatus)"),
                    benutzer=request.state.benutzer)
    hinweis = (f"{len(codes)} Umsatzcode(s) uebernommen: " + ", ".join(codes)) if codes else \
              "Keine Codes — es gilt allein der Belegstatus. Das ist der Normalfall."
    return RedirectResponse(f"/einrichtung/anzahlungen?meldung={hinweis}", status_code=303)


@app.get("/einrichtung/zahlungsarten", response_class=HTMLResponse)
def einrichtung_zahlungsarten(request: Request, pruefen: str = "", meldung: str = ""):
    """Welche Zahlungscodes zaehlen als Zahlung (BT-113, BT-20), und unter
    welchem Namen stehen sie im Zahlungstext? Die Codes kommen aus OPERA."""
    from app import xml_build as _xb
    cfg = config.laden()
    a = cfg.get("auswahl") or {}
    liste = opera._codes(a.get("zahlungscodes")) or []
    keine = opera.keine_zahlung_codes(cfg)
    namen = opera.zahlart_namen(cfg)
    zeilen: list = []
    fehler = ""
    if pruefen:
        try:
            zeilen = [dict(z) for z in opera.zahlungscodes_ermitteln(cfg)]
        except Exception as e:
            log.exception("Zahlungscodes nicht ermittelbar")
            fehler = str(e)
    for z in zeilen:
        code = str(z.get("trx_code") or "").strip()
        z["trx_code"] = code
        z["zaehlt"] = (code in liste) if liste else (
            str(z.get("gruppe") or "").upper() == "PAY" and code not in keine
            and not z.get("parameter"))
        z["vorschlag"] = _xb.zahlart_text(z.get("bezeichnung"))
    gesehen = {z["trx_code"] for z in zeilen}
    eigene = ", ".join(c for c in liste if c not in gesehen) if zeilen else ""
    return seiten.TemplateResponse(request, "einrichtung_zahlungsarten.html", _kontext(
        request, zeilen=zeilen, fehler=fehler, geprueft=bool(pruefen), liste=liste,
        keine=keine, namen=namen, eigene=eigene, meldung=meldung,
        eingerichtet=bool(opera.zahlungscodes_bekannt(cfg))))


@app.post("/einrichtung/zahlungsarten")
async def einrichtung_zahlungsarten_speichern(request: Request):
    if not _darf_verwalten(request):
        return RedirectResponse("/einrichtung/zahlungsarten?meldung=Keine Berechtigung",
                                status_code=303)
    form = await request.form()
    cfg = config.laden()
    a = cfg.setdefault("auswahl", {})
    namen = dict(opera.zahlart_namen(cfg))
    for schluessel, wert in form.items():
        if schluessel.startswith("name_"):
            code = schluessel[5:].strip().upper()
            if re.fullmatch(r"[0-9A-Za-z_]{1,20}", code):
                if str(wert).strip():
                    namen[code] = " ".join(str(wert).split())[:60]
                else:
                    namen.pop(code, None)
    a["zahlart_namen"] = namen
    # Alle Codes, die auf der Seite standen — angekreuzt oder nicht. Taucht
    # spaeter auf einer Rechnung ein anderer auf, haelt die Automatik sie an
    # (ablauf.zahlungen_grund). Nur mit geladener Liste: Ohne sie waere jeder
    # Code "unbekannt".
    if form.get("geladen"):
        alle = [c.strip().upper() for c in form.getlist("alle") if c.strip()]
        for w in re.split(r"[\s,;]+", form.get("eigene", "") or ""):
            if w.strip() and w.strip().upper() not in alle:
                alle.append(w.strip().upper())
        gepruefte = opera._codes(alle)
        if gepruefte is None:
            return RedirectResponse("/einrichtung/zahlungsarten?pruefen=1&meldung=Unzulässiger Code — "
                                    "nur Buchstaben und Ziffern", status_code=303)
        if gepruefte:
            a["zahlungscodes_bekannt"] = gepruefte
    if form.get("aktion") == "vorgabe":
        a["zahlungscodes"] = []
        text = "Vorgabe: Gruppe PAY ohne die bekannten Nicht-Zahlungen"
    else:
        if not form.get("geladen"):
            return RedirectResponse("/einrichtung/zahlungsarten?meldung=Nichts gespeichert — "
                                    "erst „In der Datenbank nachsehen“", status_code=303)
        # Grossbuchstaben wie auf der Anzahlungsseite: TRX_CODE steht in OPERA so.
        codes = [c.strip().upper() for c in form.getlist("code") if c.strip()]
        for w in re.split(r"[\s,;]+", form.get("eigene", "") or ""):
            if w.strip() and w.strip().upper() not in codes:
                codes.append(w.strip().upper())
        if opera._codes(codes) is None:
            return RedirectResponse("/einrichtung/zahlungsarten?pruefen=1&meldung=Unzulässiger Code — "
                                    "nur Buchstaben und Ziffern", status_code=303)
        a["zahlungscodes"] = codes
        text = ("Zahlungscodes: " + ", ".join(codes)) if codes else \
            "keine Auswahl — es gilt die Vorgabe"
    try:
        config.speichern(cfg)
    except config.KonfigFehler as e:
        return RedirectResponse(f"/einrichtung/zahlungsarten?meldung=Fehler: {e}", status_code=303)
    store.protokoll("konfiguration", text, benutzer=request.state.benutzer)
    return RedirectResponse(f"/einrichtung/zahlungsarten?pruefen=1&meldung=Gespeichert. {text}",
                            status_code=303)


@app.post("/konfiguration/mailtest")
def mailtest(request: Request, an: str = Form(...)):
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    try:
        ergebnis = mailer.test(config.laden(), an)
        abgelehnt = getattr(ergebnis, "bcc_abgelehnt", None)
        if abgelehnt:
            text = mailer.ablehnung_text(abgelehnt)
            meldung = (f"Testmail an {an} verschickt — ABER die Blindkopie wurde vom "
                       f"Mailserver abgelehnt: {text}")
            store.protokoll("testmail", f"an {an}; Blindkopie abgelehnt: {text}",
                            benutzer=request.state.benutzer, erfolg=False)
        else:
            meldung = f"Testmail an {an} verschickt (BCC inbegriffen)"
    except Exception as e:
        meldung = f"Fehler: {e}"
    return _zur_konfiguration(str(meldung))


# ------------------------------------------------------------ Monatsbericht
@app.get("/bericht/vorschau")
def bericht_vorschau(request: Request):
    """Der Bericht ueber den Vormonat, wie er hinausginge. Schreibt nichts."""
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    cfg = config.laden()
    betreff, inhalt = monatsbericht.text(cfg, *monatsbericht.vormonat())
    return Response(f"Betreff: {betreff}\n\n{inhalt}", media_type="text/plain; charset=utf-8")


@app.post("/bericht/senden")
def bericht_senden(request: Request, an: str = Form("")):
    """Den Bericht ueber den Vormonat sofort senden. Mit 'an' als Probe an eine
    Adresse — das zaehlt nicht als Monatsbericht. Ohne 'an' an alle
    eingetragenen Empfaenger; dann geht er an dem Versandtag nicht noch einmal."""
    if not _darf_verwalten(request):
        return RedirectResponse("/konfiguration?meldung=Keine Berechtigung", status_code=303)
    cfg = config.laden()
    ziel = (an or "").strip()
    try:
        gegangen = monatsbericht.senden(cfg, *monatsbericht.vormonat(),
                                        benutzer=request.state.benutzer,
                                        an=[ziel] if ziel else None)
        meldung = (f"Monatsbericht {monatsbericht.monat_text(monatsbericht.vormonat()[0])} "
                   f"an {', '.join(gegangen)} verschickt"
                   + (" (Probe — der regulaere Bericht geht trotzdem)" if ziel else ""))
    except Exception as e:
        meldung = f"Fehler: {e}"
    return _zur_konfiguration(str(meldung))


# --------------------------------------------------------------------- Hilfe
HILFE = {"handbuch": ("HANDBUCH.md", "Handbuch"),
         "installation": ("INSTALLATION.md", "Installation")}


def _hilfe(request: Request, seite: str):
    datei, titel = HILFE[seite]
    pfad = BASE / datei
    if not pfad.exists():
        text, verzeichnis = f"<p>Die Datei {datei} liegt nicht im Programmordner.</p>", []
    else:
        text, verzeichnis = markdown.rendern(pfad.read_text(encoding="utf-8"))
    return seiten.TemplateResponse(request, "hilfe.html", _kontext(
        request, text=text, verzeichnis=verzeichnis, seite=seite, titel=titel))


@app.get("/hilfe", response_class=HTMLResponse)
def hilfe(request: Request):
    return _hilfe(request, "handbuch")


@app.get("/hilfe/installation", response_class=HTMLResponse)
def hilfe_installation(request: Request):
    return _hilfe(request, "installation")


@app.get("/protokoll", response_class=HTMLResponse)
def protokoll(request: Request):
    return seiten.TemplateResponse(request, "protokoll.html", _kontext(
        request, eintraege=store.protokoll_lesen(300)))


# Zahlungsanforderung fuer Anzahlungen (app/zahlungsanforderung.py). Ganz am
# Ende, weil die Seiten seiten, _kontext und _darf_verwalten von hier benutzen.
from . import zahlungsanforderung_web  # noqa: E402
app.include_router(zahlungsanforderung_web.router)
