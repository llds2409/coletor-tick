"""Detect gaps in real workflow starts without invoking the Coletor."""
import datetime as dt
import json
import os
import sys
import urllib.request
from tick import BRT, safe_id, emit, NoRedirect

API = 'https://api.github.com/repos/llds2409/coletor-tick/actions/workflows/coletor-tick.yml/runs?event=schedule&per_page=100'
MAX_BODY = 2 * 1024 * 1024

def parse_time(value):
    try:
        parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed if parsed.tzinfo else None
    except (ValueError, TypeError, AttributeError):
        return None

def assess(now, runs):
    local = now.astimezone(BRT)
    minute = local.hour * 60 + local.minute
    if not 6 * 60 <= minute <= 20 * 60 + 15:
        return {'outcome': 'outside_watch_window'}, 0
    if not isinstance(runs, list):
        return {'outcome': 'invalid_history'}, 1
    starts = []
    for run in runs:
        if not isinstance(run, dict) or run.get('event') != 'schedule' or run.get('head_branch') != 'main' or run.get('status') in ('queued', 'waiting', 'requested') or run.get('conclusion') == 'cancelled':
            continue
        start = parse_time(run.get('run_started_at'))
        if start and start <= now and start.astimezone(BRT).date() == local.date() and dt.time(5,30) <= start.astimezone(BRT).time() <= dt.time(20,15):
            starts.append(start)
    latest = max(starts, default=None)
    # 10–20 min nominal; give 45 min to absorb delayed events.
    age = round((now-latest).total_seconds()/60, 1) if latest else None
    result = {'outcome': 'cadence_gap' if age is None or age > 45 else 'recent_start',
              'today_scheduled_starts': len(starts), 'minutes_since_start': age,
              'last_started_brt': latest.astimezone(BRT).isoformat() if latest else None}
    return result, 1 if result['outcome'] == 'cadence_gap' else 0

def run():
    now = dt.datetime.now(dt.timezone.utc)
    local = now.astimezone(BRT)
    if not 6 * 60 <= local.hour * 60 + local.minute <= 20 * 60 + 15:
        emit({'outcome':'outside_watch_window'}); return 0
    try:
        token = os.environ.get('GITHUB_TOKEN', '')
        headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'coletor-tick-watchdog'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        req = urllib.request.Request(API, headers=headers)
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=15) as response:
            raw = response.read(MAX_BODY + 1)
        if len(raw) > MAX_BODY:
            raise ValueError('history too large')
        data = json.loads(raw)
        result, code = assess(now, data.get('workflow_runs') if isinstance(data, dict) else None)
        emit(dict(result, started_brt=local.isoformat(), run_id=safe_id(os.environ.get('GITHUB_RUN_ID'))))
        if code:
            print('::error::Scheduler cadence requires attention')
        return code
    except (OSError, ValueError, urllib.error.URLError):
        emit({'outcome':'history_unavailable'}); return 1

if __name__ == '__main__':
    sys.exit(run())
