import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from scripts import observe_acceptance


def test_monitor_delivers_actual_http_firing_and_recovery(monkeypatch, tmp_path):
    messages = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            messages.append((self.path, body))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Receiver) as receiver:
        thread = Thread(target=receiver.serve_forever, daemon=True)
        thread.start()
        try:
            states = iter([False, False, False, True])
            monkeypatch.setattr(observe_acceptance, 'sample', lambda _: {
                'ready': next(states), 'utc': 'synthetic', 'readiness_seconds': .01,
                'queue_depth': 0, 'skills': [],
            })
            monkeypatch.setattr(observe_acceptance.time, 'sleep', lambda _: None)
            monkeypatch.setenv('LABMATE_ALERT_WEBHOOK_URL', f'http://127.0.0.1:{receiver.server_port}/alert')
            report = tmp_path / 'monitor.jsonl'
            monkeypatch.setattr('sys.argv', ['observer', '--samples', '4', '--commit', 'fixture', '--output', str(report)])
            assert observe_acceptance.main() == 0
            rows = [json.loads(line) for line in report.read_text(encoding='utf-8').splitlines()]
            assert [row['webhook_delivered'] for row in rows if row.get('notification')] == [True, True]
            assert [entry[1]['event'] for entry in messages] == ['API readiness firing', 'API readiness recovered']
            assert [entry[1]['ready'] for entry in messages] == [False, True]
        finally:
            receiver.shutdown()
            thread.join(5)
