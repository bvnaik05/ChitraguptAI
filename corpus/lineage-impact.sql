CREATE TABLE IF NOT EXISTS lineage_demo_dependency (
    policy_id text NOT NULL,
    policy text NOT NULL,
    provision_id text NOT NULL REFERENCES lineage_provision(id),
    evidence text NOT NULL,
    PRIMARY KEY (policy_id, provision_id)
);

INSERT INTO lineage_demo_dependency VALUES (
    'synthetic-odl-admissions',
    'Sample University ODL Admissions Policy',
    'ugc-odl-online-3-a-i-proviso-1',
    'For each intake, the admissions office checks that the accreditation and ranking requirements remain valid under Regulation 3(A)(i), first proviso.'
) ON CONFLICT DO NOTHING;
