-- Inicialización con psql 16. Ejecutar conectado a postgres, sin transacción externa.
\set ON_ERROR_STOP on
\getenv db_name POSTGRES_DB
\getenv db_owner POSTGRES_USER

-- Docker puede haber creado ya la base durante el primer arranque.
SELECT format('CREATE DATABASE %I OWNER %I', :'db_name', :'db_owner')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db_name')
\gexec

\connect :"db_name"
CREATE EXTENSION IF NOT EXISTS postgis;

-- Instalación inicial para psql. Alembic usa el bloque delimitado de la revisión 0001.
BEGIN;
SELECT pg_advisory_xact_lock(812041);
CREATE TABLE IF NOT EXISTS public.alembic_version (
    version_num varchar(32) PRIMARY KEY
);
SELECT NOT EXISTS (SELECT FROM public.alembic_version) AS instalar \gset
\if :instalar
-- BEGIN 0001
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA hora;
REVOKE ALL ON SCHEMA hora FROM PUBLIC;

CREATE TABLE hora.company (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    legal_name text NOT NULL CHECK (btrim(legal_name) <> ''),
    rfc text, employer_number text,
    CHECK (coalesce(nullif(btrim(rfc),''), nullif(btrim(employer_number),'')) IS NOT NULL)
);
CREATE TABLE hora.person (
    company_id uuid REFERENCES hora.company, id uuid DEFAULT gen_random_uuid(),
    name text NOT NULL, curp_ciphertext bytea NOT NULL, curp_token bytea NOT NULL,
    PRIMARY KEY (company_id,id), UNIQUE (company_id,curp_token)
);
CREATE TABLE hora.employment (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), person_id uuid NOT NULL,
    hired_on date NOT NULL, ended_on date,
    PRIMARY KEY (company_id,id),
    FOREIGN KEY (company_id,person_id) REFERENCES hora.person,
    CHECK (ended_on >= hired_on)
);
CREATE TABLE hora.terms (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), employment_id uuid NOT NULL,
    valid daterange NOT NULL CHECK (NOT isempty(valid) AND lower(valid) IS NOT NULL),
    position text NOT NULL, regime text NOT NULL,
    exemption_reason text, agreement_ref text, training_ref text,
    PRIMARY KEY (company_id,id), UNIQUE(company_id,employment_id,id),
    FOREIGN KEY (company_id,employment_id) REFERENCES hora.employment,
    EXCLUDE USING gist (company_id WITH =, employment_id WITH =, valid WITH &&)
);
CREATE TABLE hora.channel_link (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), employment_id uuid NOT NULL,
    channel text NOT NULL, receiver text NOT NULL, account_token bytea NOT NULL,
    linked_at timestamptz NOT NULL DEFAULT now(), revoked_at timestamptz,
    PRIMARY KEY (company_id,id),
    FOREIGN KEY (company_id,employment_id) REFERENCES hora.employment,
    CHECK (revoked_at >= linked_at)
);
CREATE UNIQUE INDEX active_link ON hora.channel_link(company_id,channel,receiver,account_token)
    WHERE revoked_at IS NULL;
