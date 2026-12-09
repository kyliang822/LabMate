from backend.app.async_tasks.service import connect
from tests.integration.test_reservation_api import booking  # noqa: F401
from tests.integration.test_work_orders import repair, prepare, confirm, patch  # noqa: F401


def test_multiple_repairs_restore_only_after_last_resolution(repair):  # noqa: F811
    request, device, _, _ = repair
    first_draft = prepare(request, device)
    assert request('GET', f'/devices/{device}').json()['available'] is True
    first = confirm(request, first_draft).json()
    state = request('GET', f'/devices/{device}').json()
    assert state['state'] == 'maintenance' and state['available'] is False
    second = confirm(request, prepare(request, device)).json()
    for index, order in enumerate([first, second]):
        path = '/work-orders/' + order['work_order_id']
        assert patch(request, path, 1, 'in_progress').status_code == 200
        assert patch(request, path, 2, 'resolved', process='checked', resolution='fixed').status_code == 200
        assert request('GET', f'/devices/{device}').json()['available'] is (index == 1)
    current = request('GET', f'/devices/{device}').json()
    assert current['state'] == 'available' and current['version'] == state['version'] + 1


def test_manual_disable_not_overridden_and_fault_prevents_manual_enable(repair):  # noqa: F811
    request, device, _, _ = repair
    order = confirm(request, prepare(request, device)).json()
    current = request('GET', f'/devices/{device}').json()
    payload = {'name': current['name'], 'model': current['model'], 'location': current['location'], 'version': current['version'], 'state': 'available'}
    assert request('PUT', f'/devices/{device}', who='admin', key='enable', payload=payload).status_code == 409
    payload['state'] = 'disabled'
    assert request('PUT', f'/devices/{device}', who='admin', key='disable', payload=payload).status_code == 200
    path = '/work-orders/' + order['work_order_id']
    assert patch(request, path, 1, 'in_progress').status_code == 200
    assert patch(request, path, 2, 'resolved', process='checked', resolution='fixed').status_code == 200
    assert request('GET', f'/devices/{device}').json()['state'] == 'disabled'


def test_device_audit_failure_rolls_back_repair_and_device(repair):  # noqa: F811
    import pytest
    from psycopg.errors import CheckViolation
    from backend.app.services import work_order_service
    from uuid import uuid4
    _, device, owner, lab = repair
    with connect() as db:
        actor = db.execute('SELECT * FROM app_users WHERE id=%s', (owner,)).fetchone()
        db.execute("ALTER TABLE device_audit ADD CONSTRAINT repair_fixture_failure CHECK(operation<>'update') NOT VALID")
    try:
        with pytest.raises(CheckViolation):
            with connect() as db:
                work_order_service.apply_draft(db, actor, {'id': uuid4(), 'parameters': {'device_id': device, 'symptom': 'test', 'troubleshooting': 'none'}}, uuid4())
        with connect() as db:
            assert db.execute('SELECT available FROM devices WHERE id=%s', (device,)).fetchone()['available'] is True
            assert db.execute('SELECT count(*) n FROM work_orders WHERE lab_id=%s', (lab,)).fetchone()['n'] == 0
            assert db.execute('SELECT count(*) n FROM device_details WHERE device_id=%s', (device,)).fetchone()['n'] == 0
    finally:
        with connect() as db:
            db.execute('ALTER TABLE device_audit DROP CONSTRAINT repair_fixture_failure')


def test_last_two_repairs_resolve_concurrently(repair):  # noqa: F811
    from concurrent.futures import ThreadPoolExecutor
    request, device, _, _ = repair
    paths = ['/work-orders/' + confirm(request, prepare(request, device)).json()['work_order_id'] for _ in range(2)]
    for path in paths:
        assert patch(request, path, 1, 'in_progress').status_code == 200
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda path: patch(request, path, 2, 'resolved', process='checked', resolution='fixed'), paths))
    assert [r.status_code for r in results] == [200, 200]
    assert request('GET', f'/devices/{device}').json()['state'] == 'available'


def test_resolution_audit_failure_preserves_maintenance(repair):  # noqa: F811
    request, device, _, _ = repair
    path = '/work-orders/' + confirm(request, prepare(request, device)).json()['work_order_id']
    assert patch(request, path, 1, 'in_progress').status_code == 200
    with connect() as db:
        db.execute("ALTER TABLE work_order_audit ADD CONSTRAINT resolution_fixture_failure CHECK(to_status<>'resolved') NOT VALID")
    try:
        assert patch(request, path, 2, 'resolved', process='checked', resolution='fixed').status_code == 503
        assert request('GET', path).json()['status'] == 'in_progress'
        assert request('GET', f'/devices/{device}').json()['state'] == 'maintenance'
    finally:
        with connect() as db:
            db.execute('ALTER TABLE work_order_audit DROP CONSTRAINT resolution_fixture_failure')
