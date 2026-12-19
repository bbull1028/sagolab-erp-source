"""A student's monthly attendance, private journal and exam results in one PDF."""
import calendar
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle

from reports import BLUE, NAVY, ROOT, NumberedCanvas, fonts

SECTIONS = {'attendance': '월간 출석부', 'journal': '상담 · 학생 일지', 'grades': '성적표'}


def selected_sections(value):
    requested = value.split(',') if value is not None else list(SECTIONS)
    if not requested or any(s not in SECTIONS for s in requested):
        raise ValueError('출력할 항목을 한 개 이상 올바르게 선택하세요.')
    return [s for s in SECTIONS if s in requested]


def load_month(conn, sid, mon):
    """Read within the caller's transaction, including historical class records."""
    start = mon + '-01'
    end = mon + f'-{calendar.monthrange(int(mon[:4]), int(mon[5:]))[1]:02}'
    def rows(sql, args=()):
        return [dict(row) for row in conn.execute(sql, args)]
    data = {
        'classes': rows('SELECT DISTINCT c.id,c.name FROM classes c WHERE c.id IN '
                        '(SELECT class_id FROM enrollments WHERE student_id=?) OR c.id IN '
                        '(SELECT class_id FROM attendance WHERE student_id=? AND day BETWEEN ? AND ?) '
                        'ORDER BY c.name,c.id', (sid, sid, start, end)),
        'attendance': rows('SELECT * FROM attendance WHERE student_id=? AND day BETWEEN ? AND ? ORDER BY day,id', (sid, start, end)),
        'journal': rows('SELECT * FROM consultations WHERE student_id=? AND day BETWEEN ? AND ? ORDER BY day,id', (sid, start, end)),
        'grades': rows('SELECT g.*,e.title,e.round,e.subject,e.kind,e.total, '
                       '(SELECT AVG(score) FROM grades WHERE exam_id=g.exam_id) AS average, '
                       '(SELECT COUNT(score) FROM grades WHERE exam_id=g.exam_id) AS scored_count '
                       'FROM grades g JOIN exams e ON e.id=g.exam_id '
                       'WHERE g.student_id=? AND g.day BETWEEN ? AND ? ORDER BY g.day,g.id', (sid, start, end)),
    }
    additional = rows('SELECT g.id,g.student_id,g.exam_id,g.day,s.score,COALESCE(s.memo,\'\') AS memo, '
                      'e.title,e.round,e.kind,q.name AS subject,q.total,q.position, '
                      '(SELECT AVG(score) FROM subject_scores WHERE subject_id=q.id) AS average, '
                      '(SELECT COUNT(score) FROM subject_scores WHERE subject_id=q.id) AS scored_count '
                      'FROM grades g JOIN exams e ON e.id=g.exam_id JOIN exam_subjects q ON q.exam_id=e.id '
                      'LEFT JOIN subject_scores s ON s.grade_id=g.id AND s.subject_id=q.id '
                      'WHERE g.student_id=? AND g.day BETWEEN ? AND ?', (sid,start,end))
    data['grades'] = sorted(data['grades']+additional,key=lambda g:(g['day'],g['id'],g.get('position',0)))
    return data


