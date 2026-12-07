-- zahlungscodes.sql — Welche Zahlungscodes benutzt DIESES Haus auf Rechnungen?
-- Bindvariablen: :resort, :tage, :anzahlung_status
-- Auch Anzahlungsbelege: Ueberweisung, Paylink, PayPal stehen oft nur dort.
--
-- Fuer die Einrichtungsseite "Zahlungsarten" (BT-20 Zahlungstext, BT-113
-- bereits gezahlt). Zum Auswaehlen, nicht zum Raten: Welche Codes als Zahlung
-- zaehlen, ist von Haus zu Haus verschieden (City Ledger, Uebertrag der
-- Anzahlung, Loyalty-Punkte …).
--
-- Erkannt wird eine Zahlungszeile an den DATEN, nicht an der Gruppe: kein
-- Umsatz (GROSS_AMOUNT leer), aber ein Betrag in GUEST_ACCOUNT_CREDIT
-- (Messung am Livesystem, 04.12.2026: auf 24.180 von 24.180 PAY-Zeilen so). Damit erscheinen
-- auch Codes ausserhalb der Gruppe PAY, etwa LRPAY (Loyalty Reward).
-- TRX$_CODES hat den Schluessel (RESORT, TRX_CODE); TRX_CODE ist VARCHAR2.
-- Auf Anzahlungsbelegen steht der Betrag in DEP_LED_CREDIT, GUEST_ACCOUNT_CREDIT
-- ist dort leer (Messung am Livesystem, 07.12.2026). Diese Zeilen zaehlen nur mit Gruppe PAY
-- oder LRPAY, damit keine Steuer- oder Umsatzzeile hereinkommt.

SELECT tc.trx_code                     AS trx_code,
       MAX(tc.description)             AS bezeichnung,
       MAX(tc.tc_group)                AS gruppe,
       MAX(tc.tc_subgroup)             AS untergruppe,
       COUNT(*)                        AS buchungen,
       SUM(NVL(ft.guest_account_credit, ft.dep_led_credit)) AS summe
  FROM @SCHEMA@.folio$_tax f
  JOIN @SCHEMA@.financial_transactions ft
    ON ft.bill_no = f.bill_no AND ft.resort = f.resort AND ft.folio_no = f.folio_no
  JOIN @SCHEMA@.trx$_codes tc
    ON tc.resort = ft.resort AND tc.trx_code = TO_CHAR(ft.trx_code)
 WHERE f.resort = :resort
   AND f.status IN ('OK', :anzahlung_status)
   AND f.bill_generation_date >= TRUNC(SYSDATE) - :tage
   AND ft.gross_amount IS NULL
   AND (ft.guest_account_credit IS NOT NULL
        OR (ft.dep_led_credit IS NOT NULL AND tc.tc_group IN ('PAY', 'LRPAY')))
 GROUP BY tc.trx_code
 ORDER BY buchungen DESC
