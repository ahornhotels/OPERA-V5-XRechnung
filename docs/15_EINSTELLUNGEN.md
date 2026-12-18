# Alle Einstellungen

Vollständige Übersicht über `config/app.json`. Die Vorlage
`config/app.example.json` erklärt die heiklen Einträge noch ausführlicher; was
dort fehlt, wird beim Start aus ihr ergänzt.

**Zum Lesen:** Die meisten Einstellungen sind unauffällig. Die Spalte
*Bemerkung* sagt, wo es darauf ankommt — und **fett** steht, was in einem
zweiten Haus anders sein wird als hier.

---

## `server` — Erreichbarkeit

| Einstellung | Bedeutung |
|---|---|
| `host` | Adresse, auf der gelauscht wird. `0.0.0.0` heißt: im ganzen Hausnetz erreichbar |
| `port` | Vorgabe 8022 |
| `netzfilter_aktiv` | **Ein/Aus für die Netzprüfung**, Vorgabe an. Aus: Die Seite ist aus jedem Netz erreichbar, das den Server erreicht — für mehrere Häuser aus verschiedenen Netzen oder per VPN. Dann schützt nur noch die Anmeldung (mit Sperre nach Fehlversuchen). Die Liste der erlaubten Netze bleibt gespeichert. Das Umschalten steht im Protokoll |
| `erlaubte_netze` | **Positivliste in CIDR-Schreibweise.** Anfragen von außerhalb werden abgewiesen, bevor die Anmeldung greift. Eine leere Liste lässt alles zu — die Anwendung weigert sich, sich selbst auszusperren |

## `datenbank` — der lesende Zugang zu OPERA

| Einstellung | Bedeutung |
|---|---|
| `host`, `port`, `service_name` | Oracle-Verbindung |
| `benutzer`, `passwort` | **Eigener Benutzer mit `SELECT`-Recht.** Kein Schema-Eigner, keine Schreibrechte. Das Passwort wird beim ersten Start verschlüsselt |
| `schema` | **Das Schema, in dem die OPERA-Tabellen liegen.** Fast immer `OPERA`; leer bedeutet `OPERA`. Der Name geht in jede Abfrage und wird vorher geprüft |
| `thick_mode` | Auf `true`, wenn die Datenbank ein altes Passwortverfahren nutzt (`DPY-3015`). Braucht dann den Oracle-Client. Am einfachsten über „Oracle-Client einrichten“ auf dieser Seite: sucht oder lädt den Client, probiert die Anmeldung und trägt beides ein |
| `oracle_client_pfad` | Nur bei `thick_mode`: Ordner des Oracle Instant Client mit `oci.dll` (Windows) bzw. `libclntsh.so` (Linux), **64 Bit** wie Python — ein 32-Bit-Client für OPERA geht nicht. Beispiel Windows `C:/oracle/instantclient_21_13`, Linux `/opt/oracle/instantclient_21_13`. Wer `app.json` von Hand bearbeitet: Schrägstriche verwenden oder jeden Backslash verdoppeln (`C:\\oracle\\…`), sonst startet der Dienst nicht |

## `property` — das Haus und was OPERA nicht liefert

