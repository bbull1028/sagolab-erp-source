import secrets
import re
import sqlite3
from contextlib import closing
from auth import set_user

PASSWORD = secrets.token_urlsafe(24)


def provision(app, must_change=False):
    with closing(sqlite3.connect(app.config['DATABASE'])) as conn:
        set_user(conn, 'testadmin', PASSWORD, must_change=must_change)


def csrf(response):
    return re.search(r'name="csrf" value="([a-f0-9]+)"', response.get_data(as_text=True)).group(1)


def login(client, password=PASSWORD, prefix='', base_url='http://localhost'):
    token = csrf(client.get(prefix+'/login', base_url=base_url))
    return client.post(prefix+'/login', data={'username':'testadmin','password':password,'csrf':token}, base_url=base_url)


def authenticated(app):
    client=app.test_client()
    assert login(client).status_code == 302
    return client
