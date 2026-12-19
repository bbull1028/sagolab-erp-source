"""Administrator authentication shared by local and HTTPS deployments."""
import hashlib
import hmac
import re
import secrets
import time
from datetime import timedelta
from pathlib import Path

from flask import abort, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

SESSION_SECONDS = 8 * 60 * 60
LOGIN_WINDOW = 15 * 60
LOGIN_LIMIT = 10


def session_secret(database):
    path = Path(database).parent / 'session.key'
    try:
        with path.open('x', encoding='ascii') as stream:
            stream.write(secrets.token_hex(32))
        path.chmod(0o600)
    except FileExistsError:
        pass
    return path.read_text(encoding='ascii').strip()


def validate_password(password):
    if not isinstance(password, str) or not 10 <= len(password) <= 128:
        raise ValueError('비밀번호는 10~128자로 입력하세요.')


def set_user(conn, username, password, *, must_change=False):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{3,40}', username):
        raise ValueError('아이디는 영문·숫자·밑줄·점·하이픈 3~40자로 입력하세요.')
    validate_password(password)
    with conn:
        existing = conn.execute('SELECT username FROM users WHERE username<>?', (username,)).fetchone()
        if existing:
            raise ValueError('현재 버전은 관리자 계정 하나만 사용합니다. 기존 계정을 사용하세요.')
        conn.execute('INSERT INTO users(username,password_hash,must_change) VALUES (?,?,?) '
                     'ON CONFLICT(username) DO UPDATE SET password_hash=excluded.password_hash, '
                     'must_change=excluded.must_change',
                     (username, generate_password_hash(password), int(must_change)))
        conn.execute('DELETE FROM login_sessions WHERE user_id=(SELECT id FROM users WHERE username=?)', (username,))


def install_auth(app, db):
    app.config.update(PERMANENT_SESSION_LIFETIME=timedelta(seconds=SESSION_SECONDS),
                      SESSION_REFRESH_EACH_REQUEST=False)
    dummy_hash = generate_password_hash(secrets.token_urlsafe(32))

    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()

    def signed_in():
        token = session.get('login_id', '')
        if not token:
            return None
        return db().execute('SELECT u.id,u.username,u.must_change FROM users u JOIN login_sessions s '
                            'ON s.user_id=u.id WHERE s.token_hash=? AND s.expires_at>?',
                            (digest(token), int(time.time()))).fetchone()

    def establish(user_id):
        session.clear()
        session.permanent = True
        session['csrf'] = secrets.token_hex(32)
        session['login_id'] = secrets.token_urlsafe(32)
        db().execute('INSERT INTO login_sessions(token_hash,user_id,expires_at) VALUES (?,?,?)',
                     (digest(session['login_id']), user_id, int(time.time()) + SESSION_SECONDS))

    @app.before_request
    def authenticate():
        g.user = signed_in() if request.endpoint not in ('static', 'health') else None
        if request.endpoint not in ('static', 'health', 'login'):
            if g.user is None:
                if request.path.startswith('/api/'):
                    abort(401, description='로그인이 필요합니다. 다시 로그인하세요.')
                return redirect(url_for('login'))
            if g.user['must_change'] and request.endpoint not in ('password', 'logout'):
                if request.path.startswith('/api/'):
                    abort(403, description='먼저 임시 비밀번호를 변경하세요.')
                return redirect(url_for('password'))
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            token = request.headers.get('X-CSRF-Token', '') or request.form.get('csrf', '')
            if not token or not secrets.compare_digest(token, session.get('csrf', '')):
                abort(403, description='화면을 새로 고침한 뒤 다시 시도하세요.')

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if g.user is not None:
            return redirect(url_for('password' if g.user['must_change'] else 'index'))
        session.setdefault('csrf', secrets.token_hex(32))
        error, status = '', 200
        if request.method == 'POST':
            username = request.form.get('username', '').strip()
            password_value = request.form.get('password', '')
            ip = request.headers.get('X-Real-IP', '') if app.config['HTTPS_MODE'] else request.remote_addr
            bucket = hmac.new(app.secret_key.encode(), (ip or 'unknown').encode(), hashlib.sha256).hexdigest()
            now = int(time.time())
            with db():
                db().execute('BEGIN IMMEDIATE')
                db().execute('DELETE FROM login_attempts WHERE started_at<=?', (now - LOGIN_WINDOW,))
                db().execute('DELETE FROM login_sessions WHERE expires_at<=?', (now,))
                attempt = db().execute('SELECT failures FROM login_attempts WHERE bucket=?', (bucket,)).fetchone()
                if attempt and attempt['failures'] >= LOGIN_LIMIT:
                    error, status = '로그인 시도가 많습니다. 15분 뒤 다시 시도하세요.', 429
                else:
                    user = db().execute('SELECT * FROM users WHERE username=?', (username[:40],)).fetchone()
                    valid = check_password_hash(user['password_hash'] if user else dummy_hash, password_value[:128])
                    if user and valid and len(username) <= 40 and len(password_value) <= 128:
                        db().execute('DELETE FROM login_attempts WHERE bucket=?', (bucket,))
                        establish(user['id'])
                        return redirect(url_for('password' if user['must_change'] else 'index'))
                    db().execute('INSERT INTO login_attempts(bucket,started_at,failures) VALUES (?,?,1) '
                                 'ON CONFLICT(bucket) DO UPDATE SET failures=failures+1', (bucket, now))
                    error, status = '아이디 또는 비밀번호를 확인하세요.', 401
        return render_template('login.html', error=error, mode='login'), status

    @app.post('/logout')
    def logout():
        with db():
            db().execute('DELETE FROM login_sessions WHERE token_hash=?', (digest(session.get('login_id', '')),))
        session.clear()
        return redirect(url_for('login'))

    @app.route('/account/password', methods=['GET', 'POST'])
    def password():
        error, status = '', 200
        if request.method == 'POST':
            old = request.form.get('current_password', '')
            new = request.form.get('new_password', '')
            try:
                validate_password(new)
                if new != request.form.get('confirm_password', ''):
                    raise ValueError('새 비밀번호가 서로 일치하지 않습니다.')
                if new == old:
                    raise ValueError('현재 비밀번호와 다른 비밀번호를 입력하세요.')
                with db():
                    db().execute('BEGIN IMMEDIATE')
                    user = db().execute('SELECT password_hash FROM users WHERE id=?', (g.user['id'],)).fetchone()
                    if len(old) > 128 or not check_password_hash(user['password_hash'], old):
                        raise ValueError('현재 비밀번호를 확인하세요.')
                    db().execute('UPDATE users SET password_hash=?,must_change=0 WHERE id=?',
                                 (generate_password_hash(new), g.user['id']))
                    db().execute('DELETE FROM login_sessions WHERE user_id=?', (g.user['id'],))
                    establish(g.user['id'])
                return redirect(url_for('index'))
            except ValueError as exc:
                error, status = str(exc), 400
        return render_template('login.html', error=error, mode='password'), status
