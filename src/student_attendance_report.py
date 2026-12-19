"""Create a one-page TEST4-style attendance sheet from an exported snapshot."""
import argparse
import json
from collections import Counter
from datetime import date,timedelta
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Table,TableStyle

ROOT=Path(__file__).resolve().parents[1]
NAVY=colors.HexColor('#203A7B')
BLUE=colors.HexColor('#3057B9')
INK=colors.HexColor('#171A20')
GRAY=colors.HexColor('#777777')
PALE=colors.HexColor('#EEF3FF')


def make_sheet(source,output,logo):
    data=json.loads(Path(source).read_text(encoding='utf-8-sig'))
    student=data['student'];records=data['records']
    start=date.fromisoformat(data['first_attendance']);end=date.fromisoformat(data['through'])
    days=[start+timedelta(days=i) for i in range((end-start).days+1)]
    if not 1<=len(days)<=31:
        raise ValueError('This one-page sheet supports up to 31 calendar days')
    classes={r['class_id']:r['class_name'] for r in records}
    keys=sorted(classes,key=lambda x:(x is None,x or 0))
    if len(keys)!=3:
        raise ValueError('Review the layout when the number of classes is not three')
    lookup={(r['day'],r['class_id']):r for r in records}
    assert len(lookup)==len(records),'Duplicate date/class records'
    assert all(start<=date.fromisoformat(r['day'])<=end for r in records)
    present={'출석','지각','조퇴','보강','클리닉'}
    attended={r['day'] for r in records if r['status'] in present}
    hours={day:5 if day.isoformat() in attended and day.weekday()!=5 else 0 for day in days}
    total_hours=sum(hours.values())
    weekday_hours=sum(value for day,value in hours.items() if day.weekday()<5)
    sunday_hours=sum(value for day,value in hours.items() if day.weekday()==6)
    for name,file in [('AttendanceBody','Paperlogy-5Medium.ttf'),('AttendanceBold','Paperlogy-7Bold.ttf')]:
        pdfmetrics.registerFont(TTFont(name,str(ROOT/'assets/fonts'/file)))
    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():
        raise FileExistsError(output)
    canvas=Canvas(str(output),pagesize=A4)
    canvas.setTitle(student['name']+' 출석부 및 자율학습 시간')
    canvas.setAuthor('사고의 실험실')
    w,h=A4

    def text(x,y,value,size=11,bold=False,color=INK,align='left'):
        canvas.setFont('AttendanceBold' if bold else 'AttendanceBody',size)
        canvas.setFillColor(color)
        draw={'left':canvas.drawString,'right':canvas.drawRightString,'center':canvas.drawCentredString}[align]
        draw(x*mm,h-y*mm,value)

    text(20,10,'사고의 실험실 · 학원 관리',9,color=GRAY)
    text(190,10,'학생 출석부',9,color=GRAY,align='right')
    canvas.setStrokeColor(BLUE);canvas.setLineWidth(.95*mm)
    canvas.line(20*mm,h-15.5*mm,190*mm,h-15.5*mm)
    text(20,27,student['name']+' 학생 출석부',20,bold=True,color=NAVY)
    text(190,26,'조회 기준  '+end.strftime('%Y.%m.%d'),10,color=GRAY,align='right')
    text(20,37,f"{student['school']} {student['grade']}학년",11)
    text(20,45,'기간  '+start.strftime('%Y.%m.%d')+' - '+end.strftime('%Y.%m.%d'),11)
    text(190,45,'기록상 첫 등원일부터',10,color=GRAY,align='right')
    counts=Counter(r['status'] for r in records)
    summary='  ·  '.join(f'{status} {counts[status]}회' for status in ('출석','지각','결석','조퇴','보강','공결','클리닉') if counts[status])
    canvas.setFillColor(PALE);canvas.roundRect(20*mm,h-66*mm,170*mm,15*mm,2*mm,stroke=0,fill=1)
    text(24,57,f'자율학습 총 {total_hours}시간',12,bold=True,color=NAVY)
    text(186,57,f'평일 {weekday_hours}시간 · 일요일 {sunday_hours}시간',10,color=NAVY,align='right')
    text(24,63,'수업별 출결  |  '+summary,10,color=GRAY)
    labels=[classes[k].replace('영재고 대비반 ','영재고 대비반\n').replace('한과영 ','한과영\n') for k in keys]
    entries=[['날짜 / 요일']+labels+['자율학습\n시간']]
    for day in days:
        entries.append([day.strftime('%m.%d')+' ('+'월화수목금토일'[day.weekday()]+')']+
                       [lookup.get((day.isoformat(),k),{}).get('status','') for k in keys]+
                       [f'{hours[day]}시간' if hours[day] else '-'])
    row_height=5.7*mm
    table=Table(entries,colWidths=[30*mm,40*mm,40*mm,40*mm,20*mm],rowHeights=[12*mm]+[row_height]*len(days))
    commands=[('FONTNAME',(0,0),(-1,-1),'AttendanceBody'),('FONTSIZE',(0,0),(-1,-1),11),
              ('LEADING',(0,0),(-1,0),14),('FONTNAME',(0,0),(-1,0),'AttendanceBold'),
              ('FONTSIZE',(0,0),(-1,0),10.5),('TEXTCOLOR',(0,0),(-1,0),NAVY),
              ('BACKGROUND',(0,0),(-1,0),PALE),('TEXTCOLOR',(0,1),(-1,-1),INK),
              ('TEXTCOLOR',(-1,1),(-1,-1),NAVY),
              ('ALIGN',(0,0),(-1,-1),'CENTER'),('VALIGN',(0,0),(-1,-1),'MIDDLE'),
              ('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),0),
              ('GRID',(0,0),(-1,-1),.35,colors.HexColor('#DCE2EF')),
              ('LINEBELOW',(0,0),(-1,0),.8,BLUE)]
    for row,day in enumerate(days,1):
        if day.weekday()==5:commands.append(('TEXTCOLOR',(0,row),(0,row),BLUE))
        if day.weekday()==6:commands.append(('TEXTCOLOR',(0,row),(0,row),colors.HexColor('#A84D59')))
        if day.day==1:commands.append(('LINEABOVE',(0,row),(-1,row),.8,BLUE))
        for col,k in enumerate(keys,1):
            status=lookup.get((day.isoformat(),k),{}).get('status')
            if status in ('공결','지각'):
                commands.extend([('BACKGROUND',(col,row),(col,row),PALE),('TEXTCOLOR',(col,row),(col,row),BLUE)])
    table.setStyle(TableStyle(commands))
    _,height=table.wrap(170*mm,h)
    table_bottom=71+height/mm
    if table_bottom>242:
        raise ValueError('Attendance table would exceed the one-page layout')
    table.drawOn(canvas,20*mm,h-table_bottom*mm)
    notes=[(day,lookup.get((day.isoformat(),k))) for day in days for k in keys]
    notes=[(day,r) for day,r in notes if r and r['memo']]
    y=table_bottom+7
    text(20,y,'자율학습: 평일·일요일 등원일 5시간, 토요일 0시간. 같은 날은 한 번만 계산합니다.',9,color=GRAY)
    y+=4.8
    text(20,y,'공결·미입력일은 시간에서 제외했습니다. 빈칸은 결석이 아닌 미입력입니다.',9,color=GRAY)
    y+=6
    for day,r in notes:
        short=r['class_name'].replace('영재고 대비반 ','')
        value=day.strftime('%m.%d')+'  '+short+' | '+r['memo']
        if pdfmetrics.stringWidth(value,'AttendanceBody',9)>170*mm or y>270:
            raise ValueError('Attendance memo needs layout review')
        text(20,y,value,9,color=GRAY);y+=4.8
    canvas.setStrokeColor(BLUE);canvas.setLineWidth(.95*mm)
    canvas.line(20*mm,17.72*mm,190*mm,17.72*mm)
    logo=ImageReader(str(logo));iw,ih=logo.getSize()
    canvas.drawImage(logo,20*mm,10*mm,width=32*mm,height=32*mm*ih/iw,mask='auto')
    text(105,285,'1 / 1',8,color=GRAY,align='center')
    text(190,285,'Do your Best',9,color=GRAY,align='right')
    canvas.showPage();canvas.save()
    return {'output':str(output.resolve()),'from':start.isoformat(),'through':end.isoformat(),
            'calendar_days':len(days),'recorded_dates':len({r['day'] for r in records}),
            'records':len(records),'status_counts':dict(counts),'class_names':list(classes.values()),
            'study_hours':total_hours,'weekday_hours':weekday_hours,'sunday_hours':sunday_hours,
            'daily_hours':{day.isoformat():value for day,value in hours.items()}}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source');parser.add_argument('output');parser.add_argument('--logo',required=True)
    args=parser.parse_args()
    print(json.dumps(make_sheet(args.source,args.output,args.logo),ensure_ascii=False,indent=2))
