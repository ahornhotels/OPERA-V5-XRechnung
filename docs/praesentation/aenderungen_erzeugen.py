# -*- coding: utf-8 -*-
"""Erzeugt XRechnung_Aenderungen_seit_1.2.pptx — praktische Übersicht über die
neuen Felder, Rechenwege und Besonderheiten von 1.2.0 bis 1.5.6, zum
Vorstellen im Haus, und worauf dabei zu achten ist.

Kein Bestandteil der Anwendung. Quelle ist CHANGELOG.md; wer den Text ändert,
prüft ihn gegen den Code (app/opera.py, app/xml_build.py, app/ablauf.py).

    python docs/praesentation/aenderungen_erzeugen.py
"""
import pathlib

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ZIEL = pathlib.Path(__file__).resolve().parent / "XRechnung_Aenderungen_seit_1.2.pptx"
STAND = "Stand 07.12.2026 · Version 1.5.6"

# --- Hausfarben wie in anleitung_erzeugen.py ---------------------------------
AKZENT = RGBColor(0x74, 0x5B, 0x2F)
AKZENT_HELL = RGBColor(0xAD, 0x92, 0x60)
DUNKEL = RGBColor(0x1A, 0x1A, 0x1A)
GRUND = RGBColor(0xF6, 0xF4, 0xF0)
WEISS = RGBColor(0xFF, 0xFF, 0xFF)
TEXT = RGBColor(0x2A, 0x28, 0x24)
LEISE = RGBColor(0x7A, 0x74, 0x6C)
ZEILE_ALT = RGBColor(0xEE, 0xEA, 0xE3)
ARTEN = {
    "TIPP":    (RGBColor(0x1F, 0x5C, 0x3D), RGBColor(0xE3, 0xF0, 0xE8)),
    "HINWEIS": (RGBColor(0x8A, 0x4B, 0x12), RGBColor(0xFB, 0xEF, 0xDC)),
    "ACHTUNG": (RGBColor(0xA0, 0x20, 0x20), RGBColor(0xF8, 0xE1, 0xDE)),
}

DISPLAY, BODY = "Georgia", "Trebuchet MS"
BREITE, HOEHE = Inches(13.333), Inches(7.5)
RAND = Inches(0.7)
INNEN = BREITE - 2 * RAND

prs = Presentation()
prs.slide_width, prs.slide_height = BREITE, HOEHE
LEER = prs.slide_layouts[6]
nummer = [0]


def kasten(folie, x, y, b, h, farbe, radius=False):
    form = folie.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE, x, y, b, h)
    if radius:
        form.adjustments[0] = 0.06
    form.fill.solid()
    form.fill.fore_color.rgb = farbe
    form.line.fill.background()
    form.shadow.inherit = False
    return form