CREATE TABLE hora.client (
    company_id uuid REFERENCES hora.company, id uuid DEFAULT gen_random_uuid(),
    name text NOT NULL, PRIMARY KEY(company_id,id)
);
CREATE TABLE hora.project (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), client_id uuid NOT NULL,
    name text NOT NULL, PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,client_id) REFERENCES hora.client
);
CREATE TABLE hora.site (
    company_id uuid REFERENCES hora.company, id uuid DEFAULT gen_random_uuid(),
    client_id uuid, FOREIGN KEY(company_id,client_id) REFERENCES hora.client,
    name text NOT NULL, timezone text NOT NULL, kind text NOT NULL,
    PRIMARY KEY (company_id,id)
);
CREATE TABLE hora.fence (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), site_id uuid NOT NULL,
    valid tstzrange NOT NULL CHECK (NOT isempty(valid) AND lower(valid) IS NOT NULL),
    area geometry(MultiPolygon,4326) NOT NULL,
    tolerance_m numeric NOT NULL DEFAULT 0 CHECK (tolerance_m >= 0),
    h3_resolution smallint CHECK (h3_resolution BETWEEN 0 AND 15),
    PRIMARY KEY (company_id,id), UNIQUE(company_id,site_id,id),
    FOREIGN KEY (company_id,site_id) REFERENCES hora.site,
    CHECK (ST_IsValid(area) AND NOT ST_IsEmpty(area)),
    EXCLUDE USING gist (company_id WITH =, site_id WITH =, valid WITH &&)
);
CREATE INDEX fence_area ON hora.fence USING gist(area);
CREATE TABLE hora.policy (
    company_id uuid REFERENCES hora.company, id uuid DEFAULT gen_random_uuid(),
    code text NOT NULL, source text NOT NULL, parameters jsonb NOT NULL,
    valid daterange NOT NULL CHECK (NOT isempty(valid) AND lower(valid) IS NOT NULL),
    PRIMARY KEY (company_id,id),
    EXCLUDE USING gist (company_id WITH =, code WITH =, valid WITH &&)
);
CREATE TABLE hora.account (
    company_id uuid REFERENCES hora.company, id uuid DEFAULT gen_random_uuid(),
    login_ref text NOT NULL, disabled_at timestamptz,
    PRIMARY KEY(company_id,id), UNIQUE(company_id,login_ref)
);
CREATE TABLE hora.role_grant (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), account_id uuid NOT NULL,
    role_name text NOT NULL, valid tstzrange NOT NULL CHECK (NOT isempty(valid)),
    site_id uuid, project_id uuid,
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,account_id) REFERENCES hora.account,
    FOREIGN KEY(company_id,site_id) REFERENCES hora.site,
    FOREIGN KEY(company_id,project_id) REFERENCES hora.project
);
CREATE TABLE hora.assignment (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), employment_id uuid NOT NULL,
    project_id uuid, FOREIGN KEY(company_id,project_id) REFERENCES hora.project,
    site_id uuid, modality text NOT NULL, schedule jsonb NOT NULL,
    valid daterange NOT NULL CHECK (NOT isempty(valid)),
    PRIMARY KEY (company_id,id),
    FOREIGN KEY (company_id,employment_id) REFERENCES hora.employment,
    FOREIGN KEY (company_id,site_id) REFERENCES hora.site
);
CREATE TABLE hora.inbox (
    company_id uuid REFERENCES hora.company, id uuid DEFAULT gen_random_uuid(),
    channel text NOT NULL, receiver text NOT NULL, object_type text NOT NULL,
    source_id text NOT NULL, digest bytea NOT NULL, content_encrypted bytea NOT NULL,
    received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    available_at timestamptz NOT NULL DEFAULT now(), processed_at timestamptz,
    PRIMARY KEY (company_id,id), UNIQUE(channel,receiver,object_type,source_id)
);
CREATE INDEX inbox_ready ON hora.inbox(available_at) WHERE processed_at IS NULL;
CREATE TABLE hora.event (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), employment_id uuid NOT NULL,
    operation_id uuid NOT NULL, kind text NOT NULL, folio text NOT NULL,
    actor_ref text NOT NULL, channel text NOT NULL, original_id uuid, terms_id uuid,
    policy_id uuid, site_id uuid, fence_id uuid, location geometry(Point,4326),
    h3 text, validation text NOT NULL, occurred_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    work_date date NOT NULL, timezone text NOT NULL, details jsonb NOT NULL DEFAULT '{}',
    PRIMARY KEY (company_id,id), UNIQUE(company_id,employment_id,id),
    UNIQUE(company_id,folio), UNIQUE(company_id,operation_id,kind),
    FOREIGN KEY (company_id,employment_id) REFERENCES hora.employment,
    FOREIGN KEY (company_id,employment_id,original_id) REFERENCES hora.event(company_id,employment_id,id),
    FOREIGN KEY (company_id,employment_id,terms_id) REFERENCES hora.terms(company_id,employment_id,id),
    FOREIGN KEY (company_id,policy_id) REFERENCES hora.policy,
    FOREIGN KEY (company_id,site_id) REFERENCES hora.site,
    FOREIGN KEY (company_id,site_id,fence_id) REFERENCES hora.fence(company_id,site_id,id),
    CHECK (fence_id IS NULL OR site_id IS NOT NULL),
    CHECK (original_id <> id AND (kind <> 'record.adjusted' OR original_id IS NOT NULL)),
    CHECK (location IS NULL OR (NOT ST_IsEmpty(location) AND ST_X(location) BETWEEN -180 AND 180
        AND ST_Y(location) BETWEEN -90 AND 90))
);
CREATE INDEX event_history ON hora.event(company_id,employment_id,occurred_at);
CREATE TABLE hora.event_source (
    company_id uuid, event_id uuid, inbox_id uuid,
    PRIMARY KEY(company_id,event_id,inbox_id),
    FOREIGN KEY(company_id,event_id) REFERENCES hora.event,
    FOREIGN KEY(company_id,inbox_id) REFERENCES hora.inbox
);
CREATE TABLE hora.shift_revision (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), employment_id uuid NOT NULL,
    shift_id uuid NOT NULL, revision integer NOT NULL CHECK (revision > 0),
    policy_id uuid NOT NULL, started_at timestamptz NOT NULL, ended_at timestamptz,
    ordinary_seconds integer CHECK (ordinary_seconds >= 0),
    extra_seconds integer CHECK (extra_seconds >= 0),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,employment_id,id),
    UNIQUE(company_id,employment_id,shift_id,revision),
    FOREIGN KEY(company_id,employment_id) REFERENCES hora.employment,
    FOREIGN KEY(company_id,policy_id) REFERENCES hora.policy,
    CHECK (ended_at >= started_at)
);
CREATE TABLE hora.shift_event (
    company_id uuid, employment_id uuid NOT NULL, revision_id uuid, event_id uuid,
    PRIMARY KEY(company_id,revision_id,event_id),
    FOREIGN KEY(company_id,employment_id,revision_id) REFERENCES hora.shift_revision(company_id,employment_id,id),
    FOREIGN KEY(company_id,employment_id,event_id) REFERENCES hora.event(company_id,employment_id,id)
);
CREATE TABLE hora.segment (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), revision_id uuid NOT NULL,
    kind text NOT NULL, span tstzrange NOT NULL CHECK (NOT isempty(span)), site_id uuid,
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,revision_id) REFERENCES hora.shift_revision,
    FOREIGN KEY(company_id,site_id) REFERENCES hora.site
);
CREATE TABLE hora.incident (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), employment_id uuid NOT NULL,
    event_id uuid, folio text NOT NULL, kind text NOT NULL, description_encrypted bytea NOT NULL,
    opened_at timestamptz NOT NULL DEFAULT now(), responsible_ref text,
    PRIMARY KEY(company_id,id), UNIQUE(company_id,folio),
    FOREIGN KEY(company_id,employment_id) REFERENCES hora.employment,
    FOREIGN KEY(company_id,employment_id,event_id) REFERENCES hora.event(company_id,employment_id,id)
);
CREATE TABLE hora.incident_action (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), incident_id uuid NOT NULL,
    actor_ref text NOT NULL, status text NOT NULL, reason text, evidence_ref text,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,incident_id) REFERENCES hora.incident
);
CREATE TABLE hora.outbox (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), event_id uuid NOT NULL,
    destination_token bytea NOT NULL, purpose text NOT NULL, content_encrypted bytea NOT NULL,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    available_at timestamptz NOT NULL DEFAULT now(), delivered_at timestamptz,
    PRIMARY KEY(company_id,id), UNIQUE(company_id,event_id,destination_token,purpose),
    FOREIGN KEY(company_id,event_id) REFERENCES hora.event
);
CREATE INDEX outbox_ready ON hora.outbox(available_at) WHERE delivered_at IS NULL;
CREATE TABLE hora.period_close (
    company_id uuid REFERENCES hora.company, id uuid DEFAULT gen_random_uuid(),
    period daterange NOT NULL CHECK (NOT isempty(period)), revision integer NOT NULL CHECK(revision > 0),
    actor_ref text NOT NULL, closed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,period,revision)
);
CREATE TABLE hora.document (
    company_id uuid, id uuid DEFAULT gen_random_uuid(), close_id uuid NOT NULL,
    issuer_ref text NOT NULL, issued_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    manifest jsonb NOT NULL, digest bytea NOT NULL, storage_ref text NOT NULL,
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,close_id) REFERENCES hora.period_close
);
CREATE TABLE hora.audit (
    company_id uuid REFERENCES hora.company, id uuid DEFAULT gen_random_uuid(),
    actor_ref text NOT NULL, action text NOT NULL, object_ref text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(), evidence_ref text,
    PRIMARY KEY(company_id,id)
);

