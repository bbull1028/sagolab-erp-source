"""Insight LAB ERP, served locally or through an HTTPS reverse proxy."""
from __future__ import annotations

import argparse
import calendar
import json
import hashlib
import io
import os
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, abort, g, jsonify, render_template, request, send_file, session
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.wrappers import Response
from auth import install_auth, session_secret
from photos import normalize_photo
from grades import install_grades, exam_analysis
from item_analysis import install_item_analysis
from tuition import install_tuition, tuition_state

ROOT = Path(__file__).resolve().parents[1]
KST = timezone(timedelta(hours=9))
STATUSES = ('출석', '지각', '결석', '조퇴', '보강', '공결', '클리닉')


def today():
    return datetime.now(KST).date().isoformat()


def text(data, key, required=False, limit=500):
    value = data.get(key, '')
    if not isinstance(value, str):
        raise ValueError(f'{key}: 올바른 문자를 입력하세요.')
    value = value.strip()
    if (required and not value) or len(value) > limit:
        raise ValueError(f'{key}: 필수 입력과 최대 {limit:,}자를 확인하세요.')
    return value


def day(value, optional=False):
    if optional and not value:
        return ''
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('날짜를 YYYY-MM-DD 형식으로 입력하세요.')
    date.fromisoformat(value)
    return value


def month(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}', value):
        raise ValueError('청구 월을 YYYY-MM 형식으로 입력하세요.')
    day(value + '-01')
    return value


def number(value, low=0, high=100_000_000):
    if isinstance(value, bool) or not re.fullmatch(r'\d+', str(value)):
        raise ValueError('금액과 번호에는 0 이상의 정수를 입력하세요.')
    value = int(value)
    if not low <= value <= high:
        raise ValueError(f'입력 가능한 범위: {low:,} ~ {high:,}')
    return value


def choice(value, values):
    if value not in values:
        raise ValueError('선택 항목이 올바르지 않습니다.')
    return value


