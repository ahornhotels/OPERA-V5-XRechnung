# Änderungen

Jede Version steht hier mit dem, was sich für den Betrieb ändert. Die Nummer
folgt dem Schema **Haupt.Neben.Korrektur**:

- **Korrektur** (1.0.**1**): Fehler behoben, nichts Neues einzustellen.
- **Neben** (1.**1**.0): neue Funktionen; eine Aktualisierung genügt, neue
  Einstellungen haben Vorgaben.
- **Haupt** (**2**.0.0): Die Aktualisierung verlangt einen Eingriff am Haus,
  etwa eine geänderte Konfiguration oder neue Rechte am Datenbankbenutzer.
  Was zu tun ist, steht dann hier.

Die Nummer steht in der Datei `VERSION`, in der Fußzeile der Oberfläche und
unter „Konfiguration“. Zu jeder Version gibt es auf GitHub ein Release.

## [Zweig TBH] – 2026-11-27

**Monatlicher Statusbericht per Mail**
- Am eingestellten Tag (1–28, ab einer Stunde) geht eine Mail über den
  **Vormonat** hinaus: wie viele XRechnungen erstellt und wie viele versendet
  wurden (davon automatisch, von Hand), Stornorechnungen, eingelesene und
  noch offene Rechnungen, mit dem Namen des Betriebs.
- Einstellungen unter Konfiguration → „Monatlicher Statusbericht“
  (`bericht.aktiv`, `empfaenger`, `tag`, `stunde`, `betriebsname`). Vorschau
  und „Bericht senden“ (auch als Probe an eine Adresse) auf derselben Seite.
- Läuft unabhängig von der Automatik. Lief der Dienst am Versandtag nicht,
  wird der Bericht bis Monatsende nachgeholt; jeder Monat geht einmal.
  Ohne Blindkopie; die Liste erlaubter Empfänger gilt auch hier.
- Neu im Protokoll: `xml_erzeugt` bei jedem Ablegen einer XRechnung —
  daraus zählt der Bericht „erstellt“.

## [1.12.0] – 2026-12-22

### Neu: Filter „Erstellt von“

- In der Übersicht unter den Status-Reitern: mehrere OPERA-Benutzer
  ankreuzen (etwa die eigene Schicht), „Anwenden“. Liste und Zahlen an den
  Reitern zeigen dann nur deren Rechnungen.
- Die Auswahl wird je angemeldetem Benutzer gespeichert und bleibt, bis sie
  geändert wird; Reiter, Sortierung und Zeitraum behalten sie. „Alle
  Ersteller“ hebt sie auf. Beim Löschen eines Zugangs fällt sie mit weg.
- „ohne Angabe“ wählt Rechnungen, deren Ersteller noch nicht nachgetragen ist.
- Eine Suche geht weiter über alle Rechnungen; der Filter sagt dann, dass er
  gerade nicht gilt.
- Die Arbeitsliste bekommt beim Start die Tabelle `benutzer_ansicht`
  (automatisch, nichts zu tun).

## [1.11.0] – 2026-12-21

### Neu: „Erstellt von“ in der Rechnungsübersicht

- Neue Spalte **Erstellt von**: der OPERA-Benutzer, der die Rechnung erzeugt
  hat (`FOLIO$_TAX.INSERT_USER`), mit vollem Namen aus seinem Namensprofil
  (`APPLICATION$_USER.PERSON_NAME_ID` → `NAME`), sonst sein Login. Sortierbar
  und durchsuchbar. Die Detailseite nennt zusätzlich Gast, Zimmer und den
  Arbeitsplatz (`TERMINAL`).
- „Gedruckt von“ gibt OPERA nicht her: Ein Nachdruck hinterlässt am Beleg
  keinen Benutzer.
- Der Name kommt aus einer eigenen Abfrage (`benutzer_name.sql`). Fehlt dem
  Datenbankbenutzer das Leserecht an `APPLICATION$_USER`, steht nur die
  Benutzernummer da („Benutzer 736“, auch so suchbar); Einlesen und Versand
  laufen unverändert, der Name wird alle sechs Stunden erneut versucht.
  „Datenbank testen“ meldet fehlende Rechte daran nicht als Hindernis, nur in
  der Logdatei; jeden anderen Fehler der Abfrage schon.
- Die Arbeitsliste bekommt beim Start die Spalten `ersteller_id`,
  `erstellt_von` und `anzeige_stand` (automatisch). Bereits eingelesene
  Rechnungen bekommen den Ersteller schrittweise nachgetragen, nur lesend.

## [1.10.1] – 2026-12-21

### Behoben: Steuersatz der Position fehlte, keine Rechnung ging hinaus

- In einem Haus kam an keiner Buchung ein Steuersatz an — weder aus dem Text
  der Buchung (`TAX_ELEMENTS`) noch aus der Generates-Konfiguration. Die
  Position stand dann mit 0 %, die Gegenprobe gegen den OPERA-Kopf hielt
  jede Rechnung an („Steuersatz 0.00 %: Die Positionen ergeben 0.93, der
  Rechnungskopf in OPERA führt 0.00“).
- Ursache: Das Haus führt den Satz an der Buchung als „` 7%Prices`“, mit einem
  Wort hinter dem Prozentzeichen; die Generates-Konfiguration trägt dort keinen
  Prozentsatz. Erkannt wird jetzt genau ein Satz, auch mit diesem Zusatz „Prices“.
  Mehrere Sätze in einem Feld bleiben unerkannt.
- Zusätzlich als Rückfall: Fehlt der Satz trotzdem, ergibt er sich aus Brutto
  und Netto der Buchung — aber nur, wenn er **eindeutig** zu einem
  Umsatzsteuertopf (7 % oder 19 %) des OPERA-Rechnungskopfs passt (Toleranz
  allein die Rundung auf den Cent). Kann die
  Gegenprobe gegen den Kopf nicht laufen (etwa mit Anzahlung), wird eine
  solche Rechnung angehalten statt versendet.
- Ein an der Buchung erkannter Satz, auch 0 %, wird nie überschrieben.

## [1.10.0] – 2026-12-21

### Neu: Gast und Zimmer in der Rechnungsübersicht

- Die Übersicht hat zwei neue Spalten **Gast** und **Zimmer**, beide
  sortierbar (Zimmer numerisch: 207 vor 1412). Auch die Treffer „In OPERA
  gefunden“ zeigen sie.
- Die Suche findet den Gastnamen (auch in der anderen Umlautschreibweise) und
  die Zimmernummer. Das Zimmer wird genau verglichen.
- Gast ist der Gast der Reservierung, nicht der Zahler — dieselbe Quelle wie
  die Gastzeile der XRechnung. Bei Gruppen höchstens der Gast der
  Hauptreservierung; bei Pseudozimmern (PM-Konto) bleibt das Zimmer leer.
- Die Arbeitsliste bekommt beim Start die Spalten `gastname`, `zimmer` und
  `gast_gelesen` (automatisch, nichts zu tun). Bereits eingelesene
  Rechnungen, auch versendete und ältere, bekommen beide Felder von selbst:
  je Einlesen bis zu 200, nur lesend über die Rechnungsnummer. Dabei wird
  nichts neu angelegt; Handeinträge bleiben unberührt.
