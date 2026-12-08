ALTER TABLE conversation_turns ADD COLUMN selected_skill_id uuid;
ALTER TABLE conversation_turns ADD COLUMN skill_name text CHECK(skill_name IS NULL OR length(skill_name)<=64);
ALTER TABLE conversation_turns ADD COLUMN prompt_version text;
ALTER TABLE conversation_turns ADD COLUMN agent_version integer;
