"""Programmdateien einer Installation gegen einen neuen Stand tauschen —
ganz oder gar nicht.

Gemeinsame Logik des Online-Updates (app/updater.py) und des Updates ohne
Internet (tools/offline_update.py). Bewusst nur Standardbibliothek und kein
Import aus dem Projekt: Das Offline-Update laedt dieses Modul aus dem
Release-ZIP selbst, damit eine Installation nach den Regeln des NEUEN Standes
eingespielt wird — auch wenn ihr eigener Code alt oder beschaedigt ist."""
from __future__ import annotations
import os
import shutil
from pathlib import Path

# Was ausgetauscht wird. Alles andere — vor allem die eigene Konfiguration,
# data/, logs/ und validation/ — bleibt unangetastet.
# Was zum PROGRAMM gehoert und bei einer Aktualisierung mitkommt.
# beispiele/ steht hier, weil es im Repository liegt: Was dort liegt, wird
# auch ausgeliefert. Vorher war es weder Programm noch Bestand, sondern
# unbeantwortet — mit der Folge, dass die Beleg-Probe der Umstellung
# lautlos nie stattfand.
PROGRAMM = ["app", "sql", "tools", "docs", "install", "beispiele",
            "requirements.txt", "requirements-dev.txt",
            "run.cmd", "run.sh", "VERSION", "CHANGELOG.md", "README.md", "PROTOTYP.md",
            "HANDBUCH.md", "INSTALLATION.md"]

# Wird beim Austausch von install/ ausgespart: das Werkzeug laedt der
# Installer selbst nach, und es gehoert nicht ins Repository. Vor allem aber
# LAEUFT es: NSSM ist der Prozess, der diesen Dienst traegt. Windows verweigert
# das Loeschen eines laufenden Programms — frueher scheiterte rmtree(install/)
# genau daran, mitten im Austausch, und liess eine halb ersetzte Installation
# zurueck. Eine Ausnahme wird deshalb weder geloescht noch ersetzt noch
# verschoben, nicht einmal angefasst.
AUSNAHMEN = {"nssm.exe"}

# Einzelne Dateien aus config/, die mitkommen duerfen. Die VORLAGE wird
# erneuert, damit neue Einstellungen bekannt werden — die eigene app.json,
# users.json und der Schluessel werden NIE angefasst. Fehlende Einstellungen
# ergaenzt config.laden() beim naechsten Start aus der Vorlage.
KONFIG_VORLAGEN = ["config/app.example.json"]



# Steht in der Meldung, wenn der Rueckweg selbst scheiterte. Das
# Offline-Update erkennt daran, dass der Dienst NICHT starten darf.
RUECKWEG_TEILWEISE = "der Rueckweg ist nur teilweise"


