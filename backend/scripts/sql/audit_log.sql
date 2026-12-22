-- Append-only audit log for panel writes. Applied once to postgres_baserow (DB: baserow).
-- Isolated in the `panel` schema (NOT Baserow's public). Ridealong in the nightly dump.
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.audit_log (
  id        bigserial PRIMARY KEY,
  ts        timestamptz NOT NULL DEFAULT now(),
  actor     text,
  action    text NOT NULL,            -- create | update | delete
  table_id  integer,
  row_id    integer,
  changes   jsonb,                    -- update: {field:{old,new}}; create/delete: {"row": snapshot}
  source    text DEFAULT 'panel',
  tenant_id text                      -- E5 Slice 5: which tenant the actor belongs to (e.g. 'northwind')
);
CREATE INDEX IF NOT EXISTS audit_log_tbl_row_ts ON panel.audit_log (table_id, row_id, ts DESC);
CREATE INDEX IF NOT EXISTS audit_log_ts ON panel.audit_log (ts DESC);
CREATE INDEX IF NOT EXISTS audit_log_tenant_ts ON panel.audit_log (tenant_id, ts DESC);
