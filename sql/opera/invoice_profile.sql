-- invoice_profile.sql — Profildaten des Rechnungsempfaengers zur Anzeige
-- Bindvariablen: :bill_no, :resort, :leitweg_typ, :erechnung_typ
-- Dient der Sichtpruefung durch den Anwender, bevor er versendet.

-- Alternate Name (NAME_E.XCOMPANY_NAME/XLAST_NAME/XFIRST_NAME): ist er
-- gefuellt, gilt er statt des normalen Feldes — dort steht der Name oft
-- ohne Umlaute (Vorgabe des Hauses, 04.12.2026).
SELECT n.name_id,
       -- NAME hat keine Spalte NAME: bei Firmen steht der Name in COMPANY,
       -- bei Personen in LAST/FIRST. LAST und FIRST sind in Anfuehrungszeichen,
       -- weil beides in Oracle auch Schluesselwoerter sind.
       COALESCE(NVL(n.xcompany_name, n.company), n.legal_company, TRIM(TRIM(NVL(n.xlast_name, n."LAST")) || CASE WHEN NVL(n.xfirst_name, n."FIRST") IS NOT NULL THEN ', ' || NVL(n.xfirst_name, n."FIRST") END)) AS name,
       NVL(n.xfirst_name, n."FIRST")                     AS first,
       NVL(n.xcompany_name, n.company) AS company,
       n.legal_company,
       -- Zweite und dritte Namenszeile, nur bei Firmen (opera.profil haengt
       -- sie an den Firmennamen, wie in der XRechnung seit 1.5.0).
       CASE WHEN NVL(n.xcompany_name, n.company) IS NOT NULL THEN n.name2 END AS name2,
       CASE WHEN NVL(n.xcompany_name, n.company) IS NOT NULL THEN n.name3 END AS name3,
       n.name_type,
       n.tax1_no,
       n.tax2_no,
       n.language,
       (SELECT MAX(m.membership_card_no)
          FROM @SCHEMA@.memberships m
         WHERE m.name_id = n.name_id
           AND m.membership_type = :leitweg_typ
           AND (m.inactive_date   IS NULL OR m.inactive_date   > SYSDATE)
           AND (m.expiration_date IS NULL OR m.expiration_date > SYSDATE)) AS leitweg_id,
       (SELECT MAX(m.membership_type)
          FROM @SCHEMA@.memberships m
         WHERE m.name_id = n.name_id
           AND m.membership_type IN (:leitweg_typ, :erechnung_typ)
           AND (m.inactive_date   IS NULL OR m.inactive_date   > SYSDATE)
           AND (m.expiration_date IS NULL OR m.expiration_date > SYSDATE)) AS erechnung_kennzeichen,
       a.address1, a.address2, a.city, a.zip_code, a.country,
       (SELECT COUNT(*) FROM @SCHEMA@.name_phone p
         WHERE p.name_id = n.name_id AND p.phone_role = 'EMAIL') AS anzahl_mails
  FROM @SCHEMA@.name n
  LEFT JOIN @SCHEMA@.name_address a
    ON a.name_id = n.name_id AND a.primary_yn = 'Y'
 WHERE n.name_id = (SELECT NVL(payee_name_id, name_id)
                      FROM @SCHEMA@.folio$_tax WHERE bill_no = :bill_no AND resort = :resort
                        AND folio_no = :folio_no)   -- siehe invoice_folio.sql
