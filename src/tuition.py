"""Prepaid tuition: attendance-based bundles and a separately dated receipt ledger."""
import json
from datetime import date, timedelta
from pathlib import Path

from flask import abort, jsonify, request, send_file

CUTOFF = '2026-10-01'
COUNT_STATUSES = ('출석', '지각', '보강')


def next_weekday(day):
    value = date.fromisoformat(day) + timedelta(days=1)
    while value.weekday() >= 5:
        value += timedelta(days=1)
    return value.isoformat()


def payment_week_end(day):
    value = date.fromisoformat(day)
    return (value + timedelta(days=4-value.weekday())).isoformat()


def tuition_state(conn, now, data=None):
    def rows(sql):
        return [dict(r) for r in conn.execute(sql)]
    if data is None:
        data = {t: rows(f'SELECT * FROM {t}') for t in ('students','classes','enrollments','attendance')}
    classes = {c['id']: c for c in data['classes']}
    plans = {(p['student_id'],p['class_id']): p for p in rows('SELECT * FROM tuition_plans')}
    cycles = rows('SELECT * FROM tuition_cycles ORDER BY sequence')
    receipts = rows('''SELECT r.*,p.student_id,p.class_id,c.sequence FROM tuition_receipts r
                       JOIN tuition_cycles c ON c.id=r.cycle_id JOIN tuition_plans p ON p.id=c.plan_id
                       ORDER BY r.day DESC,r.id DESC''')
    pairs = {(e['student_id'],e['class_id']) for e in data['enrollments']} | set(plans)
    pairs.update((a['student_id'],a['class_id']) for a in data['attendance'] if a['class_id'] and CUTOFF<=a['day']<=now)
    accounts = []
    for sid,cid in sorted(pairs):
        c = classes[cid]
        plan = plans.get((sid,cid), {})
        start = plan.get('start_day', CUTOFF)
        days = sorted([dict(a) for a in data['attendance'] if a['student_id']==sid and a['class_id']==cid
                       and start<=a['day']<=now and a['status'] in COUNT_STATUSES], key=lambda a:a['day'])
        stored = {x['sequence']: x for x in cycles if x['plan_id']==plan.get('id')}
        periods, position, sequence, previous_end = [], 0, 1, None
        through = max(stored, default=0)+1
        while sequence<=through or position<len(days):
            saved = stored.get(sequence, {})
            fee, count = saved.get('fee',c['fee']), saved.get('sessions',c['fee_sessions'])
            if not count or not fee:
                break
            group = days[position:position+count]
            for index, attendance in enumerate(group, 1):
                attendance.update(sequence=sequence, lesson_number=index)
            complete = len(group)==count
            # The first bundle is the attendance baseline; renewals arise after it is used.
            auto_due = next_weekday(previous_end) if previous_end else ''
            auto_due_end = payment_week_end(auto_due) if auto_due else ''
            paid = sum(r['amount'] for r in receipts if r['cycle_id']==saved.get('id') and not r['void_reason'] and r['day']<=now)
            due = saved.get('due_day') or auto_due
            periods.append(dict(sequence=sequence,fee=fee,sessions=count,attended=len(group),
                                first_day=group[0]['day'] if group else '',last_day=group[-1]['day'] if group else '',
                                complete=complete,paid=paid,balance=max(0,fee-paid),overpaid=max(0,paid-fee),
                                due_day=due,due_end=due if saved.get('due_day') else auto_due_end,
                                auto_due=auto_due,auto_due_end=auto_due_end,manual_due=bool(saved.get('due_day')),
                                due_now=bool(due and due<=now and paid<fee),stored=bool(saved)))
            previous_end = group[-1]['day'] if complete else None
            position += len(group)
            if complete:
                through = max(through, sequence+1)
            sequence += 1
        accounts.append(dict(student_id=sid,class_id=cid,start_day=start,fee=c['fee'],sessions=c['fee_sessions'],
                             needs_basis=not c['fee'] or not c['fee_sessions'],cycles=periods,attendance=days))
    return dict(cutoff=CUTOFF,count_statuses=COUNT_STATUSES,accounts=accounts,receipts=receipts)


