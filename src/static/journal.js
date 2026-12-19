'use strict';
let journalStudentId=null,journalSaving=false;
const journalDrafts=new Map();
function journalHasDraft(){return [...journalDrafts.values()].some(value=>value.trim());}
function journalCards(logs){
 if(!logs.length)return empty('아직 남긴 글이 없습니다','짧은 한 줄부터 편하게 남겨 보세요.');
 return `<div class="journal-feed">${logs.toSorted((a,b)=>b.day.localeCompare(a.day)||b.id-a.id).map(c=>`<article class="journal-entry"><div class="journal-entry-top"><time datetime="${e(c.day)}">${e(c.day)}</time><div class="actions">${small('수정','consultation-edit',c.id)} · ${small('삭제','consultation-delete',c.id)}</div></div>${c.kind!=='학생 일지'?`<div class="journal-legacy"><span>${e(c.kind)}${c.counselor?' · '+e(c.counselor):''}</span>${c.title?`<h3>${e(c.title)}</h3>`:''}</div>`:''}<div class="journal-text">${e(c.content)}</div>${c.followup?`<div class="followup"><strong>후속 조치</strong><br>${e(c.followup)}</div>`:''}${c.next_date?`<div class="actions consult-meta">후속 상담 ${e(c.next_date)} ${badge(c.done?'완료':'대기',c.done?'green':'amber')}${small(c.done?'대기로 변경':'완료 처리','consultation-done',c.id)}</div>`:''}</article>`).join('')}</div>`;
}
function journalPanel(sid){
 const s=student(sid);if(!s)return empty('학생을 선택하세요','왼쪽에서 학생을 선택하면 그 학생의 기록장이 열립니다.');
 const logs=S.consultations.filter(c=>c.student_id===s.id),draft=journalDrafts.get(s.id)||'';
 return `<div class="journal-panel"><div class="journal-person"><div><h2>${e(s.name)}의 일지</h2><span class="sub">${e(s.school)} ${e(s.grade)}</span></div><a class="link" href="#student/${s.id}">학생 정보 →</a></div><div class="journal-compose"><label class="sr-only" for="journal-content">${e(s.name)}의 일지 내용</label><textarea id="journal-content" data-student="${s.id}" maxlength="20000" placeholder="오늘 이 학생은 어땠나요?\n공부한 내용, 숙제, 기억해 둘 이야기를 편하게 남겨 주세요.">${e(draft)}</textarea><div class="journal-compose-bottom"><span class="sub">날짜는 자동으로 기록됩니다.</span>${btn('기록 남기기','journal-save',s.id,false)}</div></div><div class="journal-history-label">지난 기록 <span>${logs.length}</span></div>${journalCards(logs)}</div>`;
}
function journalPage(){
 const q=F.consultations.q,students=S.students.filter(s=>matches(s,q)).toSorted((a,b)=>(a.status!=='재원')-(b.status!=='재원')||a.name.localeCompare(b.name,'ko')||a.id-b.id);
 return head('학생 일지','학생 한 명의 하루를 편하게 남기는 개인 기록장입니다.')+`<div class="journal-layout"><aside class="journal-students"><label class="sr-only" for="journal-student-search">일지 학생 검색</label><input id="journal-student-search" data-filter="consultations.q" value="${e(q)}" placeholder="학생 이름 · 학교 검색" aria-label="일지 학생 검색"><div class="journal-student-list">${students.map(s=>`<a href="#consultations/${s.id}" class="journal-student ${journalStudentId===s.id?'selected':''}" ${journalStudentId===s.id?'aria-current="true"':''}><strong>${e(s.name)}</strong><span>${e(s.school)} ${e(s.grade)}${s.status==='재원'?'':' · '+e(s.status)}</span></a>`).join('')||'<p class="sub">검색된 학생이 없습니다.</p>'}</div></aside><section class="section journal-main">${journalPanel(journalStudentId)}</section></div>`;
}
function journalOpen(sid){
 if(sid){journalStudentId=Number(sid);location.hash='consultations/'+sid;}else location.hash='consultations';
}
function editJournal(id){
 const c=S.consultations.find(x=>x.id===Number(id));if(!c)return;
 modal(`${name(c.student_id)} · 기록 수정`,`<p class="sub">${e(c.day)}</p><fieldset class="journal-fieldset" id="journal-edit">${field('content','기록 내용',c.content,'textarea',{required:true,full:true,max:20000})}</fieldset>`,async data=>{
  journalSaving=true;$('#journal-edit').disabled=true;
  try{return await api('/api/consultations/'+c.id,{student_id:c.student_id,content:data.content},'PUT');}
  finally{journalSaving=false;$('#journal-edit').disabled=false;}
 },'수정 저장');
}
async function journalAction(action,id){
 if(action!=='journal-save')return;
 const sid=Number(id),input=$('#journal-content');
 if(!input||Number(input.dataset.student)!==sid)return;
 const content=input.value.trim();if(!content){toast('남길 내용을 적어 주세요.');input.focus();return;}
 journalSaving=true;input.disabled=true;
 try{await api('/api/consultations',{student_id:sid,content});journalDrafts.delete(sid);await refresh();toast('기록을 남겼습니다.');}
 finally{journalSaving=false;const current=$('#journal-content');if(current)current.disabled=false;}
}
document.addEventListener('input',event=>{if(event.target.id==='journal-content')journalDrafts.set(Number(event.target.dataset.student),event.target.value);});
