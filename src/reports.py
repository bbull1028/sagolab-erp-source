"""Local PDF output using the academy's original brand assets."""
import calendar
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle

ROOT=Path(__file__).resolve().parents[1]
LOCK=threading.Lock()
NAVY=colors.HexColor('#203A7B'); BLUE=colors.HexColor('#3057B9')


def fonts():
    with LOCK:
        if 'Academy' in pdfmetrics.getRegisteredFontNames(): return
        local=Path.home()/'AppData/Local/Microsoft/Windows/Fonts'
        bundled=ROOT/'assets/fonts'
        regular=bundled/'Paperlogy-5Medium.ttf'; bold=bundled/'Paperlogy-7Bold.ttf'
        if not regular.exists(): regular=local/'Paperlogy-5Medium.ttf'
        if not bold.exists(): bold=local/'Paperlogy-7Bold.ttf'
        if not regular.exists(): regular=Path('C:/Windows/Fonts/malgun.ttf')
        if not bold.exists(): bold=Path('C:/Windows/Fonts/malgunbd.ttf')
        pdfmetrics.registerFont(TTFont('Academy',str(regular)))
        pdfmetrics.registerFont(TTFont('AcademyBold',str(bold)))
        pdfmetrics.registerFontFamily('Academy',normal='Academy',bold='AcademyBold')


class NumberedCanvas(Canvas):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs); self.pages=[]
    def showPage(self):
        self.pages.append(dict(self.__dict__)); self._startPage()
    def save(self):
        total=len(self.pages)
        for state in self.pages:
            self.__dict__.update(state)
            self.setFont('Academy',8); self.setFillColor(colors.HexColor('#A6A6A6'))
            self.drawCentredString(A4[0]/2,12*mm,f'{self._pageNumber} / {total}')
            super().showPage()
        super().save()


