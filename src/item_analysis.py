"""Evidence-based question responses and repeated concept errors. No inferred answers."""
import io
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

from flask import abort, jsonify, request, send_file

from grades import points, read_paper

CATALOG_PATH = Path(__file__).parent / 'data/item_catalogs.json'


def catalogs():
    return json.loads(CATALOG_PATH.read_text(encoding='utf-8'))


def decoded(row):
    q=dict(row)
    for key in ('concepts','pages'):
        q[key]=json.loads(q[key])
    return q


def concept_analysis(items, responses, current_exam_id):
    """Each confirmed response is counted once per concept, including blanks.

    Missing response rows never become wrong answers. Counts measure responses,
    not latent ability; related tags on one question are not independent evidence.
    """
    by_id={q['id']:q for q in items}; groups={}
    for r in responses:
        q=by_id.get(r['item_id'])
        if not q or r['choice'] in ('exempt','review'): continue
        for concept in dict.fromkeys(q['concepts']):
            key=(q['subject_name'],concept)
            group=groups.setdefault(key,dict(subject=q['subject_name'],concept=concept,units=set(),evidence=[]))
            group['units'].add(q['unit'])
            group['evidence'].append(dict(exam_id=q['exam_id'],exam=q['exam_title'],day=q['day'],
                item_id=q['id'],number=q['number'],kind=q['kind'],result=r['result'],choice=r['choice'],
                answer=q['answer'],points=q['points'],earned=r['earned'],memo=r['memo'],
                source_id=q['source_id'] or str(q['id']),catalog_id=q['catalog_id'],pages=q['pages'],
                subject_id=q['subject_id'],context=q.get('context',''),multi_concept=len(q['concepts'])>1))
    result=[]
    for group in groups.values():
        evidence=sorted(group['evidence'],key=lambda r:(r['day'],r['exam_id'],r['kind'],r['number']))
        missed=[r for r in evidence if r['result']!='correct']
        wrong_exams={r['exam_id'] for r in missed}; current=[r for r in evidence if r['exam_id']==current_exam_id]
        per_exam={eid:sum(r['exam_id']==eid for r in missed) for eid in wrong_exams}
        label='회차 간 반복' if len(wrong_exams)>=2 else '시험 내 반복' if any(n>=2 for n in per_exam.values()) else '1문항 확인 필요' if missed else '확인한 문항 정답'
        total=len(evidence); correct=sum(r['result']=='correct' for r in evidence)
        result.append(dict(subject=group['subject'],concept=group['concept'],units=sorted(group['units']),
            total=total,correct=correct,wrong=sum(r['result']=='wrong' for r in evidence),
            partial=sum(r['result']=='partial' for r in evidence),unanswered=sum(r['result']=='unanswered' for r in evidence),
            review_count=len(missed),rate=round(correct/total*100,1),wrong_exam_count=len(wrong_exams),
            unique_wrong_questions=len({r['source_id'] for r in missed}),label=label,
            current_total=len(current),current_review=sum(r['result']!='correct' for r in current),
            guidance=(f'{group["concept"]}의 기본 원리를 설명한 뒤, 아래 오답 문항에서 조건과 선택 근거를 확인하세요. '
                      '풀이 과정이 없어 개념 부족·조건 누락·계산 실수 중 원인은 아직 확정할 수 없습니다.' if missed else
                      '확인한 문항은 정답입니다. 다른 유형에서도 적용할 수 있는지 다음 시험에서 확인하세요.'),
            evidence=evidence))
    return sorted(result,key=lambda r:(-r['wrong_exam_count'],-r['review_count'],r['subject'],r['concept']))


