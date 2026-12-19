import base64
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from PIL import Image
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.wrappers import Response

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from app import create_app
from auth_helpers import authenticated, login, provision


def image_data(fmt='PNG', size=(120, 160), color='purple', exif=None):
    out = io.BytesIO()
    Image.new('RGB', size, color).save(out, fmt, **({'exif': exif} if exif else {}))
    mime = {'PNG': 'png', 'JPEG': 'jpeg', 'WEBP': 'webp', 'GIF': 'gif'}[fmt]
    return 'data:image/' + mime + ';base64,' + base64.b64encode(out.getvalue()).decode()


class PhotoTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / 'cache')
        self.db = Path(self.temp.name) / 'photos.sqlite3'
        self.app = create_app(self.db)
        self.app.config['TESTING'] = True
        provision(self.app)
        self.client = authenticated(self.app)
        self.headers = {'X-CSRF-Token': self.client.get('/api/state').json['csrf']}
        self.data = dict(name='사진 검증', joined='2026-10-29', status='재원')

    def tearDown(self):
        self.temp.cleanup()

    def save(self, data, sid=None):
        return self.client.open('/api/students' + (f'/{sid}' if sid else ''),
                                method='PUT' if sid else 'POST', json=data, headers=self.headers)

    def test_create_replace_keep_remove_and_restart(self):
        result = self.save({**self.data, 'photo': image_data()})
        self.assertEqual(result.status_code, 200)
        sid = result.json['id']
        url = f'/api/students/{sid}/photo'
        first = self.client.get(url).data
        before = self.client.get('/api/state').json['students'][0]['photo_revision']
        self.assertTrue(before)
        self.assertEqual(self.save({**self.data, 'memo': '일반 수정'}, sid).status_code, 200)
        self.assertEqual(self.client.get(url).data, first)
        self.assertEqual(self.save({**self.data, 'photo': image_data('WEBP', color='orange')}, sid).status_code, 200)
        self.assertNotEqual(self.client.get(url).data, first)
        current = self.client.get(url).data
        fresh = authenticated(create_app(self.db))
        self.assertEqual(fresh.get(url).data, current)
        self.assertEqual(self.save({**self.data, 'photo': None}, sid).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get('/api/state').json['students'][0]['photo_revision'], '')

    def test_invalid_photos_do_not_create_or_modify_students(self):
        sid = self.save({**self.data, 'photo': image_data()}).json['id']
        original = self.client.get(f'/api/students/{sid}/photo').data
        for photo in [False, {}, '', 'data:image/jpeg;base64,bm90LWFuLWltYWdl',
                      image_data('GIF').replace('image/gif', 'image/png'),
                      'data:image/jpeg;base64,' + 'A' * 1_400_000,
                      image_data(size=(6000, 4001))]:
            with self.subTest(photo=str(photo)[:50]):
                payload = {**self.data, 'name': '변경 금지', 'photo': photo}
                self.assertEqual(self.save(payload).status_code, 400)
                self.assertEqual(self.save(payload, sid).status_code, 400)
                self.assertEqual(self.client.get(f'/api/students/{sid}/photo').data, original)
        state = self.client.get('/api/state').json['students']
        self.assertEqual(len(state), 1)
        self.assertEqual(state[0]['name'], self.data['name'])
        self.assertEqual(self.save({**self.data, 'name': '', 'photo': None}, sid).status_code, 400)
        self.assertEqual(self.client.get(f'/api/students/{sid}/photo').data, original)

    def test_auth_csrf_missing_and_prefix(self):
        sid = self.save({**self.data, 'photo': image_data()}).json['id']
        url = f'/api/students/{sid}/photo'
        self.assertEqual(self.app.test_client().get(url).status_code, 401)
        self.assertEqual(self.client.put(f'/api/students/{sid}', json={**self.data, 'photo': None}).status_code, 403)
        self.assertEqual(self.client.get('/api/students/99999/photo').status_code, 404)
        app = create_app(self.db)
        app.wsgi_app = DispatcherMiddleware(Response(status=404), {'/admin': app.wsgi_app})
        client = app.test_client()
        self.assertEqual(login(client, prefix='/admin').status_code, 302)
        response = client.get('/admin' + url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'image/jpeg')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')

    def test_resize_orientation_and_remove_metadata(self):
        exif = Image.Exif()
        exif[274] = 6
        exif[270] = 'private metadata'
        sid = self.save({**self.data, 'photo': image_data('JPEG', size=(1600, 1200), exif=exif)}).json['id']
        with Image.open(io.BytesIO(self.client.get(f'/api/students/{sid}/photo').data)) as im:
            self.assertEqual(im.size, (720, 960))
            self.assertEqual(im.format, 'JPEG')
            self.assertFalse(im.getexif())

    def test_backup_includes_photo_without_exposing_blob_in_state_or_audit(self):
        upload = image_data()
        sid = self.save({**self.data, 'photo': upload}).json['id']
        state = self.client.get('/api/state')
        self.assertNotIn('base64', state.get_data(as_text=True))
        path = self.client.post('/api/backup', headers=self.headers).json['path']
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(conn.execute('SELECT content FROM student_photos WHERE student_id=?', (sid,)).fetchone()[0],
                             self.client.get(f'/api/students/{sid}/photo').data)
            audit = conn.execute("SELECT details FROM audit WHERE action='POST students'").fetchone()[0]
            self.assertNotIn('base64', audit)
            self.assertEqual(json.loads(audit)['input']['photo'], '사진 저장')

    def test_existing_database_upgrade_preserves_business_data(self):
        sid = self.save(self.data).json['id']
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute('DROP TABLE student_photos')
            conn.execute('PRAGMA user_version=2')
            conn.commit()
        client = authenticated(create_app(self.db))
        students = client.get('/api/state').json['students']
        self.assertEqual(students[0]['id'], sid)
        self.assertEqual(students[0]['name'], self.data['name'])
        self.assertEqual(students[0]['photo_revision'], '')


if __name__ == '__main__':
    unittest.main()
