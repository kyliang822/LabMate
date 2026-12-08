-- Tombstones preserve business references, historical citations and audit.
ALTER TABLE device_details ADD COLUMN deleted_at timestamptz;
ALTER TABLE device_audit DROP CONSTRAINT device_audit_operation_check;
ALTER TABLE device_audit ADD CONSTRAINT device_audit_operation_check
 CHECK(operation IN ('create','update','delete'));
ALTER TABLE material_versions ADD COLUMN original_name text NOT NULL DEFAULT ''
 CHECK(length(original_name)<=200);
CREATE INDEX material_versions_material_latest ON material_versions(material_id,version DESC);
