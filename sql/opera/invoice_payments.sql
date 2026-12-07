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
--   Seit 1.5.6 zusaetzlich unabhaengig von der Nummer (Messung am Livesystem,
--   07.12.2026): Codes aus den OPERA-Parametern AR_SETTLE_CODE,
--   DEPOSIT_LED_TRX_CODE, DEPOSIT_LED_TAX_TRX_CODE, PAYMENT CORRECTION CODE,
--   und Zeilen mit AR_NUMBER/AR_LED_DEBIT (City Ledger) oder TRX_NO_HEADER
--   (Uebertrag der Anzahlung). Echte Zahlungen haben diese Spalten leer.
-- - Ein Storno ist eine Zeile mit gleichem Code und negativem Betrag. Je Tag
--   und Code summiert heben sich Paare auf; was negativ bleibt, ist eine
--   Erstattung — dann schreibt die Anwendung keinen Text.
-- - TRX$_CODES.TRX_CODE ist VARCHAR2, daher TO_CHAR(ft.trx_code).
-- - Laufzeit je Beleg 30–43 ms, 37–45 Buffer Gets (Index FINT_FOLIO_I).
-- Als Zahlart dient die Bezeichnung des Codes, NIE der Buchungstext: Dort
-- koennen Kartendaten stehen.

-- Seit 1.5.6 liefert die Abfrage ALLE Zahlzeilen des Belegs (kein Umsatz,
-- aber GUEST_ACCOUNT_CREDIT), mit ZAEHLT = 1 fuer die, die als Zahlung gelten.
-- Die uebrigen braucht die Anwendung, um Codes zu erkennen, die auf der Seite
-- "Zahlungsarten" noch niemand eingeordnet hat. Der Filter steht in einer
-- Unterabfrage, weil er selbst eine Unterabfrage enthalten kann (OPERA-
-- Parameter) und Oracle die im GROUP BY nicht zulaesst.

SELECT datum, code, zahlart, zaehlt, SUM(betrag) AS betrag
  FROM (SELECT TO_CHAR(ft.trx_date, 'YYYY-MM-DD') AS datum,
               tc.trx_code                        AS code,
               tc.description                     AS zahlart,
               CASE WHEN @ZAHLUNG_FILTER@ THEN 1 ELSE 0 END AS zaehlt,
               ft.guest_account_credit            AS betrag
          FROM @SCHEMA@.financial_transactions ft
          JOIN @SCHEMA@.trx$_codes tc
            ON tc.resort = ft.resort AND tc.trx_code = TO_CHAR(ft.trx_code)
         WHERE ft.resort   = :resort
           AND ft.folio_no = :folio_no
           AND ft.bill_no  = :bill_no
           AND ft.gross_amount IS NULL
           AND ft.guest_account_credit IS NOT NULL)
 GROUP BY datum, code, zahlart, zaehlt
HAVING SUM(betrag) <> 0
 ORDER BY 1, 2
