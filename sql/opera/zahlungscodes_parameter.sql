-- zahlungscodes_parameter.sql — Codes, die laut OPERA-Parametern KEINE Zahlung sind
-- Bindvariablen: :resort
--
-- Fuer die Seite "Zahlungsarten" und die Vorgabe ohne Einrichtung. Die
-- Parameternamen sind OPERA-Standard und in jedem Haus gleich, die Werte (die
-- Codes) nicht (Messung am Livesystem, 07.12.2026):
--   AR_SETTLE_CODE            City Ledger / Direct Billing
--   DEPOSIT_LED_TRX_CODE      Uebertrag der Anzahlung (netto)
--   DEPOSIT_LED_TAX_TRX_CODE  Uebertrag der Anzahlung (Steuer)
--   PAYMENT CORRECTION CODE   Korrektur einer Zahlung
-- Dieselbe Liste steht in opera.PARAMETER_KEINE_ZAHLUNG (Selbsttest prueft).

SELECT pv.parameter_name  AS parameter,
       pv.parameter_value AS trx_code
  FROM @SCHEMA@.application_parameter_values_e pv
 WHERE pv.resort = :resort
   AND pv.parameter_name IN ('AR_SETTLE_CODE', 'DEPOSIT_LED_TRX_CODE',
                             'DEPOSIT_LED_TAX_TRX_CODE', 'PAYMENT CORRECTION CODE')
   AND pv.parameter_value IS NOT NULL
