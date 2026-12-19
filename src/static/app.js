'use strict';
const ROOT=document.body.dataset.root||'';
async function requestApi(url,options){const r=await fetch(ROOT+url,options);if(r.status===401){location.assign(ROOT+'/login');throw new Error('다시 로그인하세요.');}return r;}
let S, page='dashboard', studentId=null, profileTab='consultations', modalSave=null, dirty=false, attendanceDirty=false;
const F={lessons:{day:'',month:'',scope:'all'},students:{q:'',status:'재원',class_id:''},attendance:{month:'',class_id:'',student_id:'',scope:'class'},tuition:{month:'',q:'',status:'all',class_id:''},consultations:{q:''},classes:{q:'',active:'1'}};
const attendanceDraft=new Map();let selectedAttendance=null,attendanceSaving=false;
function resetAttendance(){attendanceDraft.clear();selectedAttendance=null;attendanceDirty=false;}
const $=s=>document.querySelector(s);
const e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=v=>Number(v||0).toLocaleString('ko-KR');
const student=id=>S.students.find(s=>s.id===Number(id));
const historicalStudent=id=>student(id)||S.deleted_students?.find(s=>s.id===Number(id));
const cls=id=>S.classes.find(c=>c.id===Number(id));
const name=id=>historicalStudent(id)?.name||'학생 없음';
const cname=id=>cls(id)?.name||'개별';
const activeAt=(r,d=S.today)=>r.start<=d&&(!r.end||r.end>=d);
const memberships=(id,d=S.today)=>S.enrollments.filter(r=>r.student_id===Number(id)&&activeAt(r,d));
const paid=i=>S.payments.filter(p=>p.invoice_id===i.id&&!p.void_reason).reduce((a,p)=>a+p.amount,0);
const remaining=i=>i.amount-paid(i);
const status=i=>remaining(i)===0?'완납':paid(i)>0?'부분 납부':i.due<S.today?'기한 초과':'미납';
const contains=(s,q)=>s.toLowerCase().includes(q.toLowerCase().trim());
const matches=(s,q)=>contains([s.name,s.school,s.grade,s.phone,s.guardian,s.guardian_phone].join(' '),q);
const badge=(t,c='')=>`<span class="badge ${c}">${e(t)}</span>`;
const payBadge=i=>badge(status(i),remaining(i)===0?'green':i.due<S.today?'red':'amber');
const btn=(label,action,id='',secondary=true)=>`<button type="button" class="button ${secondary?'secondary':''}" data-action="${action}" data-id="${e(id)}">${label}</button>`;
const small=(label,action,id='')=>`<button type="button" class="link" data-action="${action}" data-id="${e(id)}">${label}</button>`;
const photoUrl=s=>ROOT+`/api/students/${s.id}/photo?v=${e(s.photo_revision)}`;
const portrait=(s,large=false)=>s.photo_revision?`<img class="student-photo ${large?'large':''}" src="${photoUrl(s)}" alt="${e(s.name)} 사진" loading="lazy">`:`<span class="student-photo photo-empty ${large?'large':''}" aria-label="사진 미등록">사진<br>없음</span>`;
const person=(s,withPhoto=false)=>s.deleted_at?`<span>${e(s.name)} ${badge('삭제 목록','gray')}</span>`:`<a class="student-name ${withPhoto?'with-photo':''}" href="#student/${s.id}">${withPhoto?`<span>${e(s.name)}</span>${portrait(s)}`:`<span class="avatar">${e(s.name.slice(0,1))}</span>${e(s.name)}`}</a>`;
const empty=(title,desc='등록한 기록이 이곳에 표시됩니다.')=>`<div class="empty"><strong>${title}</strong>${desc}</div>`;
const opts=(items,value,emptyLabel='전체')=>(emptyLabel!==null?`<option value="">${emptyLabel}</option>`:'')+items.map(x=>`<option value="${e(x[0])}" ${String(value)===String(x[0])?'selected':''}>${e(x[1])}</option>`).join('');
const classOpts=(value,all=true)=>opts(S.classes.map(c=>[c.id,c.name+(c.active?'':' (종료)')]),value,all?'전체 클래스':null);
const studentOpts=(value,all=true)=>opts(S.students.map(s=>[s.id,`${s.name} · ${s.school||'학교 미입력'} ${s.grade} (#${s.id})`]),value,all?'학생 선택':null);
const filter=(label,html)=>`<label>${label}${html}</label>`;
const head=(title,sub,actions='',eyebrow='ACADEMY WORKSPACE')=>`<div class="page-head"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1><p class="sub">${sub}</p></div><div class="actions">${actions}</div></div>`;
const section=(title,body,action='',sub='')=>`<section class="section"><div class="section-head"><div><h2>${title}</h2>${sub?`<div class="sub">${sub}</div>`:''}</div><div class="actions">${action}</div></div>${body}</section>`;
const table=(headers,rows)=>rows.length?`<div class="table-wrap"><table><thead><tr>${headers.map(h=>`<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:empty('아직 기록이 없습니다');
function toast(message){$('#toast').textContent=message;$('#toast').style.display='block';clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').style.display='none',6500);}
async function api(url,data,method='POST'){
 const response=await requestApi(url,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':S.csrf},body:JSON.stringify(data)});
 const result=await response.json().catch(()=>({error:'처리 중 오류가 발생했습니다. 다시 시도하세요.'}));
 if(!response.ok)throw new Error(result.error||'저장에 실패했습니다.');return result;
}
async function refresh(){const r=await requestApi('/api/state');if(!r.ok)throw new Error('기록을 불러오지 못했습니다.');const initial=!S;S=await r.json();F.attendance.month ||= S.today.slice(0,7);if(initial)F.attendance.class_id=String(S.classes.find(c=>c.active)?.id||'');F.tuition.month ||= S.today.slice(0,7);render();}
let previousHash=location.hash;
function nav(){
 if(tuitionSaving){history.replaceState(null,'',previousHash||'#tuition');toast('납부 기록 저장이 끝날 때까지 기다려 주세요.');return;}
 if(journalSaving){history.replaceState(null,'',previousHash||'#consultations');toast('기록 저장이 끝날 때까지 기다려 주세요.');return;}
 if(lessonSaving){history.replaceState(null,'',previousHash||'#classes');toast('수업 일지 저장이 끝날 때까지 기다려 주세요.');return;}
 if($('#modal').open&&($('#lesson-editor')||$('#journal-edit'))){if(dirty&&!confirm('작성 중인 내용을 닫고 이동할까요?')){history.replaceState(null,'',previousHash||'#classes');return;}$('#modal').close();dirty=false;}
 if(!gradeMayLeave()){history.replaceState(null,'',previousHash||'#grades');return;}
 if(attendanceSaving){history.replaceState(null,'',previousHash||'#attendance');toast('출결 저장이 끝날 때까지 기다려 주세요.');return;}
 if(attendanceDirty&&!confirm('저장하지 않은 출결이 있습니다. 이동할까요?')){history.replaceState(null,'',previousHash||'#attendance');return;}
 resetAttendance();previousHash=location.hash;
 F.students.trash=false;
 const parts=location.hash.slice(1).split('/');page=parts[0]||'dashboard';studentId=parts[1]?Number(parts[1]):null;
 lessonClassId=page==='lessons'&&parts[1]?Number(parts[1]):null;
 if(page==='lessons'){
  window.scrollTo(0,0);
  F.lessons.scope='all';
  if(/^\d{4}-\d\d-\d\d$/.test(parts[2]||'')&&Number.isFinite(Date.parse(parts[2]))&&
     new Date(parts[2]).toISOString().slice(0,10)===parts[2])F.lessons.day=parts[2];
 }
 if(page==='consultations'&&parts[1])journalStudentId=Number(parts[1]);
 if(page==='tuition'&&parts[1]){tuitionFilters.scope='student';tuitionFilters.student_id=String(Number(parts[1]));tuitionFilters.class_id='';tuitionFilters.q='';}
 if(page==='exports'&&parts[1]){exportOptions.student_id=String(Number(parts[1]));exportOptions.q='';}
 if(!['dashboard','students','student','classes','lessons','attendance','grades','tuition','consultations','exports'].includes(page))page='dashboard';
 if(S)render();
}
function render(){
 document.querySelectorAll('#nav a').forEach(a=>a.classList.toggle('active',a.dataset.page===(page==='student'?'students':page==='lessons'?'classes':page)));
 const pages={dashboard:dashboard,students:studentsPage,student:profilePage,classes:classesPage,lessons:lessonsPage,attendance:attendancePage,grades:gradesPage,tuition:tuitionPage,consultations:journalPage,exports:exportsPage};
 $('#main').innerHTML=pages[page]();
}
function stats(items){return `<div class="cards">${items.map(i=>`<div class="stat ${i[4]||''}"><div class="stat-label">${i[0]}</div><div class="stat-icon">${i[5]||'◫'}</div><div class="stat-value">${i[1]}<small>${i[2]}</small></div><div class="stat-note">${i[3]}</div></div>`).join('')}</div>`;}
function dashboard(){
 const mon=S.today.slice(0,7), financial=tuitionOverview(),received=financial.monthPaid;
 const logs=S.consultations.toSorted((a,b)=>b.day.localeCompare(a.day)||b.id-a.id).slice(0,4);
 const att=S.attendance.filter(a=>a.day===S.today);
 const upcoming=S.consultations.filter(c=>c.next_date&&!c.done).toSorted((a,b)=>a.next_date.localeCompare(b.next_date)).slice(0,4);
 return head('오늘의 학원 운영','학생의 기록부터 원비 현황까지, 필요한 정보를 한눈에 확인하세요.',btn('+ 학생 등록','student-new','',false),`${S.today.replaceAll('-',' . ')} · INSIGHT LAB`)+stats([
 ['전체 재원생',S.students.filter(s=>s.status==='재원').length,'명',`운영 중인 클래스 ${S.classes.filter(c=>c.active).length}개`,'accent','♙'],
 ['오늘 출석 / 지각',att.filter(a=>['출석','지각'].includes(a.status)).length,'건',`오늘 입력된 출결 ${att.length}건 · 수업별 집계`,'','✓'],
 ['이번 달 납부액',money(received),'원',`${mon} 실제 납부일 기준`,'accent','₩'],
 ['결제 확인 금액',money(financial.balance),'원',`예정일 도래 ${financial.dueCount}건`,'warn','!']])+`<div class="columns"><div>`+
 tuitionDueSection()+
 section('다가오는 상담',upcoming.length?upcoming.map(c=>`<div class="list-item"><div class="row"><a href="#student/${c.student_id}">${e(name(c.student_id))} <span class="muted">· ${e(c.title)}</span></a>${badge(c.next_date,c.next_date<S.today?'red':'')}</div><div class="cell-sub">${e(c.followup||'후속 상담 예정')}</div></div>`).join(''):empty('예정된 상담이 없습니다','기존 상담 기록의 후속 일정이 표시됩니다.'),'<a class="link" href="#consultations">학생 일지 →</a>')+`</div><div>`+
 section('최근 학생 일지',logs.length?logs.map(c=>`<div class="list-item"><div class="row"><a href="#consultations/${c.student_id}">${e(name(c.student_id))}</a><span class="cell-sub">${e(c.day)}</span></div><p class="journal-preview">${e(c.content)}</p></div>`).join(''):empty('첫 기록을 남겨 보세요','학생을 선택하고 편하게 글을 쓰세요.'),small('학생 일지 열기','consultation-new'))+
 tuitionDashboardPanel()+`</div></div>`;
}
const studentAction=(s,label,action,color)=>`<button type="button" class="soft-action ${color}" data-action="${action}" data-id="${s.id}" aria-label="${e(s.name)} ${label}">${label}</button>`;
function studentsPage(){
 const f=F.students,deleted=S.deleted_students||[];
 const tools=btn('삭제 목록 ('+deleted.length+')','student-trash')+btn('재원생 명부 PDF','pdf-roster')+btn('+ 학생 등록','student-new','',false);
 if(f.trash){
  const rows=deleted.filter(s=>matches(s,f.trashQuery||''));
  return head('삭제 목록','복구하면 삭제 전 재원 상태와 수강 기록이 그대로 돌아옵니다.',btn('학생 목록','student-list'))+
   `<section class="section student-list student-bin"><div class="filters">${filter('삭제 학생 검색',`<input id="trash-search" data-filter="students.trashQuery" value="${e(f.trashQuery)}" placeholder="이름 · 학교 · 연락처">`)}<span class="sub">${rows.length}명</span></div>`+
   (rows.length?table(['학생','학교 / 학년','삭제 전 상태','삭제 일시','관리'],rows.map(s=>[
    `<strong>${e(s.name)}</strong><span class="cell-sub">학생번호 #${s.id}</span>`,
    `${e(s.school)||'-'} <span class="cell-sub">${e(s.grade)}</span>`,badge(s.status,'gray'),
    e(s.deleted_at.slice(0,16).replace('T',' ')),studentAction(s,'복구','student-restore','mint')])):
    deleted.length?empty('검색 결과가 없습니다','다른 이름이나 학교로 검색해 주세요.'):empty('삭제 목록이 비어 있습니다','학생을 삭제하면 여기에 보관됩니다.'))+'</section>';
 }
 const list=S.students.filter(s=>(!f.status||s.status===f.status)&&matches(s,f.q)&&(!f.class_id||memberships(s.id).some(x=>x.class_id===Number(f.class_id))));
 return head('학생 관리','재원생 정보와 수강, 출결, 원비, 학생 일지를 연결합니다.',tools)+
 `<section class="section student-list"><div class="filters">${filter('학생 검색',`<input id="student-search" data-filter="students.q" value="${e(f.q)}" placeholder="이름 · 학교 · 연락처">`)}${filter('재원 상태',`<select data-filter="students.status">${opts(['재원','휴원','퇴원','상담'].map(x=>[x,x]),f.status)}</select>`)}${filter('클래스',`<select data-filter="students.class_id">${classOpts(f.class_id)}</select>`)}<span class="sub">${list.length}명</span></div>`+
 table(['학생','학교 / 학년','수강 클래스','보호자 연락처','상태','관리'],list.map(s=>[person(s,true),`${e(s.school)||'-'}<span class="cell-sub">${e(s.grade)}</span>`,memberships(s.id).map(x=>badge(cname(x.class_id))).join(' ')||'<span class="muted">개별 관리</span>',`${e(s.guardian_phone)||'-'}<span class="cell-sub">${e(s.guardian)}</span>`,badge(s.status,s.status==='재원'?'green':'gray'),`<div class="student-actions">${studentAction(s,'일지 쓰기','consultation-new','sky')}${studentAction(s,'수정','student-edit','lilac')}${studentAction(s,'삭제','student-delete','rose')}</div>`]))+`</section>`;
}
async function changeStudentTrash(id,restore){
 const s=(restore?S.deleted_students:S.students)?.find(x=>x.id===Number(id));
 if(!s||!S.deleted_students)throw new Error('학생 목록을 새로고침해 주세요.');
 const who=[s.name,s.school,s.grade,'학생번호 #'+s.id].filter(Boolean).join(' · ');
 const question=restore?`삭제 전 ‘${s.status}’ 상태로 복구할까요?`:'삭제 목록으로 옮길까요?\n수강·출결·원비·성적·일지는 보존되며 언제든 복구할 수 있습니다.';
 if(!confirm(who+'\n\n'+question))return;
 if(restore)await api('/api/students/'+s.id+'/restore',{deleted_at:s.deleted_at});
 else await api('/api/students/'+s.id,{},'DELETE');
 try{await refresh();}
 catch{toast('처리됐습니다. 새로고침해서 목록을 확인해 주세요.');return;}
 toast(restore?`${s.name} 학생을 ‘${s.status}’ 상태로 복구했습니다.`:`${s.name} 학생을 삭제 목록으로 옮겼습니다.`);
}
function profilePage(){
 const s=student(studentId);if(!s)return head('학생을 찾을 수 없습니다','학생 목록에서 다시 선택하세요.')+'<a class="button" href="#students">학생 목록</a>';
 const invoices=S.invoices.filter(i=>i.student_id===s.id),logs=S.consultations.filter(c=>c.student_id===s.id);
 const info=[['학교 / 학년',s.school+' '+s.grade],['학생 연락처',s.phone],['보호자',s.guardian],['보호자 연락처',s.guardian_phone],['입원일',s.joined],['생년월일',s.birthday]];
 let body='';
 if(profileTab==='consultations')body=section('학생 일지',journalPanel(s.id));
 if(profileTab==='lessons')body=section('수업 일지',lessonCards(S.lessons.filter(x=>x.student_ids.includes(s.id)),true),'','이 학생과 연결된 클래스 수업 기록입니다.');
 if(profileTab==='attendance'){
  const records=AttendanceSheet.joinedRecords(S).filter(a=>a.student_id===s.id).toSorted((a,b)=>b.day.localeCompare(a.day));
  body=section('출결 이력',table(['날짜','클래스','상태','메모'],records.map(a=>[e(a.day),e(cname(a.class_id)),(a.status?badge(a.status,a.status==='결석'?'red':'green'):'')+attendanceFeeBadges(a),e(a.memo)])),btn('월별 출석부 / PDF','student-attendance',s.id));
 }
 if(profileTab==='tuition')body=tuitionProfile(s.id);
 if(profileTab==='info'){
  body=section('개인 정보',`<div class="profile-info">${info.map(([k,v])=>`<div><div class="info-label">${k}</div><div class="info-value">${e(v)||'-'}</div></div>`).join('')}</div><div class="section-body"><div class="info-label">주소</div><p>${e(s.address)||'-'}</p><div class="info-label">학생 메모</div><p class="long">${e(s.memo)||'등록된 메모 없음'}</p></div>`,btn('정보 수정','student-edit',s.id))+
   section('수강 이력',table(['클래스','수강 시작','수강 종료','관리'],S.enrollments.filter(x=>x.student_id===s.id).map(x=>[e(cname(x.class_id)),e(x.start),e(x.end||'수강 중'),small('기간 수정','enrollment-edit',x.id)])),btn('+ 수강 등록','enrollment-new',s.id));
 }
 return head(`<div class="profile"><span>${e(s.name)} ${badge(s.status,s.status==='재원'?'green':'gray')}</span>${portrait(s,true)}</div>`,`${e(s.school)} ${e(s.grade)} · 학생번호 #${s.id}`,`<a class="button secondary" href="#students">학생 목록</a>`+`<a class="button secondary" href="#exports/${s.id}">월간 기록 PDF</a>`+btn('학생 카드 PDF','pdf-student',s.id)+btn('성적 관리','student-grades',s.id)+btn('정보 수정','student-edit',s.id),'STUDENT PROFILE')+
 `<div class="sub">수강 클래스 &nbsp; ${memberships(s.id).map(x=>badge(cname(x.class_id))).join(' ')||'개별 관리'} &nbsp; · &nbsp; 미납 ${money(tuitionOutstanding(s.id)+invoices.reduce((a,i)=>a+remaining(i),0))}원 &nbsp; · &nbsp; 일지 ${logs.length}건</div>`+
 `<div class="tabs">${[['consultations','학생 일지'],['attendance','출결 기록'],['lessons','수업 일지'],['tuition','원비 내역'],['info','개인 정보 · 수강']].map(([v,t])=>`<button class="tab ${profileTab===v?'active':''}" data-action="profile-tab" data-id="${v}">${t}</button>`).join('')}</div>`+body;
}
function classCard(c){
 const count=S.enrollments.filter(x=>x.class_id===c.id&&activeAt(x)&&student(x.student_id)?.status==='재원').length;
 const icon=path=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
 return `<article class="class-card">
  <div class="title-row"><span class="class-tag">${e(c.subject)||'CLASS'}</span>${badge(c.active?'운영 중':'운영 종료',c.active?'green':'gray')}</div>
  <h2>${e(c.name)}</h2>
  <div class="class-details">담당 &nbsp; ${e(c.teacher)||'미지정'}<br>일정 &nbsp; ${e(c.schedule)||'미입력'}<br>강의실 &nbsp; ${e(c.room)||'미입력'}<br>원비 &nbsp; ${money(c.fee)}원${c.fee_sessions?` · ${e(c.fee_sessions)}회 기준`:''}</div>
  <div class="class-tools" role="group" aria-label="${e(c.name)} 관리">
   <button type="button" class="soft-action sky" data-action="class-members" data-id="${c.id}">${icon('M15 21v-2a6 6 0 0 0-12 0v2M13 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M17 4a4 4 0 0 1 0 7m0 3a6 6 0 0 1 4 6v1')}수강생 관리</button>
   <a class="soft-action lilac" href="#lessons/${c.id}">${icon('M5 3h15v18H5zM3 7h4m-4 5h4m-4 5h4M11 8h5m-5 4h5m-5 4h3')}수업 일지</a>
   <button type="button" class="soft-action mint" data-action="class-attendance" data-id="${c.id}">${icon('M3 5h18v16H3zM7 3v4m10-4v4M3 10h18m-13 5 3 3 5-5')}출결 입력</button>
   <button type="button" class="soft-action" data-action="class-edit" data-id="${c.id}">${icon('m4 16 12-12a2.8 2.8 0 0 1 4 4L8 20l-5 1zM14 6l4 4')}수정</button>
  </div>
  <div class="class-footer"><span class="sub">재원생 ${count}명</span><button type="button" class="soft-action rose" data-action="class-delete" data-id="${c.id}">삭제 / 종료</button></div>
 </article>`;
}
function classesPage(){
 const f=F.classes;const list=S.classes.filter(c=>(f.active===''||String(c.active)===f.active)&&contains(c.name+' '+c.teacher+' '+c.subject,f.q));
 return head('클래스 관리','수업을 만들고 학생을 배정하세요. 클래스별 출결과 수업 회차별 원비로 연결됩니다.',btn('+ 클래스 추가','class-new','',false))+
 `<div class="section"><div class="filters">${filter('클래스 검색',`<input data-filter="classes.q" id="class-search" value="${e(f.q)}" placeholder="클래스 · 과목 · 담당자">`)}${filter('운영 상태',`<select data-filter="classes.active">${opts([['1','운영 중'],['0','운영 종료']],f.active)}</select>`)}</div></div>`+
 (list.length?`<div class="class-grid">${list.map(classCard).join('')}</div>`:empty('첫 클래스를 만들어 보세요','수업명과 원비·기준 횟수를 등록한 뒤 학생을 배정할 수 있습니다.'));
}
function attendanceGrid(f,list,days,records,selected){
 return list.length?`<div class="attendance-scroll" role="region" aria-label="월별 출결표 · 좌우 스크롤" tabindex="0"><table class="attendance-grid"><caption>${e(days[0])} ~ ${e(days.at(-1))} · ${e(selected?.name||'')} 출결표</caption><thead><tr><th class="attendance-student" scope="col">학생 <span class="muted">${list.length}명</span></th>${days.map((day,index)=>{const week=new Date(day+'T00:00:00Z').getUTCDay();return `<th scope="col" class="${week===0?'sunday':week===6?'saturday':''} ${day===S.today?'is-today':''}"><span class="date-month">${index===0||day.endsWith("-01")?Number(day.slice(5,7))+"월":"&nbsp;"}</span>${Number(day.slice(8))}<span>${'일월화수목금토'[week]}</span></th>`;}).join('')}</tr></thead><tbody>${list.map(s=>`<tr><th scope="row" class="attendance-student"><a href="#student/${s.id}">${e(s.name)}</a><span class="cell-sub">${e(s.school)} ${e(s.grade)}</span></th>${days.map(day=>{
  const key=AttendanceSheet.key(s.id,day),original=records.get(key),value={...original,...attendanceDraft.get(key)},enabled=AttendanceSheet.canEdit(S,f,s.id,day,original);
  return `<td class="${value.fee_due||value.fee_paid?'has-fees':''} ${day===S.today?'is-today':''} ${attendanceDraft.has(key)?'is-edited':''} ${value.status&&value.memo?'has-memo':''}">${enabled?`<select class="sheet-status ${attendanceTone(value.status)}" data-attendance="${s.id}" data-day="${day}" aria-label="${e(s.name)} ${day} 출결" title="${e(value.status&&value.memo||'클릭하여 출결 선택 · 아래에서 메모 입력')}">${opts(['출석','지각','결석','보강','클리닉','조퇴','공결'].map(x=>[x,x]),value.status||'','미입력')}</select><span class="attendance-fee-badges">${attendanceFeeBadges(value,true)}</span>`:`<span class="not-enrolled" title="클래스 미배정" aria-label="클래스 미배정">—</span>`}</td>`;
 }).join('')}</tr>`).join('')}</tbody></table></div>`:empty(selected?'배정된 학생이 없습니다':'클래스 또는 학생을 선택하세요','클래스 관리에서 학생을 배정하면 출결표에 자동으로 표시됩니다.');
}
function attendancePage(){
 const f=F.attendance,list=AttendanceSheet.roster(S,f),timeline=AttendanceSheet.timeline(S,f),records=AttendanceSheet.records(S,f);
 if(!f.start){f.start=timeline.start;f.month=timeline.start.slice(0,7);}
 const grid=attendanceGrid(f,list,timeline.days,records,f.scope==='class'?cls(f.class_id):student(f.student_id));
 return head('월별 출결 관리','왼쪽은 학생, 오른쪽은 날짜입니다. 날짜 칸에서 출결을 선택한 뒤 저장하세요.',btn('월별 출석부 PDF','pdf-attendance')+btn('빈 출석부 PDF','pdf-attendance-blank'))+
 `<section class="section" id="attendance-panel"><div class="filters attendance-filters">${filter('입력 방식',`<select data-filter="attendance.scope">${opts([['class','클래스별'],['student','학생 개별']],f.scope,null)}</select>`)}${f.scope==='class'?filter('클래스 선택',`<select data-filter="attendance.class_id">${opts(S.classes.map(c=>[c.id,c.name+(c.active?'':' (종료)')]),f.class_id,'클래스 선택')}</select>`):filter('학생 선택',`<select data-filter="attendance.student_id">${studentOpts(f.student_id)}</select>`)}<div class="month-switch">${btn('◀ 이전 달','attendance-month','-1')}<label>출결 월<input type="month" data-filter="attendance.month" value="${f.month}" min="1900-01" max="9998-12" required></label>${btn('다음 달 ▶','attendance-month','1')}${btn('이번 달','attendance-current')}</div><button type="button" class="button" data-action="attendance-save" ${attendanceDirty?'':'disabled'}>출결 저장</button></div>
 <div class="attendance-guide"><div>${badge('출석','green')} ${badge('지각','amber')} ${badge('결석','red')} ${badge('보강')} ${badge('클리닉','clinic')} ${badge('수강료 발생','fee-due')} ${badge('수강료 납부','fee-paid')} <span>빈칸: 미입력</span></div><span id="attendance-changes" role="status">${attendanceDraft.size?attendanceDraft.size+'칸 변경 · 저장 필요':'저장된 출결'}</span></div>${grid}
 <div class="attendance-timeline"><div class="timeline-heading"><strong>날짜 이동</strong><span id="attendance-visible-range">${timeline.start} ~ ${timeline.end}</span><span>한 번에 31일 · 월을 넘어 이어집니다</span></div><div class="timeline-slider"><button type="button" class="button secondary" data-action="attendance-slide" data-id="-1" aria-label="하루 이전" ${timeline.start==='1900-01-01'?'disabled':''}>◀</button><input id="attendance-date-slider" type="range" min="0" max="${timeline.maxOffset}" step="1" value="${timeline.offset}" aria-label="출결 날짜 가로 이동" aria-valuetext="${timeline.start}부터 ${timeline.end}까지"><button type="button" class="button secondary" data-action="attendance-slide" data-id="1" aria-label="하루 다음" ${timeline.start==='9998-12-01'?'disabled':''}>▶</button></div><div class="timeline-bounds"><span id="attendance-range-first">${timeline.first}</span><span>양끝까지 옮기면 과거·미래 날짜가 더 이어집니다</span><span id="attendance-range-last">${timeline.last}</span></div></div>
 <div class="attendance-note-panel"><strong id="attendance-selection">날짜 칸을 선택하면 이곳에서 메모를 남길 수 있습니다.</strong><div class="attendance-note-controls"><input id="attendance-memo" aria-label="선택한 출결 메모" maxlength="1000" placeholder="지각 사유 · 보강 내용 등 (선택)" disabled><button type="button" class="button secondary" id="attendance-all" data-action="attendance-all" disabled>선택일 빈칸 출석</button></div><div class="attendance-fee-controls"><strong>수강료 표시</strong><label><input type="checkbox" id="attendance-fee-due" data-attendance-fee="fee_due" disabled>수강료 발생</label><label><input type="checkbox" id="attendance-fee-paid" data-attendance-fee="fee_paid" disabled>수강료 납부</label><span>선택한 날짜에 함께 표시할 수 있습니다.</span></div></div><div class="helper">${f.scope==='class'?'클래스 관리의 학생 배정과 연동됩니다. 수강 시작·종료일에 관계없이 모든 날짜에 입력할 수 있습니다.':'개별 출결은 클래스 수업의 출결과 별도로 저장됩니다.'} 미입력은 출결만 지우며 수강료 표시는 체크를 해제하여 지웁니다. 수강료 표시는 원비 장부 금액에 자동 반영되지 않습니다. 메모가 있는 칸은 보라색 점으로 표시합니다. PDF는 위에서 선택한 출결 월로 출력합니다.</div></section>`;
}
function attendanceFeeBadges(value,compact=false){return [['fee_due','수강료 발생','발생','fee-due'],['fee_paid','수강료 납부','납부','fee-paid']].filter(([key])=>value[key]).map(([,label,short,tone])=>`<span class="badge ${tone}" title="${label}" aria-label="${label}">${compact?short:label}</span>`).join(' ');}
function attendanceTone(status){return ({'출석':'att-present','지각':'att-late','결석':'att-absent','보강':'att-makeup','조퇴':'att-early','공결':'att-excused','클리닉':'att-clinic'})[status]||'att-empty';}
function attendanceValue(sid,day){return {status:'',memo:'',...AttendanceSheet.records(S,F.attendance).get(AttendanceSheet.key(sid,day)),...attendanceDraft.get(AttendanceSheet.key(sid,day))};}
function selectAttendance(target){
 selectedAttendance={sid:Number(target.dataset.attendance),day:target.dataset.day};
 const value=attendanceValue(selectedAttendance.sid,selectedAttendance.day);
 $('#attendance-selection').textContent=`${name(selectedAttendance.sid)} · ${selectedAttendance.day} · ${value.status||'미입력'}`;
 $('#attendance-memo').value=value.memo||'';$('#attendance-memo').disabled=!value.status;$('#attendance-all').disabled=false;
 for(const [key,id] of [['fee_due','attendance-fee-due'],['fee_paid','attendance-fee-paid']]){const input=$('#'+id);input.checked=!!value[key];input.disabled=false;}
 document.querySelectorAll('.attendance-grid .is-selected').forEach(x=>x.classList.remove('is-selected'));target.closest('td').classList.add('is-selected');
}
function updateAttendance(sid,day,values){
 const key=AttendanceSheet.key(sid,day),original=AttendanceSheet.records(S,F.attendance).get(key)||{status:'',memo:''},value={...attendanceValue(sid,day),...values};
 const changes=AttendanceSheet.changes(original,value);
 if(!Object.keys(changes).length)attendanceDraft.delete(key);
 else attendanceDraft.set(key,{student_id:sid,class_id:F.attendance.scope==='class'?Number(F.attendance.class_id):null,day,...changes});
 attendanceDirty=attendanceDraft.size>0;
 const control=document.querySelector(`[data-attendance="${sid}"][data-day="${day}"]`);
 if(control){control.value=value.status;control.className='sheet-status '+attendanceTone(value.status);control.title=value.status&&value.memo||'클릭하여 출결 선택 · 아래에서 메모 입력';control.closest('td').classList.toggle('is-edited',attendanceDraft.has(key));control.closest('td').classList.toggle('has-memo',!!value.memo&&!!value.status);control.closest('td').classList.toggle('has-fees',!!value.fee_due||!!value.fee_paid);control.closest('td').querySelector('.attendance-fee-badges').innerHTML=attendanceFeeBadges(value,true);}
 $('#attendance-changes').textContent=attendanceDraft.size?attendanceDraft.size+'칸 변경 · 저장 필요':'저장된 출결';
 document.querySelector('[data-action="attendance-save"]').disabled=!attendanceDirty;
}
function changeAttendanceMonth(value){
 if(value<'1900-01'||value>'9998-12'){toast('1900년부터 9998년까지 선택할 수 있습니다.');return;}
 selectedAttendance=null;F.attendance.month=value;F.attendance.start=value+'-01';render();
}
function slideAttendance(offset){
 const f=F.attendance,range=AttendanceSheet.timeline(S,f);
 f.start=AttendanceSheet.addDays(range.first,offset);
 const next=AttendanceSheet.timeline(S,f);f.start=next.start;f.month=next.start.slice(0,7);
 const timeline=AttendanceSheet.timeline(S,f),scroll=$('.attendance-scroll'),left=scroll?.scrollLeft||0,top=scroll?.scrollTop||0;
 if(scroll){const fragment=document.createElement('template');fragment.innerHTML=attendanceGrid(f,AttendanceSheet.roster(S,f),timeline.days,AttendanceSheet.records(S,f),f.scope==='class'?cls(f.class_id):student(f.student_id));scroll.innerHTML=fragment.content.querySelector('.attendance-scroll').innerHTML;scroll.scrollLeft=left;scroll.scrollTop=top;}
 selectedAttendance=null;$('#attendance-selection').textContent='날짜 칸을 선택하면 이곳에서 메모를 남길 수 있습니다.';$('#attendance-memo').value='';$('#attendance-memo').disabled=true;$('#attendance-all').disabled=true;
 for(const input of document.querySelectorAll('[data-attendance-fee]')){input.checked=false;input.disabled=true;}
 updateAttendanceSlider(timeline);
}
function updateAttendanceSlider(timeline){
 const slider=$('#attendance-date-slider');slider.max=timeline.maxOffset;slider.value=timeline.offset;slider.setAttribute('aria-valuetext',`${timeline.start}부터 ${timeline.end}까지`);
 $('#attendance-visible-range').textContent=`${timeline.start} ~ ${timeline.end}`;
 document.querySelector('[data-filter="attendance.month"]').value=F.attendance.month;
 $('#attendance-range-first').textContent=timeline.first;$('#attendance-range-last').textContent=timeline.last;
 document.querySelector('[data-action="attendance-slide"][data-id="-1"]').disabled=timeline.start==='1900-01-01';
 document.querySelector('[data-action="attendance-slide"][data-id="1"]').disabled=timeline.start==='9998-12-01';
}
function invoiceTable(invoices){return table(['학생 / 청구','청구 월 / 기한','청구액','입금액 / 최근 입금일','미납액','상태 / 관리'],invoices.toSorted((a,b)=>b.month.localeCompare(a.month)||b.id-a.id).map(i=>{
 const ps=S.payments.filter(p=>p.invoice_id===i.id&&!p.void_reason).map(p=>p.day).sort();
 return [person(historicalStudent(i.student_id))+`<span class="cell-sub">${e(i.title)} · ${e(cname(i.class_id))}</span>`,`${e(i.month)}<span class="cell-sub">${e(i.due)}까지</span>`,`<span class="amount">${money(i.amount)}원</span>`,`<span class="amount">${money(paid(i))}원</span><span class="cell-sub">${ps.at(-1)||'입금 기록 없음'}</span>`,`<span class="amount">${money(remaining(i))}원</span>`,`${payBadge(i)}<div class="actions">${remaining(i)>0?small('입금 기록','payment-new',i.id):''}${small('상세','invoice-detail',i.id)}</div>`];}));}
function field(key,label,value='',type='text',options={}){
 const {required=false,full=false,items=null,max=200,min=0,numberMax=100000000}=options;
 let control=type==='select'?`<select name="${key}" ${required?'required':''}>${opts(items,value,required?'선택하세요':null)}</select>`:type==='textarea'?`<textarea name="${key}" maxlength="${max}" ${required?'required':''}>${e(value)}</textarea>`:`<input name="${key}" type="${type}" value="${e(value)}" ${required?'required':''} ${type==='number'?`min="${min}" max="${numberMax}" step="1"`:`maxlength="${max}"`}>`;
 return `<label class="field ${full?'full':''}"><span>${label}${required?' <span class="required">*</span>':''}</span>${control}</label>`;
}
function hidden(k,v){return `<input type="hidden" name="${k}" value="${e(v)}">`;}
function modal(title,html,save=null,button='저장'){
 $('#modal-title').textContent=title;$('#modal-body').innerHTML=html;$('#form-error').textContent='';$('#save-modal').textContent=button;$('#save-modal').hidden=!save;$('#cancel-modal').textContent=save?'취소':'닫기';modalSave=save;dirty=false;if(!$('#modal').open)$('#modal').showModal();
}
function closeModal(){if(tuitionSaving){toast('납부 기록 저장이 끝날 때까지 기다려 주세요.');return;}if(journalSaving){toast('기록 저장이 끝날 때까지 기다려 주세요.');return;}if(lessonSaving){toast('수업 일지 저장이 끝날 때까지 기다려 주세요.');return;}if(gradeSaving){toast('PDF 저장이 끝날 때까지 기다려 주세요.');return;}if(dirty&&!confirm('작성 중인 내용을 닫을까요? 저장하지 않은 내용은 사라집니다.'))return;$('#modal').close();dirty=false;}
async function preparePhoto(file){
 if(!['image/jpeg','image/png','image/webp'].includes(file.type))throw new Error('JPG, PNG, WebP 사진을 선택하세요.');
 if(file.size>10*1024*1024)throw new Error('사진은 10MB 이하로 선택하세요.');
 const data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('사진 파일을 읽지 못했습니다.'));reader.readAsDataURL(file);});
 const img=new Image();img.src=data;
 try{await img.decode();}catch{throw new Error('사진을 열 수 없습니다. 다른 파일을 선택하세요.');}
 if(img.naturalWidth*img.naturalHeight>48_000_000)throw new Error('사진 해상도를 줄여 다시 선택하세요.');
 const scale=Math.min(1,720/img.naturalWidth,960/img.naturalHeight),canvas=document.createElement('canvas');
 canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
 const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);
 return canvas.toDataURL('image/jpeg',0.88);
}
function editStudent(id){
 const s=student(id)||{joined:S.today,status:'재원'};
 let photoChange,photoError='',pending=null,selection=0;
 modal(id?'학생 정보 수정':'새 학생 등록',`<div class="form-grid">`+
 `<div class="field full photo-editor" id="student-photo-editor"><div id="photo-preview">${portrait(s,true)}</div><div class="photo-controls"><label class="field"><span>학생 사진</span><input id="student-photo-file" type="file" accept="image/jpeg,image/png,image/webp"></label><p class="form-help">JPG · PNG · WebP / 최대 10MB<br>사진은 저장 버튼을 누르면 반영됩니다.</p><button type="button" class="button secondary" id="remove-photo">사진 삭제</button><p id="photo-status" role="status"></p></div></div>`+
 field('name','학생 이름',s.name,'text',{required:true})+field('status','재원 상태',s.status,'select',{items:['재원','휴원','퇴원','상담'].map(x=>[x,x])})+
 field('school','학교',s.school)+field('grade','학년',s.grade)+field('phone','학생 연락처',s.phone,'tel')+field('birthday','생년월일',s.birthday,'date')+
 field('guardian','보호자 성명 / 관계',s.guardian)+field('guardian_phone','보호자 연락처',s.guardian_phone,'tel')+field('joined','입원일',s.joined,'date',{required:true})+
 field('address','주소',s.address,'text',{full:true})+field('memo','학생 메모',s.memo,'textarea',{full:true,max:3000})+`</div>`,async d=>{
  if(pending)await pending;if(photoError)throw new Error(photoError);if(photoChange!==undefined)d.photo=photoChange;
  const r=await api('/api/students'+(id?'/'+id:''),d,id?'PUT':'POST');if(!id){page='student';studentId=r.id;profileTab='info';location.hash='student/'+r.id;}return r;
 });
 const panel=$('#student-photo-editor'),input=$('#student-photo-file'),preview=$('#photo-preview'),status=$('#photo-status');
 input.addEventListener('change',()=>{
  const file=input.files[0];if(!file)return;const current=++selection;dirty=true;photoError='';status.textContent='사진을 준비하고 있습니다…';
  pending=preparePhoto(file).then(data=>{if(current!==selection||!panel.isConnected)return;photoChange=data;preview.innerHTML=`<img class="student-photo large" src="${data}" alt="선택한 학생 사진 미리보기">`;status.textContent='저장하면 사진이 반영됩니다.';}).catch(err=>{if(current!==selection||!panel.isConnected)return;photoError=err.message;status.textContent=err.message;});
 });
 $('#remove-photo').addEventListener('click',()=>{selection++;pending=null;photoChange=null;photoError='';input.value='';preview.innerHTML=portrait({},true);status.textContent='저장하면 사진이 삭제됩니다.';dirty=true;});
}
function editClass(id){const c=cls(id)||{fee:0,active:1};modal(id?'클래스 수정':'클래스 추가',`<div class="form-grid">`+
 field('name','클래스 이름',c.name,'text',{required:true,max:150})+field('subject','과목 / 과정',c.subject,'text',{max:150})+field('teacher','담당 강사',c.teacher,'text',{max:150})+field('schedule','수업 요일 / 시간',c.schedule,'text',{max:150})+field('room','강의실',c.room,'text',{max:150})+field('fee','기본 원비 (원)',c.fee,'number',{required:true})+field('fee_sessions','원비 기준 횟수 (회)',c.fee_sessions,'number',{min:1,numberMax:999})+field('active','운영 상태',c.active,'select',{items:[[1,'운영 중'],[0,'운영 종료']]})+field('memo','메모',c.memo,'textarea',{full:true,max:3000})+`</div><p class="form-help">예: 4회 수업 기준 원비라면 4를 입력하세요. 비워 두면 횟수를 표시하지 않습니다.</p>`,d=>api('/api/classes'+(id?'/'+id:''),d,id?'PUT':'POST'));}