- An der OPERA-Datenbank ändert sich nichts; es wird nur zusätzlich gelesen.

## [1.9.0] – 2026-12-21

### Neu: Update ohne Internet (Windows)

- Für Server ohne Zugang zu GitHub gibt es ein Paket
  `OPERA-XRechnung-Offline-Update-<Version>.zip` mit allen drei Ausgaben,
  `update.cmd` und `ANLEITUNG.txt`. `update.cmd` als Administrator starten,
  Installationsordner angeben, Ausgabe bestätigen, einspielen. Siehe
  HANDBUCH, Abschnitt „Aktualisierung“.
- Derselbe Austausch wie beim Online-Update, ganz oder gar nicht, mit
  Sicherung unter `data/sicherung-<Datum>`. Er steht jetzt in
  `app/austausch.py`, damit das Offline-Update die Logik des neuen Standes
  aus dem Paket nimmt. Am Online-Update ändert das nichts.
- Geprüft wird vor jeder Änderung: das Paket vollständig, keine Pfade aus dem
  Ordner heraus, keine ältere Version, keine fehlenden oder zu alten
  Python-Pakete. Den Dienst hält das Programm selbst an und startet ihn wieder.
- Bauen: `python3 tools/offline_paket.py <Klon des Repositorys> <Zielordner>`.

## [1.8.0] – 2026-12-18

### Neu: OPERA-Codes für Paid Out und City Tax je Haus einstellbar

- Anlass: In einem Haus mit anderer OPERA-Einrichtung hielt die Vorprüfung
  jede Rechnung mit City Tax an („Folio-Klammer: Positionen 250.58 != Kopf
  248.08“). Die Ausnahme für City Tax und Paid Out erkannte diese Buchungen
  bisher nur an den Buchungsgruppen `MI` bzw. `PAIDOUTS`/`PO`, und die sind
  von Haus zu Haus verschieden eingerichtet.
- Zwei neue Einstellungen unter **Konfiguration → Haus**, jeweils eine Liste
  von OPERA-Transaktionscodes, mit Komma getrennt:
  - `codes_durchlauf` — durchlaufende Posten (Paid Out, Trinkgeld)
  - `codes_wie_steuer` — Buchungen, die OPERA wie eine Steuer führt (City
    Tax, Beherbergungssteuer)
- **Auf der XRechnung ändert sich nichts.** Die Buchungen stehen weiter als
  Positionen mit 0 % darauf. Die Codes wirken nur auf die Gegenprobe gegen
  den Rechnungskopf in OPERA; zugelassen wird eine Abweichung nur, wenn das
  Brutto auf den Cent mit OPERA übereinstimmt.
- Die Listen ergänzen die bisherigen Gruppen. Leer gelassen bleibt alles wie
  in 1.7.1.
- Die Detailseite einer Rechnung zeigt aufklappbar **„OPERA-Codes und
  Rechnungskopf zum Abgleich“**: je Code die Gruppe, die Summe und wie die
  Gegenprobe ihn einordnet, dazu Netto und Brutto des OPERA-Kopfs. Daraus
  lassen sich die Codes ohne Datenbankzugang ablesen.
- Derselbe Code kann nicht in beiden Listen stehen. Für den 0-%-Topf zählen
  nur Positionen mit 0 %. Steht in `app.json` ein ungültiger Code, zeigt die
  Konfigurationsseite das an.
- Codes werden mit Komma oder Semikolon getrennt. Abgelehnt werden Codes
  über 20 Zeichen, mit Leerzeichen (meist ein vergessenes Komma) oder mit
  Steuerzeichen; gespeichert wird in Großbuchstaben, ohne Doppelte. Von Hand
  in `app.json` eingetragene Werte — Text, Zahl, Liste oder `null` — werden
  genauso gelesen; ein leerer Code zählt nie.

## [1.7.1] – 2026-12-17

### BT-10: Die Bestellnummer der Reservierung geht dem Profil vor

- Wie bei der E-Mail gilt jetzt auch bei der Käuferreferenz: Was an der
  Reservierung eingetragen ist, geht dem Profil vor. Steht in der Reservierung
  unter More Fields eine **„Bestellnr.“** (`FOLIO_TEXT1`), geht sie als BT-10
  hinaus — auch wenn am Profil eine feste Käuferreferenz, eine vereinbarte
  Referenz oder eine Leitweg-ID steht. Bisher gewann das Profil, und die
  Bestellnummer stand nirgends in der Rechnung.
- Reihenfolge jetzt: von Hand → Bestellnr. der Reservierung → Leitweg-ID bzw.
  Feld der Firmenkartei → vereinbarte Referenz → CRS No. → Custom Ref. →
  Ersatzwert. Ein Eintrag von Hand auf der Detailseite geht weiter allem vor.
- **Behörden:** Verdrängt die Bestellnummer eine Leitweg-ID, zeigt die
  Detailseite das in Rot, und die Rechnung wird **nicht versendet — weder
  automatisch noch von Hand** —, bis BT-10 auf der Detailseite von Hand
  eingetragen ist (die Leitweg-ID oder bewusst die Bestellnummer). Eine
  Behörde braucht die Leitweg-ID in BT-10 und kann die Rechnung sonst
  abweisen. Angehalten wird bei einer Mitgliedschaft vom Leitweg-Typ immer
  und beim freien Feld der Firmenkartei, wenn Aufbau und Prüfziffer stimmen;
  Werte wie „4711-01“ im Kartei-Feld gelten als gewöhnliche Käuferreferenz.
- Eine Mitgliedschaft vom Leitweg-Typ mit falschem Aufbau oder falscher
  Prüfziffer hält die Rechnung auch dann an, wenn sie selbst als BT-10
  hinausginge — eine Behörde würde sie abweisen.
- Ein Reservierungsfeld nur aus Leerraum (Leerzeichen, Zeilenumbruch, Tab,
  geschütztes Leerzeichen) zählt als leer und verdrängt nichts; dann gelten
  die folgenden Stufen in der gewohnten Reihenfolge.
- Sieht der Wert an der Kartei wie eine vertippte Leitweg-ID aus und steht
  daneben eine Bestellnummer, nennt die Detailseite das — die Rechnung wird
  dafür nicht angehalten, weil auch gewöhnliche Kostenstellen so aussehen.
- Die vereinbarte Referenz aus der E-Rechnungs-Kennzeichnung am Profil steht
  in der Auswahl auf der Detailseite, auch wenn die Bestellnummer vorgeht.
- Die Auswahl auf der Detailseite nennt die Bestellnummer zuerst; der Wert
  aus der Kartei bleibt wählbar.
- Ist das Reservierungsfeld leer, bleibt die Reihenfolge wie in 1.7.0. Neu
  auch dann: Reservierungs- und Mitgliedschaftsfelder nur aus Leerraum zählen
  als leer (eine Mitgliedschaftsnummer „ “ sperrt das Kartei-Feld nicht mehr),
  und die Herkunft einer vereinbarten Referenz heißt auf der Detailseite so.

## [1.7.0] – 2026-12-17

### Neu: Registernummer (BT-30) und rechtliche Angaben (BT-33) des Hauses

