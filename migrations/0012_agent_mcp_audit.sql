CREATE TABLE tutor_agents (
 id uuid PRIMARY KEY, lab_id uuid NOT NULL REFERENCES labs(id), name text NOT NULL,
 role_prompt text NOT NULL DEFAULT '', enabled boolean NOT NULL DEFAULT true,
 version integer NOT NULL DEFAULT 1, UNIQUE(lab_id,name), UNIQUE(id,lab_id)
);
CREATE TABLE managed_skills (
 id uuid PRIMARY KEY, lab_id uuid NOT NULL REFERENCES labs(id), name text NOT NULL,
 conditions jsonb NOT NULL, enabled boolean NOT NULL, tools jsonb NOT NULL,
 body text NOT NULL, source text NOT NULL, version integer NOT NULL DEFAULT 1,
 UNIQUE(lab_id,name), UNIQUE(id,lab_id)
);
CREATE TABLE agent_skills (
 agent_id uuid NOT NULL, skill_id uuid NOT NULL, lab_id uuid NOT NULL,
 PRIMARY KEY(agent_id,skill_id),
 FOREIGN KEY(agent_id,lab_id) REFERENCES tutor_agents(id,lab_id),
 FOREIGN KEY(skill_id,lab_id) REFERENCES managed_skills(id,lab_id)
);
CREATE TABLE agent_materials (
 agent_id uuid NOT NULL, material_id uuid NOT NULL, lab_id uuid NOT NULL,
 PRIMARY KEY(agent_id,material_id),
 FOREIGN KEY(agent_id,lab_id) REFERENCES tutor_agents(id,lab_id),
 FOREIGN KEY(material_id,lab_id) REFERENCES materials(id,lab_id)
);
ALTER TABLE conversations ADD COLUMN agent_id uuid REFERENCES tutor_agents(id);
CREATE TABLE mcp_servers (
 id uuid PRIMARY KEY, lab_id uuid NOT NULL REFERENCES labs(id), name text NOT NULL,
 url text NOT NULL, secret_env text NOT NULL, connected boolean NOT NULL DEFAULT false,
 version integer NOT NULL DEFAULT 1, error_code text,
 UNIQUE(lab_id,name), UNIQUE(id,lab_id)
);
CREATE TABLE discovered_tools (
 server_id uuid NOT NULL REFERENCES mcp_servers(id), name text NOT NULL,
 description text NOT NULL, input_schema jsonb NOT NULL, PRIMARY KEY(server_id,name)
);
CREATE TABLE engineering_audit (
 id uuid PRIMARY KEY, lab_id uuid REFERENCES labs(id), actor_id uuid REFERENCES app_users(id),
 occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 action text NOT NULL, target text NOT NULL, result text NOT NULL,
 skill_id text, usage jsonb NOT NULL, duration_ms integer NOT NULL,
 request_id uuid NOT NULL, round integer
);
CREATE INDEX engineering_audit_scope ON engineering_audit(lab_id,actor_id,occurred_at DESC);
