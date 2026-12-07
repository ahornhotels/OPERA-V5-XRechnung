-- zahlungscodes_stamm.sql — alle Zahlungscodes des Hauses laut TRX$_CODES
-- Bindvariablen: :resort
--
-- Ergaenzt zahlungscodes.sql um Codes, die im gemessenen Zeitraum nicht
-- vorkamen. Sonst fiele ein selten benutzter Code (Saison, zweites Terminal)
-- beim Speichern der Auswahl still heraus — und eine damit bezahlte Rechnung
-- forderte den Betrag erneut. Zahlungscodes: Gruppe PAY oder LRPAY, oder
-- TC_TRANSACTION_TYPE 'FC' (Messung am Livesystem, 04.12.2026: alle PAY-Codes tragen 'FC').
-- Die Spalte ist CHAR und mit Leerzeichen aufgefuellt ("FC   "), daher TRIM.
-- Ausgeschlossen ist die Gruppe OP_PAYINT_GRP (Messung am Livesystem, 07.12.2026): OPERA-
-- interne Systemcodes wie 9901I Internal Deposit Transfer, keine Zahlart.

SELECT tc.trx_code       AS trx_code,
       tc.description    AS bezeichnung,
       tc.tc_group       AS gruppe,
       tc.tc_subgroup    AS untergruppe
  FROM @SCHEMA@.trx$_codes tc
 WHERE tc.resort = :resort
   AND (tc.tc_group IN ('PAY', 'LRPAY')
        OR (TRIM(tc.tc_transaction_type) = 'FC'
            AND NVL(tc.tc_group, '-') <> 'OP_PAYINT_GRP'))
 ORDER BY tc.trx_code
