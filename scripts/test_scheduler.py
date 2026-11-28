import datetime as dt
import io
import json
import os
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import tick
import watchdog

def clock(hour, minute=0):
    return dt.datetime(2026, 11, 28, hour+3, minute, tzinfo=dt.timezone.utc)

def payload(official='done', portal='done', **kwargs):
    return dict(status='ok', finished=True, needsOperator=False,
                official={'state':official,'runId':'run-1'}, fonteC={'state':portal}, **kwargs)

class FakeResponse(io.BytesIO):
    def __init__(self, code, data):
        super().__init__(data if isinstance(data,bytes) else json.dumps(data).encode())
        self.code=code; self.headers={'x-request-id':'trace-1'}

class FakeOpener:
    def __init__(self,status,data):
        self.response=FakeResponse(status,data); self.calls=[]
    def open(self,req,timeout):
        self.calls.append((req,timeout)); return self.response

class TickTests(unittest.TestCase):
    def test_window(self):
        self.assertFalse(tick.in_window(clock(5,29)))
        self.assertTrue(tick.in_window(clock(5,30)))
        self.assertTrue(tick.in_window(clock(20,15)))
        self.assertFalse(tick.in_window(clock(20,16)))

    def test_outside_window_never_calls_network(self):
        client=FakeOpener(200,payload())
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(tick.run(clock(0,44),client),0)
        self.assertEqual(client.calls,[])
        self.assertIn('outside_window',output.getvalue())

    def test_exact_post_contract_redacts_token_and_response(self):
        secret='fixture-secret-not-production'
        client=FakeOpener(200,payload(message=secret))
        with patch.dict(os.environ,{'COLETOR_URL':'https://collector.example.invalid','TOKEN':secret},clear=True),redirect_stdout(io.StringIO()) as output:
            self.assertEqual(tick.run(clock(10,7),client),0)
        req, timeout=client.calls[0]
        self.assertEqual(req.full_url,'https://collector.example.invalid/api/collector/tick')
        self.assertEqual(req.get_method(),'POST')
        self.assertEqual(json.loads(req.data),{'budgetMs':270000})
        self.assertEqual(req.get_header('Authorization'),'Bearer '+secret)
        self.assertEqual(timeout,300)
        self.assertNotIn(secret,output.getvalue())
        self.assertIn('finished_work',output.getvalue())

    def test_states(self):
        cases=[(200,payload('waiting_retry','error'),'degraded',2),
               (200,payload('needs_operator','done'),'needs_operator',1),
               (200,payload('not_due','done'),'idle_or_wait',0),
               (200,payload('advanced','skipped_for_budget'),'progress',0),
               (200,payload('done','blocked'),'source_wait',0),
               (409,{'status':'busy'},'busy',0),
               (409,{'status':'other'},'http_error',1),
               (500,None,'http_error',1),(200,None,'invalid_contract',1),
               (200,{'status':'ok'},'invalid_contract',1)]
        for status,data,outcome,code in cases:
            with self.subTest(outcome=outcome): self.assertEqual(tick.classify(status,data)[:2],(outcome,code))

    def test_http_error_no_replay_or_body_dump(self):
        client=FakeOpener(500,b'<html>private-body</html>')
        with patch.dict(os.environ,{'COLETOR_URL':'https://collector.example.invalid','TOKEN':'fixture'},clear=True),redirect_stdout(io.StringIO()) as output:
            self.assertEqual(tick.run(clock(15),client),1)
        self.assertEqual(len(client.calls),1)
        self.assertNotIn('private-body',output.getvalue())

    def test_no_credentials_or_non_https(self):
        for origin, token in [('https://collector.example.invalid',''),('http://collector.example.invalid','fixture')]:
            client=FakeOpener(200,payload())
            with patch.dict(os.environ,{'COLETOR_URL':origin,'TOKEN':token},clear=True),redirect_stdout(io.StringIO()):
                self.assertEqual(tick.run(clock(10),client),1)
            self.assertFalse(client.calls)

    def test_response_size_and_redirect(self):
        result=tick.request_tick('https://collector.example.invalid','fixture',FakeOpener(200,b'x'*(tick.MAX_BODY+1)))
        self.assertIsNone(result[1])
        self.assertIsNone(tick.NoRedirect().redirect_request(None,None,302,None,{},'https://other.invalid'))

class WatchdogTests(unittest.TestCase):
    def row(self,hour,minute,event='schedule',branch='main',status='completed'):
        return dict(event=event,head_branch=branch,status=status,run_started_at=clock(hour,minute).isoformat(),conclusion='success')

    def test_recent_and_missing(self):
        self.assertEqual(watchdog.assess(clock(10),[self.row(9,52)])[0]['outcome'],'recent_start')
        self.assertEqual(watchdog.assess(clock(10),[self.row(5,32),self.row(0,44)])[0]['outcome'],'cadence_gap')
        self.assertEqual(watchdog.assess(clock(6),[])[1],1)

    def test_ignore_manual_branch_queued_and_night(self):
        rows=[self.row(9,52,'workflow_dispatch'),self.row(9,53,branch='feature'),self.row(9,54,status='queued'),self.row(0,44)]
        self.assertEqual(watchdog.assess(clock(10),rows)[0]['today_scheduled_starts'],0)
        self.assertEqual(watchdog.assess(clock(1),rows)[0]['outcome'],'outside_watch_window')

    def test_invalid_history(self):
        self.assertEqual(watchdog.assess(clock(12),None)[0]['outcome'],'invalid_history')

    def test_workflow_nominal_slots(self):
        root=Path(__file__).resolve().parent
        path=root.parent/'.github/workflows/coletor-tick.yml'
        if not path.exists(): path=root/'coletor-tick.yml'  # local pre-commit layout
        expressions=re.findall(r"cron: '([^']+)'",path.read_text())
        slots=[]
        for expr in expressions:
            minutes,hours,*_=expr.split()
            if '-' in hours:
                a,b=map(int,hours.split('-')); hours=range(a,b+1)
            else: hours=[int(hours)]
            for hour in hours:
                for minute in map(int,minutes.split(',')):
                    slots.append((hour,minute))
        self.assertEqual(len(slots),58)
        self.assertEqual(len(set(slots)),58)
        for hour,minute in slots:
            self.assertNotEqual(minute,0)
            self.assertTrue(tick.in_window(dt.datetime(2026,11,28,hour,minute,tzinfo=dt.timezone.utc)))

if __name__=='__main__': unittest.main()
