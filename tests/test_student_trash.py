"""Restorable student removal, including linked records and stale tabs."""
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from app import create_app
from auth_helpers import authenticated, provision


class StudentTrashTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/'test.sqlite3'
        self.app = create_app(self.path)
        provision(self.app)
        self.client = authenticated(self.app)
        self.headers = {'X-CSRF-Token': self.state()['csrf']}
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                INSERT INTO students(id,name,joined,status,memo) VALUES
                    (1,'동명이인','2026-10-01','재원','보존'),
                    (2,'동명이인','2026-10-01','재원','다른 학생'),
                    (3,'상담학생','2026-10-01','상담',''),
                    (4,'퇴원생','2026-10-01','퇴원',''),
                    (5,'휴원생','2026-10-01','휴원','');
                INSERT INTO student_photos VALUES (1,X'1234','revision');
                INSERT INTO classes(id,name,fee) VALUES (1,'수학',100);
                INSERT INTO enrollments(student_id,class_id,start)
                    VALUES(1,1,'2026-10-01'),(2,1,'2026-10-01');
                INSERT INTO attendance(student_id,class_id,day,status) VALUES(1,1,'2026-10-02','출석');
                INSERT INTO consultations(student_id,day,kind,title,content)
                    VALUES(1,'2026-10-02','학생 일지','복습','숙제');
                INSERT INTO lessons(id,class_id,day,title,content) VALUES(1,1,'2026-10-02','단원','수업');
                INSERT INTO lesson_students VALUES(1,1),(1,2);
                INSERT INTO invoices(id,student_id,class_id,month,title,amount,due)
                    VALUES(1,1,1,'2026-10','원비',100,'2026-10-20');
                INSERT INTO payments(invoice_id,day,amount,method) VALUES(1,'2026-10-20',100,'현금');
                INSERT INTO exams(id,title,day,class_id,total) VALUES(1,'시험','2026-10-04',1,100);
                INSERT INTO grades(student_id,exam_id,day,score) VALUES(1,1,'2026-10-04',95);
            """)

    def state(self):
        return self.client.get('/api/state').get_json()

    def move(self, sid, restore=None):
        path = '/api/students/'+str(sid)
        if restore is not None:
            return self.client.post(path+'/restore', json={'deleted_at':restore}, headers=self.headers)
        return self.client.delete(path, json={}, headers=self.headers)

    def test_restore_exact_record_after_restart(self):
        before = self.state()
        self.assertEqual(before['deleted_students'], [])
        self.assertEqual(self.move(1).status_code, 200)
        self.app = create_app(self.path)
        self.client = authenticated(self.app)
        after = self.state()
        self.headers = {'X-CSRF-Token':after['csrf']}
        self.assertEqual([s['id'] for s in after['students']], [2,3,4,5])
        self.assertEqual([s['id'] for s in after['deleted_students']], [1])
        self.assertEqual([e['student_id'] for e in after['enrollments']], [2])
        self.assertEqual(after['consultations'], [])
        self.assertEqual(after['lessons'][0]['student_ids'], [2])
        self.assertEqual(after['payments'], before['payments'])
        self.assertEqual(after['grades'], before['grades'])
        stamp = after['deleted_students'][0]['deleted_at']
        self.assertEqual(self.move(1, stamp).status_code, 200)
        restored = self.state()
        for k in ('students','enrollments','attendance','consultations','lessons','invoices','payments','grades','tuition'):
            self.assertEqual(restored[k], before[k], k)
        self.assertEqual(restored['deleted_students'], [])
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_no_new_charges_or_stale_edits_and_linked_history_preserved(self):
        self.assertEqual(self.move(1).status_code, 200)
        stamp = self.state()['deleted_students'][0]['deleted_at']
        def save(path, **data):
            return self.client.put('/api/'+path, json=data, headers=self.headers)
        self.assertEqual(save('students/1',name='변경',joined='2026-10-01',status='재원').status_code,409)
        self.assertEqual(save('lessons/1',class_id=1,day='2026-10-02',title='단원',content='복습',student_ids=[2]).status_code,200)
        self.assertEqual(save('exams/1/participants',student_ids=[2]).status_code,200)
        bill = self.client.post('/api/billing',json=dict(class_id=1,month='2026-11',due='2026-11-20'),headers=self.headers)
        self.assertEqual(bill.status_code,200)
        self.assertEqual(self.move(1, stamp).status_code,200)
        state = self.state()
        self.assertEqual([x['student_id'] for x in state['invoices'] if x['month']=='2026-11'], [2])
        self.assertEqual(state['lessons'][0]['student_ids'], [1,2])
        self.assertTrue(any(g['student_id']==1 and g['score']==95 for g in state['grades']))

    def test_roster_and_attendance_reports_exclude_hidden_students(self):
        self.assertEqual(self.move(1).status_code,200)
        placeholder = self.path.parent/'report.pdf'
        placeholder.write_bytes(b'%PDF')
        with patch('reports.make_report', return_value=placeholder) as report:
            for kind in ('roster','attendance'):
                with self.client.get('/api/pdf/'+kind+'?class_id=1&month=2026-10') as response:
                    self.assertEqual(response.status_code,200)
                data = report.call_args.args[1]
                self.assertNotIn(1, [s['id'] for s in data['students']])
                self.assertEqual([r['student_id'] for r in data['enrollments']], [2])
                self.assertEqual(data['attendance'], [])

    def test_csrf_duplicates_stale_restore_and_statuses(self):
        self.assertEqual(self.client.delete('/api/students/1',json={}).status_code,403)
        self.assertEqual(self.move(99).status_code,404)
        before = self.state()['students']
        for sid in (3,4,5):
            self.assertEqual(self.move(sid).status_code,200)
            stamp = self.state()['deleted_students'][0]['deleted_at']
            self.assertEqual(self.move(sid).status_code,409)
            self.assertEqual(self.client.post(f'/api/students/{sid}/restore',json={'deleted_at':stamp}).status_code,403)
            self.assertEqual(self.move(sid,'stale').status_code,409)
            self.assertEqual(self.move(sid,stamp).status_code,200)
            self.assertEqual(self.move(sid,stamp).status_code,409)
        self.assertEqual(self.state()['students'], before)