- Zwei neue Felder unter **Konfiguration → Haus**, nur von Hand zu füllen.
  Aus OPERA wird dafür nichts gelesen.
- **Registernummer (BT-30)** geht als `cac:PartyLegalEntity/cbc:CompanyID`
  des Verkäufers in die XRechnung. Erlaubt ist nur Registerart und Nummer
  (`HRA`, `HRB`, `GnR`, `GsR`, `PR`, `VR`, wahlweise mit Buchstabenzusatz
  des Gerichts, etwa `HRB 12345 B`). Anderes wird beim Speichern abgelehnt;
  `HRB12345` wird zu `HRB 12345`. EN 16931 und KoSIT schreiben für BT-30
  kein Format vor — die Prüfung verhindert, dass dort versehentlich die
  USt-IdNr. oder ein Satz steht.
- **Rechtliche Angaben (BT-33)** gehen als `cbc:CompanyLegalForm`. Eine
  Zeile, höchstens 500 Zeichen, ohne Zeilenumbruch und Steuerzeichen.
- Hilfetexte auf der Seite, in `docs/15_EINSTELLUNGEN.md` und im Handbuch
  nennen die Pflichtangaben für Geschäftsbriefe je Rechtsform: § 37a HGB
  (e. K.), § 125 und § 177a HGB (OHG, KG, GmbH & Co. KG), § 35a GmbHG
  (GmbH, UG), § 80 AktG (AG).
- Bleiben beide Felder leer, ist die XRechnung unverändert wie in 1.6.
- Hilfetexte nennen auch eG (§ 25a GenG) und Partnerschaft (§ 7 Abs. 5
  PartGG), bei GmbH & Co. KG alle Angaben der Komplementärin, und weisen
  darauf hin, dass die volle Firma in BT-33 gehört, wenn in OPERA kein
  Legal Owner am Resort steht; bei GmbH & Co. KG gehört die Registernummer
  der Komplementärin in BT-33. `GenR` wird als `GnR` angenommen.
- Meldungen „NICHT GESPEICHERT“ kommen auch mit `#`, `&`, `%` oder `+` in
  der Eingabe vollständig an — alle Meldungen der Konfigurationsseite, auch
  „Testmail an buchhaltung+xr@…“ und Fehlertexte von Datenbank und Mailserver.
- Steht in `app.json` von Hand ein ungültiger Wert, hält die Vorprüfung die
  Rechnung mit einer Meldung an, statt sie zu verschicken.

## [1.6.1] – 2026-12-16

Korrekturen an der Anmeldung mit Microsoft 365 (OAuth) und am Mailversand aus
einem Code-Review. Wer bei „Benutzer und Passwort“ bleibt, versendet wie
bisher; an der Einstellung ändert sich nichts. Anders sind dort nur die unten
genannten Fehlerfälle: andere, genauere Meldungen, ein Betreff mit
Zeilenumbruch wird bereinigt statt abgelehnt, eine Mail, bei der erst das
Verabschieden scheitert, gilt als gesendet, und eine Zahlungsanforderung mit
abgelehntem Kunden behält ihre Nummer.

- **Geheimnis mit Leerzeichen am Rand:** Beim Kopieren aus dem Entra-Portal
  rutschen leicht ein Leerzeichen oder ein Zeilenumbruch mit. Bisher lehnte
  Microsoft das Geheimnis dann als falsch ab. Jetzt werden sie beim Speichern
  und beim Abruf entfernt. Ein Feld nur aus Leerzeichen gilt als leer und
  überschreibt das gespeicherte Geheimnis nicht mehr.
- **Abgebrochene oder unlesbare Antwort von Microsoft:** Sie wird jetzt als
  Versandfehler gemeldet. Bisher konnte die Rechnung mit dem Vermerk „Versand
  begonnen, bitte prüfen“ stehen bleiben, obwohl nichts hinausgegangen war.
- **Verschlüsselung:** Für OAuth gilt nur noch `starttls`. Microsoft 365
  bietet kein SSL auf Port 465. Ein von Hand mit Leerzeichen eingetragenes
  „ starttls “ wird bei OAuth als starttls genommen. Das Token geht nie
  unverschlüsselt hinaus. Steht OAuth an, ist aber so nicht nutzbar (etwa mit
  ssl), sagt das die Konfigurationsseite.
- **Token nur an Microsoft 365:** Steht bei OAuth als SMTP-Server nicht
  Microsoft 365 (etwa noch der alte Mailserver), wird nicht gespeichert und
  nicht gesendet. Bisher ging das Token an diesen Server, der es eine Stunde
  lang bei Microsoft hätte benutzen können.
- **Abgelehnte Anmeldung:** Antwortet Microsoft 365 mit 504, weist die Meldung
  auf das abgeschaltete SMTP AUTH (Organisation oder Postfach) hin. Eine
  Antwort 503 gilt nicht mehr als angemeldet.
- **Abgebrochene Anmeldung:** Trennt der Server die Verbindung während der
  Anmeldung mit dem Token, oder ist das Token unbrauchbar, wird es verworfen
  und der Versand als fehlgeschlagen gemeldet.
- **Versandfehler statt „bitte prüfen“:** Ein Port, der keine Zahl ist, eine
  PDF, die sich nicht lesen lässt, und ein Rechnername mit Umlaut melden jetzt
  einen Versandfehler; ein Betreff mit Zeilenumbruch wird bereinigt. Bisher
  blieb die Rechnung auf „Versand begonnen, bitte prüfen“ stehen, obwohl
  nichts hinausgegangen war.
- **Mailpasswort mit Umlauten oder §:** SMTP überträgt nur ASCII. Die Meldung
  sagt das jetzt. Bisher kam je nach Server „SMTP-Fehler: (535/501 …)“ oder
  (nur bei Servern mit AUTH PLAIN) gar kein Versandfehler. Ebenso bekommt eine
  unlesbare Herausforderung des Servers bei der Anmeldung eine eigene Meldung.
- **Zahlungsanforderung, Kunde abgelehnt, Blindkopie angekommen:** Nummer und
  PDF bleiben, die Anforderung steht als abgelegt. Bisher wurde die Nummer
  wieder frei, obwohl die Blindkopie im Haus sie schon trug. Die Meldung nennt
  die Nummer und sagt, die PDF aus der Ablage an die richtige Adresse
  weiterzuleiten.
- **Meldungen:** Fehlt der SMTP-Server, sagt die Meldung das. Lassen sich die
  Zertifikate des Rechners nicht laden, fehlt der Absender ganz (null) oder
  läuft bei OAuth die Zeit mitten in der Anmeldung ab, kommt eine eigene
  Meldung als Versandfehler. Läuft beim Passwort die Zeit ab, bleibt es bei
  „SMTP-Fehler: …“ wie bisher. Ein TLS-Fehler, der nicht am Zertifikat liegt,
  wird nicht mehr als „Zertifikat nicht vertrauenswürdig“ gemeldet.
