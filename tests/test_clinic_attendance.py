import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from app import create_app
from auth_helpers import authenticated, provision


class ClinicAttendanceTest(unittest.TestCase):
    def setUp(self):
        (ROOT/'cache').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT/'cache')
        self.folder = Path(self.temp.name)
        self.database = self.folder/'legacy.sqlite3'
        with closing(sqlite3.connect(self.database)) as conn:
            conn.executescript((ROOT/'tests/fixtures/schema_v5.sql').read_text(encoding='utf-8'))
            conn.executescript("""
                INSERT INTO students(id,name,joined) VALUES(7,'검증학생','2026-10-01');
                INSERT INTO classes(id,name) VALUES(3,'검증반');
                INSERT INTO enrollments(student_id,class_id,start) VALUES(7,3,'2026-10-01');
                INSERT INTO attendance(id,student_id,class_id,day,status,memo) VALUES(9,7,3,'2026-10-02','보강','원본 메모');
                INSERT INTO attendance(id,student_id,day,status) VALUES(10,7,'2026-10-02','공결');
                INSERT INTO exams(id,title,total) VALUES(4,'기존 시험',100);
                INSERT INTO grades(id,student_id,exam_id,day,score) VALUES(6,7,4,'2026-10-01',80);
                INSERT INTO exam_papers VALUES(4,'빈 시험.pdf',X'001122','blank-original');
                INSERT INTO graded_papers VALUES(6,'풀이.pdf',X'334455','solved-original');
                CREATE INDEX legacy_attendance_status ON attendance(status);
                CREATE TRIGGER legacy_attendance_update AFTER UPDATE ON attendance BEGIN
                    INSERT INTO audit(action,details) VALUES('legacy trigger','preserved');
                END;
            """)

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self, path=None):
        with closing(sqlite3.connect(path or self.database)) as conn:
            columns={'classes':'id,name,subject,teacher,schedule,room,fee,active,memo','exams':'id,title,round,kind,subject,total'}
            return {name:conn.execute(f'SELECT {columns.get(name,"*")} FROM {name} ORDER BY 1').fetchall() for name in
                    ('students','classes','enrollments','attendance','exams','grades','exam_papers','graded_papers','audit')}

    def test_v5_upgrade_preserves_ids_rows_files_indexes_triggers_and_backup(self):
        before = self.snapshot()
        create_app(self.database)
        self.assertEqual(self.snapshot(),before)
        backups=list((self.folder/'backups').glob('*pre-attendance-v6*'))
        self.assertEqual(len(backups),1)
        self.assertEqual(self.snapshot(backups[0]),before)
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertIsNotNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='legacy_attendance_status'").fetchone())
            conn.execute("UPDATE attendance SET status='클리닉' WHERE id=9")
            self.assertEqual(conn.execute("SELECT action FROM audit").fetchone()[0],'legacy trigger')
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO attendance(student_id,day,status) VALUES(7,'2026-10-02','클리닉')")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE attendance SET status='잘못된 상태' WHERE id=9")
            conn.commit()
        create_app(self.database)
        self.assertEqual(len(list((self.folder/'backups').glob('*pre-attendance-v6*'))),1)

    def test_invalid_foreign_key_rolls_back_migration(self):
        with closing(sqlite3.connect(self.database)) as conn:
            conn.execute('UPDATE attendance SET student_id=999 WHERE id=9')
            conn.commit()
            old_sql=conn.execute("SELECT sql FROM sqlite_master WHERE name='attendance'").fetchone()[0]
        before=self.snapshot()
        with self.assertRaisesRegex(RuntimeError,'연결 자료'):
            create_app(self.database)
        self.assertEqual(self.snapshot(),before)
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute("SELECT sql FROM sqlite_master WHERE name='attendance'").fetchone()[0],old_sql)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],5)

    def test_class_individual_clinic_save_reload_pdf_and_clear(self):
        app=create_app(self.database,output_dir=self.folder/'pdf')
        provision(app)
        client=authenticated(app)
        headers={'X-CSRF-Token':client.get('/api/state').json['csrf']}
        entries=[dict(student_id=7,class_id=cid,day='2026-10-21',status='클리닉',memo='오답 개별 지도') for cid in (3,None)]
        saved=client.post('/api/attendance',json={'entries':entries},headers=headers)
        self.assertEqual(saved.status_code,200,saved.json)
        records=client.get('/api/state').json['attendance']
        self.assertEqual([r['status'] for r in records if r['day']=='2026-10-21'],['클리닉','클리닉'])
        for scope in ('class_id=3','student_id=7'):
            response=client.get('/api/pdf/attendance?month=2026-10&'+scope)
            self.assertEqual(response.status_code,200)
            with fitz.open(stream=response.data,filetype='pdf') as doc:
                text='\n'.join(p.get_text() for p in doc)
                self.assertIn('클리닉',text)
                if scope.startswith('class'):
                    self.assertIn('\n클\n',text)
                else:
                    self.assertIn('오답 개별 지도',text)
        client.post('/api/attendance',json={'entries':[dict(entries[0],status='')]},headers=headers)
        records=client.get('/api/state').json['attendance']
        self.assertEqual(len([r for r in records if r['day']=='2026-10-21']),1)
        self.assertEqual(next(r for r in records if r['day']=='2026-10-21')['class_id'],None)


if __name__=='__main__':
    unittest.main()
