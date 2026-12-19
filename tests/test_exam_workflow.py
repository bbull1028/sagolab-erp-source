import io
import math
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'tests')]
from app import create_app
from auth_helpers import provision,authenticated
from grades import exam_analysis
from test_grades import pdf


class ExamWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'cache');self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'test.sqlite3';self.app=create_app(self.path)
        provision(self.app);self.client=authenticated(self.app)
        self.headers={'X-CSRF-Token':self.client.get('/api/state').json['csrf']}
        with closing(sqlite3.connect(self.path)) as conn,conn:
            conn.executemany('INSERT INTO students(id,name,joined) VALUES (?,?,?)',[(i,f'검증학생 {i}','2026-01-01') for i in range(1,6)])
            conn.executemany('INSERT INTO classes(id,name) VALUES (?,?)',[(1,'과학 A'),(2,'과학 B')])
            conn.executemany('INSERT INTO enrollments(student_id,class_id,start,end) VALUES (?,1,?,?)',[(i,'2026-01-01','2026-02-01') for i in range(1,5)])
            conn.execute("INSERT INTO enrollments(student_id,class_id,start) VALUES (5,2,'2026-01-01')")

    def state(self):return self.client.get('/api/state').json

    def exam(self,**changes):
        data=dict(title='주간 TEST',round='',kind='주간 TEST',subject='물리',total='100',day='2026-11-10',purpose='운동 단원 이해 확인',class_id='1')
        data.update(changes)
        return self.client.post('/api/exams',data=data,headers=self.headers)

    def members(self,eid,ids):
        return self.client.put(f'/api/exams/{eid}/participants',json={'student_ids':ids},headers=self.headers)

    def scores(self,eid,entries):
        return self.client.put(f'/api/exams/{eid}/scores',json={'entries':entries},headers=self.headers)

    def test_exam_metadata_common_pdfs_identity_and_auth(self):
        blank,answer=pdf('exam'),pdf('answers')
        result=self.exam(blank_pdf=(io.BytesIO(blank),'시험.pdf'),answer_pdf=(io.BytesIO(answer),'정답.pdf'))
        self.assertEqual(result.status_code,200,result.json);eid=result.json['id']
        ex=self.state()['exams'][0]
        self.assertEqual((ex['day'],ex['class_id'],ex['purpose']),('2026-11-10',1,'운동 단원 이해 확인'))
        self.assertEqual((ex['paper_name'],ex['answer_name']),('시험.pdf','정답.pdf'))
        for path,content in [(f'/api/exams/{eid}/paper',blank),(f'/api/exams/{eid}/answer',answer)]:
            r=self.client.get(path);self.assertEqual(r.data,content);self.assertEqual(r.headers['Cache-Control'],'no-store');r.close()
            self.assertEqual(self.app.test_client().get(path).status_code,401)
        self.assertNotIn('content',ex)
        self.assertEqual(self.exam().status_code,400)
        self.assertEqual(self.exam(day='2026-11-17').status_code,200)
        self.assertEqual(self.exam(class_id='2').status_code,200)
        self.assertEqual(self.exam(day='').status_code,400)
        self.assertEqual(self.exam(class_id='').status_code,400)

    def test_pdf_error_is_atomic_and_replace_remove_preserves_other_paper(self):
        self.assertEqual(self.exam(blank_pdf=(io.BytesIO(pdf()),'시험.pdf'),answer_pdf=(io.BytesIO(b'bad'),'정답.pdf')).status_code,400)
        self.assertEqual(self.state()['exams'],[])
        eid=self.exam(blank_pdf=(io.BytesIO(pdf()),'시험.pdf'),answer_pdf=(io.BytesIO(pdf('old')),'정답.pdf')).json['id']
        data=dict(title='주간 TEST',round='',total='100',day='2026-11-10',class_id='1',purpose='목적',answer_pdf=(io.BytesIO(pdf('new')),'새 정답.pdf'))
        self.assertEqual(self.client.put(f'/api/exams/{eid}',data=data,headers=self.headers).status_code,200)
        self.assertEqual(self.client.get(f'/api/exams/{eid}/answer').data,pdf('new'))
        data.pop('answer_pdf');data['remove_answer']='1'
        self.assertEqual(self.client.put(f'/api/exams/{eid}',data=data,headers=self.headers).status_code,200)
        self.assertEqual(self.client.get(f'/api/exams/{eid}/answer').status_code,404)
        self.assertEqual(self.client.get(f'/api/exams/{eid}/paper').status_code,200)

    def test_participant_subset_class_boundaries_and_idempotent_save(self):
        eid=self.exam().json['id']
        self.assertEqual(self.state()['grades'],[])
        self.assertEqual(self.members(eid,[1,3]).status_code,200)
        before=self.state()['grades'];self.assertEqual({g['student_id'] for g in before},{1,3})
        self.assertTrue(all(g['score'] is None for g in before))
        self.assertEqual(self.members(eid,[1,3]).status_code,200);self.assertEqual(before,self.state()['grades'])
        self.assertEqual(self.members(eid,[1,3,5]).status_code,400);self.assertEqual(before,self.state()['grades'])
        self.assertEqual(self.members(eid,[1,1]).status_code,400)
        self.assertEqual(self.members(eid,[3]).status_code,200)
        self.assertEqual([g['student_id'] for g in self.state()['grades']],[3])
        self.assertEqual(self.client.put(f'/api/exams/{eid}/participants',json={'student_ids':[1]}).status_code,403)

    def test_scores_analysis_and_comments_are_exam_scoped(self):
        eid=self.exam().json['id'];self.members(eid,[1,2,3,4])
        records=sorted(self.state()['grades'],key=lambda g:g['student_id'])
        self.assertEqual(self.scores(eid,[{'id':g['id'],'score':v} for g,v in zip(records,['0','50','100',''])]).status_code,200)
        a=self.state()['exams'][0]['analysis']
        self.assertEqual((a['count'],a['pending'],a['average'],a['median'],a['minimum'],a['maximum']),(3,1,50,50,0,100))
        self.assertAlmostEqual(a['stddev'],math.sqrt(5000/3))
        self.assertEqual(a['bins'],[1,0,0,0,0,1,0,0,0,1])
        gid=records[0]['id'];before=self.state()['grades']
        self.assertEqual(self.client.put(f'/api/grades/{gid}/comment',json={'memo':'복습 후 다시 풀기'},headers=self.headers).status_code,200)
        after=next(g for g in self.state()['grades'] if g['id']==gid)
        self.assertEqual((after['memo'],after['score'],after['day']),('복습 후 다시 풀기',0,'2026-11-10'))
        self.assertEqual(self.members(eid,[2,3,4]).status_code,400)
        second=self.exam(day='2026-11-17').json['id'];self.members(second,[1])
        self.assertEqual(self.scores(second,[{'id':gid,'score':'10'}]).status_code,400)
        self.assertEqual(next(x for x in self.state()['exams'] if x['id']==second)['analysis']['count'],0)

    def test_invalid_batch_does_not_partially_overwrite_scores(self):
        eid=self.exam().json['id'];self.members(eid,[1,2]);rows=self.state()['grades']
        for bad in ('101','-1','NaN','1.001',True):
            self.assertEqual(self.scores(eid,[{'id':rows[0]['id'],'score':'20'},{'id':rows[1]['id'],'score':bad}]).status_code,400)
            self.assertTrue(all(g['score'] is None for g in self.state()['grades']))
        self.assertEqual(self.scores(eid,[{'id':rows[0]['id'],'score':'20'}]*2).status_code,400)

    def test_existing_participant_records_survive_roster_change_and_class_is_locked(self):
        eid=self.exam().json['id'];self.members(eid,[1,2]);gid=self.state()['grades'][0]['id']
        self.scores(eid,[{'id':gid,'score':'80'}])
        with closing(sqlite3.connect(self.path)) as conn,conn:conn.execute('DELETE FROM enrollments WHERE student_id=1')
        self.assertEqual(self.members(eid,[1,2]).status_code,200)
        data=dict(title='주간 TEST',total='100',day='2026-11-11',class_id='2')
        self.assertEqual(self.client.put(f'/api/exams/{eid}',data=data,headers=self.headers).status_code,400)
        data['class_id']='1'
        self.assertEqual(self.client.put(f'/api/exams/{eid}',data=data,headers=self.headers).status_code,200)
        self.assertEqual({g['day'] for g in self.state()['grades']},{'2026-11-11'})

    def test_empty_single_identical_and_non_100_point_statistics(self):
        self.assertEqual(exam_analysis([None],100)['stddev'],None)
        self.assertEqual(exam_analysis([72],100)['stddev'],0)
        self.assertEqual(exam_analysis([20,20],20)['bins'][-1],2)
        self.assertEqual(exam_analysis([0,10,20],20)['average'],10)

    def test_answer_paper_is_in_database_backup_and_exam_keeps_class(self):
        content=pdf('answers');eid=self.exam(answer_pdf=(io.BytesIO(content),'정답.pdf')).json['id']
        backup=self.client.post('/api/backup',json={},headers=self.headers).json['path']
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute('SELECT content FROM answer_papers WHERE exam_id=?',(eid,)).fetchone()[0],content)
        self.assertEqual(self.client.delete('/api/classes/1',json={},headers=self.headers).status_code,200)
        self.assertEqual(next(c for c in self.state()['classes'] if c['id']==1)['active'],0)

    def legacy(self,path,broken=False):
        with closing(sqlite3.connect(path)) as conn,conn:
            conn.executescript((ROOT/'tests/fixtures/schema_v11.sql').read_text(encoding='utf-8'))
            conn.execute("INSERT INTO students(id,name,joined) VALUES(1,'기존학생','2026-10-01')")
            conn.execute("INSERT INTO exams VALUES(1,'기존시험','1회','TEST','과학',100)")
            conn.execute("INSERT INTO grades VALUES(1,1,1,'2026-10-05',85,'기존 메모')")
            conn.execute('INSERT INTO exam_papers VALUES(1,?,?,?)',('시험.pdf',pdf(),'old-sha'))
            conn.execute('INSERT INTO graded_papers VALUES(1,?,?,?)',('답안.pdf',pdf('solved'),'solved-sha'))
        if broken:
            with closing(sqlite3.connect(path)) as conn,conn:
                conn.execute('UPDATE grades SET student_id=999')

    def test_v11_migration_preserves_existing_rows_pdfs_and_backup(self):
        path=Path(self.temp.name)/'v11.sqlite3';self.legacy(path)
        with closing(sqlite3.connect(path)) as conn:
            tables=[r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            cols={t:','.join(r[1] for r in conn.execute(f'PRAGMA table_info({t})')) for t in tables}
            before={t:conn.execute(f'SELECT {cols[t]} FROM {t} ORDER BY 1').fetchall() for t in tables};dump=list(conn.iterdump())
        create_app(path)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(before,{t:conn.execute(f'SELECT {cols[t]} FROM {t} ORDER BY 1').fetchall() for t in tables})
            self.assertEqual(conn.execute('SELECT day,purpose,class_id FROM exams').fetchone(),('','',None))
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        backups=list((path.parent/'backups').glob('v11_pre-exam-workflow-v12*'));self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as conn:self.assertEqual(list(conn.iterdump()),dump)
        create_app(path);self.assertEqual(len(list((path.parent/'backups').glob('v11_pre-exam-workflow-v12*'))),1)

    def test_bad_legacy_foreign_key_rolls_back_exam_schema_and_data(self):
        path=Path(self.temp.name)/'bad-v11.sqlite3';self.legacy(path,True)
        with closing(sqlite3.connect(path)) as conn:before=list(conn.iterdump())
        with self.assertRaisesRegex(RuntimeError,'연결 자료'):create_app(path)
        with closing(sqlite3.connect(path)) as conn:
            self.assertEqual(before,list(conn.iterdump()))
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],11)


if __name__=='__main__':unittest.main()
