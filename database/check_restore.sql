\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
    IF (SELECT count(*) FROM hora.event) <> 2 OR
       (SELECT count(*) FROM hora.event WHERE original_id IS NOT NULL) <> 1 OR
       (SELECT version_num FROM public.alembic_version) IS DISTINCT FROM '0004'
    THEN RAISE EXCEPTION 'Datos o versión incorrectos'; END IF;
    BEGIN
        UPDATE hora.event SET folio='cambio';
        RAISE EXCEPTION 'Se permitió modificar el original';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL;
    END;
    BEGIN
        DELETE FROM hora.event;
        RAISE EXCEPTION 'Se permitió eliminar el original';
    EXCEPTION WHEN object_not_in_prerequisite_state THEN NULL;
    END;
END $$;
SELECT id AS a FROM hora.company WHERE rfc='X' \gset
SELECT id AS b FROM hora.company WHERE rfc='Y' \gset
GRANT USAGE ON SCHEMA hora TO attendance_probe;
GRANT SELECT ON ALL TABLES IN SCHEMA hora TO attendance_probe;
SET LOCAL ROLE attendance_probe;
DO $$ BEGIN
    IF EXISTS(SELECT FROM hora.company) THEN RAISE EXCEPTION 'Sin contexto'; END IF;
END $$;
SET LOCAL hora.company_id = :'a';
DO $$ BEGIN
    IF (SELECT count(*) FROM hora.event) <> 2 THEN RAISE EXCEPTION 'Falta historial'; END IF;
END $$;
SET LOCAL hora.company_id = :'b';
DO $$ BEGIN
    IF EXISTS(SELECT FROM hora.event) THEN RAISE EXCEPTION 'Fuga entre empresas'; END IF;
END $$;
ROLLBACK;
