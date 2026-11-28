"""Bounded, secret-safe scheduler client for the existing Coletor tick API."""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

BRT = ZoneInfo('America/Sao_Paulo')
MAX_BODY = 65536
WINDOW_START, WINDOW_END = dt.time(5, 30), dt.time(20, 15)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def in_window(now):
    return WINDOW_START <= now.astimezone(BRT).time() <= WINDOW_END

def safe_id(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9:_-]{1,100}', value) else None

def tick_url(origin):
    p = urllib.parse.urlsplit(origin)
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ('', '/'):
        raise ValueError('invalid HTTPS origin')
    return origin.rstrip('/') + '/api/collector/tick'

def request_tick(origin, token, opener=None):
    url = tick_url(origin)
    if not token or any(c in token for c in '\r\n'):
        raise ValueError('missing/invalid tick credential')
    opener = opener or urllib.request.build_opener(NoRedirect())
    req = urllib.request.Request(url, data=b'{"budgetMs":270000}', method='POST', headers={
        'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json',
    })
    try:
        response = opener.open(req, timeout=300)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        status = response.code
        trace = safe_id(response.headers.get('x-request-id'))
        body = response.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        return status, None, trace
    try:
        data = json.loads(body)
    except (ValueError, UnicodeError):
        data = None
    return status, data, trace

OFFICIAL = {'disabled','not_due','advanced','done','waiting_retry','needs_operator','not_scheduled'}
PORTAL = {'disabled','not_due','skipped_for_budget','advanced','done','error','waiting','blocked','cooldown'}

def classify(http, data):
    if http == 409 and isinstance(data, dict) and data.get('status') == 'busy':
        return 'busy', 0, None, None
    if http != 200:
        return 'http_error', 1, None, None
    if not isinstance(data, dict) or data.get('status') != 'ok' or type(data.get('needsOperator')) is not bool or type(data.get('finished')) is not bool:
        return 'invalid_contract', 1, None, None
    official, portal = data.get('official'), data.get('fonteC')
    if not isinstance(official, dict) or official.get('state') not in OFFICIAL or not isinstance(portal, dict) or portal.get('state') not in PORTAL:
        return 'invalid_contract', 1, None, None
    os_, ps = official['state'], portal['state']
    if data['needsOperator'] or os_ == 'needs_operator':
        return 'needs_operator', 1, os_, ps
    if os_ == 'waiting_retry' or ps == 'error':
        return 'degraded', 2, os_, ps
    if ps in ('blocked','cooldown'):
        return 'source_wait', 0, os_, ps
    if os_ == 'done' and ps == 'done':
        return 'finished_work', 0, os_, ps
    if os_ == 'advanced' or ps == 'advanced' or not data['finished']:
        return 'progress', 0, os_, ps
    return 'idle_or_wait', 0, os_, ps

def emit(result):
    # Public workflow: never print the raw HTTP body, headers, token or exception text.
    line = json.dumps(result, ensure_ascii=True, separators=(',', ':'))
    print(line)
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if path:
        with open(path, 'a', encoding='utf-8') as stream:
            stream.write('### Estado do tick\n\n```json\n' + line + '\n```\n')

def run(now=None, opener=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    base = {'run_id': safe_id(os.environ.get('GITHUB_RUN_ID')), 'started_brt': now.astimezone(BRT).isoformat(),
            'event': safe_id(os.environ.get('GITHUB_EVENT_NAME'))}
    if not in_window(now):
        emit(dict(base, outcome='outside_window', http=None))
        return 0
    try:
        status, payload, trace = request_tick(os.environ.get('COLETOR_URL', ''), os.environ.get('TOKEN', ''), opener)
        outcome, code, official, portal = classify(status, payload)
        ids = {}
        if isinstance(payload, dict):
            for name in ('official', 'fonteC'):
                step = payload.get(name)
                if isinstance(step, dict):
                    ids[name] = safe_id(step.get('runId'))
        emit(dict(base, outcome=outcome, http=status, trace=trace, official=official, fonteC=portal, collector_run_ids=ids))
        if code:
            print('::error::Tick did not complete healthy work: ' + outcome)
        elif outcome in ('source_wait', 'busy'):
            print('::warning::Tick deferred: ' + outcome)
        return code
    except (OSError, ValueError, urllib.error.URLError):
        emit(dict(base, outcome='transport_or_config_error', http=None))
        print('::error::Tick transport/configuration failure; no automatic POST replay')
        return 1

if __name__ == '__main__':
    sys.exit(run())
