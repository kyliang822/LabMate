-- Sidecar metadata preserves legacy seed INSERTs and availability compatibility.
CREATE TABLE device_details (
 device_id uuid PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
 model text NOT NULL DEFAULT '',
 location text NOT NULL DEFAULT '',
 state text NOT NULL CHECK(state IN ('available','disabled','maintenance')),
 version integer NOT NULL DEFAULT 1 CHECK(version>0)
);
CREATE TABLE device_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 device_id uuid NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
 lab_id uuid NOT NULL REFERENCES labs(id),
 actor_id uuid NOT NULL REFERENCES app_users(id),
 request_id uuid NOT NULL,
 operation text NOT NULL CHECK(operation IN ('create','update')),
 snapshot jsonb NOT NULL,
 occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX device_audit_scope ON device_audit(lab_id,device_id,occurred_at DESC);
