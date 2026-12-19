"""Exam workflow, participants, scores, analysis and PDF papers."""
import hashlib
import io
import json
import re
import statistics
from decimal import Decimal

from flask import abort, jsonify, request, send_file
from pypdf import PdfReader

def exam_analysis(values, total):
    scores = [value for value in values if value is not None]
    bins = [0]*10
    for value in scores:
        bins[min(9,int(value/total*10))] += 1
    return dict(count=len(scores),pending=len(values)-len(scores),bins=bins,
                average=statistics.mean(scores) if scores else None,
                median=statistics.median(scores) if scores else None,
                stddev=statistics.pstdev(scores) if scores else None,
                minimum=min(scores) if scores else None,maximum=max(scores) if scores else None)


def points(value, optional=False):
    if optional and value in ('', None):
        return None
    value = str(value)
    if not re.fullmatch(r'\d{1,6}(?:\.\d{1,2})?', value):
        raise ValueError('점수는 0 이상의 숫자와 소수 둘째 자리까지 입력하세요.')
    return float(Decimal(value))


def read_paper(field):
    upload = request.files.get(field)
    if not upload or not upload.filename:
        return None
    filename = upload.filename.replace('\\', '/').rsplit('/', 1)[-1].strip()
    if not filename.lower().endswith('.pdf') or len(filename) > 200 or any(ord(c) < 32 for c in filename):
        raise ValueError('시험지는 PDF 파일로 올려 주세요. 파일명은 200자 이내로 입력하세요.')
    content = upload.read()
    if not content.startswith(b'%PDF-'):
        raise ValueError('올바른 PDF 파일이 아닙니다.')
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise ValueError('비밀번호가 없는 PDF로 올려 주세요.')
        if not 1 <= len(reader.pages) <= 2000:
            raise ValueError('PDF는 1~2,000쪽까지 올릴 수 있습니다.')
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('PDF를 읽을 수 없습니다. 파일이 손상되지 않았는지 확인하세요.') from exc
    return filename, content, hashlib.sha256(content).hexdigest()


