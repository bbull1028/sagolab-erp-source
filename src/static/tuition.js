'use strict';
const tuitionFilters={scope:'student',student_id:'',class_id:'',q:'',day:''};
let tuitionSaving=false,tuitionPaymentContext=null,tuitionPlanContext=null;
const tuitionAccount=(sid,cid)=>S.tuition.accounts.find(a=>a.student_id===Number(sid)&&a.class_id===Number(cid));
const tuitionTarget=a=>a.cycles.find(c=>c.due_day&&c.balance>0)||a.cycles.find(c=>!c.complete)||a.cycles.at(-1);
const tuitionRecentReceipt=a=>tuitionReceiptList(a.student_id,a.class_id).filter(r=>!r.void_reason).toSorted((x,y)=>y.day.localeCompare(x.day)||y.id-x.id)[0];
function tuitionDueLabel(c,automatic=false){const start=automatic?c.auto_due:c.due_day,end=automatic?c.auto_due_end:c.due_end;return start&&end&&start!==end?`${start} ~ ${end.slice(0,4)===start.slice(0,4)?end.slice(5):end}`:start||'';}
const tuitionDue=a=>a.cycles.filter(c=>c.due_now).reduce((sum,c)=>sum+c.balance,0);
const tuitionOutstanding=sid=>S.tuition.accounts.filter(a=>!sid||a.student_id===Number(sid)).reduce((sum,a)=>sum+tuitionDue(a),0);
const tuitionReceiptList=(sid='',cid='')=>S.tuition.receipts.filter(r=>(!sid||r.student_id===Number(sid))&&(!cid||r.class_id===Number(cid)));
const tuitionPeriodLabel=c=>`${c.sequence}차${c.sequence===1?' (첫 수강료)':''} · ${c.attended}/${c.sessions}회 · ${money(c.fee)}원${c.balance===0?' (납부 완료)':''}`;
const tuitionKey=a=>`${a.student_id}:${a.class_id}`;
function tuitionOverview(){
 const mon=S.today.slice(0,7),cycles=S.tuition.accounts.flatMap(a=>a.cycles),old=S.invoices.filter(i=>i.due<=S.today&&remaining(i)>0);
 return {monthPaid:S.tuition.receipts.filter(r=>!r.void_reason&&r.day.startsWith(mon)).reduce((s,r)=>s+r.amount,0)+S.payments.filter(r=>!r.void_reason&&r.day.startsWith(mon)).reduce((s,r)=>s+r.amount,0),
 balance:tuitionOutstanding()+old.reduce((s,i)=>s+remaining(i),0),dueCount:cycles.filter(c=>c.due_now).length+old.length,
 monthExpected:cycles.filter(c=>c.due_day.startsWith(mon)).reduce((s,c)=>s+c.fee,0)};
}
function tuitionDueSection(){
 const items=S.tuition.accounts.flatMap(a=>a.cycles.filter(c=>c.due_now).map(c=>({a,c}))).sort((x,y)=>x.c.due_day.localeCompare(y.c.due_day));
 return section('결제 확인이 필요한 수강료',table(['학생 / 클래스','대상 / 예정일','남은 금액','관리'],items.slice(0,6).map(({a,c})=>[
 `${person(student(a.student_id))}<span class="cell-sub">${e(cname(a.class_id))}</span>`,`${c.sequence}차 · ${e(tuitionDueLabel(c))}`,`${money(c.balance)}원`,small('납부 입력','tuition-pay',tuitionKey(a))])),
 '<a class="link" href="#tuition">원비 관리 →</a>','출석 회차와 직접 지정한 예정일 기준 · 이미 납부했다면 기록을 입력하세요.');
}
function tuitionDashboardPanel(){
 const f=tuitionOverview();
 return section('이번 달 수강료',`<div class="section-body"><div class="overview-line"><span>실제 납부일 기준</span><strong>${money(f.monthPaid)}원</strong></div><div class="overview-line"><span>이 달 결제 예정 원비</span><strong>${money(f.monthExpected)}원</strong></div><p class="sub">학생별 납부 날짜·금액과 출석 회차를 연결해 확인합니다. 납부 합계는 취소된 기록을 제외합니다.</p></div>`);
}
function tuitionProfile(sid){
 const records=tuitionReceiptList(sid),legacy=S.invoices.filter(i=>i.student_id===Number(sid));
 return section('수강료 납부 기록',tuitionLedger(records),`<a class="button" href="#tuition/${sid}">원비 관리 열기</a>`,'전체 입금 기록 · 실제 납부일 기준')+
 (legacy.length?section('이전 월별 청구 기록',invoiceTable(legacy)):'');
}
function tuitionLedger(records){
 if(!records.length)return empty('아직 납부 기록이 없습니다','실제로 납부한 날짜와 금액을 입력하세요.');
 return `<div class="tuition-ledger">${records.map(r=>`<article class="tuition-payment ${r.void_reason?'void':''}"><div class="row"><strong>${e(r.day)}</strong><strong class="amount">${money(r.amount)}원</strong></div><div>${e(name(r.student_id))} · ${e(cname(r.class_id))}</div><div class="row"><span class="cell-sub">${r.sequence}차 선결제${r.void_reason?' · 취소':''}</span><span>${r.void_reason?'':small('수정','tuition-payment-edit',r.id)+' · '+small('취소','tuition-payment-void',r.id)}</span></div>${r.memo?`<p class="tuition-memo">${e(r.memo)}</p>`:''}${r.void_reason?`<p class="cell-sub">취소 사유: ${e(r.void_reason)}</p>`:''}</article>`).join('')}</div>`;
}
function tuitionAttendance(accounts){
 const result=TuitionAttendance.view(S.attendance,accounts,tuitionFilters.day,S.today,S.tuition.cutoff);
 const stateClass={'출석':'present','지각':'late','보강':'makeup','클리닉':'clinic'};
 const dayLabel=day=>`${Number(day.slice(5,7))}.${day.slice(8)} (${'일월화수목금토'[new Date(day+'T00:00:00Z').getUTCDay()]})`;
 const body=result.rows.length?`<div class="tuition-dates-scroll">${result.rows.map(({account:a,weeks})=>`<article class="tuition-attendance-row"><div class="tuition-attendance-person">${person(student(a.student_id))}<span class="cell-sub">${e(cname(a.class_id))}</span></div><div class="tuition-date-weeks">${weeks.map(w=>`<div class="tuition-week" title="${w.start} (월) ~ ${w.end} (일)">${w.entries.map(d=>`<span class="tuition-date ${stateClass[d.status]}" title="${e(d.day+' · '+d.status)}"><time datetime="${d.day}">${dayLabel(d.day)}</time><strong>${e(d.status)}</strong></span>`).join('')}</div>`).join('')}</div></article>`).join('')}</div>`:empty('이 기간의 출석 기록이 없습니다','출석·지각·보강·클리닉으로 기록한 날이 표시됩니다.');
 return `<div class="tuition-date-range"><strong>${result.start} ~ ${result.end}</strong><span>조회일 기준 최근 6주 · 주간 구분 월~일</span></div>`+body+`<div class="helper">출석·지각·보강은 원비 회차에 포함합니다. 클리닉은 날짜만 표시합니다.<br>공결은 해당 클래스의 공강으로 계산하며, 결석·조퇴와 함께 날짜 목록에서 제외합니다.</div>`;
}
function tuitionAccountsTable(accounts){
 return table(['학생 / 수강 클래스','원비 기준','납부 대상 / 출석','결제 예정 기간','최근 입금','납부 상태','관리'],accounts.map(a=>{
  const c=tuitionTarget(a),due=tuitionDue(a),recent=tuitionRecentReceipt(a),previous=c&&a.cycles.find(p=>p.sequence===c.sequence-1);
  return [`${person(student(a.student_id))}<span class="cell-sub">${e(cname(a.class_id))}</span>`,a.needs_basis?`${badge('기준 설정 필요','amber')}<br>${small('클래스 설정','class-edit',a.class_id)}`:`${money(a.fee)}원 / ${a.sessions}회`,
   c?`${c.sequence}차 · ${c.attended} / ${c.sessions}회<span class="cell-sub">${previous?.complete?e(previous.last_day)+' · 직전 '+previous.sessions+'회 완료':c.first_day?e(c.first_day)+'부터':'수업 전 선결제 가능'}</span>`:'—',
   c?.due_day?`${e(tuitionDueLabel(c))}<span class="cell-sub">${c.manual_due?'직접 지정':'자동 계산'}</span>`:'기준 회차 완료 후 계산',
   recent?`${e(recent.day)}<span class="cell-sub">${money(recent.amount)}원 · ${recent.sequence}차</span>`:'입금 기록 없음',
   due?`${badge('결제 확인','amber')}<span class="cell-sub">${money(due)}원 남음</span>`:c?.paid?badge(c.balance?'부분 납부':'납부 완료',c.balance?'amber':'green'):c?.due_day?badge('납부 예정'):badge(c?.attended?'회차 진행 중':'수업 대기'),
   `<div class="actions">${small('납부 입력','tuition-pay',tuitionKey(a))}${small('회차·예정일','tuition-plan',tuitionKey(a))}${small('회차 내역','tuition-history',tuitionKey(a))}</div>`];
 }));
}
function tuitionPage(){
 const f=tuitionFilters;f.day ||= S.today;
 const ready=f.scope==='student'?!!f.student_id:!!f.class_id;
 const accounts=S.tuition.accounts.filter(a=>(!f.student_id||a.student_id===Number(f.student_id))&&(!f.class_id||a.class_id===Number(f.class_id)));
 const eligible=new Set(S.tuition.accounts.filter(a=>!f.class_id||a.class_id===Number(f.class_id)).map(a=>a.student_id));
 const pupils=S.students.filter(s=>(!f.class_id||eligible.has(s.id))&&(matches(s,f.q)||s.id===Number(f.student_id)));
 const records=ready?tuitionReceiptList(f.student_id,f.class_id):[],total=records.filter(r=>!r.void_reason).reduce((s,r)=>s+r.amount,0);
 const controls=`<section class="section"><div class="filters tuition-filters"><div class="tuition-mode">${btn('학생별 조회','tuition-mode','student',f.scope!=='student')}${btn('클래스별 조회','tuition-mode','class',f.scope!=='class')}</div>${filter('학생 검색',`<input id="tuition-student-search" value="${e(f.q)}" placeholder="이름 · 학교 · 연락처">`)}${filter('학생',`<select id="tuition-student">${opts(pupils.map(s=>[s.id,`${s.name} · ${s.school} ${s.grade} (#${s.id})`]),f.student_id,f.scope==='student'?'학생 선택':'전체 수강생')}</select>`)}${filter('클래스',`<select id="tuition-class">${classOpts(f.class_id,true)}</select>`)}</div></section>`;
 const title=head('원비 관리','납부 기록과 실제 출석을 나란히 확인하고, 수업 회차에 맞춰 다음 결제일을 관리하세요.',ready?btn('납부 기록 PDF','tuition-pdf'):'');
 if(!ready)return title+controls+section('납부 기록 · 출석 날짜',empty(f.scope==='student'?'학생을 선택하세요':'클래스를 선택하세요','출석 회차는 2026년 10월 1일부터 계산하며, 그 이전 입금도 기록할 수 있습니다.'));
 const dateActions=`<div class="tuition-query-date"><label>조회일<input id="tuition-query-day" type="date" value="${f.day}" min="${S.tuition.cutoff}" max="${S.today}"></label>${small('오늘','tuition-current')}</div>`;
 const legacy=S.invoices.filter(i=>(!f.student_id||i.student_id===Number(f.student_id))&&(!f.class_id||i.class_id===Number(f.class_id)));
 return title+controls+`<div class="tuition-workspace">`+
 section('수강료 납부 기록',`<div class="tuition-total"><span>납부 합계</span><strong>${money(total)}원</strong></div>`+tuitionLedger(records),btn('+ 납부 입력','tuition-pay','',false),'전체 입금 기록 · 취소 제외')+
 section('최근 6주 출석 날짜',tuitionAttendance(accounts),dateActions,'학생 이름 옆에 실제로 온 날짜만 표시합니다.')+`</div>`+
 section('클래스별 결제 예정',tuitionAccountsTable(accounts),'','기준 횟수를 채우면 다음 차수 결제 기간을 표시합니다. 실제 입금일은 납부 기록에 입력하세요.')+
 (legacy.length?section('이전 월별 청구 기록',invoiceTable(legacy)):'');
}
function tuitionDateField(key,label,value,required=true,max='',min='2026-10-01'){
 return `<label class="field"><span>${label}</span><input name="${key}" type="date" value="${e(value)}" ${min?`min="${min}"`:""} ${max?`max="${max}"`:''} ${required?'required':''}></label>`;
}
async function tuitionWrite(url,data,method='POST'){
 tuitionSaving=true;try{return await api(url,data,method);}finally{tuitionSaving=false;}
}
function tuitionPaymentOptions(){
 const sid=$('[name="tuition_student"]').value,cid=$('[name="tuition_class"]').value;
 const a=tuitionAccount(sid,cid),target=a&&tuitionTarget(a);
 $('[name="sequence"]').innerHTML=opts((a?.cycles||[]).map(c=>[c.sequence,tuitionPeriodLabel(c)]),target?.sequence,'납부 대상 선택');
 $('#tuition-pay-hint').textContent=a?.needs_basis?'먼저 클래스 수정에서 원비와 기준 횟수를 입력하세요.':a?'이전 날짜의 입금도 입력할 수 있습니다. 첫 수강료는 1차, 이후 입금은 해당 차수를 선택하세요.':'학생과 수강 클래스를 선택하세요.';
 $('[name="amount"]').value=target?.balance||'';
 $('#save-modal').disabled=!a?.cycles.length;
}
function editTuitionPayment(key='',ident=null){
 const old=ident?S.tuition.receipts.find(r=>r.id===Number(ident)):null;
 if(old){modal('납부 기록 수정',`<p class="note">${e(name(old.student_id))} · ${e(cname(old.class_id))} · ${old.sequence}차</p><div class="form-grid">`+tuitionDateField('day','실제 입금일',old.day,true,S.today,'')+field('amount','납부 금액 (원)',old.amount,'number',{required:true,min:1})+field('memo','메모 (선택)',old.memo,'textarea',{full:true,max:1000})+'</div>',d=>tuitionWrite('/api/tuition/receipts/'+old.id,d,'PUT'));return;}
 const [sid,cid]=key?key.split(':'):[tuitionFilters.student_id,tuitionFilters.class_id];
 const choices=S.tuition.accounts.filter(a=>(!sid||a.student_id===Number(sid))&&(!cid||a.class_id===Number(cid)));
 const ids=new Set(choices.map(a=>a.student_id)),classIds=new Set(choices.map(a=>a.class_id));
 const selectedClass=cid||(classIds.size===1?[...classIds][0]:'');
 tuitionPaymentContext={key:crypto.randomUUID()};
 modal('수강료 납부 입력',`<div id="tuition-payment-form" class="form-grid">`+field('tuition_student','학생',sid,'select',{required:true,items:S.students.filter(s=>ids.has(s.id)).map(s=>[s.id,s.name+' · '+s.school+' (#'+s.id+')'])})+
 field('tuition_class','수강 클래스',selectedClass,'select',{required:true,items:S.classes.filter(c=>classIds.has(c.id)).map(c=>[c.id,c.name])})+
 field('sequence','납부 대상 (수업 묶음)','','select',{required:true,full:true,items:[]})+
 tuitionDateField('day','실제 입금일',S.today,true,S.today,'')+field('amount','납부 금액 (원)','','number',{required:true,min:1})+field('memo','메모 (선택)','','textarea',{full:true,max:1000})+`</div><p class="form-help" id="tuition-pay-hint"></p>`,
 d=>tuitionWrite('/api/tuition/receipts',{student_id:d.tuition_student,class_id:d.tuition_class,sequence:d.sequence,day:d.day,amount:d.amount,memo:d.memo,request_key:tuitionPaymentContext.key}));
 tuitionPaymentOptions();
}
function editTuitionPlan(key){
 const a=tuitionAccount(...key.split(':'));if(!a)return;
 tuitionPlanContext=a;const target=tuitionTarget(a);
 modal('회차 기준 · 결제 예정일',`<p class="note">${e(name(a.student_id))} · ${e(cname(a.class_id))}</p><div class="form-grid">`+
 tuitionDateField('start_day','첫 회차 계산 시작일',a.start_day,true,S.today)+
 (target?field('sequence','결제 대상',target.sequence,'select',{required:true,items:a.cycles.map(c=>[c.sequence,tuitionPeriodLabel(c)])})+tuitionDateField('due_day','결제 예정일 (직접 지정)',target.manual_due?target.due_day:'',false):'')+
 `</div><p class="form-help" id="tuition-due-hint">${target?'자동 예정일: '+e(tuitionDueLabel(target,true)||'기준 회차 완료 후 계산')+' · 날짜를 비워 두면 자동 계산합니다.':'클래스 원비·기준 횟수를 설정하면 예정일을 계산합니다.'}</p><p class="form-help">시작일을 바꾸면 출석의 회차 배정이 다시 계산됩니다. 기존 납부 날짜·금액은 유지됩니다.</p>`,
 d=>tuitionWrite('/api/tuition/plans',{student_id:a.student_id,class_id:a.class_id,...d}));
}
async function tuitionAction(action,id){
 const f=tuitionFilters;
 if(action==='tuition-mode'){f.scope=id;f.student_id='';f.class_id='';f.q='';render();}
 if(action==='tuition-pay')editTuitionPayment(id);
 if(action==='tuition-payment-edit')editTuitionPayment('',Number(id));
 if(action==='tuition-payment-void')modal('납부 기록 취소',field('reason','취소 사유','','textarea',{required:true,full:true,max:500})+'<p class="form-help">납부 합계에서 제외하며 원래 기록은 남깁니다.</p>',d=>tuitionWrite('/api/tuition/receipts/'+id,d,'DELETE'),'기록 취소');
 if(action==='tuition-plan')editTuitionPlan(id);
 if(action==='tuition-history'){
  const a=tuitionAccount(...id.split(':'));modal('회차별 납부 · 출석',`<p class="note">${e(name(a.student_id))} · ${e(cname(a.class_id))} · ${e(a.start_day)}부터</p>`+table(['대상 / 출석','수업 기간','원비 / 납부','결제 예정'],a.cycles.map(c=>[`${c.sequence}차 · ${c.attended}/${c.sessions}회`,c.first_day?`${c.first_day}<br>~ ${c.last_day}`:'수업 전',`${money(c.fee)}원<br>${money(c.paid)}원${c.overpaid?`<span class="cell-sub">초과 납부 ${money(c.overpaid)}원</span>`:''}`,tuitionDueLabel(c)||(c.sequence===1?'첫 수강료 기록':'기준 회차 완료 후 계산')])));
 }
 if(action==='tuition-current'){f.day=S.today;render();}
 if(action==='tuition-pdf'){
  const params=new URLSearchParams();if(f.student_id)params.set('student_id',f.student_id);if(f.class_id)params.set('class_id',f.class_id);
  const r=await requestApi('/api/tuition/pdf?'+params);if(!r.ok)throw new Error((await r.json()).error||'PDF 생성 실패');
  const link=document.createElement('a');link.href=URL.createObjectURL(await r.blob());link.download='수강료_납부기록.pdf';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000);toast('납부 기록 PDF를 내려받았습니다.');
 }
}
document.addEventListener('change',event=>{
 const t=event.target,f=tuitionFilters;
 if(t.id==='tuition-student'){f.student_id=t.value;render();}
 if(t.id==='tuition-class'){f.class_id=t.value;if(f.student_id&&!tuitionAccount(f.student_id,f.class_id)&&f.class_id)f.student_id='';render();}
 if(t.id==='tuition-query-day'){if(t.value&&t.validity.valid)f.day=t.value;render();}
 if(t.closest('#tuition-payment-form')){
  if(t.name==='tuition_student'||t.name==='tuition_class')tuitionPaymentOptions();
  if(t.name==='sequence'){const a=tuitionAccount($('[name="tuition_student"]').value,$('[name="tuition_class"]').value),c=a?.cycles.find(c=>c.sequence===Number(t.value));$('[name="amount"]').value=c?.balance||'';}
 }
 if(t.name==='sequence'&&$('#tuition-due-hint')){const c=tuitionPlanContext.cycles.find(c=>c.sequence===Number(t.value));$('[name="due_day"]').value=c?.manual_due?c.due_day:'';$('#tuition-due-hint').textContent='자동 예정일: '+(c?tuitionDueLabel(c,true)||'기준 회차 완료 후 계산':'기준 회차 완료 후 계산')+' · 날짜를 비워 두면 자동 계산합니다.';}
});
document.addEventListener('input',event=>{
 if(event.target.id!=='tuition-student-search')return;
 const f=tuitionFilters;f.q=event.target.value;
 const ids=new Set(S.tuition.accounts.filter(a=>!f.class_id||a.class_id===Number(f.class_id)).map(a=>a.student_id));
 $('#tuition-student').innerHTML=opts(S.students.filter(s=>(!f.class_id||ids.has(s.id))&&(matches(s,f.q)||s.id===Number(f.student_id))).map(s=>[s.id,`${s.name} · ${s.school} ${s.grade} (#${s.id})`]),f.student_id,f.scope==='student'?'학생 선택':'전체 수강생');
});
