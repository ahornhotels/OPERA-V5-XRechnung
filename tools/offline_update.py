"""
tools/offline_update.py
-----------------------
Update ohne Internet: spielt ein Release-ZIP (aus dem Offline-Paket, siehe
tools/offline_paket.py) in eine Installation ein - mit demselben Austausch wie
das Online-Update (app/austausch.py), also ganz oder gar nicht.

Aufruf am Server, als Administrator (normalerweise ueber update.cmd):

    <Installation>\\.venv\\Scripts\\python.exe -I offline_update.py
        --paket-ordner <Paket>\\releases --ziel <Installation> [--ausgabe 1|2|3]

oder mit einem einzelnen ZIP:

    ... offline_update.py <Release.zip> --ziel <Installation>

Ablauf: ZIP vollstaendig pruefen, Abhaengigkeiten pruefen, nachfragen, Dienst
anhalten, Programm sichern, Dateien austauschen, Dienst starten. Ist das ZIP
beschaedigt, fehlt ein Python-Paket oder laesst sich der Dienst nicht anhalten,
wird keine Datei angefasst.

Einstellungen (config\\), Daten und Rechnungen (data\\), Protokolle (logs\\),
Erscheinungsbild (branding\\), die Python-Umgebung (.venv\\), nssm.exe und das
Pruefwerkzeug (validation\\) bleiben unberuehrt. An OPERA aendert das Update
nichts.

Nur Standardbibliothek. Die Austausch-Logik wird aus dem ZIP selbst geladen,
damit eine Installation nach den Regeln des neuen Standes eingespielt wird.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import types
import zipfile
from datetime import datetime
from pathlib import Path

DIENST_PRAEFIX = "OperaXRechnung"
_LOGIK_PFAD = "app/austausch.py"
ARBEIT = ".offline-update.paket"           # Auspackort, liegt IN der Installation (gleiches Laufwerk, gleiche Rechte)

# Die Ausgaben in der Reihenfolge der Auswahl: (Ziffer, Zweig, Anzeige)
AUSGABEN = [("1", "main", "Standard"),
            ("2", "TBH", "TBH"),
            ("3", "NoNetworkCheck_dangerous", "NoNetworkCheck (ohne Netzpruefung)")]


class OfflineFehler(Exception):
    pass


def altdateien_liegen(ziel: Path) -> bool:
    """Liegen unter .aktualisierung.alt noch DATEIEN? Leere Ordner, die ein
    Virenscanner festhielt, zaehlen nicht."""
    alt = ziel / ".aktualisierung.alt"

    def _wirf(e):
        raise e
    try:
        if not alt.exists():
            return False
        for _, ordner, dateien in os.walk(alt, onerror=_wirf):
            if dateien or any(os.path.islink(os.path.join(_, o)) for o in ordner):
                return True
    except OSError:
        return True                            # nicht lesbar: im Zweifel ja
    return False


def leere_reste_entfernen(ziel: Path) -> None:
    """Nur leere Ordner unter .aktualisierung.alt abbauen, von unten nach
    oben mit rmdir - eine Datei darin verhindert das von selbst."""
    alt = ziel / ".aktualisierung.alt"
    for ordner, _, _ in os.walk(alt, topdown=False):
        try:
            os.rmdir(ordner)
        except OSError:
            pass


class RueckwegGescheitert(OfflineFehler):
    """Der Austausch brach ab UND sein Rueckweg gelang nur teilweise: Dann
    darf der Dienst auf keinen Fall wieder starten."""


# ─────────────────────────── Paket ───────────────────────────

def _pfad_sicher(rel: str) -> bool:
    """Nichts, was aus dem Ordner herausfuehrt oder unter Windows anders
    ankommt als geschrieben."""
    rel = rel.replace("\\", "/")
    teile = rel.split("/")
    return bool(rel) and not rel.startswith("/") and ":" not in rel and all(
        t and t not in (".", "..") and t == t.rstrip(". ") for t in teile)


def zip_lesen(zip_pfad: Path) -> tuple[dict, str]:
    """({Pfad relativ zur Programmwurzel: Inhalt}, Version) - vollstaendig
    geprueft. Wirft OfflineFehler, dann ist nichts angefasst."""
    try:
        daten = Path(zip_pfad).read_bytes()
    except OSError as e:
        raise OfflineFehler(f"Die ZIP-Datei laesst sich nicht oeffnen: {e}")
    try:
        with zipfile.ZipFile(io.BytesIO(daten)) as z:
            kaputt = z.testzip()
            if kaputt:
                raise OfflineFehler(f"Update-Paket beschaedigt ({kaputt}). Bitte neu auf den Server kopieren.")
            namen = [i.filename for i in z.infolist() if not i.is_dir()]
            koepfe = {n.replace("\\", "/").split("/", 1)[0] for n in namen}
            ab = (len(koepfe.pop()) + 1 if len(koepfe) == 1
                  and all("/" in n.replace("\\", "/") for n in namen) else 0)
            dateien = {}
            for n in namen:
                rel = n.replace("\\", "/")[ab:]
                if not _pfad_sicher(rel):
                    raise OfflineFehler(f"Update-Paket enthaelt einen unzulaessigen Pfad ({n})")
                dateien[rel] = z.read(n)
    except (zipfile.BadZipFile, OSError, EOFError, ValueError) as e:
        raise OfflineFehler(f"Update-Paket nicht lesbar: {e}")
    if "VERSION" not in dateien or "app/main.py" not in dateien:
        raise OfflineFehler("Update-Paket unvollstaendig (VERSION oder app/main.py fehlt)")
    return dateien, dateien["VERSION"].decode("utf-8", "replace").strip()


def logik_laden(dateien: dict) -> types.ModuleType:
    """app/austausch.py aus dem ZIP; fehlt es dort, die Datei neben diesem
    Programm (..\\app\\austausch.py)."""
    quelle = dateien.get(_LOGIK_PFAD)
    if quelle is None:
        neben = Path(__file__).resolve().parent.parent / "app" / "austausch.py"
        if not neben.is_file():
            raise OfflineFehler("Das ZIP enthaelt keine Austausch-Logik und neben diesem Programm liegt auch keine.")
        quelle = neben.read_bytes()
    modul = types.ModuleType("austausch_offline")
    sys.modules["austausch_offline"] = modul
    exec(compile(quelle.decode("utf-8"), _LOGIK_PFAD, "exec"), modul.__dict__)
    return modul


def version_zahlen(v: str) -> tuple:
    z = [int(x) for x in re.findall(r"\d+", (v or "").partition("-")[0])[:3]]
    return tuple(z + [0] * (3 - len(z)))


# ─────────────────────────── Installation ───────────────────────────

def installierte_version(ziel: Path) -> str:
    try:
        return (ziel / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def ziel_pruefen(ziel: Path) -> None:
    if (ziel / ".git").exists():
        raise OfflineFehler(f"{ziel} ist ein Entwicklungsordner (.git) und wird nicht ueberschrieben.")
    if (ziel / "programm" / "aktuell").exists():
        raise OfflineFehler(f"{ziel} arbeitet mit Freigaben (Linux). Dort bitte das Online-Update "
                            "oder git benutzen; dieses Paket ist fuer Windows-Installationen.")
    if not (ziel / "VERSION").is_file() or not (ziel / "app").is_dir():
        raise OfflineFehler(f"In {ziel} liegt keine Installation von OPERA XRechnung (VERSION oder "
                            "Ordner app fehlt). Bitte den Installationsordner angeben.")


def zweig_der_installation(ziel: Path) -> str:
    """Der Update-Zweig aus config\\app.json, leer wenn unbekannt."""
    try:
        cfg = json.loads((ziel / "config" / "app.json").read_text(encoding="utf-8"))
        return str(((cfg.get("update") or {}).get("zweig")) or "").strip()
    except Exception:
        return ""


def ausgabe_der_installation(ziel: Path) -> str:
    """Welche Ausgabe liegt da? An den Dateien selbst erkannt, nicht an der
    Konfiguration: Der Zweig dort steht in allen Vorlagen auf main und wird
    bei der Installation nie gesetzt. NoNetworkCheck hat den Netzschalter in
    app/auth.py, TBH (und NoNetworkCheck) den Monatsbericht."""
    try:
        if "def netzfilter_aktiv" in (ziel / "app" / "auth.py").read_text(encoding="utf-8", errors="replace"):
            return "NoNetworkCheck_dangerous"
    except OSError:
        pass
    if (ziel / "app" / "monatsbericht.py").is_file():
        return "TBH"
    return "main"


def python_der_installation(ziel: Path) -> Path:
    win = ziel / ".venv" / "Scripts" / "python.exe"
    return win if win.exists() else ziel / ".venv" / "bin" / "python"


_PRUEF_CODE = r"""
import json, re, sys
from importlib import metadata
fehlt = []
for zeile in sys.stdin.read().splitlines():
    zeile = zeile.split("#")[0].strip()
    if not zeile or zeile.startswith("-"):
        continue
    m = re.match(r"([A-Za-z0-9_.\-]+)(\[[^\]]*\])?\s*(>=\s*([0-9][0-9.]*))?", zeile)
    if not m:
        continue
    name, mindest = m.group(1), m.group(4)
    try:
        da = metadata.version(name)
    except metadata.PackageNotFoundError:
        fehlt.append(name + " (nicht installiert)")
        continue
    if mindest:
        zahl = lambda v: tuple(int(x) for x in re.findall(r"\d+", v)[:3])
        if zahl(da) < zahl(mindest):
            fehlt.append(f"{name} {da} (gebraucht: ab {mindest})")
