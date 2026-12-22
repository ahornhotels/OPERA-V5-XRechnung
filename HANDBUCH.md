# Handbuch

Für alle, die täglich mit der Anwendung arbeiten. Dieses Handbuch steht auch
**in der Anwendung selbst** — oben im Menü unter „Handbuch". Die Einrichtung
steht in [INSTALLATION.md](INSTALLATION.md), die technischen Hintergründe
in `docs/`.

---

## Was die Anwendung tut

Sie liest abgeschlossene Rechnungen aus OPERA, erzeugt daraus eine **XRechnung**
(die gesetzlich vorgeschriebene elektronische Rechnung im XML-Format), prüft sie
und verschickt sie per E-Mail an den Kunden.

**Sie ändert nichts in OPERA.** Der Zugriff ist ausschließlich lesend — die
Anwendung kann in OPERA nichts verstellen, verschieben oder löschen.

---

## Anmelden

Aufrufen im Browser: `http://<Servername>:8022`

Beim allerersten Mal steht der Zugang in der Datei
`config/ERSTES_PASSWORT.txt` auf dem Server: Benutzer `admin` und ein zufällig
erzeugtes Passwort. **Ändern Sie es sofort** unter „Benutzer" — die Datei wird
dabei automatisch gelöscht.

Es gibt drei Rollen:

| Rolle | darf |
|---|---|
| **ansehen** | Rechnungen und Protokoll lesen, XML erzeugen und ansehen |
| **bearbeiten** | zusätzlich einlesen, Durchlauf starten, Rechnungen aufnehmen, Empfänger, Käuferreferenz und Darstellung der Positionen wählen, freigeben, versenden, zurücklegen, Versendete nachprüfen, Stornorechnung senden, Zahlungsanforderungen senden |
| **verwalten** | zusätzlich Einstellungen ändern, Automatik ein- und ausschalten, Vorlage der Zahlungsanforderung anpassen, Aktualisierung einspielen, Dienst neu starten, Zugänge anlegen und löschen, Rollen ändern, Passwörter anderer Zugänge neu setzen |

**Rolle ändern:** unter „Benutzer“ in der Zeile des Zugangs die Rolle wählen
und „Ändern“ klicken (nur Verwalter). Die eigene Rolle ändert ein anderer
Verwalter, und der letzte Verwalter lässt sich nicht herabstufen.

**Wird ein Zugang gelöscht oder herabgestuft, wirkt das sofort** — auch auf
eine offene Sitzung. Ein Zugang mit demselben Namen lässt sich nicht
versehentlich überschreiben, und der letzte Zugang mit Verwaltungsrecht lässt
sich nicht löschen.

**Passwort vergessen?** Ein Zugang mit Verwaltungsrecht setzt es unter
„Benutzer" → „Vorhandene Zugänge" neu, ohne das bisherige zu kennen. Laufende
Anmeldungen dieses Zugangs enden dabei sofort, und das Protokoll vermerkt, wer
wessen Passwort gesetzt hat. Das eigene Passwort geht nur oben mit dem
bisherigen — eine offen gelassene Sitzung soll es nicht ändern können.

Nach acht Stunden ohne Anmeldung läuft die Sitzung ab. Nach fünf Fehlversuchen
wird der Zugang kurz gesperrt; die Sperre verlängert sich bei weiteren Versuchen.

---

## Der tägliche Ablauf

### 1. Rechnungen kommen in die Liste

Entweder von selbst (Automatik) oder per Klick auf **„Jetzt einlesen"**. Neben
dem Knopf steht der **Zeitraum in Tagen** — die Vorgabe kommt aus der
Konfiguration und lässt sich für einen einzelnen Lauf übersteuern, etwa um
einmalig 90 Tage nachzuholen.

Nach dem Einlesen steht oben, was passiert ist — zum Beispiel:

> 312 gelesen, 18 neu aufgenommen, 40 bereits bekannt, 6 zur Sichtprüfung,
> 240 ohne Firmenbezug, 8 ausländischer Empfänger

So ist nachvollziehbar, warum aus vielen Rechnungen wenige werden. Wird die
Obergrenze erreicht (Vorgabe 500), sagt die Meldung es — dann gibt es womöglich
mehr, und der Zeitraum sollte kleiner oder die Grenze höher sein.

Aufgenommen werden **nur abgeschlossene Rechnungen** (`INVOICE`/`OK`) des
eingestellten Hauses **mit Firmenbezug**. Rechnungen mit Betrag 0,00 werden
automatisch zurückgelegt, ebenso ausländische Empfänger. Ein negativer Beleg
ohne Anzahlung ist eine **Gutschrift**: Er kommt in die Sichtprüfung (siehe
„Gutschriften“). Ein negativer Beleg *mit* Anzahlung ist meist eine überzahlte
Rechnung und kommt ebenfalls in die Sichtprüfung.

Ist in der Konfiguration ein **Mindestbetrag** gesetzt
(`mindestbetrag_brutto`), stehen kleinere Rechnungen trotzdem in der Liste,
gekennzeichnet „Unter Mindestbetrag“ und in der Sichtprüfung. Die Automatik
versendet sie nicht; von Hand freigeben und versenden geht. Sie haben einen
eigenen Reiter (siehe unten).

### Zwei Arten von Firmenbezug — und warum das wichtig ist

| Firmenbezug | Was es heißt | Was passiert |
|---|---|---|
| **Empfänger** | Der Rechnungsempfänger selbst ist eine Firma: Firmenprofil, Reisebüro, Gruppe, Debitorenkonto oder gekennzeichnetes Profil | läuft normal weiter, darf automatisch versendet werden |
| **Reservierung** | An der Buchung hängt eine Firma, bezahlt hat aber möglicherweise eine Privatperson | kommt in den Status **prüfung** und wird **nie** automatisch versendet |

Der Unterschied ist kein Formalismus. Der Firmenname an der Rechnung beschreibt
die *Buchung*, nicht den Empfänger: Firma Meyer bucht für Herrn Schulz, Herr
Schulz zahlt selbst — dann steht die Firma auf dem Beleg, die Rechnung geht aber
an ihn. In einem geprüften Bestand betraf das rund jede zehnte Rechnung — und
bei **ausnahmslos allen** hing nachweislich eine Firma an der Reservierung.

**Woran Sie es erkennen:** Die Detailseite zeigt unter „Wer bekommt die
Rechnung?", welche Firma an der Buchung hängt und **worüber bezahlt wurde**.

- **City Ledger** → Debitorenkonto, und das stellt man keiner Privatperson.
  Die Rechnung gehört der Firma.
- **Karte oder bar** → der Gast hat selbst bezahlt. Die Rechnung gehört ihm,
  auch wenn die Firma auf dem Beleg steht.

Das ist kein Näherungswert: Von den Rechnungen mit Privatprofil läuft nur ein
verschwindender Bruchteil über den City Ledger.

### 2. Status verstehen

| Status | Bedeutung |
|---|---|
| **neu** | eingelesen, noch nichts entschieden |
| **prüfung** | Firmenbezug unklar — wird nie automatisch versendet |
| **bereit** | Empfänger ist gewählt, wartet auf den Versand |
| **gesendet** | verschickt, mit Zeitpunkt — geht **nie** ein zweites Mal hinaus |
| **fehler** | etwas stimmt nicht — die Rechnung wird **nicht** automatisch verschickt. Auch ein Versand, dessen Ergebnis unklar blieb, landet hier: Dann steht dabei „Versand begonnen, Ergebnis nicht bestätigt". Erst im Postfach der Blindkopie nachsehen, ob die Mail hinausging |
| **ignoriert** | zurückgelegt, wird nicht mehr angefasst |

Über der Liste steht je Status ein **Reiter** mit der Anzahl. Dazu kommt der
Reiter **„Unter Mindestbetrag“**, sobald ein Mindestbetrag eingestellt ist:
Dort stehen Rechnungen, deren *einziger* Prüfgrund der Mindestbetrag ist. Gibt
es weitere Gründe, bleiben sie unter „Prüfung“, mit Kennzeichen.

### 3. Eine Rechnung ansehen

Klick auf die Rechnungsnummer. Die Seite zeigt drei Bereiche:

**Beleg** — Datum, Beträge, Status und das Ergebnis der Vorprüfung in OPERA.
Interessant ist die Zeile *Positionen = Kopf*: Steht dort links `N` und rechts
`J`, waren Anzahlungen im Spiel — das ist normal und in Ordnung.

**Profil des Empfängers** — Anschrift, Steuernummern, Leitweg-ID und die Anzahl
hinterlegter E-Mail-Adressen. Hier sehen Sie, ob die Stammdaten gepflegt sind.
Bleibt die USt-IdNr. des Käufers (BT-48) leer, obwohl am Profil etwas steht,
steht dort der Grund (siehe „Name und USt-IdNr. des Käufers“).

**Summen** — unter den Beträgen steht, was **bereits gezahlt** ist (BT-113)
und, bei einer beglichenen Rechnung, der **Zahlungstext** (BT-20). Weicht die
Summe der Zahlungsbuchungen vom Rechnungskopf in OPERA ab, stehen beide Werte
da, mit Erklärung. Steht dort ein noch nicht eingeordneter Zahlungscode,
siehe „Bereits gezahlt und Zahlungsarten“.

**Wohin soll die Rechnung gehen?** — alle gefundenen Adressen mit Herkunft
(Debitorenkonto, Zahler, primär). Eine auswählen oder unten von Hand
eintragen, dann **„Empfänger übernehmen"**. Oben steht immer die Adresse, die
am ehesten stimmt.

Die Adressen des **Gastes** stehen bewusst nicht zur Wahl, wenn der Zahler
jemand anderes ist — eine Firmenrechnung gehört nicht in sein privates
Postfach. Hat die Firma keine Adresse, ist das ein Pflegefall in OPERA.

### 4. Prüfen und versenden

**„XML erzeugen"** baut die Rechnung und prüft sie zweifach: erst rechnerisch,
dann mit dem offiziellen KoSIT-Prüfprogramm. Findet eine der beiden Prüfungen
etwas, erscheint es rot — und der Versandknopf bleibt gesperrt.

**„XML ansehen"** öffnet die Datei im Browser.

**„Jetzt versenden"** schickt sie an den gewählten Empfänger, mit dem
eingestellten BCC in Blindkopie.

Lehnt der Mailserver **nur die Blindkopie** ab, ist die Rechnung trotzdem beim
Kunden und steht auf „gesendet". Im Protokoll — auf der Detailseite und unter
„Protokoll" — steht dann ein roter Eintrag „Blindkopie vom Mailserver
abgelehnt" mit der Antwort des Servers. Die Testmail meldet dasselbe direkt.
Kommt die Blindkopie nicht an und steht dort **nichts**, hat der Server sie
angenommen: Dann liegt sie in Spam oder Quarantäne, oder eine Regel hat sie
umgeleitet — das klärt die Nachrichtenablaufverfolgung am Mailserver.

**In „Gesendete Elemente" erscheint die Mail nicht.** Die Anwendung verschickt
direkt über den Mailserver; eine Kopie dort legt nur ein Mailprogramm wie
Outlook an. Dafür ist die Blindkopie da. Ist der Empfänger zugleich die
BCC-Adresse, kommt die Mail nur einmal an — der Server legt doppelte
Empfänger zusammen.

Rechnungen, die **über das Debitorenkonto ausgecheckt** wurden (City Ledger),
bekommen zusätzlich eine **zweite Blindkopie** an die dafür eingetragene
Adresse. Der Grund ist fachlich: Diese Rechnungen sind nicht bezahlt, sondern
stehen beim Debitor offen — sie gehen die Debitorenbuchhaltung an, nicht nur die
allgemeine. Welche Adressen im Einzelfall mitgehen, steht auf der Detailseite
über den Knöpfen. Ist in beiden Feldern dieselbe Adresse eingetragen, geht die
Mail trotzdem nur einmal dorthin.

