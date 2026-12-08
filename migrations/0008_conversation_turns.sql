CREATE TABLE conversation_turns (
 id uuid PRIMARY KEY,
 conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
 device_id uuid REFERENCES devices(id),
 question text NOT NULL CHECK (length(question) BETWEEN 1 AND 500),
 answer text NOT NULL,
 citations jsonb NOT NULL,
 status text NOT NULL CHECK (status IN ('answered','insufficient_evidence','safety_redirect','unsafe_input','error','interrupted')),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX conversation_turns_history ON conversation_turns(conversation_id,created_at DESC,id DESC);