| Einstellung | Bedeutung |
|---|---|
| `resort` | **Das Resortkürzel.** In einer Datenbank liegen oft mehrere Properties; Reservierungszentrale und Demo-Mandanten müssen draußen bleiben |
| `haus` | Name des Hauses für die Kopfzeile der Oberfläche und den Platzhalter {hotel} der BT-10-Vorlage. Leer lassen: Es gilt der Hotelname aus OPERA. Der Verkäufer in der Rechnung kommt immer aus OPERA |
| `ust_id` | **USt-IdNr. des Hauses (BT-31).** OPERA führt sie nicht — weder `RESORT.VAT_ID` noch `PROPERTY_TAX_NO` sind gefüllt |
| `codes_durchlauf` | **OPERA-Transaktionscodes durchlaufender Posten** (Paid Out, Trinkgeld), mit Komma getrennt; je Code höchstens 20 Zeichen. Nur für die Gegenprobe gegen den Rechnungskopf: OPERA führt sie nicht in den Steuertöpfen des Kopfs. Ergänzt die Gruppen `PAIDOUTS`/`PO`. Auf der XRechnung ändert sich nichts. Code und Gruppe jeder Buchung zeigt die Detailseite |
| `codes_wie_steuer` | **OPERA-Transaktionscodes, die OPERA wie eine Steuer führt** (City Tax, Beherbergungssteuer). Nur für die Gegenprobe: nicht im Netto des Kopfs, nur im Brutto. Zugelassen nur, wenn das Brutto auf den Cent mit OPERA stimmt. Ergänzt die Gruppe `MI`. Auf der XRechnung ändert sich nichts |
| `handelsregister` | **Registernummer des Hauses (BT-30).** Nur von Hand, nie aus OPERA. Registerart und Nummer, etwa `HRB 12345` oder `HRB 12345 B`; erlaubt sind HRA, HRB, GnR (auch GenR), GsR, PR, VR. Anderes wird beim Speichern abgelehnt. Leer: BT-30 entfällt. Das Registergericht gehört in `rechtliche_angaben` |
| `rechtliche_angaben` | **Weitere rechtliche Angaben (BT-33).** Nur von Hand. Die Pflichtangaben für Geschäftsbriefe; die eigene Registernummer steht in `handelsregister` — e. K. (§ 37a HGB): Firma mit „eingetragener Kaufmann/Kauffrau“ bzw. „e. K.“, Ort der Niederlassung, Registergericht; OHG, KG, PartG (§ 125, § 177a HGB, § 7 Abs. 5 PartGG): Rechtsform, Sitz, Registergericht, und ist kein persönlich haftender Gesellschafter eine natürliche Person (GmbH & Co. KG), für jeden zusätzlich Firma, Rechtsform, Sitz, Registergericht, dessen Registernummer und die übrigen Angaben nach § 35a GmbHG bzw. § 80 AktG; GmbH, UG (§ 35a GmbHG): Rechtsform, Sitz, Registergericht, alle Geschäftsführer, ggf. Vorsitz des Aufsichtsrats; AG (§ 80 AktG): Rechtsform, Sitz, Registergericht, alle Vorstandsmitglieder mit Vorsitz, Vorsitz des Aufsichtsrats; eG (§ 25a GenG): Rechtsform, Sitz, Registergericht, alle Vorstandsmitglieder, ggf. Vorsitz des Aufsichtsrats. Steht in OPERA kein Legal Owner am Resort, gehört die volle Firma an den Anfang (BT-27 ist dann nur der Hotelname). Eine Zeile, mit „; “ getrennt, höchstens 500 Zeichen. Leer: BT-33 entfällt |
| `kontakt_name`, `kontakt_telefon`, `kontakt_email` | BT-41/42/43. **Telefon und E-Mail sind Pflicht** (BR-DE-6/7); fehlen sie, lehnt der Validator ab |
| `iban`, `bic`, `kontoinhaber` | Bankverbindung für BG-17 |
| `zahlungsziel_tage` | Fälligkeit, gerechnet ab Rechnungsdatum |
| `gastzeile` | BT-22: die Zeile, die sagt, wer im Haus war. Platzhalter `{gast} {zimmer} {anreise} {abreise}`. Leer schaltet sie ab |
| `positionen` | Wie die Positionen stehen: `automatisch`, `A` (jede Buchung einzeln), `B` (zusammengefasst), `C` (je Gast). Siehe [14_POSITIONEN.md](14_POSITIONEN.md) |
| `positionsbemerkung` | **Welche Felder der Buchung als Bemerkung an der Position stehen (BT-127).** Vorgabe `remark` — das ist das Feld, das OPERA in der Buchungsmaske „Supplement" nennt. `reference` **nicht** einschalten: Systemprotokoll mit fremden Gastnamen und Rufnummern |
| `gastzuordnung_bestaetigt` | Solange `false`, verschickt die Automatik keine Rechnung in der Darstellung je Gast. Der Rückweg, falls `sql/discovery/06_positionen_gast.sql` im eigenen Haus ein anderes Bild zeigt |
| `buyerreference_vorlage` | BT-10 ist Pflicht (BR-DE-15), aber nur Behörden haben eine Leitweg-ID. Diese Vorlage greift, wenn nichts anderes etwas hergibt. Platzhalter: {hotel} (Name des Hauses, siehe `haus`; {haus} ist dasselbe), {reservierungsnummer}, {rechnungsnummer}, {debitor}, {kunde}. Mindestens eine Nummer oder der Kunde muss darin vorkommen |
| `buyerreference_ersatz` | Letzter Rückfall: `reservierungsnummer`, `rechnungsnummer`, `debitornummer` oder `kundenname` |
| `mitgliedschaftstyp_leitweg` | **Mitgliedschaftstyp am Profil, der die Leitweg-ID trägt** |
| `mitgliedschaftstyp_erechnung` | Kennzeichnet übrige Firmenkunden, die eine E-Rechnung bekommen sollen |
| `udf_mail_profil` | **Feld mit der Versand-Mailadresse am Profil des Rechnungsempfängers** (`UDFC01`–`UDFC40`, bei einer Firmenrechnung also an der Firmenkartei). Gilt, wenn das Mailfeld an der Reservierung leer ist; dann geht die Rechnung an die Adresse hier. Ein gefülltes, aber unbrauchbares Feld führt zur Sichtprüfung. Darf nicht das Leitweg-Feld sein. Leer: nicht benutzt |
| `udf_mail_reservierung` | **Feld mit der Versand-Mailadresse an der Reservierung** (`UDFC01`–`UDFC40`). **Hat Vorrang:** Steht hier eine Adresse, geht die Rechnung dorthin, auch wenn das Mailfeld am Profil gefüllt ist. Ist **mindestens eines** der beiden Mailfelder eingestellt und **keines gefüllt**, wählt die Anwendung nicht selbst, sondern legt die Rechnung zur Sichtprüfung vor — mit allen Adressen an Profil und Reservierung, auch denen des Gastes. Sind beide leer eingestellt, gilt die bisherige automatische Auswahl |
| `udf_leitweg` | **Benutzerdefiniertes Feld der FIRMENkartei mit der Leitweg-ID oder einer festen Käuferreferenz** (`UDFC01`–`UDFC40`). Der Inhalt geht seit 1.5.4 ungeprüft als BT-10 hinaus — seit 1.7.1 aber nur, wenn die Reservierung keine „Bestellnr.“ (`FOLIO_TEXT1`) hat; die geht vor, auch vor einer Leitweg-ID — dann wird die Rechnung angehalten, bis BT-10 von Hand eingetragen ist; die Detailseite zeigt, ob er wie eine Leitweg-ID aufgebaut ist. Mitgliedschaften taugen dafür nicht: OPERA bietet sie nur an der Individualkartei an. Leer schaltet die Stufe ab |
| `alternativname` | **Alternate Name aus OPERA verwenden** (`NAME_E.XCOMPANY_NAME`, `XLAST_NAME`, `XFIRST_NAME`), wenn gefüllt — für Käufername (BT-44/45), Gastname, Liste, Suche, Detailseite und Zahlungsanforderung. Beim Käufernamen und in der Liste nur, wenn der Name auf dem Beleg der Name dieses Profils ist. Vorgabe `true`; ausschalten, wenn das Feld eine andere Schrift trägt |
| `kaeufer_handelsname` | **Handelsnamen des Käufers (BT-45, `cac:PartyName`) in die XRechnung schreiben.** BT-45 ist optional; der Name steht ohnehin im Pflichtfeld BT-44 (`RegistrationName`). Vorgabe `true`; `false` lässt BT-45 weg, etwa wenn Empfänger den doppelten Namen bemängeln. Der Gast als Leistungsempfänger (`DeliveryParty`) bleibt |
| `udf_erechnung` | Benutzerdefiniertes Feld als E-Rechnungs-Kennzeichen. Leer schaltet ab |
| `udf_erechnung_bedeutung` | Was ein Eintrag dort bedeutet: `schliesst_aus` (Vorgabe) nimmt gekennzeichnete Karteien heraus, `erlaubt` nimmt nur gekennzeichnete auf. `erlaubt` ist erst praktikabel, wenn jemand die Karteien gepflegt hat — sonst geht gar nichts hinaus |