def make_monthly_report(data, student, mon, sections, out):
    fonts()
    stamp = datetime.now(timezone(timedelta(hours=9)))
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', student['name'])[:50]
    out.mkdir(parents=True, exist_ok=True)
    path = out / f'월간기록_{safe}_{mon}_{stamp:%Y%m%d_%H%M%S}_{uuid4().hex[:6]}.pdf'
    body = ParagraphStyle('monthly-body', fontName='Academy', fontSize=11, leading=17.6,
                          wordWrap='CJK', textColor=colors.HexColor('#171A20'), spaceAfter=6)
    heading = ParagraphStyle('monthly-heading', parent=body, fontName='AcademyBold', fontSize=13,
                             leading=19, textColor=NAVY, spaceBefore=10, spaceAfter=7, keepWithNext=True)
    title = ParagraphStyle('monthly-title', parent=heading, fontSize=21, leading=28, spaceBefore=0)
    cell = ParagraphStyle('monthly-cell', parent=body, fontSize=11, leading=14, spaceAfter=0)
    center = ParagraphStyle('monthly-center', parent=cell, alignment=TA_CENTER)
    note = ParagraphStyle('monthly-note', parent=body, fontSize=10, leading=15, textColor=colors.HexColor('#596477'))
    def p(value, style=body):
        return Paragraph(escape(str(value if value is not None else '')).replace('\n', '<br/>'), style)
    def table(headers, rows, widths, compact=False):
        style = center if compact else cell
        items = [[p(h, style) for h in headers]] + [[p(v, style) for v in row] for row in rows]
        t = Table(items, colWidths=[w*mm for w in widths], repeatRows=1, hAlign='LEFT')
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#EEF3FF')),
            ('TEXTCOLOR', (0,0), (-1,0), NAVY), ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('LINEBELOW', (0,0), (-1,0), .7, BLUE),
            ('LINEBELOW', (0,1), (-1,-1), .3, colors.HexColor('#DFE5EF')),
            ('LEFTPADDING', (0,0), (-1,-1), 4), ('RIGHTPADDING', (0,0), (-1,-1), 4),
            ('TOPPADDING', (0,0), (-1,-1), 1.2 if compact else 7),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1.2 if compact else 7),
        ]))
        return t
    story = []
    def begin(label):
        if story:
            story.append(PageBreak())
        story.extend([p(label, title), p(f"{student['name']} · {student['school']} {student['grade']} · {mon}"), Spacer(1, 2*mm)])

    for selected in sections:
        if selected == 'attendance':
            records = data['attendance']
            classes = list(data['classes'])
            if any(a['class_id'] is None for a in records) or not classes:
                classes.append({'id': None, 'name': '개별 출결'})
            counts = Counter(a['status'] for a in records)
            lookup = {(a['class_id'], a['day']): a['status'] for a in records}
            days = calendar.monthrange(int(mon[:4]), int(mon[5:]))[1]
            # Four class columns per page keep both dates and attendance legible.
            for offset in range(0, len(classes), 4):
                group = classes[offset:offset+4]
                begin('월간 출석부')
                story.append(p(' · '.join(f'{key} {counts[key]}건' for key in ('출석','지각','결석','조퇴','보강','공결','클리닉') if counts[key]) or '이 달에 저장된 출결이 없습니다.', note))
                story.append(p('클래스별 기록 건수 기준 · 빈칸은 미입력', note))
                headers = ['날짜'] + [c['name'] for c in group]
                rows = []
                for d in range(1, days+1):
                    day = f'{mon}-{d:02}'
                    weekday = '월화수목금토일'[date.fromisoformat(day).weekday()]
                    rows.append([f'{d} ({weekday})'] + [lookup.get((c['id'], day), '') for c in group])
                story.append(table(headers, rows, [24]+[146/len(group)]*len(group), compact=True))
            notes = [a for a in records if a['memo']]
            if notes:
                begin('출결 메모')
                names = {c['id']: c['name'] for c in classes}
                for a in notes:
                    story.extend([p(f"{a['day']} · {names[a['class_id']]} · {a['status']}", heading), p(a['memo'])])
        elif selected == 'journal':
            begin('상담 · 학생 일지')
            story.append(p(f"이 달의 기록 {len(data['journal'])}건 · 작성일 순", note))
            if not data['journal']:
                story.append(p('이 달에 작성된 상담 및 학생 일지가 없습니다.'))
            for record in data['journal']:
                story.append(p(record['day']+' · '+record['kind'], heading))
                if record['title']:
                    story.append(p(record['title'], heading))
                if record['counselor']:
                    story.append(p('상담자: '+record['counselor'], note))
                story.append(p(record['content']))
                if record['followup']:
                    story.extend([p('후속 조치', heading), p(record['followup'])])
                if record['next_date']:
                    story.append(p('후속 상담일: '+record['next_date']+' · '+('완료' if record['done'] else '대기'), note))
                story.append(Spacer(1, 3*mm))
        elif selected == 'grades':
            begin('성적표')
            story.append(p('같은 시험·같은 과목의 채점된 성적만 평균에 포함합니다. 0점은 포함하고 미채점은 제외합니다.', note))
            story.append(p('서로 다른 시험이나 과목의 점수를 합쳐 평균을 내지 않습니다.', note))
            grades = data['grades']
            if not grades:
                story.append(p('이 달의 성적 기록이 없습니다.'))
            else:
                def score(value):
                    return '미채점' if value is None else f'{value:,.1f}'.removesuffix('.0')
                rows = [[g['day'], g['title']+(' · '+g['round'] if g['round'] else '')+'\n'+g['kind']+(' / '+g['subject'] if g['subject'] else ''),
                         score(g['score'])+' / '+score(g['total']),
                         ('—' if g['average'] is None else score(g['average']))+f"\n({g['scored_count']}명)"] for g in grades]
                story.append(table(['시험일','시험명 / 구분','점수 / 만점','시험 평균'], rows, [29, 77, 32, 32]))
                for g in grades:
                    if g['memo']:
                        story.extend([p(g['day']+' · '+g['title']+(' · '+g['round'] if g['round'] else '')+(' · '+g['subject'] if g['subject'] else ''), heading), p(g['memo'])])

    def frame(canvas, doc):
        canvas.saveState()
        w, h = A4
        canvas.setTitle('월간 학생 기록 - '+student['name']+' - '+mon)
        canvas.setAuthor('사고의 실험실 / Insight LAB')
        canvas.setFont('Academy', 9)
        canvas.setFillColor(colors.HexColor('#A6A6A6'))
        canvas.drawString(20*mm, h-10*mm, '사고의 실험실 · 내부 관리 기록')
        canvas.drawRightString(w-20*mm, h-10*mm, mon+' 월간 기록')
        canvas.setStrokeColor(BLUE)
        canvas.setLineWidth(.95*mm)
        canvas.line(20*mm, h-15.5*mm, w-20*mm, h-15.5*mm)
        canvas.setLineWidth(.65*mm)
        canvas.line(20*mm, 17.72*mm, w-20*mm, 17.72*mm)
        from reportlab.lib.utils import ImageReader
        logo = ImageReader(str(ROOT/'src/static/logo.png'))
        iw, ih = logo.getSize()
        canvas.drawImage(logo, 20*mm, 10*mm, width=32*mm, height=32*mm*ih/iw, mask='auto')
        canvas.drawRightString(w-20*mm, 12*mm, 'Do your Best')
        canvas.restoreState()
    doc = BaseDocTemplate(str(path), pagesize=A4)
    content = Frame(20*mm, 24*mm, 170*mm, A4[1]-55*mm, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates(PageTemplate(id='monthly', frames=[content], onPage=frame))
    try:
        doc.build(story, canvasmaker=NumberedCanvas)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path
