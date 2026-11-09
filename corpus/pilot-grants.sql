GRANT USAGE ON SCHEMA public TO pilot_api;
GRANT SELECT ON instrument, edition, source_artifact, extraction, review_decision,
    lineage_source, lineage_provision, lineage_revision, lineage_demo_dependency,
    workspace_actor, workspace_policy, workspace_policy_access, workspace_comment,
    workspace_grant, review_case, review_case_resolution TO pilot_api;
GRANT INSERT ON workspace_comment, review_case_resolution TO pilot_api;
GRANT INSERT, UPDATE, DELETE ON workspace_grant TO pilot_api;
