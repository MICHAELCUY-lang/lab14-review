import json
import os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from common import connect


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        result = {'zone': os.environ.get('ZONE', '?'), 'checked': datetime.now(timezone.utc).isoformat()}
        status = 200
        if self.path == '/health':
            result['web'] = 'ok'
        else:
            try:
                with connect() as db:
                    result['rows'], result['max_id'] = db.execute('SELECT count(*), coalesce(max(id),0) FROM notes').fetchone()
                result['db'] = 'ok'
            except Exception as exc:
                result.update(db='DOWN', error=type(exc).__name__)
                status = 503
        body = json.dumps(result).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(('0.0.0.0', 8080), Handler).serve_forever()
