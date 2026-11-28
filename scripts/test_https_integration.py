"""Real HTTPS round trip against an isolated loopback fixture, no production credentials."""
import datetime as dt
import io
import json
import os
import ssl
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import tick

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def do_POST(self):
        self.server.seen.append((self.path,self.headers.get('Authorization'),json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
        if self.server.mode == 'redirect':
            self.send_response(302); self.send_header('Location','https://other.invalid'); self.end_headers(); return
        self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('x-request-id','fixture-trace'); self.end_headers()
        self.wfile.write(json.dumps({'status':'ok','finished':True,'needsOperator':False,'official':{'state':'waiting_retry','runId':'fixture-run'},'fonteC':{'state':'error'}}).encode())

class HTTPSIntegration(unittest.TestCase):
    def test_real_post_response_and_redirect_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); cert=root/'cert.pem'; key=root/'key.pem'; config=root/'openssl.cnf'
            config.write_text('[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n[dn]\nCN=localhost\n[ext]\nsubjectAltName=IP:127.0.0.1\n')
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',str(key),'-out',str(cert),'-days','1','-config',str(config)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            server=HTTPServer(('127.0.0.1',0),Handler)
            server.seen=[]; server.mode='normal'
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(cert,key)
            server.socket=ctx.wrap_socket(server.socket,server_side=True)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                opener=urllib.request.build_opener(tick.NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))),urllib.request.ProxyHandler({}))
                now=dt.datetime(2026,11,28,15,0,tzinfo=dt.timezone.utc)
                origin=f'https://127.0.0.1:{server.server_port}'
                with patch.dict(os.environ,{'COLETOR_URL':origin,'TOKEN':'fixture-token'},clear=True),redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(tick.run(now,opener),2)
                    server.mode='redirect'
                    self.assertEqual(tick.run(now,opener),1)
                self.assertEqual(server.seen,[('/api/collector/tick','Bearer fixture-token',{'budgetMs':270000})]*2)
                self.assertIn('degraded',output.getvalue())
                self.assertIn('fixture-trace',output.getvalue())
                self.assertNotIn('fixture-token',output.getvalue())
            finally:
                server.shutdown();server.server_close();thread.join(timeout=2)

if __name__=='__main__': unittest.main()
