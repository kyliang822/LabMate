CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE devices ADD COLUMN available boolean NOT NULL DEFAULT true;

CREATE TABLE reservations (
 id uuid PRIMARY KEY,
 lab_id uuid NOT NULL REFERENCES labs(id),
 device_id uuid NOT NULL,
 user_id uuid NOT NULL REFERENCES app_users(id),
 start_at timestamptz NOT NULL,
 end_at timestamptz NOT NULL,
 status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','cancelled')),
 FOREIGN KEY (device_id,lab_id) REFERENCES devices(id,lab_id),
 CHECK (start_at < end_at),
 CONSTRAINT reservations_no_overlap EXCLUDE USING gist (
  device_id WITH =, tstzrange(start_at,end_at,'[)') WITH &&
 ) WHERE (status='active')
);
CREATE INDEX reservations_lab_time ON reservations(lab_id,start_at,id);
CREATE INDEX reservations_owner_time ON reservations(lab_id,user_id,start_at,id);

CREATE TABLE reservation_confirmation_key (
 id integer PRIMARY KEY CHECK (id=1), secret bytea NOT NULL
);
INSERT INTO reservation_confirmation_key VALUES
 (1,decode(replace(gen_random_uuid()::text || gen_random_uuid()::text,'-',''),'hex'));

CREATE TABLE reservation_drafts (
 id uuid PRIMARY KEY,
 lab_id uuid NOT NULL REFERENCES labs(id),
 user_id uuid NOT NULL REFERENCES app_users(id),
 operation text NOT NULL CHECK (operation IN ('create','cancel')),
 parameters jsonb NOT NULL,
 preview jsonb NOT NULL,
 expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '10 minutes'),
 consumed_at timestamptz
);
CREATE TABLE reservation_commands (
 lab_id uuid NOT NULL REFERENCES labs(id),
 user_id uuid NOT NULL REFERENCES app_users(id),
 operation text NOT NULL,
 idempotency_key text NOT NULL,
 payload_hash text NOT NULL,
 result jsonb NOT NULL,
 PRIMARY KEY (lab_id,user_id,operation,idempotency_key)
);
CREATE TABLE reservation_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 reservation_id uuid NOT NULL REFERENCES reservations(id),
 draft_id uuid NOT NULL UNIQUE REFERENCES reservation_drafts(id),
 actor_id uuid NOT NULL REFERENCES app_users(id),
 lab_id uuid NOT NULL REFERENCES labs(id),
 request_id uuid NOT NULL,
 operation text NOT NULL CHECK (operation IN ('create','cancel')),
 reason text,
 occurred_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
