PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS students (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, school TEXT NOT NULL DEFAULT '', grade TEXT NOT NULL DEFAULT '',
 phone TEXT NOT NULL DEFAULT '', guardian TEXT NOT NULL DEFAULT '', guardian_phone TEXT NOT NULL DEFAULT '',
 birthday TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '', joined TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT '재원' CHECK(status IN ('재원','휴원','퇴원')),
 memo TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS classes (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, subject TEXT NOT NULL DEFAULT '', teacher TEXT NOT NULL DEFAULT '',
 schedule TEXT NOT NULL DEFAULT '', room TEXT NOT NULL DEFAULT '', fee INTEGER NOT NULL DEFAULT 0 CHECK(fee>=0),
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)), memo TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS enrollments (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), class_id INTEGER NOT NULL REFERENCES classes(id),
 start TEXT NOT NULL, end TEXT, CHECK(end IS NULL OR end>=start)
);
CREATE TABLE IF NOT EXISTS attendance (
 id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), class_id INTEGER REFERENCES classes(id),
 day TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('출석','지각','결석','조퇴','보강','공결')),
 memo TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS attendance_key ON attendance(student_id,ifnull(class_id,0),day);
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
 kind TEXT NOT NULL CHECK(kind IN ('학생 상담','학부모 상담','기타 상담')), counselor TEXT NOT NULL DEFAULT '',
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
PRAGMA user_version = 3;