- **Konfigurationsseite:** Eine von Hand eingetragene unbekannte Anmeldung
  bleibt beim Speichern stehen und wird rot gemeldet. Ebenso alles, womit
  nichts versendet wird: Benutzer mit einer Verschlüsselung außer starttls oder
  ssl, fehlender Server oder Port, Port keine Zahl, Verschlüsselung kein Text,
  ein Absender oder Absendername, mit dem kein Mailkopf entsteht. Die Seite
  prüft dafür genau wie der Versand. Als Warnung erscheinen ein leerer
  Absender und ein von Hand eingetragener unbekannter Wert für die
  Verschlüsselung ohne Benutzer — dann gehen die Rechnungen ohne Absender bzw.
  unverschlüsselt hinaus, wie schon bisher. Ein von Hand eingetragener
  Nicht-Text als Verschlüsselung (true, 1) wird beim Versand abgelehnt; bisher
  brach der Versand daran ohne Versandfehler ab.
- **Steuerzeichen in Absender, Absendername, Empfänger und Blindkopie:**
  Ein ASCII-Steuerzeichen (etwa ein Zeilenumbruch, auch am Ende), das roh im
  geschriebenen Mailkopf oder im SMTP-Befehl stünde, wird nicht mehr
  versendet; Absender und Absendername meldet die Konfigurationsseite rot.
  Bisher ging die Mail mit kaputtem Kopf hinaus oder scheiterte erst nach der
  Anmeldung. Was in 1.6.0 sauber kodiert hinausging (etwa ein Name mit Umlaut),
  geht weiter; ein Absendername mit einem ASCII-Steuerzeichen wird aber immer
  abgelehnt. Geht die Mail an eine Adresse mit Umlauten (SMTPUTF8), prüft der
  Versand zusätzlich Unicode-Steuerzeichen im Namen. Die Konfigurationsseite
  meldet das rot, wenn die allgemeine Blindkopie Umlaute hat (dann betrifft es
  jede Mail), sonst als Warnung. Andere Steuerzeichen im Betreff werden wie
  Zeilenumbrüche behandelt (zu einem Leerzeichen zusammengefasst). Vor dem
  Versand wird zuletzt die ganze Mail so geschrieben, wie sie hinausginge, und
  jede Kopfzeile der Mail und ihrer Teile geprüft — der Wert nach dem
  Dekodieren und die geschriebene Zeile. Ergäbe ein kodiertes Textstück aus
  einem OPERA-Feld (=?utf-8?q?…?=) einen Zeilenumbruch oder ein Steuerzeichen,
  und damit womöglich eine eingeschleuste Kopfzeile, wird nicht versendet. Eine
  Absender-, Empfänger- oder Blindkopie-Adresse mit einem kodierten Textstück
  wird von vornherein abgelehnt — das ist nie eine echte Mailadresse. Andere
  unsichtbare Zeichen in Empfänger oder Blindkopie (etwa ein Leerzeichen ohne
  Breite, U+200B) prüft weiterhin erst der Mailserver. Eine Absenderadresse mit
  Zeichen außer ASCII scheiterte schon bisher; die Meldung sagt jetzt, warum.
  Leerraum am Rand der Absenderadresse (auch ein Zeilenumbruch oder ein
  geschütztes Leerzeichen am Ende) wird entfernt; Kopf und MAIL FROM tragen
  dann die saubere Adresse. Ein Absender ohne Domain (`rechnung` hinter einem
  Relay) geht wie bisher. Einer nur aus Leerraum (Leerzeichen, Tabulator,
  Zeilenumbruch) gilt als leer: Die Mail geht mit leerem Absender
  (`MAIL FROM:<>`), und die Konfigurationsseite warnt. Bisher ging dabei je
  nach Zeichen ein ungültiger Absender an den Server. Abgelehnt werden einer
  ohne Mailadresse (`<>`, `(x)`) und einer mit mehreren Adressen.
- **Adressen, bei denen Kopf, Umschlag und Eintrag auseinanderlaufen:** Eine
  Mail geht nur, wenn sie im SMTP-Umschlag (MAIL FROM/RCPT TO) an genau die
  eingetragene Adresse geht und beim Empfänger und Absender im geschriebenen
  Kopf dieselbe Adresse steht wie im Umschlag. Abgelehnt werden damit etwa
  eine halb geschlossene eckige Klammer beim Empfänger (`a@[b.de`; bisher
  brach Python bis 3.13 ab, ab 3.14 stand im Kopf eine andere Adresse) und die
  Gruppenschreibweise `fremd:kunde@firma.de`, die an `kunde@firma.de` gegangen
  wäre, an der Liste erlaubter Empfänger vorbei. Bei der Blindkopie zählt nur
  der Umschlag (der Bcc-Kopf geht nicht mit hinaus). Die Prüfung der Adressen
  selbst ist wie in 1.6.0; `archiv@[10.0.0.5]` geht wie bisher. Ein
  OPERA-Mailfeld, das so nicht versendet würde, geht in die Sichtprüfung.
  Fehlerhafte Blindkopien meldet auch die Konfigurationsseite (die
  City-Ledger-Kopie als Warnung).
- **Zugestellt, aber als Fehler gemeldet:** Hat der Mailserver die Mail
  angenommen und antwortet erst beim Verabschieden falsch, gilt sie jetzt als
  gesendet. Bisher hieß es „Versand fehlgeschlagen“, und ein erneuter Versuch
  (bei einem Storno besonders misslich) schickte sie ein zweites Mal.
- **Token-Laufzeit:** Eine unsinnige Laufzeit in der Antwort (unendlich,
  negativ) verwirft das Token nicht mehr.
- **Anzeige:** Eine von Hand mit Leerzeichen oder Großbuchstaben eingetragene
  Anmeldung oder Verschlüsselung wird auf der Konfigurationsseite richtig
  angezeigt, ein unbekannter Wert bleibt beim Speichern stehen. Bisher schrieb
  das nächste Speichern stillschweigend „passwort“ bzw. „starttls“ zurück.
- **Handbuch:** Beim Rückweg auf „Benutzer und Passwort“ bleibt nur das
  Passwort gespeichert. War der alte Anmeldename ein anderer als die
  Postfachadresse, muss er wieder eingetragen werden.

## [1.6.0] – 2026-12-15

**Microsoft 365: Anmeldung am Mailserver mit OAuth statt Passwort**
- Microsoft schaltet für Exchange Online die Anmeldung mit Passwort ab
  (standardmäßig ab Ende Dezember 2026). Unter Konfiguration → Mailversand
  gibt es jetzt die Auswahl „Anmeldung am Mailserver“: „Benutzer und Passwort“
  oder „Microsoft 365 (OAuth)“, dazu Mandant, Anwendungs-ID und Geheimnis.
- **Bestehende Installationen ändern sich nicht.** Vorgabe ist „Benutzer und
  Passwort“; ohne Umstellung läuft der Versand genau wie bisher.
- Versendet wird weiter per SMTP (`smtp.office365.com`, Port 587, starttls):
  Blindkopien, erlaubte Empfänger und die Meldung abgelehnter Adressen bleiben
  unverändert. Kein neues Paket nötig.
- Die Umstellung wird nur gespeichert, wenn die OAuth-Angaben vollständig sind.
  Fehlermeldungen nennen die Ursache (Geheimnis falsch oder abgelaufen,
  Zustimmung fehlt, Postfachberechtigung fehlt, Netz).
- Einrichtung in Entra ID und Exchange Schritt für Schritt im Handbuch,
  Abschnitt „Microsoft 365: Anmeldung mit OAuth“.

