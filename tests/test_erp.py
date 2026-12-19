import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from app import create_app, today
from auth_helpers import authenticated, provision


class ERPTest(unittest.TestCase):
    def setUp(self):
        cache=Path(__file__).resolve().parents[1]/'cache'
        cache.mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=cache)
        self.root=Path(self.temp.name)
        self.app=create_app(self.root/'test.sqlite3',output_dir=self.root/'pdf')
        self.app.config['TESTING']=True
        provision(self.app)
        self.client=authenticated(self.app)
        self.token=self.client.get('/api/state').json['csrf']
        self.headers={'X-CSRF-Token':self.token}
        self.sid=self.save('students',dict(name='검증학생',school='검증중학교',grade='중2',joined='2026-01-01',status='재원')).json['id']
        self.cid=self.save('classes',dict(name='검증 클래스',fee=300000)).json['id']
        self.save('enrollments',dict(student_id=self.sid,class_id=self.cid,start='2026-01-01'))
        self.mon=today()[:7]

    def tearDown(self):self.temp.cleanup()

    def save(self,entity,data,ident=None,method=None):
        return self.client.open('/api/'+entity+(f'/{ident}' if ident else ''),method=method or ('PUT' if ident else 'POST'),json=data,headers=self.headers)

    def state(self):return self.client.get('/api/state').json

    def invoice(self,amount=300000,sid=None,cid='default'):
        r=self.save('invoices',dict(student_id=sid or self.sid,class_id=self.cid if cid=='default' else cid,month=self.mon,title='검증 수강료',amount=amount,due=today()))
        self.assertEqual(r.status_code,200,r.json);return r.json['id']

    def payment(self,iid,amount,ident=None,**kwargs):
        return self.save('payments',dict(invoice_id=iid,amount=amount,day=today(),method='계좌이체',**kwargs),ident)

    def test_empty_internal_workspace_stays_empty_on_restart(self):
        with patch('app.ROOT', self.root/'internal'):
            for _ in range(2):
                app=create_app()
                provision(app)
                state=authenticated(app).get('/api/state').json
                self.assertEqual(Path(state['database']), self.root/'internal/data/academy.sqlite3')
                self.assertNotIn('demo',state)
                for table in ('students','classes','enrollments','attendance','invoices','payments','consultations'):
                    self.assertEqual(state[table],[])

    def test_profile_persistence_and_search_fields(self):
        s=self.state()['students'][0]
        s.update(guardian='검증 보호자',guardian_phone='000-0000-0000',memo='<script>alert(1)</script>')
        self.assertEqual(self.save('students',s,self.sid).status_code,200)
        fresh=authenticated(create_app(self.root/'test.sqlite3',output_dir=self.root/'pdf')).get('/api/state').json
        self.assertEqual(fresh['students'][0]['guardian_phone'],'000-0000-0000')
        self.assertEqual(fresh['students'][0]['memo'],'<script>alert(1)</script>')

    def test_csrf_remote_and_foreign_host(self):
        self.assertEqual(self.client.post('/api/students',json={}).status_code,403)
        self.assertEqual(self.client.get('/api/state',environ_overrides={'REMOTE_ADDR':'192.0.2.1'}).status_code,403)
        self.assertEqual(self.client.get('/api/state',headers={'Host':'evil.example'}).status_code,400)

    def test_student_and_date_validation(self):
        for payload in [dict(name='',status='재원',joined=today()),dict(name='학생',status='재원',joined='2026-02-30'),dict(name='학생',status='없음',joined=today())]:
            self.assertEqual(self.save('students',payload).status_code,400)
        self.assertEqual(len(self.state()['students']),1)

    def test_enrollment_overlap_and_end(self):
        self.assertEqual(self.save('enrollments',dict(student_id=self.sid,class_id=self.cid,start='2026-02-01')).status_code,400)
        self.assertEqual(self.save('enrollments',dict(student_id=self.sid,class_id=self.cid,start='2026-01-01',end='2026-03-01'),1).status_code,200)
        self.assertEqual(self.save('enrollments',dict(student_id=self.sid,class_id=self.cid,start='2026-03-02')).status_code,200)

    def test_class_delete_preserves_history(self):
        self.assertEqual(self.save('classes',{},self.cid,'DELETE').status_code,200)
        self.assertEqual(self.state()['classes'][0]['active'],0)
        self.assertEqual(len(self.state()['enrollments']),1)
        cid=self.save('classes',dict(name='미사용',fee=0)).json['id']
        self.assertEqual(self.save('classes',{},cid,'DELETE').status_code,200)
        self.assertEqual(len(self.state()['classes']),1)

    def test_attendance_update_null_uniqueness_and_rollback(self):
        a=dict(student_id=self.sid,class_id=None,day=today(),status='출석',memo='개별 수업')
        self.assertEqual(self.save('attendance',{'entries':[a]}).status_code,200)
        a['status']='지각'
        self.assertEqual(self.save('attendance',{'entries':[a]}).status_code,200)
        self.assertEqual(len(self.state()['attendance']),1)
        self.assertEqual(self.state()['attendance'][0]['status'],'지각')
        a['status']='출석'
        invalid={**a,'student_id':999}
        self.assertEqual(self.save('attendance',{'entries':[a,invalid]}).status_code,404)
        self.assertEqual(self.state()['attendance'][0]['status'],'지각')
        a['status']=''
        self.assertEqual(self.save('attendance',{'entries':[a]}).status_code,200)
        self.assertEqual(len(self.state()['attendance']),0)

    def test_attendance_requires_class_assignment_but_not_enrollment_date(self):
        r=self.save('attendance',{'entries':[dict(student_id=self.sid,class_id=self.cid,day='2025-12-31',status='출석')]})
        self.assertEqual(r.status_code,200)
        other=self.save('classes',dict(name='미배정 클래스',fee=0)).json['id']
        r=self.save('attendance',{'entries':[dict(student_id=self.sid,class_id=other,day=today(),status='출석')]})
        self.assertEqual(r.status_code,400)

    def test_monthly_attendance_partial_save_preserves_other_dates_and_scopes(self):
        entries=[dict(student_id=self.sid,class_id=self.cid,day=f'2026-10-{day:02}',status=status,memo='날짜별 메모')
                 for day,status in ((1,'출석'),(15,'지각'),(31,'결석'))]
        individual=dict(student_id=self.sid,class_id=None,day='2026-10-15',status='보강',memo='개별 보강')
        prior={**entries[0],'day':'2026-09-30'}
        self.assertEqual(self.save('attendance',{'entries':entries+[individual,prior]}).status_code,200)
        changes=[{**entries[1],'status':'보강','memo':'수업 보강'},{**entries[2],'status':''}]
        self.assertEqual(self.save('attendance',{'entries':changes}).status_code,200)
        records={(a['class_id'],a['day']):a for a in self.state()['attendance']}
        self.assertEqual(len(records),4)
        self.assertEqual(records[(self.cid,'2026-10-01')]['status'],'출석')
        self.assertEqual(records[(self.cid,'2026-10-15')]['memo'],'수업 보강')
        self.assertEqual(records[(None,'2026-10-15')]['memo'],'개별 보강')
        self.assertIn((self.cid,'2026-09-30'),records)

    def test_monthly_attendance_ignores_end_date_and_rolls_back_invalid_batch(self):
        self.save('enrollments',dict(student_id=self.sid,class_id=self.cid,start='2026-01-01',end='2026-10-15'),1)
        allowed=dict(student_id=self.sid,class_id=self.cid,day='2026-10-15',status='지각',memo='기존 메모')
        self.assertEqual(self.save('attendance',{'entries':[allowed]}).status_code,200)
        self.assertEqual(self.save('attendance',{'entries':[{**allowed,'day':'2026-10-16','status':'보강'}]}).status_code,200)
        self.assertEqual(self.save('attendance',{'entries':[{**allowed,'status':'출석'},{**allowed,'day':'2026-10-32'}]}).status_code,400)
        records=self.state()['attendance']
        self.assertEqual(len(records),2)
        self.assertEqual(records[0]['status'],'지각')
        self.assertEqual(records[0]['memo'],'기존 메모')

    def test_bulk_billing_idempotent(self):
        payload=dict(class_id=self.cid,month=self.mon,due=today())
        self.assertEqual(self.save('billing',payload).status_code,200)
        self.assertEqual(self.save('billing',payload).status_code,200)
        self.assertEqual(len(self.state()['invoices']),1)
        self.assertEqual(self.state()['invoices'][0]['amount'],300000)

    def test_split_payment_overpayment_void_and_edit(self):
        iid=self.invoice()
        pid=self.payment(iid,100000).json['id']
        self.assertEqual(self.payment(iid,250000).status_code,400)
        self.assertEqual(self.payment(iid,150000,pid).status_code,200)
        self.assertEqual(self.payment(iid,150000).status_code,200)
        self.assertEqual(self.payment(iid,1).status_code,400)
        self.assertEqual(self.save('payments',{'reason':'검증 취소'},pid,'DELETE').status_code,200)
        self.assertEqual(self.payment(iid,150000).status_code,200)
        self.assertEqual(self.payment(iid,1000,pid).status_code,400)
        self.assertEqual(sum(p['amount'] for p in self.state()['payments'] if not p['void_reason']),300000)

    def test_negative_fraction_future_and_invoice_delete(self):
        iid=self.invoice()
        for amount in [-1,1.5,True,0,'nan']:
            self.assertEqual(self.payment(iid,amount).status_code,400)
        r=self.save('payments',dict(invoice_id=iid,amount=100,day='2099-01-01',method='현금'))
        self.assertEqual(r.status_code,400)
        self.payment(iid,100000)
        self.assertEqual(self.save('invoices',{},iid,'DELETE').status_code,400)
        inv=self.state()['invoices'][0];inv['amount']=99999
        self.assertEqual(self.save('invoices',inv,iid).status_code,400)

    def test_concurrent_payments_cannot_overpay(self):
        iid=self.invoice(100)
        def run(_):
            cl=authenticated(self.app); token=cl.get('/api/state').json['csrf']
            return cl.post('/api/payments',json=dict(invoice_id=iid,amount=100,day=today(),method='현금'),headers={'X-CSRF-Token':token}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool: result=list(pool.map(run,range(2)))
        self.assertEqual(sorted(result),[200,400])

    def test_consultation_student_isolation_and_update(self):
        d=dict(student_id=self.sid,day=today(),kind='학생 상담',title='개인 상담',content='학생 이야기\n후속 질문',next_date=today(),done=0)
        cid=self.save('consultations',d).json['id']
        d.update(content='수정한 내용',done=1)
        self.assertEqual(self.save('consultations',d,cid).status_code,200)
        sid2=self.save('students',dict(name='다른 학생',status='재원',joined=today())).json['id']
        d['student_id']=sid2
        self.assertEqual(self.save('consultations',d,cid).status_code,400)
        self.assertEqual(self.state()['consultations'][0]['student_id'],self.sid)

    def test_backup_integrity_and_data(self):
        r=self.client.post('/api/backup',json={},headers=self.headers)
        self.assertEqual(r.status_code,200)
        with closing(sqlite3.connect(r.json['path'])) as c:
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(c.execute('SELECT name FROM students').fetchone()[0],'검증학생')

    def test_pdf_all_types_and_long_consultation(self):
        import pymupdf as fitz
        iid=self.invoice();self.payment(iid,50000)
        self.save('consultations',dict(student_id=self.sid,day=today(),kind='학생 상담',title='긴 상담 검증',content=('긴 상담 내용 및 <태그> & 기호 검증.\n'*100),followup='후속 계획',done=0))
        self.save('attendance',{'entries':[dict(student_id=self.sid,class_id=self.cid,day=today(),status='출석')]})
        for kind,query in [('attendance',f'class_id={self.cid}'),('attendance',f'student_id={self.sid}'),('attendance',f'class_id={self.cid}&blank=1'),('student',f'student_id={self.sid}'),('consultations',f'student_id={self.sid}'),('tuition',''),('roster','')]:
            r=self.client.get(f'/api/pdf/{kind}?month={self.mon}&{query}')
            self.assertEqual(r.status_code,200,(kind,r.json))
            self.assertTrue(r.data.startswith(b'%PDF'))
            with fitz.open(stream=r.data,filetype='pdf') as doc:
                text=''.join(p.get_text() for p in doc)
                self.assertIn('검증학생',text)
                self.assertNotIn('\ufffd',text)
                if kind=='consultations':self.assertGreater(doc.page_count,1)
                for i,p in enumerate(doc,1):self.assertIn(f'{i} / {doc.page_count}',p.get_text())
            r.close()


if __name__=='__main__':unittest.main(verbosity=2)
