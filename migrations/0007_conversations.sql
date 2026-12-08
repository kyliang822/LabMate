CREATE TABLE conversations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 lab_id uuid NOT NULL REFERENCES labs(id),
 user_id uuid NOT NULL REFERENCES app_users(id),
 request_key text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(lab_id,user_id,request_key)
);
