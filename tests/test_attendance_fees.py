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


class AttendanceFeesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT/'cache')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.database = self.folder/'test.sqlite3'
        self.app = create_app(self.database, output_dir=self.folder/'pdf')
        provision(self.app)
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.executescript("""
                INSERT INTO students(id,name,joined) VALUES(1,'검증학생','2026-10-01'),(2,'미배정학생','2026-10-01');
                INSERT INTO classes(id,name,fee,fee_sessions) VALUES(1,'검증반',175000,4);
                INSERT INTO enrollments(student_id,class_id,start) VALUES(1,1,'2026-10-01');
                INSERT INTO attendance(student_id,class_id,day,status,memo) VALUES(1,1,'2026-12-01','출석','기존 메모');
            """)
        self.client = authenticated(self.app)
        self.headers = {'X-CSRF-Token': self.state()['csrf']}

    def state(self):
        return self.client.get('/api/state').json

    def save(self, **values):
        entry = dict(student_id=1, class_id=1, day='2026-12-01', **values)
        return self.client.post('/api/attendance', json={'entries': [entry]}, headers=self.headers)

    def test_marks_coexist_preserve_attendance_and_do_not_change_billing(self):
        before = self.state()
        response = self.save(fee_due=True, fee_paid=True)
        self.assertEqual(response.status_code, 200, response.json)
        after = self.state()
        self.assertEqual(after['attendance'], before['attendance'])
        self.assertEqual(after['tuition'], before['tuition'])
        self.assertEqual(after['invoices'], before['invoices'])
        self.assertEqual(after['payments'], before['payments'])
        self.assertEqual((after['attendance_fees'][0]['fee_due'], after['attendance_fees'][0]['fee_paid']), (1,1))

    def test_old_attendance_clients_and_partial_fee_edits_preserve_other_fields(self):
        self.assertEqual(self.save(fee_due=True).status_code, 200)
        self.assertEqual(self.save(fee_paid=True).status_code, 200)
        self.assertEqual(self.save(status='지각', memo='늦음').status_code, 200)
        self.assertEqual(self.save(fee_due=False).status_code, 200)
        state = self.state()
        self.assertEqual(state['attendance'][0]['status'], '지각')
        self.assertEqual(state['attendance'][0]['memo'], '늦음')
        self.assertEqual(state['attendance_fees'][0]['fee_due'], 0)
        self.assertEqual(state['attendance_fees'][0]['fee_paid'], 1)
        self.save(status='')
        self.assertEqual(self.state()['attendance'], [])
        self.assertEqual(len(self.state()['attendance_fees']), 1)
        self.save(fee_paid=False)
        self.assertEqual(self.state()['attendance_fees'], [])

    def test_fee_only_day_and_individual_scope_do_not_create_attendance(self):
        entries=[dict(student_id=1,class_id=cid,day='2026-12-02',fee_paid=True) for cid in (1,None)]
        response=self.client.post('/api/attendance',json={'entries':entries},headers=self.headers)
        self.assertEqual(response.status_code,200,response.json)
        state=self.state()
        self.assertEqual(len(state['attendance']),1)
        self.assertEqual({r['class_id'] for r in state['attendance_fees']},{1,None})
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO attendance_fees(student_id,day,fee_paid) VALUES(1,'2026-12-02',1)")

    def test_validation_and_auth_rejections_do_not_partially_save(self):
        for value in ('1',2,None,0.5,[]):
            response=self.save(status='지각',fee_due=value)
            self.assertEqual(response.status_code,400,response.json)
            self.assertEqual(self.state()['attendance'][0]['status'],'출석')
            self.assertEqual(self.state()['attendance_fees'],[])
        entry=dict(student_id=2,class_id=1,day='2026-12-02',fee_due=True)
        response=self.client.post('/api/attendance',json={'entries':[entry]},headers=self.headers)
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.post('/api/attendance',json={'entries':[entry]}).status_code,403)
        self.assertEqual(self.app.test_client().post('/api/attendance',json={'entries':[entry]}).status_code,401)
        response=self.client.post('/api/attendance',json={'entries':[
            dict(student_id=1,class_id=1,day='2026-12-02',fee_due=True),entry]},headers=self.headers)
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.state()['attendance_fees'],[])

    def test_class_and_student_pdf_include_marks_and_original_attendance(self):
        self.save(fee_due=True,fee_paid=True)
        for query in ('class_id=1','student_id=1'):
            response=self.client.get('/api/pdf/attendance?month=2026-12&'+query)
            self.assertEqual(response.status_code,200)
            with fitz.open(stream=response.data,filetype='pdf') as doc:
                text='\n'.join(p.get_text() for p in doc)
            self.assertIn('수강료 발생',text)
            self.assertIn('수강료 납부',text)
            self.assertIn('검증학생',text)
            self.assertIn('\n발\n' if query.startswith('class') else '기존 메모',text)

    def test_v14_upgrade_backs_up_and_preserves_existing_data_idempotently(self):
        with closing(sqlite3.connect(self.database)) as conn,conn:
            conn.execute('DROP TABLE attendance_fees')
            conn.execute('PRAGMA user_version=14')
            before=conn.execute('SELECT * FROM attendance').fetchall()
        create_app(self.database)
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute('SELECT * FROM attendance').fetchall(),before)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        backups=list((self.folder/'backups').glob('*pre-attendance-fees-v15*'))
        self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as conn:
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],14)
            self.assertEqual(conn.execute('SELECT * FROM attendance').fetchall(),before)
        create_app(self.database)
        self.assertEqual(len(list((self.folder/'backups').glob('*pre-attendance-fees-v15*'))),1)


if __name__ == '__main__':
    unittest.main()
