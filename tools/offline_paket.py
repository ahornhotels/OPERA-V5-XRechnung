"""Baut das Paket "Update ohne Internet" aus dem veroeffentlichten Repository.

    python3 tools/offline_paket.py <Repository> <Zielordner> [--version 1.9.0]

<Repository> ist ein git-Klon des Repositorys, aus dem die Haeuser ihre
Online-Updates holen. Jede Ausgabe wird mit ``git archive`` aus ihrem Zweig
genommen - das ZIP enthaelt also genau das, was das Online-Update an
derselben Stelle eingespielt haette, und nichts aus einem Arbeitsordner.

Ergebnis: <Zielordner>/OPERA-XRechnung-Offline-Update-<Version>.zip mit
update.cmd, ANLEITUNG.txt, releases/ (ein ZIP je Ausgabe) und werkzeug/
(tools/offline_update.py und app/austausch.py aus dem Zweig main).
"""
from __future__ import annotations
import argparse
import io
import shutil
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

ZWEIGE = [("main", "Standard"), ("TBH", "TBH"), ("NoNetworkCheck_dangerous", "NoNetworkCheck")]
WERKZEUG = ["tools/offline_update.py", "app/austausch.py"]


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout


def datei_im_zweig(repo: Path, zweig: str, pfad: str) -> bytes:
    return git(repo, "show", f"{zweig}:{pfad}")


def windows_text(text: str, kodierung: str, bom: bool = False) -> bytes:
    roh = text.replace("\r\n", "\n").replace("\n", "\r\n").encode(kodierung)
    return (b"\xef\xbb\xbf" + roh) if bom else roh


def bauen(repo: Path, ziel: Path, version: str = "", lokal: bool = False) -> Path:
    """Ohne ``lokal`` wird vorher geholt und aus origin/<Zweig> gebaut - also
    aus dem Stand, den die Haeuser online bekaemen, nicht aus einem lokalen
    Zweig, der vielleicht noch nicht nachgezogen ist."""
    vorne = "refs/heads/"
    if not lokal:
        try:
            git(repo, "fetch", "--quiet", "--prune", "origin", "+refs/heads/*:refs/remotes/origin/*")
        except subprocess.CalledProcessError as e:
            raise SystemExit(f"git fetch in {repo} gescheitert: {(e.stderr or b'').decode(errors='replace').strip()}")
        vorne = "refs/remotes/origin/"
        for zweig, _ in ZWEIGE:
            fern = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{zweig}"],
                                  capture_output=True).stdout
            if not fern:
                raise SystemExit(f"origin/{zweig} gibt es in {repo} nicht.")
            lokal_ref = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/heads/{zweig}"],
                                       capture_output=True).stdout
            if lokal_ref and lokal_ref != fern:
                raise SystemExit(f"Der lokale Zweig {zweig} weicht von origin/{zweig} ab. "
                                 "Erst veroeffentlichen bzw. nachziehen.")
    for zweig, _ in ZWEIGE:
        if not subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", vorne + zweig],
                              capture_output=True).stdout:
            raise SystemExit(f"{vorne + zweig} gibt es in {repo} nicht.")
    version = version or datei_im_zweig(repo, vorne + "main", "VERSION").decode().strip()
    for zweig, _ in ZWEIGE:
        v = datei_im_zweig(repo, vorne + zweig, "VERSION").decode().strip()
        if v != version:
            raise SystemExit(f"Zweig {zweig} steht auf {v}, nicht auf {version}. Erst nachziehen.")
    name = f"OPERA-XRechnung-Offline-Update-{version}"
    arbeit = ziel / name
    shutil.rmtree(arbeit, ignore_errors=True)
    (arbeit / "releases").mkdir(parents=True)
    zeilen = []
    for zweig, anzeige in ZWEIGE:
        datei = f"OPERA-XRechnung-{version}-{zweig}.zip"
        git(repo, "archive", "--format=zip", f"--prefix=OPERA-XRechnung-{zweig}/",
            "-o", str(arbeit / "releases" / datei), vorne + zweig)
        zeilen.append(f"                      {datei:<52} {anzeige}")
    for rel in WERKZEUG:
        d = arbeit / "werkzeug" / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_bytes(datei_im_zweig(repo, vorne + "main", rel))
    paketname = name + ".zip"
    werte = {"{VERSION}": version, "{DATUM}": date.today().strftime("%d.%m.%Y"),
             "{RELEASES}": "\n".join(zeilen), "{PAKETNAME}": paketname}

    def fuellen(text: str) -> str:
        for k, v in werte.items():
            text = text.replace(k, v)
        return text

    cmd = fuellen(datei_im_zweig(repo, vorne + "main", "install/offline/update.cmd").decode("utf-8"))
    (arbeit / "update.cmd").write_bytes(windows_text(cmd, "cp1252"))
    anleitung = fuellen(datei_im_zweig(repo, vorne + "main", "install/offline/ANLEITUNG.txt").decode("utf-8"))
    (arbeit / "ANLEITUNG.txt").write_bytes(windows_text(anleitung, "utf-8", bom=True))

    ausgabe = ziel / paketname
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(arbeit.rglob("*")):
            if p.is_file():
                z.write(p, f"{name}/{p.relative_to(arbeit).as_posix()}")
    ausgabe.write_bytes(puffer.getvalue())
    return ausgabe


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("repo")
    ap.add_argument("ziel")
    ap.add_argument("--version", default="")
    ap.add_argument("--lokal", action="store_true", help="aus den lokalen Zweigen bauen, ohne fetch")
    a = ap.parse_args()
    ziel = Path(a.ziel)
    ziel.mkdir(parents=True, exist_ok=True)
    print(bauen(Path(a.repo), ziel, a.version, a.lokal))
    return 0


if __name__ == "__main__":
    sys.exit(main())
