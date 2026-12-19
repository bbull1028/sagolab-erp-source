import io
import json
import sqlite3
import unittest
from unittest.mock import patch
from contextlib import closing
from pathlib import Path
import test_exam_workflow as workflow
from app import create_app
from item_analysis import catalogs
from test_grades import pdf


class ItemAnalysisTest(unittest.TestCase):
    def setUp(self):
        workflow.ExamWorkflowTest.setUp(self)
        # Generate only synthetic catalogs inside this test's temporary directory.
        path = Path(self.temp.name) / 'catalogs.json'
        exams = []
        for tag in ('test-1', 'test-2'):
            subjects = []
            for subject in ('국어', '영어', '수학', '사회', '과학'):
                items = []
                for n in range(1, 6):
                    written = n == 5
                    items.append(dict(number=n, kind='written' if written else 'choice',
                        points=20, answer=None if written else n, unit='가상 단원',
                        concepts=['예시 개념'], summary='연습 문항', pages=[1],
                        source_id=f'{tag}-{subject}-{n}', rubric='풀이 과정' if written else ''))
                subjects.append(dict(name=subject, total=100, items=items, sha256='0' * 64))
            exams.append(dict(id=tag, title='테스트 ' + tag, subjects=subjects, context='연습'))
        path.write_text(json.dumps(exams), encoding='utf-8')
        override = patch('item_analysis.CATALOG_PATH', path)
        override.start()
        self.addCleanup(override.stop)
    state=workflow.ExamWorkflowTest.state
    exam=workflow.ExamWorkflowTest.exam
    members=workflow.ExamWorkflowTest.members

    def setup_exam(self,day='2026-11-14',catalog=None):
        subjects=[dict(id=0 if i==0 else None,name=n,total=100) for i,n in enumerate(['국어','영어','수학','사회','과학'])]
        response=self.exam(day=day,subjects=json.dumps(subjects));self.assertEqual(response.status_code,200,response.json)
        eid=response.json['id'];self.assertEqual(self.members(eid,[1,2]).status_code,200)
        gid=next(g['id'] for g in self.state()['grades'] if g['exam_id']==eid and g['student_id']==1)
        if catalog:
            response=self.client.post(f'/api/exams/{eid}/item-catalog',json=dict(catalog_id=catalog),headers=self.headers)
            self.assertEqual(response.status_code,200,response.json)
        return eid,gid

    def items(self,eid):return self.client.get(f'/api/exams/{eid}/items').json
    def respond(self,gid,entries):return self.client.put(f'/api/grades/{gid}/item-responses',json=dict(entries=entries),headers=self.headers)
    def question(self,eid,number=1,concepts=None,**changes):
        data=dict(subject_id=0,number=number,kind='choice',points=4,answer=2,unit='단원',concepts=concepts or ['동일 개념'],summary='요약')
        data.update(changes);r=self.client.post(f'/api/exams/{eid}/items',json=data,headers=self.headers)
        self.assertEqual(r.status_code,200,r.json);return r.json['id']
    def analysis(self,gid):return self.client.get(f'/api/grades/{gid}/concept-analysis').json

    def test_source_catalog_counts_points_provenance_and_auth(self):
        cats=catalogs();self.assertEqual(len(cats),2)
        self.assertEqual(sum(len(s['items']) for c in cats for s in c['subjects']),50)
        for c in cats:
            self.assertEqual(len(c['subjects']),5)
            for s in c['subjects']:
                self.assertEqual(sum(q['points'] for q in s['items']),100)
                self.assertEqual(len(s['sha256']),64)
                for q in s['items']:
                    self.assertTrue(q['concepts']);self.assertTrue(q['pages']);self.assertTrue(q['source_id'])
                    if q['kind']=='choice':self.assertIn(q['answer'],range(1,6))
                    else:self.assertIsNone(q['answer']);self.assertTrue(q['rubric'])
        self.assertEqual(self.app.test_client().get('/api/item-catalogs').status_code,401)
        self.assertEqual(self.client.get('/api/item-catalogs/missing/국어/paper').status_code,404)

    def test_catalog_import_all_five_preserves_totals_and_duplicate_guard(self):
        eid,gid=self.setup_exam(catalog='test-2');data=self.items(eid)
        self.assertEqual(len(data['items']),25);self.assertEqual(data['responses'],[])
        self.assertEqual(len(set(q['subject_id'] for q in data['items'])),5)
        self.assertIsNone(next(g['score'] for g in self.state()['grades'] if g['id']==gid))
        r=self.client.post(f'/api/exams/{eid}/item-catalog',json=dict(catalog_id='test-1'),headers=self.headers)
        self.assertEqual(r.status_code,400);self.assertEqual(len(self.items(eid)['items']),25)
        other=self.exam(day='2026-11-15').json['id']
        self.assertEqual(self.client.post(f'/api/exams/{other}/item-catalog',json=dict(catalog_id='test-1'),headers=self.headers).status_code,400)
        self.assertEqual(self.items(other)['items'],[])

    def test_response_unknown_blank_partial_zero_and_atomic_validation(self):
        eid,gid=self.setup_exam();q1=self.question(eid);q2=self.question(eid,2);qw=self.question(eid,1,kind='written',points=10)
        r=self.respond(gid,[dict(item_id=q1,choice='1'),dict(item_id=q2,choice='blank'),dict(item_id=qw,choice='partial',earned=3)])
        self.assertEqual(r.status_code,200,r.json)
        self.assertEqual({r['result'] for r in self.items(eid)['responses']},{'wrong','unanswered','partial'})
        group=self.analysis(gid)['concepts'][0];self.assertEqual((group['total'],group['correct'],group['review_count']),(3,0,3))
        before=self.items(eid)['responses']
        self.assertEqual(self.respond(gid,[dict(item_id=q1,choice='2'),dict(item_id=qw,choice='partial',earned=10)]).status_code,400)
        self.assertEqual(self.items(eid)['responses'],before)
        self.assertEqual(self.respond(gid,[dict(item_id=q1,choice='2'),dict(item_id=q1,choice='3')]).status_code,400)
        other,_=self.setup_exam('2026-11-15');foreign=self.question(other)
        self.assertEqual(self.respond(gid,[dict(item_id=q1,choice='2'),dict(item_id=foreign,choice='2')]).status_code,400)
        self.assertEqual(self.items(eid)['responses'],before)
        self.assertEqual(self.respond(gid,[dict(item_id=q1,choice='2'),dict(item_id=q2,choice=''),dict(item_id=qw,choice='partial',earned=None)]).status_code,200)
        group=self.analysis(gid)['concepts'][0];self.assertEqual((group['total'],group['correct'],group['partial']),(2,1,1))
        self.assertIsNone(next(g['score'] for g in self.state()['grades'] if g['id']==gid))

    def test_within_exam_repeat_cross_exam_repeat_and_missing_prior(self):
        old,oldg=self.setup_exam('2026-11-07');oldq=self.question(old)
        eid,gid=self.setup_exam();q1=self.question(eid,concepts=['동일 개념','동일 개념']);q2=self.question(eid,2)
        self.respond(gid,[dict(item_id=q1,choice='wrong'),dict(item_id=q2,choice='wrong')])
        result=self.analysis(gid);c=result['concepts'][0]
        self.assertEqual((c['total'],c['label'],c['wrong_exam_count']),(2,'시험 내 반복',1))
        self.assertEqual(result['coverage'][0]['confirmed'],0)
        self.respond(oldg,[dict(item_id=oldq,choice='wrong')])
        future,fg=self.setup_exam('2026-11-21');fq=self.question(future);self.respond(fg,[dict(item_id=fq,choice='wrong')])
        c=self.analysis(gid)['concepts'][0]
        self.assertEqual((c['total'],c['label'],c['wrong_exam_count']),(3,'회차 간 반복',2))
        otherg=next(g['id'] for g in self.state()['grades'] if g['exam_id']==eid and g['student_id']==2)
        self.assertEqual(self.analysis(otherg)['concepts'],[])
        self.assertEqual(len(self.analysis(oldg)['concepts'][0]['evidence']),1)

    def test_cancelled_question_and_pending_written_do_not_imply_ability(self):
        eid,gid=self.setup_exam();q1=self.question(eid);q2=self.question(eid,2)
        qw=self.question(eid,1,kind='written',points=10)
        r=self.respond(gid,[dict(item_id=q1,choice='exempt',memo='전원 정답'),
                            dict(item_id=q2,choice='wrong'),dict(item_id=qw,choice='review')])
        self.assertEqual(r.status_code,200,r.json)
        records={r['item_id']:r for r in self.items(eid)['responses']}
        self.assertEqual(records[q1]['earned'],4);self.assertIsNone(records[qw]['earned'])
        group=self.analysis(gid)['concepts'][0]
        self.assertEqual((group['total'],group['correct'],group['review_count']),(1,0,1))
        self.assertEqual(group['label'],'1문항 확인 필요')
        self.assertIsNone(next(g['score'] for g in self.state()['grades'] if g['id']==gid))
        self.assertEqual(self.respond(gid,[dict(item_id=qw,choice='exempt')]).status_code,400)
        self.assertEqual(self.respond(gid,[dict(item_id=q1,choice='review')]).status_code,400)

    def test_edit_protection_participant_protection_and_cascade(self):
        eid,gid=self.setup_exam(catalog='test-2');q=self.items(eid)['items'][0]
        self.respond(gid,[dict(item_id=q['id'],choice='wrong')]);before=self.items(eid)
        values={**q,'concepts':['수정한 개념']}
        r=self.client.put(f"/api/exams/{eid}/items/{q['id']}",json=values,headers=self.headers);self.assertEqual(r.status_code,200,r.json)
        self.assertEqual(self.analysis(gid)['concepts'][0]['concept'],'수정한 개념')
        values['answer']=q['answer']%5+1
        self.assertEqual(self.client.put(f"/api/exams/{eid}/items/{q['id']}",json=values,headers=self.headers).status_code,400)
        self.assertEqual(self.members(eid,[2]).status_code,400)
        subs=next(x['subjects'] for x in self.state()['exams'] if x['id']==eid)
        r=self.client.put(f'/api/exams/{eid}',data=dict(title='시험',day='2026-11-14',class_id=1,subjects=json.dumps(subs[:1])),headers=self.headers)
        self.assertEqual(r.status_code,400)
        self.assertEqual(self.client.delete(f'/api/exams/{eid}',json={},headers=self.headers).status_code,200)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM exam_items').fetchone()[0],0)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM item_responses').fetchone()[0],0)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_scan_validation_storage_backup_and_csrf(self):
        eid,gid=self.setup_exam();content=pdf('OMR')
        url=f'/api/grades/{gid}/item-scan'
        self.assertEqual(self.client.post(url,data={'scan_pdf':(io.BytesIO(content),'scan.pdf')}).status_code,403)
        r=self.client.post(url,data={'subject_id':0,'scan_pdf':(io.BytesIO(content),'OMR.pdf')},headers=self.headers)
        self.assertEqual(r.status_code,200,r.json)
        result=self.client.get(f'/api/grades/{gid}/item-scan/0');self.assertEqual(result.data,content);result.close()
        self.assertEqual(self.items(eid)['responses'],[])
        self.assertEqual(self.members(eid,[2]).status_code,400)
        self.assertEqual(self.client.post(url,data={'scan_pdf':(io.BytesIO(b'not PDF'),'x.pdf')},headers=self.headers).status_code,400)
        self.assertEqual(self.client.post(url,data={'subject_id':999,'scan_pdf':(io.BytesIO(content),'x.pdf')},headers=self.headers).status_code,400)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('SELECT content FROM item_scans').fetchone()[0],content)

    def test_v13_migration_is_additive_backed_up_and_idempotent(self):
        eid,gid=self.setup_exam()
        with closing(sqlite3.connect(self.path)) as conn,conn:
            conn.executescript('DROP TABLE item_responses; DROP TABLE item_scans; DROP TABLE exam_items; PRAGMA user_version=13;')
            before=conn.execute('SELECT * FROM grades').fetchall()
        create_app(self.path)
        backups=list((self.path.parent/'backups').glob('*pre-items-v14*'));self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as conn:self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],13)
        create_app(self.path)
        self.assertEqual(len(list((self.path.parent/'backups').glob('*pre-items-v14*'))),1)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('SELECT * FROM grades').fetchall(),before)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')


if __name__=='__main__':unittest.main()