CREATE FUNCTION hora.reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Append-only history' USING ERRCODE = '55000';
END $$;

DO $$
DECLARE t text;
BEGIN
    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname='hora' LOOP
        EXECUTE format('ALTER TABLE hora.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE hora.%I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant ON hora.%I USING (%I = nullif(current_setting(''hora.company_id'',true),'''')::uuid)', t,
            CASE WHEN t='company' THEN 'id' ELSE 'company_id' END);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['period_close','document','event','event_source','audit','shift_revision','shift_event','segment','incident_action'] LOOP
        EXECUTE format('CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE OR TRUNCATE ON hora.%I
                        FOR EACH STATEMENT EXECUTE FUNCTION hora.reject_change()', t);
    END LOOP;
END $$;
-- END 0001
INSERT INTO public.alembic_version VALUES ('0001');
\endif
COMMIT;

BEGIN;
SELECT pg_advisory_xact_lock(812041);
SELECT EXISTS (SELECT FROM public.alembic_version WHERE version_num='0001') AS actualizar \gset
\if :actualizar
-- BEGIN 0002
-- RFC 9562 §5.7. Los 48 bits iniciales son milisegundos UTC.
-- gen_random_uuid aporta la variante RFC y los 74 bits aleatorios restantes.
CREATE FUNCTION hora.uuid_v7() RETURNS uuid
LANGUAGE sql VOLATILE SET search_path = pg_catalog AS $$
    SELECT encode(
        substring(int8send(floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint) FROM 3)
        || set_byte(substring(raw FROM 7), 0, 112 | (get_byte(raw,6) & 15)),
        'hex')::uuid
    FROM (SELECT uuid_send(gen_random_uuid()) AS raw) AS entropy
$$;

DO $$
DECLARE t text;
BEGIN
    FOR t IN SELECT table_name FROM information_schema.columns
             WHERE table_schema='hora' AND column_name='id' AND data_type='uuid'
    LOOP
        EXECUTE format('ALTER TABLE hora.%I ALTER COLUMN id SET DEFAULT hora.uuid_v7()',t);
    END LOOP;
END $$;

CREATE TABLE hora.client_site (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(),
    client_id uuid NOT NULL, site_id uuid NOT NULL,
    PRIMARY KEY(company_id,id), UNIQUE(company_id,client_id,site_id),
    FOREIGN KEY(company_id,client_id) REFERENCES hora.client,
    FOREIGN KEY(company_id,site_id) REFERENCES hora.site
);
CREATE INDEX client_site_reverse ON hora.client_site(company_id,site_id);
CREATE TABLE hora.client_project (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(),
    client_id uuid NOT NULL, project_id uuid NOT NULL,
    PRIMARY KEY(company_id,id), UNIQUE(company_id,client_id,project_id),
    FOREIGN KEY(company_id,client_id) REFERENCES hora.client,
    FOREIGN KEY(company_id,project_id) REFERENCES hora.project
);
CREATE INDEX client_project_reverse ON hora.client_project(company_id,project_id);
CREATE TABLE hora.project_site (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(),
    project_id uuid NOT NULL, site_id uuid NOT NULL,
    PRIMARY KEY(company_id,id), UNIQUE(company_id,project_id,site_id),
    FOREIGN KEY(company_id,project_id) REFERENCES hora.project,
    FOREIGN KEY(company_id,site_id) REFERENCES hora.site
);
CREATE INDEX project_site_reverse ON hora.project_site(company_id,site_id);

-- Evitar lecturas parciales por RLS o cambios concurrentes durante la conversión.
SET LOCAL row_security = off;
LOCK TABLE hora.site, hora.project, hora.assignment IN ACCESS EXCLUSIVE MODE;
INSERT INTO hora.client_site(company_id,client_id,site_id)
    SELECT company_id,client_id,id FROM hora.site WHERE client_id IS NOT NULL;
INSERT INTO hora.client_project(company_id,client_id,project_id)
    SELECT company_id,client_id,id FROM hora.project;
INSERT INTO hora.project_site(company_id,project_id,site_id)
    SELECT DISTINCT company_id,project_id,site_id FROM hora.assignment
    WHERE project_id IS NOT NULL AND site_id IS NOT NULL;
ALTER TABLE hora.assignment ADD CONSTRAINT assignment_project_site_fk
    FOREIGN KEY(company_id,project_id,site_id) REFERENCES hora.project_site(company_id,project_id,site_id);
ALTER TABLE hora.site DROP COLUMN client_id;
ALTER TABLE hora.project DROP COLUMN client_id;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['client_site','client_project','project_site'] LOOP
        EXECUTE format('ALTER TABLE hora.%I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('ALTER TABLE hora.%I FORCE ROW LEVEL SECURITY',t);
        EXECUTE format('CREATE POLICY tenant ON hora.%I USING
            (company_id = nullif(current_setting(''hora.company_id'',true),'''')::uuid)',t);
    END LOOP;