## `xrechnung` — die Fassung des Standards

| Einstellung | Bedeutung |
|---|---|
| `version` | Welche Fassung erzeugt wird. Heute ist nur `3.0.2` möglich. Die Einstellung wählt Vorlage, `CustomizationID` (BT-24) und das Regelwerk des Validators zusammen — ein Umstellen an nur einer dieser Stellen ergäbe ein Dokument, das sich selbst widerspricht |

## `mail` — Versand

| Einstellung | Bedeutung |
|---|---|
| `aktiv` | Schaltet den Versand ab, ohne die Zugangsdaten zu verlieren |
| `smtp_host`, `smtp_port`, `verschluesselung` | `starttls`, `ssl` oder `keine`. **Ohne Verschlüsselung wird nicht angemeldet** — das Zertifikat wird geprüft |
| `benutzer`, `passwort` | Anmeldung am Mailserver; das Passwort wird verschlüsselt |
| `anmeldung` | `passwort` (Vorgabe, wie bisher) oder `oauth_m365`: Microsoft 365 / Exchange Online mit OAuth 2.0 statt Passwort. Fehlt der Eintrag, gilt `passwort` — bestehende Installationen ändern sich nicht. Bei `oauth_m365` ist `benutzer` das Postfach, aus dem gesendet wird; das Passwort wird nicht benutzt. Umgestellt wird nur, wenn die drei OAuth-Felder vollständig sind und als `smtp_host` Microsoft 365 (`smtp.office365.com`) mit `verschluesselung` = `starttls` eingetragen ist — das Token geht nur an Microsoft |
| `oauth_mandant`, `oauth_client_id`, `oauth_geheimnis` | Nur für `oauth_m365`: Verzeichnis-ID (GUID) oder Domain des Mandanten, Anwendungs-ID der App-Registrierung in Entra ID und deren Geheimnis (der Wert, nicht die ID). Das Geheimnis wird verschlüsselt; ein leeres Feld lässt es stehen. Einrichtung im Handbuch unter „Microsoft 365: Anmeldung mit OAuth“ |
| `absender`, `absender_name` | Absender der Rechnungsmail |
| `bcc` | **Blindkopie bei jeder verschickten Rechnung.** Der Nachweis, dass sie hinausging |
| `bcc_city_ledger` | Zweite Blindkopie nur für Rechnungen über das Debitorenkonto — die gehen die Debitorenbuchhaltung an |
| `erlaubte_empfaenger` | **Sicherheitsnetz: Solange hier etwas steht, geht keine Mail an eine andere Adresse.** Zu Beginn die eigenen Domains (z. B. `@ihr-hotel.de`), erst leeren, wenn wirklich an Kunden versendet wird. Vorgabe leer; bis 1.5.2 stand hier der Beispielwert `@beispiel.de` |
| `betreff`, `text` | Vorlagen mit `{bill_no}`, `{issuedate}`, `{absender_name}`. Der Absatz zu § 14c UStG sollte stehen bleiben |
| `betreff_gutschrift`, `text_gutschrift` | Dasselbe für Gutschriften (Typ 381). Zusätzlich `{bezug}`: „ zur Rechnung 1234 vom 2026-10-29“, wenn die berichtigte Rechnung eindeutig erkannt ist, sonst leer |
| `pdf_ordner`, `pdf_muster` | Wo die Folio-PDFs liegen, falls OPERA sie ablegt. Leer heißt: nur das XML geht mit |

