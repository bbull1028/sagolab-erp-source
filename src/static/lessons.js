'use strict';
let lessonClassId=null, lessonSaving=false;
function lessonRoster(cid,record){
 const ids=new Set(S.enrollments.filter(x=>x.class_id===Number(cid)).map(x=>x.student_id));
 (record?.student_ids||[]).forEach(id=>ids.add(id));
 return S.students.filter(s=>ids.has(s.id)).toSorted((a,b)=>a.name.localeCompare(b.name,'ko')||a.id-b.id);
}

// Keep unsaved text in this tab only, separated by both class and teaching date.
const lessonDrafts=new Map();
const lessonKey=(cid,day)=>cid+'/'+day;
function lessonCards(records,studentView=false){
 if(!records.length)return empty(studentView?'연결된 수업 일지가 없습니다':'이 기간에 작성한 일지가 없습니다',
  studentView?'수업 일지에 이 학생을 연결하면 여기에 표시됩니다.':'다른 날짜를 선택하거나 전체 기간을 확인하세요.');
 return `<div class="lesson-list">${records.toSorted((a,b)=>b.day.localeCompare(a.day)||b.id-a.id).map(x=>`
  <article class="lesson-card">
   <div class="lesson-heading">
    <div><div class="lesson-meta"><strong>${e(x.day)}</strong>
     ${studentView?`<a href="#lessons/${x.class_id}/${e(x.day)}">${e(cname(x.class_id))}</a>`:''}
     <span>담당 ${e(x.teacher)||'미입력'}</span></div>
     ${x.title==='수업 일지'?'':`<h3>${e(x.title)}</h3>`}</div>
    <div class="actions"><button type="button" class="soft-action lilac" data-action="lesson-edit" data-id="${x.id}">수정</button>
     <button type="button" class="soft-action rose" data-action="lesson-delete" data-id="${x.id}">삭제</button></div>
   </div>
   <div class="lesson-content">${e(x.content)}</div>
   ${studentView?'':`<div class="lesson-members"><span>연결 학생 ${x.student_ids.length}명</span>${x.student_ids.map(id=>`<a href="#student/${id}">${e(name(id))}</a>`).join('')}</div>`}
  </article>`).join('')}</div>`;
}
function lessonFields(c,record){
 const roster=lessonRoster(c.id,record),selected=new Set(record?.student_ids??roster.map(s=>s.id));
 return `<div class="lesson-subjects">
   <label class="field"><span>수업 주제 · 단원 <small>(선택)</small></span><input name="title" maxlength="200" value="${e(record?.title)}" placeholder="예) 힘과 운동"></label>
   ${field('teacher','담당 강사',record?.teacher??c.teacher,'text',{max:150})}
  </div>
  <label class="field lesson-body"><span>수업 내용</span>
   <textarea name="content" required maxlength="20000" placeholder="오늘 다룬 개념과 진도, 문제 풀이, 다음 수업에서 확인할 내용을 자유롭게 적어 주세요.">${e(record?.content)}</textarea>
  </label>
  <details class="lesson-participants">
   <summary>연결 학생 <strong class="lesson-count">${selected.size}명</strong> <span>선택 변경</span></summary>
   ${roster.length?`<div class="lesson-roster-heading">
    <span>선택한 학생의 개인 화면에도 이 일지가 표시됩니다.</span>
    <div class="actions"><button class="soft-action sky" type="button" data-roster="all">전체 선택</button>
    <button class="soft-action" type="button" data-roster="none">전체 해제</button></div></div>
    <div class="lesson-roster">${roster.map(s=>`<label class="lesson-member"><input type="checkbox" name="lesson_student" value="${s.id}" ${selected.has(s.id)?'checked':''}><span><strong>${e(s.name)}</strong><span class="cell-sub">${e(s.school)} ${e(s.grade)} · ${e(s.status)}</span></span></label>`).join('')}</div>`:
    '<p class="sub">배정된 학생이 없어도 일지를 저장할 수 있습니다.</p>'}
  </details>`;
}
function lessonHistory(c,day){
 const f=F.lessons,month=f.month||day.slice(0,7);
 const list=S.lessons.filter(x=>x.class_id===c.id&&(f.scope==='all'||(f.scope==='month'?x.day.startsWith(month):x.day===day)));
 const label=f.scope==='all'?'전체':f.scope==='month'?month:day;
 const body=!list.length&&f.scope==='all'?empty('아직 수업 일지가 없습니다','위에서 첫 수업 내용을 작성해 주세요.'):lessonCards(list);
 return section(`${e(label)} 수업 기록 · ${list.length}건`,body,
  `<button type="button" class="soft-action" data-action="lesson-all" aria-pressed="${f.scope==='all'}">전체 기간</button>
   <button type="button" class="soft-action" data-action="lesson-day" aria-pressed="${f.scope==='day'}">선택일</button>
   <label class="lesson-month">수업 월 <input type="month" id="lesson-month" value="${f.scope==='month'?e(month):''}"></label>`,
  list.length>1?'최근 수업일순':'');
}
function lessonsPage(){
 const c=cls(lessonClassId);
 if(!c)return head('클래스를 선택하세요','클래스 관리에서 수업 일지를 열 수 있습니다.',`<a class="button secondary" href="#classes">클래스 목록</a>`);
 const day=F.lessons.day||S.today,draft=lessonDrafts.get(lessonKey(c.id,day));
 const count=S.lessons.filter(x=>x.class_id===c.id&&x.day===day).length;
 return head('수업 일지',e(c.name),`<a class="soft-action" href="#classes">클래스 목록</a><button class="soft-action sky" type="button" data-action="class-members" data-id="${c.id}">수강생 관리</button>`)+
 `<form id="lesson-compose" class="section" data-class="${c.id}" data-day="${e(day)}">
  <fieldset class="lesson-fieldset">
   <div class="filters lesson-options">
    ${filter('클래스 선택',`<select id="lesson-class">${classOpts(c.id,false)}</select>`)}
    <div class="lesson-date">${filter('수업일',`<input type="date" id="lesson-date" value="${e(day)}" required>`)}
     <button class="soft-action" type="button" data-action="lesson-today">오늘</button></div>
    ${count?`<button type="button" class="soft-action mint" data-action="lesson-show">이날 일지 ${count}건 보기 ↓</button>`:''}
   </div>
   <div class="lesson-compose-body">
    ${lessonFields(c,draft)}
    <div class="lesson-submit"><span id="lesson-feedback" role="status">${draft?'작성 중인 일지를 불러왔습니다.':''}</span>
     <button class="soft-action lilac" type="submit">일지 저장</button></div>
   </div>
  </fieldset>
 </form>
 <div id="lesson-history">${lessonHistory(c,day)}</div>`;
}
function readLesson(form){
 const data=new FormData(form);
 return {title:data.get('title'),teacher:data.get('teacher'),content:data.get('content'),
  student_ids:data.getAll('lesson_student').map(Number)};
}
function rememberLesson(form){
 const key=lessonKey(form.dataset.class,form.dataset.day),draft=readLesson(form);
 const c=cls(form.dataset.class);
 if(!draft.title&&!draft.content&&draft.teacher===(c.teacher||'')&&!form.querySelector('[name=lesson_student]:not(:checked)'))lessonDrafts.delete(key);
 else lessonDrafts.set(key,draft);
}
function lessonPayload(form,cid,day){
 const draft=readLesson(form);
 if(!draft.content.trim())throw new Error('수업 내용을 입력하세요.');
 return {...draft,class_id:Number(cid),day,title:draft.title.trim()||'수업 일지'};
}
function setLessonDay(day){
 F.lessons.day=day;F.lessons.scope='all';
 if(location.hash.startsWith('#lessons/'+lessonClassId+'/')){
  previousHash='#lessons/'+lessonClassId+'/'+day;
  history.replaceState(null,'',previousHash);
 }
}
async function saveLesson(form){
 if(lessonSaving)return;
 const {class:cid,day}=form.dataset,fields=form.querySelector('fieldset'),feedback=form.querySelector('#lesson-feedback');
 try{
  const payload=lessonPayload(form,cid,day);
  lessonSaving=true;fields.disabled=true;feedback.textContent='저장 중…';
  const result=await api('/api/lessons',payload);
  lessonDrafts.delete(lessonKey(cid,day));
  setLessonDay(day);
  try{await refresh();toast(day+' 수업 일지를 저장했습니다.');}
  catch{
   // The POST succeeded. Never leave an already saved draft ready to submit again.
   if(!S.lessons.some(x=>x.id===result.id))S.lessons.push({...payload,id:result.id});
   render();toast('저장했습니다. 최신 목록은 새로고침해서 확인하세요.');
  }
 }catch(err){feedback.textContent=err.message;feedback.classList.add('lesson-error');}
 finally{fields.disabled=false;lessonSaving=false;}
}
function editLesson(id){
 const old=S.lessons.find(x=>x.id===Number(id));
 if(!old)return;
 const c=cls(old.class_id);
 modal('수업 일지 수정',`<fieldset id="lesson-editor" class="lesson-fieldset">
  <h3>${e(c.name)}</h3>${field('day','수업일',old.day,'date',{required:true})}
  ${lessonFields(c,{...old,title:old.title==='수업 일지'?'':old.title})}</fieldset>`,async data=>{
  const payload=lessonPayload($('#modal-form'),c.id,data.day);
  lessonSaving=true;$('#lesson-editor').disabled=true;
  try{
   const result=await api('/api/lessons/'+old.id,payload,'PUT');
   if(page==='lessons'&&old.day!==data.day)setLessonDay(data.day);
   return result;
  }finally{lessonSaving=false;$('#lesson-editor').disabled=false;}
 },'수정 저장');
}
async function lessonAction(action,id){
 if(action==='lesson-edit')editLesson(id);
 if(action==='lesson-today'){setLessonDay(S.today);render();}
 if(['lesson-day','lesson-all','lesson-show'].includes(action)){
  F.lessons.scope=action==='lesson-all'?'all':'day';
  $('#lesson-history').innerHTML=lessonHistory(cls(lessonClassId),F.lessons.day||S.today);
  if(action==='lesson-show')$('#lesson-history').scrollIntoView({block:'start'});
 }
 if(action==='lesson-delete'&&confirm('이 수업 일지를 삭제할까요? 연결된 학생 화면에서도 사라집니다. 출결과 성적은 유지됩니다.')){
  await api('/api/lessons/'+id,{},'DELETE');await refresh();toast('수업 일지를 삭제했습니다.');
 }
}
document.addEventListener('submit',event=>{
 if(event.target.id!=='lesson-compose')return;
 event.preventDefault();
 saveLesson(event.target);
});
document.addEventListener('input',event=>{
 const form=event.target.closest('#lesson-compose');
 if(!form||!event.target.name||event.target.type==='checkbox')return;
 rememberLesson(form);
 const feedback=$('#lesson-feedback');
 feedback.classList.remove('lesson-error');
 feedback.textContent='';
});
document.addEventListener('change',event=>{
 const target=event.target;
 if(target.id==='lesson-class')location.hash='lessons/'+target.value;
 if(target.id==='lesson-date'){
  if(!target.value||!target.validity.valid){target.value=F.lessons.day||S.today;return;}
  setLessonDay(target.value);render();
 }
 if(target.id==='lesson-month'){
  F.lessons.month=target.value;F.lessons.scope=target.value?'month':'all';
  $('#lesson-history').innerHTML=lessonHistory(cls(lessonClassId),F.lessons.day||S.today);
 }
 if(target.name==='lesson_student')updateLessonMembers(target.form);
});
function updateLessonMembers(form){
 form.querySelector('.lesson-count').textContent=form.querySelectorAll('[name=lesson_student]:checked').length+'명';
 if(form.id==='lesson-compose')rememberLesson(form);
 else dirty=true;
}
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-roster]');
 if(!button)return;
 const form=button.form;
 form.querySelectorAll('[name=lesson_student]').forEach(x=>x.checked=button.dataset.roster==='all');
 updateLessonMembers(form);
});