def install_tuition(app, db, get, day, number, text, today):
    def body():
        data = request.get_json(silent=True)
        if not isinstance(data,dict):
            raise ValueError('입력 내용을 확인하세요.')
        return data

    def date_value(value, optional=False):
        value = day(value, optional)
        if value and value<CUTOFF:
            raise ValueError('2026년 10월 1일 이후 날짜를 입력하세요.')
        return value

    def account(sid,cid):
        sid, cid = get('students',sid)['id'], get('classes',cid)['id']
        result = next((a for a in tuition_state(db(),today())['accounts'] if a['student_id']==sid and a['class_id']==cid),None)
        if result is None:
            raise ValueError('클래스 수강생 관리에서 학생을 먼저 배정하세요.')
        return result

    def plan_for(a):
        db().execute('INSERT INTO tuition_plans(student_id,class_id,start_day) VALUES (?,?,?) '
                     'ON CONFLICT(student_id,class_id) DO NOTHING',(a['student_id'],a['class_id'],a['start_day']))
        return db().execute('SELECT id FROM tuition_plans WHERE student_id=? AND class_id=?',
                            (a['student_id'],a['class_id'])).fetchone()[0]

    def freeze_cycle(a, sequence):
        selected = next((c for c in a['cycles'] if c['sequence']==sequence),None)
        if selected is None:
            raise ValueError('클래스의 원비·기준 횟수를 설정하고 납부 대상을 다시 선택하세요.')
        pid = plan_for(a)
        # Keep paid/explicitly scheduled bundles stable when class pricing changes later.
        for period in a['cycles']:
            if period['sequence']>sequence:
                break
            db().execute('INSERT INTO tuition_cycles(plan_id,sequence,fee,sessions) VALUES (?,?,?,?) '
                         'ON CONFLICT(plan_id,sequence) DO NOTHING',
                         (pid,period['sequence'],period['fee'],period['sessions']))
        return db().execute('SELECT id FROM tuition_cycles WHERE plan_id=? AND sequence=?',(pid,sequence)).fetchone()[0]

    def audit(action,data):
        db().execute('INSERT INTO audit(action,details) VALUES (?,?)',(action,json.dumps(data,ensure_ascii=False)))

    @app.post('/api/tuition/plans')
    def tuition_plan():
        data=body()
        with db():
            db().execute('BEGIN IMMEDIATE')
            a=account(data.get('student_id'),data.get('class_id'))
            start=date_value(data.get('start_day'))
            if start>today():
                raise ValueError('계산 시작일은 오늘 이후로 지정할 수 없습니다.')
            pid=plan_for(a)
            db().execute('UPDATE tuition_plans SET start_day=? WHERE id=?',(start,pid))
            if 'sequence' in data:
                sequence=number(data['sequence'],1,10000)
                due=date_value(data.get('due_day',''),True)
                updated=account(a['student_id'],a['class_id'])
                if due:
                    ident=freeze_cycle(updated,sequence)
                    db().execute('UPDATE tuition_cycles SET due_day=? WHERE id=?',(due,ident))
                else:
                    db().execute("UPDATE tuition_cycles SET due_day='' WHERE plan_id=? AND sequence=?",(pid,sequence))
            audit('tuition plan',data)
        return jsonify(ok=True,message='회차 기준과 결제 예정일을 저장했습니다.')

    @app.route('/api/tuition/receipts', methods=['POST'])
    @app.route('/api/tuition/receipts/<int:ident>', methods=['PUT','DELETE'])
    def tuition_receipt(ident=None):
        data=body()
        with db():
            db().execute('BEGIN IMMEDIATE')
            old=get('tuition_receipts',ident) if ident else None
            if old and old['void_reason']:
                raise ValueError('취소된 납부 기록은 수정할 수 없습니다.')
            if request.method=='DELETE':
                reason=text(data,'reason',True,500)
                db().execute('UPDATE tuition_receipts SET void_reason=? WHERE id=?',(reason,ident))
            else:
                paid_day=day(data.get('day'))
                if paid_day>today():
                    raise ValueError('납부일은 실제 입금된 오늘까지의 날짜로 입력하세요.')
                amount=number(data.get('amount'),1)
                memo=text(data,'memo',False,1000)
                if old:
                    if any(k in data for k in ('student_id','class_id','sequence','cycle_id')):
                        raise ValueError('학생·클래스·납부 대상을 바꾸려면 기존 기록을 취소하고 다시 등록하세요.')
                    db().execute('UPDATE tuition_receipts SET day=?,amount=?,memo=? WHERE id=?',(paid_day,amount,memo,ident))
                else:
                    a=account(data.get('student_id'),data.get('class_id'))
                    sequence=number(data.get('sequence'),1,10000)
                    key=text(data,'request_key',True,100)
                    prior=db().execute('SELECT r.*,p.student_id,p.class_id,c.sequence FROM tuition_receipts r '
                                       'JOIN tuition_cycles c ON c.id=r.cycle_id JOIN tuition_plans p ON p.id=c.plan_id '
                                       'WHERE r.request_key=?',(key,)).fetchone()
                    if prior:
                        expected=(a['student_id'],a['class_id'],sequence,paid_day,amount,memo)
                        actual=tuple(prior[k] for k in ('student_id','class_id','sequence','day','amount','memo'))
                        if actual!=expected or prior['void_reason']:
                            raise ValueError('이미 처리된 요청입니다. 창을 다시 열어 입력하세요.')
                        return jsonify(ok=True,id=prior['id'],message='이미 저장된 납부 기록입니다.')
                    cycle=freeze_cycle(a,sequence)
                    ident=db().execute('INSERT INTO tuition_receipts(cycle_id,day,amount,memo,request_key) VALUES (?,?,?,?,?)',
                                       (cycle,paid_day,amount,memo,key)).lastrowid
            audit('tuition receipt '+request.method,{**{k:v for k,v in data.items() if k!='request_key'},'id':ident})
        return jsonify(ok=True,id=ident,message='납부 기록을 취소했습니다.' if request.method=='DELETE' else '납부 기록을 저장했습니다.')

    @app.get('/api/tuition/pdf')
    def tuition_pdf():
        from reports import make_report
        sid=request.args.get('student_id'); cid=request.args.get('class_id')
        if not sid and not cid:
            raise ValueError('학생 또는 클래스를 선택하세요.')
        with db():
            db().execute('BEGIN')
            student=get('students',sid) if sid else None
            cls=get('classes',cid) if cid else None
            data={t:[dict(r) for r in db().execute(f'SELECT * FROM {t}')] for t in ('students','classes','enrollments','attendance')}
            data['tuition']=tuition_state(db(),today(),data)
            data['through']=today()
            data['receipt_start']=min([CUTOFF]+[r['day'] for r in data['tuition']['receipts']
                if (not student or r['student_id']==student['id']) and (not cls or r['class_id']==cls['id'])])
        path=make_report('tuition-ledger',data,today()[:7],student,cls,Path(app.config['OUTPUT_DIR']))
        return send_file(path,as_attachment=True,download_name=path.name,mimetype='application/pdf')