def make_report(kind,data,mon,student,cls,out,blank=False):
    fonts()
    s_map={x['id']:x for x in data['students']}; c_map={x['id']:x for x in data['classes']}
    sid=student['id'] if student else None; cid=cls['id'] if cls else None
    labels={'attendance':'출석부','student':'학생 관리 카드','consultations':'학생 일지','tuition':'원비 관리 대장','roster':'재원생 명부','tuition-ledger':'수강료 납부 기록'}
    label=labels[kind]; name=(student['name'] if student else cls['name'] if cls else '전체')
    stamp=datetime.now(timezone(timedelta(hours=9))).strftime('%Y%m%d_%H%M%S')
    out.mkdir(parents=True,exist_ok=True)
    safe=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',name)[:50]
    path=out/f'{label}_{safe}_{mon}_{stamp}_{uuid4().hex[:6]}.pdf'
    normal=ParagraphStyle('body',fontName='Academy',fontSize=11 if kind=='tuition-ledger' else 9,leading=17 if kind=='tuition-ledger' else 14,wordWrap='CJK',spaceAfter=5)
    small=ParagraphStyle('small',parent=normal,fontSize=11 if kind=='tuition-ledger' else 8,leading=15 if kind=='tuition-ledger' else 12,spaceAfter=0)
    heading=ParagraphStyle('heading',parent=normal,fontName='AcademyBold',fontSize=12,leading=18,textColor=NAVY,spaceBefore=14,spaceAfter=8,keepWithNext=True)
    def p(value,style=normal):
        return Paragraph(escape(str(value if value is not None else '')).replace('\n','<br/>'),style)
    def table(headers,entries,widths=None):
        cells=[[p(h,small) for h in headers]]+[[p(v,small) for v in row] for row in entries]
        if len(cells)==1: cells.append([p('등록된 기록이 없습니다.',small)]+[p('',small) for _ in headers[1:]])
        t=Table(cells,colWidths=widths or [170*mm/len(headers)]*len(headers),repeatRows=1,hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#EEF3FF')),('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,0),0.7,BLUE),('LINEBELOW',(0,1),(-1,-1),0.3,colors.HexColor('#DFE5EF')),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
        return t
    def class_name(class_id): return c_map[class_id]['name'] if class_id in c_map else '개별'
    title=label+(' · 빈 양식' if blank else '')
    period = '개인 기록' if kind=='consultations' else (data.get('receipt_start',data['tuition']['cutoff'])+' ~ '+data['through'] if kind=='tuition-ledger' else mon)
    story=[p(title,ParagraphStyle('title',parent=heading,fontSize=20,leading=27,spaceBefore=0)),p(name+' | '+period),Spacer(1,5*mm)]
    if kind=='student':
        story.append(table(['항목','정보'],[(k,student[v]) for k,v in [('성명','name'),('학교','school'),('학년','grade'),('학생 연락처','phone'),('보호자','guardian'),('보호자 연락처','guardian_phone'),('생년월일','birthday'),('주소','address'),('입원일','joined'),('상태','status')]], [40*mm,130*mm]))
        story.extend([p('학생 메모',heading),p(student['memo'] or '등록된 메모 없음')])
        enroll=[e for e in data['enrollments'] if e['student_id']==sid]
        story.extend([p('수강 이력',heading),table(['클래스','시작일','종료일'],[(class_name(e['class_id']),e['start'],e['end'] or '수강 중') for e in enroll],[85*mm,42*mm,43*mm])])
    if kind=='roster':
        roster=[s for s in data['students'] if s['status']=='재원' and (not cid or any(e['student_id']==s['id'] and e['class_id']==cid and e['start']<=stamp[:4]+'-'+stamp[4:6]+'-'+stamp[6:8] and (not e['end'] or e['end']>=stamp[:4]+'-'+stamp[4:6]+'-'+stamp[6:8]) for e in data['enrollments']))]
        story.append(p(f'재원생 {len(roster)}명 · 출력일 기준'))
        story.append(table(['성명','학교 / 학년','학생 연락처','보호자 / 연락처'],[(s['name'],s['school']+' '+s['grade'],s['phone'],s['guardian']+'\n'+s['guardian_phone']) for s in roster],[27*mm,53*mm,43*mm,47*mm]))
    if kind=='attendance':
        count=calendar.monthrange(int(mon[:4]),int(mon[5:]))[1]
        records=[a for a in data['attendance'] if a['day'].startswith(mon) and (not sid or a['student_id']==sid) and (not cid or a['class_id']==cid)]
        fees=[a for a in data.get('attendance_fees',[]) if a['day'].startswith(mon) and (not sid or a['student_id']==sid) and (not cid or a['class_id']==cid)]
        def fee_label(a,short=False):
            return '\n'.join(label for key,label in (('fee_due','발' if short else '수강료 발생'),('fee_paid','납' if short else '수강료 납부')) if a.get(key))
        if cid:
            ids={e['student_id'] for e in data['enrollments'] if e['class_id']==cid}
            ids.update(a['student_id'] for a in records)
            ids.update(a['student_id'] for a in fees)
            students=sorted([s_map[i] for i in ids if not sid or i==sid],key=lambda s:s['name'])
            symbols={'출석':'O','지각':'지','결석':'X','조퇴':'조','보강':'보','공결':'공','클리닉':'클'}
            lookup={(a['student_id'],a['day']):symbols[a['status']] for a in records}
            for a in fees:
                key=(a['student_id'],a['day'])
                lookup[key]='\n'.join(filter(None,[lookup.get(key,''),fee_label(a,True)]))
            story.append(p('O 출석 / 지 지각 / X 결석 / 조 조퇴 / 보 보강 / 공 공결 / 클 클리닉 / 빈칸 미입력'))
            story.append(p('발 수강료 발생 / 납 수강료 납부 · 출석부 표시이며 원비 장부와 별도입니다.'))
            for start,end in ((1,15),(16,count)):
                days=list(range(start,end+1))
                story.append(p(f'{start}일 - {end}일',heading))
                story.append(table(['학생']+[str(d) for d in days],[[s['name']]+['' if blank else lookup.get((s['id'],f'{mon}-{d:02}'),'') for d in days] for s in students],[27*mm]+[143*mm/len(days)]*len(days)))
        elif student:
            merged={(a['class_id'],a['day']):dict(a) for a in records}
            for a in fees:
                key=(a['class_id'],a['day'])
                value=merged.setdefault(key,dict(day=a['day'],class_id=a['class_id'],status='',memo='',id=0))
                value['status']='\n'.join(filter(None,[value['status'],fee_label(a)]))
            entries=[(f'{mon}-{d:02}','','','') for d in range(1,count+1)] if blank else [(a['day'],class_name(a['class_id']),a['status'],a['memo']) for a in sorted(merged.values(),key=lambda x:(x['day'],x['id']))]
            story.append(table(['날짜','클래스','출결 / 수강료','메모'],entries,[30*mm,48*mm,25*mm,67*mm]))
        else: raise ValueError('출석부의 클래스 또는 학생을 선택하세요.')
    if kind in ('tuition','student'):
        invoices=[i for i in data['invoices'] if i['month']==mon and (not sid or i['student_id']==sid) and (not cid or i['class_id']==cid)]
        def paid(i): return sum(x['amount'] for x in data['payments'] if x['invoice_id']==i['id'] and not x['void_reason'])
        story.extend([p(mon+' 원비 내역',heading),p(f"청구 {sum(i['amount'] for i in invoices):,}원 · 입금 {sum(paid(i) for i in invoices):,}원 · 미납 {sum(i['amount']-paid(i) for i in invoices):,}원")])
        story.append(table(['학생 / 청구','납부 기한','청구액','입금액','미납액'],[(s_map[i['student_id']]['name']+'\n'+i['title'],i['due'],f"{i['amount']:,}",f'{paid(i):,}',f"{i['amount']-paid(i):,}") for i in invoices],[62*mm,30*mm,26*mm,26*mm,26*mm]))
        ids={i['id'] for i in invoices}
        payments=sorted([x for x in data['payments'] if x['invoice_id'] in ids],key=lambda x:(x['day'],x['id']))
        imap={i['id']:i for i in invoices}
        story.extend([p('입금일별 기록',heading),table(['실제 입금일','학생','금액 / 방법','입금자 / 비고'],[(x['day'],s_map[imap[x['invoice_id']]['student_id']]['name'],f"{x['amount']:,}원 / {x['method']}",x['payer']+'\n'+('취소: '+x['void_reason'] if x['void_reason'] else x['memo'])) for x in payments],[30*mm,27*mm,48*mm,65*mm])])
    if kind=='consultations':
        consultations=sorted([c for c in data['consultations'] if c['student_id']==sid],key=lambda x:(x['day'],x['id']),reverse=True)
        if not consultations: story.append(p('남긴 기록이 없습니다.'))
        for c in consultations:
            story.append(p(c['day']+(' | '+c['title'] if c['title'] else ''),heading))
            if c['kind']!='학생 일지': story.append(p(c['kind']+' · 상담자: '+(c['counselor'] or '미입력')))
            story.append(p(c['content']))
            if c['followup']: story.extend([p('후속 조치',heading),p(c['followup'])])
            if c['next_date']: story.append(p('후속 상담일: '+c['next_date']+' · '+('완료' if c['done'] else '대기')))
    if kind=='tuition-ledger':
        accounts=[a for a in data['tuition']['accounts'] if (not sid or a['student_id']==sid) and (not cid or a['class_id']==cid)]
        receipts=[r for r in data['tuition']['receipts'] if (not sid or r['student_id']==sid) and (not cid or r['class_id']==cid)]
        story.append(p(f"납부 조회 기간: {data.get('receipt_start',data['tuition']['cutoff'])} ~ {data['through']}"))
        if cls and student: story.append(p(cls['name']))
        story.append(p(f"납부 합계 {sum(r['amount'] for r in receipts if not r['void_reason']):,}원 · 취소 제외"))
        story.append(table(['납부일','학생 / 클래스','대상','납부액'],[(r['day'],s_map[r['student_id']]['name']+'\n'+class_name(r['class_id']),f"{r['sequence']}차",f"{r['amount']:,}원"+('\n취소' if r['void_reason'] else '')) for r in receipts],[29*mm,85*mm,20*mm,36*mm]))
        for r in receipts:
            if r['memo'] or r['void_reason']:
                story.extend([p(r['day']+' · '+s_map[r['student_id']]['name']+' · '+class_name(r['class_id']),heading),p(('취소 사유: '+r['void_reason']+'\n' if r['void_reason'] else '')+r['memo'])])
        story.append(p('클래스별 회차 · 결제 예정',heading))
        story.append(p('출석·지각·결석 후 보강을 회차에 포함합니다. 다음 차수 결제 기간은 기준 회차 완료 후 다음 평일부터 그 주 금요일까지이며 직접 지정한 날짜를 우선합니다.'))
        def due_period(c):
            if not c['due_day']: return '첫 수강료 기록' if c['sequence']==1 else '회차 완료 후 계산'
            return c['due_day']+(' ~ '+c['due_end'] if c['due_end']!=c['due_day'] else '')+(' (직접 지정)' if c['manual_due'] else '')
        for a in accounts:
            story.append(p(s_map[a['student_id']]['name']+' · '+class_name(a['class_id']),heading))
            story.append(p('회차 계산 시작일: '+a['start_day']))
            if a['needs_basis']: story.append(p('클래스 원비·기준 횟수 설정 필요'))
            story.append(table(['대상 / 출석','원비 / 납부','결제 예정일'],[(f"{c['sequence']}차 · {c['attended']}/{c['sessions']}회",f"{c['fee']:,}원 / {c['paid']:,}원",due_period(c)) for c in a['cycles']],[42*mm,72*mm,56*mm]))
    def frame(canvas,doc):
        canvas.saveState(); w,h=A4
        canvas.setFont('Academy',8); canvas.setFillColor(colors.HexColor('#A6A6A6'))
        canvas.drawString(20*mm,h-10*mm,'사고의 실험실 · 학원 관리')
        canvas.drawRightString(w-20*mm,h-10*mm,label)
        canvas.setStrokeColor(BLUE); canvas.setLineWidth(.95*mm)
        canvas.line(20*mm,h-15.5*mm,w-20*mm,h-15.5*mm)
        canvas.setLineWidth(.65*mm); canvas.line(20*mm,17.72*mm,w-20*mm,17.72*mm)
        from reportlab.lib.utils import ImageReader
        logo=ImageReader(str(ROOT/'src/static/logo.png')); iw,ih=logo.getSize()
        canvas.drawImage(logo,20*mm,10*mm,width=32*mm,height=32*mm*ih/iw,mask='auto')
        canvas.drawRightString(w-20*mm,12*mm,'Do your Best'); canvas.restoreState()
    doc=BaseDocTemplate(str(path),pagesize=A4,title=label+' - '+name,author='사고의 실험실')
    content_frame=Frame(20*mm,25*mm,170*mm,A4[1]-50*mm,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)
    doc.addPageTemplates(PageTemplate(id='academy',frames=[content_frame],onPage=frame))
    try: doc.build(story,canvasmaker=NumberedCanvas)
    except Exception:
        if path.exists(): path.unlink()
        raise
    return path
