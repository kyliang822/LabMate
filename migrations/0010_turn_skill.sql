ALTER TABLE conversation_turns ADD COLUMN skill text NOT NULL DEFAULT 'equipment-guide'
 CHECK(skill IN ('equipment-guide','troubleshooting'));
