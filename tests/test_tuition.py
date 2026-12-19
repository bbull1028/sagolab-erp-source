import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from pypdf import PdfReader

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from app import create_app
from auth_helpers import provision,authenticated


def seed_tuition(database):
    with closing(sqlite3.connect(database)) as conn,conn:
        conn.executemany('INSERT INTO students(id,name,school,grade,joined) VALUES (?,?,?,?,?)',[
            (1,'검증학생 가','검증중학교','중2','2026-01-01'),(2,'검증학생 나','검증중학교','중1','2026-01-01')])
        conn.executemany('INSERT INTO classes(id,name,fee,fee_sessions,schedule) VALUES (?,?,?,?,?)',[
            (1,'물리·화학 A반',175000,4,'토 오전 9~12'),(2,'생물·지학 A반',200000,4,'일 오후 1~4'),(3,'기준 미입력',0,None,'')])
        conn.executemany('INSERT INTO enrollments(student_id,class_id,start,end) VALUES (?,?,?,?)',[
            (1,1,'2026-01-01','2026-02-01'),(1,2,'2026-01-01',None),(2,1,'2026-01-01',None),(2,3,'2026-01-01',None)])
        conn.executemany('INSERT INTO attendance(student_id,class_id,day,status) VALUES (?,?,?,?)',[
            (1,1,'2026-09-26','출석'),(1,1,'2026-10-03','출석'),(1,1,'2026-10-10','지각'),
            (1,1,'2026-10-17','결석'),(1,1,'2026-10-18','클리닉'),(1,1,'2026-10-20','조퇴'),
            (1,1,'2026-10-21','보강'),(1,1,'2026-10-22','공결'),(1,1,'2026-10-24','출석'),
            (1,1,'2026-10-31','출석'),(1,1,'2026-11-14','출석'),(1,None,'2026-10-04','출석'),
            (1,2,'2026-10-04','출석'),(2,1,'2026-10-03','출석')])