function editEnrollment(id,sid,cid){
 const r=S.enrollments.find(x=>x.id===Number(id))||{student_id:sid||'',class_id:cid||'',start:S.today,end:''};
 modal(id?'수강 기간 수정':'학생 수강 등록',`<div class="form-grid">`+
 (id?hidden('student_id',r.student_id)+hidden('class_id',r.class_id)+`<p class="field full">${e(name(r.student_id))} · ${e(cname(r.class_id))}</p>`:field('student_id','학생',r.student_id,'select',{required:true,items:S.students.filter(s=>s.status==='재원').map(s=>[s.id,`${s.name} · ${s.school} (#${s.id})`])})+field('class_id','클래스',r.class_id,'select',{required:true,items:S.classes.filter(c=>c.active).map(c=>[c.id,c.name])}))+
 field('start','수강 시작일',r.start,'date',{required:true})+field('end','수강 종료일 (비워두면 수강 중)',r.end,'date')+`</div><p class="form-help">종료일 당일까지 수강생으로 표시됩니다. 지난 출결은 계속 보존됩니다.</p>`,d=>api('/api/enrollments'+(id?'/'+id:''),d,id?'PUT':'POST'));
}
function editInvoice(id,sid){
 const i=S.invoices.find(x=>x.id===Number(id))||{student_id:sid||'',month:F.tuition.month,class_id:'',title:'개별 수강료',amount:0,due:S.today};
 modal(id?'청구 수정':'원비 개별 청구',`<div class="form-grid">`+
 (id?hidden('student_id',i.student_id)+hidden('class_id',i.class_id??'')+hidden('month',i.month)+`<p class="field full">${e(name(i.student_id))} · ${e(cname(i.class_id))} · ${e(i.month)}</p>`:field('student_id','학생',i.student_id,'select',{required:true,items:S.students.map(s=>[s.id,`${s.name} · ${s.school} (#${s.id})`])})+field('class_id','클래스',i.class_id??'','select',{items:[['','개별 / 클래스 없음'],...S.classes.map(c=>[c.id,c.name])]})+field('month','청구 월',i.month,'month',{required:true}))+
 field('title','청구 내역',i.title,'text',{required:true,max:150})+field('amount','청구액 (원)',i.amount,'number',{required:true})+field('due','납부 기한',i.due,'date',{required:true})+field('memo','메모',i.memo,'textarea',{full:true,max:1000})+`</div><p class="form-help">한 학생의 같은 클래스·같은 월 청구는 한 건입니다. 추가 비용·할인은 해당 청구액과 메모를 수정하세요.</p>`,d=>api('/api/invoices'+(id?'/'+id:''),d,id?'PUT':'POST'));
}
function editPayment(id,iid){
 const p=S.payments.find(x=>x.id===Number(id));const i=S.invoices.find(x=>x.id===Number(p?.invoice_id||iid));
 if(!i)return;const value=p||{day:S.today,amount:remaining(i),method:'계좌이체'};
 modal(id?'입금 기록 수정':'원비 입금 기록',`<div class="note">${e(name(i.student_id))} · ${e(i.title)} (${i.month})<br>청구 ${money(i.amount)}원 / 현재 미납 ${money(remaining(i))}원</div><div class="form-grid">`+hidden('invoice_id',i.id)+field('day','실제 입금일',value.day,'date',{required:true})+field('amount','이번 입금액 (원)',value.amount,'number',{required:true})+field('method','납부 방법',value.method,'select',{items:['계좌이체','카드','현금','기타'].map(x=>[x,x])})+field('payer','입금자명',value.payer,'text',{max:150})+field('memo','입금 메모',value.memo,'textarea',{full:true,max:1000})+`</div>`,d=>api('/api/payments'+(id?'/'+id:''),d,id?'PUT':'POST'));
}
function invoiceDetail(id){
 const i=S.invoices.find(x=>x.id===Number(id));const ps=S.payments.filter(p=>p.invoice_id===i.id).toSorted((a,b)=>b.day.localeCompare(a.day)||b.id-a.id);
 modal('청구 · 입금 상세',`<div class="title-row"><h3>${e(name(i.student_id))} · ${e(i.title)}</h3>${payBadge(i)}</div><p class="sub">${e(i.month)} / 납부 기한 ${e(i.due)}</p><div class="subtle-line"></div><p>청구 ${money(i.amount)}원 · 입금 ${money(paid(i))}원 · 미납 ${money(remaining(i))}원</p><p class="consult-content">${e(i.memo)}</p><div class="actions">${remaining(i)>0?btn('입금 기록','payment-new',i.id,false):''}${btn('청구 수정','invoice-edit',i.id)}${btn('청구 삭제','invoice-delete',i.id)}</div><div class="subtle-line"></div><h3>입금 이력</h3>`+table(['실제 입금일','금액 / 방법','입금자 / 메모','관리'],ps.map(p=>[e(p.day),`${money(p.amount)}원<br>${e(p.method)}`,`${e(p.payer)}<span class="cell-sub">${e(p.void_reason?'취소: '+p.void_reason:p.memo)}</span>`,p.void_reason?badge('취소','gray'):small('수정','payment-edit',p.id)+' · '+small('취소','payment-void',p.id)])));
}