Der Mailtext enthält einen Absatz, der klarstellt, dass es sich um **dieselbe
Rechnung unter derselben Rechnungsnummer** handelt und nicht um eine zweite
Forderung. Der Satz sollte beim Anpassen des Textes stehen bleiben — er
verhindert Rückfragen und ist mit Blick auf § 14c UStG die saubere Formulierung. Angehängt ist die **XRechnung als XML** — bei
einer XRechnung ist das XML die Rechnung, nicht eine Beilage zum PDF. Ein PDF
geht nur mit, wenn in der Konfiguration ein Ordner dafür hinterlegt ist und
OPERA die Folios überhaupt als Datei ablegt — das ist eine Einrichtung in
OPERA, keine Frage dieser Anwendung.

**„Zurücklegen"** nimmt die Rechnung aus dem Lauf. **„Wieder aufnehmen"**
holt sie zurück — sie landet dann in der Prüfung, nicht direkt im Versand.

Läuft gerade ein **Automatiklauf**, steht das oben in der Kopfzeile, und
Einlesen, „Durchlauf starten" und „Jetzt versenden" sind so lange gesperrt.
Das dauert meist Sekunden.

**„Prüfung abgeschlossen"** erscheint, solange eine Rechnung in *Prüfung* oder
*Fehler* steht. Erst dieser Knopf gibt sie für die Automatik frei. Einen
Empfänger zu wählen genügt dafür **nicht**: Wer die Adresse einträgt, hat
damit noch nicht entschieden, dass die Rechnung hinausgehen soll. Von Hand
versenden lässt sie sich jederzeit.

---

### Die Übersichtstabelle sortieren

Ein Klick auf eine Spaltenüberschrift sortiert danach; ein zweiter Klick dreht
die Richtung um. Die aktive Spalte ist hervorgehoben und trägt einen Pfeil.
Leere Felder stehen immer am Ende — eine Liste, die mit zwanzig Leerzeilen
beginnt, beantwortet keine Frage.

Die Sortierung steht in der Adresszeile und lässt sich als Lesezeichen
ablegen: `?sortieren=kunde&richtung=auf`.

### Nach Rechnungsdatum filtern

Die Liste zeigt die Rechnungen der letzten *N* Tage (Vorgabe aus der
Konfiguration). Daneben stehen zwei Datumsfelder **„von“** und **„bis“**; eine
Grenze allein genügt, vertauschte werden gedreht, von Hand getippt geht auch
TT.MM.JJJJ. Ein Zeitraum geht vor „letzte N Tage“ und bleibt beim Wechsel des
Reiters, beim Sortieren und auf dem Rückweg von der Detailseite erhalten.

Gefiltert wird nur die **Anzeige**. Einlesen und Suche bleiben, wie sie sind:
Die Suche geht weiter über alles.

### Eine bestimmte Rechnung suchen

Über dem Filter steht ein Suchfeld. Es durchsucht die Arbeitsliste nach
Rechnungsnummer, Belegnummer, Kunde, Gastname, Empfängeradresse und
Käuferreferenz — überall genügt ein Teil des Wortes. Die **Zimmernummer**
wird genau verglichen: „12“ findet Zimmer 12, nicht 112 oder 1207.

Die Spalten **Gast** und **Zimmer** zeigen den Gast der Reservierung (nicht
den Zahler) und sein Zimmer. Bei Gruppen steht dort höchstens der Gast der
Hauptreservierung, nicht jeder Teilnehmer; bei einem Pseudozimmer (PM-Konto)
bleibt das Zimmer leer. Die Spalte **Erstellt von** nennt den OPERA-Benutzer, der die Rechnung
**erzeugt** hat, mit vollem Namen (aus seinem Namensprofil in OPERA, sonst
sein Login); die Detailseite nennt dazu den Arbeitsplatz. Wer eine Rechnung
gedruckt oder nachgedruckt hat, hält OPERA nicht fest. Den Namen liest die
Anwendung aus `APPLICATION$_USER`; fehlt dem Datenbankbenutzer dafür das
Leserecht, steht dort nur „Benutzer“ mit der Nummer — alles andere läuft
weiter. Auch nach dem Ersteller lässt sich suchen.

**Filter „Erstellt von“** (unter den Status-Reitern): Aufklappen, die
gewünschten Mitarbeiter ankreuzen — etwa die eigene Schicht — und
**„Anwenden“**. Die Liste und die Zahlen an den Reitern zeigen dann nur deren
Rechnungen. Die Auswahl bleibt für Ihre Anmeldung gespeichert, auch nach dem
Abmelden; jede Kollegin hat ihre eigene. **„Alle Ersteller“** hebt sie auf.
„ohne Angabe“ sind Rechnungen, deren Ersteller noch nicht nachgetragen ist.
Eine **Suche** geht immer über alle Rechnungen, auch bei gesetztem Filter.

Für Rechnungen, die vor Version 1.10.0 (Gast, Zimmer) bzw. 1.11.0 (Ersteller)
eingelesen wurden, werden die Felder von selbst nachgetragen: bei jedem Einlesen bis zu
200 Rechnungen, neueste zuerst. Dafür muss nichts getan werden — insbesondere
nicht mit größerem Zeitraum einlesen, das holte alte Rechnungen neu in die
Liste.

**Enthält der Suchbegriff eine Zahl, wird zusätzlich in OPERA gesucht.** Das
ist der Weg zu einer Rechnung, die gar nicht in der Liste steht: weil sie
älter ist als der eingelesene Zeitraum, weil sie beim Einlesen aussortiert
wurde oder weil noch nie jemand eingelesen hat. Meldet sich ein Kunde mit
einer Rechnungsnummer, findet man sie hier.

Gefundene OPERA-Belege stehen in einem eigenen Abschnitt unter der Liste, mit
dem Knopf **„In die Liste holen"**. Damit lässt sich jede Rechnung nachträglich
aufnehmen — auch eine, die das Einlesen übergangen hätte. Sie kommt dann
allerdings in die Sichtprüfung, mit dem Grund dabei: „Von Hand aufgenommen ·
Empfänger im Ausland (US)". Sie verschwindet also nicht stillschweigend, sie
geht aber auch nicht ohne Blick hinaus.

In OPERA wird **nur nach Nummern gesucht**, nicht nach Namen. Für eine
Namenssuche fehlt dort der passende Index; sie würde die ganze Tabelle lesen
und Sekunden dauern. Namen findet man in der Arbeitsliste — in beiden Schreibweisen: „Mueller“
findet auch „Müller“ und umgekehrt.

## Die Automatik

Der Knopf oben rechts schaltet sie ein und aus. Sie tut zweierlei:

1. Alle *x* Minuten neue Rechnungen einlesen (**Takt**)
2. Rechnungen versenden, deren **Wartezeit** abgelaufen ist

Die Wartezeit ist das Sicherheitsnetz. Steht sie auf 120 Minuten, haben Sie
zwei Stunden Zeit, eine Rechnung zu prüfen, umzuleiten oder zurückzulegen,
bevor sie hinausgeht.

Verschickt wird nur, was **einen Empfänger hat** und **beide Prüfungen besteht**.

Rechnungen im Status **prüfung** greift die Automatik grundsätzlich nicht auf,
auch nicht nach Ablauf der Wartezeit. Sie warten auf einen Menschen.

Die Automatik legt eine Rechnung kurz vor dem Versand selbst in die Prüfung,
wenn

- auf ihr ein **Zahlungscode** steht, der beim letzten Speichern der Seite
  „Zahlungsarten“ nicht zu sehen war, oder
- ihre **Zahlungsbuchungen mehr ergeben als der Rechnungsbetrag**.

Dann könnte „bereits gezahlt“ falsch sein, und der Kunde bekäme einen
bezahlten Betrag noch einmal angefordert. Nach dem Einordnen die Rechnung mit
„Prüfung abgeschlossen“ freigeben. Im Testlauf ändert sich am Status nichts.

> **Testlauf:** Solange dieser Schalter gesetzt ist, wird alles vorbereitet und
> geprüft, aber **nichts verschickt**. So lässt sich die Anwendung gefahrlos
> beobachten. In der Kopfzeile steht dann „Automatik an · Testlauf".
> Jede Rechnung wird dabei **einmal** durchgespielt und vermerkt; der nächste
> Takt nimmt die nächsten. Wird der Testlauf abgeschaltet, sind alle wieder
> fällig.

---

## Sicherheitsnetze

Diese Dinge verhindern, dass etwas Falsches hinausgeht:

1. **Erlaubte Empfänger** — solange diese Liste gefüllt ist, geht keine Mail an
   eine Adresse außerhalb. Auch nicht aus der Automatik, und **auch nicht als
   Blindkopie**: Ein Tippfehler in der BCC-Adresse schickt sonst eine
   Kundenrechnung unbemerkt an einen Fremden. Leer heißt: keine Beschränkung.
   Das Beispiel `@beispiel.de` im Feld ist nur ein grauer Hinweis; steht es in
   einer älteren Installation noch als echter Wert dort, sagt die
   Konfigurationsseite das an
2. **Testlauf** — bereitet alles vor, verschickt nichts
3. **Wartezeit** — Zeit zum Eingreifen, bevor die Automatik zugreift
4. **Doppelte Prüfung** — rechnerisch und mit dem offiziellen Prüfprogramm.
   Was durchfällt, wird nicht verschickt, sondern angezeigt. Ist die Prüfung
   als **Pflicht** eingestellt, geht ohne sie nichts hinaus — auch dann nicht,
   wenn jemand die Prüfung abschaltet
5. **Kein zweiter Versand** — eine versendete Rechnung geht nie erneut hinaus,
   auch nicht bei einem Doppelklick oder aus einem zweiten Fenster
6. **Verschlüsselte Verbindung zum Mailserver**, mit Prüfung des Zertifikats.
   Lehnt der Mailserver den Kunden ab, gilt die Rechnung **nicht** als
   versendet — auch wenn die Blindkopie im Haus ankommt
7. **Zahlungen** — ein unbekannter Zahlungscode oder unplausible Zahlungen
   halten die Automatik an (siehe „Die Automatik“)

---

## Wer bekommt eine XRechnung?

Das Kriterium ist der **Firmenbezug**, nicht ein von Hand gesetztes Kennzeichen.
Der Grundsatz dahinter: **lieber eine XRechnung zu viel als eine zu wenig** —
eine fehlende ist ab 2027 ein Rechtsverstoß, eine überflüssige nur eine
Unannehmlichkeit.

Aufgenommen wird, wenn eines davon zutrifft:

- der Empfänger hat ein **Firmenprofil** (`COMPANY`, `TRAVEL_AGENT`, Gruppe)
- die Rechnung hängt an einem **Debitorenkonto**
- am Profil ist eine **Leitweg-ID** hinterlegt
- an der Reservierung hängt eine **Firma** (→ Status prüfung)

Nicht aufgenommen werden ausländische Empfänger — die Pflicht gilt für
inländische Umsätze. Ist am Profil **kein Land gepflegt**, kommt die Rechnung in
die Prüfung, statt stillschweigend zu verschwinden.

Eine Betragsgrenze gibt es bewusst nicht: Kleinbetragsrechnungen bis 250 € wären
zwar ausgenommen, aber eine zusätzliche XRechnung schadet nicht.

### Welche Belege sind Rechnungen?

