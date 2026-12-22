-- invoice_header.sql — Rechnungskopf nach Datenvertrag (docs/02_DATENVERTRAG.md)
-- Bindvariable: :bill_no
--
-- Die Leitweg-ID (BT-10) kommt aus einer Mitgliedschaft vom Typ 'LEITWEG' am
-- Kundenprofil — siehe docs/09_UDF_LEITWEG_ID.md.
--
-- Nicht aus OPERA zu holen und daher in der App zu ergaenzen:
--   duedate                (Zahlungsziel aus Config; AR$_ACCOUNT.PAYMENT_DUE_DAYS ist leer)
--   suppliercompanyid      (USt-IdNr., BT-31 — RESORT.VAT_ID ist leer)
--   payeefinancialaccount* (IBAN/BIC, BG-17). NICHT aus UDF_ATTRIBUTES
--                          'BANK_DETAILS': Der Eintrag gilt fuer die ganze
--                          Kette (Schluessel ohne Resort, nur CHAIN_CODE) und
--                          ist Freitext - bei Multiproperty saehen alle Haeuser
--                          dieselbe Bank (gemessen 10.11.2026). Je Installation fest
--                          eingestellt.
--   suppliercontactname    (BT-41, Pflicht nach BR-DE-5)

SELECT f.bill_no                                              AS id,
       TO_CHAR(f.bill_generation_date, 'YYYY-MM-DD')          AS issuedate,
       TO_CHAR(NULL)                                          AS duedate,
       '380'                                                  AS invoicetypecode,
       r.currency_code                                        AS documentcurrencycode,
       -- BT-10 in Stufen. BR-DE-15 macht das Feld zur Pflicht, aber nur
       -- Behoerden haben eine Leitweg-ID — fuer gewoehnliche Firmenkunden ist
       -- jeder vereinbarte Wert zulaessig. Deshalb der Reihe nach:
       --   0. FOLIO_TEXT1 der Reservierung ("Bestellnr.") — SEIT 1.7.1 VORN,
       --      vor allem aus der Kartei, auch vor einer Leitweg-ID. Entscheidung
       --      des Hauses vom 17.12.2026: "genau wie E-Mail" — was fuer diesen
       --      Aufenthalt eingetragen ist, geht dem Profil vor. Verdraengt es
       --      eine Leitweg-ID, haelt die Anwendung die Rechnung an
       --      (opera._leitweg_bewerten), bis BT-10 von Hand eingetragen ist.
       --   1. Leitweg-ID (Behoerde)
       --   2. vereinbarte Referenz aus der E-Rechnungs-Kennzeichnung
       --   3. (frueher hier) FOLIO_TEXT1 — im Haus als Feld "Buyer Reference1" in die
       --      Reservierungsmaske gelegt. Das ist die Entscheidung des
       --      Hauses vom 09.09.2026: "wenn Leitweg existiert dann das
       --      nutzen, sonst Buyer Reference 1, sonst bisherige ResNr."
       --   4. EXTERNAL_REFERENCE an der Reservierung
       --   5. CUSTOM_REFERENCE („Custom Ref.“ in der Reservierungsmaske) —
       --      immer, ohne Filter auf den Inhalt. Entscheidung des Hauses vom
       --      05.11.2026: Dort tragen die Kollegen die Referenz des Kunden
       --      tatsaechlich ein (an einer Firmenrechnung nachgesehen), auch wenn daneben
       --      Portalnummern stehen. Vorletzte Stufe vor dem Ersatzwert.
       --   6. NICHTS MEHR aus der Datenbank. Hier stand CONFIRMATION_NO, die
       --      Reservierungsnummer — ausnahmslos gefuellt. Genau deshalb erreichte
       --      die Kette in app/opera.py nie die Vorlage des Hauses
       --      (property.buyerreference_vorlage): BT-10 war nie leer. Die
       --      Reservierungsnummer steht weiter als eigene Spalte da und ist der
       --      Rueckfall der Vorlage.
       --
       -- ZU FOLIO_TEXT1: technisch das Folio-Textfeld, VARCHAR2(2000). Das
       -- Feld nimmt ganze Absaetze an; was daraus in BT-10 geht, wird in
       -- app/opera.py gekuerzt und der Umstand vermerkt. Im Gesamtbestand
       -- waren 0 von 1.518.183 Zeilen gefuellt, als das Feld eingerichtet
       -- wurde — es traegt also keine Altlasten.
       -- Bleibt alles leer, setzt die Anwendung einen Ersatzwert (siehe
       -- app/opera.py) und vermerkt, dass es einer ist.
       --
       -- CUSTOM_REFERENCE WAR BIS 05.11.2026 ABGESCHALTET (Schalter
       -- kundenreferenz_als_buyerreference): 242 von 320 Werten waren reine
       -- neun- bis zehnstellige Buchungsnummern aus dem Channel Manager. Das
       -- Haus hat entschieden, das Feld trotzdem zu nehmen — die Detailseite
       -- nennt die Herkunft, ein Portalwert laesst sich dort ersetzen.
       --
       -- EXTERNAL_REFERENCE ist im ganzen Bestand leer und wird von niemandem
       -- benutzt. Genau deshalb taugt es: Traegt der Empfang dort die
       -- Bestellnummer des Firmenkunden ein, steht sie ohne Codeaenderung in
       -- BT-10.
       -- TRIM: Ein Feld nur aus Leerzeichen ist in Oracle nicht NULL und
       -- verdraengte sonst alle folgenden Stufen (seit 1.7.1 auch die
       -- Leitweg-ID). TRIM(' ') ergibt in Oracle NULL.
       COALESCE(
         TRIM(resv.folio_text1),
         (SELECT MAX(m.membership_card_no)
            FROM @SCHEMA@.memberships m
           WHERE m.name_id         = NVL(f.payee_name_id, f.name_id)
             AND m.membership_type = :leitweg_typ
             AND (m.inactive_date   IS NULL OR m.inactive_date   > SYSDATE)
             AND (m.expiration_date IS NULL OR m.expiration_date > SYSDATE)),
         (SELECT MAX(m.membership_card_no)
            FROM @SCHEMA@.memberships m
           WHERE m.name_id         = NVL(f.payee_name_id, f.name_id)
             AND m.membership_type = :erechnung_typ
             AND (m.inactive_date   IS NULL OR m.inactive_date   > SYSDATE)
             AND (m.expiration_date IS NULL OR m.expiration_date > SYSDATE)),
         TRIM(resv.external_reference),
         TRIM(resv.custom_reference)
       )                                                      AS buyerreference,
       resv.custom_reference                                  AS kundenreferenz,
       resv.external_reference                                AS externe_referenz,
       resv.folio_text1                                       AS buyer_reference1,
       resv.confirmation_no                                   AS reservierungsnummer,
       (SELECT MAX(m.membership_card_no)
          FROM @SCHEMA@.memberships m
         WHERE m.name_id         = NVL(f.payee_name_id, f.name_id)
           AND m.membership_type = :leitweg_typ
           AND (m.inactive_date   IS NULL OR m.inactive_date   > SYSDATE)
           AND (m.expiration_date IS NULL OR m.expiration_date > SYSDATE)) AS leitweg_id_vorhanden,
       -- Die vereinbarte Referenz der E-Rechnungs-Kennzeichnung als eigene
       -- Spalte: Seit 1.7.1 kann die Bestellnr. der Reservierung sie
       -- verdraengen — auf der Detailseite soll sie waehlbar bleiben.
       (SELECT MAX(m.membership_card_no)
          FROM @SCHEMA@.memberships m
         WHERE m.name_id         = NVL(f.payee_name_id, f.name_id)
           AND m.membership_type = :erechnung_typ
           AND (m.inactive_date   IS NULL OR m.inactive_date   > SYSDATE)
           AND (m.expiration_date IS NULL OR m.expiration_date > SYSDATE)) AS erechnung_referenz,
       -- Wer war im Haus? Auf der Papierrechnung steht der Gast oben; in der
       -- XRechnung fehlte er, und damit konnte die Buchhaltung des Kunden die
       -- Rechnung keiner Reise und keinem Mitarbeiter zuordnen.
       --
       -- Der Gast haengt an der RESERVIERUNG, der Zahler am Folio — bei
       -- Firmenrechnungen fallen die beiden gerade auseinander. Deshalb ueber
       -- resv.name_id und NICHT ueber NVL(payee_name_id, name_id); das waere
       -- wieder der Zahler. Bei Gruppen haengt kein einzelner Gast an der
       -- Reservierung, dann bleibt das Feld leer (im Bestand 98 % gefuellt).
       -- BEWUSST OHNE RUECKFALL AUF g.company: Steht dort keine Person, ist es
       -- keine. In 60 von 2542 Belegen griff der Rueckfall, und er lieferte
       -- Gruppenkuerzel wie 'GRO020926' — die Rechnung behauptete dann, eine
       -- Person dieses Namens habe im Haus gewohnt. Lieber keine Gastzeile.
       (SELECT TRIM(TRIM(NVL(g.xlast_name, g."LAST")) || CASE WHEN NVL(g.xfirst_name, g."FIRST") IS NOT NULL
                                           THEN ', ' || NVL(g.xfirst_name, g."FIRST") END)
          FROM @SCHEMA@.name g
         WHERE g.name_id = resv.name_id)                      AS gastname,
       f.room                                                 AS zimmer,
       -- Arbeitsplatz, an dem der Beleg erzeugt wurde (nur Anzeige, 1.11.0).
       f.terminal                                             AS terminal,
       -- Der AUFENTHALT, nicht der Abrechnungszeitraum des Folios.
       -- f.bill_start_date ist der Beginn der Abrechnung: Bei einer Anzahlung
       -- beginnt sie mit deren Buchung. Ueber 30 Tage wich sie bei 928 von
       -- 2542 Belegen vom Anreisedatum ab, im Aeussersten um 1440 Tage — eine
       -- Rechnung ueber "21.08.2022 bis 05.09.2026" prueft die Reisekostenstelle
       -- des Kunden zu Recht nach.
       --
       -- Das gilt auch fuer BT-73/74: Fuer eine Hotelrechnung ist der
       -- Leistungszeitraum der Aufenthalt, und nach § 14 UStG gehoert genau der
       -- auf die Rechnung. Der Folio-Zeitraum bleibt der Rueckfall, wenn keine
       -- Reservierung daranhaengt.
       TO_CHAR(NVL(resv.begin_date, f.bill_start_date), 'YYYY-MM-DD') AS startdate,
       TO_CHAR(NVL(resv.end_date,   f.business_date),   'YYYY-MM-DD') AS enddate,
       TO_CHAR(f.bill_start_date, 'YYYY-MM-DD')               AS folio_beginn,
       TO_CHAR(f.business_date,   'YYYY-MM-DD')               AS folio_ende,
       f.document_type                               AS document_type,
       -- Der Belegstatus wird bei JEDEM Erzeugen neu gelesen, nicht nur beim
       -- Einlesen: Ein Beleg, der waehrend der Wartezeit in OPERA storniert
       -- wird (VOID), faellt aus der Einleseliste heraus und wurde sonst
       -- trotzdem versendet. Geprueft in xml_build.pruefsummen.
       f.status                                               AS beleg_status,
       -- TSE-Nummer: ein ausgegebener Beleg traegt sie. Fehlt sie, war der
       -- Beleg nie beim Fiskalsystem (oder das Haus hat keine TSE).
       f.fiscal_bill_no,
       f.folio_type,
       -- Pseudozimmer (PM-Konto): Die Reservierung laeuft oft ueber Monate,
       -- der Leistungszeitraum (BT-73/74) kommt dann aus den Positionen.
       -- Ohne Zimmer (rund 2.000 Belege in 90 Tagen) 'N', nicht NULL.
       NVL((SELECT MAX(rm.pseudo_yn)
              FROM @SCHEMA@.room rm
             WHERE rm.resort = f.resort
               AND rm.room   = f.room), 'N')                  AS pseudozimmer,
       f.invoice_no,
       f.account_code,
       -- Verkaeufer (BG-4): Hausdaten, wo moeglich aus dem eingefrorenen Beleg
       NVL(f.hotel_name, r.name)                              AS suppliername,
       NVL(r.legal_owner, NVL(f.hotel_name, r.name))          AS supplierregistrationname,
       r.street                                               AS supplierstreetname,
       NVL(f.resort_city,     r.city)                         AS suppliercityname,
       NVL(f.resort_zip_code, r.post_code)                    AS supplierpostalzone,
       r.country_code                                         AS supplieridentificationcode,
       TO_CHAR(NULL)                                          AS suppliercompanyid,
       r.telephone                                            AS suppliercontacttelephone,
       r.email                                                AS suppliercontactelectronicmail,
       -- Erwerber (BG-7): ADDRESSEE_NAME_ID ist im Bestand nie gefuellt,
       -- massgeblich sind PAYEE_NAME_ID bzw. NAME_ID.
       NVL(f.payee_name_id, f.name_id)                        AS customer_name_id,
       -- BT-46: die Debitorennummer, unter der das Haus den Kunden fuehrt.
       -- ACCOUNT_NO ist die Nummer der Buchhaltung, ACCOUNT_CODE nur der
       -- interne Schluessel der Tabelle.
       ar.account_no                                          AS debitorennummer,
       -- BT-45 Handelsname (cac:PartyName) und, ohne LEGAL_COMPANY, auch
       -- BT-44 rechtlicher Name (cac:PartyLegalEntity/RegistrationName).
       NVL(ar.account_name, NVL(f.payee_name, f.company_name)) AS customername,
       NVL(n.legal_company, NVL(ar.account_name,
           NVL(f.payee_name, f.company_name)))                AS customerregistrationname,
       -- NAME2/NAME3: zweite und dritte Zeile des Firmennamens am Profil. Der
       -- Name auf dem Beleg (PAYEE_NAME) ist COMPANY OHNE diese Zeilen — der
       -- Empfaengername war damit oft abgeschnitten ("Bundesamt fuer Migration"
       -- ohne "und Fluechtlinge"). Gemessen 27.11.2026: NAME2 an 14.194
       -- Firmen-/Reisebueroprofilen, rund 38.000 Belegen. Angehaengt wird
       -- ungefiltert in opera.empfaengername(). COMPANY dient dort als Bezug:
       -- Nur wenn der Name auf dem Beleg diese Firma ist, gehoeren ihre
       -- Zeilen dazu.
       n.company                                              AS kunde_company,
       n.xcompany_name                                        AS kunde_xcompany,
       n."LAST"                                               AS kunde_last,
       n."FIRST"                                              AS kunde_first,
       n.xlast_name                                           AS kunde_xlast,
       n.xfirst_name                                          AS kunde_xfirst,
       n.name2                                                AS kunde_name2,
       n.name3                                                AS kunde_name3,
       adr.address1                                           AS customerstreetname,
       adr.city                                               AS customercityname,
       NVL(adr.zip_code, f.payee_zip_code)                    AS customerpostalzone,
       adr.country                                            AS customeridentificationcode,
       f.folio_address                                        AS customeraddress_beleg,
       NVL(n.tax1_no, n.tax2_no)                              AS customercompanyid,
       -- BT-49 kommt NICHT mehr von hier. Diese Abfrage sah nur das Profil
       -- NVL(payee_name_id, name_id) und ignorierte die Rechnungsanschrift,
       -- das Debitorenkonto und das Kennzeichen 'inaktiv'. Damit zog sie
       -- einen anderen Kreis als invoice_recipients.sql: An Beleg 1400019
       -- fand die eine Abfrage eine Adresse und die andere nicht, und es war
       -- unvorhersehbar, welche Rechnung BT-49 traegt. Die elektronische
       -- Adresse ist die, an die tatsaechlich versendet wird — sie kommt aus
       -- invoice_recipients.sql, ueber ablauf.rechnungsdaten().
       -- Betraege: Kopf ist fuehrend (siehe docs/06_BEFUNDE_LIVE_DB.md)
       f.total_net                                            AS invoicenet,
       f.total_gross                                          AS invoicegross,
       f.total_gross - f.total_net                            AS invoicetaxtotal,
       -- Vom Gast auf DIESEM Beleg bereits beglichen. CLPAY ist die Umbuchung
       -- aufs Debitorenkonto und damit gerade NICHT bezahlt — sie bleibt offen
       -- (BT-115).
       --
       -- Die Anzahlungen stehen hier NICHT mehr drin. Bisher wurden alle
       -- DEPOSIT-Belege desselben Folios dazugezaehlt — bei jeder
       -- Schlussrechnung des Folios. Liegen mehrere auf einem Folio (etwa
       -- Hauptrechnung plus Nebenrechnung), rechnet OPERA die Anzahlung aber nur
       -- EINER davon an; die Nebenrechnung haette die volle Anzahlung
       -- abgezogen bekommen (gesehen im Haus: 80,00 offen, XRechnung -360,00).
       -- Welcher Anteil auf diesen Beleg entfaellt, bestimmt jetzt
       -- app/opera.py aus der Differenz Zeilensumme - TOTAL_GROSS.
       --
       -- DEPOSIT gehoert NICHT dazu: Auf einem Anzahlungsbeleg ist es der
       -- Belegbetrag selbst (12.011 von 12.011 im Jahr gleich TOTAL_GROSS), die
       -- Zahlung steht zusaetzlich in CCPAY/CASHPAY — die Anzahlung zaehlte
       -- doppelt, Zahlbetrag -508,00 statt 0,00. Auf Schlussrechnungen ist es
       -- nie gefuellt (0 von 49.230). Gemessen 02.11.2026. Was ein
       -- Anzahlungsbeleg als gezahlt fuehrt, setzt app/opera.py.
       NVL(f.cashpay, 0) + NVL(f.ccpay, 0)                    AS prepaidamount,
       f.total_gross - (NVL(f.cashpay, 0) + NVL(f.ccpay, 0))  AS payableamount,
       f.folio_no,
       f.clpay                                                AS city_ledger_betrag
  FROM @SCHEMA@.folio$_tax f
  JOIN @SCHEMA@.resort r
    ON r.resort = f.resort
  LEFT JOIN @SCHEMA@.name n
    ON n.name_id = NVL(f.payee_name_id, f.name_id)
  LEFT JOIN @SCHEMA@.name_address adr
    ON adr.name_id = n.name_id AND adr.primary_yn = 'Y'
  LEFT JOIN @SCHEMA@.ar$_account ar
    ON ar.account_code = f.account_code AND ar.resort = f.resort
  -- Auch ueber den Hotelcode: resv_name_id kommt nach OPERA-Konstruktion aus
  -- einer gemeinsamen Sequenz, an Daten mit mehreren Haeusern belegt ist das
  -- aber nicht (gemessen 10.11.2026 an einer Datenbank mit nur einem echten Haus).
  LEFT JOIN @SCHEMA@.reservation_name resv
    ON resv.resv_name_id = f.resv_name_id
   AND resv.resort       = f.resort
 WHERE f.bill_no = :bill_no
   -- BILL_NO allein ist nicht eindeutig, siehe invoice_folio.sql
   AND f.folio_no = :folio_no
   -- BILL_NO ist je Resort eindeutig, nicht ueber alle — und der Index geht
   -- ueber (RESORT, BILL_NO).
   AND f.resort  = :resort
