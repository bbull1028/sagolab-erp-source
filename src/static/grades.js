'use strict';
let gradeExam='',gradeStep=1,gradeStudent='',gradeFilterStudent='',gradeDirty=false,gradeSaving=false;
let gradeSubject='0';
const gradeFilters={q:'',class_id:''};
const examLabel=x=>x.title+(x.round?' · '+x.round:'');
const scoreText=x=>x==null?'—':Number(x).toLocaleString('ko-KR',{maximumFractionDigits:2});
const examRecords=x=>S.grades.filter(g=>g.exam_id===x.id).toSorted((a,b)=>name(a.student_id).localeCompare(name(b.student_id),'ko')||a.student_id-b.student_id);
const subjectRecord=(g,sid)=>Number(sid)===0?g:{...g,score:null,memo:'',...(S.subject_scores.find(r=>r.grade_id===g.id&&r.subject_id===Number(sid))||{})};
function subjectPicker(x){
 if(!x.subjects.some(s=>String(s.id)===gradeSubject))gradeSubject='0';
 return `<div class="exam-subject-picker"><label class="field"><span>과목 선택</span><select id="exam-view-subject">${x.subjects.map(s=>`<option value="${s.id}" ${String(s.id)===gradeSubject?'selected':''}>${e(s.name)} · ${scoreText(s.total)}점 만점</option>`).join('')}</select></label></div>`;
}
function subjectRow(subject,index){
 const locked=subject.id!=null&&(subject.analysis?.count||S.subject_scores.some(r=>r.subject_id===subject.id&&r.memo));
 return `<div class="exam-subject-row" data-subject-id="${subject.id??''}"><label class="field"><span>과목 이름 *</span><input data-subject-name aria-label="과목 ${index+1} 이름" value="${e(subject.name||'')}" maxlength="100" placeholder="예: 국어, 수학, 과학" required></label><label class="field"><span>만점 *</span><input data-subject-total aria-label="과목 ${index+1} 만점" type="number" value="${subject.total??100}" min="0.01" max="999999.99" step="0.01" required></label>${index===0?'<span class="sub">기본 과목</span>':`<button type="button" class="button secondary" data-action="exam-subject-remove" ${locked?'disabled title="점수나 코멘트가 있어 보존합니다."':''}>과목 삭제</button>`}</div>`;
}
function subjectEditor(x){
 const subjects=x.subjects||[{id:0,name:x.subject||'',total:x.total??100}];
 return `<div class="exam-subject-editor"><div class="row"><h3>시험 과목</h3><button type="button" class="button secondary" data-action="exam-subject-add">+ 과목 추가</button></div><div id="exam-subject-rows">${subjects.map(subjectRow).join('')}</div><p class="sub">한 과목으로 시작합니다. 필요한 만큼 추가하고 과목마다 만점을 정하세요.</p></div>`;
}
function gradeMayLeave(){
 if(gradeSaving){toast('성적 저장이 끝날 때까지 기다려 주세요.');return false;}
 if(gradeDirty&&!confirm('저장하지 않은 내용이 있습니다. 이동할까요?'))return false;
 gradeDirty=false;return true;
}
function paperLink(entity,id,filename,label,route='paper'){
 return filename?`<a class="link" href="${ROOT}/api/${entity}/${id}/${route}" download title="${e(filename)}">${label} PDF</a>`:`<span class="muted">${label} 미등록</span>`;
}
function pdfField(key,label,filename='',entity='exams',id=''){
 const type=key==='blank_pdf'?'blank':key==='answer_pdf'?'answer':'solved';
 return `<div class="exam-pdf-card"><label class="field"><span>${label}</span><input type="file" name="${key}" accept=".pdf,application/pdf"></label><span class="sub">PDF 파일</span>${filename?`<div>${paperLink(entity,id,filename,'등록된 파일',type==='answer'?'answer':'paper')}<span class="grade-filename">${e(filename)}</span></div><label class="grade-remove"><input type="checkbox" name="remove_${type}" value="1"> 등록된 PDF 삭제</label>`:''}</div>`;
}
function examCatalog(){
 const f=gradeFilters;
 const exams=S.exams.filter(x=>(!f.class_id||x.class_id===Number(f.class_id))&&(!gradeFilterStudent||S.grades.some(g=>g.exam_id===x.id&&g.student_id===Number(gradeFilterStudent)))&&contains([x.title,x.round,x.purpose,...x.subjects.map(s=>s.name)].join(' '),f.q));
 return head('성적 관리','시험을 만들고, 응시학생의 점수와 결과를 순서대로 기록하세요.',btn('문항 분석 자료','exam-item-library')+btn('+ 시험 등록','exam-new','',false))+
 `<section class="section"><div class="filters">${filter('시험 검색',`<input id="exam-search" value="${e(f.q)}" placeholder="시험명 · 목적 · 과목">`)}${filter('클래스',`<select id="exam-filter-class">${classOpts(f.class_id)}</select>`)}${gradeFilterStudent?`<span>${e(name(gradeFilterStudent))}의 응시 기록</span>${small('전체 학생 시험 보기','exam-clear-student')}`:''}<span class="muted">${exams.length}개 시험</span></div></section>`+
 (exams.length?`<div class="exam-catalog">${exams.map(x=>`<article class="exam-card"><div class="row"><span class="exam-kicker">${e(x.day||'일자 미지정')}</span>${badge(x.class_id?cname(x.class_id):'클래스 미지정')}</div><h2>${e(examLabel(x))}</h2><p class="exam-purpose">${e(x.purpose||'시험 목적을 입력해 주세요.')}</p><div class="exam-card-numbers"><span>응시 <strong>${x.entries}명</strong></span><span>과목 <strong>${x.subjects.length}개</strong></span></div><p class="sub">${x.subjects.map(s=>`${e(s.name)} 평균 ${scoreText(s.analysis.average)}점`).join(" · ")}</p><div class="row"><span class="sub">${x.paper_name?'시험지 등록':'시험지 미등록'} · ${x.answer_name?'정답 등록':'정답 미등록'}</span><div class="actions">${small('시험 삭제','exam-delete',x.id)}${btn('시험 열기','exam-open',x.id)}</div></div></article>`).join('')}</div>`:empty('등록할 시험을 먼저 만들어 주세요','시험지와 정답·해설 PDF를 올린 뒤 실제 응시학생을 선택합니다.'));
}
function examStepButtons(x){
 const labels=['시험 등록','응시학생','점수 입력','점수 분석','개인 코멘트','문항별 오답','개념별 분석'];
 return `<nav class="exam-steps" aria-label="성적 관리 단계">${labels.map((label,i)=>`<button type="button" data-action="exam-step" data-id="${i+1}" ${!x&&i?'disabled':''} ${gradeStep===i+1?'aria-current="step"':''}><span>${i+1}</span>${label}</button>`).join('')}</nav>`;
}
function examSaveBar(label,next=''){
 return `<div class="exam-save-bar"><p id="grade-error" class="form-error" role="alert"></p><button class="button" type="submit">${label}</button>${next?`<span class="sub">${next}</span>`:''}</div>`;
}
function examSetup(x={}){
 return `<form id="exam-setup-form" class="exam-form section-body"><div class="form-grid">`+
 field('title','시험 이름',x.title,'text',{required:true,max:200})+field('day','시험 일자',x.day||S.today,'date',{required:true})+
 field('class_id','클래스',x.class_id,'select',{required:true,items:S.classes.map(c=>[c.id,c.name+(c.active?'':' (종료)')])})+
 field('purpose','시험 목적',x.purpose,'textarea',{required:true,full:true,max:2000})+
 `</div>${subjectEditor(x)}<details class="exam-details"><summary>추가 시험 정보 · 회차 / 유형</summary><div class="form-grid">${field('round','회차 / 구분',x.round,'text',{max:100})}${field('kind','시험 유형',x.kind||'주간 TEST','text',{max:100})}</div></details>`+
 `<div class="exam-pdf-grid">${pdfField('blank_pdf','시험지 PDF',x.paper_name,'exams',x.id)}${pdfField('answer_pdf','정답·해설 PDF',x.answer_name,'exams',x.id)}</div><p class="form-help">여러 과목의 PDF는 각각 한 파일로 묶어 등록합니다. PDF는 나중에 추가해도 됩니다.</p>`+
 examSaveBar('시험 저장 후 응시학생 선택')+'</form>';
}
function examParticipants(x){
 if(!x.class_id||!x.day)return empty('시험 일자와 클래스를 먼저 정해 주세요',btn('1단계 시험 정보 입력','exam-step','1'));
 const records=examRecords(x),members=new Set(S.enrollments.filter(r=>r.class_id===x.class_id).map(r=>r.student_id));
 const pupils=S.students.filter(s=>members.has(s.id)||records.some(g=>g.student_id===s.id)).toSorted((a,b)=>a.name.localeCompare(b.name,'ko')||a.id-b.id);
 if(!pupils.length)return empty('이 클래스에 배정된 학생이 없습니다','클래스 관리에서 수강생을 배정한 뒤 응시학생을 선택하세요.');
 return `<form id="exam-participants-form" class="exam-form section-body"><p class="exam-instruction"><strong>${e(cname(x.class_id))}</strong>에서 실제 시험을 본 학생만 선택하세요. 수강 시작·종료일로 명단을 제한하지 않습니다.</p><div class="exam-participants">${pupils.map(s=>{const g=records.find(g=>g.student_id===s.id),locked=g&&(g.score!=null||g.memo||g.paper_name||S.subject_scores.some(r=>r.grade_id===g.id&&(r.score!=null||r.memo)));return `<label class="exam-participant"><input type="checkbox" name="student_ids" value="${s.id}" ${g?'checked':''} ${locked?'disabled':''}><span><strong>${e(s.name)}</strong><span class="cell-sub">${e(s.school)} ${e(s.grade)}</span>${locked?'<span class="sub">기록 보존 · 선택 유지</span>':!members.has(s.id)?'<span class="sub">기존 응시학생</span>':''}</span></label>`;}).join('')}</div><p class="form-help">점수·코멘트·학생 답안이 있는 응시자는 기존 기록을 보호하기 위해 선택을 유지합니다.</p>`+examSaveBar('응시학생 저장 후 점수 입력')+'</form>';
}
function examScores(x){
 const records=examRecords(x);
 if(!records.length)return empty('응시학생을 먼저 선택하세요',btn('2단계 응시학생 선택','exam-step','2'));
 return `<form id="exam-scores-form" class="exam-form"><div class="exam-instruction">${records.length}명 응시 · ${x.subjects.length}과목 · 미응시·미채점 과목은 빈칸으로 두세요. 0점은 점수로 포함합니다.</div><div class="exam-score-sheet">`+
 table(['학생',...x.subjects.map(s=>`${e(s.name)} / ${scoreText(s.total)}점`),'학생이 푼 답안 PDF'],records.map(g=>[person(historicalStudent(g.student_id)),...x.subjects.map(s=>{const result=subjectRecord(g,s.id);return `<input class="exam-subject-score" data-grade-id="${g.id}" data-subject-id="${s.id}" aria-label="${e(name(g.student_id))} ${e(s.name)} 점수" type="number" min="0" max="${s.total}" step="0.01" value="${result.score??''}" placeholder="미입력">`;}),`<div class="grade-papers">${paperLink('grades',g.id,g.paper_name,'학생 답안')}${small(g.paper_name?'답안 PDF 관리':'답안 PDF 추가','grade-paper',g.id)}</div>`]))+
 `</div><div class="section-body">${examSaveBar('점수 저장 후 분석 보기')}</div></form>`;
}
function examComments(x){
 const picker=subjectPicker(x),selected=x.subjects.find(s=>String(s.id)===gradeSubject);
 const records=examRecords(x).map(g=>subjectRecord(g,selected.id));x={...x,total:selected.total,analysis:selected.analysis};if(!records.length)return empty('응시학생을 먼저 선택하세요',btn('2단계 응시학생 선택','exam-step','2'));
 let current=records.find(g=>g.student_id===Number(gradeStudent))||records[0];gradeStudent=String(current.student_id);
 return picker+`<div class="exam-comments"><aside class="exam-comment-students" aria-label="코멘트 작성 학생">${records.map(g=>`<button type="button" data-action="grade-comment-student" data-id="${g.student_id}" ${g.id===current.id?'aria-current="true"':''}><strong>${e(name(g.student_id))}</strong><span>${g.score==null?'점수 미입력':scoreText(g.score)+'점'} · ${g.memo?'작성 완료':'코멘트 대기'}</span></button>`).join('')}</aside><form id="exam-comment-form" class="exam-form section-body" data-id="${current.id}" data-subject-id="${selected.id}"><h3>${e(name(current.student_id))} · ${e(selected.name)} 코멘트</h3><p class="sub">학생 점수 ${scoreText(current.score)} / ${scoreText(x.total)} · 시험 평균 ${scoreText(x.analysis.average)}점</p><label class="field"><span>잘한 점 · 보완할 점 · 다음 학습 방향</span><textarea name="memo" maxlength="3000" placeholder="학생의 시험 결과에 대해 자유롭게 기록하세요.">${e(current.memo)}</textarea></label>${examSaveBar('코멘트 저장')}<span class="sub">${paperLink('grades',current.id,current.paper_name,'학생 답안')}</span></form></div>`;
}
function gradesPage(){
 if(!gradeExam)return examCatalog();
 const x=S.exams.find(x=>String(x.id)===gradeExam);
 if(!x&&gradeExam!=='new'){gradeExam='';return examCatalog();}
 const bodies=[()=>examSetup(x),()=>examParticipants(x),()=>examScores(x),()=>examAnalysis(x),()=>examComments(x),()=>examItemsPage(x),()=>examConceptPage(x)];
 return head(x?e(examLabel(x)):'새 시험 등록',x?`${e(x.day||'일자 미지정')} · ${e(x.class_id?cname(x.class_id):'클래스 미지정')} · ${x.subjects.length}과목`:'시험 정보와 공통 시험지·정답을 등록하세요.',btn('시험 목록','exam-list')+(x?btn('시험 삭제','exam-delete',x.id):''))+
 examStepButtons(x)+section(['1. 시험 정보 · PDF','2. 실제 응시학생 선택','3. 학생별 점수 입력','4. 시험 결과 분석','5. 학생별 결과 코멘트','6. 문항별 응답과 오답','7. 개념별 반복 오답 분석'][gradeStep-1],bodies[gradeStep-1]());
}
async function uploadGradeForm(url,form,method){
 for(const input of form.querySelectorAll('input[type=file]')){const file=input.files[0];if(file&&!file.name.toLowerCase().endsWith('.pdf'))throw new Error('PDF 파일을 선택하세요.');}
 const data=new FormData(form);
 if(form.id==='exam-setup-form')data.set('subjects',JSON.stringify([...form.querySelectorAll('.exam-subject-row')].map(row=>({id:row.dataset.subjectId===''?null:Number(row.dataset.subjectId),name:row.querySelector('[data-subject-name]').value,total:row.querySelector('[data-subject-total]').value}))));
 const fields=[...form.querySelectorAll('input,select,textarea,button')].filter(x=>!x.disabled);
 gradeSaving=true;fields.forEach(x=>x.disabled=true);
 try{const r=await requestApi(url,{method,headers:{'X-CSRF-Token':S.csrf},body:data});const result=await r.json().catch(()=>({error:'파일 저장 중 오류가 발생했습니다.'}));if(!r.ok)throw new Error(result.error||'저장에 실패했습니다.');return result;}
 finally{gradeSaving=false;fields.forEach(x=>x.disabled=false);}
}
async function gradeAction(action,id){
 if(action.startsWith('exam-item-'))return itemAction(action,id);
 if(action==='exam-subject-add'){
  const rows=$('#exam-subject-rows');rows.insertAdjacentHTML('beforeend',subjectRow({id:null,name:'',total:100},rows.children.length));renumberSubjectRows();gradeDirty=true;rows.lastElementChild.querySelector('input').focus();return;
 }
 if(action==='exam-subject-remove')return;

 // Opening a paper dialog must not discard unsaved score inputs.
 if(action==='grade-paper'&&gradeDirty){toast('점수를 먼저 저장한 뒤 답안을 추가하세요.');return;}
 if(action==='exam-delete'){
  if(gradeSaving){toast('성적 저장이 끝날 때까지 기다려 주세요.');return;}
  const x=S.exams.find(x=>x.id===Number(id));if(!x)return;
  modal('시험 삭제',`<h3>${e(examLabel(x))}</h3><p class="sub">${e(x.day||'일자 미지정')} · ${e(x.class_id?cname(x.class_id):'클래스 미지정')}</p><p>이 시험의 응시학생 ${x.entries}명, ${x.subjects.length}과목의 점수와 코멘트, 시험지·정답·학생 답안 PDF를 함께 삭제합니다.</p><p class="form-error">삭제 후 화면에서 되돌릴 수 없습니다.</p>`,async()=>{
   gradeSaving=true;
   try{const result=await api('/api/exams/'+x.id,{},'DELETE');gradeExam='';gradeStep=1;gradeSubject='0';gradeDirty=false;return result;}
   finally{gradeSaving=false;}
  },'시험 삭제');return;
 }
 if(!gradeMayLeave())return;
 if(action==='student-grades'){gradeFilterStudent=String(id);gradeExam='';gradeStudent=String(id);gradeFilters.q='';gradeFilters.class_id='';location.hash='grades';return;}
 if(action==='exam-new'){gradeExam='new';gradeStep=1;}
 if(action==='exam-open'){gradeExam=String(id);gradeStep=1;gradeSubject='0';}
 if(action==='exam-list')gradeExam='';
 if(action==='exam-clear-student')gradeFilterStudent='';
 if(action==='exam-step')gradeStep=Number(id);
 if(action==='exam-analysis-subject')gradeSubject=String(id);
 if(action==='grade-comment-student')gradeStudent=String(id);
 if(action==='grade-paper'){
  const g=S.grades.find(g=>g.id===Number(id));
  modal('학생 답안 PDF',`<p class="note">${e(name(g.student_id))} · ${e(examLabel(S.exams.find(x=>x.id===g.exam_id)))}</p>`+hidden('student_id',g.student_id)+hidden('exam_id',g.exam_id)+hidden('day',g.day)+hidden('score',g.score??'')+hidden('memo',g.memo)+pdfField('solved_pdf','학생이 푼 답안 PDF',g.paper_name,'grades',g.id),()=>uploadGradeForm('/api/grades/'+g.id,$('#modal-form'),'PUT'));return;
 }
 render();
}
function renumberSubjectRows(){
 document.querySelectorAll('.exam-subject-row').forEach((row,i)=>{row.querySelector('[data-subject-name]').setAttribute('aria-label',`과목 ${i+1} 이름`);row.querySelector('[data-subject-total]').setAttribute('aria-label',`과목 ${i+1} 만점`);});
}
document.addEventListener('click',event=>{
 const remove=event.target.closest('[data-action="exam-subject-remove"]');
 if(remove&&!remove.disabled){remove.closest('.exam-subject-row').remove();renumberSubjectRows();gradeDirty=true;}
});
document.addEventListener('input',event=>{
 const t=event.target;
 if(t.closest('.exam-form'))gradeDirty=true;
 if(t.id==='exam-search'){gradeFilters.q=t.value;const pos=t.selectionStart;render();$('#exam-search').focus();$('#exam-search').setSelectionRange(pos,pos);}
});
document.addEventListener('change',event=>{
 const t=event.target;if(t.closest('.exam-form'))gradeDirty=true;
 if(t.id==='exam-view-subject'){if(!gradeMayLeave()){t.value=gradeSubject;return;}gradeSubject=t.value;render();}
 if(t.id==='exam-filter-class'){gradeFilters.class_id=t.value;render();}
});
document.addEventListener('submit',async event=>{
 const form=event.target;if(!form.matches('.exam-form'))return;event.preventDefault();if(gradeSaving)return;
 $('#grade-error').textContent='';const x=S.exams.find(x=>String(x.id)===gradeExam),buttons=[...form.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);
 try{
  if(form.id==='exam-setup-form'){const result=await uploadGradeForm('/api/exams'+(x?'/'+x.id:''),form,x?'PUT':'POST');gradeExam=String(result.id);gradeStep=2;}
  else{
   gradeSaving=true;
   if(form.id==='exam-participants-form'){await api(`/api/exams/${x.id}/participants`,{student_ids:[...form.querySelectorAll('[name="student_ids"]:checked')].map(t=>Number(t.value))},'PUT');gradeStep=3;}
   if(form.id==='exam-scores-form'){await api(`/api/exams/${x.id}/scores`,{entries:[...form.querySelectorAll('[data-grade-id]')].map(t=>({id:Number(t.dataset.gradeId),subject_id:Number(t.dataset.subjectId),score:t.value}))},'PUT');gradeStep=4;}
   if(form.id==='exam-comment-form')await api(`/api/grades/${form.dataset.id}/comment`,{memo:form.elements.memo.value,subject_id:Number(form.dataset.subjectId)},'PUT');
  }
  gradeDirty=false;await refresh();toast('저장했습니다.');
 }catch(error){$('#grade-error').textContent=error.message;}
 finally{gradeSaving=false;buttons.forEach(b=>b.disabled=false);}
});
