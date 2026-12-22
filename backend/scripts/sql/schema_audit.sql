-- Schema-operation audit (E12 S1+). Applied once to postgres_baserow (DB: baserow).
-- Isolated in the `panel` schema (NOT Baserow's public). Ridealong in the nightly dump.
-- Logged fail-open from router_rawdata.py after every schema mutation
-- (create_field / rename_field / update_field / delete_field; tables in S3).
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.schema_audit (
  id        bigserial PRIMARY KEY,
  ts        timestamptz NOT NULL DEFAULT now(),
  actor     text,
  tenant_id text,
  action    text NOT NULL,            -- create_field | rename_field | update_field | delete_field | create_table | rename_table | delete_table | set_formula
  table_id  integer,
  field_id  integer,
  detail    jsonb                     -- create: {"field": snapshot}; update: {"before","after"}; delete: {"field": snapshot}
);
CREATE INDEX IF NOT EXISTS schema_audit_tbl_ts ON panel.schema_audit (table_id, ts DESC);
CREATE INDEX IF NOT EXISTS schema_audit_ts ON panel.schema_audit (ts DESC);
