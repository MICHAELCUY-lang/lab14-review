import json
import sys
import time
import urllib.request
from urllib.error import HTTPError

url = sys.argv[1]
deadline = time.monotonic() + float(sys.argv[2])
while time.monotonic() < deadline:
    start = time.time()
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            data = json.load(response)
            data['http'] = response.status
    except HTTPError as exc:
        try:
            data = json.load(exc)
        except Exception:
            data = {'db': 'DOWN'}
        data['http'] = exc.code
    except Exception as exc:
        data = {'http': 0, 'db': 'DOWN', 'error': type(exc).__name__}
    data.update(epoch=start, latency_s=round(time.time() - start, 4))
    print(json.dumps(data), flush=True)
    time.sleep(max(0, 0.5 - (time.time() - start)))
