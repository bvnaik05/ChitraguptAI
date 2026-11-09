#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ $# != 1 ]]; then
    printf 'Usage: bash deploy/check-restore.sh PILOT_ENV_FILE\n' >&2
    exit 2
fi

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
backup=$(mktemp -d)
project="chitragupt-restore-$$-$(date +%s)"
source=(docker compose --env-file "$1" --file "$root/compose.yaml")
target=("${source[@]}" --project-name "$project")

cleanup() {
    "${target[@]}" down --volumes --remove-orphans >/dev/null || true
    rm -f -- "$backup/catalog.dump" "$backup/artifacts.tar" "$backup/before.json" "$backup/after.json"
    rmdir -- "$backup"
}
trap cleanup EXIT

catalog_digest() {
    "$@" exec -T db psql -U pilot -d pilot -At -v ON_ERROR_STOP=1 <<'SQL'
SELECT encode(sha256(convert_to(jsonb_build_array(
    (SELECT jsonb_agg(c ORDER BY id) FROM review_case c),
    (SELECT jsonb_agg(r ORDER BY case_id) FROM review_case_resolution r),
    (SELECT jsonb_agg(a ORDER BY id) FROM workspace_actor a),
    (SELECT jsonb_agg(p ORDER BY id) FROM workspace_policy p),
    (SELECT jsonb_agg(g ORDER BY policy_id, actor_id) FROM workspace_grant g),
    (SELECT jsonb_agg(c ORDER BY id) FROM workspace_comment c)
)::text, 'UTF8')), 'hex');
SQL
}

"${source[@]}" exec -T api python -m corpus.check_mcp_parity >"$backup/before.json"
before_catalog=$(catalog_digest "${source[@]}")
"${source[@]}" exec -T db pg_dump -U pilot -d pilot -Fc >"$backup/catalog.dump"
"${source[@]}" exec -T api tar -C /app/artifacts -cf - . >"$backup/artifacts.tar"

"${target[@]}" up -d --wait --wait-timeout 600 db graph search
"${target[@]}" exec -T db pg_restore -U pilot -d pilot --no-owner --no-acl --exit-on-error <"$backup/catalog.dump"
"${target[@]}" run --rm --no-deps -T seed tar -C /app/artifacts -xf - <"$backup/artifacts.tar"
"${target[@]}" up -d --wait --wait-timeout 600 api
"${target[@]}" exec -T api python -m corpus.check_mcp_parity >"$backup/after.json"
cmp "$backup/before.json" "$backup/after.json"
[[ $(catalog_digest "${target[@]}") == "$before_catalog" ]]
printf 'Restored catalog, cases, access grants, and artifacts. Rebuilt search and lineage. Five MCP checks match.\n'
