-- benutzer_name.sql — voller Name des OPERA-Benutzers, der einen Beleg erzeugt hat
-- Bindvariable: :benutzer_id (FOLIO$_TAX.INSERT_USER)
--
-- Seit 1.11.0 fuer die Spalte "Erstellt von" der Uebersicht. FOLIO$_TAX.INSERT_USER
-- ist bei jedem Beleg gefuellt und nennt, wer ihn ERZEUGT hat. UPDATE_USER war
-- in 3.761 Belegen ausnahmslos gleich, ein Nachdruck hinterlaesst keinen
-- Benutzer am Beleg (gemessen 21.12.2026) — "gedruckt von" gibt OPERA nicht her.
--
-- Der Name steht NICHT in APPLICATION$_USER selbst: APP_USER_DESCRIPTION, NAME
-- und TITLE waren bei allen 22 Erstellern leer. Er kommt ueber PERSON_NAME_ID
-- aus NAME, alle 22 loesten dort mit Vor- und Nachnamen auf. Rueckfall ist der
-- Login.
--
-- EIGENE ABFRAGE, nicht in invoice_list.sql: Ob der lesende Benutzer der
-- Anwendung APPLICATION$_USER lesen darf, ist je Haus offen. Ein fehlendes
-- Recht (ORA-00942/01031) darf das Einlesen nicht anhalten — hier bleibt dann
-- nur der Name leer.
SELECT u.app_user_id                                          AS benutzer_id,
       u.app_user                                             AS login,
       TRIM(TRIM(NVL(n.xfirst_name, n."FIRST")) || ' ' ||
            TRIM(NVL(n.xlast_name, n."LAST")))               AS voller_name
  FROM @SCHEMA@.application$_user u
  LEFT JOIN @SCHEMA@.name n
    ON n.name_id = u.person_name_id
 WHERE u.app_user_id = :benutzer_id