print(json.dumps(fehlt))
"""


def abhaengigkeiten_fehlen(dateien: dict, python: Path) -> list[str]:
    """Pakete aus der neuen requirements.txt, die in der Umgebung der
    Installation fehlen oder zu alt sind. Ohne Internet laesst sich nichts
    nachinstallieren - dann wird gar nicht erst eingespielt."""
    req = dateien.get("requirements.txt")
    if not req:
        return []
    try:
        lauf = subprocess.run([str(python), "-I", "-c", _PRUEF_CODE], input=req,
                              capture_output=True, timeout=120)
        fehlt = json.loads(lauf.stdout.decode("utf-8", "replace").strip() or "null")
        if lauf.returncode != 0 or not isinstance(fehlt, list):
            raise ValueError((lauf.stderr or b"").decode("utf-8", "replace").strip()[-300:]
                             or f"Rueckgabewert {lauf.returncode}")
        return fehlt
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        raise OfflineFehler(f"Die Python-Umgebung {python} laesst sich nicht pruefen ({e}). "
                            "Es wurde nichts geaendert.")


# ─────────────────────────── Dienst ───────────────────────────

def _gleicher_ordner(a: str, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def _dienste() -> list[tuple[str, str, str]]:
    """(Name, AppDirectory, ImagePath) aller Dienste OperaXRechnung*."""
    import winreg
    aus = []
    try:
        dienste = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services")
    except OSError:
        return aus
    i = 0
    while True:
        try:
            name = winreg.EnumKey(dienste, i)
        except OSError:
            return aus
        i += 1
        if not name.lower().startswith(DIENST_PRAEFIX.lower()):
            continue
        ordner = bild = ""
        try:
            with winreg.OpenKey(dienste, name) as k:
                bild = str(winreg.QueryValueEx(k, "ImagePath")[0])
        except OSError:
            pass
        try:
            with winreg.OpenKey(dienste, name + r"\Parameters") as k:
                ordner = str(winreg.QueryValueEx(k, "AppDirectory")[0])
        except OSError:
            pass
        aus.append((name, ordner, bild))


def zustand(dienst: str) -> int:
    """Zustand laut sc query: 1 = steht, 4 = laeuft, 0 = unbekannt. Die Ziffer
    ist sprachunabhaengig, der Text daneben nicht."""
    try:
        p = subprocess.run(["sc", "query", dienst], capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return 0
    # Englisch "STATE : 4  RUNNING", deutsch "STATUS : 4  RUNNING": Das Wort
    # davor wechselt mit der Sprache, Ziffer und Zustandsname nicht.
    m = re.search(rb":\s*(\d)\s+(STOPPED|START_PENDING|STOP_PENDING|RUNNING|CONTINUE_PENDING|PAUSE_PENDING|PAUSED)\b",
                  p.stdout or b"")
    if m:
        return int(m.group(1))
    return 1 if p.returncode == 1060 else 0       # 1060: Dienst gibt es nicht


def dienst_der_installation(ziel: Path) -> str:
    """Name des Dienstes dieser Installation, leer wenn es keinen gibt.

    Zugeordnet wird ueber das Arbeitsverzeichnis (AppDirectory) oder den Pfad
    der nssm.exe im ImagePath, jeweils als derselbe Ordner im Dateisystem -
    Kurznamen und Schreibweisen spielen keine Rolle. Laeuft ein Dienst
    OperaXRechnung*, der sich keiner vorhandenen Installation zuordnen
    laesst, wird abgebrochen: Er koennte genau diese sein."""
    if sys.platform != "win32":
        return ""
    unklar = []
    for name, ordner, bild in _dienste():
        exe = re.match(r'\s*"?([^"]+?\.exe)"?(\s|$)', bild or "", re.I)
        exe_ordner = os.path.dirname(exe.group(1)) if exe else ""
        if (ordner and _gleicher_ordner(ordner, ziel)) or (
                exe_ordner and (_gleicher_ordner(exe_ordner, ziel) or _gleicher_ordner(exe_ordner, ziel / "install"))):
            return name
        if not (ordner and os.path.isdir(ordner)) and zustand(name) != 1:
            unklar.append(name)
    if unklar:
        raise OfflineFehler("Es laeuft ein Dienst, der sich keiner Installation sicher zuordnen laesst ("
                            + ", ".join(unklar) + "). Bitte ihn in services.msc anhalten, wenn er zu "
                            "dieser Installation gehoert, und update.cmd erneut starten. Es wurde nichts geaendert.")
    return ""


def dienst_aktiv(dienst: str) -> bool:
    if not dienst:
        return False
    z = zustand(dienst)
    if z == 0:
        raise OfflineFehler(f"Der Zustand des Dienstes {dienst} laesst sich nicht feststellen. "
                            "Bitte als Administrator ausfuehren. Es wurde nichts geaendert.")
    return z != 1


def dienst_anhalten(dienst: str) -> None:
    frist = time.monotonic() + 150          # die Anwendung laesst laufende Rechnungen zu Ende laufen
    naechster_stop = 0.0
    while time.monotonic() < frist:
        z = zustand(dienst)
        if z == 1:
            return
        # Wiederholt: Einen gerade startenden Dienst weist sc stop ab.
        if time.monotonic() >= naechster_stop and z != 3:
            try:
                subprocess.run(["sc", "stop", dienst], capture_output=True, timeout=15)
            except (OSError, subprocess.SubprocessError):
                pass
            naechster_stop = time.monotonic() + 5
        time.sleep(1)
    raise OfflineFehler(f"Der Dienst {dienst} laesst sich nicht anhalten. Bitte als Administrator "
                        "ausfuehren oder ihn in services.msc beenden. Es wurde nichts geaendert.")


def dienst_starten(dienst: str) -> bool:
    try:
        subprocess.run(["sc", "start", dienst], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass
    for _ in range(60):
        if zustand(dienst) == 4:
            return True
        time.sleep(1)
    return False


# ─────────────────────────── Einspielen ───────────────────────────

_GESPERRT: dict = {}


def _sperren() -> None:
    for name in ("SIGINT", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None and sig not in _GESPERRT:
            try:
                _GESPERRT[sig] = signal.signal(sig, signal.SIG_IGN)
            except (OSError, ValueError):
                pass


def _freigeben() -> None:
    while _GESPERRT:
        sig, vorher = _GESPERRT.popitem()
        try:
            signal.signal(sig, vorher)
        except (OSError, ValueError):
            pass


def einspielen(ziel: Path, dateien: dict, neu: str, quelle_name: str = "") -> dict:
    """Bringt die Installation auf den Stand von ``dateien``. Der Dienst muss
    stehen. Wirft OfflineFehler; dann ist das Programm unveraendert (oder die
    Meldung sagt ausdruecklich, was von Hand zu tun ist)."""
    logik = logik_laden(dateien)
    arbeit = ziel / ARBEIT
    shutil.rmtree(arbeit, ignore_errors=True)
    try:
        try:
            for rel, inhalt in dateien.items():
                d = arbeit / rel
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_bytes(inhalt)
        except OSError as e:
            raise OfflineFehler(f"Das Paket laesst sich in {arbeit} nicht auspacken ({e}). "
                                "Es wurde nichts am Programm geaendert.")
        zeit = datetime.now().strftime("%Y%m%d-%H%M%S")
        sicherung = ziel / "data" / f"sicherung-{zeit}"
        try:
            logik.sichern(ziel, arbeit, sicherung)
            app_json = ziel / "config" / "app.json"
            if app_json.is_file():
                shutil.copy2(app_json, sicherung / "app.json")
        except OSError as e:
            raise OfflineFehler(f"Die Sicherung nach {sicherung} ist gescheitert ({e}). "
                                "Es wurde nichts am Programm geaendert.")
        alt = installierte_version(ziel)
        # Strg+C / Strg+Untbr mitten im Austausch liesse einen Mischstand
        # zurueck: Der Rueckweg dort greift bei Dateifehlern, nicht bei einem
        # Abbruch. Gesperrt bleibt bis zum Vermerk des neuen Standes.
        _sperren()
        # main() hat geprueft, dass .aktualisierung.alt vorher NICHT da war.
        # Liegt es danach da, sind dort alte Programmdateien geblieben - ob die
        # Logik das als Meldung zurueckgibt oder mit einer Ausnahme abbricht:
        # Dann darf der Dienst nicht auf diesem Stand starten.
        try:
            ersetzt, fehler = logik.austausch_an_ort(ziel, arbeit)
        except BaseException as e:
            # Eine Ausnahme statt einer Meldung: Ob schon Dateien ersetzt
            # wurden, laesst sich nicht sicher sagen - also nicht starten.
            raise RueckwegGescheitert(f"Austausch mit {type(e).__name__} abgebrochen ({e}). Moeglicherweise "
                                      "ist das Programm teilweise ersetzt; alte Dateien liegen ggf. unter "
                                      f"{ziel / '.aktualisierung.alt'}, die Sicherung unter {sicherung}. "
                                      "Die Anwendung NICHT starten, bevor das von Hand bereinigt ist.")
        if fehler:
            try:
                text = str(fehler)
                merkmal = getattr(logik, "RUECKWEG_TEILWEISE", "")
                teilweise = ((isinstance(merkmal, str) and merkmal and merkmal in text)
                             or "nur teilweise" in text or altdateien_liegen(ziel))
            except Exception:
                teilweise = True                     # im Zweifel nicht starten
            if teilweise:
                raise RueckwegGescheitert(f"{fehler} Die Anwendung NICHT starten, bevor das von Hand bereinigt ist.")
            raise OfflineFehler(text)
    except BaseException:
        _freigeben()
        raise
    finally:
        shutil.rmtree(arbeit, ignore_errors=True)
    try:
        stand_datei = ziel / "data" / "update_stand.json"
        try:
            stand = json.loads(stand_datei.read_text(encoding="utf-8"))
            if not isinstance(stand, dict):
                stand = {}
        except Exception:
            stand = {}
        # Die Kennung des alten Standes gilt nicht mehr. Ohne sie bietet das
        # Online-Update beim naechsten Blick den Stand des Zweiges an - das ist
        # richtig, denn welcher Commit dem ZIP entspricht, weiss nur das Paket.
        stand.update({"sha": "", "version": neu, "quelle": "offline", "paket": quelle_name,
                      "eingespielt": datetime.now().astimezone().isoformat(timespec="seconds"),
                      "sicherung": str(sicherung)})
        try:
            stand_datei.parent.mkdir(parents=True, exist_ok=True)
            stand_datei.write_text(json.dumps(stand, indent=2), encoding="utf-8")
        except (OSError, ValueError):
            pass
        try:
            (ziel / "logs").mkdir(exist_ok=True)
            with open(ziel / "logs" / "offline_update.log", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now().isoformat(timespec='seconds')} {alt} -> {neu} "
                        f"({quelle_name}), Sicherung {sicherung.name}\n")
        except (OSError, ValueError):
            pass
    finally:
        _freigeben()
    return {"von": alt, "auf": neu, "bereiche": ersetzt, "sicherung": sicherung}


# ─────────────────────────── Aufruf ───────────────────────────

def _frage(text: str) -> str:
    try:
        return input(text).strip()
    except EOFError:                         # keine Eingabe moeglich = nein
        print()
        return ""


def paket_waehlen(ordner: Path, ausgabe: str, installiert: str) -> tuple[Path, str]:
    """(ZIP, Zweig) aus dem releases-Ordner des Pakets. ``installiert`` ist
    die an den Dateien erkannte Ausgabe; sie wird vorgeschlagen."""
    zips = {z: sorted(ordner.glob(f"OPERA-XRechnung-*-{z}.zip")) for _, z, _ in AUSGABEN}
    vorschlag = next((n for n, z, _ in AUSGABEN if z.lower() == (installiert or "").lower()), "")
    if not ausgabe:
        print("Welche Ausgabe soll eingespielt werden?")
        for n, z, anzeige in AUSGABEN:
            print(f"  {n} = {anzeige}" + ("   <- installiert" if n == vorschlag else ""))
        ausgabe = _frage(f"Bitte 1, 2 oder 3 eingeben{f' (Eingabetaste = {vorschlag})' if vorschlag else ''}: ") or vorschlag
    wahl = next(((z, anzeige) for n, z, anzeige in AUSGABEN if n == ausgabe.strip()), None)
    if not wahl:
        raise OfflineFehler("Ungueltige Auswahl. Es wurde nichts geaendert.")
    if not zips[wahl[0]]:
        raise OfflineFehler(f"Im Ordner {ordner} fehlt das ZIP der Ausgabe {wahl[1]}. "
                            "Bitte das Paket vollstaendig auspacken.")
    return zips[wahl[0]][-1], wahl[0]


def main(argv=None) -> int:
    for strom in (sys.stdout, sys.stderr):
        try:
            strom.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="OPERA XRechnung: Update ohne Internet einspielen")
    ap.add_argument("zip", nargs="?", help="ein einzelnes Release-ZIP (sonst --paket-ordner)")
    ap.add_argument("--paket-ordner", help="Ordner releases des Offline-Pakets")
    ap.add_argument("--ausgabe", default="", help="1 = Standard, 2 = TBH, 3 = NoNetworkCheck")
    ap.add_argument("--ziel", required=True, help="Installationsordner")
    ap.add_argument("--ja", action="store_true", help="nicht nachfragen")
    ap.add_argument("--aelter", action="store_true", help="auch eine aeltere Version einspielen")
    a = ap.parse_args(argv)
    ziel = Path(a.ziel.strip().strip('"').rstrip("\\/") or a.ziel)
    dienst, angehalten, code, nicht_starten = "", False, 1, False
    try:
        ziel_pruefen(ziel)
        alt, zweig = installierte_version(ziel), zweig_der_installation(ziel)
        installiert = ausgabe_der_installation(ziel)
        # Aeltere TBH-/NoNetworkCheck-Staende tragen die Merkmale noch nicht.
        # Holt die Installation ihre Online-Updates aber aus diesem Zweig, ist
        # sie das auch.
        if installiert == "main":
            installiert = next((z for _, z, _ in AUSGABEN if z.lower() == zweig.lower()), "main")
        anzeige = next(t for _, z, t in AUSGABEN if z == installiert)
        print(f"Installation: {ziel}")
        print(f"Installiert:  {alt}, Ausgabe {anzeige}" + (f" (Online-Update aus Zweig {zweig})" if zweig else ""))
        print()
        if a.zip:
            zip_pfad, neuer_zweig = Path(a.zip), ""
        elif a.paket_ordner:
            zip_pfad, neuer_zweig = paket_waehlen(Path(a.paket_ordner), a.ausgabe, installiert)
        else:
            raise OfflineFehler("Weder ZIP noch Paketordner angegeben.")
        dateien, neu = zip_lesen(zip_pfad)               # erst pruefen, dann Dienst anfassen
        _lg = logik_laden(dateien)
        if not (callable(getattr(_lg, "sichern", None)) and callable(getattr(_lg, "austausch_an_ort", None))):
            raise OfflineFehler("Die Austausch-Logik im Paket ist unvollstaendig (sichern/austausch_an_ort fehlt). "
                                "Es wurde nichts geaendert.")
        print(f"Paket:        {zip_pfad.name}")
        print(f"Enthaelt:     {neu}  ({len(dateien)} Dateien)")
        if neuer_zweig and neuer_zweig != installiert:
            print(f"ACHTUNG: Installiert ist die Ausgabe {anzeige}, eingespielt wird "
                  f"{next(t for _, z, t in AUSGABEN if z == neuer_zweig)}. Damit fallen deren Eigenheiten weg "
                  "bzw. kommen dazu (TBH: Monatsbericht, NoNetworkCheck: Netzschalter).")
        if neuer_zweig and zweig and neuer_zweig.lower() != zweig.lower():
            print(f"Hinweis: Die Konfiguration holt Online-Updates aus dem Zweig {zweig}. Das bleibt so. "
                  f"Soll die Installation dauerhaft {neuer_zweig} sein, danach unter Konfiguration -> "
                  "Aktualisierung den Zweig umstellen, sonst holt ein spaeteres Online-Update die alte Ausgabe.")
        if version_zahlen(neu) < version_zahlen(alt) and not a.aelter:
            raise OfflineFehler(f"Das Paket ({neu}) ist aelter als die installierte Version {alt}. "
                                "Es ist nichts zu tun. Zurueckgehen nur ausdruecklich mit --aelter.")
        fehlt = abhaengigkeiten_fehlen(dateien, python_der_installation(ziel))
        if fehlt:
            raise OfflineFehler("Der neue Stand braucht Python-Pakete, die in der Umgebung fehlen: "
                                + ", ".join(fehlt) + ". Ohne Internet lassen sie sich nicht "
                                "nachinstallieren. Es wurde nichts geaendert.")
        if not a.ja and _frage("Jetzt einspielen? (j/n) ").lower() not in ("j", "ja", "y"):
            print("Abgebrochen, nichts geaendert.")
            return 2
        if (ziel / ".aktualisierung.alt").exists() and not altdateien_liegen(ziel):
            leere_reste_entfernen(ziel)
        if (ziel / ".aktualisierung.alt").exists():
            raise OfflineFehler(f"{ziel / '.aktualisierung.alt'} liegt noch von einem abgebrochenen Austausch da. "
                                "Bitte pruefen, ob dort Programmdateien fehlen, und das Verzeichnis danach "
                                "loeschen. Es wurde nichts geaendert, der Dienst wurde nicht angehalten.")
        dienst = dienst_der_installation(ziel)
        if dienst_aktiv(dienst):
            angehalten = True
            print(f"Dienst {dienst} wird angehalten ...")
            dienst_anhalten(dienst)
            print("Dienst angehalten.")
        res = einspielen(ziel, dateien, neu, zip_pfad.name)
        print(f"Eingespielt: {res['von']} -> {res['auf']} ({len(res['bereiche'])} Bereiche).")
        print(f"Sicherung des alten Programms: {res['sicherung']}")
        code = 0
    except RueckwegGescheitert as e:
        nicht_starten = True
        print(f"FEHLER: {e}")
        if angehalten:
            print(f"Der Dienst {dienst} bleibt deshalb angehalten.")
    except OfflineFehler as e:
        print(f"FEHLER: {e}")
    except KeyboardInterrupt:
        print("Abgebrochen.")
    except Exception as e:
        print(f"FEHLER (unerwartet): {type(e).__name__}: {e}")
    finally:
        if angehalten and not nicht_starten:
            if dienst_starten(dienst):
                print(f"Dienst {dienst} gestartet.")
            else:
                print(f"ACHTUNG: Der Dienst {dienst} laeuft nicht. Bitte in der Dienste-Verwaltung "
                      "(services.msc) von Hand starten.")
                if code == 0:
                    code = 3                 # eingespielt, aber der Dienst laeuft nicht
    if code == 0 and not angehalten:
        print("Hinweis: Es lief kein Dienst. Laeuft die Anwendung anders (z. B. run.cmd), bitte jetzt neu starten.")
    return code


if __name__ == "__main__":
    sys.exit(main())