## `auswahl` — welche Rechnungen überhaupt in Frage kommen

| Einstellung | Bedeutung |
|---|---|
| `zeitraum_tage` | Wie weit zurück eingelesen wird |
| `anzeige_tage` | Wie weit zurück die Rechnungsliste **anzeigt**, nach Rechnungsdatum. `0` zeigt alle. Nur die Vorgabe: Auf der Liste lässt sich der Zeitraum für die Ansicht ändern. Eingelesenes bleibt in der Arbeitsliste, auch wenn es aus dem Fenster fällt; die Suche geht immer über alles |
| `hoechstens` | Obergrenze je Lauf, wirkt auf die Belege **mit** Firmenbezug |
| `firmenprofile` | **Welche Profiltypen als Firma gelten** (`COMPANY`, `TRAVEL_AGENT`, …). In jedem Haus anders benannt |
| `reservierungsfirma_aufnehmen` | Rechnungen aufnehmen, bei denen die Firma nur an der Reservierung hängt |
| `reservierungsfirma_pruefen` | Und sie zur Sichtprüfung vorlegen, statt automatisch zu versenden. **Dringend anlassen:** Dort zahlt oft eine Privatperson |
| `nur_inland` | Ausländische Empfänger auslassen |
| `inlandskennzeichen` | Welches Länderkennzeichen als Inland gilt |
| `mindestbetrag_brutto` | Kleinbeträge (brutto, über 0 und unter dem Wert) werden eingelesen, in der Liste als „unter Mindestbetrag“ gekennzeichnet und in die Sichtprüfung gelegt; die Automatik versendet sie nicht, von Hand geht es. 0 = keine Grenze |
| `anzahlung_status` | **Wie OPERA einen Anzahlungsbeleg kennzeichnet.** `FOLIO$_TAX.STATUS` kennt nur `OK`, `DEPOSIT`, `VOID`, `ZERO` — englisch auch in deutschen Installationen. Davon hängt ab, ob eine Schlussrechnung mit Kopfbetrag 0,00 als gedeckt erkannt oder als Nullbeleg zurückgelegt wird |
| `keine_zahlung_codes` | **Zahlungscodes, die für den Zahlungstext (BT-20) nicht als Zahlung zählen** — City Ledger, Übertrag der Anzahlung, Korrekturen. Leer: `8990, 8997, 8998, 9002, 9104, 9105, 9557, 9990` (gemessen im ersten Haus). Ein Haus mit anderen Codes trägt hier seine ein |
| `zahlungscodes` | **Genau diese Zahlungscodes zählen als Zahlung** (BT-113, BT-20) — auch außerhalb der Gruppe PAY, etwa Loyalty-Punkte (`9280`). Leer: Vorgabe (Gruppe PAY ohne `keine_zahlung_codes`, ohne die Codes der OPERA-Parameter `AR_SETTLE_CODE`, `DEPOSIT_LED_TRX_CODE`, `DEPOSIT_LED_TAX_TRX_CODE`, `PAYMENT CORRECTION CODE` und ohne Buchungen mit City-Ledger-Nummer oder Übertragskennung). Am bequemsten über Konfiguration → „Zahlungsarten einrichten“, dort aus OPERA ausgelesen |
| `zahlungscodes_bekannt` | **Alle Codes, die beim letzten Speichern der Seite „Zahlungsarten einrichten“ zu sehen waren** — wird dort gesetzt, nicht von Hand. Steht auf einer Rechnung ein anderer Zahlungscode, versendet die Automatik sie nicht, sondern legt sie in die Prüfung. Leer: noch nicht eingerichtet, Hinweis auf der Übersicht |
| `zahlart_namen` | **Eigener Name je Zahlungscode im Zahlungstext**, z. B. `{"9280": "Bonuspunkte"}`. Ohne Eintrag: Bezeichnung aus OPERA ohne Kassenvorsatz |
| `anzahlungscodes` | **Zusätzliche** Umsatzcodes, leer ist der Normalfall. Nur nötig, wenn ein Haus Anzahlungen als Umbuchung *innerhalb* desselben Belegs führt statt als eigenen Beleg. Welche Codes vorkommen, zeigt die Konfigurationsseite auf Knopfdruck |