async function downloadPdf(kind,params={}){
 toast('PDF를 만들고 있습니다…');
 const url='/api/pdf/'+kind+'?'+new URLSearchParams(params);
 const r=await requestApi(url);if(!r.ok){const x=await r.json();throw new Error(x.error||'PDF 생성 실패');}
 const blob=await r.blob(),link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=({attendance:'출석부',student:'학생관리카드',consultations:'학생일지',tuition:'원비대장',roster:'재원생명부'})[kind]+'.pdf';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000);
 toast('PDF를 만들었습니다. 다운로드와 함께 프로그램의 출력 폴더에도 보관됩니다.');
}
async function action(a,id){
 if(a==='export-download')return exportDownload();
 if(a.startsWith('tuition-'))return tuitionAction(a,id);
 if(a.startsWith('journal-'))return journalAction(a,id);
 if(a.startsWith('lesson-'))return lessonAction(a,id);
 if(a.startsWith('grade-')||a.startsWith('exam-')||a==='student-grades')return gradeAction(a,id);
 switch(a){
 case 'student-new':editStudent();break;
 case 'student-edit':editStudent(Number(id));break;
 case 'student-trash':case 'student-list':F.students.trash=a==='student-trash';F.students.trashQuery='';render();window.scrollTo(0,0);break;
 case 'student-delete':case 'student-restore':await changeStudentTrash(id,a==='student-restore');break;
 case 'profile-tab':profileTab=id;render();break;
 case 'class-new':editClass();break;
 case 'class-edit':editClass(Number(id));break;
 case 'class-delete':if(confirm('이 클래스를 삭제할까요? 수강·출결·원비·강의 이력이 있으면 기록을 보존하고 운영 종료로 전환합니다.')){await api('/api/classes/'+id,{},'DELETE');await refresh();toast('클래스 처리를 완료했습니다.');}break;
 case 'class-members':{
  const c=cls(id);const members=S.enrollments.filter(x=>x.class_id===c.id).toSorted((a,b)=>Number(!!a.end)-Number(!!b.end));
  modal(c.name+' · 수강생',`<div class="actions">${btn('+ 학생 배정','class-enroll',c.id,false)}<a class="button secondary" href="#lessons/${c.id}">수업 일지</a></div><div class="subtle-line"></div>`+table(['학생','시작일','종료일','관리'],members.map(r=>[person(student(r.student_id)),e(r.start),e(r.end||'수강 중'),small('기간 수정','enrollment-edit',r.id)])));break;}
 case 'class-enroll':editEnrollment(null,null,id);break;
 case 'enrollment-new':editEnrollment(null,id);break;
 case 'enrollment-edit':editEnrollment(id);break;
 case 'class-attendance':F.attendance.scope='class';F.attendance.class_id=id;F.attendance.start='';F.attendance.rangeStart='';F.attendance.rangeEnd='';location.hash='attendance';break;
 case 'student-attendance':F.attendance.scope='student';F.attendance.student_id=id;F.attendance.start='';F.attendance.rangeStart='';F.attendance.rangeEnd='';location.hash='attendance';break;
 case 'attendance-slide':slideAttendance(AttendanceSheet.timeline(S,F.attendance).offset+Number(id));break;
 case 'attendance-month':changeAttendanceMonth(AttendanceSheet.shiftMonth(F.attendance.month,Number(id)));break;
 case 'attendance-current':changeAttendanceMonth(S.today.slice(0,7));break;
 case 'attendance-all':{
  if(!selectedAttendance)return;let count=0;
  document.querySelectorAll(`[data-attendance][data-day="${selectedAttendance.day}"]`).forEach(x=>{if(!x.value){updateAttendance(Number(x.dataset.attendance),x.dataset.day,{status:'출석'});count++;}});
  const active=document.querySelector(`[data-attendance="${selectedAttendance.sid}"][data-day="${selectedAttendance.day}"]`);if(active)selectAttendance(active);
  toast(`${selectedAttendance.day} 미입력 ${count}칸을 출석으로 선택했습니다. 출결 저장을 눌러 주세요.`);break;}
 case 'attendance-save':{
  if(!attendanceDraft.size)return;const entries=[...attendanceDraft.values()],scroll=$('.attendance-scroll'),left=scroll?.scrollLeft||0,top=scroll?.scrollTop||0;
  attendanceSaving=true;document.querySelectorAll('#attendance-panel select,#attendance-panel input,#attendance-panel button').forEach(x=>x.disabled=true);
  try{await api('/api/attendance',{entries});resetAttendance();await refresh();toast(`${entries.length}칸의 출결을 저장했습니다.`);}
  finally{attendanceSaving=false;render();if($('.attendance-scroll')){$('.attendance-scroll').scrollLeft=left;$('.attendance-scroll').scrollTop=top;}}break;}
 case 'invoice-new':editInvoice(null,id);break;
 case 'invoice-edit':editInvoice(id);break;
 case 'invoice-detail':invoiceDetail(id);break;
 case 'invoice-delete':if(confirm('입금 이력이 없는 청구만 삭제할 수 있습니다. 이 청구를 삭제할까요?')){await api('/api/invoices/'+id,{},'DELETE');$('#modal').close();await refresh();toast('청구를 삭제했습니다.');}break;
 case 'billing-new':modal('클래스 월 원비 일괄 청구',`<div class="form-grid">`+field('class_id','클래스','','select',{required:true,full:true,items:S.classes.filter(c=>c.active).map(c=>[c.id,c.name+' · '+money(c.fee)+'원'])})+field('month','청구 월',F.tuition.month,'month',{required:true})+field('due','납부 기한',S.today,'date',{required:true})+`</div><p class="form-help">선택 월에 수강 기간이 겹치는 현재 재원생에게 기본 원비 전액을 청구합니다. 중도 입원·할인 금액은 생성 후 개별 수정하세요. 기존 청구는 중복 생성하지 않습니다.</p>`,d=>api('/api/billing',d),'청구 생성');break;
 case 'payment-new':editPayment(null,id);break;
 case 'payment-edit':editPayment(id);break;
 case 'payment-void':modal('입금 기록 취소',field('reason','취소 사유','','textarea',{required:true,full:true,max:500})+'<p class="form-help">기록은 남기고 수납 합계에서 제외합니다. 실제 은행 환불을 실행하는 기능은 아닙니다.</p>',d=>api('/api/payments/'+id,d,'DELETE'),'입금 취소');break;
 case 'consultation-new':journalOpen(id);break;
 case 'consultation-edit':editJournal(id);break;
 case 'consultation-delete':if(confirm('이 기록을 삭제할까요? 삭제 후 화면에서 되돌릴 수 없습니다.')){await api('/api/consultations/'+id,{},'DELETE');await refresh();toast('기록을 삭제했습니다.');}break;
 case 'consultation-done':{const c=S.consultations.find(x=>x.id===Number(id));await api('/api/consultations/'+id,{...c,done:c.done?0:1},'PUT');await refresh();toast('후속 조치 상태를 변경했습니다.');break;}
 case 'pdf-roster':await downloadPdf('roster',F.students.class_id?{class_id:F.students.class_id}:{});break;
 case 'pdf-consultations':await downloadPdf('consultations',{student_id:id});break;
 case 'pdf-student':modal('학생 관리 카드 출력',field('month','포함할 원비 청구 월',S.today.slice(0,7),'month',{required:true}),async d=>{await downloadPdf('student',{student_id:id,month:d.month});return {message:'학생 관리 카드를 출력했습니다.'};},'PDF 만들기');break;
 case 'pdf-tuition':await downloadPdf('tuition',{month:F.tuition.month,...(F.tuition.class_id?{class_id:F.tuition.class_id}:{})});break;
 case 'pdf-attendance':case 'pdf-attendance-blank':{
  const f=F.attendance;if(f.scope==='class'&&!f.class_id||f.scope==='student'&&!f.student_id){toast('클래스 또는 학생을 먼저 선택하세요.');return;}
  if(attendanceDirty&&!confirm('저장하지 않은 출결은 PDF에 포함되지 않습니다. 저장된 기록으로 출력할까요?'))return;
  await downloadPdf('attendance',{month:f.month,blank:a.endsWith('blank')?'1':'0',...(f.scope==='class'?{class_id:f.class_id}:{student_id:f.student_id})});break;}
 }
}
document.addEventListener('click',async event=>{
 const link=event.target.closest('a[href^="#"]');
 if((attendanceSaving||gradeSaving||lessonSaving||journalSaving||tuitionSaving)&&(link||event.target.closest('[data-action]'))){event.preventDefault();toast('저장이 끝날 때까지 기다려 주세요.');return;}
 if(link&&!gradeMayLeave()){event.preventDefault();return;}
 if(link){if(attendanceDirty&&!confirm('저장하지 않은 출결이 있습니다. 이동할까요?')){event.preventDefault();return;}resetAttendance();if($('#modal').open){if(dirty&&!confirm('작성 중인 내용을 닫고 이동할까요?')){event.preventDefault();return;}$('#modal').close();dirty=false;}}
 const b=event.target.closest('[data-action]');if(!b)return;
 b.disabled=true;try{await action(b.dataset.action,b.dataset.id);}catch(err){toast(err.message);}finally{if(b.dataset.action==='attendance-slide')updateAttendanceSlider(AttendanceSheet.timeline(S,F.attendance));else b.disabled=false;}
});
document.addEventListener('change',event=>{
 const target=event.target;
 if(target.dataset.attendanceFee&&selectedAttendance){updateAttendance(selectedAttendance.sid,selectedAttendance.day,{[target.dataset.attendanceFee]:target.checked});return;}
 if(target.id==='attendance-date-slider'){Object.assign(F.attendance,AttendanceSheet.extendRange(AttendanceSheet.timeline(S,F.attendance)));updateAttendanceSlider(AttendanceSheet.timeline(S,F.attendance));return;}
 if(target.matches('[data-attendance]')){updateAttendance(Number(target.dataset.attendance),target.dataset.day,{status:target.value});selectAttendance(target);return;}
 if(target.dataset.filter){
  const [group,key]=target.dataset.filter.split('.');
  if((key==='day'||key==='month')&&(!target.value||!target.validity.valid)){target.value=F[group][key];return;}
  if(group==='attendance'&&key==='month'){changeAttendanceMonth(target.value);target.value=F.attendance.month;return;}
  if(attendanceDirty&&!confirm('저장하지 않은 출결이 있습니다. 조회 조건을 변경할까요?')){target.value=F[group][key];return;}
  resetAttendance();
  if(group==='attendance'){F.attendance.start='';F.attendance.rangeStart='';F.attendance.rangeEnd='';}
  F[group][key]=key==='pending'?target.value==='true':target.value;render();
 }
});
let searchTimer;
document.addEventListener('focusin',event=>{if(event.target.matches('[data-attendance]'))selectAttendance(event.target);});
document.addEventListener('input',event=>{
 if(event.target.id==='attendance-date-slider'){slideAttendance(Number(event.target.value));return;}
 if(event.target.id==='attendance-memo'&&selectedAttendance)updateAttendance(selectedAttendance.sid,selectedAttendance.day,{memo:event.target.value});
 if(event.target.closest('#modal-form'))dirty=true;
 if(event.target.dataset.filter&&event.target.type==='text'){
  clearTimeout(searchTimer);const t=event.target;
  searchTimer=setTimeout(()=>{const [group,key]=t.dataset.filter.split('.');F[group][key]=t.value;const pos=t.selectionStart;render();if(t.id){const next=document.getElementById(t.id);if(next){next.focus();next.setSelectionRange(pos,pos);}}},250);
 }
 if(event.target.id==='global-search'){
  clearTimeout(searchTimer);searchTimer=setTimeout(()=>{
   if(attendanceDirty||gradeDirty||gradeSaving||lessonSaving||journalSaving||($('#lesson-editor')&&dirty)){toast('작성 중인 내용을 저장한 후 학생을 검색하세요.');return;}
   F.students.q=event.target.value;F.students.status='';F.students.class_id='';F.students.trash=false;
   if(page==='students')render();else location.hash='students';
  },200);
 }
});
$('#modal-form').addEventListener('submit',async event=>{
 event.preventDefault();if(!modalSave||gradeSaving||lessonSaving||journalSaving||tuitionSaving)return;const data=Object.fromEntries(new FormData(event.target));$('#save-modal').disabled=true;$('#form-error').textContent='';
 try{const result=await modalSave(data);dirty=false;$('#modal').close();await refresh();toast(result?.message||'저장했습니다.');}
 catch(err){$('#form-error').textContent=err.message;}
 finally{$('#save-modal').disabled=false;}
});
$('#close-modal').addEventListener('click',closeModal);$('#cancel-modal').addEventListener('click',closeModal);
$('#modal').addEventListener('cancel',event=>{event.preventDefault();closeModal();});
$('#backup').addEventListener('click',async()=>{try{const r=await api('/api/backup',{});toast(r.message+' '+r.path);}catch(err){toast(err.message);}});
window.addEventListener('hashchange',nav);
window.addEventListener('beforeunload',event=>{if(dirty||attendanceDirty||gradeDirty||gradeSaving||lessonSaving||journalSaving||tuitionSaving||journalHasDraft()||lessonDrafts.size){event.preventDefault();event.returnValue='';}});
document.addEventListener('keydown',event=>{if(event.key==='/'&&!event.target.matches('input,textarea,select')){event.preventDefault();$('#global-search').focus();}});
nav();refresh().catch(err=>{$('#main').innerHTML=empty('프로그램에 연결할 수 없습니다',e(err.message)+' 실행 바로가기로 다시 시작해 주세요.');});
