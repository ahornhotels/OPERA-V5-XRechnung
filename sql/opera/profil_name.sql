-- profil_name.sql — der Name zu einer Profilnummer
-- Bindvariable: :name_id
--
-- Fuer die Pflegeliste. Auf dem Beleg steht COMPANY_NAME oft nicht, am Profil
-- aber sehr wohl — der Empfang soll nach einem Kunden suchen koennen und
-- nicht nach einer Nummer.
--
-- NAME hat keine Spalte NAME: bei Firmen steht der Name in COMPANY, bei
-- Personen in LAST/FIRST. Beide Spalten stehen in Anfuehrungszeichen, weil
-- LAST und FIRST in Oracle auch Schluesselwoerter sind.

-- Alternate Name (NAME_E.XCOMPANY_NAME/XLAST_NAME/XFIRST_NAME): ist er
-- gefuellt, gilt er statt des normalen Feldes — dort steht der Name oft
-- ohne Umlaute (Vorgabe des Hauses, 04.12.2026).
SELECT COALESCE(NVL(n.xcompany_name, n.company),
                n.legal_company,
                TRIM(TRIM(NVL(n.xlast_name, n."LAST")) || CASE WHEN NVL(n.xfirst_name, n."FIRST") IS NOT NULL
                                            THEN ', ' || NVL(n.xfirst_name, n."FIRST") END))   AS name,
       n.name_type
  FROM @SCHEMA@.name n
 WHERE n.name_id = :name_id