class TuitionTest(unittest.TestCase):
    def setUp(self):
        self.clock=patch('app.today',return_value='2026-11-10');self.clock.start();self.addCleanup(self.clock.stop)
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'cache');self.addCleanup(self.temp.cleanup)
        self.folder=Path(self.temp.name);self.database=self.folder/'test.sqlite3'
        self.app=create_app(self.database,output_dir=self.folder/'pdf')
        provision(self.app);seed_tuition(self.database);self.client=authenticated(self.app)
        self.headers={'X-CSRF-Token':self.client.get('/api/state').json['csrf']}

    def state(self):
        return self.client.get('/api/state').json

    def account(self,sid=1,cid=1):
        return next(a for a in self.state()['tuition']['accounts'] if a['student_id']==sid and a['class_id']==cid)

    def receipt(self,**changes):
        data=dict(student_id=1,class_id=1,sequence=1,day='2026-10-01',amount=175000,request_key=str(uuid4()))
        data.update(changes)
        return self.client.post('/api/tuition/receipts',json=data,headers=self.headers)

    def plan(self,**changes):
        data=dict(student_id=1,class_id=1,start_day='2026-10-01',sequence=2,due_day='')
        data.update(changes)
        return self.client.post('/api/tuition/plans',json=data,headers=self.headers)

    def test_count_policy_cutoff_class_isolation_and_next_monday(self):
        a=self.account()
        self.assertEqual([(d['day'],d['status']) for d in a['attendance']],[('2026-10-03','출석'),('2026-10-10','지각'),('2026-10-21','보강'),('2026-10-24','출석'),('2026-10-31','출석')])
        self.assertEqual([(c['attended'],c['due_day']) for c in a['cycles']],[(4,''),(1,'2026-10-26')])
        self.assertEqual(self.account(1,2)['cycles'][0]['attended'],1)
        self.assertEqual(self.account(2,1)['cycles'][0]['attended'],1)
        self.assertFalse(a['cycles'][0]['due_now'])

    def test_four_sunday_lessons_make_one_renewal_due_in_following_week(self):
        with closing(sqlite3.connect(self.database)) as conn,conn:
            conn.execute('DELETE FROM attendance WHERE student_id=1 AND class_id=1')
            conn.executemany('INSERT INTO attendance(student_id,class_id,day,status) VALUES (1,1,?,?)',[
                ('2026-10-04','출석'),('2026-10-11','지각'),('2026-10-18','출석'),
                ('2026-10-21','클리닉'),('2026-10-25','출석'),('2026-11-01','출석')])
        cycles=self.account()['cycles']
        self.assertEqual(cycles[0]['due_day'],'')
        self.assertFalse(cycles[0]['due_now'])
        self.assertEqual((cycles[1]['due_day'],cycles[1]['due_end']),('2026-10-26','2026-10-30'))
        self.assertEqual(sum(c['balance'] for c in cycles if c['due_now']),175000)
        self.assertEqual(self.receipt(sequence=2,day='2026-10-28').status_code,200)
        self.assertFalse(any(c['due_now'] for c in self.account()['cycles']))
        self.assertEqual(self.state()['tuition']['receipts'][0]['day'],'2026-10-28')

    def test_payment_before_october_is_allowed_without_moving_attendance_start(self):
        response=self.receipt(day='2026-09-25')
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.account()['start_day'],'2026-10-01')
        ident=response.json['id']
        changed=self.client.put(f'/api/tuition/receipts/{ident}',json={'day':'2026-08-31','amount':175000},headers=self.headers)
        self.assertEqual(changed.status_code,200,changed.json)
        self.assertEqual(self.state()['tuition']['receipts'][0]['day'],'2026-08-31')

    def test_receipt_date_does_not_reset_attendance_partial_void_and_overpayment(self):
        first=self.receipt(amount=100000)
        self.assertEqual(first.status_code,200,first.json)
        second=self.receipt(amount=75000,day='2026-11-01')
        self.assertEqual(second.status_code,200,second.json)
        c=self.account()['cycles'][0];self.assertEqual((c['paid'],c['balance'],c['attended']),(175000,0,4))
        self.assertEqual(self.account()['cycles'][1]['due_day'],'2026-10-26')
        response=self.client.put('/api/tuition/receipts/'+str(first.json['id']),json={'day':'2026-10-08','amount':200000,'memo':'수정'},headers=self.headers)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.account()['cycles'][0]['overpaid'],100000)
        response=self.client.delete('/api/tuition/receipts/'+str(second.json['id']),json={'reason':'중복 확인'},headers=self.headers)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(self.account()['cycles'][0]['paid'],200000)
        self.assertEqual(len(self.state()['tuition']['receipts']),2)

    def test_idempotent_retry_and_conflicting_key_rejected(self):
        key=str(uuid4());first=self.receipt(request_key=key);second=self.receipt(request_key=key)
        self.assertEqual(first.json['id'],second.json['id'])
        self.assertEqual(len(self.state()['tuition']['receipts']),1)
        self.assertEqual(self.receipt(request_key=key,amount=1234).status_code,400)
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit WHERE action='tuition receipt POST'").fetchone()[0],1)

    def test_manual_due_clear_and_start_date_reassigns_only_attendance(self):
        self.receipt()
        self.assertEqual(self.plan(due_day='2026-11-12').status_code,200)
        a=self.account();self.assertEqual(a['cycles'][1]['due_day'],'2026-11-12');self.assertTrue(a['cycles'][1]['manual_due'])
        self.assertEqual(a['cycles'][1]['due_end'],'2026-11-12')
        self.assertEqual(self.plan().status_code,200)
        self.assertEqual(self.account()['cycles'][1]['due_day'],'2026-10-26')
        before=self.state()['tuition']['receipts']
        self.assertEqual(self.plan(start_day='2026-10-10').status_code,200)
        self.assertEqual(self.account()['cycles'][0]['last_day'],'2026-10-31')
        self.assertEqual(self.account()['cycles'][1]['due_day'],'2026-11-02')
        self.assertEqual(before,self.state()['tuition']['receipts'])

    def test_saved_bundle_keeps_price_and_count_when_class_changes(self):
        self.receipt()
        with closing(sqlite3.connect(self.database)) as conn,conn:
            conn.execute('UPDATE classes SET fee=220000,fee_sessions=5 WHERE id=1')
        a=self.account()
        self.assertEqual((a['cycles'][0]['fee'],a['cycles'][0]['sessions']),(175000,4))
        self.assertEqual((a['cycles'][1]['fee'],a['cycles'][1]['sessions']),(220000,5))
        self.assertEqual(self.receipt(sequence=2,amount=220000).status_code,200)
        self.assertEqual(len(self.account()['cycles']),3)

    def test_late_attendance_entry_recalculates_future_due_without_rewriting_receipt(self):
        self.receipt();before=self.state()['tuition']['receipts']
        with closing(sqlite3.connect(self.database)) as conn,conn:
            conn.execute("INSERT INTO attendance(student_id,class_id,day,status) VALUES (1,1,'2026-10-12','출석')")
        self.assertEqual(self.account()['cycles'][0]['last_day'],'2026-10-21')
        self.assertEqual(self.account()['cycles'][1]['due_day'],'2026-10-22')
        self.assertEqual(before,self.state()['tuition']['receipts'])

    def test_missing_basis_invalid_dates_amounts_and_unassigned_pair_do_not_write(self):
        for change in ({'student_id':2,'class_id':3},{'student_id':2,'class_id':2},{'student_id':999},
                       {'day':'2026-11-11'},{'day':'2026-10-32'},{'amount':0},
                       {'amount':-1},{'amount':1.5},{'amount':True},{'sequence':9999},{'request_key':''}):
            self.assertIn(self.receipt(**change).status_code,(400,404))
        self.assertEqual(self.state()['tuition']['receipts'],[])
        with closing(sqlite3.connect(self.database)) as conn:
            for table in ('tuition_plans','tuition_cycles','audit'):
                self.assertEqual(conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],0)
        self.assertEqual(self.plan(start_day='2026-09-30').status_code,400)
        self.assertEqual(self.plan(start_day='2026-11-11').status_code,400)

    def test_auth_csrf_edit_identity_and_canceled_edits(self):
        self.assertEqual(self.app.test_client().post('/api/tuition/receipts',json={}).status_code,401)
        self.assertEqual(self.client.post('/api/tuition/receipts',json={}).status_code,403)
        ident=self.receipt().json['id'];url=f'/api/tuition/receipts/{ident}'
        self.assertEqual(self.client.put(url,json={'day':'2026-10-01','amount':100,'student_id':2},headers=self.headers).status_code,400)
        self.assertEqual(self.client.delete(url,json={'reason':''},headers=self.headers).status_code,400)
        self.assertEqual(self.client.delete(url,json={'reason':'검증 취소'},headers=self.headers).status_code,200)
        self.assertEqual(self.client.put(url,json={'day':'2026-10-01','amount':100},headers=self.headers).status_code,400)

    def test_state_is_read_only_and_restart_preserves_records(self):
        self.receipt();self.plan(due_day='2026-11-12')
        with closing(sqlite3.connect(self.database)) as conn:before=list(conn.iterdump())
        original=self.state()['tuition'];self.state()
        with closing(sqlite3.connect(self.database)) as conn:self.assertEqual(before,list(conn.iterdump()))
        restarted=authenticated(create_app(self.database)).get('/api/state').json['tuition']
        self.assertEqual(original,restarted)

    def test_scoped_pdf_includes_only_selected_students_records(self):
        self.receipt(day='2026-09-25',memo='학생 가 전용 메모');self.receipt(student_id=2,day='2026-08-01',memo='학생 나 비공개 메모')
        response=self.client.get('/api/tuition/pdf?student_id=1&class_id=1')
        try:
            self.assertEqual(response.status_code,200,response.json)
            self.assertEqual(response.headers['Cache-Control'],'no-store')
            pdf=PdfReader(io.BytesIO(response.data));text='\n'.join(p.extract_text() for p in pdf.pages)
            self.assertIn('학생 가 전용 메모',text);self.assertNotIn('학생 나 비공개 메모',text)
            self.assertIn('2026-10-26',text);self.assertIn('175,000원',text)
            self.assertIn('2026-10-30',text);self.assertIn('2026-09-25',text)
            self.assertNotIn('2026-08-01',text)
        finally:response.close()
        self.assertEqual(self.client.get('/api/tuition/pdf').status_code,400)
        self.assertEqual(self.app.test_client().get('/api/tuition/pdf?student_id=1').status_code,401)

    def test_v9_additive_migration_and_backup_preserve_existing_records(self):
        path=self.folder/'v9.sqlite3'
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript((ROOT/'tests/fixtures/schema_v9.sql').read_text(encoding='utf-8'))
        seed_tuition(path)
        with closing(sqlite3.connect(path)) as conn:
            tables=[r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            before={t:conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in tables}
            dump=list(conn.iterdump())
        create_app(path)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(before,{t:conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in tables})
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            for table in ('tuition_plans','tuition_cycles','tuition_receipts'):
                self.assertEqual(conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],0)
        backups=list((path.parent/'backups').glob('v9_pre-tuition-v10*'));self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as conn:self.assertEqual(dump,list(conn.iterdump()))
        create_app(path);self.assertEqual(len(list((path.parent/'backups').glob('v9_pre-tuition-v10*'))),1)

    def test_failed_migration_rolls_back_new_tables_and_version(self):
        path=self.folder/'invalid-v9.sqlite3'
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript((ROOT/'tests/fixtures/schema_v9.sql').read_text(encoding='utf-8'))
        seed_tuition(path)
        with closing(sqlite3.connect(path)) as conn:
            conn.execute('UPDATE attendance SET student_id=999 WHERE id=(SELECT MIN(id) FROM attendance)')
            conn.commit();before=list(conn.iterdump())
        with self.assertRaisesRegex(RuntimeError,'연결 자료'):
            create_app(path)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(list(conn.iterdump()),before)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],9)

    def test_weekend_completion_and_advance_payment_without_attendance(self):
        from tuition import next_weekday,payment_week_end
        for day in ('2026-10-23','2026-10-24','2026-10-25'):
            self.assertEqual(next_weekday(day),'2026-10-26')
            self.assertEqual(payment_week_end(next_weekday(day)),'2026-10-30')
        self.assertEqual((next_weekday('2026-10-28'),payment_week_end(next_weekday('2026-10-28'))),('2026-10-29','2026-10-30'))
        self.assertEqual((next_weekday('2026-12-31'),payment_week_end(next_weekday('2026-12-31'))),('2027-01-01','2027-01-01'))
        with closing(sqlite3.connect(self.database)) as conn,conn:
            conn.execute('DELETE FROM attendance WHERE student_id=2')
        self.assertEqual(self.receipt(student_id=2).status_code,200)
        account=self.account(2,1)
        self.assertEqual(account['cycles'][0]['paid'],175000)
        self.assertEqual(account['cycles'][0]['attended'],0)
        self.assertEqual(account['cycles'][1]['due_day'],'')

    def legacy_receipts(self,path):
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript((ROOT/'tests/fixtures/schema_v10.sql').read_text(encoding='utf-8'))
        seed_tuition(path)
        with closing(sqlite3.connect(path)) as conn,conn:
            conn.execute("INSERT INTO tuition_plans VALUES (4,1,1,'2026-10-01')")
            conn.execute("INSERT INTO tuition_cycles VALUES (7,4,1,175000,4,'2026-10-28')")
            conn.execute("INSERT INTO tuition_receipts VALUES (9,7,'2026-10-07',100000,'분납','','kept-key','2026-10-08 10:00:00')")
            conn.execute("INSERT INTO tuition_receipts VALUES (10,7,'2026-10-09',75000,'취소분','중복','void-key','2026-10-09 10:00:00')")

    def test_v10_receipt_date_migration_preserves_all_rows_constraints_and_backup(self):
        path=self.folder/'v10.sqlite3';self.legacy_receipts(path)
        with closing(sqlite3.connect(path)) as conn:
            tables=[r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            before={t:conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in tables}
            dump=list(conn.iterdump())
        create_app(path)
        with closing(sqlite3.connect(path)) as conn,conn:
            self.assertEqual(before,{t:conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in tables})
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            conn.execute("UPDATE tuition_receipts SET day='2026-09-25' WHERE id=9")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('UPDATE tuition_receipts SET amount=0 WHERE id=9')
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE tuition_receipts SET request_key='void-key' WHERE id=9")
            self.assertIsNotNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='tuition_receipt_cycle'").fetchone())
        backups=list((path.parent/'backups').glob('v10_pre-receipt-date-v11*'));self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as conn:self.assertEqual(dump,list(conn.iterdump()))
        create_app(path);self.assertEqual(len(list((path.parent/'backups').glob('v10_pre-receipt-date-v11*'))),1)

    def test_failed_v10_migration_rolls_back_existing_receipts_and_version(self):
        path=self.folder/'invalid-v10.sqlite3';self.legacy_receipts(path)
        with closing(sqlite3.connect(path)) as conn,conn:
            conn.execute('UPDATE attendance SET student_id=999 WHERE id=(SELECT MIN(id) FROM attendance)')
            before=list(conn.iterdump())
        with self.assertRaisesRegex(RuntimeError,'연결 자료'):
            create_app(path)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(list(conn.iterdump()),before)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],10)


if __name__=='__main__':unittest.main()
