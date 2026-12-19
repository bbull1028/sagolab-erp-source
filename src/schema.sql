PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS students (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, school TEXT NOT NULL DEFAULT '', grade TEXT NOT NULL DEFAULT '',
 phone TEXT NOT NULL DEFAULT '', guardian TEXT NOT NULL DEFAULT '', guardian_phone TEXT NOT NULL DEFAULT '',
 birthday TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '', joined TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT '재원' CHECK(status IN ('재원','휴원','퇴원','상담')),
 memo TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS student_trash (
 student_id INTEGER PRIMARY KEY REFERENCES students(id), deleted_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS classes (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, subject TEXT NOT NULL DEFAULT '', teacher TEXT NOT NULL DEFAULT '',
 schedule TEXT NOT NULL DEFAULT '', room TEXT NOT NULL DEFAULT '', fee INTEGER NOT NULL DEFAULT 0 CHECK(fee>=0),
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)), memo TEXT NOT NULL DEFAULT '',
 fee_sessions INTEGER CHECK(fee_sessions IS NULL OR (typeof(fee_sessions)='integer' AND fee_sessions BETWEEN 1 AND 999))
);
CREATE TABLE IF NOT EXISTS enrollments (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), class_id INTEGER NOT NULL REFERENCES classes(id),
 start TEXT NOT NULL, end TEXT, CHECK(end IS NULL OR end>=start)
);
CREATE TABLE IF NOT EXISTS attendance (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), class_id INTEGER REFERENCES classes(id),
 day TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('출석','지각','결석','조퇴','보강','공결','클리닉')),
 memo TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS attendance_key ON attendance(student_id,ifnull(class_id,0),day);
CREATE TABLE IF NOT EXISTS attendance_fees (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), class_id INTEGER REFERENCES classes(id),
 day TEXT NOT NULL, fee_due INTEGER NOT NULL DEFAULT 0 CHECK(fee_due IN (0,1)),
 fee_paid INTEGER NOT NULL DEFAULT 0 CHECK(fee_paid IN (0,1)), CHECK(fee_due=1 OR fee_paid=1)
);
CREATE UNIQUE INDEX IF NOT EXISTS attendance_fees_key ON attendance_fees(student_id,ifnull(class_id,0),day);
CREATE TABLE IF NOT EXISTS invoices (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), class_id INTEGER REFERENCES classes(id),
 month TEXT NOT NULL, title TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>=0), due TEXT NOT NULL,
 memo TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS invoice_key ON invoices(student_id,ifnull(class_id,0),month);
CREATE TABLE IF NOT EXISTS payments (
 id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES invoices(id), day TEXT NOT NULL,
 amount INTEGER NOT NULL CHECK(amount>0), method TEXT NOT NULL, payer TEXT NOT NULL DEFAULT '', memo TEXT NOT NULL DEFAULT '',
 void_reason TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS consultations (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), day TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('학생 상담','학부모 상담','기타 상담','학생 일지')), counselor TEXT NOT NULL DEFAULT '',
 title TEXT NOT NULL, content TEXT NOT NULL, followup TEXT NOT NULL DEFAULT '', next_date TEXT NOT NULL DEFAULT '',
 done INTEGER NOT NULL DEFAULT 0 CHECK(done IN (0,1)), updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, action TEXT NOT NULL, details TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS consultation_student_day ON consultations(student_id,day);