**Konfiguration: letzte Schalter brechen um**
- Die eingerückten Schalter „diese erst nach Sichtprüfung versenden“,
  „Testlauf“ und „Pflicht“ waren in 1.5.9 noch nicht umgestellt; das
  Fragezeichen stand vor dem Kästchen und der Text zweispaltig.

## [1.5.9] – 2026-12-15

**ORA-00903 bei eingetragenen Anzahlungscodes behoben**
- Waren unter Konfiguration → Anzahlungen einrichten Codes gespeichert
  (`auswahl.anzahlungscodes`), scheiterten Einlesen und Vorprüfung mit
  ORA-00903: Der dafür eingehängte Abfrageteil trug noch den Platzhalter
  `@SCHEMA@` statt des Schemanamens. Jetzt steht dort das eingestellte Schema.
- Der Datenbanktest unter Konfiguration meldete genau diese beiden Abfragen
  (`invoice_list.sql`, `invoice_guard.sql`); nach dem Update ist er wieder grün.
  Nichts einzustellen — die gespeicherten Codes bleiben und wirken jetzt.

**Konfiguration: Schalter ragten über die Seite hinaus**
- Die Beschriftungen der Ankreuzfelder (etwa „Alternate Name“ und „Handelsnamen
  des Käufers (BT-45)“) brachen nicht um, die Karte „Leitweg-ID und
  Käuferreferenz“ wurde breiter als die Seite. Sie brechen jetzt um.

## [1.5.8] – 2026-12-15

**Detailseite: Kartenmarke statt „Karte“**
- „Bezahlt über“ zeigt die Zahlungen mit ihrem Namen, etwa „Visa (100.00),
  Bar (20.00)“ — wie im Zahlungstext (BT-20): Bezeichnung des Codes ohne
  Kassen-Vorsatz („SumUp - “, „Manual - “, „PAYLINK - “) oder der eigene Name
  unter Konfiguration → Zahlungsarten. Bisher stand dort nur „Karte“ aus der
  OPERA-Kopfsumme, obwohl jede Marke einen eigenen Code hat.
- City Ledger hat weiter Vorrang; sind die Zahlungen nicht lesbar, bleibt
  die bisherige Anzeige.

**Firmenname mit zweiter und dritter Zeile auch außerhalb der XRechnung**
- `NAME2` und `NAME3` des Firmenprofils, seit 1.5.0 im Käufernamen der
  XRechnung, stehen jetzt auch auf der Detailseite (Profil des Empfängers,
  Firma und Reisebüro der Buchung) und in der Zahlungsanforderung (Dokument,
  Mail, Liste). Bei Personen ändert sich nichts. Arbeitsliste und Suche
  bleiben bei der ersten Zeile.
- Nichts einzustellen.

## [1.5.7] – 2026-12-14

**KoSIT: Warnungen sperren keine Rechnung mehr**
- Ob eine Rechnung die Prüfung besteht, entscheidet jetzt die
  Annahmeempfehlung im KoSIT-Bericht (annehmen/ablehnen), nicht mehr das
  Merkmal `valid`. Der Validator 1.6.3 mit dem Regelwerk vom 31.08.2026 setzt
  `valid="false"` schon bei einer bloßen Warnung, empfiehlt aber „annehmen“.
  Solche Rechnungen wurden bisher gesperrt, mit der Meldung „lehnt ab, nennt
  aber keinen Grund“. Warnungen werden weiter angezeigt.
- Enthält ein Bericht keine Empfehlung, gilt wie bisher `valid`; fehlt auch
  das, bleibt die Rechnung gesperrt.
- Nichts einzustellen.

**Neu: Handelsname des Käufers (BT-45) abschaltbar**
- Unter „Konfiguration“ beim Käufernamen: „Handelsnamen des Käufers (BT-45,
  `PartyName`) in die XRechnung schreiben“ (`property.kaeufer_handelsname`).
  BT-45 ist optional, der Name steht ohnehin im Pflichtfeld BT-44
  (`RegistrationName`). Ausgeschaltet steht der Name nur noch einmal in der
  Rechnung. Vorgabe: an, wie bisher.

## [1.5.6] – 2026-12-07

**Zahlungsarten: unabhängig von den Codenummern des Hauses**
- Ohne eigene Auswahl auf der Seite „Zahlungsarten“ zählen jetzt auch dann
  keine Nicht-Zahlungen, wenn ein Haus andere Codenummern hat. Erkannt wird
  das an OPERA selbst:
  - Codes aus den OPERA-Parametern `AR_SETTLE_CODE` (City Ledger),
    `DEPOSIT_LED_TRX_CODE` und `DEPOSIT_LED_TAX_TRX_CODE` (Übertrag der
    Anzahlung) sowie `PAYMENT CORRECTION CODE`;
  - Buchungen mit City-Ledger-Nummer (`AR_NUMBER`, `AR_LED_DEBIT`) oder
    Übertragskennung (`TRX_NO_HEADER`).
  Die bisherige Nummernliste (`keine_zahlung_codes`) gilt zusätzlich weiter.
  Die Spaltenprüfung gilt auch mit eigener Auswahl. Kennt eine OPERA die
  Parametertabelle oder eine Spalte nicht, geht es ohne sie weiter; bei
  anderen Fehlern (Netz) gibt es keinen Zahlungstext, wie bisher.
- Die Seite „Zahlungsarten“ zeigt zu jedem Code den OPERA-Parameter, falls
  OPERA ihn als Nicht-Zahlung führt, und kreuzt ihn nicht vor.

**Neue Zahlungscodes halten die Automatik an**
- Beim Speichern der Seite merkt sich die Anwendung alle dort gezeigten
  Codes. Steht auf einer Rechnung später ein anderer, versendet die Automatik
  sie nicht, sondern legt sie in die Prüfung, mit Hinweis auf der
  Detailseite. Nach dem Einordnen die Rechnung freigeben; von Hand senden
  geht immer. Im Testlauf ändert sich am Status nichts.
- Ebenso, wenn die Zahlungsbuchungen mehr ergeben als den Rechnungsbetrag.

**Hinweis, solange nicht eingerichtet**
- Übersicht und Konfiguration zeigen einen Hinweis, bis die Zahlungsarten
  einmal gespeichert sind. Wer 1.5.5 schon eingerichtet hatte, speichert
  bitte einmal neu, damit die Erkennung neuer Codes greift.

## [1.5.5] – 2026-12-04

**Zahlungstext (BT-20) bei beglichenen Rechnungen**
- Ist eine Rechnung vollständig bezahlt (Zahlbetrag BT-115 = 0), steht in
  den Zahlungsbedingungen, wie:
  - „Rechnung bereits beglichen am 03.12.2026 mit 1.100,00 EUR Visa sowie
    am 04.12.2026 mit 50,50 EUR Bar“
  - „Rechnung per Vorauszahlung beglichen # 1400005 sowie # 1400009“
  - beides zusammen, wenn die Anzahlung nicht reichte und der Rest bezahlt
    wurde.
- Die Zahlart ist die Bezeichnung des Zahlungscodes in OPERA, ohne Vorsatz
  der Kasse („SumUp - Visa“ wird „Visa“, „Cash“ wird „Bar“), nie der
  Buchungstext. Gleiche Zahlart am selben Tag wird zusammengefasst.
