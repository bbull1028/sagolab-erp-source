import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from app import create_app,today
from auth_helpers import authenticated,provision


class JournalTest(unittest.TestCase):
    def setUp(self):
        (ROOT/'cache').mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'cache')
        self.folder=Path(self.temp.name)
        self.database=self.folder/'journal.sqlite3'
        self.app=create_app(self.database,output_dir=self.folder/'pdf')
        provision(self.app)
        self.client=authenticated(self.app)
        self.headers={'X-CSRF-Token':self.state()['csrf']}
        self.sid=self.save('students',dict(name='일지 검증학생',joined=today(),status='재원')).json['id']
        self.other=self.save('students',dict(name='다른 학생',joined=today(),status='재원')).json['id']

    def tearDown(self):
        self.temp.cleanup()

    def state(self):
        return self.client.get('/api/state').json

    def save(self,entity,data,ident=None,method=None):
        return self.client.open('/api/'+entity+(f'/{ident}' if ident else ''),method=method or ('PUT' if ident else 'POST'),json=data,headers=self.headers)

    def test_content_only_multiple_posts_edit_delete_and_restart(self):
        content='오늘은 운동량 문제를 풀었다.\n숙제는 절반 해 왔다. <script>alert(1)</script>'
        first=self.save('consultations',dict(student_id=self.sid,content=content))
        self.assertEqual(first.status_code,200,first.json)
        second=self.save('consultations',dict(student_id=self.sid,content='수업 후 스스로 오답을 고쳤다.'))
        self.assertNotEqual(first.json['id'],second.json['id'])
        records=self.state()['consultations']
        self.assertEqual(len(records),2)
        self.assertEqual((records[0]['day'],records[0]['kind'],records[0]['title']),(today(),'학생 일지',''))
        self.assertEqual(records[0]['content'],content)
        self.save('consultations',dict(student_id=self.sid,content='고친 기록'),first.json['id'])
        self.assertEqual(authenticated(create_app(self.database)).get('/api/state').json['consultations'][0]['content'],'고친 기록')
        self.assertEqual(self.save('consultations',{},second.json['id'],'DELETE').status_code,200)
        self.assertEqual(len(self.state()['consultations']),1)

    def test_invalid_empty_long_foreign_student_and_auth_are_rejected(self):
        ident=self.save('consultations',dict(student_id=self.sid,content='원래 기록')).json['id']
        before=self.state()['consultations']
        for data in (dict(student_id=self.sid,content=' '),dict(student_id=self.sid,content='x'*20001),
                     dict(student_id=self.sid,content=None),dict(student_id=self.other,content='이동')):
            self.assertEqual(self.save('consultations',data,ident).status_code,400)
            self.assertEqual(self.state()['consultations'],before)
        self.assertEqual(self.save('consultations',dict(student_id=9999,content='없는 학생')).status_code,404)
        self.assertEqual(self.app.test_client().post('/api/consultations',json={}).status_code,401)
        self.assertEqual(self.client.post('/api/consultations',json={}).status_code,403)

    def test_journal_date_is_creation_day_and_stays_when_edited(self):
        with patch('app.today',return_value='2026-11-04'):
            created=self.save('consultations',dict(student_id=self.sid,content='오늘 기록',day='2000-01-01'))
        self.assertEqual(created.status_code,200,created.json)
        with patch('app.today',return_value='2026-11-05'):
            edited=self.save('consultations',dict(student_id=self.sid,content='내용 보완',day='2099-01-01'),created.json['id'])
            another=self.save('consultations',dict(student_id=self.sid,content='다음 날 기록',day='2026-02-30'))
        self.assertEqual(edited.status_code,200,edited.json)
        self.assertEqual(another.status_code,200,another.json)
        records={c['id']:c for c in self.state()['consultations']}
        self.assertEqual(records[created.json['id']]['day'],'2026-11-04')
        self.assertEqual(records[another.json['id']]['day'],'2026-11-05')

    def test_legacy_content_edit_preserves_hidden_fields_and_backup(self):
        legacy=dict(student_id=self.sid,day='2026-10-01',kind='학부모 상담',counselor='기존 강사',title='기존 제목',content='기존 내용',followup='다음 확인',next_date='2026-11-05',done=1)
        ident=self.save('consultations',legacy).json['id']
        result=self.save('consultations',dict(student_id=self.sid,content='본문만 수정'),ident)
        self.assertEqual(result.status_code,200,result.json)
        actual=self.state()['consultations'][0]
        for key,value in legacy.items():
            self.assertEqual(actual[key],'본문만 수정' if key=='content' else value)
        self.save('consultations',dict(student_id=self.sid,content='새 일지'))
        backup=self.client.post('/api/backup',json={},headers=self.headers).json['path']
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM consultations').fetchone()[0],2)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')

    def legacy_database(self):
        path=self.folder/'v7.sqlite3'
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript((ROOT/'tests/fixtures/schema_v7.sql').read_text(encoding='utf-8'))
            conn.executescript("""
                INSERT INTO students(id,name,joined) VALUES(7,'이전 학생','2026-10-01');
                INSERT INTO consultations(id,student_id,day,kind,counselor,title,content,followup,next_date,done)
                  VALUES(9,7,'2026-10-01','학부모 상담','강사','제목','본문','후속 조치','2026-11-01',1);
                CREATE INDEX journal_legacy_idx ON consultations(student_id,day);
                CREATE TRIGGER journal_legacy_trigger AFTER UPDATE ON consultations BEGIN
                  INSERT INTO audit(action,details) VALUES('legacy trigger','preserved'); END;
            """)
        return path

    def snapshot(self,path):
        with closing(sqlite3.connect(path)) as conn:
            return {t:conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in ('students','consultations','audit')}

    def test_v7_migration_preserves_rows_indexes_triggers_backup_and_is_repeatable(self):
        path=self.legacy_database();before=self.snapshot(path)
        create_app(path)
        self.assertEqual(self.snapshot(path),before)
        backups=list((path.parent/'backups').glob('v7_pre-journal-v8*'))
        self.assertEqual(len(backups),1)
        self.assertEqual(self.snapshot(backups[0]),before)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertIsNotNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='journal_legacy_idx'").fetchone())
            conn.execute("UPDATE consultations SET content='수정' WHERE id=9")
            self.assertEqual(conn.execute('SELECT action FROM audit').fetchone()[0],'legacy trigger')
            conn.commit()
        create_app(path)
        self.assertEqual(len(list((path.parent/'backups').glob('v7_pre-journal-v8*'))),1)

    def test_invalid_legacy_reference_rolls_back_without_losing_records(self):
        path=self.legacy_database()
        with closing(sqlite3.connect(path)) as conn:
            conn.execute('UPDATE consultations SET student_id=999 WHERE id=9');conn.commit()
        before=self.snapshot(path)
        with self.assertRaisesRegex(RuntimeError,'연결 자료'):
            create_app(path)
        self.assertEqual(self.snapshot(path),before)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],7)


if __name__=='__main__':
    unittest.main()
