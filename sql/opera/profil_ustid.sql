-- profil_ustid.sql — USt-IdNr. des Kaeufers (BT-48) aus NAME_E.TAX1_NO
-- Bindvariable: :name_id (Zahlerprofil, NVL(payee_name_id, name_id))
--
-- Ausdruecklich die Tabelle NAME_E, nicht die View NAME (Vorgabe des Hauses,
-- 04.12.2026). Eigene Abfrage statt einer Spalte in invoice_header.sql: Fehlt
-- dem Lesebenutzer das Recht auf NAME_E, bleibt nur BT-48 leer — die Rechnung
-- selbst laesst sich weiter erzeugen. Die Startpruefung der Abfragen meldet
-- ein fehlendes Recht.

SELECT TRIM(n.tax1_no) AS tax1_no
  FROM @SCHEMA@.name_e n
 WHERE n.name_id = :name_id
