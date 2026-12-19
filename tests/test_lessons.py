import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from app import create_app
from auth_helpers import authenticated, provision


class LessonTest(unittest.TestCase):
    def setUp(self):
        (ROOT/'cache').mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'cache')
        self.folder=Path(self.temp.name)
        self.database=self.folder/'lessons.sqlite3'
        self.app=create_app(self.database)
        provision(self.app)
        self.client=authenticated(self.app)
        self.headers={'X-CSRF-Token':self.state()['csrf']}
        self.sids=[self.save('students',dict(name=f'검증 학생 {i}',joined='2026-10-01',status='재원')).json['id'] for i in range(3)]
        self.cid=self.save('classes',dict(name='과학 검증반',fee=0,teacher='검증 강사')).json['id']
        self.other=self.save('classes',dict(name='다른 검증반',fee=0)).json['id']
        self.save('enrollments',dict(student_id=self.sids[0],class_id=self.cid,start='2027-01-01'))
        self.save('enrollments',dict(student_id=self.sids[1],class_id=self.cid,start='2025-01-01',end='2025-01-30'))
        self.save('enrollments',dict(student_id=self.sids[2],class_id=self.other,start='2026-01-01'))
        self.record=dict(class_id=self.cid,day='2026-10-29',title='힘과 운동',teacher='검증 강사',content='개념 설명\n실험 관찰과 문제 풀이')

    def tearDown(self):
        self.temp.cleanup()

    def state(self):
        return self.client.get('/api/state').json

    def save(self,entity,data,ident=None,method=None):
        return self.client.open('/api/'+entity+(f'/{ident}' if ident else ''),method=method or ('PUT' if ident else 'POST'),json=data,headers=self.headers)

    def test_class_roster_default_ignores_dates_and_preserves_links_after_new_enrollment(self):
        response=self.save('lessons',self.record)
        self.assertEqual(response.status_code,200,response.json)
        ident=response.json['id']
        first=self.state()['lessons'][0]
        self.assertEqual(first['student_ids'],self.sids[:2])
        self.assertEqual(first['content'],self.record['content'])
        self.save('enrollments',dict(student_id=self.sids[2],class_id=self.cid,start='2026-10-30'))
        self.assertEqual(self.state()['lessons'][0]['student_ids'],self.sids[:2])
        self.save('lessons',dict(self.record,title='설명 보완'),ident)
        self.assertEqual(self.state()['lessons'][0]['student_ids'],self.sids[:2])
        self.save('lessons',dict(self.record,title='같은 날 두 번째 수업'))
        self.assertEqual(self.state()['lessons'][1]['student_ids'],self.sids)
        self.assertEqual(self.state()['attendance'],[])

    def test_edit_subset_and_delete_only_removes_lesson_links(self):
        ident=self.save('lessons',dict(self.record,student_ids=[self.sids[1]])).json['id']
        other_id=self.save('lessons',dict(self.record,class_id=self.other)).json['id']
        edited=self.save('lessons',dict(self.record,day='2026-09-10',title='지난 수업',content='수정한 내용',student_ids=self.sids[:2]),ident)
        self.assertEqual(edited.status_code,200,edited.json)
        lesson=next(x for x in self.state()['lessons'] if x['id']==ident)
        self.assertEqual((lesson['day'],lesson['student_ids']),('2026-09-10',self.sids[:2]))
        self.assertEqual(self.save('lessons',{},ident,'DELETE').status_code,200)
        self.assertEqual([x['id'] for x in self.state()['lessons']],[other_id])
        with closing(sqlite3.connect(self.database)) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM lesson_students WHERE lesson_id=?',(ident,)).fetchone()[0],0)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM students').fetchone()[0],3)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_invalid_input_is_atomic_and_cannot_move_between_classes(self):
        ident=self.save('lessons',self.record).json['id']
        before=self.state()['lessons']
        invalid=[dict(student_ids=[self.sids[2]]),dict(student_ids=[self.sids[0]]*2),dict(student_ids='all'),
                 dict(student_ids=[True]),dict(day='2026-02-30'),dict(title='  '),dict(content=''),
                 dict(content='x'*20001),dict(class_id=self.other)]
        for fields in invalid:
            response=self.save('lessons',dict(self.record,**fields),ident)
            self.assertEqual(response.status_code,400,(fields,response.json))
            self.assertEqual(self.state()['lessons'],before)
        response=self.save('lessons',dict(self.record,class_id=9999))
        self.assertEqual(response.status_code,404)
        self.assertEqual(self.save('lessons',dict(self.record,student_ids=[]),ident).status_code,200)
        self.assertEqual(self.state()['lessons'][0]['student_ids'],[])

    def test_class_without_members_is_archived_when_it_has_lesson_history(self):
        cid=self.save('classes',dict(name='학생 없는 검증반',fee=0)).json['id']
        ident=self.save('lessons',dict(self.record,class_id=cid)).json['id']
        self.assertEqual(self.state()['lessons'][0]['student_ids'],[])
        self.assertEqual(self.save('classes',{},cid,'DELETE').status_code,200)
        self.assertEqual(next(x for x in self.state()['classes'] if x['id']==cid)['active'],0)
        self.assertEqual(self.save('lessons',dict(self.record,class_id=cid,title='종료 후 수정'),ident).status_code,200)

    def test_auth_csrf_backup_and_restart(self):
        visitor=self.app.test_client()
        self.assertEqual(visitor.post('/api/lessons',json=self.record).status_code,401)
        self.assertEqual(self.client.post('/api/lessons',json=self.record).status_code,403)
        ident=self.save('lessons',self.record).json['id']
        self.assertEqual(visitor.put(f'/api/lessons/{ident}',json=self.record).status_code,401)
        self.assertEqual(self.client.delete(f'/api/lessons/{ident}',json={}).status_code,403)
        backup=self.client.post('/api/backup',json={},headers=self.headers).json['path']
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute('SELECT content FROM lessons WHERE id=?',(ident,)).fetchone()[0],self.record['content'])
            self.assertEqual(conn.execute('SELECT student_id FROM lesson_students ORDER BY student_id').fetchall(),[(s,) for s in self.sids[:2]])
        restarted=create_app(self.database)
        self.assertEqual(authenticated(restarted).get('/api/state').json['lessons'],self.state()['lessons'])

    def test_v6_additive_upgrade_preserves_existing_data(self):
        with closing(sqlite3.connect(self.database)) as conn:
            before={t:conn.execute(f'SELECT * FROM {t}').fetchall() for t in ('students','classes','enrollments','audit')}
            conn.executescript('DROP TABLE lesson_students; DROP TABLE lessons; PRAGMA user_version=6;')
        create_app(self.database)
        with closing(sqlite3.connect(self.database)) as conn:
            after={t:conn.execute(f'SELECT * FROM {t}').fetchall() for t in before}
            self.assertEqual(before,after)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM lessons').fetchone()[0],0)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')


if __name__=='__main__':
    unittest.main()
