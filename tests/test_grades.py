import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from app import create_app
from auth_helpers import authenticated, provision


def pdf(note='blank', encrypted=False):
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.add_metadata({'/Title':note})
    if encrypted:
        writer.encrypt('secret')
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


def large_pdf(mebibytes=27):
    writer=PdfWriter();page=writer.add_blank_page(width=595,height=842)
    content=DecodedStreamObject();content.set_data(b' '*(mebibytes*1024*1024))
    page[NameObject('/Contents')]=writer._add_object(content)
    output=io.BytesIO();writer.write(output)
    return output.getvalue()


class GradeTest(unittest.TestCase):
    def setUp(self):
        (ROOT/'cache').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT/'cache')
        self.root = Path(self.temp.name)
        self.db = self.root/'test.sqlite3'
        self.app = create_app(self.db)
        provision(self.app)
        self.client = authenticated(self.app)
        self.headers = {'X-CSRF-Token':self.state()['csrf']}
        self.students = [self.client.post('/api/students', json=dict(name=f'검증 학생 {i}',joined='2026-10-01',status='재원'),headers=self.headers).json['id'] for i in range(3)]

    def tearDown(self):
        self.temp.cleanup()

    def state(self):
        return self.client.get('/api/state').json

    def post(self, url='/api/grades', values=None, files=None, method='POST', expected=200):
        data = dict(values or {})
        data.update({k:(io.BytesIO(content),filename) for k,(content,filename) in (files or {}).items()})
        response = self.client.open(url,method=method,data=data,headers=self.headers,content_type='multipart/form-data')
        self.assertEqual(response.status_code, expected, response.json)
        return response.json

    def grade(self, **changes):
        return dict(student_id=str(self.students[0]),day='2026-10-01',title='주간 TEST',round='1회 물리',kind='주간 TEST',subject='물리',total='100',score='80',**changes)

    def test_shared_exam_average_zero_unmarked_different_day_and_round(self):
        first = self.post(values=self.grade())
        second = dict(student_id=self.students[1],exam_id=first['exam_id'],day='2026-10-15',score='0')
        self.post(values=second)
        self.post(values=dict(second,student_id=self.students[2],score=''))
        another = self.grade(); another.update(round='2회 물리',score='20')
        self.post(values=another)
        exams = {x['round']:x for x in self.state()['exams']}
        self.assertEqual((exams['1회 물리']['average'],exams['1회 물리']['graded_count'],exams['1회 물리']['entries']), (40,2,3))
        self.assertEqual(exams['2회 물리']['average'],20)
        self.post(values=second,expected=400)
        self.post(values=self.grade(),expected=400)

    def test_pdf_round_trip_replace_remove_delete_and_backup(self):
        blank,solved = pdf(),pdf('marked')
        first = self.post(values=self.grade(),files={'blank_pdf':(blank,'원본 시험지.pdf'),'solved_pdf':(solved,'학생 풀이.pdf')})
        eid,gid=first['exam_id'],first['id']
        value=dict(student_id=self.students[1],exam_id=eid,day='2026-10-05',score='70.25')
        second=self.post(values=value,files={'solved_pdf':(pdf('second'),'다른 학생.pdf')})
        for url,expected in [(f'/api/exams/{eid}/paper',blank),(f'/api/grades/{gid}/paper',solved)]:
            response=self.client.get(url)
            self.assertEqual(response.data,expected)
            self.assertEqual(response.mimetype,'application/pdf')
            self.assertIn('attachment',response.headers['Content-Disposition'])
            self.assertEqual(response.headers['Cache-Control'],'no-store')
        values=dict(student_id=self.students[0],exam_id=eid,day='2026-10-02',score='81.25',memo='피드백')
        self.post(f'/api/grades/{gid}',values,method='PUT')
        self.assertEqual(self.client.get(f'/api/grades/{gid}/paper').data,solved)
        replacement=pdf('replacement')
        self.post(f'/api/grades/{gid}',values,{'solved_pdf':(replacement,'교체.pdf')},method='PUT')
        self.assertEqual(self.client.get(f'/api/grades/{gid}/paper').data,replacement)
        backup=self.client.post('/api/backup',json={},headers=self.headers).json['path']
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute('SELECT content FROM graded_papers WHERE grade_id=?',(gid,)).fetchone()[0],replacement)
        self.post(f'/api/grades/{gid}',dict(values,remove_solved='1'),method='PUT')
        self.assertEqual(self.client.get(f'/api/grades/{gid}/paper').status_code,404)
        self.client.delete(f'/api/grades/{second["id"]}',headers=self.headers)
        self.assertEqual(self.client.get(f'/api/grades/{second["id"]}/paper').status_code,404)
        self.assertEqual(self.client.get(f'/api/exams/{eid}/paper').data,blank)
        self.assertEqual(self.state()['exams'][0]['average'],81.25)
        self.assertNotIn('content',self.state()['grades'][0])
        create_app(self.db)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertNotIn('%PDF-',str(conn.execute('SELECT details FROM audit').fetchall()))

    def test_exam_edit_shared_paper_and_total_validation(self):
        first=self.post(values=self.grade())
        values=dict(title='수정한 시험',round='1회',kind='단원평가',subject='화학',total='79')
        self.post(f'/api/exams/{first["exam_id"]}',values,method='PUT',expected=400)
        values['total']='120'
        new=pdf('shared')
        self.post(f'/api/exams/{first["exam_id"]}',values,{'blank_pdf':(new,'새 빈 시험지.pdf')},method='PUT')
        exam=self.state()['exams'][0]
        self.assertEqual((exam['title'],exam['total'],exam['average']),('수정한 시험',120,80))
        self.post(f'/api/exams/{exam["id"]}',dict(values,remove_blank='1'),method='PUT')
        self.assertEqual(self.client.get(f'/api/exams/{exam["id"]}/paper').status_code,404)
        cid=self.client.post('/api/classes',json={'name':'시험 클래스','fee':0,'active':1},headers=self.headers).json['id']
        self.post('/api/exams',dict(values,round='2회',day='2026-11-10',class_id=cid))

    def test_invalid_score_pdf_and_unknown_student_are_atomic(self):
        for score in ('-1','NaN','Infinity','100.01','0.001','1e2'):
            values=self.grade();values['score']=score
            self.post(values=values,expected=400)
        for content,filename in [(b'fake','bad.pdf'),(pdf(),'wrong.txt'),(b'%PDF-broken','bad.pdf'),(pdf(encrypted=True),'locked.pdf')]:
            self.post(values=self.grade(),files={'solved_pdf':(content,filename)},expected=400)
        self.post(values=dict(self.grade(),student_id=999999),expected=404)
        self.assertEqual(self.state()['exams'],[])
        self.assertEqual(self.state()['grades'],[])

    def test_large_pdfs_round_trip_and_other_request_limits(self):
        large=large_pdf()
        self.assertGreater(len(large),25*1024*1024)
        cid=self.client.post('/api/classes',json={'name':'PDF 검증반','fee':0,'active':1},headers=self.headers).json['id']
        exam=self.post('/api/exams',dict(title='대용량 시험',kind='기타',total='100',day='2026-11-10',class_id=cid),
                       {'blank_pdf':(large,'큰 시험지.pdf'),'answer_pdf':(large,'큰 정답.pdf')})
        self.assertEqual(self.state()['exams'][0]['paper_size'],len(large))
        self.assertEqual(self.state()['exams'][0]['answer_size'],len(large))
        for route in ('paper','answer'):
            with self.client.get(f'/api/exams/{exam["id"]}/{route}') as response:self.assertEqual(response.data,large)
        grade=self.post(values=self.grade(),files={'solved_pdf':(large,'큰 학생 답안.pdf')})
        with self.client.get(f'/api/grades/{grade["id"]}/paper') as response:self.assertEqual(response.data,large)
        self.assertEqual(self.app.test_client().post('/api/exams').status_code,401)
        self.assertEqual(self.client.post('/api/exams').status_code,403)
        self.assertEqual(self.client.post('/api/students',json={'memo':'x'*(3*1024*1024)},headers=self.headers).status_code,413)

    def test_auth_csrf_and_edit_identity(self):
        visitor=self.app.test_client()
        for path in ('/api/grades','/api/exams'):
            self.assertEqual(visitor.post(path).status_code,401)
            self.assertEqual(self.client.post(path).status_code,403)
        for path in ('/api/grades/1/paper','/api/exams/1/paper'):
            self.assertEqual(visitor.get(path).status_code,401)
        first=self.post(values=self.grade())
        value=dict(student_id=self.students[1],exam_id=first['exam_id'],day='2026-10-01',score='1')
        self.post(f'/api/grades/{first["id"]}',value,method='PUT',expected=400)
        self.post(values=value,files={'blank_pdf':(pdf(),'shared.pdf')},expected=400)
        self.assertEqual(len(self.state()['grades']),1)

    def test_v4_additive_upgrade_preserves_existing_rows(self):
        with closing(sqlite3.connect(self.db)) as conn:
            before=conn.execute('SELECT * FROM students').fetchall()
            conn.executescript('DROP TABLE graded_papers; DROP TABLE exam_papers; DROP TABLE grades; DROP TABLE exams; PRAGMA user_version=4;')
        create_app(self.db)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('SELECT * FROM students').fetchall(),before)
            self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],15)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM grades').fetchone()[0],0)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')


if __name__ == '__main__':
    unittest.main()