def absaetze(tf, inhalt, groesse, farbe, schrift=BODY, fett=False, ausrichtung=PP_ALIGN.LEFT,
             danach=4):
    """Text mit **fett**; jede Zeile ein Absatz, '• ' am Anfang als Aufzählung."""
    for i, zeile in enumerate(inhalt.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = ausrichtung
        p.line_spacing = 1.12
        p.space_after = Pt(danach)
        for j, stueck in enumerate(zeile.split("**")):
            if not stueck:
                continue
            r = p.add_run()
            r.text = stueck
            r.font.size = Pt(groesse)
            r.font.name = schrift
            r.font.bold = fett or (j % 2 == 1)
            r.font.color.rgb = farbe


def text(folie, x, y, b, h, inhalt, groesse=15, farbe=TEXT, schrift=BODY, fett=False,
         ausrichtung=PP_ALIGN.LEFT, danach=4):
    tb = folie.shapes.add_textbox(x, y, b, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    absaetze(tf, inhalt, groesse, farbe, schrift, fett, ausrichtung, danach)
    return tb


def seite(rubrik, titel):
    folie = prs.slides.add_slide(LEER)
    kasten(folie, 0, 0, BREITE, HOEHE, GRUND)
    kasten(folie, 0, 0, BREITE, Inches(0.12), AKZENT_HELL)
    text(folie, RAND, Inches(0.38), Inches(11), Inches(0.3), rubrik.upper(),
         groesse=11, farbe=AKZENT, fett=True)
    text(folie, RAND, Inches(0.66), Inches(12), Inches(0.7), titel,
         groesse=26, farbe=DUNKEL, schrift=DISPLAY)
    nummer[0] += 1
    text(folie, RAND, HOEHE - Inches(0.42), Inches(9), Inches(0.3),
         f"XRechnung · Änderungen seit 1.2 · {STAND}", groesse=9.5, farbe=LEISE)
    text(folie, BREITE - RAND - Inches(1), HOEHE - Inches(0.42), Inches(1), Inches(0.3),
         str(nummer[0]), groesse=10, farbe=LEISE, ausrichtung=PP_ALIGN.RIGHT)
    return folie


def kastentext(folie, x, y, b, h, art, inhalt, groesse=13):
    farbe, grund = ARTEN[art]
    kasten(folie, x, y, b, h, grund, radius=True)
    kasten(folie, x, y, Inches(0.09), h, farbe)
    text(folie, x + Inches(0.28), y + Inches(0.12), b - Inches(0.4), Inches(0.3), art,
         groesse=11, farbe=farbe, fett=True)
    text(folie, x + Inches(0.28), y + Inches(0.42), b - Inches(0.45), h - Inches(0.5),
         inhalt, groesse=groesse, danach=3)


def tabelle(folie, x, y, b, spalten, zeilen, groesse=11.5, kopf_groesse=11.5, zeilenhoehe=0.42):
    """spalten: [(titel, anteil)], zeilen: Listen von Texten (mit **fett**)."""
    h = Inches(zeilenhoehe * (len(zeilen) + 1))
    t = folie.shapes.add_table(len(zeilen) + 1, len(spalten), x, y, b, h).table
    summe = sum(a for _, a in spalten)
    for i, (titel, anteil) in enumerate(spalten):
        t.columns[i].width = int(b * anteil / summe)
        zelle = t.cell(0, i)
        zelle.fill.solid()
        zelle.fill.fore_color.rgb = AKZENT
        zelle.text_frame.clear()
        absaetze(zelle.text_frame, titel, kopf_groesse, WEISS, fett=True, danach=0)
    for r, zeile in enumerate(zeilen, start=1):
        for c, inhalt in enumerate(zeile):
            zelle = t.cell(r, c)
            zelle.fill.solid()
            zelle.fill.fore_color.rgb = ZEILE_ALT if r % 2 == 0 else WEISS
            zelle.margin_top = zelle.margin_bottom = Pt(3)
            zelle.text_frame.word_wrap = True
            zelle.text_frame.clear()
            absaetze(zelle.text_frame, inhalt, groesse, TEXT, danach=1)
    return t


# --- 1 Titel -------------------------------------------------------------------
folie = prs.slides.add_slide(LEER)
kasten(folie, 0, 0, BREITE, HOEHE, DUNKEL)
kasten(folie, 0, Inches(5.2), BREITE, Inches(0.08), AKZENT_HELL)
text(folie, RAND, Inches(1.6), Inches(11), Inches(0.4), "OPERA XRECHNUNG",
     groesse=13, farbe=AKZENT_HELL, fett=True)
text(folie, RAND, Inches(2.1), Inches(12), Inches(1.6),
     "Was seit Version 1.2 neu ist\nFelder, Rechenwege, Besonderheiten",
     groesse=38, farbe=WEISS, schrift=DISPLAY)
text(folie, RAND, Inches(4.2), Inches(11), Inches(0.8),
     "Versionen 1.2.0 bis 1.5.6 · und worauf dabei zu achten ist",
     groesse=17, farbe=RGBColor(0xD8, 0xD2, 0xC6))
text(folie, RAND, Inches(5.6), Inches(11), Inches(0.4), STAND, groesse=12,
     farbe=RGBColor(0xB8, 0xB0, 0xA4))
nummer[0] += 1

# --- 2 Überblick ---------------------------------------------------------------
folie = seite("Überblick", "Die Änderungen auf einen Blick")
tabelle(folie, RAND, Inches(1.45), INNEN, [("Version", 1.0), ("Thema", 3.2), ("Was sich ändert", 7.0)], [
    ["1.2.0", "Versandadresse", "Mailfeld an der **Reservierung** vor dem Mailfeld am Profil"],
    ["1.3.0", "Rollen, Mail", "Rolle **bearbeiten**; Datum in der Mail als TT.MM.JJJJ"],
    ["1.3.1–1.4.2", "Installation", "Python-Wahl, Oracle-Client per Knopf (DPY-3015), Installer fragt Name und Port"],
    ["1.5.0", "Käufername BT-44/45", "Namenszeilen **NAME2/NAME3** des Profils gehören zum Namen"],
    ["1.5.1", "Linux", "Logo-Upload: Ordner branding/ in der Dienst-Einheit (einmal von Hand)"],
    ["1.5.2", "Übersicht", "Filter nach Rechnungsdatum **von / bis**"],
    ["1.5.3", "Erlaubte Empfänger", "@beispiel.de nur noch als Hinweis, nicht als Wert"],
    ["1.5.4", "BT-10, BT-48, Namen", "Kartei-Feld als Käuferreferenz; **USt-IdNr. des Käufers**; Mindestbetrag-Reiter; **Alternate Name**"],
    ["1.5.5", "BT-20, BT-113, BT-73/74", "**Zahlungstext**; bereits gezahlt aus **Zahlungsbuchungen**; Seite **Zahlungsarten**; Leistungszeitraum aus Buchungstagen"],
    ["1.5.6", "Zahlungsarten", "Erkennung unabhängig von Codenummern; **neue Codes halten die Automatik an**"],
], groesse=12, zeilenhoehe=0.45)

# --- 3 Felder ------------------------------------------------------------------
folie = seite("Felder der XRechnung", "Neue und geänderte Felder: woher sie kommen")
tabelle(folie, RAND, Inches(1.4), INNEN,
        [("Feld", 2.2), ("Quelle in OPERA", 3.6), ("Regel", 4.6), ("seit", 0.8)], [
    ["**BT-10** Käuferreferenz", "Feld an der Firmenkartei (UDF, eingestellt in der Konfiguration)",
     "Jeder Eintrag geht ungeprüft hinaus: Leitweg-ID **oder** Kostenstelle / Bestellnummer", "1.5.4"],
    ["**BT-44/45** Käufername", "Profil: NAME + NAME2 + NAME3; Alternate Name (XCOMPANY_NAME)",
     "Ohne Filter angehängt, Doppeltes weggelassen; Alternate Name nur beim Namen dieses Profils", "1.5.0 / 1.5.4"],
    ["**BT-48** USt-IdNr. Käufer", "Profil des Zahlers: NAME_E.TAX1_NO",
     "Nur mit Länderkennung (DE…, ATU…); ohne bleibt das Feld leer", "1.5.4"],
    ["**BT-70 / BT-22** Gastname", "Reservierung; Alternate Name (XLAST_NAME, XFIRST_NAME)",
     "Alternate Name, wenn gefüllt (Schalter, Vorgabe an)", "1.5.4"],
    ["**BT-73/74** Leistungszeitraum", "Buchungstage der Leistungen auf dem Beleg",
     "Erster bis letzter Buchungstag; vorher Anreise bis Abreise", "1.5.5"],
    ["**BT-113** bereits gezahlt", "Zahlungsbuchungen des Belegs (FINANCIAL_TRANSACTIONS)",
     "Summe der Zahlungen; vorher Bar + Karte aus dem Rechnungskopf", "1.5.5"],
    ["**BT-20** Zahlungstext", "dieselben Zahlungsbuchungen",
     "Nur bei vollständig bezahlter Rechnung: wann, womit, wie viel", "1.5.5"],
    ["Versandadresse (BT-49)", "Mailfeld Reservierung → Mailfeld Profil → Auswahl",
     "Reservierung hat Vorrang, wenn beide gefüllt sind", "1.2.0"],
], groesse=11, kopf_groesse=12, zeilenhoehe=0.6)

# --- 4 BT-10 und Namen -----------------------------------------------------------
folie = seite("BT-10 · BT-44/45 · BT-48", "Käuferreferenz, Name und USt-IdNr.")
text(folie, RAND, Inches(1.5), Inches(5.9), Inches(4.6),
     "**Rangfolge der Käuferreferenz (BT-10)**\n"
     "1. Von Hand auf der Detailseite\n"
     "2. Feld an der Firmenkartei: Leitweg-ID oder Referenz\n"
     "3. Reservierungsfeld „XRechnung“ / Buyer Reference1\n"
     "4. Custom Reference der Reservierung\n"
     "5. Ersatzwert aus der Vorlage des Hauses\n\n"
     "**Käufername:** NAME + NAME2 + NAME3 des Profils. Steht auf dem Beleg eine "
     "andere Firma, bleibt deren Name.\n\n"
     "**Umlaute:** Ist am Profil der Alternate Name gepflegt („Müller“ statt "
     "„Mueller“), gilt er überall, auch in Liste und Suche.",
     groesse=14)
kastentext(folie, Inches(7.0), Inches(1.5), Inches(5.6), Inches(2.25), "ACHTUNG",
           "Jeder Eintrag im Kartei-Feld schlägt die Referenzen der Reservierung. "
           "Braucht eine Firma je Buchung eine eigene Bestellnummer, bleibt das "
           "Feld an ihrer Kartei **leer**.")
kastentext(folie, Inches(7.0), Inches(3.95), Inches(5.6), Inches(2.4), "HINWEIS",
           "**BT-48:** TAX1_NO nur mit Länderkennung pflegen (DE123456789). "
           "Eine Steuernummer ohne Kennung bleibt draußen, die Detailseite sagt warum.\n"
           "**NAME2/NAME3:** Was dort steht, erscheint im Namen. Abteilungen oder "
           "Ansprechpartner gehören in OPERA anders gepflegt.")

# --- 5 BT-113 -----------------------------------------------------------------
folie = seite("BT-113 · BT-115", "Rechenweg: bereits gezahlt und Zahlbetrag")
text(folie, RAND, Inches(1.5), Inches(6.2), Inches(4.8),
     "**1.** Alle Zahlungsbuchungen des Belegs lesen\n"
     "**2.** Nur Codes, die **als Zahlung zählen** (Seite „Zahlungsarten“)\n"
     "**3.** Je Tag und Code summieren; Storno und Buchung heben sich auf\n"
     "**4.** Summe = **bereits gezahlt (BT-113)**\n"
     "**5.** Rechnungsbetrag − bereits gezahlt = **Zahlbetrag (BT-115)**\n\n"
     "**Gegenprobe:** Bar + Karte aus dem Rechnungskopf. Weichen beide ab, "
     "zeigt die Detailseite beide Werte.\n\n"
     "**Warum neu:** Im Kopf fehlen Überweisung, PayPal, Paylink und teils "
     "Girocard. Der Kunde bekam einen bezahlten Betrag noch einmal angefordert.",
     groesse=14)
kastentext(folie, Inches(7.3), Inches(1.5), Inches(5.3), Inches(2.6), "HINWEIS",
           "**Sicherung:** Ergeben Zahlungen + City Ledger **mehr** als den "
           "Rechnungsbetrag, zählt vermutlich ein falscher Code. Dann gilt Bar + "
           "Karte, kein Zahlungstext, und die Automatik hält die Rechnung an.")
kastentext(folie, Inches(7.3), Inches(4.3), Inches(5.3), Inches(1.9), "TIPP",
           "Anzahlungen laufen wie bisher über die Anzahlungsrechnung und den "
           "Abzug je Steuersatz, nicht über die Zahlungscodes.")

# --- 6 BT-20 --------------------------------------------------------------------
folie = seite("BT-20", "Zahlungstext bei bezahlten Rechnungen")
kasten(folie, RAND, Inches(1.5), INNEN, Inches(1.35), WEISS, radius=True)
text(folie, RAND + Inches(0.3), Inches(1.65), INNEN - Inches(0.6), Inches(1.2),
     "„Rechnung bereits beglichen am 03.12.2026 mit 1.100,00 EUR Visa sowie am "
     "04.12.2026 mit 50,50 EUR Bar“\n"
     "„Rechnung per Vorauszahlung beglichen # 1400005 sowie # 1400009“",
     groesse=15, schrift=DISPLAY, farbe=DUNKEL)
text(folie, RAND, Inches(3.1), Inches(6.0), Inches(3.3),
     "**Wann ein Text entsteht**\n"
     "• Zahlbetrag BT-115 = 0,00\n"
     "• Zahlungen passen zu BT-113 (± 5 Cent)\n"
     "• Gleiche Zahlart am selben Tag wird zusammengefasst\n"
     "• Zahlart = Bezeichnung des Codes in OPERA ohne Kassenvorsatz "
     "(„SumUp - Visa“ → „Visa“, „Cash“ → „Bar“), nie der Buchungstext\n"
     "• Eigener Name je Code möglich (Seite „Zahlungsarten“)",
     groesse=13.5)
text(folie, Inches(7.0), Inches(3.1), Inches(5.6), Inches(3.3),
     "**Wann bewusst kein Text**\n"
     "• Offener Betrag\n"
     "• Gutschrift oder Erstattung\n"
     "• Anzahlungsbeleg selbst\n"
     "• Zahlungen nicht lesbar oder unplausibel\n\n"
     "Lieber kein Text als ein falscher.",
     groesse=13.5)

# --- 7 Zahlungsarten ----------------------------------------------------------
folie = seite("Zahlungsarten", "Welche Codes zählen als Zahlung?")
tabelle(folie, RAND, Inches(1.45), Inches(7.2), [("Code-Art", 2.2), ("Zählt?", 1.0), ("Woran erkannt", 3.4)], [
    ["Bar, Karte, Überweisung, PayPal", "**ja**", "Gruppe PAY"],
    ["City Ledger / Direct Bill", "**nein**", "OPERA-Parameter AR_SETTLE_CODE; City-Ledger-Nummer an der Buchung"],
    ["Übertrag der Anzahlung", "**nein**", "Parameter DEPOSIT_LED_(TAX_)TRX_CODE; Übertragskennung"],
    ["Zahlungskorrektur", "**nein**", "Parameter PAYMENT CORRECTION CODE"],
    ["Advanced Deposit, Balance Forward", "**nein**", "nur über die Nummernliste / Einrichtung"],
    ["Loyalty-Punkte", "**Haus entscheidet**", "Gruppe LRPAY, nur wenn angekreuzt"],
], groesse=11.5, zeilenhoehe=0.55)
text(folie, Inches(8.2), Inches(1.45), Inches(4.4), Inches(4.8),
     "**Einrichten, einmal pro Haus**\n"
     "Konfiguration → Zahlungsarten einrichten\n"
     "1. „In der Datenbank nachsehen“ (nur lesend)\n"
     "2. Ankreuzen, was als Zahlung zählt\n"
     "3. Optional eigener Name für den Text\n"
     "4. „Auswahl übernehmen“\n\n"
     "**Danach:** Ein neuer Code auf einer Rechnung → die Automatik legt sie "
     "in die **Prüfung**. Einordnen, speichern, Rechnung freigeben.",
     groesse=13)

# --- 8 Leistungszeitraum ------------------------------------------------------------
folie = seite("BT-73/74", "Leistungszeitraum aus den Buchungstagen")
text(folie, RAND, Inches(1.5), Inches(6.2), Inches(4.6),
     "**Regel:** erster bis letzter Buchungstag der Leistungen auf **dieser** "
     "Rechnung.\n\n"
     "• Auslagen zählen mit, Zahlungen nicht\n"
     "• Storno- und Rabattbuchungen (negativ) dehnen den Zeitraum nicht, außer "
     "bei einer reinen Gutschrift\n"
     "• Ohne Buchungstage gilt der Aufenthalt\n"
     "• Der Zeitraum umfasst jeden Positionszeitraum (Prüfregel PEPPOL)\n\n"
     "**Gastzeile** (BT-22) nennt weiter Anreise und Abreise.",
     groesse=14)
tabelle(folie, Inches(7.2), Inches(1.5), Inches(5.4), [("Beispiel", 2.2), ("vorher", 1.6), ("jetzt", 1.6)], [
    ["Aufenthalt 01.–05.12., Hauptrechnung", "01.–05.12.", "letzter Buchungstag, z. B. 04.12."],
    ["Nebenrechnung Minibar am 03.12.", "01.–05.12.", "03.12."],
    ["Rabatt am 06.12. gebucht", "01.–05.12.", "unverändert"],
], groesse=11.5, zeilenhoehe=0.6)
kastentext(folie, Inches(7.2), Inches(4.3), Inches(5.4), Inches(1.6), "HINWEIS",
           "Die Tage richten sich nach dem Buchungsdatum in OPERA, nicht nach dem "
           "Datum der Rechnung.", groesse=12.5)

# --- 9 Ablauf -----------------------------------------------------------------
folie = seite("Ablauf und Automatik", "Was sich im Alltag ändert")
tabelle(folie, RAND, Inches(1.45), INNEN, [("Bereich", 2.0), ("Neu", 6.0), ("seit", 0.8)], [
    ["Übersicht", "Filter **von / bis** nach Rechnungsdatum; bleibt bei Reiter, Sortierung, Rückweg", "1.5.2"],
    ["Mindestbetrag", "Kleinbeträge stehen in der Liste, Reiter **„Unter Mindestbetrag“**; nie automatisch", "1.5.4"],
    ["Automatik hält an", "Unbekannter Zahlungscode oder unplausible Zahlungen → **Prüfung**", "1.5.6"],
    ["Hinweis", "„Zahlungsarten noch nicht eingerichtet“ auf Übersicht und Konfiguration", "1.5.6"],
    ["Suche", "Findet beide Schreibweisen: „Mueller“ und „Müller“", "1.5.4"],
    ["Rollen", "**bearbeiten**: versenden, freigeben, aber keine Konfiguration", "1.3.0"],
    ["Mail", "Datum im Betreff und Text als TT.MM.JJJJ", "1.3.0"],
    ["Versand", "Mailfeld an der Reservierung vor dem am Profil", "1.2.0"],
], groesse=12, zeilenhoehe=0.5)

# --- 10 Checkliste ------------------------------------------------------------
folie = seite("Worauf achten", "Checkliste nach dem Update")
text(folie, RAND, Inches(1.5), Inches(6.0), Inches(4.9),
     "**In der Anwendung**\n"
     "☐ Zahlungsarten einrichten und speichern; Loyalty entscheiden\n"
     "☐ Erlaubte Empfänger: steht noch @beispiel.de drin? Eigene Domain oder leer\n"
     "☐ Mindestbetrag gewollt? Dann Reiter im Blick behalten\n"
     "☐ Alternate Name an lassen, außer das Feld dient einer anderen Schrift\n"
     "☐ Rechnungen in „Prüfung“ wegen Zahlungscode: einordnen, freigeben",
     groesse=14)
text(folie, Inches(7.0), Inches(1.5), Inches(5.6), Inches(4.9),
     "**In OPERA (Stammdaten)**\n"
     "☐ Kartei-Feld nur füllen, wenn die Referenz für **jede** Buchung gilt\n"
     "☐ TAX1_NO mit Länderkennung pflegen\n"
     "☐ NAME2/NAME3: nur Namensbestandteile\n"
     "☐ Alternate Name bei Umlauten pflegen\n"
     "☐ Neue Zahlarten in OPERA → danach Seite „Zahlungsarten“ speichern\n\n"
     "**Nur Linux:** nach 1.5.1 einmal die Dienst-Einrichtung neu ausführen",
     groesse=14)

# --- 11 Grenzen -----------------------------------------------------------------
folie = seite("Besonderheiten", "Grenzen und bewusste Entscheidungen")
kastentext(folie, RAND, Inches(1.5), Inches(5.8), Inches(2.3), "HINWEIS",
           "**Hauseigene Codes** wie Advanced Deposit kennzeichnet OPERA nicht als "
           "Nicht-Zahlung. Ohne Einrichtung kann die Vorgabe sie nicht kennen; deshalb "
           "der Hinweis, bis die Seite gespeichert ist.")
kastentext(folie, RAND, Inches(4.0), Inches(5.8), Inches(2.3), "HINWEIS",
           "**Freigabe ist eine Entscheidung:** Eine wegen Zahlungscode angehaltene "
           "Rechnung geht nach dem Einordnen erst mit „Prüfung abgeschlossen“ wieder "
           "in die Automatik. Von Hand senden geht immer.")
kastentext(folie, Inches(6.9), Inches(1.5), Inches(5.7), Inches(2.3), "TIPP",
           "**Testlauf:** Im Testlauf ändert sich am Status nichts, auch nicht durch "
           "die neuen Prüfungen. Gut zum Beobachten nach dem Update.")
kastentext(folie, Inches(6.9), Inches(4.0), Inches(5.7), Inches(2.3), "ACHTUNG",
           "**Schon versendete Rechnungen** bleiben, wie sie sind. Die neuen "
           "Rechenwege gelten für alles, was ab dem Update erzeugt wird.")

prs.save(ZIEL)
print(ZIEL)