END $$;
-- END 0002
UPDATE public.alembic_version SET version_num='0002' WHERE version_num='0001';
\endif
COMMIT;

BEGIN;
SELECT pg_advisory_xact_lock(812041);
SELECT EXISTS (SELECT FROM public.alembic_version WHERE version_num='0002') AS actualizar \gset
\if :actualizar
-- BEGIN 0003
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='attendance_app') THEN
        CREATE ROLE attendance_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname='attendance_app'
               AND (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole)) THEN
        RAISE EXCEPTION 'Privileged application role';
    END IF;
END $$;
ALTER TABLE hora.account
    ADD COLUMN password_hash text,
    ADD COLUMN otp_key bytea,
    ADD COLUMN otp_step bigint,
    ADD COLUMN failures integer NOT NULL DEFAULT 0,
    ADD COLUMN blocked_until timestamptz,
    ADD COLUMN employment_id uuid,
    ADD COLUMN invitation_hash bytea,
    ADD COLUMN invitation_until timestamptz,
    ADD FOREIGN KEY(company_id,employment_id) REFERENCES hora.employment;
CREATE TABLE hora.session (
    company_id uuid, id uuid DEFAULT hora.uuid_v7(), account_id uuid NOT NULL,
    token_hash bytea UNIQUE NOT NULL, expires_at timestamptz NOT NULL,
    revoked_at timestamptz, PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,account_id) REFERENCES hora.account
);
CREATE INDEX session_account ON hora.session(company_id,account_id) WHERE revoked_at IS NULL;
CREATE INDEX grants_account ON hora.role_grant(company_id,account_id);
CREATE UNIQUE INDEX active_employment ON hora.employment(company_id,person_id) WHERE ended_on IS NULL;
CREATE TABLE hora.privacy_record (
    company_id uuid, id uuid DEFAULT hora.uuid_v7(), employment_id uuid NOT NULL,
    notice_version text NOT NULL CHECK (btrim(notice_version)<>''),
    delivered_on date NOT NULL, evidence_ref text NOT NULL CHECK (btrim(evidence_ref)<>''),
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,employment_id) REFERENCES hora.employment
);
ALTER TABLE hora.session ENABLE ROW LEVEL SECURITY;
ALTER TABLE hora.session FORCE ROW LEVEL SECURITY;
ALTER TABLE hora.privacy_record ENABLE ROW LEVEL SECURITY;
ALTER TABLE hora.privacy_record FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON hora.session USING (company_id=nullif(current_setting('hora.company_id',true),'')::uuid);
CREATE POLICY tenant ON hora.privacy_record USING (company_id=nullif(current_setting('hora.company_id',true),'')::uuid);
GRANT USAGE ON SCHEMA hora TO attendance_app;
GRANT SELECT ON hora.company,hora.assignment TO attendance_app;
GRANT SELECT,INSERT ON hora.person,hora.employment,hora.terms,hora.account,hora.role_grant,
    hora.session,hora.privacy_record TO attendance_app;