- City Ledger, Übertrag der Anzahlung und interne Korrekturen zählen nicht
  als Zahlung.
- Kein Text bei offenem Betrag, Gutschrift, Erstattung, oder wenn die
  gefundenen Zahlungen nicht zum bereits gezahlten Betrag (BT-113) passen.
  Lieber kein Text als ein falscher.
- Die Detailseite zeigt den Text unter den Summen.
- Neue Seite **Konfiguration → Zahlungsarten einrichten**: liest die
  Zahlungscodes des Hauses aus OPERA (letzte 90 Tage, auch außerhalb der
  Gruppe PAY), pro Code ankreuzen, ob er als Zahlung zählt — etwa
  Loyalty-Punkte (9280) —, und ein eigener Name für den Zahlungstext.
  Ohne Auswahl gilt die Vorgabe: Gruppe PAY ohne City Ledger, Übertrag der
  Anzahlung und Korrekturen (`auswahl.keine_zahlung_codes`).
- Die Liste zeigt auch Codes von Anzahlungsbelegen und alle übrigen
  Zahlungscodes aus dem Stamm (0 Buchungen), damit beim Speichern kein
  selten benutzter Code herausfällt. Gespeichert wird nur nach dem Auslesen.

**Bereits gezahlt (BT-113) aus den Zahlungsbuchungen**
- BT-113 ist jetzt die Summe der einzelnen Zahlungsbuchungen (plus
  Anzahlungen), nicht mehr Bar + Karte aus dem Rechnungskopf. Dort fehlen
  Überweisung, PayPal, Paylink und teils Girocard: In 3 Monaten forderten
  45 von 3.594 Firmenrechnungen einen bereits bezahlten Betrag erneut.
- Weichen Buchungen und Kopf voneinander ab, zeigt die Detailseite beide
  Werte. Gutschriften und nicht lesbare Zahlungen: wie bisher.
- Sicherung: Sind Zahlungen plus City Ledger mehr als der Rechnungsbetrag
  (etwa weil ein Code als Zahlung zählt, der keine ist), gilt wieder Bar +
  Karte, es gibt keinen Zahlungstext, und die Detailseite sagt warum.

**Leistungszeitraum (BT-73/74) aus den Buchungstagen**
- Der Leistungszeitraum im Kopf ist jetzt der erste bis letzte Buchungstag
  der Leistungen auf der Rechnung, nicht mehr Anreise bis Abreise.
  Auslagen zählen mit, Zahlungen nicht.
- Storno- und Rabattbuchungen (negativ) dehnen den Zeitraum nicht, außer
  bei einer reinen Gutschrift. Ohne Buchungstage bleibt der Aufenthalt.
- Der Zeitraum umfasst weiterhin jeden Positionszeitraum (PEPPOL R110/R111).

## [1.5.4] – 2026-12-04

**Feld der Firmenkartei: Leitweg-ID oder gewöhnliche Käuferreferenz**
- Das Feld `udf_leitweg` an der Firmenkartei wurde bisher nur übernommen,
  wenn es wie eine Leitweg-ID aufgebaut war; alles andere sperrte die
  Rechnung. Jetzt geht der Inhalt ungeprüft als Käuferreferenz (BT-10)
  hinaus — eine Leitweg-ID ebenso wie eine Kostenstelle oder Bestellnummer.
- Die Detailseite zeigt weiter, woher BT-10 stammt: „Leitweg-ID“, wenn der
  Wert so aufgebaut ist, sonst „Feld … der Firmenkartei (Käuferreferenz)“.
- Werte über 80 Zeichen werden wie bei den anderen Quellen gekürzt und
  vermerkt.
- **Achtung, Rangfolge:** Bisher griff das Feld nur mit einer gültigen
  Leitweg-ID; jetzt schlägt JEDER Eintrag dort die Referenzen der
  Reservierung (Buyer Reference, „XRechnung“, CRS No.). Braucht eine Firma
  je Buchung eine eigene Bestellnummer, bleibt das Feld an ihrer Kartei leer.
  Nur ein Eintrag von Hand auf der Detailseite geht vor.
- Sieht der Eintrag wie eine Leitweg-ID aus, passt aber nicht zu ihrem
  Aufbau (vermutlich vertippt), zeigt die Detailseite einen Hinweis.
- Nichts einzustellen.

**USt-IdNr. des Käufers (BT-48)**
- Ist am Profil des Zahlers das Feld `NAME_E.TAX1_NO` gefüllt, steht der Wert als
  USt-IdNr. des Käufers in der XRechnung.
- Übernommen wird er nur, wenn er mit einer echten Länderkennung beginnt
  (z. B. `DE123456789`); Leerzeichen, Punkte und Bindestriche fallen weg.
  Eine Steuernummer ohne Länderkennung würde die ganze Rechnung ungültig
  machen (BR-CO-9). Sie bleibt draußen, und die Detailseite sagt warum.
- Gelesen wird aus der Tabelle `NAME_E` mit einer eigenen Abfrage. Fehlt
  dem Datenbankbenutzer das Leserecht darauf, bleibt nur BT-48 leer.

**Rechnungen unter dem Mindestbetrag**
- Ist `mindestbetrag_brutto` gesetzt, fielen kleinere Rechnungen beim
  Einlesen bisher stillschweigend heraus. Jetzt stehen sie in der Liste,
  gekennzeichnet „unter Mindestbetrag“, in der Sichtprüfung. Die Automatik
  versendet sie nicht; von Hand freigeben und versenden geht.
- Beim ersten Einlesen nach der Aktualisierung erscheinen auch ältere
  Kleinbeträge aus dem Einlesezeitraum.
- Eigener Reiter **„Unter Mindestbetrag“** in der Übersicht, mit Anzahl. Er
  erscheint, sobald ein Mindestbetrag eingestellt ist. Dort stehen Rechnungen,
  deren EINZIGER Prüfgrund der Mindestbetrag ist; gibt es weitere Gründe,
  bleiben sie im Reiter „Prüfung“ (mit Kennzeichen).

**Alternate Name (Umlaute) aus OPERA**
- OPERA führt Namen oft ohne Umlaute („Mueller“). Die richtige Schreibweise
  steht dann im Alternate Name des Profils (`NAME_E.XCOMPANY_NAME`,
  `XLAST_NAME`, `XFIRST_NAME`). Ist er gefüllt, gilt er jetzt überall, wo
  die Anwendung Namen liest: Käufername (BT-44/BT-45), Gastname (BT-70 und
  Gastzeile), Arbeitsliste, Suche, Detailseite, Zahlungsanforderung.
- Für den Käufernamen und die Liste nur, wenn der Name auf dem Beleg der
  Name DIESES Profils ist. Steht dort eine andere Firma, bleibt sie.
- Die Suche in der Arbeitsliste findet beide Schreibweisen („Mueller“ und
  „Müller“).
- Schalter unter Konfiguration → Leitweg-ID und Käuferreferenz:
  „Alternate Name aus OPERA verwenden“ (`property.alternativname`, Vorgabe an).
  Ausschalten, wenn ein Haus das Feld für eine andere Schrift nutzt.