def initialize_schema(conn, database):
    schema = Path(__file__).with_name('schema.sql').read_text(encoding='utf-8')
    previous = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='students'").fetchone()
    if previous and "'상담'" not in previous[0]:
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-status-v4_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('학생 상태 변경 전 백업 무결성 확인에 실패했습니다.')
        os.chmod(backup_path, 0o600)
        conn.execute('PRAGMA foreign_keys=OFF')
        try:
            conn.execute('BEGIN IMMEDIATE')
            extras = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='students' "
                                  "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
            start = schema.index('CREATE TABLE IF NOT EXISTS students (')
            statement = schema[start:schema.index(');', start)+2]
            conn.execute(statement.replace('IF NOT EXISTS students', 'students_status_v4', 1))
            conn.execute('INSERT INTO students_status_v4 SELECT * FROM students')
            conn.execute('DROP TABLE students')
            conn.execute('ALTER TABLE students_status_v4 RENAME TO students')
            for (sql,) in extras:
                conn.execute(sql)
            if conn.execute('PRAGMA foreign_key_check').fetchall():
                raise RuntimeError('학생 상태 변경 중 연결 자료 검증에 실패했습니다.')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute('PRAGMA foreign_keys=ON')
    previous = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='attendance'").fetchone()
    if previous and "'클리닉'" not in previous[0]:
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-attendance-v6_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('출결 항목 변경 전 백업 무결성 확인에 실패했습니다.')
        os.chmod(backup_path, 0o600)
        conn.execute('PRAGMA foreign_keys=OFF')
        try:
            conn.execute('BEGIN IMMEDIATE')
            extras = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='attendance' "
                                  "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
            start = schema.index('CREATE TABLE IF NOT EXISTS attendance (')
            statement = schema[start:schema.index(');', start)+2]
            conn.execute(statement.replace('IF NOT EXISTS attendance', 'attendance_status_v6', 1))
            conn.execute('INSERT INTO attendance_status_v6 SELECT * FROM attendance')
            conn.execute('DROP TABLE attendance')
            conn.execute('ALTER TABLE attendance_status_v6 RENAME TO attendance')
            for (sql,) in extras:
                conn.execute(sql)
            if conn.execute('PRAGMA foreign_key_check').fetchall():
                raise RuntimeError('출결 항목 변경 중 연결 자료 검증에 실패했습니다.')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute('PRAGMA foreign_keys=ON')
    previous = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='consultations'").fetchone()
    if previous and "'학생 일지'" not in previous[0]:
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-journal-v8_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('학생 일지 전환 전 백업 무결성 확인에 실패했습니다.')
        os.chmod(backup_path, 0o600)
        conn.execute('PRAGMA foreign_keys=OFF')
        try:
            conn.execute('BEGIN IMMEDIATE')
            extras = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='consultations' "
                                  "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
            start = schema.index('CREATE TABLE IF NOT EXISTS consultations (')
            statement = schema[start:schema.index(');', start)+2]
            conn.execute(statement.replace('IF NOT EXISTS consultations', 'consultations_journal_v8', 1))
            conn.execute('INSERT INTO consultations_journal_v8 SELECT * FROM consultations')
            conn.execute('DROP TABLE consultations')
            conn.execute('ALTER TABLE consultations_journal_v8 RENAME TO consultations')
            for (sql,) in extras:
                conn.execute(sql)
            if conn.execute('PRAGMA foreign_key_check').fetchall():
                raise RuntimeError('학생 일지 전환 중 연결 자료 검증에 실패했습니다.')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute('PRAGMA foreign_keys=ON')
    columns = {row[1] for row in conn.execute('PRAGMA table_info(classes)')}
    if columns and 'fee_sessions' not in columns:
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-fee-sessions-v9_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('원비 기준 횟수 추가 전 백업 무결성 확인에 실패했습니다.')
        os.chmod(backup_path, 0o600)
        try:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute("ALTER TABLE classes ADD COLUMN fee_sessions INTEGER CHECK(fee_sessions IS NULL OR "
                         "(typeof(fee_sessions)='integer' AND fee_sessions BETWEEN 1 AND 999))")
            if conn.execute('PRAGMA foreign_key_check').fetchall():
                raise RuntimeError('원비 기준 횟수 추가 중 연결 자료 검증에 실패했습니다.')
            conn.execute('PRAGMA user_version=9')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    receipts_schema = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='tuition_receipts'").fetchone()
    if receipts_schema and "CHECK(day>='2026-10-01')" in receipts_schema[0]:
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-receipt-date-v11_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('입금일 제한 변경 전 백업 검증에 실패했습니다.')
        os.chmod(backup_path, 0o600)
        try:
            conn.execute('BEGIN IMMEDIATE')
            extras = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='tuition_receipts' "
                                  "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
            start = schema.index('CREATE TABLE IF NOT EXISTS tuition_receipts (')
            statement = schema[start:schema.index(');', start)+2]
            conn.execute(statement.replace('IF NOT EXISTS tuition_receipts', 'tuition_receipts_v11', 1))
            conn.execute('INSERT INTO tuition_receipts_v11 SELECT * FROM tuition_receipts')
            conn.execute('DROP TABLE tuition_receipts')
            conn.execute('ALTER TABLE tuition_receipts_v11 RENAME TO tuition_receipts')
            for (sql,) in extras:
                conn.execute(sql)
            if conn.execute('PRAGMA foreign_key_check').fetchall():
                raise RuntimeError('입금일 제한 변경 중 연결 자료 검증에 실패했습니다.')
            conn.execute('PRAGMA user_version=11')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    if previous and not conn.execute("SELECT 1 FROM sqlite_master WHERE name='tuition_plans'").fetchone():
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-tuition-v10_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('회차별 원비 전환 전 백업 검증에 실패했습니다.')
        os.chmod(backup_path, 0o600)
    exam_columns = {row[1] for row in conn.execute('PRAGMA table_info(exams)')}
    if exam_columns and 'class_id' not in exam_columns:
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-exam-workflow-v12_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('시험 관리 변경 전 백업 검증에 실패했습니다.')
        os.chmod(backup_path, 0o600)
        conn.execute('PRAGMA foreign_keys=OFF')
        try:
            conn.execute('BEGIN IMMEDIATE')
            extras = conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='exams' "
                                  "AND type IN ('index','trigger') AND sql IS NOT NULL").fetchall()
            start = schema.index('CREATE TABLE IF NOT EXISTS exams (')
            statement = schema[start:schema.index(');', start)+2]
            conn.execute(statement.replace('IF NOT EXISTS exams', 'exams_workflow_v12', 1))
            conn.execute('INSERT INTO exams_workflow_v12(id,title,round,kind,subject,total) '
                         'SELECT id,title,round,kind,subject,total FROM exams')
            conn.execute('DROP TABLE exams')
            conn.execute('ALTER TABLE exams_workflow_v12 RENAME TO exams')
            for (sql,) in extras:
                conn.execute(sql)
            if conn.execute('PRAGMA foreign_key_check').fetchall():
                raise RuntimeError('시험 관리 변경 중 연결 자료 검증에 실패했습니다.')
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute('PRAGMA foreign_keys=ON')
    has_subjects = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='exam_subjects'").fetchone()
    if exam_columns and not has_subjects:
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-subjects-v13_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('시험 과목 추가 전 백업 검증에 실패했습니다.')
        os.chmod(backup_path, 0o600)
    if exam_columns and not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='exam_items'").fetchone():
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-items-v14_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('문항 분석 추가 전 백업 검증에 실패했습니다.')
        os.chmod(backup_path, 0o600)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attendance'").fetchone() and not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attendance_fees'").fetchone():
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        backup_path = folder / f'{database.stem}_pre-attendance-fees-v15_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(backup_path)) as dest:
            conn.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('출석부 수강료 표시 추가 전 백업 검증에 실패했습니다.')
        os.chmod(backup_path, 0o600)
    try:
        conn.executescript('BEGIN IMMEDIATE;\n' + schema)
        if conn.execute('PRAGMA foreign_key_check').fetchall():
            raise RuntimeError('회차별 원비 전환 중 연결 자료 검증에 실패했습니다.')
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def create_app(db_path=None, output_dir=None, config=None):
    app = Flask(__name__)
    database = Path(db_path or os.environ.get('ERP_DATABASE') or ROOT / 'data' / 'academy.sqlite3')
    database.parent.mkdir(parents=True, exist_ok=True)
    prefix = os.environ.get('ERP_URL_PREFIX', '').rstrip('/')
    secure = os.environ.get('ERP_HTTPS') == '1'
    app.config.update(SECRET_KEY=session_secret(database), DATABASE=str(database),
                      OUTPUT_DIR=str(output_dir or os.environ.get('ERP_OUTPUT_DIR') or ROOT / 'outputs' / 'pdf'),
                      MAX_CONTENT_LENGTH=None, SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_NAME='sagolab_erp',
                      SESSION_COOKIE_PATH=prefix or '/', SESSION_COOKIE_SECURE=secure,
                      APPLICATION_ROOT=prefix or '/', HTTPS_MODE=secure,
                      TRUSTED_HOSTS=[os.environ.get('ERP_PUBLIC_HOST', '127.0.0.1'), 'localhost'])
    if config:
        app.config.update(config)
    with closing(sqlite3.connect(database)) as conn:
        initialize_schema(conn, database)

    def db():
        if 'db' not in g:
            g.db = sqlite3.connect(database, timeout=15)
            g.db.row_factory = sqlite3.Row
            g.db.execute('PRAGMA foreign_keys=ON')
        return g.db

    def rows(sql, args=()):
        return [dict(r) for r in db().execute(sql, args)]

    def get(table, ident):
        row = db().execute(f'SELECT * FROM {table} WHERE id=?', (number(ident, 1),)).fetchone()
        if row is None:
            abort(404, description='해당 기록을 찾을 수 없습니다. 목록을 새로 고침하세요.')
        if table == 'students' and request.method != 'GET' and db().execute(
                'SELECT 1 FROM student_trash WHERE student_id=?', (row['id'],)).fetchone():
            abort(409, description='삭제 목록에 있는 학생입니다. 먼저 학생 관리에서 복구하세요.')
        return dict(row)

    def fk(data, key, table, optional=False):
        value = data.get(key)
        if optional and (value is None or value == ''):
            return None
        return get(table, value)['id']

    def write(table, values, ident=None):
        if ident is not None:
            get(table, ident)
            db().execute(f'UPDATE {table} SET '+','.join(f'{k}=?' for k in values)+' WHERE id=?',
                         (*values.values(), ident))
            return ident
        return db().execute(f'INSERT INTO {table} ({",".join(values)}) VALUES ({",".join("?" for _ in values)})',
                            tuple(values.values())).lastrowid

    def balance(invoice_id, excluding=None):
        invoice = get('invoices', invoice_id)
        paid = db().execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE invoice_id=? AND void_reason='' AND id!=?",
                            (invoice_id, excluding or 0)).fetchone()[0]
        return invoice['amount'] - paid

    def backup(label):
        folder = database.parent / 'backups'
        folder.mkdir(exist_ok=True)
        target = folder / f'{database.stem}_{label}.sqlite3'
        with closing(sqlite3.connect(target)) as dest:
            db().backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('백업 무결성 확인에 실패했습니다.')
        return target

    @app.teardown_appcontext
    def close(_error):
        if (conn := g.pop('db', None)) is not None:
            conn.close()

    @app.before_request
    def protect():
        if request.endpoint not in ('save_grade', 'save_exam', 'save_item_scan'):
            request.max_content_length = 2*1024*1024
        if request.routing_exception is not None:
            raise request.routing_exception
        if request.remote_addr not in (None, '127.0.0.1', '::1'):
            abort(403)

    install_auth(app, db)
    install_grades(app, db, get, day, text, number)
    install_item_analysis(app, db, get, number, text)
    install_tuition(app, db, get, day, number, text, today)

    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        return response

    @app.errorhandler(ValueError)
    def invalid(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(sqlite3.IntegrityError)
    def constraint(_error):
        return jsonify(error='같은 클래스명 또는 해당 월의 청구가 이미 있습니다. 기존 기록을 확인하세요.'), 409

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.route('/')
    def index():
        return render_template('index.html')

    @app.get('/health')
    def health():
        return jsonify(application='insight-erp', instance=hashlib.sha256(str(ROOT).encode()).hexdigest()[:16])

    @app.get('/api/state')
    def state():
        session.setdefault('csrf', secrets.token_hex(32))
        with db():
            db().execute('BEGIN')
            data = {table: rows(f'SELECT * FROM {table} ORDER BY id') for table in
                    ('students', 'classes', 'enrollments', 'attendance', 'attendance_fees', 'invoices', 'payments', 'consultations', 'lessons')}
            lesson_members = {}
            for link in rows('SELECT lesson_id,student_id FROM lesson_students ORDER BY lesson_id,student_id'):
                lesson_members.setdefault(link['lesson_id'], []).append(link['student_id'])
            for lesson in data['lessons']:
                lesson['student_ids'] = lesson_members.get(lesson['id'], [])
            revisions = {r['student_id']: r['revision'] for r in rows('SELECT student_id,revision FROM student_photos')}
            for student in data['students']:
                student['photo_revision'] = revisions.get(student['id'], '')
            data['exams'] = rows('''SELECT e.*, COALESCE(p.filename,'') AS paper_name,
                length(p.content) AS paper_size, COALESCE(s.entries,0) AS entries,
                COALESCE(s.graded_count,0) AS graded_count, s.average,
                COALESCE(a.filename,'') AS answer_name,length(a.content) AS answer_size
                FROM exams e LEFT JOIN exam_papers p ON p.exam_id=e.id
                LEFT JOIN answer_papers a ON a.exam_id=e.id
                LEFT JOIN (SELECT exam_id,COUNT(*) AS entries,COUNT(score) AS graded_count,
                    AVG(score) AS average FROM grades GROUP BY exam_id) s ON s.exam_id=e.id ORDER BY e.id DESC''')
            data['grades'] = rows('''SELECT g.*,COALESCE(p.filename,'') AS paper_name,length(p.content) AS paper_size
                FROM grades g LEFT JOIN graded_papers p ON p.grade_id=g.id ORDER BY g.day DESC,g.id DESC''')
            data['subject_scores'] = rows('SELECT * FROM subject_scores')
            subjects = rows('SELECT * FROM exam_subjects ORDER BY position,id')
            for exam in data['exams']:
                exam['analysis'] = exam_analysis([g['score'] for g in data['grades'] if g['exam_id']==exam['id']],exam['total'])
                exam['subjects'] = [dict(id=0,name=exam['subject'] or '과목 1',total=exam['total'],analysis=exam['analysis'])]
                records = [g for g in data['grades'] if g['exam_id']==exam['id']]
                for subject in subjects:
                    if subject['exam_id'] != exam['id']: continue
                    values = {r['grade_id']:r['score'] for r in data['subject_scores'] if r['subject_id']==subject['id']}
                    subject['analysis'] = exam_analysis([values.get(g['id']) for g in records],subject['total'])
                    exam['subjects'].append(subject)
            data['tuition'] = tuition_state(db(),today(),data)
            deleted = {r['student_id']: r['deleted_at'] for r in rows('SELECT * FROM student_trash')}
            data['deleted_students'] = sorted(
                [dict(s, deleted_at=deleted[s['id']]) for s in data['students'] if s['id'] in deleted],
                key=lambda s: s['deleted_at'], reverse=True)
            if deleted:
                data['students'] = [s for s in data['students'] if s['id'] not in deleted]
                for key in ('enrollments', 'consultations'):
                    data[key] = [r for r in data[key] if r['student_id'] not in deleted]
                for lesson in data['lessons']:
                    lesson['student_ids'] = [sid for sid in lesson['student_ids'] if sid not in deleted]
                # Keep actual receipts and exam results in historical totals.
                data['tuition']['accounts'] = [a for a in data['tuition']['accounts'] if a['student_id'] not in deleted]
        return jsonify(**data, csrf=session['csrf'], today=today(), version='1.0.0',
                       database=str(database), output_dir=app.config['OUTPUT_DIR'])

    @app.get('/api/students/<int:ident>/photo')
    def student_photo(ident):
        photo = db().execute('SELECT content FROM student_photos WHERE student_id=?', (ident,)).fetchone()
        if photo is None:
            abort(404, description='등록된 사진이 없습니다.')
        return send_file(io.BytesIO(photo['content']), mimetype='image/jpeg', download_name='student.jpg')

    @app.post('/api/backup')
    def make_backup():
        target = backup(datetime.now(KST).strftime('%Y%m%d_%H%M%S_%f'))
        return jsonify(message='백업을 저장하고 무결성을 확인했습니다.', path=str(target))

    @app.post('/api/students/<int:ident>/restore')
    def restore_student(ident):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError('복구할 학생을 확인하세요.')
        stamp = text(data, 'deleted_at', True, 64)
        with db():
            db().execute('BEGIN IMMEDIATE')
            restored = db().execute('DELETE FROM student_trash WHERE student_id=? AND deleted_at=?', (ident, stamp))
            if not restored.rowcount:
                abort(409, description='삭제 목록이 변경되었습니다. 새로고침 후 확인하세요.')
            db().execute('INSERT INTO audit(action,details) VALUES (?,?)',
                         ('RESTORE students', json.dumps({'id': ident, 'deleted_at': stamp})))
        return jsonify(ok=True, id=ident)

    @app.post('/api/<entity>')
    @app.put('/api/<entity>/<int:ident>')
    @app.delete('/api/<entity>/<int:ident>')
    def mutate(entity, ident=None):
        if entity not in ('students', 'classes', 'enrollments', 'attendance', 'invoices', 'payments', 'consultations', 'billing', 'lessons'):
            abort(404)
        if entity=='billing' and request.method!='POST' or entity=='attendance' and request.method=='PUT':
            abort(405)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError('저장할 내용을 확인하세요.')
        photo_content = None
        if entity == 'students' and request.method != 'DELETE' and data.get('photo') is not None:
            photo_content = normalize_photo(data['photo'])
        with db():
            db().execute('BEGIN IMMEDIATE')
            if request.method == 'DELETE':
                old = get(entity, ident)
                if entity == 'classes':
                    used = any(db().execute(f'SELECT 1 FROM {t} WHERE class_id=? LIMIT 1',(ident,)).fetchone()
                               for t in ('enrollments','attendance','attendance_fees','invoices','lessons','tuition_plans','exams'))
                    if used:
                        write('classes', {'active': 0}, ident)
                    else:
                        db().execute('DELETE FROM classes WHERE id=?',(ident,))
                elif entity == 'students':
                    db().execute('INSERT INTO student_trash(student_id,deleted_at) VALUES (?,?)',
                                 (ident, datetime.now(KST).isoformat(timespec='microseconds')))
                elif entity == 'payments':
                    if old['void_reason']:
                        raise ValueError('이미 취소된 입금입니다.')
                    write('payments', {'void_reason': text(data,'reason',True)}, ident)
                elif entity == 'invoices':
                    if db().execute('SELECT 1 FROM payments WHERE invoice_id=?',(ident,)).fetchone():
                        raise ValueError('입금 이력이 있는 청구는 삭제할 수 없습니다. 금액을 수정하세요.')
                    db().execute('DELETE FROM invoices WHERE id=?',(ident,))
                elif entity in ('attendance', 'consultations', 'lessons'):
                    if entity == 'lessons':
                        old['student_ids'] = [r[0] for r in db().execute('SELECT student_id FROM lesson_students WHERE lesson_id=? ORDER BY student_id', (ident,))]
                    db().execute(f'DELETE FROM {entity} WHERE id=?',(ident,))
                else:
                    raise ValueError('수강 종료일을 입력하여 종료하세요.')
                audit_data = {'id': ident, 'before': old, 'input': data}
            else:
                audit_data = {'id': ident, 'input': data}
                if entity == 'students':
                    values = {k: text(data,k, k=='name', 3000 if k=='memo' else 200) for k in
                              ('name','school','grade','phone','guardian','guardian_phone','address','memo')}
                    values.update(birthday=day(data.get('birthday',''),True), joined=day(data.get('joined')),
                                  status=choice(data.get('status'), ('재원','휴원','퇴원','상담')))
                    ident = write(entity, values, ident)
                    if 'photo' in data:
                        if photo_content is None:
                            db().execute('DELETE FROM student_photos WHERE student_id=?', (ident,))
                        else:
                            db().execute('INSERT INTO student_photos(student_id,content,revision) VALUES (?,?,?) '
                                         'ON CONFLICT(student_id) DO UPDATE SET content=excluded.content,revision=excluded.revision',
                                         (ident, photo_content, hashlib.sha256(photo_content).hexdigest()))
                        audit_data['input'] = {**data, 'photo': '사진 저장' if photo_content else '사진 삭제'}
                elif entity == 'classes':
                    values = {k:text(data,k,k=='name',3000 if k=='memo' else 150) for k in
                              ('name','subject','teacher','schedule','room','memo')}
                    values.update(fee=number(data.get('fee')),active=number(data.get('active',1),0,1))
                    if 'fee_sessions' in data:
                        value = data['fee_sessions']
                        values['fee_sessions'] = None if value is None or value == '' else number(value,1,999)
                    ident = write(entity,values,ident)
                elif entity == 'enrollments':
                    sid, cid = fk(data,'student_id','students'), fk(data,'class_id','classes')
                    start, end = day(data.get('start')), day(data.get('end',''),True) or None
                    if end and end < start:
                        raise ValueError('종료일은 시작일 이후여야 합니다.')
                    if ident and (get(entity,ident)['student_id']!=sid or get(entity,ident)['class_id']!=cid):
                        raise ValueError('수강 학생과 클래스는 변경할 수 없습니다.')
                    if not ident and (not get('classes',cid)['active'] or get('students',sid)['status']!='재원'):
                        raise ValueError('재원생과 운영 중인 클래스만 수강 등록할 수 있습니다.')
                    if db().execute('SELECT 1 FROM enrollments WHERE student_id=? AND class_id=? AND id!=? AND start<=? AND COALESCE(end,?)>=?',
                                    (sid,cid,ident or 0,end or '9999-12-31','9999-12-31',start)).fetchone():
                        raise ValueError('이미 등록된 수강 기간과 겹칩니다.')
                    ident=write(entity,dict(student_id=sid,class_id=cid,start=start,end=end),ident)
                elif entity == 'attendance':
                    entries=data.get('entries')
                    if not isinstance(entries,list) or not 1<=len(entries)<=2000:
                        raise ValueError('출결을 입력할 학생을 선택하세요.')
                    for entry in entries:
                        if not isinstance(entry,dict):
                            raise ValueError('출결 입력 형식을 확인하세요.')
                        sid=fk(entry,'student_id','students'); cid=fk(entry,'class_id','classes',True)
                        when=day(entry.get('day')); status=entry.get('status','')
                        previous=db().execute('SELECT id FROM attendance WHERE student_id=? AND class_id IS ? AND day=?',(sid,cid,when)).fetchone()
                        fee=db().execute('SELECT * FROM attendance_fees WHERE student_id=? AND class_id IS ? AND day=?',(sid,cid,when)).fetchone()
                        if cid and not previous and not fee and not db().execute('SELECT 1 FROM enrollments WHERE student_id=? AND class_id=?',(sid,cid)).fetchone():
                            raise ValueError('클래스에 배정되지 않은 학생입니다. 클래스 관리에서 학생을 배정하세요.')
                        if 'status' in entry:
                            if not status:
                                if previous: db().execute('DELETE FROM attendance WHERE id=?',(previous[0],))
                            else:
                                write(entity,dict(student_id=sid,class_id=cid,day=when,status=choice(status,STATUSES),memo=text(entry,'memo',False,1000)),previous[0] if previous else None)
                        changes={}
                        for key in ('fee_due','fee_paid'):
                            if key in entry:
                                if type(entry[key]) not in (bool,int) or entry[key] not in (0,1):
                                    raise ValueError('수강료 발생·납부 표시를 확인하세요.')
                                changes[key]=int(entry[key])
                        if changes:
                            flags={key:fee[key] if fee else 0 for key in ('fee_due','fee_paid')}
                            flags.update(changes)
                            if any(flags.values()):
                                write('attendance_fees',dict(student_id=sid,class_id=cid,day=when,**flags),fee['id'] if fee else None)
                            elif fee:
                                db().execute('DELETE FROM attendance_fees WHERE id=?',(fee['id'],))
                elif entity in ('invoices','billing'):
                    mon=month(data.get('month')); due=day(data.get('due'))
                    cid=fk(data,'class_id','classes',entity=='invoices')
                    if entity=='billing':
                        if ident: abort(405)
                        cls=get('classes',cid)
                        if not cls['active']: raise ValueError('종료된 클래스입니다.')
                        last=f'{mon}-{calendar.monthrange(int(mon[:4]),int(mon[5:]))[1]:02}'
                        members=rows("SELECT DISTINCT s.id FROM students s JOIN enrollments e ON e.student_id=s.id "
                                     "WHERE s.status='재원' AND s.id NOT IN (SELECT student_id FROM student_trash) "
                                     "AND e.class_id=? AND e.start<=? AND (e.end IS NULL OR e.end>=?)",(cid,last,mon+'-01'))
                        count=0
                        for s in members:
                            if not db().execute('SELECT 1 FROM invoices WHERE student_id=? AND class_id=? AND month=?',(s['id'],cid,mon)).fetchone():
                                write('invoices',dict(student_id=s['id'],class_id=cid,month=mon,title=cls['name']+' 수강료',amount=cls['fee'],due=due,memo=''))
                                count+=1
                        audit_data['created']=count
                    else:
                        sid=fk(data,'student_id','students'); amount=number(data.get('amount'))
                        if ident:
                            old=get(entity,ident)
                            if old['student_id']!=sid or old['class_id']!=cid or old['month']!=mon:
                                raise ValueError('청구의 학생·클래스·월은 변경할 수 없습니다. 잘못된 청구를 삭제하고 다시 등록하세요.')
                            if amount < old['amount']-balance(ident):
                                raise ValueError('청구액은 취소되지 않은 입금 합계보다 작을 수 없습니다.')
                        ident=write(entity,dict(student_id=sid,class_id=cid,month=mon,title=text(data,'title',True,150),amount=amount,due=due,memo=text(data,'memo',False,1000)),ident)
                elif entity=='payments':
                    iid=fk(data,'invoice_id','invoices'); amount=number(data.get('amount'),1)
                    when=day(data.get('day'))
                    if when>today(): raise ValueError('실제 입금일은 미래 날짜일 수 없습니다.')
                    if ident:
                        old=get(entity,ident)
                        if old['void_reason'] or old['invoice_id']!=iid:
                            raise ValueError('취소된 입금 또는 다른 청구로 변경할 수 없습니다.')
                    if amount>balance(iid,ident): raise ValueError('입금액이 남은 청구액을 초과합니다.')
                    ident=write(entity,dict(invoice_id=iid,day=when,amount=amount,method=choice(data.get('method'),('계좌이체','카드','현금','기타')),payer=text(data,'payer',False,150),memo=text(data,'memo',False,1000)),ident)
                elif entity=='lessons':
                    cid = fk(data, 'class_id', 'classes')
                    if ident and get(entity, ident)['class_id'] != cid:
                        raise ValueError('강의 기록의 클래스는 변경할 수 없습니다. 해당 클래스에 새로 등록하세요.')
                    previous_members = {r[0] for r in db().execute('SELECT student_id FROM lesson_students WHERE lesson_id=?', (ident,))} if ident else set()
                    deleted = {r[0] for r in db().execute('SELECT student_id FROM student_trash')}
                    assigned = {r[0] for r in db().execute('SELECT student_id FROM enrollments WHERE class_id=?', (cid,))} - deleted
                    members = data.get('student_ids', sorted(previous_members if ident else assigned))
                    if not isinstance(members, list) or len(members) > 2000:
                        raise ValueError('강의에 연결할 학생 목록을 확인하세요.')
                    members = [number(sid, 1) for sid in members]
                    if len(set(members)) != len(members) or not set(members) <= assigned | previous_members:
                        raise ValueError('클래스에 배정된 학생을 중복 없이 선택하세요. 먼저 수강생 관리에서 배정할 수 있습니다.')
                    members.extend((previous_members & deleted) - set(members))
                    values = dict(class_id=cid, day=day(data.get('day')), teacher=text(data,'teacher',False,150),
                                  title=text(data,'title',True,200), content=text(data,'content',True,20000),
                                  updated_at=datetime.now(KST).isoformat())
                    ident = write(entity, values, ident)
                    db().execute('DELETE FROM lesson_students WHERE lesson_id=?', (ident,))
                    db().executemany('INSERT INTO lesson_students(lesson_id,student_id) VALUES(?,?)', [(ident,sid) for sid in members])
                    audit_data['id'] = ident
                    audit_data['student_ids'] = members
                elif entity=='consultations':
                    sid=fk(data,'student_id','students')
                    old = get(entity,ident) if ident else {}
                    if old and old['student_id']!=sid: raise ValueError('일지의 학생은 변경할 수 없습니다.')
                    record = {**old, **data}
                    kind = choice(record.get('kind','학생 일지'),('학생 상담','학부모 상담','기타 상담','학생 일지'))
                    when = old['day'] if old else today()
                    if kind!='학생 일지': when=day(record.get('day',when))
                    next_date=day(record.get('next_date',''),True)
                    if next_date and next_date<when: raise ValueError('후속 상담일은 상담일 이후여야 합니다.')
                    ident=write(entity,dict(student_id=sid,day=when,kind=kind,counselor=text(record,'counselor',False,150),title=text(record,'title',kind!='학생 일지',200),content=text(record,'content',True,20000),followup=text(record,'followup',False,10000),next_date=next_date,done=number(record.get('done',0),0,1),updated_at=datetime.now(KST).isoformat()),ident)
            db().execute('INSERT INTO audit(action,details) VALUES (?,?)',
                         (f'{request.method} {entity}',json.dumps(audit_data,ensure_ascii=False)))
        return jsonify(ok=True,id=ident,message=f'{audit_data["created"]}건의 새 청구를 만들었습니다. 기존 청구는 유지됩니다.' if 'created' in audit_data else '저장했습니다.')

    @app.get('/api/pdf/monthly')
    def monthly_pdf():
        from monthly_report import load_month, make_monthly_report, selected_sections
        mon = month(request.args.get('month', today()[:7]))
        sections = selected_sections(request.args.get('sections'))
        if not request.args.get('student_id'):
            raise ValueError('학생을 선택하세요.')
        with db():
            db().execute('BEGIN')
            student = get('students', request.args['student_id'])
            data = load_month(db(), student['id'], mon)
        path = make_monthly_report(data, student, mon, sections, Path(app.config['OUTPUT_DIR']))
        return send_file(path, as_attachment=True, download_name=path.name, mimetype='application/pdf')

    @app.get('/api/pdf/<kind>')
    def pdf(kind):
        from reports import make_report
        if kind not in ('attendance','student','consultations','tuition','roster'):
            abort(404)
        mon=month(request.args.get('month',today()[:7]))
        sid=request.args.get('student_id'); cid=request.args.get('class_id')
        student=get('students',sid) if sid else None
        cls=get('classes',cid) if cid else None
        if kind in ('student','consultations') and not student:
            raise ValueError('학생을 선택하세요.')
        with db():
            db().execute('BEGIN')
            data={t:rows(f'SELECT * FROM {t}') for t in ('students','classes','enrollments','attendance','attendance_fees','invoices','payments','consultations')}
            if kind in ('roster', 'attendance'):
                deleted = {r[0] for r in db().execute('SELECT student_id FROM student_trash')}
                data['students'] = [s for s in data['students'] if s['id'] not in deleted]
                for key in ('enrollments', 'attendance', 'attendance_fees'):
                    data[key] = [r for r in data.get(key, []) if r['student_id'] not in deleted]
        path=make_report(kind,data,mon,student,cls,Path(app.config['OUTPUT_DIR']),request.args.get('blank')=='1')
        return send_file(path,as_attachment=True,download_name=path.name,mimetype='application/pdf')

    with app.app_context():
        daily=database.parent/'backups'/f'{database.stem}_daily_{today()}.sqlite3'
        if not daily.exists(): backup('daily_'+today())
    if app.config['HTTPS_MODE']:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1, x_host=0, x_port=0, x_prefix=0)
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8768)
    args=parser.parse_args()
    app=create_app()
    prefix=app.config['APPLICATION_ROOT'].rstrip('/')
    application=DispatcherMiddleware(Response('Not found', status=404), {prefix: app}) if prefix else app
    from waitress import serve
    print(f'Insight LAB ERP: http://127.0.0.1:{args.port}',flush=True)
    serve(application,host='127.0.0.1',port=args.port,threads=4,max_request_body_size=sys.maxsize)
