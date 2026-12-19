import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from app import create_app
from auth import LOGIN_LIMIT, set_user
from auth_helpers import PASSWORD, authenticated, csrf, login, provision
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.wrappers import Response


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'cache')
        self.path = Path(self.temp.name)/'test.sqlite3'
        self.app = create_app(self.path)
        self.app.config['TESTING'] = True
        provision(self.app)
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def test_every_business_route_requires_login(self):
        for method, path in [('GET','/api/state'),('GET','/api/pdf/roster'),('POST','/api/backup'),('POST','/api/students'),('DELETE','/api/classes/1')]:
            self.assertEqual(self.client.open(path,method=method).status_code,401,path)
        self.assertEqual(self.client.get('/').location,'/login')
        with self.client.get('/static/login.css') as response:
            self.assertEqual(response.status_code,200)
        self.assertEqual(self.client.get('/health').status_code,200)

    def test_single_account_and_no_registration(self):
        with closing(sqlite3.connect(self.path)) as conn:
            with self.assertRaises(ValueError):set_user(conn,'anotheruser',PASSWORD)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM users').fetchone()[0],1)
        for path in ('/signup','/register'):
            self.assertEqual(self.client.post(path).status_code,404)
        client=authenticated(self.app)
        token=client.get('/api/state').json['csrf']
        self.assertEqual(client.post('/api/register',headers={'X-CSRF-Token':token}).status_code,404)

    def test_login_csrf_wrong_password_and_rotation(self):
        token=csrf(self.client.get('/login'))
        self.assertEqual(self.client.post('/login',data={'username':'testadmin','password':PASSWORD}).status_code,403)
        self.assertEqual(login(self.client,'incorrect-password').status_code,401)
        self.assertEqual(self.client.get('/api/state').status_code,401)
        self.assertEqual(login(self.client).status_code,302)
        state=self.client.get('/api/state')
        self.assertEqual(state.status_code,200)
        self.assertNotEqual(state.json['csrf'],token)
        self.assertEqual(self.client.post('/api/backup',headers={'X-CSRF-Token':token}).status_code,403)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertTrue(conn.execute('SELECT password_hash FROM users').fetchone()[0].startswith('scrypt:'))

    def test_logout_revokes_copied_cookie(self):
        login(self.client)
        cookie=self.client.get_cookie('sagolab_erp').value
        token=self.client.get('/api/state').json['csrf']
        self.assertEqual(self.client.get('/logout').status_code,405)
        self.assertEqual(self.client.post('/logout',data={'csrf':token}).status_code,302)
        self.client.set_cookie('sagolab_erp',cookie)
        self.assertEqual(self.client.get('/api/state').status_code,401)

    def test_session_expiry_and_restart(self):
        login(self.client)
        cookie=self.client.get_cookie('sagolab_erp').value
        other=create_app(self.path).test_client()
        other.set_cookie('sagolab_erp',cookie)
        self.assertEqual(other.get('/api/state').status_code,200)
        with closing(sqlite3.connect(self.path)) as conn:
            with conn: conn.execute('UPDATE login_sessions SET expires_at=0')
        self.assertEqual(other.get('/api/state').status_code,401)

    def test_login_rate_limit_survives_restart(self):
        for _ in range(LOGIN_LIMIT):
            self.assertEqual(login(self.client,'wrong-password').status_code,401)
        other=create_app(self.path).test_client()
        self.assertEqual(login(other).status_code,429)
        with closing(sqlite3.connect(self.path)) as conn:
            with conn: conn.execute('UPDATE login_attempts SET started_at=0')
        self.assertEqual(login(other).status_code,302)

    def test_password_change_revokes_all_previous_sessions(self):
        provision(self.app,must_change=True)
        self.assertEqual(login(self.client).location,'/account/password')
        self.assertEqual(self.client.get('/api/state').status_code,403)
        other=self.app.test_client();login(other)
        token=csrf(self.client.get('/account/password'))
        payload={'csrf':token,'current_password':PASSWORD,'new_password':PASSWORD+'-changed','confirm_password':PASSWORD+'-changed'}
        self.assertEqual(self.client.post('/account/password',data={**payload,'current_password':'bad'}).status_code,400)
        self.assertEqual(self.client.post('/account/password',data=payload).status_code,302)
        self.assertEqual(self.client.get('/api/state').status_code,200)
        self.assertEqual(other.get('/api/state').status_code,401)
        fresh=self.app.test_client()
        self.assertEqual(login(fresh,PASSWORD).status_code,401)
        self.assertEqual(login(fresh,payload['new_password']).status_code,302)

    def test_subpath_https_cookie_urls_and_host(self):
        with patch.dict(os.environ,{'ERP_URL_PREFIX':'/admin','ERP_HTTPS':'1','ERP_PUBLIC_HOST':'erp.example'}):
            app=create_app(self.path)
        app.wsgi_app=DispatcherMiddleware(Response('Not found',status=404),{'/admin':app.wsgi_app})
        client=app.test_client();base='https://erp.example'
        page=client.get('/admin/login',base_url=base)
        self.assertIn('/admin/static/app.css',page.get_data(as_text=True))
        cookie=page.headers['Set-Cookie']
        for flag in ('Secure','HttpOnly','SameSite=Lax','Path=/admin'):self.assertIn(flag,cookie)
        self.assertEqual(login(client,prefix='/admin',base_url=base).location,'/admin/')
        self.assertEqual(client.get('/admin/api/state',base_url=base).status_code,200)
        self.assertEqual(client.get('/admin/api/state',base_url='https://evil.example').status_code,400)
        self.assertEqual(client.get('/api/state',base_url=base).status_code,404)
        html=client.get('/admin/',base_url=base).get_data(as_text=True)
        self.assertIn('data-root="/admin"',html)
        self.assertIn('action="/admin/logout"',html)
        self.assertEqual(client.get('/admin/static/../../data/academy.sqlite3',base_url=base).status_code,404)


if __name__=='__main__':unittest.main()
