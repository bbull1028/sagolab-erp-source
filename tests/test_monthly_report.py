import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from app import create_app
from monthly_report import load_month
from auth_helpers import authenticated, provision


def seed_monthly(database):
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.executemany('INSERT INTO students(id,name,school,grade,joined) VALUES (?,?,?,?,?)', [
            (1,'월간 검증학생','검증중학교','중2','2020-01-01'),
            (2,'다른 학생 비공개','다른학교','중1','2020-01-01'),
            (3,'미채점 학생','','','2020-01-01'),
        ])
        conn.executemany('INSERT INTO classes(id,name) VALUES (?,?)', [(1,'영재고 대비 물리 화학 A반'),(2,'한과영 개인 수업')])
        conn.execute("INSERT INTO enrollments(student_id,class_id,start,end) VALUES (1,1,'2020-01-01','2020-02-01')")
        conn.executemany('INSERT INTO attendance(student_id,class_id,day,status,memo) VALUES (?,?,?,?,?)', [
            (1,1,'2026-10-31','출석','이전달 제외'), (1,1,'2026-11-01','출석','첫날 메모'),
            (1,2,'2026-11-30','클리닉','마지막날 메모'), (1,None,'2026-11-15','지각','개별 출결 메모'),
            (1,1,'2026-12-01','결석','다음달 제외'), (2,1,'2026-11-01','출석','다른 학생 메모'),
        ])
        conn.executemany('INSERT INTO consultations(student_id,day,kind,title,content,followup,next_date) VALUES (?,?,?,?,?,?,?)', [
            (1,'2026-11-01','학생 일지','','첫날 일지 <내용> & 기록\n숙제를 마쳤다.','',''),
            (1,'2026-11-30','학부모 상담','월말 상담','마지막날 상담','다음 주 확인','2026-12-02'),
            (1,'2026-10-31','학생 일지','','이전달 일지','',''),
            (1,'2026-12-01','학생 일지','','다음달 일지','',''),
            (2,'2026-11-01','학생 일지','','다른 학생 비밀일지','',''),
        ])
        conn.executemany('INSERT INTO exams(id,title,round,total) VALUES (?,?,?,?)', [(1,'동일 시험','1회',100),(2,'동일 시험','2회',50)])
        conn.executemany('INSERT INTO grades(student_id,exam_id,day,score,memo) VALUES (?,?,?,?,?)', [
            (1,1,'2026-11-01',80,'검산을 다시 했다.'), (2,1,'2026-10-01',0,''),
            (3,1,'2026-11-01',None,''), (1,2,'2026-11-30',None,''), (2,2,'2026-11-30',50,''),
        ])


class MonthlyReportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT/'cache')
        self.folder = Path(self.temp.name)
        self.database = self.folder/'test.sqlite3'
        self.app = create_app(self.database, output_dir=self.folder/'pdf')
        provision(self.app)
        seed_monthly(self.database)
        self.client = authenticated(self.app)

    def tearDown(self):
        self.temp.cleanup()

    def pdf(self, **params):
        response = self.client.get('/api/pdf/monthly', query_string={'student_id':1, 'month':'2026-11', **params})
        try:
            self.assertEqual(response.status_code, 200, response.get_data()[:200])
            self.assertEqual(response.mimetype, 'application/pdf')
            self.assertIn('attachment', response.headers['Content-Disposition'])
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            return PdfReader(io.BytesIO(response.get_data()))
        finally:
            response.close()

    def text(self, pdf):
        return '\n'.join(p.extract_text() for p in pdf.pages)

    def test_one_pdf_selected_student_month_and_legacy_details(self):
        doc = self.pdf()
        text = self.text(doc)
        for value in ('월간 출석부','상담 · 학생 일지','성적표','첫날 메모','마지막날 메모',
                      '개별 출결 메모','첫날 일지 <내용> & 기록','마지막날 상담','다음 주 확인','2026-12-02'):
            self.assertIn(value, text)
        for value in ('이전달 제외','다음달 제외','이전달 일지','다음달 일지','다른 학생 비밀일지','다른 학생 비공개','다른 학생 메모'):
            self.assertNotIn(value, text)
        self.assertIn('월간 학생 기록', doc.metadata.title)
        for page in doc.pages:
            self.assertAlmostEqual(float(page.mediabox.width), 595.2756, places=2)
            self.assertIn('Do your Best', page.extract_text())

    def test_average_same_exam_all_dates_zero_included_null_excluded(self):
        with closing(sqlite3.connect(self.database)) as conn:
            conn.row_factory = sqlite3.Row
            data = load_month(conn, 1, '2026-11')
        self.assertEqual([(g['average'],g['scored_count']) for g in data['grades']], [(40,2),(50,1)])
        text = self.text(self.pdf(sections='grades'))
        for value in ('80 / 100','40','(2명)','미채점 / 50','(1명)'):
            self.assertIn(value, text)
        self.assertNotIn('첫날 일지', text)
        self.assertNotIn('월간 출석부', text)

    def test_auth_input_validation_no_partial_files(self):
        self.assertEqual(self.app.test_client().get('/api/pdf/monthly?student_id=1&month=2026-11').status_code,401)
        for change in ({'student_id':''},{'student_id':'0'},{'month':'2026-13'}, {'month':'2026-1'},
                       {'sections':''},{'sections':'attendance,bogus'},{'sections':'../grades'}):
            response = self.client.get('/api/pdf/monthly', query_string={'student_id':1,'month':'2026-11',**change})
            self.assertEqual(response.status_code,400,response.get_data())
        self.assertEqual(self.client.get('/api/pdf/monthly?student_id=9999&month=2026-11').status_code,404)
        self.assertFalse(list((self.folder/'pdf').glob('*.pdf')))

    def test_empty_month_sections_and_canonical_order(self):
        text = self.text(self.pdf(month='2024-02',sections='grades,journal,attendance,grades'))
        self.assertLess(text.index('월간 출석부'),text.index('상담 · 학생 일지'))
        self.assertLess(text.index('상담 · 학생 일지'),text.index('성적표'))
        self.assertIn('29 (목)',text)
        self.assertIn('이 달에 작성된 상담 및 학생 일지가 없습니다.',text)
        self.assertIn('이 달의 성적 기록이 없습니다.',text)

    def test_calendar_includes_old_membership_and_record_only_class(self):
        doc = self.pdf(sections='attendance')
        self.assertIn('영재고 대비 물리 화학 A반',self.text(doc).replace('\n',''))
        self.assertIn('한과영 개인 수업',self.text(doc).replace('\n',''))
        first = doc.pages[0].extract_text()
        self.assertIn('1 (일)',first)
        self.assertIn('30 (월)',first)
        self.assertNotIn('31 (',first)

    def test_long_journal_flows_across_pages_without_loss(self):
        body = '긴 기록 시작\n' + ('오늘 배운 내용을 돌아보고 숙제를 확인했다.\n'*380) + '긴 기록 마지막'
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute('UPDATE consultations SET content=? WHERE id=1',(body,))
        doc = self.pdf(sections='journal')
        text = self.text(doc)
        self.assertGreater(len(doc.pages),3)
        self.assertEqual(text.count('오늘 배운 내용을 돌아보고 숙제를 확인했다.'),380)
        self.assertIn('긴 기록 마지막',text)
        self.assertIn('마지막날 상담',text)

    def test_export_preserves_business_rows(self):
        def snapshot():
            with closing(sqlite3.connect(self.database)) as conn:
                return list(conn.iterdump())
        before = snapshot()
        self.pdf()
        self.assertEqual(before,snapshot())

    def test_many_class_columns_and_31_days_are_not_dropped(self):
        with closing(sqlite3.connect(self.database)) as conn, conn:
            for cid in range(3,8):
                conn.execute('INSERT INTO classes(id,name) VALUES (?,?)',(cid,f'추가 클래스 {cid}'))
                conn.execute("INSERT INTO attendance(student_id,class_id,day,status) VALUES (1,?,'2026-12-31','보강')",(cid,))
        doc = self.pdf(month='2026-12',sections='attendance')
        text = self.text(doc)
        for cid in range(3,8):
            self.assertEqual(text.count(f'추가 클래스 {cid}'),1)
        self.assertEqual(text.count('31 (목)'),2)
        self.assertEqual(text.count('보강'),7)  # Five cells and two repeated count summaries.

    def test_unscored_cohort_has_no_average(self):
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute('UPDATE grades SET score=NULL WHERE exam_id=1')
        text = self.text(self.pdf(sections='grades'))
        self.assertIn('(0명)',text)
        self.assertIn('—',text)


if __name__ == '__main__':
    unittest.main()
