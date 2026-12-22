-- invoice_suche.sql — eine bestimmte Rechnung in OPERA finden
-- Bindvariablen: :resort, :bill_no, :invoice_no
--
-- Gesucht wird ueber die Rechnungsnummer (BILL_NO) oder die Belegnummer
-- (INVOICE_NO). Beide sind indiziert, jeweils zusammen mit RESORT:
--   FOLIO_TAX_BILLNO_I     (RESORT, BILL_NO)
--   FOLIO_TAX_INVOICENO_I  (RESORT, INVOICE_NO)
-- Deshalb steht :resort in jedem Zweig — ohne ihn greift der Index nicht,
-- und aus 1 Millisekunde werden anderthalb Sekunden.
--
-- BEWUSST NICHT nach Kundennamen: Das ginge nur ueber einen Verbund auf NAME
-- ohne passenden Index und liefe auf einen vollen Durchlauf hinaus. Wer einen
-- Namen sucht, findet ihn in der Arbeitsliste; wer eine Rechnung sucht, die
-- dort noch nicht steht, hat ihre Nummer — sonst koennte er sie in OPERA
-- ebenfalls nicht finden.
--
-- INVOICE_NO ist eine ZAHL (NUMBER). Gebunden wird sie deshalb nur, wenn der
-- Suchbegriff eine ist — ein Begriff wie "RE-1400003" oder "info@firma24.de"
-- lief vorher mit ORA-01722 auf und liess die ganze Suche scheitern.
--
-- Die Abfrage ist bewusst nicht auf DOCUMENT_TYPE oder STATUS eingeschraenkt:
-- Wer eine bestimmte Nummer sucht, will wissen, was dahintersteckt — auch
-- wenn es eine Anzahlung oder ein stornierter Beleg ist. Was damit geht und
-- was nicht, entscheidet die Anwendung danach.

SELECT f.bill_no,
       f.invoice_no,
       TO_CHAR(f.bill_generation_date, 'YYYY-MM-DD') AS issuedate,
       f.document_type                               AS document_type,
       f.status                                      AS beleg_status,
       f.fiscal_bill_no,
       f.folio_type,
       f.total_net,
       f.total_gross,
       f.account_code,
       NVL(f.payee_name_id, f.name_id)               AS name_id,
       f.company_name                                AS company_name,
       -- Fuer den Alternate Name (opera.alternativname_zeilen).
       n.company                                     AS profil_company,
       n.xcompany_name                               AS profil_xcompany,
       NVL(f.clpay, 0)                               AS city_ledger,
       n.name_type                                   AS empfaenger_typ,
       adr.country                                   AS empfaenger_land,
       NVL(ar.account_name, NVL(f.payee_name, f.company_name)) AS kunde,
       -- Wer den Beleg erzeugt hat (1.11.0). Nur die Nummer: Der Name kommt
       -- getrennt aus benutzer_name.sql, siehe dort.
       f.insert_user                                 AS ersteller_id,
       -- Gast und Zimmer fuer die Uebersicht (Anzeige und Suche). Derselbe
       -- Ausdruck wie in invoice_header.sql: der Gast der RESERVIERUNG, nicht
       -- der Zahler, ohne Rueckfall auf das Firmenfeld. Bei Gruppen hoechstens
       -- der Gast der Hauptreservierung, nicht jeder Teilnehmer. Als Unterabfrage ueber die
       -- Primaerschluessel RESV_NAME_ID und NAME_ID: je Zeile des Fensters zwei
       -- Indexzugriffe (nicht erst je Ergebniszeile — sie steht vor dem Filter).
       (SELECT TRIM(TRIM(NVL(g.xlast_name, g."LAST")) || CASE WHEN NVL(g.xfirst_name, g."FIRST") IS NOT NULL
                                           THEN ', ' || NVL(g.xfirst_name, g."FIRST") END)
          FROM @SCHEMA@.reservation_name resv
          JOIN @SCHEMA@.name g
            ON g.name_id = resv.name_id
         WHERE resv.resv_name_id = f.resv_name_id
           AND resv.resort       = f.resort)           AS gastname,
       -- Pseudozimmer (PM-Konto) sind kein Zimmer, in dem jemand wohnte.
       CASE WHEN EXISTS (SELECT 1 FROM @SCHEMA@.room rm
                          WHERE rm.resort    = f.resort
                            AND rm.room      = f.room
                            AND rm.pseudo_yn = 'Y')
            THEN NULL ELSE f.room END                AS zimmer,
       CASE
         WHEN f.account_code IS NOT NULL
              OR n.name_type IN ('COMPANY', 'TRAVEL_AGENT', 'G', 'S') /*FIRMENPROFILE*/
              THEN 'EMPFAENGER'
         WHEN f.company_name IS NOT NULL
              THEN 'RESERVIERUNG'
         ELSE '-'
       END                                           AS firmenbezug
  FROM @SCHEMA@.folio$_tax f
  LEFT JOIN @SCHEMA@.name n
    ON n.name_id = NVL(f.payee_name_id, f.name_id)
  LEFT JOIN @SCHEMA@.name_address adr
    ON adr.name_id = n.name_id AND adr.primary_yn = 'Y'
  LEFT JOIN @SCHEMA@.ar$_account ar
    ON ar.account_code = f.account_code AND ar.resort = f.resort
 WHERE f.resort = :resort
   -- Interne Umbuchungen tragen Nummern echter Rechnungen, siehe invoice_folio.sql
   AND NVL(f.folio_type, '-') <> 'INTERNAL'
   AND (   (:bill_no    IS NOT NULL AND f.bill_no    = :bill_no)
        OR (:invoice_no IS NOT NULL AND f.invoice_no = :invoice_no))
 ORDER BY f.bill_no DESC
 FETCH FIRST 25 ROWS ONLY
