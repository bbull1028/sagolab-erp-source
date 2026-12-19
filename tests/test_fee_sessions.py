import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from app import create_app,today
from auth_helpers import authenticated,provision


class FeeSessionsTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'cache')
        self.folder=Path(self.temp.name)
        self.database=self.folder/'test.sqlite3'
        self.app=create_app(self.database)
        provision(self.app)
        self.client=authenticated(self.app)
        self.headers={'X-CSRF-Token':self.state()['csrf']}

    def tearDown(self):
        self.temp.cleanup()

    def state(self):
        return self.client.get('/api/state').json

    def save_class(self,data,ident=None):
        return self.client.open('/api/classes'+(f'/{ident}' if ident else ''),
                                method='PUT' if ident else 'POST',json=data,headers=self.headers)

    def test_create_edit_clear_restart_and_old_client_preserves_value(self):
        payload={'name':'원비 검증반','fee':175000,'fee_sessions':'4'}
        response=self.save_class(payload)
        self.assertEqual(response.status_code,200,response.json)
        cid=response.json['id']
        fresh=authenticated(create_app(self.database)).get('/api/state').json
        self.assertEqual((fresh['classes'][0]['fee'],fresh['classes'][0]['fee_sessions']),(175000,4))
        for count in (1,999,8):
            self.assertEqual(self.save_class({**payload,'fee_sessions':count},cid).status_code,200)
            self.assertEqual(self.state()['classes'][0]['fee_sessions'],count)
        # A page loaded before deployment must not erase a saved basis count.
        self.assertEqual(self.save_class({'name':'원비 검증반','fee':175000},cid).status_code,200)
        self.assertEqual(self.state()['classes'][0]['fee_sessions'],8)
        for value in ('',None):
            self.assertEqual(self.save_class({**payload,'fee_sessions':value},cid).status_code,200)
            self.assertIsNone(self.state()['classes'][0]['fee_sessions'])

    def test_optional_and_invalid_counts_are_rejected_without_changes(self):
        payload={'name':'미입력 검증반','fee':0}
        cid=self.save_class(payload).json['id']
        self.assertIsNone(self.state()['classes'][0]['fee_sessions'])
        before=self.state()['classes']
        for value in (0,-1,1000,4.5,True,False,'4회','1e2',[],{},' '):
            response=self.save_class({**payload,'fee_sessions':value},cid)
            self.assertEqual(response.status_code,400,response.json)
            self.assertEqual(before,self.state()['classes'])
        with closing(sqlite3.connect(self.database)) as conn:
            for value in (0,-1,1000,4.5,'four'):
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute('UPDATE classes SET fee_sessions=? WHERE id=?',(value,cid))

    def test_auth_and_csrf_remain_required(self):
        payload={'name':'원비 검증반','fee':175000,'fee_sessions':4}
        self.assertEqual(self.app.test_client().post('/api/classes',json=payload).status_code,401)
        self.assertEqual(self.client.post('/api/classes',json=payload).status_code,403)
        self.assertEqual(self.state()['classes'],[])

    def test_basis_does_not_multiply_or_prorate_monthly_bill(self):
        cid=self.save_class({'name':'4회 검증반','fee':175000,'fee_sessions':4}).json['id']
        def save(entity,data):
            result=self.client.post('/api/'+entity,json=data,headers=self.headers)
            self.assertEqual(result.status_code,200,result.json)
            return result.json.get('id')
        sid=save('students',{'name':'검증학생','joined':'2020-01-01','status':'재원'})
        save('enrollments',{'student_id':sid,'class_id':cid,'start':'2020-01-01'})
        save('billing',{'class_id':cid,'month':today()[:7],'due':today()})
        self.assertEqual(self.state()['invoices'][0]['amount'],175000)
        self.save_class({'name':'4회 검증반','fee':175000,'fee_sessions':8},cid)
        self.assertEqual(self.state()['invoices'][0]['amount'],175000)

    def legacy_database(self):
        path=self.folder/'legacy.sqlite3'
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript((ROOT/'tests/fixtures/schema_v8.sql').read_text(encoding='utf-8'))
            conn.executescript("""
                INSERT INTO students(id,name,joined) VALUES(7,'기존 학생','2026-01-01');
                INSERT INTO classes(id,name,fee,memo) VALUES(3,'기존 클래스',175000,'보존 메모');
                INSERT INTO enrollments(student_id,class_id,start) VALUES(7,3,'2026-01-01');
                INSERT INTO attendance(student_id,class_id,day,status) VALUES(7,3,'2026-11-01','출석');
                INSERT INTO invoices(id,student_id,class_id,month,title,amount,due)
                  VALUES(5,7,3,'2026-11','수강료',175000,'2026-11-10');
                INSERT INTO payments(invoice_id,day,amount,method) VALUES(5,'2026-11-01',100000,'계좌이체');
                CREATE INDEX class_fee_legacy ON classes(fee);
                CREATE TRIGGER class_update_legacy AFTER UPDATE ON classes BEGIN
                  INSERT INTO audit(action,details) VALUES('class update','preserved'); END;
            """)
        return path

    def test_v8_upgrade_preserves_all_existing_columns_and_backup(self):
        path=self.legacy_database()
        with closing(sqlite3.connect(path)) as conn:
            tables=[r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            columns={t:','.join(r[1] for r in conn.execute(f'PRAGMA table_info({t})')) for t in tables}
            before={t:conn.execute(f'SELECT {columns[t]} FROM {t} ORDER BY 1').fetchall() for t in tables}
            dump=list(conn.iterdump())
        create_app(path)
        with closing(sqlite3.connect(path)) as conn:
            after={t:conn.execute(f'SELECT {columns[t]} FROM {t} ORDER BY 1').fetchall() for t in tables}
            self.assertEqual(before,after)
            self.assertEqual(conn.execute('SELECT fee_sessions FROM classes').fetchall(),[(None,)])
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertIsNotNone(conn.execute("SELECT name FROM sqlite_master WHERE name='class_fee_legacy'").fetchone())
            conn.execute('UPDATE classes SET fee_sessions=4 WHERE id=3')
            self.assertEqual(conn.execute('SELECT action FROM audit').fetchone()[0],'class update')
            conn.commit()
        backups=list((path.parent/'backups').glob('legacy_pre-fee-sessions-v9*'))
        self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as conn:
            self.assertEqual(list(conn.iterdump()),dump)
        create_app(path)
        self.assertEqual(len(list((path.parent/'backups').glob('legacy_pre-fee-sessions-v9*'))),1)

    def test_invalid_links_roll_back_column_and_schema_version(self):
        path=self.legacy_database()
        with closing(sqlite3.connect(path)) as conn:
            conn.execute('UPDATE attendance SET student_id=999')
            conn.commit()
            before=list(conn.iterdump())
        with self.assertRaisesRegex(RuntimeError,'연결 자료'):
            create_app(path)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(list(conn.iterdump()),before)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],8)


if __name__=='__main__':
    unittest.main()
