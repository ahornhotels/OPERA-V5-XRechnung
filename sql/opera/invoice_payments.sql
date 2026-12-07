-- invoice_payments.sql — echte Zahlungen einer Schlussrechnung (fuer BT-20)
-- Bindvariablen: :bill_no, :resort, :folio_no
--
-- Gemessen am Livesystem (04.12.2026, rein lesend, 3 Monate):
-- - Zahlungen sind TRX$_CODES.TC_GROUP = 'PAY'. Der Betrag steht in
--   GUEST_ACCOUNT_CREDIT, als Zahlung POSITIV; GROSS_AMOUNT/NET_AMOUNT sind
--   auf Zahlungszeilen immer leer. TRX_DATE = BUSINESS_DATE.
-- - Welche Codes zaehlen, steht in opera.zahlung_filter(): entweder die auf der
--   Seite "Zahlungsarten" gewaehlte Liste (auswahl.zahlungscodes), oder die
--   Vorgabe TC_GROUP = 'PAY' ohne auswahl.keine_zahlung_codes.
-- - Keine Zahlung sind in der Vorgabe:
--     9002        City Ledger / Direct Billing — das ist der offene Betrag
--     8997, 8990  Uebertrag der Anzahlung (Netto/Steuer) beim Check-in; die
--                 echte Zahlung steht auf dem Anzahlungsbeleg
--     8998        Deposit Balance Forward
--     9104, 9105  Advanced Deposit (Refund)
--     9557, 9990  Payment Correction / interne Korrekturen
-- - Ein Storno ist eine Zeile mit gleichem Code und negativem Betrag. Je Tag
--   und Code summiert heben sich Paare auf; was negativ bleibt, ist eine
--   Erstattung — dann schreibt die Anwendung keinen Text.
-- - TRX$_CODES.TRX_CODE ist VARCHAR2, daher TO_CHAR(ft.trx_code).
-- - Laufzeit je Beleg 30–43 ms, 37–45 Buffer Gets (Index FINT_FOLIO_I).
-- Als Zahlart dient die Bezeichnung des Codes, NIE der Buchungstext: Dort
-- koennen Kartendaten stehen.

SELECT TO_CHAR(ft.trx_date, 'YYYY-MM-DD') AS datum,
       tc.trx_code                        AS code,
       tc.description                     AS zahlart,
       SUM(ft.guest_account_credit)       AS betrag
  FROM @SCHEMA@.financial_transactions ft
  JOIN @SCHEMA@.trx$_codes tc
    ON tc.resort = ft.resort AND tc.trx_code = TO_CHAR(ft.trx_code)
 WHERE ft.resort   = :resort
   AND ft.folio_no = :folio_no
   AND ft.bill_no  = :bill_no
   AND @ZAHLUNG_FILTER@
 GROUP BY TO_CHAR(ft.trx_date, 'YYYY-MM-DD'), tc.trx_code, tc.description
HAVING SUM(ft.guest_account_credit) <> 0
 ORDER BY 1, 2
