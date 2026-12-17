\set ON_ERROR_STOP on
DO $$
DECLARE
    a uuid := gen_random_uuid();
    b uuid := gen_random_uuid();
    p uuid := gen_random_uuid();
    e uuid := gen_random_uuid();
    op uuid := gen_random_uuid();
    original uuid := gen_random_uuid();
BEGIN
    INSERT INTO hora.company(id,legal_name,rfc) VALUES(a,'Demo A','X'),(b,'Demo B','Y');
    INSERT INTO hora.person VALUES(a,p,'Demo','x','y');
    BEGIN
        INSERT INTO hora.employment VALUES(b,e,p,current_date,NULL);
        RAISE EXCEPTION 'Cruce de empresa permitido';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    INSERT INTO hora.employment VALUES(a,e,p,current_date,NULL);
    INSERT INTO hora.policy(company_id,code,source,parameters,valid)
        VALUES(a,'demo','test','{}','[2027-01-01,2028-01-01)'),
              (a,'demo','test','{}','[2028-01-01,)'),
              (b,'demo','test','{}','[2027-01-01,)');
    BEGIN
        INSERT INTO hora.policy(company_id,code,source,parameters,valid)
            VALUES(a,'demo','test','{}','[2027-12-01,)');
        RAISE EXCEPTION 'Se permitió solape';
    EXCEPTION WHEN exclusion_violation THEN NULL;
    END;
    INSERT INTO hora.event(company_id,id,employment_id,operation_id,kind,folio,actor_ref,
        channel,validation,occurred_at,received_at,work_date,timezone)
        VALUES(a,original,e,op,'shift.started','A1','demo','test','ok',now(),now(),current_date,'UTC');
    BEGIN
        INSERT INTO hora.event(company_id,employment_id,operation_id,kind,folio,actor_ref,
            channel,validation,occurred_at,received_at,work_date,timezone)
            VALUES(a,e,op,'shift.started','A2','demo','test','ok',now(),now(),current_date,'UTC');
        RAISE EXCEPTION 'Se permitió duplicado';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    INSERT INTO hora.event(company_id,employment_id,operation_id,kind,folio,actor_ref,
        channel,validation,occurred_at,received_at,work_date,timezone,original_id)
        VALUES(a,e,gen_random_uuid(),'record.adjusted','A3','demo','test','ok',now(),now(),current_date,'UTC',original);
END $$;
