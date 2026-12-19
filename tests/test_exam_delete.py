import io
import json
import sqlite3
import unittest
from contextlib import closing

import test_exam_workflow as workflow
from test_grades import pdf


class ExamDeleteTest(unittest.TestCase):
    setUp=workflow.ExamWorkflowTest.setUp
    state=workflow.ExamWorkflowTest.state
    exam=workflow.ExamWorkflowTest.exam
    members=workflow.ExamWorkflowTest.members
    scores=workflow.ExamWorkflowTest.scores

    def populated(self,title):
        subjects=[{'id':0,'name':'국어','total':100},{'id':None,'name':'영어','total':100}]
        result=self.exam(title=title,subjects=json.dumps(subjects),
                         blank_pdf=(io.BytesIO(pdf('blank')),'시험.pdf'),
                         answer_pdf=(io.BytesIO(pdf('answer')),'정답.pdf'))
        self.assertEqual(result.status_code,200,result.json);eid=result.json['id']
        self.assertEqual(self.members(eid,[1,2]).status_code,200)
        with closing(sqlite3.connect(self.path)) as conn,conn:
            gids=[r[0] for r in conn.execute('SELECT id FROM grades WHERE exam_id=?',(eid,))]
            sid=conn.execute('SELECT id FROM exam_subjects WHERE exam_id=?',(eid,)).fetchone()[0]
            for gid in gids:
                conn.execute("UPDATE grades SET score=80,memo='국어 코멘트' WHERE id=?",(gid,))
                conn.execute("INSERT INTO subject_scores VALUES(?,?,90,'영어 코멘트')",(gid,sid))
                conn.execute("INSERT INTO graded_papers VALUES(?,?,?,?)",(gid,'학생.pdf',pdf('solved'),'test'))
        return eid,gids

    def snapshot(self):
        with closing(sqlite3.connect(self.path)) as conn:
            tables=('students','classes','enrollments','attendance','consultations','exams','grades',
                    'exam_subjects','subject_scores','exam_papers','answer_papers','graded_papers','audit')
            return {t:conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in tables}

    def test_delete_empty_exam_requires_login_csrf_and_existing_id(self):
        eid=self.exam().json['id'];url=f'/api/exams/{eid}';before=self.snapshot()
        self.assertEqual(self.app.test_client().delete(url).status_code,401)
        self.assertEqual(self.client.delete(url).status_code,403)
        self.assertEqual(self.client.delete('/api/exams/999999',headers=self.headers).status_code,404)
        self.assertEqual(before,self.snapshot())
        self.assertEqual(self.client.delete(url,headers=self.headers).status_code,200)
        self.assertEqual(self.state()['exams'],[])
        self.assertEqual(self.client.delete(url,headers=self.headers).status_code,404)

    def test_delete_all_exam_records_and_pdfs_preserves_other_exam_and_students(self):
        eid,gids=self.populated('삭제할 시험');other,other_gids=self.populated('보존할 시험')
        before=self.snapshot()
        result=self.client.delete(f'/api/exams/{eid}',headers=self.headers)
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual([x['id'] for x in self.state()['exams']],[other])
        after=self.snapshot()
        for table in ('students','classes','enrollments','attendance','consultations'):
            self.assertEqual(before[table],after[table])
        self.assertEqual(after['exams'],[r for r in before['exams'] if r[0]==other])
        for table in ('grades','graded_papers','subject_scores'):
            self.assertEqual(after[table],[r for r in before[table] if r[0] in other_gids])
        for table in ('exam_papers','answer_papers'):
            self.assertEqual(after[table],[r for r in before[table] if r[0]==other])
        self.assertEqual(after['exam_subjects'],[r for r in before['exam_subjects'] if r[1]==other])
        for route in (f'/api/exams/{eid}/paper',f'/api/exams/{eid}/answer',*[f'/api/grades/{gid}/paper' for gid in gids]):
            self.assertEqual(self.client.get(route).status_code,404)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            details=json.loads(conn.execute("SELECT details FROM audit WHERE action='DELETE exam'").fetchone()[0])
            self.assertEqual(details['exam']['id'],eid);self.assertEqual(details['participants'],2)

    def test_delete_failure_rolls_back_scores_comments_pdfs_and_audit(self):
        eid,_=self.populated('실패시 보존')
        with closing(sqlite3.connect(self.path)) as conn,conn:
            conn.execute("CREATE TRIGGER reject_exam_delete BEFORE DELETE ON exams BEGIN SELECT RAISE(ABORT,'test failure'); END")
        before=self.snapshot()
        response=self.client.delete(f'/api/exams/{eid}',headers=self.headers)
        self.assertEqual(response.status_code,409,response.json)
        self.assertEqual(before,self.snapshot())


if __name__=='__main__':unittest.main()
