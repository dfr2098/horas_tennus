\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    a uuid; b uuid; p uuid; q uuid; t uuid;
BEGIN
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Tel A','A','tel-a') RETURNING id INTO a;
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Tel B','B','tel-b') RETURNING id INTO b;
    INSERT INTO hora.person(company_id,name,curp_ciphertext,curp_token) VALUES(a,'Uno','x','y1') RETURNING id INTO p;
    INSERT INTO hora.person(company_id,name,curp_ciphertext,curp_token) VALUES(a,'Dos','x','y2') RETURNING id INTO q;
    INSERT INTO hora.phone(company_id,person_id,kind,whatsapp,number_ciphertext,number_token,last4,actor_ref)
        VALUES(a,p,'movil',true,'c','tok1','5678','demo') RETURNING id INTO t;
    BEGIN
        INSERT INTO hora.phone(company_id,person_id,kind,number_ciphertext,number_token,last4,actor_ref)
            VALUES(a,p,'trabajo','c','tok1','5678','demo');
        RAISE EXCEPTION 'Número repetido en la misma persona';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.phone(company_id,person_id,kind,whatsapp,number_ciphertext,number_token,last4,actor_ref)
            VALUES(a,q,'movil',true,'c','tok1','5678','demo');
        RAISE EXCEPTION 'WhatsApp compartido entre personas';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    INSERT INTO hora.phone(company_id,person_id,kind,number_ciphertext,number_token,last4,actor_ref)
        VALUES(a,q,'fijo','c','tok1','5678','demo');
    BEGIN
        INSERT INTO hora.phone(company_id,person_id,kind,whatsapp,number_ciphertext,number_token,last4,actor_ref)
            VALUES(a,q,'fijo',true,'c','tok2','1111','demo');
        RAISE EXCEPTION 'Fijo con WhatsApp aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.phone(company_id,person_id,kind,number_ciphertext,number_token,last4,actor_ref)
            VALUES(a,q,'satelital','c','tok3','1111','demo');
        RAISE EXCEPTION 'Tipo desconocido aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.phone(company_id,person_id,kind,number_ciphertext,number_token,last4,actor_ref)
            VALUES(a,q,'movil','c','tok4','12a4','demo');
        RAISE EXCEPTION 'Terminación inválida aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        UPDATE hora.phone SET removed_at=clock_timestamp() WHERE id=t;
        RAISE EXCEPTION 'Baja sin responsable aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;
    UPDATE hora.phone SET removed_at=clock_timestamp(),removed_by='demo' WHERE id=t;
    INSERT INTO hora.phone(company_id,person_id,kind,whatsapp,number_ciphertext,number_token,last4,actor_ref)
        VALUES(a,p,'movil',true,'c','tok1','5678','demo');
    BEGIN
        INSERT INTO hora.phone(company_id,person_id,kind,number_ciphertext,number_token,last4,actor_ref)
            VALUES(b,p,'movil','c','tok5','1111','demo');
        RAISE EXCEPTION 'Persona de otra empresa aceptada';
    EXCEPTION WHEN foreign_key_violation THEN NULL; END;

    IF NOT has_table_privilege('attendance_app','hora.phone','INSERT')
       OR has_table_privilege('attendance_app','hora.phone','DELETE')
       OR NOT has_column_privilege('attendance_app','hora.phone','removed_at','UPDATE')
       OR has_column_privilege('attendance_app','hora.phone','number_ciphertext','UPDATE')
       OR has_column_privilege('attendance_app','hora.phone','whatsapp','UPDATE')
       OR has_table_privilege('attendance_probe','hora.phone','SELECT') THEN
        RAISE EXCEPTION 'Privilegios del rol de aplicación incorrectos'; END IF;
END $$;
SELECT id AS b FROM hora.company WHERE code='tel-b' \gset
SET LOCAL ROLE attendance_app;
SET LOCAL hora.company_id = :'b';
DO $$ BEGIN
    IF EXISTS (SELECT FROM hora.phone) THEN RAISE EXCEPTION 'Fuga de teléfonos entre empresas'; END IF;
END $$;
ROLLBACK;
