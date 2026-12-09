ALTER TABLE device_details ADD COLUMN repair_managed boolean NOT NULL DEFAULT false;

-- Backfill only currently available devices; never overwrite manual downtime.
DO $$
DECLARE item record;
BEGIN
  FOR item IN
    SELECT d.id,d.lab_id,(SELECT w.user_id FROM work_orders w
      WHERE w.device_id=d.id AND w.lab_id=d.lab_id AND w.status IN ('pending','in_progress')
      ORDER BY w.created_at,w.id LIMIT 1) AS reporter
    FROM devices d WHERE d.available AND EXISTS (SELECT 1 FROM work_orders w
      WHERE w.device_id=d.id AND w.lab_id=d.lab_id AND w.status IN ('pending','in_progress'))
    AND NOT EXISTS (SELECT 1 FROM device_details m WHERE m.device_id=d.id AND m.deleted_at IS NOT NULL)
    FOR NO KEY UPDATE OF d
  LOOP
    INSERT INTO device_details(device_id,state,repair_managed) VALUES(item.id,'maintenance',true)
    ON CONFLICT(device_id) DO UPDATE SET state='maintenance',repair_managed=true,version=device_details.version+1;
    UPDATE devices SET available=false WHERE id=item.id;
    INSERT INTO device_audit(device_id,lab_id,actor_id,request_id,operation,snapshot)
      VALUES(item.id,item.lab_id,item.reporter,gen_random_uuid(),'update',
        jsonb_build_object('source','migration_0017','state','maintenance','repair_managed',true));
  END LOOP;
END $$;
