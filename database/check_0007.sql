\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    a uuid; b uuid; p uuid; e uuid; r uuid; s uuid; h uuid;
BEGIN
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Aus A','A','aus-a') RETURNING id INTO a;
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Aus B','B','aus-b') RETURNING id INTO b;
    INSERT INTO hora.person(company_id,name,curp_ciphertext,curp_token) VALUES(a,'Uno','x','y1') RETURNING id INTO p;
    INSERT INTO hora.employment(company_id,person_id,hired_on) VALUES(a,p,'2024-01-01') RETURNING id INTO e;

    INSERT INTO hora.holiday(company_id,day,kind,name,actor_ref) VALUES(a,'2027-06-06','eleccion','Elección','demo')
        RETURNING id INTO h;
    BEGIN
        INSERT INTO hora.holiday(company_id,day,kind,name,actor_ref) VALUES(a,'2027-06-06','empresa','Otro','demo');
        RAISE EXCEPTION 'Día repetido aceptado';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.holiday(company_id,day,kind,name,actor_ref) VALUES(a,'2027-06-07','ley','Ley','demo');
        RAISE EXCEPTION 'Día de ley almacenado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        UPDATE hora.holiday SET removed_at=clock_timestamp() WHERE id=h;
        RAISE EXCEPTION 'Baja sin responsable aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;
    UPDATE hora.holiday SET removed_at=clock_timestamp(),removed_by='demo' WHERE id=h;
    INSERT INTO hora.holiday(company_id,day,kind,name,actor_ref) VALUES(a,'2027-06-06','eleccion','Elección','demo');

    BEGIN
        INSERT INTO hora.leave_request(company_id,employment_id,kind,first_day,last_day,days,actor_ref)
            VALUES(a,e,'permiso','2027-01-04','2027-01-04',1,'demo');
        RAISE EXCEPTION 'Permiso sin motivo aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.leave_request(company_id,employment_id,kind,first_day,last_day,days,actor_ref)
            VALUES(a,e,'vacaciones','2027-01-04','2027-01-04',0,'demo');
        RAISE EXCEPTION 'Vacaciones sin días aceptadas';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.leave_request(company_id,employment_id,kind,first_day,last_day,days,actor_ref)
            VALUES(a,e,'vacaciones','2027-01-08','2027-01-04',1,'demo');
        RAISE EXCEPTION 'Periodo invertido aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.leave_request(company_id,employment_id,kind,first_day,last_day,days,actor_ref)
            VALUES(a,e,'vacaciones','2027-01-04','2027-01-05',3,'demo');
        RAISE EXCEPTION 'Más días que el periodo aceptados';
    EXCEPTION WHEN check_violation THEN NULL; END;
    INSERT INTO hora.leave_request(company_id,employment_id,kind,first_day,last_day,days,actor_ref)
        VALUES(a,e,'vacaciones','2027-01-04','2027-01-08',5,'demo') RETURNING id INTO r;
    INSERT INTO hora.leave_request(company_id,employment_id,kind,first_day,last_day,days,reason_ciphertext,actor_ref)
        VALUES(a,e,'permiso','2027-02-08','2027-02-08',1,'c','demo') RETURNING id INTO s;

    BEGIN
        INSERT INTO hora.leave_decision(company_id,request_id,status,actor_ref) VALUES(a,r,'revocada','demo');
        RAISE EXCEPTION 'Revocación sin aprobación aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.leave_decision(company_id,request_id,status,actor_ref) VALUES(a,s,'rechazada','demo');
        RAISE EXCEPTION 'Rechazo sin motivo aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    INSERT INTO hora.leave_decision(company_id,request_id,status,actor_ref) VALUES(a,r,'aprobada','demo');
    BEGIN
        INSERT INTO hora.leave_decision(company_id,request_id,status,note,actor_ref) VALUES(a,r,'rechazada','x','demo');
        RAISE EXCEPTION 'Segunda decisión aceptada';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    INSERT INTO hora.leave_decision(company_id,request_id,status,note,actor_ref) VALUES(a,r,'revocada','Cambio','demo');
    BEGIN
        INSERT INTO hora.leave_decision(company_id,request_id,status,note,actor_ref) VALUES(a,r,'revocada','Otra','demo');
        RAISE EXCEPTION 'Doble revocación aceptada';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    BEGIN
        UPDATE hora.leave_request SET days=1 WHERE id=r;
        RAISE EXCEPTION 'Solicitud modificada';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
    BEGIN
        DELETE FROM hora.leave_decision WHERE request_id=r;
        RAISE EXCEPTION 'Decisión borrada';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;
    BEGIN
        INSERT INTO hora.leave_request(company_id,employment_id,kind,first_day,last_day,days,actor_ref)
            VALUES(b,e,'vacaciones','2027-01-04','2027-01-04',1,'demo');
        RAISE EXCEPTION 'Relación de otra empresa aceptada';
    EXCEPTION WHEN foreign_key_violation THEN NULL; END;

    IF NOT has_table_privilege('attendance_app','hora.leave_request','INSERT')
       OR has_table_privilege('attendance_app','hora.leave_request','UPDATE')
       OR has_table_privilege('attendance_app','hora.leave_decision','DELETE')
       OR NOT has_column_privilege('attendance_app','hora.holiday','removed_at','UPDATE')
       OR has_column_privilege('attendance_app','hora.holiday','day','UPDATE')
       OR has_table_privilege('attendance_app','hora.holiday','DELETE')
       OR has_table_privilege('attendance_probe','hora.leave_request','SELECT') THEN
        RAISE EXCEPTION 'Privilegios del rol de aplicación incorrectos'; END IF;
END $$;
SELECT id AS b FROM hora.company WHERE code='aus-b' \gset
SET LOCAL ROLE attendance_app;
SET LOCAL hora.company_id = :'b';
DO $$ BEGIN
    IF EXISTS (SELECT FROM hora.holiday) OR EXISTS (SELECT FROM hora.leave_request)
       OR EXISTS (SELECT FROM hora.leave_decision) THEN
        RAISE EXCEPTION 'Fuga de ausencias entre empresas'; END IF;
END $$;
ROLLBACK;