## [1.5.3] – 2026-12-01

**„Erlaubte Empfänger“ ohne Beispieladresse**
- Die Vorlage trug `@beispiel.de` als echten Wert. In einer neuen
  Installation ging damit keine Rechnung an einen Kunden, und das Feld sah aus
  wie eine bewusste Einstellung. Die Vorgabe ist jetzt leer; das Beispiel
  steht nur noch als grauer Hinweis im Feld.
- Bestehende Installationen behalten ihren Wert — eine Aktualisierung ändert
  keine Einstellung. Steht dort noch genau `@beispiel.de`, sagt die
  Konfigurationsseite das jetzt an. Eigene Domain eintragen oder das Feld
  leeren; leer heißt: keine Beschränkung (der Testlauf bleibt davon unberührt).

## [1.5.2] – 2026-11-27

**Übersicht nach Rechnungsdatum von/bis filtern**
- Neben „Rechnungen der letzten … Tage“ gibt es zwei Datumsfelder „von“ und
  „bis“. Beide Grenzen zählen mit; eine allein genügt. Vertauschte Grenzen
  werden gedreht. Von Hand getippt geht auch TT.MM.JJJJ.
- Ein Zeitraum geht vor „letzte N Tage“. Er bleibt beim Wechsel des Reiters,
  beim Sortieren und auf dem Rückweg von der Detailseite erhalten — beim
  Sortieren ging bisher auch das Tage-Fenster verloren.
- Gefiltert wird nur die Anzeige der Arbeitsliste. Einlesen und Suche bleiben,
  wie sie sind: Die Suche geht weiter über alles, eine Nummer auch in OPERA.

## [1.5.1] – 2026-11-27

**Logo der Zahlungsanforderung ließ sich unter Rocky Linux nicht hochladen**
- Das Hochladen endete mit „Internal Server Error“. Der Ordner `branding/`,
  in den das Logo gehört, fehlte in der Schreibfreigabe der systemd-Unit
  (`ReadWritePaths`). Der Dienst durfte dort nicht schreiben, gleich welche
  Dateirechte gesetzt waren.
- Die Unit-Vorlage nennt `branding/` jetzt mit. Installation, Dienst-
  Einrichtung und Umstellung auf Freigaben legen den Ordner an und geben ihn
  dem Dienstkonto.
- Scheitert das Ablegen trotzdem, erscheint eine Meldung mit der Ursache statt
  eines nackten Serverfehlers. Der Dienst startet auch, wenn der Ordner nicht
  angelegt werden kann.
- **Einmal von Hand auf bestehenden Linux-Installationen:** Die Unit gehört
  root, eine Aktualisierung ändert sie nicht. Nach dem Einspielen:
  `sudo /opt/xrechnung/programm/aktuell/install/dienst_einrichten.sh BENUTZER PORT`
  (Dienstkonto und Port wie bisher, Vorgabe `xrechnung` und `8022`).
  Repository und Zweig bleiben dabei, wie sie in der Unit stehen. Windows ist
  nicht betroffen.

## [1.5.0] – 2026-11-27

**Empfängername vollständig: zweite und dritte Namenszeile am Profil**
- Die zweite und dritte Namenszeile des Firmenprofils (`NAME2`, `NAME3`)
  kommen jetzt in den Empfängernamen der XRechnung (BT-44) und in die
  Firmierung (BT-45). Bisher fehlten sie: Ein auf zwei Zeilen umgebrochener
  Firmenname oder eine eigens gepflegte Rechtsform („GmbH & Co. KG“) war in
  der XRechnung abgeschnitten.
- Übernommen wird, was am Profil steht, ohne Filter. Steht dort eine
  Abteilung, eine USt-Nummer oder ein Ansprechpartner, erscheint das ebenfalls
  im Namen — das gehört am Profil in OPERA korrigiert.
- Nicht angehängt wird, was schon im Namen steht, und nichts, wenn auf dem
  Beleg eine andere Firma steht als die des Profils.
- Eine gepflegte Firmierung (`LEGAL_COMPANY`) bleibt unverändert.
- Es ist nichts einzustellen.

## [1.4.2] – 2026-11-20

**Windows-Installer fragt nach Name und Port**
- Für ein weiteres Haus auf demselben Rechner sind keine Schalter mehr nötig.
  Beim ersten Lauf in einem Ordner fragt der Installer nach dem Port und,
  wenn es schon eine andere Installation gibt, nach einem Namen. Er zeigt die
  vorhandenen Installationen und schlägt freie Werte vor; Enter genügt.
- Belegt eine angehaltene Installation einen Port, gilt er jetzt auch als
  belegt. Bisher zählte nur ein Port, an dem gerade ein Programm lauscht.
- `-Instanz`, `-Port` und `-OhneRueckfrage` wirken wie bisher, dann fragt
  der Installer nicht.

## [1.4.1] – 2026-11-18

**Korrektur: Hinweis „vor der Umstellung“ in älterer OPERA**
- In einer OPERA ohne Belegart (`DOCUMENT_TYPE`) stand an jedem Altbeleg
  „Voraus-, Zwischen- oder Anzahlungsrechnung von vor der Umstellung“, auch an
  gewöhnlichen Endrechnungen. Dort heißt der Hinweis jetzt „Beleg von vor dem
  ersten Einlesen — die Belegart ist in dieser OPERA-Version nicht erkennbar“;
  Anzahlungsbelege (Status DEPOSIT) heißen „Anzahlungsrechnung von vor dem
  ersten Einlesen“.
- Schon gesetzte Hinweise stellt das nächste Einlesen auf den passenden Text
  um. Andere Gründe am selben Beleg bleiben stehen.
- Mit bekannter Belegart ändert sich nichts.

## [1.4.0] – 2026-11-16

**Fehler DPY-3015: Oracle-Client mit einem Klick**
- Neuer Knopf „Oracle-Client einrichten“ in der Konfiguration unter
  „Verbindung prüfen“. „Datenbank testen“ weist bei `DPY-3015` darauf hin.