GRANT UPDATE(ended_on) ON hora.employment TO attendance_app;
GRANT UPDATE(revoked_at) ON hora.session,hora.channel_link TO attendance_app;
GRANT SELECT ON hora.channel_link TO attendance_app;
GRANT UPDATE(password_hash,otp_key,otp_step,failures,blocked_until,disabled_at,invitation_hash,invitation_until)
    ON hora.account TO attendance_app;
GRANT INSERT ON hora.audit TO attendance_app;
CREATE TABLE hora.privacy_request (
    company_id uuid, id uuid DEFAULT hora.uuid_v7(), employment_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('acceso','rectificacion','cancelacion','oposicion')),
    requested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    resolved_at timestamptz, decision_ref text,
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,employment_id) REFERENCES hora.employment,
    CHECK ((resolved_at IS NULL)=(decision_ref IS NULL))
);
ALTER TABLE hora.privacy_request ENABLE ROW LEVEL SECURITY;
ALTER TABLE hora.privacy_request FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON hora.privacy_request USING (company_id=nullif(current_setting('hora.company_id',true),'')::uuid);
GRANT SELECT,INSERT,UPDATE(resolved_at,decision_ref) ON hora.privacy_request TO attendance_app;
-- END 0003
UPDATE public.alembic_version SET version_num='0003' WHERE version_num='0002';
\endif
COMMIT;

BEGIN;
SELECT pg_advisory_xact_lock(812041);
SELECT EXISTS (SELECT FROM public.alembic_version WHERE version_num='0003') AS actualizar \gset
\if :actualizar
-- BEGIN 0004
ALTER TABLE hora.company
    ADD COLUMN code text UNIQUE CHECK (code ~ '^[a-z0-9][a-z0-9-]{2,31}$'),
    ADD COLUMN timezone text NOT NULL DEFAULT 'America/Mexico_City';
ALTER TABLE hora.employment ADD COLUMN end_reason text
    CHECK (end_reason IS NULL OR (ended_on IS NOT NULL AND btrim(end_reason) <> ''));

-- El propietario de la migración omite RLS. Solo devuelve el ID asociado al código exacto.
CREATE FUNCTION hora.company_for_login(login_code text) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT id FROM hora.company WHERE code = login_code
$$;
REVOKE ALL ON FUNCTION hora.company_for_login(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hora.company_for_login(text) TO attendance_app;

CREATE TABLE hora.schedule (
    company_id uuid NOT NULL REFERENCES hora.company, id uuid DEFAULT hora.uuid_v7(),
    code text NOT NULL CHECK (code ~ '^[A-Z0-9][A-Z0-9_-]{0,19}$'),
    name text NOT NULL CHECK (btrim(name) <> ''),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,code)
);
CREATE TABLE hora.schedule_version (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(), schedule_id uuid NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    days jsonb NOT NULL CHECK (jsonb_typeof(days)='array' AND jsonb_array_length(days) BETWEEN 1 AND 7),
    actor_ref text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,schedule_id,id),
    UNIQUE(company_id,schedule_id,version),
    FOREIGN KEY(company_id,schedule_id) REFERENCES hora.schedule
);
CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE OR TRUNCATE ON hora.schedule_version
    FOR EACH STATEMENT EXECUTE FUNCTION hora.reject_change();
ALTER TABLE hora.assignment
    ADD COLUMN schedule_id uuid, ADD COLUMN schedule_version_id uuid,
    ADD COLUMN actor_ref text, ADD COLUMN recorded_at timestamptz DEFAULT clock_timestamp(),
    ADD CONSTRAINT assignment_schedule_fk FOREIGN KEY(company_id,schedule_id,schedule_version_id)
        REFERENCES hora.schedule_version(company_id,schedule_id,id),
    ADD CHECK ((schedule_id IS NULL) = (schedule_version_id IS NULL));