def install_grades(app, db, get, day, text, number):
    def save_paper(table, key, ident, paper, remove=False):
        if paper:
            db().execute(f'INSERT INTO {table}({key},filename,content,sha256) VALUES(?,?,?,?) '
                         f'ON CONFLICT({key}) DO UPDATE SET filename=excluded.filename,content=excluded.content,sha256=excluded.sha256',
                         (ident, *paper))
        elif remove:
            db().execute(f'DELETE FROM {table} WHERE {key}=?', (ident,))

    def exam_values(data, previous=None):
        previous = previous or {}
        total = points(data.get('total', '100'))
        if total <= 0:
            raise ValueError('만점은 0보다 커야 합니다.')
        cid = data.get('class_id',previous.get('class_id'))
        cid = get('classes',number(cid,1))['id'] if cid else None
        when = data.get('day',previous.get('day',''))
        when = day(when) if when else ''
        return dict(title=text(data, 'title', True, 200), round=text(data, 'round', False, 100),
                    kind=text(data, 'kind', False, 100) or '주간 TEST', subject=text(data, 'subject', False, 100), total=total,
                    day=when,purpose=text(data,'purpose',False,2000) if 'purpose' in data else previous.get('purpose',''),class_id=cid)

    def write_exam(values, ident=None):
        duplicate = db().execute('SELECT id FROM exams WHERE title=? AND round=? AND day=? AND class_id IS ? AND id!=?',
                                 (values['title'], values['round'], values['day'],values['class_id'],ident or 0)).fetchone()
        if duplicate:
            raise ValueError('같은 클래스·날짜·시험명·회차의 시험이 있습니다. 기존 시험을 선택하세요.')
        if ident:
            previous=get('exams', ident)
            if previous['class_id']!=values['class_id']:
                participants=[r[0] for r in db().execute('SELECT student_id FROM grades WHERE exam_id=?',(ident,))]
                if participants and previous['class_id'] is not None:
                    raise ValueError('응시학생이 등록된 시험은 클래스를 변경할 수 없습니다. 다른 시험으로 등록하세요.')
                if participants and any(not eligible(sid,values['class_id']) for sid in participants):
                    raise ValueError('기존 응시학생이 모두 배정된 클래스를 선택하세요.')
            highest = db().execute('SELECT MAX(score) FROM grades WHERE exam_id=?', (ident,)).fetchone()[0]
            if highest is not None and values['total'] < highest:
                raise ValueError('이미 입력된 학생 점수보다 만점을 낮출 수 없습니다.')
            if previous['day'] and values['day']!=previous['day']:
                db().execute('UPDATE grades SET day=? WHERE exam_id=? AND day=?',(values['day'],ident,previous['day']))
            db().execute('UPDATE exams SET '+','.join(k+'=?' for k in values)+' WHERE id=?', (*values.values(), ident))
            return ident
        return db().execute('INSERT INTO exams('+','.join(values)+') VALUES('+','.join('?' for _ in values)+')', tuple(values.values())).lastrowid

    def eligible(sid,cid):
        return cid is not None and db().execute('SELECT 1 FROM enrollments WHERE student_id=? AND class_id=?',(sid,cid)).fetchone()

    def json_body():
        data=request.get_json(silent=True)
        if not isinstance(data,dict): raise ValueError('저장할 내용을 확인하세요.')
        return data

    def audit(action, detail):
        db().execute('INSERT INTO audit(action,details) VALUES(?,?)', (action, json.dumps(detail, ensure_ascii=False)))

    def subject_for(exam, ident):
        sid = number(ident,0)
        if sid == 0:
            return dict(id=0,name=exam['subject'] or '과목 1',total=exam['total'])
        subject = get('exam_subjects',sid)
        if subject['exam_id'] != exam['id']:
            raise ValueError('해당 시험의 과목을 선택하세요.')
        return subject

    def subject_config(data):
        if 'subjects' not in data: return None
        try: items=json.loads(data['subjects'])
        except (ValueError,TypeError): raise ValueError('시험 과목 목록을 확인하세요.')
        if not isinstance(items,list) or not 1 <= len(items) <= 100:
            raise ValueError('시험 과목은 1개 이상 입력하세요. 한 시험에 최대 100개까지 등록할 수 있습니다.')
        result=[]; names=set(); ids=set()
        for i,item in enumerate(items):
            if not isinstance(item,dict): raise ValueError('시험 과목을 확인하세요.')
            sid=number(item['id'],0) if item.get('id') is not None else None
            name=text(item,'name',True,100);total=points(item.get('total'))
            if total<=0: raise ValueError('과목 만점은 0보다 커야 합니다.')
            if (i==0 and sid!=0) or (i>0 and sid==0): raise ValueError('첫 과목을 확인하세요.')
            if name.casefold() in names or (sid is not None and sid in ids):
                raise ValueError('과목 이름이나 과목이 중복되었습니다.')
            names.add(name.casefold());ids.add(sid)
            result.append(dict(id=sid,name=name,total=total))
        return result

    def save_subjects(eid,items):
        existing={r['id']:dict(r) for r in db().execute('SELECT * FROM exam_subjects WHERE exam_id=?',(eid,))}
        retained={x['id'] for x in items[1:] if x['id'] is not None}
        if not retained.issubset(existing): raise ValueError('해당 시험의 과목을 확인하세요.')
        for sid in existing.keys()-retained:
            if db().execute('SELECT 1 FROM exam_items WHERE subject_id=?',(sid,)).fetchone() or db().execute('SELECT 1 FROM item_scans WHERE subject_id=?',(sid,)).fetchone():
                raise ValueError('문항 또는 OMR이 있는 과목은 삭제할 수 없습니다.')
            if db().execute("SELECT 1 FROM subject_scores WHERE subject_id=? AND (score IS NOT NULL OR memo!='')",(sid,)).fetchone():
                raise ValueError('점수나 코멘트가 있는 과목은 삭제할 수 없습니다. 기록을 먼저 확인하세요.')
            db().execute('DELETE FROM exam_subjects WHERE id=?',(sid,))
        # Temporarily reserve unique names so renaming two existing subjects is atomic.
        for sid in retained:
            db().execute('UPDATE exam_subjects SET name=? WHERE id=?',('\x00'+str(sid),sid))
        for position,item in enumerate(items[1:],1):
            if item['id'] is not None:
                highest=db().execute('SELECT MAX(score) FROM subject_scores WHERE subject_id=?',(item['id'],)).fetchone()[0]
                if highest is not None and highest>item['total']:
                    raise ValueError('입력된 점수보다 과목 만점을 낮출 수 없습니다.')
                db().execute('UPDATE exam_subjects SET name=?,total=?,position=? WHERE id=?',
                             (item['name'],item['total'],position,item['id']))
            else:
                db().execute('INSERT INTO exam_subjects(exam_id,name,total,position) VALUES(?,?,?,?)',
                             (eid,item['name'],item['total'],position))

    @app.post('/api/exams')
    @app.put('/api/exams/<int:ident>')
    def save_exam(ident=None):
        data = request.form.to_dict()
        subjects=subject_config(data)
        if subjects:
            data['subject']=subjects[0]['name'];data['total']=subjects[0]['total']
        paper,answer = read_paper('blank_pdf'),read_paper('answer_pdf')
        with db():
            db().execute('BEGIN IMMEDIATE')
            values=exam_values(data,get('exams',ident) if ident else None)
            if not ident and (not values['day'] or not values['class_id']):
                raise ValueError('시험 일자와 클래스를 선택하세요.')
            ident = write_exam(values, ident)
            if subjects: save_subjects(ident,subjects)
            save_paper('exam_papers', 'exam_id', ident, paper, data.get('remove_blank') == '1')
            save_paper('answer_papers','exam_id',ident,answer,data.get('remove_answer')=='1')
            audit('SAVE exam', {'id':ident, **values, 'paper':paper[0] if paper else None, 'remove_blank':data.get('remove_blank') == '1',
                               'answer':answer[0] if answer else None,'remove_answer':data.get('remove_answer')=='1','subjects':subjects})
        return jsonify(ok=True, id=ident)

    @app.delete('/api/exams/<int:ident>')
    def delete_exam(ident):
        with db():
            db().execute('BEGIN IMMEDIATE')
            previous = get('exams', ident)
            participants = db().execute('SELECT COUNT(*) FROM grades WHERE exam_id=?', (ident,)).fetchone()[0]
            db().execute('DELETE FROM grades WHERE exam_id=?', (ident,))
            db().execute('DELETE FROM exams WHERE id=?', (ident,))
            audit('DELETE exam', {'exam':previous, 'participants':participants})
        return jsonify(ok=True, message='시험과 연결된 성적·PDF를 삭제했습니다.')

    @app.put('/api/exams/<int:ident>/participants')
    def save_participants(ident):
        ids=json_body().get('student_ids')
        if not isinstance(ids,list) or len(ids)>2000: raise ValueError('응시학생 목록을 확인하세요.')
        ids=[number(sid,1) for sid in ids]
        if len(ids)!=len(set(ids)): raise ValueError('같은 학생을 중복 선택할 수 없습니다.')
        with db():
            db().execute('BEGIN IMMEDIATE')
            exam=get('exams',ident)
            if not exam['class_id'] or not exam['day']: raise ValueError('1단계에서 시험 일자와 클래스를 먼저 저장하세요.')
            existing={r['student_id']:dict(r) for r in db().execute('SELECT * FROM grades WHERE exam_id=?',(ident,))}
            # The participant form omits deleted students. Keep their existing exam records.
            deleted = {r[0] for r in db().execute('SELECT student_id FROM student_trash')}
            ids.extend((existing.keys() & deleted) - set(ids))
            for sid in ids:
                if sid in existing:
                    continue
                get('students',sid)
                if not eligible(sid,exam['class_id']):
                    raise ValueError('선택한 클래스에 배정된 학생만 응시자로 추가할 수 있습니다.')
            removed=[g for sid,g in existing.items() if sid not in ids]
            if any(g['score'] is not None or g['memo'] or db().execute('SELECT 1 FROM graded_papers WHERE grade_id=?',(g['id'],)).fetchone()
                   or db().execute('SELECT 1 FROM item_responses WHERE grade_id=?',(g['id'],)).fetchone()
                   or db().execute('SELECT 1 FROM item_scans WHERE grade_id=?',(g['id'],)).fetchone()
                   or db().execute("SELECT 1 FROM subject_scores WHERE grade_id=? AND (score IS NOT NULL OR memo!='')",(g['id'],)).fetchone() for g in removed):
                raise ValueError('점수·코멘트·답안 PDF가 있는 학생은 응시 명단에서 제외할 수 없습니다. 기존 기록을 먼저 확인하세요.')
            for g in removed: db().execute('DELETE FROM grades WHERE id=?',(g['id'],))
            for sid in ids:
                if sid not in existing:
                    db().execute('INSERT INTO grades(student_id,exam_id,day) VALUES (?,?,?)',(sid,ident,exam['day']))
            audit('SAVE exam participants',{'exam_id':ident,'student_ids':ids})
        return jsonify(ok=True)

    @app.put('/api/exams/<int:ident>/scores')
    def save_scores(ident):
        entries=json_body().get('entries')
        if not isinstance(entries,list) or not 1<=len(entries)<=200000: raise ValueError('응시학생의 점수를 입력하세요.')
        with db():
            db().execute('BEGIN IMMEDIATE')
            exam=get('exams',ident);seen=set();changes=[]
            for entry in entries:
                if not isinstance(entry,dict): raise ValueError('점수 입력을 확인하세요.')
                gid=number(entry.get('id'),1);g=get('grades',gid)
                subject=subject_for(exam,entry.get('subject_id',0));key=(gid,subject['id'])
                if g['exam_id']!=ident or key in seen: raise ValueError('해당 시험의 응시학생과 과목을 확인하세요.')
                seen.add(key);score=points(entry.get('score'),True)
                if score is not None and score>subject['total']: raise ValueError(subject['name']+' 점수가 만점을 초과합니다.')
                changes.append((score,gid,subject['id']))
            for score,gid,sid in changes:
                if sid==0: db().execute('UPDATE grades SET score=? WHERE id=?',(score,gid))
                else: db().execute('INSERT INTO subject_scores(grade_id,subject_id,score) VALUES(?,?,?) '
                                   'ON CONFLICT(grade_id,subject_id) DO UPDATE SET score=excluded.score',(gid,sid,score))
            audit('SAVE exam scores',{'exam_id':ident,'entries':entries})
        return jsonify(ok=True)

    @app.put('/api/grades/<int:ident>/comment')
    def save_comment(ident):
        data=json_body();memo=text(data,'memo',False,3000)
        with db():
            db().execute('BEGIN IMMEDIATE');grade=get('grades',ident)
            subject=subject_for(get('exams',grade['exam_id']),data.get('subject_id',0))
            if subject['id']==0: db().execute('UPDATE grades SET memo=? WHERE id=?',(memo,ident))
            else: db().execute('INSERT INTO subject_scores(grade_id,subject_id,memo) VALUES(?,?,?) '
                               'ON CONFLICT(grade_id,subject_id) DO UPDATE SET memo=excluded.memo',(ident,subject['id'],memo))
            audit('SAVE grade comment',{'id':ident,'subject_id':subject['id'],'memo':memo})
        return jsonify(ok=True)

    @app.post('/api/grades')
    @app.put('/api/grades/<int:ident>')
    def save_grade(ident=None):
        data = request.form.to_dict()
        sid = number(data.get('student_id'), 1)
        when, score, memo = day(data.get('day')), points(data.get('score'), True), text(data, 'memo', False, 3000)
        blank, solved = read_paper('blank_pdf'), read_paper('solved_pdf')
        with db():
            db().execute('BEGIN IMMEDIATE')
            get('students', sid)
            previous = get('grades', ident) if ident else None
            if previous and (previous['student_id'] != sid or str(previous['exam_id']) != data.get('exam_id')):
                raise ValueError('기존 성적의 학생과 시험은 변경할 수 없습니다. 새 성적으로 등록하세요.')
            if data.get('exam_id'):
                eid = number(data['exam_id'], 1)
                exam = get('exams', eid)
                if not previous and exam['class_id'] is not None and not eligible(sid,exam['class_id']):
                    raise ValueError('선택한 클래스에 배정된 학생만 응시자로 추가할 수 있습니다.')
                if blank:
                    raise ValueError('공통 빈 시험지는 시험 관리에서 변경하세요.')
            else:
                values = exam_values(data)
                eid = write_exam(values)
                exam = values
                save_paper('exam_papers', 'exam_id', eid, blank)
            if score is not None and score > exam['total']:
                raise ValueError('학생 점수가 만점을 초과합니다.')
            duplicate = db().execute('SELECT id FROM grades WHERE student_id=? AND exam_id=? AND id!=?', (sid, eid, ident or 0)).fetchone()
            if duplicate:
                raise ValueError('이미 이 시험의 성적이 있습니다. 기존 성적을 수정하세요. 재시험은 별도 회차로 등록하세요.')
            if ident:
                db().execute('UPDATE grades SET day=?,score=?,memo=? WHERE id=?', (when, score, memo, ident))
            else:
                ident = db().execute('INSERT INTO grades(student_id,exam_id,day,score,memo) VALUES(?,?,?,?,?)', (sid, eid, when, score, memo)).lastrowid
            save_paper('graded_papers', 'grade_id', ident, solved, data.get('remove_solved') == '1')
            audit('SAVE grade', {'id':ident, 'student_id':sid, 'exam_id':eid, 'day':when, 'score':score,
                                 'memo':memo, 'paper':solved[0] if solved else None, 'remove_solved':data.get('remove_solved') == '1'})
        return jsonify(ok=True, id=ident, exam_id=eid)

    @app.delete('/api/grades/<int:ident>')
    def delete_grade(ident):
        with db():
            db().execute('BEGIN IMMEDIATE')
            previous = get('grades', ident)
            db().execute('DELETE FROM grades WHERE id=?', (ident,))
            audit('DELETE grade', previous)
        return jsonify(ok=True)

    @app.get('/api/exams/<int:ident>/paper')
    def exam_paper(ident):
        return download('exam_papers', 'exam_id', ident)

    @app.get('/api/grades/<int:ident>/paper')
    def graded_paper(ident):
        return download('graded_papers', 'grade_id', ident)

    @app.get('/api/exams/<int:ident>/answer')
    def answer_paper(ident):
        return download('answer_papers','exam_id',ident)

    def download(table, key, ident):
        row = db().execute(f'SELECT filename,content FROM {table} WHERE {key}=?', (ident,)).fetchone()
        if row is None:
            abort(404, description='등록된 PDF가 없습니다.')
        return send_file(io.BytesIO(row['content']), mimetype='application/pdf', as_attachment=True, download_name=row['filename'])