## `automatik` — der unbeaufsichtigte Betrieb

| Einstellung | Bedeutung |
|---|---|
| `aktiv` | Schaltet den Takt ein |
| `poll_minuten` | Abstand zwischen zwei Durchläufen |
| `wartezeit_minuten` | **Wie lange eine Rechnung liegen bleibt, bevor sie versendet wird.** Die Gelegenheit, einen Fehler in OPERA noch zu korrigieren |
| `nur_mit_firmenbezug` | Nur Rechnungen mit Firmenbezug einlesen |
| `city_ledger_versenden` | **Vorgabe aus.** Debitorenrechnungen sind nicht bezahlt, sondern stehen offen — sie ohne Blick hinausgehen zu lassen ist etwas anderes als bei einer bezahlten Gastrechnung |
| `empfaenger_automatisch` | Die bestgeeignete Adresse selbst wählen |
| `max_pro_lauf` | Obergrenze für Versände je Durchlauf |
| `testlauf` | **Erzeugt und prüft, verschickt aber nichts.** Beim Einrichten eine Woche anlassen |

## `bericht` — der monatliche Statusbericht

| Einstellung | Bedeutung |
|---|---|
| `aktiv` | Schaltet den Monatsbericht ein. Läuft unabhängig von der Automatik |
| `empfaenger` | **An wen der Bericht geht**, mehrere durch Komma getrennt. Ohne Blindkopie; die Liste erlaubter Empfänger gilt auch hier |
| `tag` | Tag im Monat, an dem der Bericht über den **Vormonat** hinausgeht (1 bis 28). Lief der Dienst an dem Tag nicht, wird er bis Monatsende nachgeholt |
| `stunde` | Ab welcher vollen Stunde an diesem Tag (0 bis 23) |
| `betriebsname` | Name im Bericht. Leer: der Name des Hauses (`property.haus`, sonst aus OPERA) |