CREATE INDEX assignment_employment ON hora.assignment(company_id,employment_id);
CREATE INDEX assignment_site ON hora.assignment(company_id,site_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['schedule','schedule_version'] LOOP
        EXECUTE format('ALTER TABLE hora.%I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('ALTER TABLE hora.%I FORCE ROW LEVEL SECURITY',t);
        EXECUTE format('CREATE POLICY tenant ON hora.%I USING
            (company_id = nullif(current_setting(''hora.company_id'',true),'''')::uuid)',t);
    END LOOP;
END $$;
GRANT SELECT,INSERT ON hora.client,hora.site,hora.project,hora.client_site,hora.client_project,
    hora.project_site,hora.schedule,hora.schedule_version TO attendance_app;
GRANT INSERT,UPDATE(valid) ON hora.assignment TO attendance_app;
GRANT UPDATE(valid) ON hora.role_grant TO attendance_app;
GRANT UPDATE(end_reason) ON hora.employment TO attendance_app;
-- END 0004
UPDATE public.alembic_version SET version_num='0004' WHERE version_num='0003';
\endif
COMMIT;

BEGIN;
SELECT pg_advisory_xact_lock(812041);
SELECT EXISTS (SELECT FROM public.alembic_version WHERE version_num='0004') AS actualizar \gset
\if :actualizar
-- BEGIN 0005
-- Límites de LFT arts. 59, 61, 66 y 68 reformados DOF 01/05/2026, transitorios segundo y cuarto.
CREATE FUNCTION hora.seed_policies(target uuid) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
    INSERT INTO hora.policy(company_id,code,source,parameters,valid)
    SELECT target,'mx-jornada',
        'LFT arts. 59, 60, 61, 66 y 68 reformados DOF 01/05/2026, transitorios segundo y cuarto',
        jsonb_build_object('weekly',w,'extra_weekly',x,'extra_daily',4,'extra_days',4,'triple_weekly',4,
            'daily_total',12,'daily',jsonb_build_object('diurna',8,'nocturna',7,'mixta',7.5),
            'night_from','20:00','night_to','06:00','mixed_night',3.5,'week_start','lunes'),
        daterange(f,t)
    FROM (VALUES (48,9,date '2026-05-01',date '2027-01-01'),(46,9,date '2027-01-01',date '2028-01-01'),
                 (44,10,date '2028-01-01',date '2029-01-01'),(42,11,date '2029-01-01',date '2030-01-01'),
                 (40,12,date '2030-01-01',NULL::date)) v(w,x,f,t)
    ON CONFLICT DO NOTHING
$$;
REVOKE ALL ON FUNCTION hora.seed_policies(uuid) FROM PUBLIC;
CREATE FUNCTION hora.company_policies() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    PERFORM hora.seed_policies(NEW.id);
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION hora.company_policies() FROM PUBLIC;
CREATE TRIGGER seed_policies AFTER INSERT ON hora.company
    FOR EACH ROW EXECUTE FUNCTION hora.company_policies();
SELECT hora.seed_policies(id) FROM hora.company
    WHERE NOT EXISTS (SELECT FROM hora.policy p WHERE p.company_id=company.id AND p.code='mx-jornada');

ALTER TABLE hora.assignment ADD COLUMN planning text;
UPDATE hora.assignment SET planning = CASE WHEN schedule_version_id IS NULL THEN 'libre' ELSE 'horario' END;
ALTER TABLE hora.assignment ALTER COLUMN planning SET NOT NULL,
    ALTER COLUMN planning SET DEFAULT 'horario',
    ADD CONSTRAINT assignment_planning CHECK (planning IN ('horario','rol','libre')
        AND (planning = 'horario') = (schedule_version_id IS NOT NULL));

ALTER TABLE hora.shift_revision
    ADD COLUMN work_date date, ADD COLUMN timezone text, ADD COLUMN day_type text
        CHECK (day_type IN ('diurna','nocturna','mixta')),
    ADD COLUMN worked_seconds integer CHECK (worked_seconds >= 0),
    ADD COLUMN break_seconds integer CHECK (break_seconds >= 0),
    ADD COLUMN night_seconds integer CHECK (night_seconds >= 0),
    ADD COLUMN actor_ref text, ADD COLUMN recorded_at timestamptz DEFAULT clock_timestamp();
CREATE INDEX shift_week ON hora.shift_revision(company_id,employment_id,work_date);
CREATE INDEX event_shift ON hora.event(company_id,employment_id,(details->>'shift'));

CREATE TABLE hora.overtime (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(), employment_id uuid NOT NULL,
    revision_id uuid NOT NULL, policy_id uuid NOT NULL, work_date date NOT NULL, week_start date NOT NULL,
    kind text NOT NULL CHECK (kind IN ('doble','triple','exceso','emergencia')),
    seconds integer NOT NULL CHECK (seconds > 0),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,revision_id,kind),
    FOREIGN KEY(company_id,employment_id,revision_id) REFERENCES hora.shift_revision(company_id,employment_id,id),
    FOREIGN KEY(company_id,policy_id) REFERENCES hora.policy,
    CHECK (week_start <= work_date AND work_date < week_start + 7)
);
CREATE INDEX overtime_week ON hora.overtime(company_id,week_start,employment_id);
CREATE TABLE hora.overtime_authorization (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(), employment_id uuid NOT NULL,
    work_date date NOT NULL, kind text NOT NULL CHECK (kind IN ('extra','siniestro')),
    max_minutes integer NOT NULL CHECK (max_minutes BETWEEN 1 AND 720),
    reason text NOT NULL CHECK (btrim(reason) <> ''), actor_ref text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,employment_id) REFERENCES hora.employment
);
CREATE INDEX overtime_authorization_day ON hora.overtime_authorization(company_id,employment_id,work_date);
CREATE TABLE hora.roster_shift (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(), employment_id uuid NOT NULL,
    work_date date NOT NULL, starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL,
    break_minutes integer NOT NULL DEFAULT 0 CHECK (break_minutes >= 0), site_id uuid,
    replaces_id uuid, cancelled boolean NOT NULL DEFAULT false, actor_ref text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(company_id,id), UNIQUE(company_id,replaces_id),
    FOREIGN KEY(company_id,employment_id) REFERENCES hora.employment,
    FOREIGN KEY(company_id,site_id) REFERENCES hora.site,
    FOREIGN KEY(company_id,replaces_id) REFERENCES hora.roster_shift,
    CHECK (ends_at > starts_at AND ends_at - starts_at <= interval '24 hours'),
    CHECK (break_minutes * interval '1 minute' < ends_at - starts_at),
    CHECK (NOT cancelled OR replaces_id IS NOT NULL)
);
CREATE INDEX roster_day ON hora.roster_shift(company_id,work_date,employment_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['overtime','overtime_authorization','roster_shift'] LOOP
        EXECUTE format('ALTER TABLE hora.%I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('ALTER TABLE hora.%I FORCE ROW LEVEL SECURITY',t);
        EXECUTE format('CREATE POLICY tenant ON hora.%I USING
            (company_id = nullif(current_setting(''hora.company_id'',true),'''')::uuid)',t);
        EXECUTE format('CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE OR TRUNCATE ON hora.%I
            FOR EACH STATEMENT EXECUTE FUNCTION hora.reject_change()',t);
    END LOOP;
END $$;
GRANT SELECT ON hora.policy TO attendance_app;
GRANT SELECT,INSERT ON hora.event,hora.shift_revision,hora.shift_event,hora.segment,hora.overtime,
    hora.overtime_authorization,hora.roster_shift TO attendance_app;
-- END 0005
UPDATE public.alembic_version SET version_num='0005' WHERE version_num='0004';
\endif
COMMIT;

BEGIN;
SELECT pg_advisory_xact_lock(812041);
SELECT EXISTS (SELECT FROM public.alembic_version WHERE version_num='0005') AS actualizar \gset
\if :actualizar
-- BEGIN 0006
-- Teléfonos de la persona. Preparan el vínculo de WhatsApp, nunca identifican ni autentican por sí solos.
CREATE TABLE hora.phone (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(), person_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('movil','fijo','trabajo','personal')),
    whatsapp boolean NOT NULL DEFAULT false,
    number_ciphertext bytea NOT NULL, number_token bytea NOT NULL,
    last4 text NOT NULL CHECK (last4 ~ '^[0-9]{4}$'),
    actor_ref text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    removed_at timestamptz, removed_by text,
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,person_id) REFERENCES hora.person,
    CHECK (NOT whatsapp OR kind <> 'fijo'),
    CHECK ((removed_at IS NULL) = (removed_by IS NULL) AND (removed_at IS NULL OR removed_at >= recorded_at))
);
CREATE UNIQUE INDEX phone_person ON hora.phone(company_id,person_id,number_token) WHERE removed_at IS NULL;
CREATE UNIQUE INDEX phone_whatsapp ON hora.phone(company_id,number_token) WHERE whatsapp AND removed_at IS NULL;
ALTER TABLE hora.phone ENABLE ROW LEVEL SECURITY;
ALTER TABLE hora.phone FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON hora.phone
    USING (company_id = nullif(current_setting('hora.company_id',true),'')::uuid);
GRANT SELECT,INSERT,UPDATE(removed_at,removed_by) ON hora.phone TO attendance_app;
-- END 0006
UPDATE public.alembic_version SET version_num='0006' WHERE version_num='0005';
\endif
COMMIT;

BEGIN;
SELECT pg_advisory_xact_lock(812041);
SELECT EXISTS (SELECT FROM public.alembic_version WHERE version_num='0006') AS actualizar \gset
\if :actualizar
-- BEGIN 0007
-- Días de descanso obligatorio agregados por la empresa. Los del art. 74 I a VIII se calculan en la aplicación.
CREATE TABLE hora.holiday (
    company_id uuid NOT NULL REFERENCES hora.company, id uuid DEFAULT hora.uuid_v7(), day date NOT NULL,
    kind text NOT NULL CHECK (kind IN ('eleccion','empresa')),
    name text NOT NULL CHECK (btrim(name) <> '' AND length(name) <= 120),
    actor_ref text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    removed_at timestamptz, removed_by text,
    PRIMARY KEY(company_id,id),
    CHECK ((removed_at IS NULL) = (removed_by IS NULL) AND (removed_at IS NULL OR removed_at >= recorded_at))
);
CREATE UNIQUE INDEX holiday_day ON hora.holiday(company_id,day) WHERE removed_at IS NULL;
-- Solicitudes de vacaciones y permisos. El motivo del permiso lo escribe la persona y se guarda cifrado.
CREATE TABLE hora.leave_request (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(), employment_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('vacaciones','permiso')),
    first_day date NOT NULL, last_day date NOT NULL, days integer NOT NULL CHECK (days >= 0),
    reason_ciphertext bytea, actor_ref text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,employment_id) REFERENCES hora.employment,
    CHECK (last_day >= first_day AND last_day - first_day < 366 AND days <= last_day - first_day + 1),
    CHECK (kind <> 'permiso' OR reason_ciphertext IS NOT NULL),
    CHECK (kind <> 'vacaciones' OR days > 0)
);
CREATE INDEX leave_request_days ON hora.leave_request(company_id,employment_id,first_day);
CREATE INDEX leave_request_month ON hora.leave_request(company_id,first_day,last_day);
CREATE TABLE hora.leave_decision (
    company_id uuid NOT NULL, id uuid DEFAULT hora.uuid_v7(), request_id uuid NOT NULL,
    status text NOT NULL CHECK (status IN ('aprobada','rechazada','cancelada','revocada')),
    note text CHECK (note IS NULL OR (btrim(note) <> '' AND length(note) <= 300)),
    actor_ref text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(company_id,id),
    FOREIGN KEY(company_id,request_id) REFERENCES hora.leave_request,
    CHECK (status NOT IN ('rechazada','revocada') OR note IS NOT NULL)
);
CREATE UNIQUE INDEX leave_decided ON hora.leave_decision(company_id,request_id) WHERE status <> 'revocada';
CREATE UNIQUE INDEX leave_revoked ON hora.leave_decision(company_id,request_id) WHERE status = 'revocada';
CREATE FUNCTION hora.leave_revocation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'revocada' AND NOT EXISTS (SELECT FROM hora.leave_decision d
            WHERE (d.company_id,d.request_id) = (NEW.company_id,NEW.request_id) AND d.status = 'aprobada') THEN
        RAISE EXCEPTION 'Solo se revoca una ausencia aprobada' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER leave_revocation BEFORE INSERT ON hora.leave_decision
    FOR EACH ROW EXECUTE FUNCTION hora.leave_revocation();
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['holiday','leave_request','leave_decision'] LOOP
        EXECUTE format('ALTER TABLE hora.%I ENABLE ROW LEVEL SECURITY',t);
        EXECUTE format('ALTER TABLE hora.%I FORCE ROW LEVEL SECURITY',t);
        EXECUTE format('CREATE POLICY tenant ON hora.%I USING
            (company_id = nullif(current_setting(''hora.company_id'',true),'''')::uuid)',t);
    END LOOP;
    FOREACH t IN ARRAY ARRAY['leave_request','leave_decision'] LOOP
        EXECUTE format('CREATE TRIGGER protect_history BEFORE UPDATE OR DELETE OR TRUNCATE ON hora.%I
            FOR EACH STATEMENT EXECUTE FUNCTION hora.reject_change()',t);
    END LOOP;
END $$;
GRANT SELECT,INSERT ON hora.leave_request,hora.leave_decision TO attendance_app;
GRANT SELECT,INSERT,UPDATE(removed_at,removed_by) ON hora.holiday TO attendance_app;
-- END 0007
UPDATE public.alembic_version SET version_num='0007' WHERE version_num='0006';
\endif
COMMIT;

BEGIN;
SELECT pg_advisory_xact_lock(812041);
SELECT EXISTS (SELECT FROM public.alembic_version WHERE version_num='0007') AS actualizar \gset
\if :actualizar
-- BEGIN 0008
-- Geocercas versionadas por centro: área, exclusión opcional, tolerancia y autor de publicación.
-- La marca conserva coordenadas opcionales; PostGIS clasifica sin impedir el registro.
ALTER TABLE hora.fence
    ADD COLUMN exclusion geometry(MultiPolygon,4326),
    ADD COLUMN actor_ref text,
    ADD COLUMN recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    ADD CHECK (exclusion IS NULL OR (ST_IsValid(exclusion) AND NOT ST_IsEmpty(exclusion)));
UPDATE hora.fence SET actor_ref='migracion-0008' WHERE actor_ref IS NULL;
ALTER TABLE hora.fence ALTER COLUMN actor_ref SET NOT NULL;
GRANT SELECT,INSERT,UPDATE(valid) ON hora.fence TO attendance_app;
-- END 0008
UPDATE public.alembic_version SET version_num='0008' WHERE version_num='0007';
\endif
COMMIT;