CREATE INDEX IF NOT EXISTS attendance_day ON attendance(day);
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, must_change INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS login_sessions (
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS login_attempts (
 bucket TEXT PRIMARY KEY, started_at INTEGER NOT NULL, failures INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS student_photos (
 student_id INTEGER PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
 content BLOB NOT NULL, revision TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exams (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, round TEXT NOT NULL DEFAULT '',
 kind TEXT NOT NULL DEFAULT '주간 TEST', subject TEXT NOT NULL DEFAULT '',
 total REAL NOT NULL CHECK(total>0), day TEXT NOT NULL DEFAULT '',
 purpose TEXT NOT NULL DEFAULT '', class_id INTEGER REFERENCES classes(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS exams_identity ON exams(title,round,day,ifnull(class_id,0));
CREATE TABLE IF NOT EXISTS grades (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id),
 exam_id INTEGER NOT NULL REFERENCES exams(id), day TEXT NOT NULL,
 score REAL CHECK(score IS NULL OR score>=0), memo TEXT NOT NULL DEFAULT '', UNIQUE(student_id,exam_id)
);
CREATE INDEX IF NOT EXISTS grades_exam ON grades(exam_id);
CREATE TABLE IF NOT EXISTS exam_papers (
 exam_id INTEGER PRIMARY KEY REFERENCES exams(id) ON DELETE CASCADE,
 filename TEXT NOT NULL, content BLOB NOT NULL, sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS graded_papers (
 grade_id INTEGER PRIMARY KEY REFERENCES grades(id) ON DELETE CASCADE,
 filename TEXT NOT NULL, content BLOB NOT NULL, sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS answer_papers (
 exam_id INTEGER PRIMARY KEY REFERENCES exams(id) ON DELETE CASCADE,
 filename TEXT NOT NULL, content BLOB NOT NULL, sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exam_subjects (
 id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
 name TEXT NOT NULL, total REAL NOT NULL CHECK(total>0), position INTEGER NOT NULL,
 UNIQUE(exam_id,name)
);
CREATE TABLE IF NOT EXISTS subject_scores (
 grade_id INTEGER NOT NULL REFERENCES grades(id) ON DELETE CASCADE,
 subject_id INTEGER NOT NULL REFERENCES exam_subjects(id) ON DELETE CASCADE,
 score REAL CHECK(score IS NULL OR score>=0), memo TEXT NOT NULL DEFAULT '',
 PRIMARY KEY(grade_id,subject_id)
);
CREATE TABLE IF NOT EXISTS lessons (
 id INTEGER PRIMARY KEY, class_id INTEGER NOT NULL REFERENCES classes(id), day TEXT NOT NULL,
 teacher TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, content TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS lessons_class_day ON lessons(class_id,day);
CREATE TABLE IF NOT EXISTS lesson_students (
 lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
 student_id INTEGER NOT NULL REFERENCES students(id), PRIMARY KEY(lesson_id,student_id)
);
CREATE INDEX IF NOT EXISTS lesson_students_student ON lesson_students(student_id);
CREATE TABLE IF NOT EXISTS tuition_plans (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id),
 class_id INTEGER NOT NULL REFERENCES classes(id), start_day TEXT NOT NULL CHECK(start_day>='2026-10-01'),
 UNIQUE(student_id,class_id)
);
CREATE TABLE IF NOT EXISTS tuition_cycles (
 id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES tuition_plans(id),
 sequence INTEGER NOT NULL CHECK(sequence BETWEEN 1 AND 10000),
 fee INTEGER NOT NULL CHECK(fee>0), sessions INTEGER NOT NULL CHECK(sessions BETWEEN 1 AND 999),
 due_day TEXT NOT NULL DEFAULT '' CHECK(due_day='' OR due_day>='2026-10-01'), UNIQUE(plan_id,sequence)
);
CREATE TABLE IF NOT EXISTS tuition_receipts (
 id INTEGER PRIMARY KEY, cycle_id INTEGER NOT NULL REFERENCES tuition_cycles(id),
 day TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0),
 memo TEXT NOT NULL DEFAULT '', void_reason TEXT NOT NULL DEFAULT '',
 request_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS tuition_receipt_cycle ON tuition_receipts(cycle_id);
CREATE TABLE IF NOT EXISTS exam_items (
 id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
 subject_id INTEGER NOT NULL DEFAULT 0, number INTEGER NOT NULL CHECK(number>0),
 kind TEXT NOT NULL CHECK(kind IN ('choice','written')), points REAL NOT NULL CHECK(points>0),
 answer INTEGER CHECK(answer BETWEEN 1 AND 5), unit TEXT NOT NULL, concepts TEXT NOT NULL,
 summary TEXT NOT NULL DEFAULT '', source_id TEXT NOT NULL DEFAULT '', catalog_id TEXT NOT NULL DEFAULT '',
 pages TEXT NOT NULL DEFAULT '[]', rubric TEXT NOT NULL DEFAULT '',
 UNIQUE(exam_id,subject_id,kind,number)
);
CREATE TABLE IF NOT EXISTS item_responses (
 grade_id INTEGER NOT NULL REFERENCES grades(id) ON DELETE CASCADE,
 item_id INTEGER NOT NULL REFERENCES exam_items(id) ON DELETE CASCADE,
 choice TEXT NOT NULL DEFAULT '', result TEXT NOT NULL CHECK(result IN ('correct','wrong','partial','unanswered')),
 earned REAL, memo TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
 PRIMARY KEY(grade_id,item_id)
);
CREATE TABLE IF NOT EXISTS item_scans (
 grade_id INTEGER NOT NULL REFERENCES grades(id) ON DELETE CASCADE, subject_id INTEGER NOT NULL DEFAULT 0,
 filename TEXT NOT NULL, content BLOB NOT NULL, sha256 TEXT NOT NULL,
 PRIMARY KEY(grade_id,subject_id)
);
PRAGMA user_version = 15;