- Der Knopf sucht einen Oracle-Client mit 64 Bit auf dem Rechner. Ein
  32-Bit-Client, wie er für OPERA oft installiert ist, wird erkannt und
  übergangen. Findet sich keiner, lädt die Anwendung unter Windows den Oracle
  Instant Client (Basic Light) von oracle.com nach `oracle\` im
  Installationsordner. Fehlt die Visual-C++-Laufzeit, installiert sie diese von
  Microsoft. Die Signaturen von Oracle und Microsoft werden vorher geprüft.
- Eingetragen wird erst nach einer gelungenen Probeanmeldung, in einem
  eigenen Prozess. Danach startet der Dienst neu. Scheitert die Probe, bleibt
  die Konfiguration unverändert und die Meldung nennt den Grund je Client.
- Unter Linux wird nichts geladen; die Meldung nennt die dnf-Befehle.
- Der Ordner `oracle\` übersteht Aktualisierungen.

## [1.3.1] – 2026-11-16

**Windows-Installer: Python sicherer gewählt**
- Ein vorhandenes Python wird nur noch genommen, wenn es für alle Benutzer
  installiert ist und das venv-Modul mitbringt. Gesehen auf einem frischen
  Windows 11: `C:\Python314` ohne venv-Modul, die Einrichtung brach mit „Die
  Umgebung liess sich nicht anlegen“ ab. Ein Python nur im Benutzerprofil
  (Install Manager, Microsoft Store) taugt nicht für den Dienst, der als SYSTEM
  läuft. In beiden Fällen installiert der Installer Python 3.12 für alle
  Benutzer; das vorhandene Python bleibt unangetastet.
- Gefundenes Python wird mit festem Pfad verwendet, nicht über `py`.
- Scheitert das Anlegen der Umgebung trotzdem, zeigt der Installer jetzt die
  Ausgabe von Python mit dem Grund. Ein halber `.venv`-Ordner aus einem
  abgebrochenen Versuch wird vorher entfernt.

## [1.3.0] – 2026-11-12

**Dritte Rolle „bearbeiten“ und Rollenwechsel**
- Neue Rolle **bearbeiten**: einlesen, Durchlauf starten, Rechnungen
  aufnehmen, Empfänger und Käuferreferenz wählen, freigeben, versenden,
  zurücklegen, Stornorechnung und Zahlungsanforderung senden. Keine
  Konfiguration, kein Schalten der Automatik, keine Zugänge, keine
  Aktualisierung.
- **Rolle ändern** unter „Benutzer“: Ein Verwalter wählt die Rolle eines
  anderen Zugangs in dessen Zeile. Das wirkt sofort, auch auf eine offene
  Anmeldung, und das Passwort bleibt. Der letzte Verwalter lässt sich nicht
  herabstufen, die eigene Rolle ändert ein anderer Verwalter.
- Bestehende Zugänge behalten ihre Rolle; es ist nichts einzustellen.

**Datum in der Mail deutsch**
- Betreff und Text der Mail nennen das Datum als TT.MM.JJJJ (09.11.2026)
  statt 2026-11-09, auch bei Gutschrift und Stornorechnung. Das XML führt
  das Datum weiter nach Norm (ISO).

## [1.2.0] – 2026-11-12

**Versandadresse: Das Mailfeld an der Reservierung hat Vorrang**
- Neue Reihenfolge, wenn Mailfelder eingestellt sind: 1. Mailfeld an der
  Reservierung, 2. Mailfeld am Profil des Rechnungsempfängers, 3. ist keines
  gefüllt, Sichtprüfung mit allen Adressen aus den Profilen zur Auswahl.
  Bisher galt das Profil zuerst.
- Wirkt sich nur aus, wenn **beide** Felder gefüllt sind: Dann geht die
  Rechnung jetzt an die Adresse an der Reservierung. Schon versendete
  Rechnungen bleiben, wie sie sind.
- Die Konfigurationsseite nennt die Reihenfolge und führt die Felder in dieser
  Reihenfolge auf. Handbuch und Hinweise sind angepasst.

## [1.1.0] – 2026-11-10

**Multiproperty: eine Installation je Hotelcode, mehrere auf einem Rechner**
- Windows-Installer mit `-Instanz` und `-Port`: Jede Installation bekommt
  einen eigenen Dienst (`OperaXRechnung-<Instanz>`) und einen eigenen Port.
  Name und Port stehen danach in `config\instanz.cmd`. `run.cmd` und die
  Dienst-Skripte lesen sie dort.
- Schutz der anderen Installationen: Gehört der Dienst einem anderen Ordner
  oder ist der Port belegt, bricht der Installer ab, bevor er etwas ändert.
  `dienst_einrichten.cmd` und `dienst_entfernen.cmd` fassen keinen Dienst
  einer anderen Installation an.
- Anmelde-Cookie je Installation: Mehrere Installationen auf einem Rechner
  melden sich nicht mehr gegenseitig ab. Nach der Aktualisierung einmal neu
  anmelden.
- Konfiguration: Das Feld heißt „Hotelcode (Resort)“. „Verbindung testen“
  nennt das Haus zum Code und bei einem unbekannten Code die vorhandenen.
- Reservierungen werden zusätzlich über den Hotelcode verknüpft, bei Gast,
  Zimmer, Zeitraum, Reservierungsfeldern und Gast-Mailadressen. Ein Verweis
  in ein anderes Haus ergibt „Gast unbekannt“ statt eines fremden Gastes.
- Die Bankverbindung wird nie aus OPERA gelesen: Der Eintrag dort gilt für
  die ganze Kette. Das bisher mitgelesene, ungenutzte Feld ist entfernt.
- Unter Rocky Linux bleibt es bei einer Installation je Rechner.

## [1.0.1] – 2026-11-10

**Korrekturen**
- Ältere OPERA-Versionen führen die City Tax in keinem Steuertopf des
  Rechnungskopfs. Die Gegenprobe je Steuersatz hielt deshalb jede Rechnung
  mit City Tax an („Steuersatz 0.00 %: Die Positionen ergeben 2.50, der
  Rechnungskopf in OPERA führt 0.00“). Zugelassen wird das jetzt, wenn die
  Abweichung genau die City Tax ist und der Gesamtbetrag mit OPERA stimmt.
- USt-IdNr., IBAN und BIC gehen ohne Leerzeichen in die XRechnung, auch
  wenn sie in der Konfiguration in Vierergruppen stehen.
## [1.0.0] – 2026-11-09

Erste gezählte Version. Sie entspricht dem Stand, der in einem Haus produktiv
läuft.

**Rechnungen**
- Liest abgeschlossene Rechnungen mit Firmenbezug aus OPERA V5, rein lesend.
- Baut XRechnung 3.0.2 (UBL), mit Anzahlungen, Steuergruppen, Abschlägen,
  City Tax und Paid Out; Positionen einzeln, zusammengefasst oder je Gast.
- Prüft rechnerisch und mit dem KoSIT-Validator; nur Gültiges geht hinaus.
- Sichtprüfung, wenn unklar ist, ob die Rechnung der Firma oder dem Gast
  gehört, und für Belege einer neuen Belegart nach der Umstellung.
- Versand per Mail mit Blindkopie, Sperre gegen Doppelversand.

**Zahlungsanforderung**
- PDF für Anzahlungen von Firmenkunden, keine Rechnung.
- Neu: Abschnitt „Angaben für Ihre Rechnung“ mit ausfüllbaren Feldern
  (Firmierung, USt-IdNr., E-Mail für die Rechnung, Bestellnummer oder
  Leitweg-ID, Hinweise für die Buchhaltung). Abschaltbar in der Vorlage.

**Installation und Betrieb**
- Installer für Windows und Rocky Linux; Aktualisierung über GitHub mit
  Zurückgehen auf Knopfdruck.
- Neu: Windows ohne winget (Server 2012 R2/2016/2019, Windows 8.1,
  Windows 10 LTSC): Python kommt direkt von python.org, mit Prüfung der
  Signatur. Dazu `install\INSTALLIEREN_OHNE_WINGET.cmd`.
- Neu: Liefert nssm.cc Fehler 503, lädt der Windows-Installer NSSM aus dem
  Internet Archive, geprüft gegen die Prüfsumme.
- Selbsttest ohne Datenbank, rund 1200 Prüfungen; läuft jetzt auch in einem
  frischen Checkout.
