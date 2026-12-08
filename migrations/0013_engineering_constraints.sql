ALTER TABLE conversations ADD CONSTRAINT conversation_agent_lab_fk
 FOREIGN KEY(agent_id,lab_id) REFERENCES tutor_agents(id,lab_id);
ALTER TABLE tutor_agents ADD CHECK(length(name) BETWEEN 1 AND 64 AND length(role_prompt)<=2000 AND version>0);
ALTER TABLE managed_skills ADD CHECK(length(name) BETWEEN 1 AND 64 AND length(source)<=8000
 AND length(body)>0 AND jsonb_typeof(conditions)='array' AND jsonb_typeof(tools)='array' AND version>0);
ALTER TABLE engineering_audit ADD CHECK(duration_ms>=0 AND (round IS NULL OR round BETWEEN 0 AND 8)
 AND jsonb_typeof(usage)='object');
