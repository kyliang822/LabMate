ALTER TABLE reservation_drafts DROP CONSTRAINT reservation_drafts_operation_check;
ALTER TABLE reservation_drafts ADD CHECK (operation IN ('create','cancel','work_order'));

CREATE TABLE work_orders (
 id uuid PRIMARY KEY, lab_id uuid NOT NULL REFERENCES labs(id),
 device_id uuid NOT NULL, user_id uuid NOT NULL REFERENCES app_users(id),
 symptom text NOT NULL, troubleshooting text NOT NULL,
 status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','in_progress','resolved','closed')),
 assignee_id uuid REFERENCES app_users(id), version integer NOT NULL DEFAULT 1 CHECK(version>0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY (device_id,lab_id) REFERENCES devices(id,lab_id),
 CHECK ((status='pending')=(assignee_id IS NULL))
);
CREATE INDEX work_orders_lab_created ON work_orders(lab_id,created_at DESC,id);
CREATE INDEX work_orders_owner_created ON work_orders(lab_id,user_id,created_at DESC,id);

CREATE TABLE work_order_audit (
 work_order_id uuid NOT NULL REFERENCES work_orders(id),
 version integer NOT NULL,
 draft_id uuid UNIQUE REFERENCES reservation_drafts(id),
 actor_id uuid NOT NULL REFERENCES app_users(id),
 request_id uuid NOT NULL,
 from_status text, to_status text NOT NULL,
 details jsonb NOT NULL,
 occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(work_order_id,version)
);
