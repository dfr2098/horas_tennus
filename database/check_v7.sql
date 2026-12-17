\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE
    a uuid; b uuid; c uuid; s uuid; p uuid; u uuid;
    start_ms bigint := floor(extract(epoch FROM clock_timestamp()) * 1000);
BEGIN
    IF EXISTS (SELECT FROM information_schema.columns WHERE table_schema='hora'
       AND column_name='id' AND column_default IS DISTINCT FROM 'hora.uuid_v7()')
    THEN RAISE EXCEPTION 'Default UUID incorrecto'; END IF;
    IF (SELECT count(DISTINCT hora.uuid_v7()) FROM generate_series(1,1000)) <> 1000
    THEN RAISE EXCEPTION 'UUID repetido'; END IF;
    INSERT INTO hora.company(legal_name,rfc) VALUES('V7','test') RETURNING id INTO a;
    INSERT INTO hora.company(legal_name,rfc) VALUES('Otra','otra') RETURNING id INTO b;
    INSERT INTO hora.site(company_id,name,timezone,kind) VALUES(a,'S','UTC','test') RETURNING id INTO s;
    INSERT INTO hora.project(company_id,name) VALUES(a,'P') RETURNING id INTO p;
    INSERT INTO hora.client(company_id,name) VALUES(a,'C') RETURNING id INTO c;
    INSERT INTO hora.client_site(company_id,client_id,site_id) VALUES(a,c,s);
    INSERT INTO hora.client_project(company_id,client_id,project_id) VALUES(a,c,p);
    INSERT INTO hora.project_site(company_id,project_id,site_id) VALUES(a,p,s) RETURNING id INTO u;
    IF u::text !~ '^.{14}7...-[89ab]' OR
       ('x'||left(replace(u::text,'-',''),12))::bit(48)::bigint NOT BETWEEN start_ms
        AND floor(extract(epoch FROM clock_timestamp()) * 1000)
    THEN RAISE EXCEPTION 'Versión, variante o tiempo incorrectos'; END IF;
    BEGIN
        INSERT INTO hora.project_site(company_id,project_id,site_id) VALUES(a,p,s);
        RAISE EXCEPTION 'Vínculo repetido';
    EXCEPTION WHEN unique_violation THEN NULL; END;
    BEGIN
        INSERT INTO hora.client_site(company_id,client_id,site_id) VALUES(b,c,s);
        RAISE EXCEPTION 'Cruce de empresas';
    EXCEPTION WHEN foreign_key_violation THEN NULL; END;
END $$;
ROLLBACK;
