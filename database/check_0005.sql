\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    a uuid; b uuid; p uuid; e uuid; s uuid; v uuid; pol uuid; ev uuid; rev uuid; r uuid;
BEGIN
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Jornada A','A','jornada-a') RETURNING id INTO a;
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Jornada B','B','jornada-b') RETURNING id INTO b;
    IF (SELECT count(*) FROM hora.policy WHERE company_id=a AND code='mx-jornada') <> 5 THEN
        RAISE EXCEPTION 'Faltan políticas anuales'; END IF;
    IF EXISTS (SELECT FROM hora.company c WHERE (SELECT count(*) FROM hora.policy x
               WHERE x.company_id=c.id AND x.code='mx-jornada') <> 5) THEN
        RAISE EXCEPTION 'Empresa sin políticas de jornada'; END IF;
    IF (SELECT array_agg((parameters->>'weekly')::int || '/' || (parameters->>'extra_weekly') ORDER BY lower(valid))
        FROM hora.policy WHERE company_id=a AND code='mx-jornada')
       IS DISTINCT FROM ARRAY['48/9','46/9','44/10','42/11','40/12'] THEN
        RAISE EXCEPTION 'Límites anuales incorrectos'; END IF;
    IF (SELECT lower(valid) FROM hora.policy WHERE company_id=a AND code='mx-jornada' ORDER BY lower(valid) LIMIT 1)
       <> date '2026-05-01' OR EXISTS (SELECT FROM hora.policy WHERE company_id=a AND code='mx-jornada'
       AND upper(valid) IS NULL AND lower(valid) <> date '2030-01-01') THEN
        RAISE EXCEPTION 'Vigencias incorrectas'; END IF;
    SELECT id INTO pol FROM hora.policy WHERE company_id=a AND code='mx-jornada' AND valid @> date '2026-12-01';

    INSERT INTO hora.person(company_id,name,curp_ciphertext,curp_token) VALUES(a,'Demo','x','y') RETURNING id INTO p;
    INSERT INTO hora.employment(company_id,person_id,hired_on) VALUES(a,p,date '2026-11-01') RETURNING id INTO e;
    INSERT INTO hora.schedule(company_id,code,name) VALUES(a,'NOC','Nocturno') RETURNING id INTO s;
    INSERT INTO hora.schedule_version(company_id,schedule_id,version,days,actor_ref)
        VALUES(a,s,1,'[{"day":1,"start":"22:00","end":"06:00","break":30}]','demo') RETURNING id INTO v;
    BEGIN
        INSERT INTO hora.assignment(company_id,employment_id,modality,schedule,valid,schedule_id,schedule_version_id,planning)
            VALUES(a,e,'campo','{}',daterange(date '2026-11-01',NULL),s,v,'rol');
        RAISE EXCEPTION 'Rol con horario fijo aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.assignment(company_id,employment_id,modality,schedule,valid)
            VALUES(a,e,'campo','{}',daterange(date '2026-11-01',NULL));
        RAISE EXCEPTION 'Horario semanal sin versión aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.assignment(company_id,employment_id,modality,schedule,valid,planning)
            VALUES(a,e,'campo','{}',daterange(date '2026-11-01',NULL),'turnos');
        RAISE EXCEPTION 'Planificación desconocida aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;
    INSERT INTO hora.assignment(company_id,employment_id,modality,schedule,valid,planning)
        VALUES(a,e,'teletrabajo','{}',daterange(date '2026-11-01',NULL),'libre');

    INSERT INTO hora.event(company_id,employment_id,operation_id,kind,folio,actor_ref,channel,policy_id,
        validation,occurred_at,received_at,work_date,timezone)
        VALUES(a,e,gen_random_uuid(),'shift.started','J1','demo','web',pol,'sin_ubicacion',
               timestamptz '2026-12-01 22:00-06',now(),date '2026-12-01','America/Mexico_City') RETURNING id INTO ev;
    INSERT INTO hora.shift_revision(company_id,employment_id,shift_id,revision,policy_id,started_at,ended_at,
        ordinary_seconds,extra_seconds,work_date,timezone,day_type,worked_seconds,break_seconds,night_seconds,actor_ref)
        VALUES(a,e,ev,1,pol,timestamptz '2026-12-01 22:00-06',timestamptz '2026-12-02 07:00-06',25200,3600,
               date '2026-12-01','America/Mexico_City','nocturna',28800,0,28800,'demo') RETURNING id INTO rev;
    BEGIN
        INSERT INTO hora.shift_revision(company_id,employment_id,shift_id,revision,policy_id,started_at,day_type)
            VALUES(a,e,ev,2,pol,now(),'vespertina');
        RAISE EXCEPTION 'Tipo de jornada desconocido aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    INSERT INTO hora.overtime(company_id,employment_id,revision_id,policy_id,work_date,week_start,kind,seconds)
        VALUES(a,e,rev,pol,date '2026-12-01',date '2026-11-30','doble',3600);
    BEGIN
        INSERT INTO hora.overtime(company_id,employment_id,revision_id,policy_id,work_date,week_start,kind,seconds)
            VALUES(a,e,rev,pol,date '2026-12-01',date '2026-11-30','doble',60);
        RAISE EXCEPTION 'Tipo de extra repetido en la misma revisión';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.overtime(company_id,employment_id,revision_id,policy_id,work_date,week_start,kind,seconds)
            VALUES(a,e,rev,pol,date '2026-12-01',date '2026-11-30','sencilla',60);
        RAISE EXCEPTION 'Tipo de extra desconocido aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.overtime(company_id,employment_id,revision_id,policy_id,work_date,week_start,kind,seconds)
            VALUES(a,e,rev,pol,date '2026-12-01',date '2026-11-23','triple',60);
        RAISE EXCEPTION 'Semana inconsistente aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;
    BEGIN
        UPDATE hora.overtime SET seconds=1;
        RAISE EXCEPTION 'Se permitió modificar horas extra';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;

    BEGIN
        INSERT INTO hora.overtime_authorization(company_id,employment_id,work_date,kind,max_minutes,reason,actor_ref)
            VALUES(a,e,date '2026-12-01','extra',721,'Cierre','demo');
        RAISE EXCEPTION 'Autorización mayor a 12 horas aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;
    INSERT INTO hora.overtime_authorization(company_id,employment_id,work_date,kind,max_minutes,reason,actor_ref)
        VALUES(a,e,date '2026-12-01','extra',120,'Cierre','demo');
    BEGIN
        DELETE FROM hora.overtime_authorization;
        RAISE EXCEPTION 'Se permitió borrar una autorización';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;

    BEGIN
        INSERT INTO hora.roster_shift(company_id,employment_id,work_date,starts_at,ends_at,actor_ref)
            VALUES(a,e,date '2026-12-01',timestamptz '2026-12-01 22:00-06',timestamptz '2026-12-03 06:00-06','demo');
        RAISE EXCEPTION 'Turno mayor a 24 horas aceptado';
    EXCEPTION WHEN check_violation THEN NULL; END;
    INSERT INTO hora.roster_shift(company_id,employment_id,work_date,starts_at,ends_at,break_minutes,actor_ref)
        VALUES(a,e,date '2026-12-01',timestamptz '2026-12-01 22:00-06',timestamptz '2026-12-02 06:00-06',30,'demo')
        RETURNING id INTO r;
    BEGIN
        INSERT INTO hora.roster_shift(company_id,employment_id,work_date,starts_at,ends_at,cancelled,actor_ref)
            VALUES(a,e,date '2026-12-01',timestamptz '2026-12-01 22:00-06',timestamptz '2026-12-02 06:00-06',true,'demo');
        RAISE EXCEPTION 'Cancelación sin turno original aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;
    INSERT INTO hora.roster_shift(company_id,employment_id,work_date,starts_at,ends_at,replaces_id,cancelled,actor_ref)
        VALUES(a,e,date '2026-12-01',timestamptz '2026-12-01 22:00-06',timestamptz '2026-12-02 06:00-06',r,true,'demo');
    BEGIN
        INSERT INTO hora.roster_shift(company_id,employment_id,work_date,starts_at,ends_at,replaces_id,cancelled,actor_ref)
            VALUES(a,e,date '2026-12-01',timestamptz '2026-12-01 22:00-06',timestamptz '2026-12-02 06:00-06',r,true,'demo');
        RAISE EXCEPTION 'Doble reemplazo aceptado';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    BEGIN
        UPDATE hora.roster_shift SET cancelled=false;
        RAISE EXCEPTION 'Se permitió modificar el rol';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL; END;

    IF NOT has_table_privilege('attendance_app','hora.overtime','INSERT')
       OR NOT has_table_privilege('attendance_app','hora.roster_shift','INSERT')
       OR NOT has_table_privilege('attendance_app','hora.policy','SELECT')
       OR has_table_privilege('attendance_app','hora.policy','INSERT')
       OR has_table_privilege('attendance_app','hora.overtime','UPDATE')
       OR has_table_privilege('attendance_app','hora.overtime_authorization','DELETE')
       OR has_table_privilege('attendance_app','hora.roster_shift','UPDATE')
       OR has_table_privilege('attendance_app','hora.shift_revision','UPDATE')
       OR has_function_privilege('attendance_app','hora.seed_policies(uuid)','EXECUTE') THEN
        RAISE EXCEPTION 'Privilegios del rol de aplicación incorrectos'; END IF;
END $$;
SELECT id AS b FROM hora.company WHERE code='jornada-b' \gset
SET LOCAL ROLE attendance_app;
SET LOCAL hora.company_id = :'b';
DO $$ BEGIN
    IF (SELECT count(*) FROM hora.policy WHERE code='mx-jornada') <> 5 OR EXISTS (SELECT FROM hora.overtime)
       OR EXISTS (SELECT FROM hora.overtime_authorization) OR EXISTS (SELECT FROM hora.roster_shift)
       OR EXISTS (SELECT FROM hora.shift_revision) THEN
        RAISE EXCEPTION 'Fuga de jornadas entre empresas'; END IF;
END $$;
ROLLBACK;
