\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    a uuid; b uuid; s uuid; f uuid; g uuid;
BEGIN
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Geo A','GA','geo-a') RETURNING id INTO a;
    INSERT INTO hora.company(legal_name,rfc,code) VALUES('Geo B','GB','geo-b') RETURNING id INTO b;
    INSERT INTO hora.site(company_id,name,kind,timezone) VALUES(a,'Planta','planta','America/Mexico_City')
        RETURNING id INTO s;

    INSERT INTO hora.fence(company_id,site_id,valid,area,tolerance_m,actor_ref)
        VALUES(a,s,tstzrange(clock_timestamp(),NULL),
            ST_GeomFromText('MULTIPOLYGON(((0 0,0 1,1 1,1 0,0 0)))',4326),25,'demo')
        RETURNING id INTO f;
    BEGIN
        INSERT INTO hora.fence(company_id,site_id,valid,area,tolerance_m,actor_ref)
            VALUES(a,s,tstzrange(clock_timestamp(),NULL),
                ST_GeomFromText('MULTIPOLYGON(((2 2,2 3,3 3,3 2,2 2)))',4326),0,'demo');
        RAISE EXCEPTION 'Solape de geocerca aceptado';
    EXCEPTION WHEN exclusion_violation THEN NULL; END;

    UPDATE hora.fence SET valid=tstzrange(lower(valid),clock_timestamp(),'[)') WHERE id=f;
    INSERT INTO hora.fence(company_id,site_id,valid,area,exclusion,tolerance_m,actor_ref)
        VALUES(a,s,tstzrange(clock_timestamp(),NULL),
            ST_GeomFromText('MULTIPOLYGON(((0 0,0 2,2 2,2 0,0 0)))',4326),
            ST_GeomFromText('MULTIPOLYGON(((0.4 0.4,0.4 0.6,0.6 0.6,0.6 0.4,0.4 0.4)))',4326),
            50,'demo') RETURNING id INTO g;

    BEGIN
        INSERT INTO hora.fence(company_id,site_id,valid,area,tolerance_m,actor_ref)
            VALUES(a,s,tstzrange(clock_timestamp(),NULL),
                ST_GeomFromText('POLYGON((0 0,1 1,0 1,1 0,0 0))',4326),0,'demo');
        RAISE EXCEPTION 'Área inválida aceptada';
    EXCEPTION WHEN check_violation THEN NULL; END;

    IF NOT (ST_Covers((SELECT area FROM hora.fence WHERE id=g), ST_SetSRID(ST_MakePoint(0.1,0.1),4326))
        AND ST_Covers((SELECT exclusion FROM hora.fence WHERE id=g), ST_SetSRID(ST_MakePoint(0.5,0.5),4326))
        AND NOT ST_Covers((SELECT area FROM hora.fence WHERE id=g), ST_SetSRID(ST_MakePoint(3,3),4326))) THEN
        RAISE EXCEPTION 'Clasificación espacial falló';
    END IF;

    IF NOT has_table_privilege('attendance_app','hora.fence','SELECT')
       OR NOT has_table_privilege('attendance_app','hora.fence','INSERT')
       OR NOT has_column_privilege('attendance_app','hora.fence','valid','UPDATE')
       OR has_table_privilege('attendance_app','hora.fence','DELETE') THEN
        RAISE EXCEPTION 'Privilegios de fence incompletos';
    END IF;
END $$;
SELECT id AS a FROM hora.company WHERE code='geo-a' \gset
SELECT id AS b FROM hora.company WHERE code='geo-b' \gset
SET LOCAL ROLE attendance_app;
SET LOCAL hora.company_id = :'a';
DO $$ BEGIN
    IF (SELECT count(*) FROM hora.fence) < 1 THEN RAISE EXCEPTION 'RLS oculta fence propia'; END IF;
END $$;
SET LOCAL hora.company_id = :'b';
DO $$ BEGIN
    IF EXISTS(SELECT FROM hora.fence) THEN RAISE EXCEPTION 'Fuga de fence entre empresas'; END IF;
END $$;
RESET ROLE;
ROLLBACK;
