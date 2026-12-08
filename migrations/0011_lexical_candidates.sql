CREATE FUNCTION labmate_bigrams(value text) RETURNS text[]
 LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
 SELECT coalesce(array_agg(DISTINCT substr(value,i,2)),ARRAY[]::text[])
 FROM generate_series(1,length(value)-1) AS positions(i)
$$;
ALTER TABLE material_chunks ADD COLUMN search_grams text[]
 GENERATED ALWAYS AS (labmate_bigrams(lower(content))) STORED;
CREATE INDEX chunks_search_grams ON material_chunks USING gin(search_grams);
CREATE INDEX material_versions_lab_device_ready ON material_versions(lab_id,device_id,id)
 WHERE ready_at IS NOT NULL;
-- Existing view column order is retained; the candidate index projection is appended.
CREATE OR REPLACE VIEW searchable_chunks AS
 SELECT c.id,c.version_id,c.chunk_index,c.content,c.location,c.embedding,
 v.material_id,v.version,v.lab_id,v.device_id,v.embedding_model,v.embedding_dimensions,v.chunk_strategy,
 c.search_grams
 FROM material_chunks c JOIN material_versions v ON v.id=c.version_id
 JOIN materials m ON m.id=v.material_id
 WHERE m.current_version_id=v.id AND m.deleted_at IS NULL AND v.ready_at IS NOT NULL;