**Jeder gültige Beleg aus OPERA ist eine Rechnung**, gleich wie OPERA ihn
nennt: Schlussrechnung, **Vorausrechnung** und **Zwischenrechnung** gehen als
Rechnung (Typ 380) hinaus, ein **Anzahlungsbeleg** ebenfalls, mit dem Vermerk
„Anzahlungsrechnung“. Rechtlich zählt nicht der Name, sondern dass abgerechnet wird.
Doppelt wird dabei nichts: In OPERA steht jede Buchung auf genau einem Beleg —
die Schlussrechnung enthält die Nächte der Vorausrechnung nicht noch einmal.

Belege der Art **„COPY OF INVOICE“** sind trotz des Namens keine Kopien,
sondern eigene Anzahlungsrechnungen mit eigener Zahlung und eigener
TSE-Nummer. Sie gehen ebenfalls als Anzahlungsrechnung hinaus, aber **nie
automatisch**: Jeder dieser Belege steht zuerst in der Sichtprüfung und geht
erst nach der Freigabe hinaus.

Keine Rechnung und deshalb nicht verschickt:

- **stornierte Belege** (Status VOID)
- **interne Umbuchungen** zwischen Folios (Rundung, Zahlungsausgleich)
- Belege **ohne TSE-Nummer**, wenn das Haus sonst TSE-Nummern vergibt — sie
  waren nie beim Fiskalsystem und gehen zur Sichtprüfung

**Bei der Umstellung** liegen im Zeitfenster schon ältere Voraus-, Zwischen-
und Anzahlungsrechnungen, die nie als XRechnung hinausgingen — manche davon hat
eine spätere Rechnung längst verrechnet. Sie gehen nicht automatisch hinaus,
sondern einmalig zur Sichtprüfung („von vor der Umstellung“). Ab dem Tag der
Umstellung laufen sie wie jede andere Rechnung.

Ältere OPERA-Versionen führen **keine Belegart**. Dort ist nicht erkennbar,
ob ein Beleg eine Voraus-, Zwischen- oder Endrechnung ist, und beim ersten
Einlesen geht **jeder** Beleg aus dem Zeitfenster einmalig zur Sichtprüfung,
mit dem Hinweis „Beleg von vor dem ersten Einlesen — die Belegart ist in
dieser OPERA-Version nicht erkennbar“. Anzahlungsbelege erkennt die Anwendung
dort am Status; sie heißen „Anzahlungsrechnung von vor dem ersten Einlesen“.
Was der Kunde schon auf anderem Weg hat, wird zurückgelegt; der Rest
freigegeben. Belege nach dem ersten Einlesen laufen normal.

Für Anzahlungsrechnungen kennt die europäische Codeliste einen eigenen Typ
(386). XRechnung lässt ihn nicht zu (Regel BR-DE-17); die Anzahlungsrechnung
geht deshalb als Typ 380 mit dem Vermerk hinaus.

## Die Leitweg-ID

Die **Leitweg-ID** ist die Zustelladresse einer Behörde im elektronischen
Rechnungsverkehr — ohne sie nimmt eine Behörde keine Rechnung an.

Gepflegt wird sie **in OPERA an der Firmenkartei**, in einem benutzerdefinierten
Feld (`UDFC01`–`UDFC40`), das per Screen Painter auf die Maske der
Firmenkartei gelegt und mit „Leitweg-ID" beschriftet wird — oft auf dem Reiter
„More". Die Buchhaltung trägt die Nummer dann am Profil ein; das Feld gibt es
an Firmen-, Reisebüro- und Quellkarteien.

**Einrichten, einmal pro Haus:**

1. **In OPERA** das Feld an der Firmenkartei sichtbar machen. Welches frei
   ist und wie es geht, zeigt die Anleitung unter **Konfiguration → Karte
   „Leitweg-ID und Käuferreferenz (BT-10)" → „Anleitung: Feld finden und in
   OPERA einrichten"**. Die Feldprüfung dort zählt jedes Feld über **alle**
   Karteien — auch über Gastkarteien, denn die Spalten teilen sich alle
   Karteiarten. Vorgeschlagen wird nur ein Feld ohne jeden Wert und ohne
   Beschriftung in OPERA.
2. **In der Anwendung** auf der Konfigurationsseite in der Karte
   **„Leitweg-ID und Käuferreferenz (BT-10)"** den Feldnamen eintragen, etwa
   `UDFC05`, und speichern. Die Karte zeigt danach, aus welchem Feld gelesen
   wird — oder in Rot, dass keines eingestellt ist.

**Das Feld nimmt auch eine gewöhnliche Käuferreferenz auf.** Was dort steht,
geht ungeprüft als BT-10 hinaus — eine Leitweg-ID ebenso wie eine Kostenstelle
oder eine feste Bestellnummer des Kunden. Die Detailseite zeigt, was es ist:
„Leitweg-ID“, wenn der Wert so aufgebaut ist (Ziffern, Bindestrich,
zweistellige Prüfziffer), sonst „Feld … der Firmenkartei (Käuferreferenz)“.
Sieht ein Wert wie eine Leitweg-ID aus, passt aber nicht zu ihrem Aufbau
(vermutlich vertippt), steht dort ein Hinweis — die Rechnung geht trotzdem
hinaus. Über 80 Zeichen wird gekürzt und vermerkt.

> **Mitgliedschaften taugen dafür nicht.** OPERA bietet sie nur an der
> Gastkartei an, nicht an der Firmenkartei. Ein Mitgliedschaftstyp für die
> Leitweg-ID wird deshalb in aller Regel nie gefüllt.

**Nur Behörden haben eine Leitweg-ID.** Gewöhnliche Firmenkunden haben keine —
das Feld BT-10 muss trotzdem gefüllt sein. Die Anwendung nimmt deshalb den
ersten Wert, den sie findet:

1. **von Hand eingetragen** auf der Detailseite der Rechnung (siehe unten)
2. **Feld in der Reservierungsmaske** für die Bestellnummer (technisch
   `FOLIO_TEXT1`; je nach Einrichtung beschriftet als „Bestellnr.", „XRechnung"
   oder „Buyer Reference1"). Hier trägt der Empfang die Bestellnummer des
   Firmenkunden für diesen Aufenthalt ein.
3. **Leitweg-ID** — Mitgliedschaft vom Leitweg-Typ, sonst das **Feld an der
   Firmenkartei** (Leitweg-ID oder Käuferreferenz)
4. **Vereinbarte Referenz** — Mitgliedschaft vom E-Rechnungs-Typ am Profil
5. **CRS No.** (External Reference) an der Reservierung
6. **Custom Ref.** an der Reservierung, ohne Prüfung des Inhalts
7. **Ersatzwert** — die Vorlage des Hauses, voreingestellt der Satz
   „Musterhotel Berlin ReservNr.: 3000001"

Ein Feld nur aus Leerzeichen, Zeilenumbruch oder Tab zählt als leer.

**Die Reservierung geht der Firmenkartei vor — genau wie bei der E-Mail.**
Seit 1.7.1: Steht in der Reservierung eine Bestellnummer, geht sie als BT-10
hinaus, auch wenn an der Kartei eine feste Referenz oder eine Leitweg-ID steht.
Was für diesen Aufenthalt eingetragen ist, gilt vor dem Profil. Nur ein Eintrag
von Hand auf der Detailseite geht noch vor.

> **Achtung bei Behörden.** Eine Behörde braucht ihre Leitweg-ID in BT-10. Steht
> an ihrer Kartei eine Leitweg-ID und in der Reservierung zusätzlich eine
> Bestellnummer, geht die Bestellnummer hinaus — und die Behörde kann die
> Rechnung abweisen. Die Detailseite zeigt das in Rot an, und die Rechnung wird
> **nicht versendet — weder automatisch noch von Hand** —, bis BT-10 auf der
> Detailseite von Hand eingetragen ist: die Leitweg-ID, oder bewusst die
> Bestellnummer. Damit ist der Hinweis erledigt.
>
> Angehalten wird bei einer **Mitgliedschaft vom Leitweg-Typ** immer — sie ist
> ausdrücklich als Leitweg-ID geführt; ist sie vertippt (Aufbau oder
> Prüfziffer falsch), auch dann, wenn sie selbst als BT-10 hinausginge. Beim
> **freien Feld der Firmenkartei** nur, wenn dort eine echte Leitweg-ID steht
> (Aufbau und Prüfziffer stimmen); eine Kostenstelle wie „4711-01“ gilt als
> gewöhnliche Käuferreferenz und bekommt höchstens einen Hinweis.

**BT-10 muss nicht numerisch sein.** Die Norm verlangt nur, dass das Feld
gefüllt ist — was darin steht, ist freier Text. Der Ersatzwert ist deshalb
eine Vorlage (`property.buyerreference_vorlage`) mit den Platzhaltern
`{haus}`, `{reservierungsnummer}`, `{rechnungsnummer}`, `{debitor}` und
`{kunde}`. Fehlt einer der benutzten Werte, wird die Vorlage nicht genommen —
„ReservNr.:" ohne Nummer sieht aus wie ein Wert und ist keiner; dann gilt der
feste Ersatzwert.

### Wann muss das Reservierungsfeld gefüllt sein?

**Vor dem Check-out.** Eine abgerechnete Reservierung lässt sich in OPERA
nicht mehr ändern — was dort nicht steht, wenn die Rechnung erstellt wird,
kommt dort nicht mehr hinein. Für alle Rechnungen, die vor der Einführung des
Feldes entstanden sind, greift diese Stufe deshalb nie; sie tragen dauerhaft
den Ersatzwert.

Meldet der Kunde die Bestellnummer erst, wenn er die Rechnung in der Hand hat
— und das ist der Normalfall —, lässt sie sich **auf der Detailseite der
Rechnung** nachtragen. Dort steht das Feld „Käuferreferenz (BT-10)": Es zeigt,
was OPERA hergibt, und lässt einen eigenen Wert eintragen. Ein von Hand
gesetzter Wert hat Vorrang vor allem anderen, auch vor der Leitweg-ID; die
Herkunftsanzeige macht sichtbar, dass er von Hand kommt. Leeren stellt die
automatische Ermittlung wieder her.

### Das Reservierungsfeld — für die Bestellnummer des Kunden

BT-10 ist das Feld, über das die Buchhaltung Ihres Kunden die Rechnung **ihrer
eigenen Bestellung zuordnet**. Ein Wert, den nur wir kennen — unsere
Rechnungs- oder Reservierungsnummer —, hilft dort niemandem. Deshalb gibt es
in der Reservierungsmaske ein eigenes Feld (beschriftet „Bestellnr.", früher
„XRechnung" oder „Buyer Reference1"): Was der Empfang dort einträgt, steht
später in der Rechnung — seit 1.7.1 auch dann, wenn am Profil eine Referenz
oder Leitweg-ID steht.

Zwei Hinweise dazu:

- Das Feld nimmt technisch sehr lange Texte an. BT-10 ist aber eine
  **Referenz, kein Satz**. Längere Einträge werden auf 80 Zeichen gekürzt, und
  die Rechnung bekommt dann einen Prüfhinweis — gekürzt wird nie
  stillschweigend.
- Zeilenumbrüche werden zu Leerzeichen.

Ist das Feld „Bestellnr." leer, greifen zuerst Leitweg-ID bzw. Kartei-Feld,
vereinbarte Referenz und CRS No.; danach das Feld **„Custom Ref."** der
Reservierung (`CUSTOM_REFERENCE`), und zwar ohne Prüfung des Inhalts. Dort
steht oft die Referenz des Kunden, manchmal aber auch eine Buchungsnummer aus
einem Portal. Steht dort eine Portalnummer, ersetzen Sie sie auf der
Detailseite durch die richtige Referenz. Erst wenn auch „Custom Ref." leer ist,
greift der Ersatzwert.

Die Detailseite zeigt, welcher Wert eingesetzt wurde **und woher er stammt**.
Steht dort „Ersatzwert", ist das für einen Firmenkunden in Ordnung — **für eine
Behörde nicht**. Dort gehört die Leitweg-ID gepflegt.

Praktisch heißt das: *Leitweg-ID vorhanden = dieser Kunde bekommt eine
XRechnung.* Ein zusätzliches Kennzeichen gibt es bewusst nicht.

---

## Wer war im Haus? — Gastname auf der Rechnung

Eine Firmenrechnung über eine Übernachtung nennt den **Zahler**, den Zeitraum
und die Positionen. Wer tatsächlich da war, steht auf der Papierrechnung oben
— in der XRechnung fehlte er. Die Buchhaltung Ihres Kunden konnte die
Rechnung damit keiner Reise und keinem Mitarbeiter zuordnen.

Der Gastname steht jetzt an zwei Stellen, mit verschiedener Aufgabe:

- **als lesbare Zeile (BT-22)** — für den Menschen, der die Rechnung ansieht:
  „Gast: Mustermann, Erika, Zimmer 214, 2026-08-30 bis 2026-09-09"
- **als strukturiertes Feld (BT-70)** — für das Empfangssystem des Kunden, das
  den Namen auswerten kann. In vielen Anzeigeprogrammen bleibt dieses Feld
  unsichtbar; deshalb beides.

Der Text der lesbaren Zeile lässt sich in der Konfiguration ändern
(`property.gastzeile`). Verfügbar sind `{gast}`, `{zimmer}`, `{anreise}` und
`{abreise}`. Ein leeres Feld schaltet die Zeile ab.

**Bei Gruppen bleibt sie weg.** Dort hängt kein einzelner Gast an der
Reservierung, sondern nur ein Kürzel wie `GRO020926` — dann steht gar keine
Zeile da, statt einer, die eine Person dieses Namens behauptet. Die große
Mehrheit der Rechnungen trägt einen Gastnamen; die Ausnahme sind Gruppen.

**Die Gastzeile nennt den Aufenthalt, nicht die Abrechnung.** Bei einer
Anzahlung beginnt die Abrechnung mit deren Buchung, mitunter Jahre vor der
Anreise; die Gastzeile nennt deshalb Anreise und Abreise aus der Reservierung.

**Der Leistungszeitraum der Rechnung** (BT-73/74, § 14 UStG) ist dagegen der
**erste bis letzte Buchungstag der Leistungen** auf dieser Rechnung — bei einer
Nebenrechnung für die Minibar also nur der Tag der Minibar, nicht der ganze
Aufenthalt. Auslagen zählen mit, Zahlungen nicht. Storno- und Rabattbuchungen
dehnen den Zeitraum nicht, außer bei einer reinen Gutschrift. Gibt es keine
Buchungstage, gilt der Aufenthalt.

Der Gastname kommt, wie alle Namen, auf Wunsch aus dem **Alternate Name** des
Profils (siehe „Name und USt-IdNr. des Käufers“).

Wichtig zum Verständnis: Der Gast hängt an der **Reservierung**, der Zahler am
**Folio**. Gerade bei Firmenrechnungen sind das zwei verschiedene Personen —
und genau deshalb ist die Angabe dort wertvoll.

---

## Paid Out und City Tax: OPERA-Codes für die Gegenprobe

Vor dem Versand vergleicht die Anwendung die Summe der Positionen mit dem
Rechnungskopf in OPERA. Zwei Arten von Buchungen führt OPERA dort aber anders:

- **Durchlaufende Posten** (Paid Out, Trinkgeld) fehlen in den Steuertöpfen
  des Kopfs.
- **City Tax / Beherbergungssteuer** führt OPERA je nach Einrichtung wie eine
  Steuer: nicht im Netto des Kopfs, nur im Brutto.

Erkannt werden sie an der Buchungsgruppe (`PAIDOUTS`/`PO` bzw. `MI`) — oder,
seit 1.8.0, an den OPERA-Codes, die unter **Konfiguration → Haus** eingetragen
sind („Codes durchlaufender Posten“, „Codes, die OPERA wie eine Steuer
führt“). Hält die Vorprüfung eine Rechnung mit „Folio-Klammer“ oder
„Steuersatz 0 %“ an, obwohl sie stimmt:

1. Die Rechnung öffnen und **„OPERA-Codes und Rechnungskopf zum Abgleich“**
   aufklappen. Dort steht je Buchung Code, Gruppe und Betrag, darunter Netto
   und Brutto des OPERA-Kopfs.
2. Den Code der City Tax bzw. des Paid Out in die passende Liste eintragen und
   speichern, dann die Rechnung neu einlesen.

**Auf der XRechnung ändert sich dadurch nichts** — die Buchungen bleiben
Positionen mit 0 %. Die Einstellung sagt nur der Gegenprobe, welche Abweichung
erklärt ist. Angenommen wird sie nur, wenn das Brutto auf den Cent mit OPERA
stimmt; sonst bleibt die Rechnung angehalten.

## Registernummer und rechtliche Angaben des Hauses (BT-30, BT-33)

Unter **Konfiguration → Haus** stehen zwei Felder, die nur von Hand gefüllt
werden. Aus OPERA wird dafür nichts gelesen. Bleiben sie leer, fehlen die
beiden Angaben in der XRechnung — so wie bis Version 1.6.

- **Registernummer (BT-30):** nur Registerart und Nummer, etwa `HRB 12345`.
  Erlaubt sind HRA, HRB, GnR (auch GenR geschrieben), GsR, PR und VR, dahinter wahlweise ein
  Buchstabenzusatz des Gerichts (`HRB 12345 B`). Ein Eintrag in anderer
  Form wird beim Speichern abgelehnt. Die Norm selbst schreibt kein Format
  vor; die Prüfung verhindert, dass versehentlich die USt-IdNr. oder ein
  Satz dort landet.
- **Rechtliche Angaben (BT-33):** die Pflichtangaben für Geschäftsbriefe.
  Eine Rechnung ist ein Geschäftsbrief, deshalb gehört hierhin, was je nach
  Rechtsform vorgeschrieben ist:

| Rechtsform | Vorschrift | Angaben in BT-33 (die eigene Registernummer steht in BT-30) |
|---|---|---|
| Einzelkaufmann (e. K.) | § 37a HGB | Firma mit „eingetragener Kaufmann“/„eingetragene Kauffrau“ oder „e. K.“, Ort der Handelsniederlassung, Registergericht |
| OHG, KG, Partnerschaft | § 125 HGB, § 177a HGB, § 7 Abs. 5 PartGG | Rechtsform, Sitz, Registergericht. Ist kein persönlich haftender Gesellschafter eine natürliche Person (GmbH & Co. KG, UG & Co. KG): für jeden zusätzlich Firma, Rechtsform, Sitz, Registergericht, **dessen** Registernummer und die übrigen Angaben nach § 35a GmbHG bzw. § 80 AktG |
| GmbH, UG (haftungsbeschränkt) | § 35a GmbHG | Rechtsform, Sitz, Registergericht, alle Geschäftsführer, ggf. Vorsitz des Aufsichtsrats |
| AG | § 80 AktG | Rechtsform, Sitz, Registergericht, alle Vorstandsmitglieder (Vorsitz kennzeichnen), Vorsitz des Aufsichtsrats |
| Genossenschaft (eG) | § 25a GenG | Rechtsform, Sitz, Registergericht, alle Vorstandsmitglieder, ggf. Vorsitz des Aufsichtsrats |

Für andere Rechtsformen (eingetragene GbR, Verein) gelten eigene Regeln —
im Zweifel die Steuerberatung fragen.

Beispiel für eine GmbH & Co. KG: `Muster Hotel GmbH & Co. KG; Sitz: Musterstadt; Amtsgericht Musterstadt; persönlich haftende Gesellschafterin: Muster Verwaltungs GmbH; deren Sitz: Musterstadt; deren Registergericht: Amtsgericht Musterstadt HRB 4711; deren Geschäftsführerin: Erika Muster`.

Beispiel: `Muster Hotelbetriebs GmbH; Sitz: Musterstadt; Amtsgericht Musterstadt; Geschäftsführer: Erika Muster, Max Muster`.
Eine Zeile, Angaben mit „; “ getrennt, höchstens 500 Zeichen.

**Die Firma selbst:** Als Verkäufer (BT-27) steht in der Rechnung der
„Legal Owner“ des Resorts aus OPERA. Ist er dort nicht gepflegt, steht nur
der Hotelname darin — dann gehört die volle Firma mit Rechtsform an den
Anfang der rechtlichen Angaben, wie im Beispiel. Die USt-IdNr. (BT-31)
steht schon in der Rechnung und muss nicht wiederholt werden.

## Name und USt-IdNr. des Käufers

**Firmenname (BT-44/BT-45).** Die zweite und dritte Namenszeile des
Firmenprofils (`NAME2`, `NAME3`) gehören zum Namen: Ein auf zwei Zeilen
umgebrochener Firmenname oder eine eigens gepflegte Rechtsform („GmbH & Co.
KG“) steht vollständig in der XRechnung — seit 1.5.8 auch auf der Detailseite
(Profil des Empfängers, Firma und Reisebüro der Buchung) und in der
Zahlungsanforderung. Arbeitsliste und Suche zeigen weiter nur die erste
Zeile. Übernommen wird, was am Profil steht,
ohne Filter — steht dort eine Abteilung oder ein Ansprechpartner, gehört das
in OPERA korrigiert. Nicht angehängt wird, was schon im Namen steht, und
nichts, wenn auf dem Beleg eine andere Firma steht als die des Profils.

**Umlaute: Alternate Name.** OPERA führt Namen oft ohne Umlaute („Mueller“).
Die richtige Schreibweise steht dann im **Alternate Name** des Profils. Ist er
gefüllt, gilt er überall, wo die Anwendung Namen liest: Käufername, Gastname,
Arbeitsliste, Suche, Detailseite, Zahlungsanforderung. Für den Käufernamen
nur, wenn der Name auf dem Beleg der Name *dieses* Profils ist. Abschalten
lässt sich das unter Konfiguration → „Leitweg-ID und Käuferreferenz“ →
„Alternate Name aus OPERA verwenden“, etwa wenn ein Haus das Feld für eine
andere Schrift nutzt.

**Name nur einmal: Handelsname (BT-45) abschalten.** Der Käufername steht in
der XRechnung zweimal: als rechtlicher Name (BT-44, `RegistrationName`,
Pflicht) und als Handelsname (BT-45, `PartyName`, optional). Bemängeln
Empfänger den doppelten Namen, lässt sich BT-45 unter Konfiguration →
„Leitweg-ID und Käuferreferenz“ → „Handelsnamen des Käufers (BT-45) in die
XRechnung schreiben“ ausschalten. Der Name steht dann nur noch in BT-44; der
Gast als Leistungsempfänger bleibt.

**USt-IdNr. des Käufers (BT-48).** Ist am Profil des Zahlers das Feld für die
Steuernummer (`TAX1_NO`) gefüllt, steht der Wert als USt-IdNr. in der
XRechnung — aber nur, wenn er mit einer echten Länderkennung beginnt
(`DE123456789`, `ATU…`). Leerzeichen, Punkte und Bindestriche fallen weg. Eine
Steuernummer ohne Länderkennung würde die ganze Rechnung ungültig machen; sie
bleibt draußen, und die Detailseite sagt warum.

---

## Bereits gezahlt und Zahlungsarten

**Bereits gezahlt (BT-113)** ist die Summe der einzelnen Zahlungsbuchungen auf
der Rechnung, dazu die Anzahlungen. Der Zahlbetrag (BT-115) ist der Rest. Bar
und Karte aus dem Rechnungskopf in OPERA bleiben als Gegenprobe; dort fehlen
Überweisung, PayPal oder Paylink, und der Kunde bekäme einen bezahlten Betrag
noch einmal angefordert.

**Zahlungstext (BT-20).** Ist eine Rechnung vollständig bezahlt, steht in den
Zahlungsbedingungen, wann und womit, etwa:

> Rechnung bereits beglichen am 03.12.2026 mit 1.100,00 EUR Visa sowie am
> 04.12.2026 mit 50,50 EUR Bar

oder „Rechnung per Vorauszahlung beglichen # 1400005“ bei einer Anzahlung.
Die Zahlart ist die Bezeichnung des Codes in OPERA ohne Vorsatz der Kasse
(„SumUp - Visa“ wird „Visa“), nie der Buchungstext. Keinen Text gibt es bei
offenem Betrag, Gutschrift, Erstattung oder wenn die Zahlungen nicht zum
gezahlten Betrag passen — lieber keiner als ein falscher.

**Detailseite: „Bezahlt über“.** Dort stehen die Zahlungen mit denselben
Namen wie im Zahlungstext, etwa „Visa (100.00), Bar (20.00)“ — nicht mehr nur
„Karte“. Läuft die Rechnung über den City Ledger, steht wie bisher „City
Ledger … Debitorenkonto, also die Firma“.

**Welche Codes zählen als Zahlung?** Das ist von Haus zu Haus verschieden —
deshalb die Seite **Konfiguration → Zahlungsarten einrichten**, einmal pro Haus:

1. **„In der Datenbank nachsehen“** liest alle Zahlungscodes des Hauses aus
   OPERA, mit der Zahl der Buchungen der letzten 90 Tage. Nur lesend.
2. Ankreuzen, was als Zahlung zählt. **Keine Zahlung** sind City Ledger (das
   ist der offene Betrag), der Übertrag einer Anzahlung und Korrekturen.
   Codes, die OPERA selbst so führt, zeigt die Spalte „OPERA-Parameter“; sie
   sind nicht vorgekreuzt. **Loyalty-Punkte** (etwa „Loyalty Reward“) entscheidet
   das Haus.
3. Auf Wunsch einen eigenen **Namen** je Code für den Zahlungstext.
4. **„Auswahl übernehmen“** speichern — oder „Auf die Vorgabe zurücksetzen“.

Solange das nicht geschehen ist, zeigen Übersicht und Konfiguration einen
Hinweis, und es gilt eine Vorgabe. Sie erkennt City Ledger und den Übertrag
der Anzahlung an OPERA selbst, unabhängig von der Codenummer; andere
hauseigene Codes (etwa „Advanced Deposit“) kann sie nicht kennen.

**Neue Codes.** Beim Speichern merkt sich die Anwendung alle gezeigten Codes.
Legt das Haus später einen neuen an — ein neues Kartenterminal, eine neue
Zahlart — und steht er auf einer Rechnung, versendet die Automatik diese nicht,
sondern legt sie in die Prüfung. Dann die Seite öffnen, nachsehen, den Code
einordnen, speichern und die Rechnung freigeben.

**Sicherung.** Ergeben Zahlungen plus City Ledger mehr als den
Rechnungsbetrag, zählt vermutlich ein Code als Zahlung, der keine ist. Dann
gilt Bar + Karte aus dem Kopf, es gibt keinen Zahlungstext, die Detailseite
sagt warum, und die Automatik hält die Rechnung an.

---

## Wie die Positionen auf der Rechnung stehen

Entschieden von der Buchhaltung am 14.09.2026: **zwei Arten**, eine für
Einzelrechnungen und eine für Gruppen. Bei Gruppen stehen **Gastname und
Zimmernummer** an jeder Position.

**Einzelrechnung — zusammengefasst nach Leistung und Preis**

    Übernachtung      5 × 216,09
    Frühstück         5 ×  25,00
    Parken            1 ×  30,00

Der Gast steht bei dieser Art oben auf der Rechnung, in der Gastzeile.

**Gruppe — je Gast und Zimmer**

    Zi. 214 · Musterfrau, Lena    Übernachtung   5 × 216,09   30.08.–04.09.
    Zi. 214 · Musterfrau, Lena    Frühstück      5 ×  25,00   30.08.–04.09.
    Zi. 215 · Beispiel, Max        Übernachtung   2 × 189,00   28.08.–06.09.

Zimmer und Name stehen in der Bemerkung der Position, der Aufenthalt im
Zeitraum der Position. Sortiert wird nach Zimmer.

**Das Supplement-Feld aus OPERA steht mit auf der Rechnung.** Was jemand in
der Buchungsmaske ins Feld „Supplement" schreibt, erscheint als Bemerkung an
der Position — vollständig und unverändert, genau wie auf der gedruckten
Rechnung:

    Conference Center technische Ausstattung   1 × 230,00
    Beamer Raum Lissabon / Muster Pharma GmbH

Bei einer Gruppenrechnung steht es hinter Zimmer und Name, durch „ · "
getrennt. Das betrifft vor allem Tagungsrechnungen; bei Übernachtungen ist
das Feld meist leer, und dann steht dort auch nichts.

Zwei Dinge, die man dazu wissen sollte:

- **Was im Supplement steht, liest der Kunde.** Es geht unverändert hinaus.
  Ein interner Vermerk gehört deshalb nicht dorthin, sondern in ein Feld, das
  nicht auf der Rechnung erscheint.
- **Steht dort der Name eines Veranstalters** („… / Muster Pharma GmbH") und
  trägt ein Sammelbeleg mehrere verschiedene, dann sieht der Empfänger die
  anderen. Das ist auf der gedruckten Rechnung nicht anders — wer es nicht
  will, muss es beim Erfassen der Buchung anders schreiben.

**Welche Art gilt, schlägt die Anwendung selbst vor.** Gehören die Buchungen zu
mehr als einer Reservierung, ist es eine Gruppe. Sonst ist es eine
Einzelrechnung. Gruppe gilt auch dann, wenn an den Buchungen ein Gast hängt,
oben auf der Rechnung aber keiner steht, weil der Name sonst nirgends
auftauchen würde.

**Ändern lässt sich die Art auf der Detailseite**, über der Tabelle
„Positionen". Dort steht auch, warum die Anwendung ihre Art gewählt hat und
aus wie vielen Buchungen die Positionen entstanden sind. Die Tabelle zeigt
danach genau das, was hinausgeht. Zur Auswahl steht zusätzlich **„Jede Buchung
einzeln"**, die Darstellung vor dem 14.09. Sie ist ein Rückweg, keine
Vorbelegung.

Was zusammengefasst wird und was nicht:

- **Nur gleicher Preis.** Zwei Nächte zu 189,00 und drei zu 216,09 werden zwei
  Positionen. Die Prüfregel rechnet Menge mal Preis nach, und ein
  Durchschnittspreis geht dabei nicht auf.
- **Nur gleicher Steuersatz** und gleicher Umsatzcode.
- **Buchung und Storno heben sich auf.** Eine Minibar, die gebucht und wieder
  storniert wurde, steht gar nicht mehr auf der Rechnung.
- **Die Beträge ändern sich um keinen Cent.** Steuergruppen, Gesamtbetrag und
  Zahlbetrag sind in allen Darstellungen gleich.

Eine **versendete** Rechnung ändert sich durch eine andere Wahl nicht. Es gilt
die abgelegte Fassung. Die Detailseite rechnet die Tabelle trotzdem neu und
sagt das dazu.

**Umschalten darf nur, wer auch versenden darf** (Rollen „bearbeiten“ und „verwalten“). Dasselbe
gilt seit dem 14.09. für die Käuferreferenz.

Unter „je Gast und Zimmer“ steht bei einem **Zimmerwechsel** je Zimmer eine
eigene Position. **Rabatte** erscheinen als Abschlag und nennen Zimmer und
Gast. Der Zeitraum an der Position sind die **berechneten Tage**, nicht der
ganze Aufenthalt der Reservierung. Bei einer Gruppe nennt die Rechnung oben
keinen einzelnen Gast mehr — die Namen stehen an den Positionen.

**Solange die Zuordnung der Buchungen zu den Gästen nicht an echten Daten
bestätigt ist**, verschickt die Automatik eine Rechnung in dieser Darstellung
nicht von selbst, sondern legt sie in die Prüfung. Von Hand geht sie
jederzeit.

In der Konfiguration legt `property.positionen` die Vorbelegung fest:
`automatisch` (Vorgabe), oder fest `B`, `C` bzw. `A`.

## Anzahlungen

Eine Anzahlung ist in OPERA ein eigener Beleg auf dem Folio des Aufenthalts.
Er geht selbst als **Anzahlungsrechnung** hinaus (Typ 380 mit Vermerk). Die Rechnung, die
die Anzahlung verrechnet — die Schlussrechnung oder auch eine Vorausrechnung —,
**setzt sie mit ihrer Steuer ab**: als Abzug je Steuersatz („Abzüglich
Anzahlungsrechnung … vom …“) und mit Verweis auf den Anzahlungsbeleg (BG-3). Die
Rechnung weist damit nur noch die Steuer auf den Rest aus, wie OPERA auf dem
Papier — so verlangt es § 14 Abs. 5 UStG, wenn über die Anzahlung eine Rechnung
mit Steuer ergangen ist. Lässt sich die Steueraufteilung des Anzahlungsbelegs
nicht lesen, hält die Vorprüfung die Rechnung an. Abgezogen wird genau der Teil, den OPERA dieser
Rechnung angerechnet hat — der Unterschied zwischen ihren Positionen und ihrem
Betrag in OPERA.

Das ist wichtig, wenn auf einem Folio **mehrere Schlussrechnungen** liegen,
etwa eine Hauptrechnung und eine kleine Nebenrechnung für Minibar oder Parken.
OPERA rechnet die Anzahlung nur einer davon an; nur diese trägt sie in der
XRechnung. Die andere geht ohne Anzahlung hinaus, mit ihrem eigenen Betrag.

Deckt die Anzahlung alles, steht am Ende **0,00**; ist sie höher als das, was
angefallen ist, wird der Betrag **negativ** — der Kunde hat ein Guthaben. Beides
sind gewöhnliche Schlussrechnungen (Typ 380): volle Leistung, Abzug der
Anzahlung mit Steuer, Zahlbetrag 0,00 bzw. negativ. Sie gehen hinaus wie jede
andere Rechnung, sofern der Abzug zum Rechnungskopf in OPERA passt. Ein Beleg
über 0,00 oder darunter **ohne** Anzahlung bleibt angehalten.

**Verrechnungsbeleg.** Bei Gruppen legt OPERA die Leistungen oft auf ein
Sammelfolio und rechnet sie dort voll ab, ohne Abzug. Auf dem Folio der
Anzahlungen entsteht dann ein eigener Beleg ohne Leistung, der nur die
Anzahlungen verrechnet und als Guthaben aufs Debitorenkonto bucht. Er geht als
**Gutschrift** (Typ 381) hinaus: je Anzahlung und Steuersatz eine Position
„Verrechnung Anzahlungsrechnung … vom …“, mit Verweis auf die
Anzahlungsrechnungen. Erkannt wird er daran, dass seine Positionen zusammen
0,00 ergeben und sein Betrag genau minus den Anzahlungen ist; geprüft wird er
Steuertopf für Steuertopf gegen den Rechnungskopf in OPERA.

**Reihenfolge.** Eine Rechnung, die eine Anzahlung abzieht oder verrechnet,
geht nicht vor deren Anzahlungsrechnung hinaus: Die Automatik wartet und
versucht es stündlich wieder („Wartet auf die zugehörige
Anzahlungsrechnung“). Ist die Anzahlungsrechnung zurückgelegt, kommt die
Rechnung in die Sichtprüfung. Von Hand lässt sie sich jederzeit senden.

### Zahlungsanforderung für eine Anzahlung

Eine Anzahlung **vor** der Zahlung anfordern: oben im Menü **„Zahlungsanforderung“**. Es
entsteht ein PDF, das per Mail an den Kunden geht. **Es ist keine Rechnung** und weist
keine Umsatzsteuer aus. Die Rechnung über die Anzahlung kommt nach dem Zahlungseingang:
Bucht das Haus die Zahlung in OPERA als Anzahlung, legt OPERA einen Anzahlungsbeleg an.
Die Anwendung schickt ihn wie gewohnt als Anzahlungsrechnung (XRechnung, mit Steuer)
hinaus, und die Schlussrechnung zieht ihn ab. So steht die Steuer auf genau einer
Rechnung.

**Ablauf in drei Schritten:**

1. **Kunde suchen.** Den Anfang des Namens eingeben: bei Firmen den Firmennamen, bei
   Personen den Nachnamen. Gesucht wird in den Profilen in OPERA. Angezeigt werden
   höchstens 50 Treffer, sortiert nach Namen. Inaktive Profile und Ansprechpartner einer
   Firma erscheinen nicht. Wer nicht dabei ist, mit mehr Buchstaben suchen.
2. **Angaben eintragen:**
   - **Betrag brutto** auf Leistungen mit 7 % und mit 19 %. Ein Feld darf leer bleiben.
   - **Grund**, zum Beispiel die Veranstaltung mit Datum.
   - **Zahlbar bis**, vorbelegt mit dem Zahlungsziel aus der Konfiguration.
   - Wahlweise der **Leistungszeitraum** und die **Referenz des Kunden**.
   - **Empfänger:** eine Adresse aus dem Profil oder eine eigene.
3. **Prüfen.** Die Seite zeigt die Zusammenfassung mit der voraussichtlichen Nummer.
   „PDF ansehen“ öffnet das PDF, ohne eine Nummer zu vergeben. **„Ablegen und senden“** und **„Nur ablegen“** gibt es für
   die Rollen „bearbeiten“ und „verwalten“.

**Auf dem PDF steht:**
- Absender, Anschrift und Bankverbindung aus OPERA und der Konfiguration.
- Die Anschrift des Kunden, Nummer, Datum, Kundennummer und Referenz.
- Der Grund und je Steuersatz der Betrag, darunter „Zu zahlen“.
- Zahlungsziel, Konto und Verwendungszweck.
- Unten der Satz: „Dies ist keine Rechnung. Die Umsatzsteuer wird hier nicht
  ausgewiesen. Nach Zahlungseingang erhalten Sie eine Anzahlungsrechnung mit
  ausgewiesener Umsatzsteuer; sie wird mit der späteren Rechnung verrechnet.“
- Darunter **„Angaben für Ihre Rechnung“**: Felder, die der Kunde direkt im PDF
  ausfüllt (Acrobat, Vorschau auf dem Mac) oder ausgedruckt von Hand.
  - Exakte Firmierung, wie im Handelsregister. Vorbelegt mit der Firmierung am
    Firmenprofil, damit der Kunde sie nur prüft.
  - USt-IdNr.
  - E-Mail-Adresse für die Rechnung, etwa die seiner Buchhaltung.
  - Bestell- oder Referenznummer, bei Behörden die Leitweg-ID. Vorbelegt mit
    „Ihre Referenz“, falls eingetragen.
  - Sonstige Hinweise für die Buchhaltung, etwa abweichende Rechnungsanschrift
    oder Kostenstelle.

  Der Kunde schickt das ausgefüllte PDF zurück oder antwortet auf die Mail.
  **Die Anwendung liest die Antwort nicht ein** und schreibt nichts in OPERA.
  Was zurückkommt, gehört von Hand nach OPERA, und zwar **vor der Buchung der
  Anzahlung**, denn der Anzahlungsbeleg lautet auf das Profil, das dann am Folio
  steht:
  - Firmierung, USt-IdNr. und Mailadresse an das Firmenprofil
  - die Referenz in das Reservierungsfeld für die Käuferreferenz („XRechnung“),
    vor dem Check-out
  - Hinweise je nach Inhalt

  Abschalten lässt sich der Abschnitt unter „Vorlage anpassen“.

**Logo, Texte, Anordnung und Nummernkreis anpassen** (nur Verwalter): auf der Seite oben
**„Vorlage anpassen“**.
- **Logo:** PNG oder JPG bis 2 MB, auch mit transparentem Hintergrund. Es steht rechts
  oben, höchstens 60 × 22 mm.
- **Texte:** Titel, Einleitung vor den Beträgen, Satz vor der Bankverbindung, Hinweis
  im Kasten, Schlusstext (etwa die Grußformel), weitere Zeilen der Fußzeile (etwa
  Handelsregister und Geschäftsführung), Überschrift und Text der „Angaben für Ihre
  Rechnung“, dazu Betreff und Text der Mail.
- **Angaben für Ihre Rechnung:** ein- oder ausschalten. Die Felder selbst sind fest.
  Eine vor diesem Stand gespeicherte Vorlage behält ihren Mailtext; der Satz, der auf
  die Angaben hinweist, steht nur in der Vorgabe und gehört dort von Hand ergänzt.
- **Anordnung:**
  - Logo links, mittig oder rechts oben, mit Größe und Abstand.
  - Hausname links, mittig oder rechts; auf der Seite des Logos rückt er darunter.
  - Anschrift links oder rechts, Nummer und Datum auf der anderen Seite, mit Abstand von
    oben, etwa passend zum Fenster im Umschlag.
  - Je Textbaustein Ausrichtung und Schriftgröße.
  - Reihenfolge und Abstand der Blöcke Beträge, Bankverbindung, Hinweis, Schlusstext und
    Angaben für die Rechnung (Vorgabe: zuletzt, wie ein Rückantwortteil).
- **Nummernkreis:** Muster mit `{jahr}` und `{nr}`, Stellen der laufenden Nummer, jedes
  Jahr neu oder fortlaufend, nächste Nummer.
- **Platzhalter** in geschweiften Klammern setzen Werte ein: `{nummer}`, `{datum}`,
  `{faellig}`, `{betrag}`, `{kunde}`, `{kundennummer}`, `{grund}`, `{absender}`. Die
  Seite listet sie auf.
- **„Muster-PDF ansehen“** zeigt die Texte aus dem Formular mit einem erfundenen Kunden,
  ohne zu speichern.
- **Der Hinweis muss „keine Rechnung“ enthalten.** Sonst wird nicht gespeichert, denn
  ohne diesen Satz kann das Schreiben als Rechnung gelten.
- **Eine Seite:** Ist der Text zu lang, meldet die Anwendung das, statt eine zweite
  Seite anzufangen.
- **Ablage:** Logo und Texte liegen im Bestand und überstehen jede Aktualisierung.

Sonderzeichen außerhalb der westeuropäischen Schrift erscheinen im PDF vereinfacht,
etwa „Lódz“ statt „Łódź“, und „EUR“ statt „€“.

**Die Nummer vergibt der Nummernkreis beim Senden**, fortlaufend und ohne Zutun, etwa
ZA-2026-0001, ZA-2026-0002 … Zwei gleichzeitige Sendungen bekommen nie dieselbe Nummer.
Scheitert der Mailversand, ist die Nummer wieder frei, und der Kreis bekommt keine
Lücke. Muster, Stellen und ob jedes Jahr neu bei 1 begonnen wird, stellt ein Verwalter
unter „Vorlage anpassen“ ein. Dort lässt sich auch die nächste Nummer setzen, etwa um an
eine bisherige Zählung anzuschließen. Schon vergebene Nummern werden übersprungen. Die Zahlungsanforderungen liegen
im Archivordner unter `zahlungsanforderungen/` und stehen unten auf der Seite, mit dem
PDF. Im Testlauf wird geprüft, aber nichts abgelegt und nichts versendet.

> **Wichtig nach dem Zahlungseingang:** Die Zahlung in OPERA als **Anzahlung** buchen.
> Nur dann entsteht die Anzahlungsrechnung, die der Kunde für seine Vorsteuer braucht,
> und nur dann zieht die Schlussrechnung die Anzahlung ab.

## Gutschriften

Ein Beleg, dessen Positionen zusammen negativ sind und dem keine Anzahlung
angerechnet ist, ist eine **Gutschrift** — meist die Stornierung oder
Teilstornierung einer Rechnung. Die Anwendung schickt sie als **Gutschrift
(Typ 381)**: mit positiven Beträgen, wie es die Norm verlangt, und mit eigenem
Betreff und Text in der Mail.

**Jede Gutschrift geht zuerst in die Sichtprüfung.** Auf der Detailseite steht
oben, ob die **berichtigte Rechnung** erkannt wurde:

| Hinweis | Was er heißt |
|---|---|
| *Gutschrift zur Rechnung … vom …* | An derselben Reservierung gibt es genau eine Rechnung mit dem entgegengesetzten Betrag. Sie steht als Rechnungsbezug in der Gutschrift |
| *ohne erkennbare Ursprungsrechnung* | Keine passende Rechnung — etwa bei einer Teilgutschrift über einen anderen Betrag. Die Gutschrift geht ohne Rechnungsbezug hinaus |
| *mehrere Rechnungen kommen in Frage* | Zwei gleich hohe Rechnungen an derselben Reservierung. Geraten wird nicht; die Gutschrift geht ohne Rechnungsbezug hinaus |

OPERA selbst führt keinen Verweis von der Gutschrift auf die Rechnung; die
Anwendung kann ihn nur aus Reservierung und Betrag erschließen. Das gelingt bei
vollständigen Stornos, bei Teilgutschriften nicht. Technisch ist eine
Gutschrift ohne Rechnungsbezug gültig. Ob sie steuerlich genügt (eine
Berichtigung muss sich eindeutig auf die berichtigte Rechnung beziehen), klärt
das Haus mit seiner Steuerberatung — im Zweifel die Nummer der Ursprungsrechnung
dem Kunden mitteilen.

Sind die Positionen negativ **und** ist zugleich eine Anzahlung angerechnet,
lässt sich das nicht sauber abbilden; die Vorprüfung hält den Beleg an.

## Microsoft 365: Anmeldung mit OAuth

Microsoft schaltet für Exchange Online die Anmeldung mit Benutzername und
Passwort am Mailserver ab: standardmäßig ab Ende Dezember 2026 (ein Admin kann
sie vorerst wieder einschalten), endgültig zu einem Termin, den Microsoft 2027
bekanntgibt. Wer über `smtp.office365.com` versendet, stellt deshalb auf
**OAuth** um. Wer über einen eigenen Mailserver oder eine Weiterleitung
versendet, ist nicht betroffen und ändert nichts.

**Ohne Umstellung bleibt alles, wie es ist.** Die Vorgabe ist „Benutzer und
Passwort“; eine Aktualisierung ändert daran nichts.

Versendet wird weiter per SMTP — mit denselben Blindkopien, derselben Liste
erlaubter Empfänger und derselben Meldung, wenn der Server eine Adresse
ablehnt. Nur die Anmeldung wechselt: Die Anwendung holt sich bei Microsoft ein
Zugriffstoken (gültig etwa eine Stunde, wird gemerkt) und meldet sich damit am
Postfach an.

**Einrichten in Microsoft 365 (einmal, durch den Admin):**

1. **Entra ID → App-Registrierungen → Neue Registrierung**, Name etwa
   „OPERA XRechnung“, nur dieses Verzeichnis. Notieren: **Anwendungs-ID
   (Client-ID)** und **Verzeichnis-ID (Mandanten-ID)**.
2. **Zertifikate & Geheimnisse → Neuer geheimer Clientschlüssel.** Den
   **Wert** notieren (nicht die ID) — er ist nur jetzt sichtbar. Das
   Ablaufdatum in den Kalender eintragen: Danach scheitert der Versand.
3. **API-Berechtigungen → Berechtigung hinzufügen → Von meiner Organisation
   verwendete APIs → „Office 365 Exchange Online“ → Anwendungsberechtigungen →
   `SMTP.SendAsApp`**, dann **Administratorzustimmung erteilen**.
4. In der **Exchange Online PowerShell** die Anwendung als Dienstprinzipal
   bekannt machen und ihr genau ein Postfach geben. Die Objekt-ID ist die der
   **Unternehmensanwendung** (Entra ID → Unternehmensanwendungen), nicht die
   der App-Registrierung:

   ```powershell
   Connect-ExchangeOnline
   New-ServicePrincipal -AppId <Anwendungs-ID> -ObjectId <Objekt-ID der Unternehmensanwendung>
   Add-MailboxPermission -Identity rechnung@ihr-hotel.de -User <Objekt-ID der Unternehmensanwendung> -AccessRights FullAccess
   Set-CASMailbox -Identity rechnung@ihr-hotel.de -SmtpClientAuthenticationDisabled $false
   ```

   Die letzte Zeile ist nötig: Auch mit OAuth läuft der Versand über SMTP AUTH,
   und das muss für dieses Postfach eingeschaltet sein. Die Anwendung darf
   damit nur aus diesem einen Postfach senden.

**Einrichten in der Anwendung:** Konfiguration → Mailversand:

| Feld | Eintrag |
|---|---|
| SMTP-Server, Port, Verschlüsselung | `smtp.office365.com`, `587`, `starttls` |
| Benutzer | das Postfach aus Schritt 4, z. B. `rechnung@ihr-hotel.de` |
| Absender | dasselbe Postfach (eine andere Adresse braucht zusätzlich „Senden als“) |
| Anmeldung am Mailserver | **Microsoft 365 (OAuth)** |
| Mandant, Anwendungs-ID, Geheimnis | aus Schritt 1 und 2 |

Speichern, dann **„Testmail senden“**. Die Seite speichert die Umstellung nur,
wenn alle drei OAuth-Felder ausgefüllt und gültig aufgebaut sind und als Server
`smtp.office365.com` mit starttls eingetragen ist — ein halb eingerichtetes
OAuth legt den Versand also nicht still. Das Token geht nur an Microsoft 365,
nie an einen anderen Mailserver.

**Netz:** Die Anwendung braucht ausgehend HTTPS (Port 443) zu
`login.microsoftonline.com` und wie bisher Port 587 zu `smtp.office365.com`.

**Wenn die Testmail scheitert**, sagt die Meldung, an welcher Stelle:

| Meldung | Ursache |
|---|---|
| „… nicht vollständig eingerichtet …“ | ein Feld fehlt oder ist falsch aufgebaut |
| „Microsoft 365 hat kein Token ausgestellt … AADSTS7000215“ | falsches Geheimnis — der Wert, nicht die ID |
| „… AADSTS7000222“ | Geheimnis abgelaufen — neues anlegen und eintragen |
| „… AADSTS700016“ / „AADSTS90002“ | Anwendungs-ID oder Mandant falsch |
| „login.microsoftonline.com ist nicht erreichbar“ | Firewall oder Proxy lässt HTTPS dorthin nicht durch |
| „Microsoft 365 hat die Anmeldung am Postfach … abgelehnt (535 …)“ | das Token ist gültig, aber Schritt 3 (Zustimmung) oder 4 fehlt, oder SMTP AUTH ist am Postfach aus |
| „SMTP-Server … ist nicht Microsoft 365“ | als SMTP-Server steht nicht `smtp.office365.com`, oft noch der alte Mailserver. Das Token geht nur an Microsoft 365, sonst könnte der fremde Server es benutzen |
| „Microsoft 365 nimmt die Anmeldung mit OAuth nicht an (504 …)“ | SMTP AUTH ist für die Organisation oder das Postfach abgeschaltet |

**Zurück** geht es jederzeit: Anmeldung wieder auf „Benutzer und Passwort“
stellen und speichern. Das Passwort bleibt dafür gespeichert. Der Benutzer
steht aber auf der Postfachadresse, die für OAuth eingetragen wurde — war der
alte Anmeldename ein anderer, ihn wieder eintragen.

## Versandadresse aus OPERA-Feldern

Welche Adresse eine Rechnung bekommt, lässt sich in OPERA festlegen, mit je einem
benutzerdefinierten Feld (`UDFC…`) an der **Profilkartei** und in der
**Reservierungsmaske**. Eingestellt werden die beiden Feldnamen unter
**Konfiguration → „Versandadresse aus OPERA-Feldern“**.

Ist mindestens eines der Felder eingestellt, gilt:

1. **Mailfeld an der Reservierung.** Steht dort eine Adresse, geht die Rechnung
   dorthin. Es **hat Vorrang** vor dem Profil: Was für diesen Aufenthalt
   eingetragen ist, schlägt die Adresse, die für alle Rechnungen der Firma gilt.
2. Sonst das **Mailfeld am Profil** des Rechnungsempfängers, bei einer
   Firmenrechnung also an der Firmenkartei.
3. **Sind beide leer, wählt die Anwendung nicht selbst.** Die Rechnung geht zur
   Sichtprüfung („In den Mailfeldern steht keine Versandadresse“). Auf der
   Detailseite stehen dann alle Adressen aus den Profilen zur Auswahl: die Mailfelder, die Adressen
   an Profil, Rechnungsanschrift und Debitorenkonto, und die des Gastes an der
   Reservierung, gekennzeichnet als „Gast“.

Ein Feld mit mehreren Adressen oder einem Tippfehler zählt nicht als leer. Die
Rechnung geht dann zur Sichtprüfung mit dem Hinweis, was im Feld steht. Wird ein
Feld später gefüllt, holt das nächste Einlesen die Rechnung aus der Sichtprüfung,
sofern kein anderer Grund sie dort hält.

Sind keine Felder eingestellt, bleibt es bei der automatischen Auswahl wie bisher:
Debitorenkonto, dann die primäre Adresse des Zahlers.

## Profile ohne E-Mail-Adresse

Eine XRechnung braucht die elektronische Adresse des Empfängers. Das ist ein
Pflichtfeld der Norm, keine Einstellung: Fehlt sie am Profil, an der
Rechnungsanschrift und am Debitorenkonto, lässt sich die Rechnung nicht
versenden. Sie bleibt sichtbar in der Sichtprüfung liegen, mit genau diesem
Grund — sie verschwindet nicht.

Erfahrungsgemäß betrifft das einen erheblichen Teil der Firmenprofile. Das
lässt sich nicht im Programm lösen, sondern nur in OPERA pflegen.

Damit das nicht Rechnung für Rechnung geschieht, steht in der Übersicht der
Knopf **„… ohne Adresse"**. Er lädt eine Tabelle für Excel, gebündelt nach
Profil: Ein Profil trägt oft mehrere Rechnungen, und eine gepflegte Adresse
erledigt sie alle auf einmal.

| Spalte | Bedeutung |
|---|---|
| Kunde | Name des Profils, so wie er auf der Rechnung steht |
| Rechnungen | wie viele Rechnungen an diesem Profil hängen |
| Nummern | die Rechnungsnummern zum Nachschlagen in OPERA |
| ältestes Datum | wie lange der Fall schon liegt |
| Summe brutto | wie viel Umsatz betroffen ist |

Sortiert ist nach Anzahl — oben steht, wo die Pflege die meisten Fälle auf
einmal erledigt. Der Schwanz ist allerdings lang: Etwa zwei Drittel der
Profile hängen an genau einer Rechnung. Wer stattdessen nach Umsatz vorgehen
will, sortiert die Tabelle in Excel nach „Summe brutto" — die größte
Einzelposition kann durchaus die Hälfte des offenen Volumens ausmachen und in
der Reihenfolge nach Anzahl weit unten stehen.

Steht in der Spalte „Kunde" nichts, trug schon der Beleg keinen Firmennamen;
die Anwendung schlägt dann den Namen am Profil nach.

Ist die Adresse in OPERA eingetragen, genügt ein erneutes Einlesen. Der Knopf
verschwindet, sobald nichts mehr zu pflegen ist.

Für einen Einzelfall lässt sich die Adresse auch direkt in der Rechnung
eintragen. Das hilft dieser einen Rechnung — die nächste desselben Kunden
steht wieder ohne da, solange das Profil leer bleibt.

## Versendete Rechnungen bleiben, wie sie sind

Sobald eine Rechnung versendet ist, wird ihr XML **nicht mehr neu erzeugt** —
weder beim Ansehen noch beim Klick auf einen Knopf. Angezeigt wird stattdessen
die archivierte Fassung: genau das, was der Kunde bekommen hat.

Das ist wichtiger, als es klingt. Ohne diese Sperre stünde nach einem
beiläufigen Klick etwas anderes in der Ablage als beim Kunden — und niemand
könnte es sehen. Genau in dem Moment, in dem der Kunde nachfragt, sähe man die
falsche Datei.

Eine versendete Rechnung hat auf der Detailseite deshalb zwei Ansichten:

- **„Versendete Fassung ansehen"** zeigt, was der Kunde bekommen hat.
- **„Heutigen Stand aus OPERA ansehen"** baut die Rechnung neu aus dem, was
  heute in OPERA steht, etwa nach einer nachgetragenen Referenz. Abgelegt oder
  versendet wird dabei nichts.

Der Knopf **„Heutigen Stand ablegen (nicht versenden)"** legt diesen Stand mit
einer Rückfrage als Datei ab. Auch er schickt nichts an den Kunden, und die
versendete Fassung bleibt im Archiv. Soll der Kunde den neuen Inhalt bekommen,
braucht es eine Korrektur.

## Aufgaben nach dem Versand

Einmal am Tag, nach dem Tagesabschluss (ab 5 Uhr, beim ersten Durchlauf der
Automatik), prüft die Anwendung die Rechnungen der letzten drei Tage, die schon
beim Kunden sind, gegen OPERA. Zwei Dinge können sich dort danach noch ändern:

| Befund | Was zu tun ist |
|---|---|
| **In OPERA storniert** | Der Kunde hat eine Rechnung, die es nicht mehr gibt. Er braucht eine **Stornorechnung** (siehe unten). Meist hat OPERA sofort einen Ersatzbeleg ausgegeben; der Hinweis nennt ihn, wenn er am selben Folio mit demselben Betrag steht. Der Ersatzbeleg geht als neue Rechnung ganz normal hinaus |
| **Rechnungsempfänger geändert** | Profil oder Zahler wurden in OPERA umgestellt. Prüfen, ob die XRechnung an den Richtigen ging |

Befunde stehen oben auf der Rechnungsliste als **Aufgaben nach dem Versand**
und auf der Detailseite der Rechnung. Ist die Sache erledigt, dort **„Als
erledigt markieren“** — die Aufgabe verschwindet aus der Liste, der Befund
bleibt an der Rechnung stehen. Mit **„Versendete jetzt nachprüfen“** läuft die
Prüfung sofort.

Beträge und Positionen einer versendeten Rechnung muss niemand vergleichen:
An einer ausgegebenen, gültigen Rechnung ändert OPERA sie nicht.

### Stornorechnung senden

Bei einem Storno-Befund steht auf der Detailseite der Rechnung der Knopf
**„Stornorechnung senden an …“**. Die Stornorechnung entsteht aus der
versendeten Fassung im Archiv, also genau aus dem, was der Kunde bekommen hat:

- **Nummer:** Rechnungsnummer mit „-S“, z. B. 1400004-S.
- **Inhalt:** dieselben Positionen, Beträge und Steuern, als Gutschrift
  (Typ 381) mit Verweis auf die stornierte Rechnung und dem Vermerk, dass sie
  vollständig aufgehoben ist.
- **Empfänger:** dieselbe Adresse wie die Rechnung, mit denselben
  Blindkopien. Abgelegt wird sie im Archiv als `<Nummer>-S.xml`.

Mit **„Ansehen“** lässt sie sich vorher anzeigen. Beim Senden prüft KoSIT sie
wie jede Rechnung; mit Befund geht sie nicht hinaus. Die Automatik schickt nie
eine Stornorechnung — es ist immer ein Klick. Danach ist die Aufgabe erledigt.
Im Testlauf wird nur geprüft, nicht gesendet.

Eine Rechnung, die selbst eine Gutschrift ist, bekommt keine Stornorechnung —
das ist von Hand zu klären.

## Wenn eine Rechnung nicht durchgeht

In der Zeile steht rot, woran es liegt.

| Meldung | Was dahintersteckt |
|---|---|
| **BR-CO-10 / BR-S-08** | Positionen und Summe passen nicht zusammen — meist ein Sonderfall in OPERA. Nicht selbst korrigieren, sondern melden |
| **Folio-Klammer** | Positionen, Rechnungskopf und Anzahlungen ergeben zusammen keinen stimmigen Betrag |
| **BR-DE-15** | Leitweg-ID fehlt |
| **BT-31 / BG-17** | USt-IdNr. oder IBAN fehlen in den Einstellungen |
| **BR-DE-6 / BR-DE-7** | Telefon oder E-Mail des Hauses fehlen in den Einstellungen — beides ist Pflicht |
| **Der Beleg hat in OPERA den Status …** | Die Rechnung wurde in OPERA storniert. Nicht versenden, zurücklegen |
| **interne Umbuchung** | Kein Beleg, der als Rechnung hinausgeht. Zurücklegen |
| **Belegart „COPY OF INVOICE“** | Trotz des Namens keine Kopie, sondern eine eigene Anzahlungsrechnung mit eigener Zahlung. Betrag und Zahlung in OPERA ansehen, dann freigeben |
| **Versand begonnen, Ergebnis nicht bestätigt** | Der Versand brach unklar ab. Sehen Sie im Postfach der Blindkopie nach, ob die Mail hinausging, und halten Sie es auf der Detailseite fest: **„Ja — als versendet vermerken"** oder **„Nein — nichts ging hinaus"**. Erst danach ist die Rechnung wieder entscheidbar |
| **Am Empfängerprofil steht keine einzelne gültige Adresse** | In OPERA stehen mehrere Adressen in einem Feld. Auf eine zurückschneiden, dann neu einlesen |
| **Nullbeleg** | Gesamtbetrag 0,00 ohne Anzahlung — gehört nicht in den Versand |
| **Negativer Gesamtbetrag … gehört als Gutschrift (381)** | Negativer Betrag ohne Anzahlung, der nicht als Gutschrift erkannt ist. Nicht automatisch abbildbar — an die Buchhaltung |
| **Wartet auf die zugehörige Anzahlungsrechnung** | Kein Fehler: Die Rechnung geht automatisch hinterher, sobald die Anzahlungsrechnung versendet ist |
| **Verrechnungsbeleg ohne Steueraufteilung im Rechnungskopf** | Ein Beleg, der nur Anzahlungen verrechnet, ohne Steuertöpfe im Kopf. Nicht gegenzuprüfen — in OPERA ansehen |
| **Anzahlung nur teilweise angerechnet** | Der Teil der Anzahlung, den OPERA dieser Rechnung angerechnet hat, passt zu keinem Anzahlungsbeleg. Kam in den geprüften Daten nicht vor — melden |
| **KoSIT: …** | Das offizielle Prüfprogramm beanstandet etwas. Der Text nennt die Regel |
| **steht nicht auf der Liste erlaubter Empfänger** | Sicherheitsnetz — Adresse oder Liste anpassen |

Rechnungen mit Fehler bleiben liegen. Sie gehen weder von Hand noch automatisch
hinaus, bis die Ursache behoben ist.

---

## XRechnung-Version

Erzeugt wird **XRechnung 3.0.2**. Die Version steht auf der
Konfigurationsseite beim Validator. Auf der Detailseite steht, in welcher
Version eine Rechnung erzeugt wurde. XRechnung 4.0 ist noch nicht
veröffentlicht und deshalb nicht wählbar. Kommt sie, lässt sie sich dort
einstellen, sobald Vorlage und Regelwerk eingespielt sind
(docs/03_NORM_UND_TERMINE.md).

## Aktualisierung

Unter **Konfiguration → Aktualisierung**:

Der Zugangstoken für GitHub wird wie die übrigen Passwörter **verschlüsselt
gespeichert** und in der Oberfläche nur als „gesetzt" angezeigt. Für den Betrieb
genügt die Berechtigung *Contents: Read* — schreiben muss die Anwendung nie.

- **„Nach Aktualisierung sehen"** fragt bei GitHub nach und meldet, ob es einen
  neueren Stand gibt. Stimmt der eingetragene Zweig nicht, nennt die Meldung
  den richtigen — Anlagen aus der Anfangszeit tragen teils noch `master`
  statt `main`, und eine bestehende Konfiguration wird von Aktualisierungen
  bewusst nicht überschrieben
- **„Aktualisierung einspielen"** holt ihn und tauscht die Programmdateien aus.
  **Ihre Einstellungen werden dabei nie überschrieben.** Bringt eine neue
  Fassung zusätzliche Einstellungen mit, werden sie beim nächsten Start
  ergänzt — bestehende Werte bleiben, wie sie sind, auch wenn sie von der
  Vorgabe abweichen. Zugänge, Arbeitsliste und Archiv bleiben ebenfalls
  unangetastet. Vor dem Austausch entstehen zwei Sicherungen: der bisherige
  Programmstand unter `data/sicherung-<Datum>` und eine datierte Kopie der
  Konfiguration in `config/`
- Danach **startet der Dienst von selbst neu** und übernimmt den neuen Stand.
  Die Seite lädt sich nach einigen Sekunden selbst wieder. Läuft gerade ein
  Automatiklauf, wartet der Neustart, bis er fertig ist (höchstens zwei
  Minuten). Nur wenn die neue Fassung zusätzliche Python-Pakete braucht,
  startet er nicht von selbst — dann steht in der Meldung, was vorher auf dem
  Server zu tun ist, und danach „Dienst neu starten"
- **„Dienst neu starten"** gibt es weiterhin als eigenen Knopf

Läuft die Anwendung als Dienst, startet sie von selbst wieder — unter Windows
über NSSM, unter Linux über systemd. Im Vordergrundbetrieb (`run.cmd` bzw.
`run.sh`) muss sie von Hand neu gestartet werden.

### Update ohne Internet (Windows)

Hat der Server keinen Zugang zu GitHub, gibt es das Paket
`OPERA-XRechnung-Offline-Update-<Version>.zip`. Es enthält alle drei Ausgaben
(Standard, TBH, NoNetworkCheck), `update.cmd` und eine `ANLEITUNG.txt`. Kurz:
Paket auf den Server kopieren und auspacken, `update.cmd` als Administrator
starten, den Installationsordner angeben, die Ausgabe bestätigen (vorgeschlagen
wird die installierte, erkannt an den Dateien selbst) und mit `j`
einspielen.

Es gilt dasselbe wie beim Update über die Oberfläche: Es wird derselbe Austausch
benutzt, ganz oder gar nicht, mit Sicherung des alten Programms unter
`data/sicherung-<Datum>`. Einstellungen, Daten, Protokolle, Erscheinungsbild,
die Python-Umgebung und `nssm.exe` bleiben unberührt. Vorher prüft das Programm
das Paket vollständig und, ob die Python-Umgebung alles hat, was die neue
Fassung braucht. Fehlt etwas, bricht es ab, bevor es etwas ändert, denn ohne
Internet lässt sich nichts nachinstallieren. Den Dienst hält es selbst an und
startet ihn danach wieder.

Gebaut wird das Paket aus dem veröffentlichten Repository mit
`python3 tools/offline_paket.py <Klon> <Zielordner>`, aus jedem Zweig per
`git archive`. Es enthält also genau das, was das Online-Update eingespielt
hätte.

Der Ordner `install` enthält daneben `dienst_einrichten` und `dienst_entfernen`
(jeweils `.cmd` für Windows, `.sh` für Linux), falls der Dienst einmal neu
aufgesetzt werden muss.

---

## Monatlicher Statusbericht

Einmal im Monat geht eine Mail über den **Vormonat** an die eingestellten
Empfänger: wie viele XRechnungen erstellt und wie viele versendet wurden
(davon automatisch und von Hand), Stornorechnungen, eingelesene und noch
offene Rechnungen, mit dem Namen des Betriebs.

Eingestellt wird er unter **Konfiguration → „Monatlicher Statusbericht“**:
an/aus, Empfänger, Tag (1–28) und Stunde, Betriebsname. Dort gibt es auch eine
**Vorschau** und **„Bericht senden“**, auch als Probe an eine einzelne Adresse.

Der Bericht läuft unabhängig von der Automatik. Lief der Dienst am Versandtag
nicht, wird er bis Monatsende nachgeholt; jeder Monat geht genau einmal. Er
geht ohne Blindkopie, die Liste erlaubter Empfänger gilt auch hier.

---

## Protokoll

Unter **„Protokoll"** steht jede Aktion mit Zeitpunkt und Benutzer: Anmeldungen,
Empfängerwahl, Prüfergebnisse, Versand mit Ziel- und BCC-Adresse,
Konfigurationsänderungen, Aktualisierungen. Fehlgeschlagenes ist rot hinterlegt.

Das ist die Nachweisspur — wer wann was mit welcher Rechnung gemacht hat.

---

## Wer bekommt eine XRechnung — und wer nicht?

Die Anwendung ist auf **Firmenkunden mit Rechnung auf Rechnung** zugeschnitten
(City Ledger / Debitorenkonto). Das ist ein kleiner Teil des
Rechnungsaufkommens — in der Größenordnung weniger Prozent.

Barzahler und Kartenzahler bekommen ihre Rechnung wie bisher. Erst wenn ein
Kunde eine Leitweg-ID hinterlegt hat, läuft er über diesen Weg.

---

## Grenzen

- Die Anwendung **verschickt keine Mahnungen** und **bucht nichts** — sie liest
  nur und schickt eine Datei
- Sie **korrigiert keine Rechnungen**. Stimmt etwas in OPERA nicht, gehört es
  dort korrigiert
- **Gutschriften** gehen als Typ 381 hinaus, aber immer erst nach
  Sichtprüfung. Den Bezug auf die berichtigte Rechnung erkennt die Anwendung
  nur bei vollständigen Stornos — OPERA führt ihn nicht
- **Rechnungsnummer** ist die Belegnummer aus OPERA (`BILL_NO`), dieselbe, die
  jede Rechnung trägt. Die Debitorennummer (`INVOICE_NO`) haben nur Rechnungen
  über das Debitorenkonto; sie wird nicht verwendet
- **OPERAs eigene E-Rechnung** (Parameter `E-INVOICE`) sollte ausgeschaltet
  bleiben, solange diese Anwendung versendet — sonst könnten Kunden zwei
  E-Rechnungen bekommen. Wer sie einschalten will, stimmt das vorher ab
- **Anzahlungen** erkennt sie am Belegstatus, nicht an Umsatzcodes — das gilt
  in jedem Haus gleich. Führt Ihr Haus Anzahlungen anders (als Umbuchung im
  selben Beleg statt als eigenen Beleg), ist das einzustellen
