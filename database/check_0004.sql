\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    a uuid; b uuid; p uuid; e uuid; s uuid; v uuid; sb uuid;
BEGIN
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Web A','A','web-a') RETURNING id INTO a;
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Web B','B','web-b') RETURNING id INTO b;
    IF (SELECT timezone FROM hora.company WHERE id=a) <> 'America/Mexico_City' THEN
        RAISE EXCEPTION 'Zona horaria por omisión incorrecta'; END IF;
    BEGIN
        INSERT INTO hora.company(legal_name,rfc,code) VALUES('Otra','C','web-a');
        RAISE EXCEPTION 'Código repetido';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.company(legal_name,rfc,code) VALUES('Otra','C','Mayus');
        RAISE EXCEPTION 'Código inválido';
    EXCEPTION WHEN check_violation THEN NULL; END;
    IF hora.company_for_login('web-a') IS DISTINCT FROM a OR hora.company_for_login('nada') IS NOT NULL THEN
        RAISE EXCEPTION 'Resolución de código incorrecta'; END IF;

    INSERT INTO hora.person(company_id,name,curp_ciphertext,curp_token) VALUES(a,'Demo','x','y') RETURNING id INTO p;
    INSERT INTO hora.employment(company_id,person_id,hired_on) VALUES(a,p,current_date) RETURNING id INTO e;
    BEGIN
        UPDATE hora.employment SET end_reason='sin fecha' WHERE id=e;
        RAISE EXCEPTION 'Motivo sin fecha de baja';
    EXCEPTION WHEN check_violation THEN NULL; END;

    INSERT INTO hora.schedule(company_id,code,name) VALUES(a,'MAT','Matutino') RETURNING id INTO s;
    INSERT INTO hora.schedule(company_id,code,name) VALUES(b,'MAT','Matutino') RETURNING id INTO sb;
    INSERT INTO hora.schedule_version(company_id,schedule_id,version,days,actor_ref)
        VALUES(a,s,1,'[{"day":1,"start":"08:00","end":"17:00","break":60}]','demo') RETURNING id INTO v;
    BEGIN
        UPDATE hora.schedule_version SET days='[]';
        RAISE EXCEPTION 'Se permitió modificar una versión';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
    BEGIN
        INSERT INTO hora.schedule_version(company_id,schedule_id,version,days,actor_ref)
            VALUES(a,s,1,'[{"day":2}]','demo');
        RAISE EXCEPTION 'Versión repetida';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.assignment(company_id,employment_id,modality,schedule,valid,schedule_id,schedule_version_id)
            VALUES(a,e,'teletrabajo','{}',daterange(current_date,NULL),sb,v);
        RAISE EXCEPTION 'Horario de otra empresa aceptado';
    EXCEPTION WHEN foreign_key_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.assignment(company_id,employment_id,modality,schedule,valid,schedule_id)
            VALUES(a,e,'teletrabajo','{}',daterange(current_date,NULL),s);
        RAISE EXCEPTION 'Horario sin versión aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    INSERT INTO hora.assignment(company_id,employment_id,modality,schedule,valid,schedule_id,schedule_version_id)
        VALUES(a,e,'teletrabajo','{}',daterange(current_date,NULL),s,v);

    IF has_function_privilege('attendance_probe','hora.company_for_login(text)','EXECUTE')
       OR NOT has_function_privilege('attendance_app','hora.company_for_login(text)','EXECUTE')
       OR has_table_privilege('attendance_app','hora.schedule_version','UPDATE')
       OR has_table_privilege('attendance_app','hora.assignment','DELETE')
       OR has_table_privilege('attendance_app','hora.company','UPDATE') THEN
        RAISE EXCEPTION 'Privilegios del rol de aplicación incorrectos'; END IF;
END $$;
SELECT id AS b FROM hora.company WHERE code='web-b' \gset
SET LOCAL ROLE attendance_app;
SET LOCAL hora.company_id = :'b';
DO $$ BEGIN
    IF (SELECT count(*) FROM hora.schedule) <> 1 OR EXISTS (SELECT FROM hora.schedule_version)
       OR EXISTS (SELECT FROM hora.assignment) THEN
        RAISE EXCEPTION 'Fuga de horarios entre empresas'; END IF;
END $$;
ROLLBACK;