def sichern(BASE: Path, quelle_ordner: Path, sicherung: Path) -> None:
    """Die Bereiche, die der neue Stand ersetzt, nach ``sicherung`` kopieren.
    Nur Lesen am Programm; wirft OSError, dann ist nichts angefasst."""
    sicherung.mkdir(parents=True, exist_ok=True)
    for name in PROGRAMM + KONFIG_VORLAGEN:
        alt_pfad = BASE / name
        if not (quelle_ordner / name).exists() or not alt_pfad.exists():
            continue
        if alt_pfad.is_dir():
            shutil.copytree(alt_pfad, sicherung / name, dirs_exist_ok=True)
        else:
            (sicherung / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(alt_pfad, sicherung / name)


def ausgenommen(teile: tuple[str, ...]) -> bool:
    """Bleibt dieser Pfad beim Austausch unberuehrt?

    Gross- und Kleinschreibung zaehlt nicht: Unter Windows ist NSSM.EXE
    dieselbe laufende Datei wie nssm.exe. __pycache__ baut Python selbst neu
    auf; eine uebrig gebliebene .pyc ohne Quelldatei daneben laedt es nicht."""
    ausnahmen = {a.lower() for a in AUSNAHMEN}
    return any(t.lower() in ausnahmen or t == "__pycache__" for t in teile)


def dateien(wurzel: Path, name: str) -> list[str]:
    """Alle Dateien eines Programmbereichs, relativ zu wurzel, ohne Ausnahmen."""
    pfad = wurzel / name
    if pfad.is_file() or pfad.is_symlink() and not pfad.is_dir():
        return [] if ausgenommen(Path(name).parts) else [name]
    gefunden: list[str] = []
    for ordner, unterordner, dateien in os.walk(pfad):
        unterordner[:] = [u for u in unterordner if not ausgenommen((u,))]
        for datei in dateien:
            rel = Path(ordner, datei).relative_to(wurzel)
            if not ausgenommen(rel.parts):
                gefunden.append(rel.as_posix())
    return gefunden


def austausch_an_ort(BASE: Path, quelle_ordner: Path) -> tuple[list[str], str]:
    """Programmdateien an Ort und Stelle ersetzen — ganz oder gar nicht.
    Gibt (ersetzte Bereiche, Fehlermeldung) zurueck; leere Meldung heisst gelungen.

    Der Weg unter Windows, wo es keine Freigaben gibt. Vorher lief er Bereich
    fuer Bereich: rmtree, neu kopieren, naechster. Unter Windows scheiterte
    rmtree(install/) an der laufenden nssm.exe — nach app/, docs/ und sql/,
    vor beispiele/ und VERSION. Die Ausnahme ging als 500 an die Oberflaeche,
    der Stand war nicht vermerkt, und der naechste Versuch lief in dieselbe
    Wand. Zurueck blieb Code aus zwei Staenden.

    Jetzt in drei Schritten, von denen nur der mittlere etwas veraendert:
      1. Den neuen Stand VOLLSTAENDIG in ein Bereitstellungsverzeichnis neben
         dem Programm schreiben. Scheitert das, ist nichts angefasst.
      2. Datei fuer Datei: die alte beiseite schieben, die neue hineinschieben,
         jeden Schritt vermerken. Beide Verzeichnisse liegen unter BASE, also
         auf demselben Laufwerk — os.replace() ist dort ein Umbenennen, kein
         Kopieren, und kann nicht halb gelingen.
      3. Scheitert ein Schritt, laeuft der Vermerk rueckwaerts: neue Dateien
         weg, alte zurueck. Erst wenn alles durch ist, wird das Beiseite-
         geschobene geloescht.
    Ausnahmen (nssm.exe) kommen in keiner der Listen vor, werden also weder
    geloescht noch ersetzt noch verschoben."""
    bereit = BASE / ".aktualisierung.neu"
    beiseite = BASE / ".aktualisierung.alt"
    # Liegt hier noch Beiseitegeschobenes, ist ein frueherer Austausch hart
    # abgebrochen (Stromausfall, Prozess getoetet) oder sein Rueckweg
    # gescheitert. Darin koennen die einzigen Exemplare alter Dateien liegen.
    # Das ueberschreibt keine Automatik — das sieht sich ein Mensch an.
    if beiseite.exists():
        return [], (f"Keine Aktualisierung: {beiseite} liegt noch von einem abgebrochenen "
                    "Austausch da. Bitte pruefen, ob dort Programmdateien fehlen, und das "
                    "Verzeichnis danach loeschen. Es wurde NICHTS geaendert.")
    shutil.rmtree(bereit, ignore_errors=True)

    bereiche = [n for n in PROGRAMM + KONFIG_VORLAGEN if (quelle_ordner / n).exists()]
    neue: list[str] = []
    try:
        for name in bereiche:
            for rel in dateien(quelle_ordner, name):
                ziel = bereit / rel
                ziel.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(quelle_ordner / rel, ziel)
                neue.append(rel)
    except OSError as e:
        shutil.rmtree(bereit, ignore_errors=True)
        return [], (f"Keine Aktualisierung: Der neue Stand liess sich nicht bereitstellen ({e}). "
                    "Es wurde NICHTS am Programm geaendert.")

    # Was im alten Stand liegt und im neuen nicht mehr, geht mit weg — sonst
    # bliebe ein entferntes Modul importierbar. Nur fuer Bereiche, die der
    # neue Stand mitbringt; aus config/ ausschliesslich die Vorlage.
    # normcase: Unter Windows ist 'Foo.py' im neuen Stand dieselbe Datei wie
    # 'foo.py' im alten; sie als "entfallen" zu fuehren, schoebe die gerade
    # eingesetzte neue Datei wieder beiseite.
    neu_schluessel = {os.path.normcase(r) for r in neue}
    entfallen = [rel for name in bereiche if name in PROGRAMM
                 for rel in dateien(BASE, name)
                 if os.path.normcase(rel) not in neu_schluessel]

    vermerk: list[tuple[str, Path, Path | None]] = []
    angelegt: list[Path] = []

    def _ordner_fuer(pfad: Path) -> None:
        fehlend = []
        p = pfad.parent
        while not p.exists():
            fehlend.append(p)
            p = p.parent
        for ordner in reversed(fehlend):
            ordner.mkdir()
            angelegt.append(ordner)

    try:
        for rel, einsetzen in [(r, True) for r in neue] + [(r, False) for r in entfallen]:
            ziel = BASE / rel
            if ziel.exists() or ziel.is_symlink():
                weg = beiseite / rel
                weg.parent.mkdir(parents=True, exist_ok=True)
                os.replace(ziel, weg)
                vermerk.append(("beiseite", ziel, weg))
            if einsetzen:
                _ordner_fuer(ziel)
                os.replace(bereit / rel, ziel)
                vermerk.append(("neu", ziel, None))
    except OSError as e:
        rest: list[str] = []
        for art, ziel, weg in reversed(vermerk):
            try:
                if art == "neu":
                    ziel.unlink()
                else:
                    os.replace(weg, ziel)
            except OSError as e2:
                rest.append(f"{ziel} ({e2})")
        for ordner in reversed(angelegt):
            try:
                ordner.rmdir()
            except OSError:
                pass
        shutil.rmtree(bereit, ignore_errors=True)
        if rest:
            # Der Rueckweg selbst ist gescheitert. beiseite/ bleibt dann
            # stehen — dort liegen die alten Dateien, die nicht zurueckkamen.
            return [], (f"Aktualisierung abgebrochen ({e}), und {RUECKWEG_TEILWEISE} "
                        f"gelungen. Nicht zurueckgelegt: {'; '.join(rest)[:600]}. Die alten "
                        f"Dateien liegen unter {beiseite}. Den Dienst NICHT neu starten, bevor "
                        "das von Hand bereinigt ist.")
        shutil.rmtree(beiseite, ignore_errors=True)
        return [], (f"Aktualisierung abgebrochen ({e}). Alles wurde zurueckgerollt, die "
                    "laufende Fassung ist unveraendert.")

    shutil.rmtree(beiseite, ignore_errors=True)
    shutil.rmtree(bereit, ignore_errors=True)
    # Leere Verzeichnisse, die der neue Stand nicht mehr kennt. Nicht leere
    # bleiben — darin liegt dann etwas, das nicht vom Programm stammt.
    for name in bereiche:
        if not (BASE / name).is_dir():
            continue
        for ordner, _, _ in sorted(os.walk(BASE / name), key=lambda x: -len(x[0])):
            if not (quelle_ordner / Path(ordner).relative_to(BASE)).exists():
                try:
                    os.rmdir(ordner)
                except OSError:
                    pass
    return bereiche, ""