## `ablage` — wo die Rechnungen liegen

| Einstellung | Bedeutung |
|---|---|
| `xml_ordner` | Die erzeugten XRechnungen |
| `archiv_ordner` | Die versendeten. **Aufbewahrungspflichtig** — relative Pfade gelten gegenüber der Installation, nicht dem Programm |

## `validierung` — die Prüfung mit dem KoSIT-Validator

| Einstellung | Bedeutung |
|---|---|
| `aktiv` | Prüfen überhaupt |
| `pflicht` | **Ohne bestandene Prüfung kein Versand.** Lässt sich nicht einschalten, solange `aktiv` aus ist |
| `kosit_jar`, `kosit_szenarien`, `java` | Pfade; der Installer setzt sie |
| `daemon` | Der Validator braucht rund zwölf Sekunden zum Start, die Prüfung danach unter einer Sekunde. Im Daemon-Betrieb läuft er einmal und hält die Regeln geladen — bei einem vollen Durchlauf der Unterschied zwischen Stunden und Minuten. Er lauscht nur auf `127.0.0.1` |

## `update` — Aktualisierung

| Einstellung | Bedeutung |
|---|---|
| `aktiv` | Schaltet die Selbstaktualisierung ab |
| `repo`, `zweig` | **Von wo die Aktualisierungen kommen**, in der Form `Konto/Name`. Wer die Anwendung abzweigt, trägt sein eigenes Repository ein |
| `token` | Nur bei einem privaten Repository nötig, mit Leserecht auf Inhalte |
| `automatisch_pruefen` | Alle sechs Stunden nachsehen und es Verwaltern melden. **Eingespielt wird nie von selbst** — das bleibt ein Knopfdruck |

---

## Nicht in dieser Datei: das Erscheinungsbild

Farben und Schriften des eigenen Hauses gehören in den **Bestand**, nicht in
die Konfiguration und nicht ins Programm:

```
branding/stil.css            wird nach der mitgelieferten Datei geladen
branding/schriften/*.woff2   erreichbar unter /branding/schriften/...
```

Meist genügen drei Variablen:

```css
:root{--akzent:#445566;--akzent-hell:#8899aa;--kopf:#1a1a1a}
```

Der Ort ist mit Absicht gewählt: Dort überlebt das Erscheinungsbild jede
Aktualisierung. Die Statusfarben folgen bewusst keinem Markenton — sie sind
Bedeutung, keine Gestaltung.
