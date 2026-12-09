CREATE INDEX work_orders_unresolved_device ON work_orders(lab_id,device_id)
WHERE status IN ('pending','in_progress');
