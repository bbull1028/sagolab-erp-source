import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from app import create_app
from auth_helpers import authenticated, provision


class StudentStatusTest(unittest.TestCase):
    def setUp(self):
        (ROOT/'cache').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT/'cache')
        self.root = Path(self.temp.name)
        self.database = self.root/'legacy.sqlite3'
        with closing(sqlite3.connect(self.database)) as conn:
            conn.executescript((ROOT/'tests/fixtures/schema_v3.sql').read_text(encoding='utf-8'))
            conn.executescript("""
                INSERT INTO students(id,name,joined,memo) VALUES(7,'기존 학생','2026-10-01','원본 메모');
                INSERT INTO classes(id,name) VALUES(3,'기존 클래스');
                INSERT INTO enrollments(student_id,class_id,start) VALUES(7,3,'2026-10-01');
                INSERT INTO attendance(student_id,class_id,day,status) VALUES(7,3,'2026-10-02','지각');
                INSERT INTO invoices(id,student_id,class_id,month,title,amount,due)
                    VALUES(5,7,3,'2026-10','원비',100,'2026-10-20');
                INSERT INTO payments(invoice_id,day,amount,method) VALUES(5,'2026-10-20',100,'현금');
                INSERT INTO consultations(student_id,day,kind,title,content)
                    VALUES(7,'2026-10-01','학생 상담','이전 상담','기존 상담 내용');
                INSERT INTO student_photos(student_id,content,revision) VALUES(7,X'001122FF','original');
                CREATE INDEX legacy_student_name ON students(name);
            """)

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self, database=None):
        with closing(sqlite3.connect(database or self.database)) as conn:
            return {table: conn.execute(f'SELECT {"id,name,subject,teacher,schedule,room,fee,active,memo" if table=="classes" else "*"} FROM {table} ORDER BY 1').fetchall()
                    for table in ('students','classes','enrollments','attendance','invoices',
                                  'payments','consultations','student_photos')}

    def test_v3_upgrade_preserves_rows_photos_links_and_backup(self):
        before = self.snapshot()
        create_app(self.database)
        self.assertEqual(self.snapshot(), before)
        backups = list((self.root/'backups').glob('*pre-status-v4*'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(self.snapshot(backups[0]), before)
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0], 15)
            self.assertIsNotNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='legacy_student_name'").fetchone())
            conn.execute("UPDATE students SET status='상담' WHERE id=7")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE students SET status='허용 안 됨' WHERE id=7")
            conn.commit()
        create_app(self.database)
        self.assertEqual(len(list((self.root/'backups').glob('*pre-status-v4*'))), 1)
        self.assertEqual(self.snapshot()['students'][0][10], '상담')

    def test_failed_migration_rolls_back_and_preserves_backup(self):
        with closing(sqlite3.connect(self.database)) as conn:
            conn.execute('PRAGMA foreign_keys=OFF')
            conn.execute("INSERT INTO consultations(student_id,day,kind,title,content) VALUES(999,'2026-10-01','학생 상담','불완전한 연결','검증')")
            old_sql = conn.execute("SELECT sql FROM sqlite_master WHERE name='students'").fetchone()[0]
            conn.commit()
        before = self.snapshot()
        with self.assertRaisesRegex(RuntimeError, '연결 자료'):
            create_app(self.database)
        self.assertEqual(self.snapshot(), before)
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute("SELECT sql FROM sqlite_master WHERE name='students'").fetchone()[0], old_sql)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0], 3)
            self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='students_status_v4'").fetchone())

    def test_consultation_student_create_log_edit_and_enroll_after_conversion(self):
        app = create_app(self.root/'new.sqlite3')
        provision(app)
        client = authenticated(app)
        headers = {'X-CSRF-Token':client.get('/api/state').json['csrf']}
        student = dict(name='상담만 한 학생',status='상담',joined='2026-10-29')
        response = client.post('/api/students',json=student,headers=headers)
        self.assertEqual(response.status_code, 200, response.json)
        sid = response.json['id']
        log = dict(student_id=sid,day='2026-10-29',kind='학생 상담',title='입학 문의',content='상담만 진행')
        self.assertEqual(client.post('/api/consultations',json=log,headers=headers).status_code, 200)
        cid = client.post('/api/classes',json=dict(name='검증반',fee=100),headers=headers).json['id']
        enrollment = dict(student_id=sid,class_id=cid,start='2026-10-01')
        self.assertEqual(client.post('/api/enrollments',json=enrollment,headers=headers).status_code, 400)
        self.assertEqual(client.put(f'/api/students/{sid}',json={**student,'status':'재원'},headers=headers).status_code, 200)
        self.assertEqual(client.post('/api/enrollments',json=enrollment,headers=headers).status_code, 200)
        self.assertEqual(client.put(f'/api/students/{sid}',json=student,headers=headers).status_code, 200)
        response = client.post('/api/billing',json=dict(class_id=cid,month='2026-10',due='2026-10-31'),headers=headers)
        self.assertEqual(response.status_code, 200, response.json)
        state = authenticated(create_app(self.root/'new.sqlite3')).get('/api/state').json
        self.assertEqual(state['students'][0]['status'], '상담')
        self.assertEqual(state['consultations'][0]['student_id'], sid)
        self.assertEqual(state['invoices'], [])
