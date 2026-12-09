from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.app.async_tasks.service import connect
from tests.integration.test_reservation_api import booking, consume, draft, window  # noqa: F401
from tests.integration.test_work_orders import repair, prepare, confirm, patch  # noqa: F401


def test_ended_cancelled_and_no_automatic_write(repair):  # noqa: F811
    request, device, owner, lab = repair
    now = datetime.now(timezone.utc)
    ids = [uuid4(), uuid4()]
    with connect() as db:
        for item, state in zip(ids, ['active', 'cancelled']):
            db.execute('INSERT INTO reservations(id,lab_id,device_id,user_id,start_at,end_at,status) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                       (item, lab, device, owner, now-timedelta(hours=2), now, state))
    items = request('GET', '/reservations').json()['items']
    assert {r['reservation_id']: r['display_status'] for r in items} == {str(ids[0]): 'ended', str(ids[1]): 'cancelled'}
    assert request('GET', '/reservations/alerts').json()['items'] == []
    with connect() as db:
        assert db.execute('SELECT status FROM reservations WHERE id=%s', (ids[0],)).fetchone()['status'] == 'active'


def test_confirmed_fault_alert_scope_and_recovery(repair):  # noqa: F811
    request, device, _, _ = repair
    result = consume(request, draft(request, window(device)))
    reservation_id = result.json()['reservation_id']
    pending_booking = draft(request, window(device, minutes=60))
    report = prepare(request, device)
    assert request('GET', '/reservations/alerts').json()['items'] == []  # Draft is not a reported fault.
    order = confirm(request, report).json()
    alerts = request('GET', '/reservations/alerts').json()['items']
    assert len(alerts) == 1 and alerts[0]['reservation_id'] == reservation_id
    assert alerts[0]['display_status'] == 'affected' and alerts[0]['status'] == 'active'
    assert 'symptom' not in alerts[0] and 'assignee_id' not in alerts[0]
    for who in ['colleague', 'foreign', 'admin']:
        assert request('GET', '/reservations/alerts', who=who).json()['items'] == []
    assert request('GET', '/reservations/alerts', who=None).status_code == 401
    assert consume(request, pending_booking).json()['code'] == 'device_unavailable'
    assert request('POST', '/reservations', key='fault', payload=window(device)).status_code == 409
    times = window(device)
    from urllib.parse import urlencode
    available = request('GET', f'/devices/{device}/availability?' + urlencode({k: times[k] for k in ['start_at', 'end_at']}))
    assert available.json()['available'] is False
    path = '/work-orders/' + order['work_order_id']
    assert patch(request, path, 1, 'in_progress').status_code == 200
    assert request('GET', '/reservations/alerts').json()['items']
    assert patch(request, path, 2, 'resolved', process='checked', resolution='fixed').status_code == 200
    assert request('GET', '/reservations/alerts').json()['items'] == []
    assert request('GET', '/reservations').json()['items'][0]['display_status'] == 'active'
    with connect() as db:
        db.execute('UPDATE devices SET available=false WHERE id=%s', (device,))
    assert request('GET', '/reservations/alerts').json()['items'][0]['display_status'] == 'affected'