def install_item_analysis(app, db, get, number, text):
    def body():
        value=request.get_json(silent=True)
        if not isinstance(value,dict): raise ValueError('입력 내용을 확인하세요.')
        return value

    def subjects(exam):
        return {0:exam['subject'] or '과목 1',**{r['id']:r['name'] for r in db().execute('SELECT id,name FROM exam_subjects WHERE exam_id=?',(exam['id'],))}}

    def subject(exam,sid):
        sid=number(sid,0)
        if sid not in subjects(exam): raise ValueError('이 시험의 과목을 선택하세요.')
        return sid

    def audit(action, detail):
        db().execute('INSERT INTO audit(action,details) VALUES(?,?)',(action,json.dumps(detail,ensure_ascii=False)))

    @app.get('/api/item-catalogs')
    def item_catalogs():
        return jsonify(catalogs=catalogs())

    @app.get('/api/item-catalogs/<key>/<subject_name>/paper')
    def item_source_paper(key,subject_name):
        cat=next((c for c in catalogs() if c['id']==key),None)
        if not cat or subject_name not in ['answers',*[s['name'] for s in cat['subjects']]]: abort(404)
        path=Path(app.config['DATABASE']).parent/'item_papers'/key/(subject_name+'.pdf')
        if not path.is_file(): abort(404,description='문항 원본 PDF를 찾을 수 없습니다.')
        return send_file(path,mimetype='application/pdf',as_attachment=True,download_name=cat['title']+'_'+subject_name+'.pdf')

    @app.get('/api/exams/<int:eid>/items')
    def exam_items(eid):
        exam=get('exams',eid)
        return jsonify(items=[decoded(r) for r in db().execute('SELECT * FROM exam_items WHERE exam_id=? ORDER BY subject_id,kind,number',(eid,))],
            responses=[dict(r) for r in db().execute('SELECT r.* FROM item_responses r JOIN grades g ON g.id=r.grade_id WHERE g.exam_id=?',(eid,))],
            scans=[dict(r) for r in db().execute('SELECT s.grade_id,s.subject_id,s.filename FROM item_scans s JOIN grades g ON g.id=s.grade_id WHERE g.exam_id=?',(eid,))],subjects=subjects(exam))

    @app.post('/api/exams/<int:eid>/item-catalog')
    def attach_item_catalog(eid):
        data=body();cat=next((c for c in catalogs() if c['id']==data.get('catalog_id')),None)
        if not cat: raise ValueError('등록할 문항 자료를 선택하세요.')
        with db():
            db().execute('BEGIN IMMEDIATE');exam=get('exams',eid);names={v:k for k,v in subjects(exam).items()}
            if any(s['name'] not in names for s in cat['subjects']): raise ValueError('시험에 국어·영어·수학·사회·과학 과목을 먼저 등록하세요.')
            if db().execute('SELECT 1 FROM exam_items WHERE exam_id=?',(eid,)).fetchone(): raise ValueError('이미 문항이 등록되어 있습니다. 기존 문항을 확인하세요.')
            for s in cat['subjects']:
                for q in s['items']:
                    db().execute('''INSERT INTO exam_items(exam_id,subject_id,number,kind,points,answer,unit,concepts,summary,source_id,catalog_id,pages,rubric)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(eid,names[s['name']],q['number'],q['kind'],q['points'],q['answer'],q['unit'],json.dumps(q['concepts'],ensure_ascii=False),q['summary'],q['source_id'],cat['id'],json.dumps(q['pages']),q['rubric']))
            audit('ATTACH item catalog',dict(exam_id=eid,catalog_id=cat['id']))
        return jsonify(ok=True)

    def item_values(data,exam):
        sid=subject(exam,data.get('subject_id',0));kind=data.get('kind')
        if kind not in ('choice','written'): raise ValueError('선택형 또는 서술형을 선택하세요.')
        pts=points(data.get('points'))
        if pts<=0: raise ValueError('배점은 0보다 커야 합니다.')
        answer=number(data.get('answer'),1,5) if kind=='choice' else None
        concepts=data.get('concepts')
        if not isinstance(concepts,list) or not 1<=len(concepts)<=8: raise ValueError('개념을 1~8개 입력하세요.')
        concepts=list(dict.fromkeys(text({'v':c},'v',True,100) for c in concepts))
        return dict(subject_id=sid,number=number(data.get('number'),1,1000),kind=kind,points=pts,answer=answer,
                    unit=text(data,'unit',True,100),concepts=json.dumps(concepts,ensure_ascii=False),summary=text(data,'summary',False,200))

    @app.post('/api/exams/<int:eid>/items')
    @app.put('/api/exams/<int:eid>/items/<int:qid>')
    def save_exam_item(eid,qid=None):
        data=body()
        with db():
            db().execute('BEGIN IMMEDIATE');exam=get('exams',eid);values=item_values(data,exam)
            if qid:
                old=get('exam_items',qid)
                if old['exam_id']!=eid: raise ValueError('이 시험의 문항을 선택하세요.')
                if db().execute('SELECT 1 FROM item_responses WHERE item_id=?',(qid,)).fetchone() and any(old[k]!=values[k] for k in ('subject_id','number','kind','points','answer')):
                    raise ValueError('응답이 있는 문항은 번호·과목·배점·정답을 변경할 수 없습니다. 개념 분류만 수정할 수 있습니다.')
                db().execute('UPDATE exam_items SET '+','.join(k+'=?' for k in values)+' WHERE id=?',(*values.values(),qid))
            else:
                qid=db().execute('INSERT INTO exam_items(exam_id,'+','.join(values)+') VALUES('+','.join('?' for _ in range(len(values)+1))+')',(eid,*values.values())).lastrowid
            audit('SAVE exam item',dict(exam_id=eid,item_id=qid))
        return jsonify(ok=True,id=qid)

    @app.put('/api/grades/<int:gid>/item-responses')
    def save_item_responses(gid):
        data=body();entries=data.get('entries')
        if not isinstance(entries,list) or not 1<=len(entries)<=2000: raise ValueError('문항별 응답을 확인하세요.')
        with db():
            db().execute('BEGIN IMMEDIATE');grade=get('grades',gid);seen=set();changes=[]
            for r in entries:
                if not isinstance(r,dict): raise ValueError('문항별 응답을 확인하세요.')
                qid=number(r.get('item_id'),1);q=get('exam_items',qid)
                if qid in seen or q['exam_id']!=grade['exam_id']: raise ValueError('중복 문항 또는 다른 시험의 문항입니다.')
                seen.add(qid);choice=str(r.get('choice',''));memo=text(r,'memo',False,300)
                if choice=='': changes.append((qid,None));continue
                if q['kind']=='choice':
                    if choice not in ('1','2','3','4','5','blank','wrong','correct','exempt'): raise ValueError('선택 답안 또는 정오를 확인하세요.')
                    result='unanswered' if choice=='blank' else 'correct' if choice in ('correct','exempt') or choice==str(q['answer']) else 'wrong'
                    earned=q['points'] if result=='correct' else 0
                else:
                    if choice not in ('correct','wrong','partial','blank','review'): raise ValueError('서술형 채점 결과를 선택하세요.')
                    result='unanswered' if choice=='blank' else 'partial' if choice=='review' else choice
                    earned=None if choice=='review' else points(r.get('earned'),True) if choice=='partial' else q['points'] if choice=='correct' else 0
                    if earned is not None and (earned>q['points'] or (choice=='partial' and not 0<earned<q['points'])): raise ValueError('부분 점수는 0 초과, 배점 미만으로 입력하세요.')
                changes.append((qid,(choice,result,earned,memo)))
            when=datetime.now(timezone(timedelta(hours=9))).isoformat(timespec='seconds')
            for qid,value in changes:
                if value is None: db().execute('DELETE FROM item_responses WHERE grade_id=? AND item_id=?',(gid,qid))
                else: db().execute('''INSERT INTO item_responses VALUES(?,?,?,?,?,?,?) ON CONFLICT(grade_id,item_id)
                    DO UPDATE SET choice=excluded.choice,result=excluded.result,earned=excluded.earned,memo=excluded.memo,updated_at=excluded.updated_at''',(gid,qid,*value,when))
            audit('SAVE item responses',dict(grade_id=gid,count=len(changes)))
        return jsonify(ok=True)

    @app.post('/api/grades/<int:gid>/item-scan')
    def save_item_scan(gid):
        paper=read_paper('scan_pdf')
        if not paper: raise ValueError('OMR PDF를 선택하세요.')
        with db():
            db().execute('BEGIN IMMEDIATE');grade=get('grades',gid);sid=subject(get('exams',grade['exam_id']),request.form.get('subject_id',0))
            db().execute('INSERT INTO item_scans VALUES(?,?,?,?,?) ON CONFLICT(grade_id,subject_id) DO UPDATE SET filename=excluded.filename,content=excluded.content,sha256=excluded.sha256',(gid,sid,*paper))
            audit('SAVE OMR scan',dict(grade_id=gid,subject_id=sid,filename=paper[0]))
        return jsonify(ok=True)

    @app.get('/api/grades/<int:gid>/item-scan/<int:sid>')
    def download_item_scan(gid,sid):
        get('grades',gid)
        row=db().execute('SELECT * FROM item_scans WHERE grade_id=? AND subject_id=?',(gid,sid)).fetchone()
        if not row: abort(404)
        return send_file(io.BytesIO(row['content']),mimetype='application/pdf',as_attachment=True,download_name=row['filename'])

    @app.get('/api/grades/<int:gid>/concept-analysis')
    def student_concepts(gid):
        grade=get('grades',gid);exam=get('exams',grade['exam_id']);current=exam['id']
        exams=[dict(r) for r in db().execute('''SELECT e.*,g.id AS grade_id FROM grades g JOIN exams e ON e.id=g.exam_id
            WHERE g.student_id=? AND (e.id=? OR (e.day!='' AND e.day<=?)) ORDER BY e.day,e.id''',(grade['student_id'],current,exam['day']))]
        all_items=[];responses=[];coverage=[];contexts={c['id']:c['context'] for c in catalogs()}
        for ex in exams:
            names=subjects(ex);items=[decoded(r) for r in db().execute('SELECT * FROM exam_items WHERE exam_id=?',(ex['id'],))]
            records=[dict(r) for r in db().execute('SELECT * FROM item_responses WHERE grade_id=?',(ex['grade_id'],))]
            for q in items:q.update(subject_name=names.get(q['subject_id'],'과목'),exam_title=ex['title'],day=ex['day'],context=contexts.get(q['catalog_id'],''))
            all_items.extend(items);responses.extend(records)
            coverage.append(dict(exam_id=ex['id'],title=ex['title'],day=ex['day'],items=len(items),confirmed=len(records)))
        return jsonify(concepts=concept_analysis(all_items,responses,current),coverage=coverage,
                       note='저장한 문항별 응답만 계산합니다. 미입력, 전원 정답 처리 문항과 채점 확인 대상은 개념 분석에서 제외합니다. 복합 문항의 모든 개념을 모른다고 단정하지 않으며, 시험 난도가 달라 점수만으로 실력 변화를 판단하지 않습니다.')
