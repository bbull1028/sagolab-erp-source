import io
import json
import math
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
import test_exam_workflow as workflow
from app import create_app
from monthly_report import load_month
from test_grades import pdf


class ExamSubjectsTest(unittest.TestCase):
    setUp=workflow.ExamWorkflowTest.setUp
    state=workflow.ExamWorkflowTest.state
    exam=workflow.ExamWorkflowTest.exam
    members=workflow.ExamWorkflowTest.members
    scores=workflow.ExamWorkflowTest.scores

    def config(self,items):return json.dumps(items,ensure_ascii=False)
    def subject(self,name,total=100,ident=None):return dict(id=ident,name=name,total=total)
    def update(self,eid,items):
        return self.client.put(f'/api/exams/{eid}',data=dict(title='모의고사',day='2026-11-10',class_id=1,subjects=self.config(items)),headers=self.headers)
    def current(self,eid):return next(x for x in self.state()['exams'] if x['id']==eid)
    def setup_five(self):
        items=[self.subject(n,100,0 if i==0 else None) for i,n in enumerate(['국어','영어','수학','사회','과학'])]
        result=self.exam(title='모의고사',subjects=self.config(items));self.assertEqual(result.status_code,200,result.json)
        eid=result.json['id'];self.members(eid,[1,2,3]);return eid,self.current(eid)['subjects']

    def test_one_subject_then_add_rename_remove_and_restart(self):
        eid=self.exam(subjects=self.config([self.subject('국어',100,0)])).json['id']
        self.assertEqual(len(self.current(eid)['subjects']),1)
        items=[self.subject(n,100,0 if i==0 else None) for i,n in enumerate(['국어','영어','수학','사회','과학','역사'])]
        self.assertEqual(self.update(eid,items).status_code,200)
        subs=self.current(eid)['subjects'];self.assertEqual(len(subs),6)
        subs[1]['name']='영어 독해'
        self.assertEqual(self.update(eid,subs[:5]).status_code,200)
        self.assertEqual([s['name'] for s in self.current(eid)['subjects']],['국어','영어 독해','수학','사회','과학'])
        self.assertEqual(self.update(eid,self.current(eid)['subjects'][:1]).status_code,200)
        create_app(self.path);self.assertEqual(len(self.current(eid)['subjects']),1)
        for bad in ([],[self.subject('국어',100,0),self.subject('국어')],[self.subject('국어',0,0)]):
            self.assertEqual(self.update(eid,bad).status_code,400)

    def test_five_subject_grid_statistics_and_comments_are_independent(self):
        eid,subs=self.setup_five();rows=sorted(self.state()['grades'],key=lambda g:g['student_id'])
        scores=[[0,50,100],[10,30,None],[100,100,100],[20,None,None],[60,80,100]]
        entries=[dict(id=g['id'],subject_id=s['id'],score=v) for s,values in zip(subs,scores) for g,v in zip(rows,values)]
        self.assertEqual(self.scores(eid,entries).status_code,200)
        analysis=[s['analysis'] for s in self.current(eid)['subjects']]
        self.assertEqual([s['average'] for s in analysis],[50,20,100,20,80])
        self.assertEqual([s['pending'] for s in analysis],[0,1,0,2,0])
        self.assertAlmostEqual(analysis[0]['stddev'],math.sqrt(5000/3));self.assertEqual(analysis[1]['stddev'],10)
        gid=rows[0]['id'];sid=subs[1]['id']
        self.assertEqual(self.client.put(f'/api/grades/{gid}/comment',json={'subject_id':sid,'memo':'영어 복습'},headers=self.headers).status_code,200)
        record=next(r for r in self.state()['subject_scores'] if r['grade_id']==gid and r['subject_id']==sid)
        self.assertEqual((record['memo'],record['score']),('영어 복습',10))
        self.assertEqual(next(g for g in self.state()['grades'] if g['id']==gid)['memo'],'')
        self.assertEqual(self.members(eid,[2,3]).status_code,400)

    def test_invalid_subject_score_and_removal_are_atomic(self):
        eid,subs=self.setup_five();g=self.state()['grades'][0]
        sid=subs[1]['id'];self.scores(eid,[dict(id=g['id'],subject_id=sid,score=90)])
        self.assertEqual(self.update(eid,[subs[0],*subs[2:]]).status_code,400)
        subs[1]['total']=80
        self.assertEqual(self.update(eid,subs).status_code,400)
        self.assertEqual(self.current(eid)['subjects'][1]['total'],100)
        before=self.state()['subject_scores']
        self.assertEqual(self.scores(eid,[dict(id=g['id'],subject_id=sid,score=75),dict(id=g['id'],subject_id=subs[2]['id'],score=101)]).status_code,400)
        self.assertEqual(before,self.state()['subject_scores'])
        other=self.exam(day='2026-11-17',subjects=self.config([self.subject('물리',20,0),self.subject('화학',50)])).json['id']
        wrong=self.current(other)['subjects'][1]['id']
        self.assertEqual(self.scores(eid,[dict(id=g['id'],subject_id=wrong,score=20)]).status_code,400)
        self.assertEqual(self.client.put(f"/api/grades/{g['id']}/comment",json={'subject_id':wrong,'memo':'wrong'},headers=self.headers).status_code,400)
        subs[1]['total']=100;subs[1]['id']=wrong
        self.assertEqual(self.update(eid,subs).status_code,400)

    def test_pdf_storage_backup_and_monthly_report_include_all_subjects(self):
        eid,subs=self.setup_five();g=self.state()['grades'][0]
        self.scores(eid,[dict(id=g['id'],subject_id=s['id'],score=30+i) for i,s in enumerate(subs)])
        self.client.put(f"/api/grades/{g['id']}/comment",json={'subject_id':subs[-1]['id'],'memo':'과학 풀이 과정 보완'},headers=self.headers)
        result=self.client.put(f'/api/exams/{eid}',data=dict(title='모의고사',day='2026-11-10',class_id=1,total=100,subject='국어',answer_pdf=(io.BytesIO(pdf()),'전체 정답.pdf')),headers=self.headers)
        self.assertEqual(result.status_code,200)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.row_factory=sqlite3.Row;data=load_month(conn,g['student_id'],'2026-11')
        self.assertEqual([r['subject'] for r in data['grades']],['국어','영어','수학','사회','과학'])
        self.assertEqual([r['score'] for r in data['grades']],[30,31,32,33,34])
        self.assertEqual(data['grades'][-1]['memo'],'과학 풀이 과정 보완')
        with self.client.get(f"/api/pdf/monthly?student_id={g['student_id']}&month=2026-11&sections=grades") as response:
            self.assertEqual(response.status_code,200);self.assertTrue(response.data.startswith(b'%PDF'))
        backup=self.client.post('/api/backup',json={},headers=self.headers).json['path']
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM exam_subjects').fetchone()[0],4)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM subject_scores').fetchone()[0],4)

    def test_v12_upgrade_preserves_original_rows_and_pdf_and_rolls_back_bad_links(self):
        for broken in (False,True):
            path=Path(self.temp.name)/f'v12-{broken}.sqlite3'
            with closing(sqlite3.connect(path)) as conn,conn:
                conn.executescript((workflow.ROOT/'tests/fixtures/schema_v12.sql').read_text(encoding='utf-8'))
                conn.execute("INSERT INTO students(id,name,joined) VALUES(1,'기존학생','2026-10-01')")
                conn.execute("INSERT INTO exams(id,title,subject,total) VALUES(1,'기존시험','물리',60)")
                conn.execute("INSERT INTO grades VALUES(1,1,1,'2026-10-05',45,'기존 코멘트')")
                conn.execute('INSERT INTO answer_papers VALUES(1,?,?,?)',('정답.pdf',pdf(),'sha'))
            if broken:
                with closing(sqlite3.connect(path)) as conn,conn:conn.execute('UPDATE grades SET student_id=999')
            with closing(sqlite3.connect(path)) as conn:before=list(conn.iterdump())
            if broken:
                with self.assertRaises(RuntimeError):create_app(path)
                with closing(sqlite3.connect(path)) as conn:self.assertEqual(before,list(conn.iterdump()))
            else:
                create_app(path)
                with closing(sqlite3.connect(path)) as conn:
                    self.assertEqual(conn.execute('SELECT score,memo FROM grades').fetchone(),(45,'기존 코멘트'))
                    self.assertEqual(conn.execute('SELECT content FROM answer_papers').fetchone()[0],pdf())
                    self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
                    self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
                backups=list((path.parent/'backups').glob(path.stem+'_pre-subjects-v13*'));self.assertEqual(len(backups),1)
                with closing(sqlite3.connect(backups[0])) as conn:self.assertEqual(before,list(conn.iterdump()))
                create_app(path);self.assertEqual(len(list((path.parent/'backups').glob(path.stem+'_pre-subjects-v13*'))),1)


if __name__=='__main__':unittest.main()
