"""Local-only browser fixture for AI-04 case 30. Serves the built app and a controlled SSE response."""
import json
import select
import socket
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MARKER = '已展示的合成片段必须保留。'


class Handler(SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def reply(self, value):
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith('/api/v1/'):
            self.reply({'items': []})
        else:
            super().do_GET()

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length', '0')))
        if self.path == '/api/v1/auth/login':
            self.reply({'access_token': 'isolated-browser-fixture'})
        elif self.path == '/api/v1/conversations':
            self.reply({'conversation_id': 'controlled-browser-test'})
        else:
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(('event: delta\ndata: ' + json.dumps({'text': MARKER}) + '\n\n').encode())
            self.wfile.flush()
            self.close_connection = True
            if select.select([self.connection], [], [], 25)[0]:
                try:
                    if not self.connection.recv(1, socket.MSG_PEEK):
                        print('fixture_observed_client_disconnect', flush=True)
                except ConnectionResetError:
                    print('fixture_observed_client_disconnect', flush=True)

    def __init__(self, *args):
        super().__init__(*args, directory=str(Path('web/dist').resolve()))


if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', 18768), Handler).serve_forever()
