'use strict';
const itemCache=new Map();
function itemData(key,url){
 if(!itemCache.has(key)){
  const entry={};itemCache.set(key,entry);
  requestApi(url).then(async r=>{const data=await r.json();if(!r.ok)throw Error(data.error||'불러오기에 실패했습니다.');entry.data=data;})
   .catch(error=>entry.error=error.message).finally(()=>{if(location.hash==='#grades'&&!gradeDirty&&!$('#modal').open)render();});
 }
 return itemCache.get(key);
}
function clearItemData(eid){itemCache.delete('exam:'+eid);for(const k of itemCache.keys())if(k.startsWith('student:'))itemCache.delete(k);}
const itemNumber=q=>(q.kind==='written'?'서술형 ':'')+q.number+'번';
const itemPaper=(key,subject,label='시험지 PDF')=>`<a class="link" href="${ROOT}/api/item-catalogs/${encodeURIComponent(key)}/${encodeURIComponent(subject)}/paper" download>${label}</a>`;
const itemResult={correct:'정답',wrong:'오답',partial:'부분 정답',unanswered:'무응답'};
function itemPending(entry){return entry.error?`<div class="section-body"><p role="alert">${e(entry.error)}</p>${btn('다시 불러오기','exam-item-reload')}</div>`:'<p class="section-body">문항 자료를 불러오는 중입니다…</p>';}
function itemStudentPicker(x){
 const records=examRecords(x);let g=records.find(g=>String(g.student_id)===gradeStudent)||records[0];
 if(g)gradeStudent=String(g.student_id);
 return {g,html:`<label class="field"><span>학생 선택</span><select id="item-student"><option value="">학생 선택</option>${records.map(r=>`<option value="${r.student_id}" ${g?.id===r.id?'selected':''}>${e(name(r.student_id))}</option>`).join('')}</select></label>`};
}
function itemCatalogCards(catalogs,attach=false){
 return `<div class="item-catalogs">${catalogs.map(c=>`<article><span class="sub">${e(c.day)} / ${e(c.context)}</span><h3>${e(c.title)}</h3><p>${c.subjects.length}과목, ${c.subjects.reduce((n,s)=>n+s.items.length,0)}문항 분류</p><div class="actions">${c.subjects.map(s=>itemPaper(c.id,s.name,e(s.name))).join(' ')} ${itemPaper(c.id,'answers','정답 PDF')}</div>${attach?btn('이 문항 자료 연결','exam-item-attach',c.id,false):''}</article>`).join('')}</div>`;
}
function itemOptions(q,r){
 const choices=q.kind==='choice'?[['','확인 전'],...['1','2','3','4','5'].map(v=>[v,v+'번 선택']),['blank','무응답 확인'],['correct','정답만 확인'],['wrong','오답만 확인'],['exempt','전원 정답 (분석 제외)']]:[['','확인 전'],['correct','정답'],['partial','부분 정답'],['wrong','오답'],['blank','무응답 확인'],['review','채점 확인 필요']];
 return choices.map(([v,label])=>`<option value="${v}" ${v===(r?.choice||'')?'selected':''}>${label}</option>`).join('');
}
function itemStatus(r){
 if(!r?.choice)return {key:'pending',label:'확인 전',mark:'?'};
 if(r.choice==='review')return {key:'pending',label:'채점 확인 필요',mark:'?'};
 if(r.choice==='exempt')return {key:'correct',label:'전원 정답 (분석 제외)',mark:'✓'};
 if(r.result==='correct')return {key:'correct',label:'정답',mark:'✓'};
 if(r.result==='partial')return {key:'partial',label:'부분 정답',mark:'△'};
 return {key:'wrong',label:r.result==='unanswered'?'무응답':'오답',mark:'×'};
}
function itemCorrectRates(questions,responses,gradeIds){
 const grades=new Set(gradeIds),rates=new Map(questions.map(q=>[q.id,{correct:0,total:0,exempt:0,participants:grades.size}]));
 for(const r of responses){
  const rate=rates.get(r.item_id);if(!rate||!grades.has(r.grade_id))continue;
  if(r.choice==='exempt'){rate.exempt++;continue;}
  if(!r.choice||r.choice==='review'||!['correct','wrong','partial','unanswered'].includes(r.result))continue;
  rate.total++;if(r.result==='correct')rate.correct++;
 }
 return rates;
}
function itemRateInfo(response,rate={correct:0,total:0,exempt:0,participants:0}){
 const label=rate.total?`${Math.round(rate.correct/rate.total*1000)/10}%`:rate.exempt?'제외':'—';
 const description=rate.total?`정답률 ${label} (정답 ${rate.correct}명 / 확인 ${rate.total}명)`:rate.exempt?'전원 정답 처리, 정답률 통계 제외':'확인된 답안 없음';
 const confirmed=response?.choice&&!['review','exempt'].includes(response.choice)&&['correct','wrong','partial','unanswered'].includes(response.result);
 const peerTotal=rate.total-(confirmed?1:0),peerCorrect=rate.correct-(confirmed&&response.result==='correct'?1:0);
 let tag='';
 if(confirmed&&peerTotal>=2){
  const complete=rate.total===rate.participants;
  if(response.result==='correct'){
   if(complete&&peerCorrect===0)tag='나만 정답';
   else if(rate.correct/rate.total<.5)tag='소수 정답';
  }else if(['wrong','unanswered'].includes(response.result)&&complete&&peerCorrect===peerTotal)tag='나만 오답';
 }
 return {label,description,tag,peerTotal,peerCorrect};
}
function itemNumberBoard(questions,responses,rates=new Map()){
 return `<div class="item-number-board" aria-label="문항별 정오표">${questions.map(q=>{const r=responses.find(r=>r.item_id===q.id),s=itemStatus(r),rate=itemRateInfo(r,rates.get(q.id));return `<button type="button" class="item-number is-${s.key}" data-item-edit="${q.id}" data-rate-description="${rate.description}" aria-label="${itemNumber(q)} ${s.label}, ${rate.description}${rate.tag?', '+rate.tag:''}, 응답 수정" title="${itemNumber(q)} ${s.label}, ${rate.description}${rate.tag?', '+rate.tag:''}"><span class="item-number-label"><span>${q.kind==='written'?'서술 ':''}${q.number}</span><small>${s.mark}</small></span><span class="item-rate" title="${rate.description}">${rate.label}</span>${rate.tag?`<span class="item-peer-tag">${rate.tag}</span>`:''}</button>`;}).join('')}</div>`;
}
function itemWrongAnalysis(questions,responses,concepts,subject,rates=new Map()){
 const wrong=questions.filter(q=>['wrong','partial'].includes(itemStatus(responses.find(r=>r.item_id===q.id)).key));
 if(!wrong.length)return `<div class="item-no-wrong">${responses.length?'확인된 응답 중 복습할 오답이 없습니다.':'응답을 저장하면 틀린 문제 분석이 표시됩니다.'}</div>`;
 return `<div class="item-wrong-list">${wrong.map(q=>{const r=responses.find(r=>r.item_id===q.id),s=itemStatus(r);
  const related=(concepts||[]).filter(c=>c.subject===subject&&q.concepts.includes(c.concept)&&c.current_review>0),rate=itemRateInfo(r,rates.get(q.id));
  return `<article class="item-wrong-card"><div class="item-wrong-heading"><h4 class="is-${s.key}">${itemNumber(q)} <span>${s.label}</span></h4><button type="button" class="link" data-item-edit="${q.id}">응답 수정</button></div><p class="item-answer-pair">학생 응답 <strong>${/^[1-5]$/.test(r.choice)?r.choice+'번':s.label}</strong><span>정답 <strong>${q.kind==='choice'?q.answer+'번':'서술형 채점 기준 확인'}</strong></span>${q.kind==='written'&&r.earned!=null?`<span>${scoreText(r.earned)} / ${scoreText(q.points)}점</span>`:''}</p><p class="item-peer-context">${rate.description}${rate.peerTotal>0?` — 다른 학생 ${rate.peerTotal}명 중 ${rate.peerCorrect}명 정답`:""}${rate.tag?` (${rate.tag})`:""}</p><p class="sub">${e(q.unit)}</p><p><strong>${q.concepts.map(e).join(', ')}</strong></p>${q.summary?`<p>${e(q.summary)}</p>`:''}${related.map(c=>`<p class="item-review-guidance"><strong>${e(c.concept)}</strong> — 이번 시험 복습 대상 ${c.current_review} / 확인 ${c.current_total}문항${c.wrong_exam_count>1?' (회차 간 반복)':''}<br>${e(c.guidance)}</p>`).join('')}${q.catalog_id?itemPaper(q.catalog_id,subject,'문제 원본 PDF'):''}${q.rubric?`<details><summary>서술형 채점 기준</summary><p>${e(q.rubric)}</p></details>`:''}</article>`;
 }).join('')}</div>`;
}
function examItemsPage(x){
 const cat=itemData('catalogs','/api/item-catalogs'),entry=itemData('exam:'+x.id,`/api/exams/${x.id}/items`);
 if(!cat.data)return itemPending(cat);if(!entry.data)return itemPending(entry);
 const data=entry.data,picker=subjectPicker(x),subject=x.subjects.find(s=>String(s.id)===gradeSubject),{g,html}=itemStudentPicker(x);
 const questions=data.items.filter(q=>String(q.subject_id)===gradeSubject),responses=g?data.responses.filter(r=>r.grade_id===g.id):[];
 const scan=data.scans.find(r=>r.grade_id===g?.id&&String(r.subject_id)===gradeSubject);
 const mapping=`<details class="item-mapping" ${!g?'open':''}><summary>문항 분류와 정답 확인 (${questions.length}문항)</summary><p class="sub">문제 번호는 실제 시험지 기준입니다. 개념 분류는 선생님이 수정할 수 있습니다. 복합 문항의 여러 개념은 같은 문항의 근거를 공유합니다.</p>${table(['문항 / 배점','시험 범위와 개념','정답 / 원본','관리'],questions.map(q=>[`${itemNumber(q)} / ${scoreText(q.points)}점`,`<strong>${e(q.unit)}</strong><p>${q.concepts.map(e).join(', ')}</p>`,`${q.kind==='choice'?q.answer+'번':'직접 채점'} ${q.catalog_id?itemPaper(q.catalog_id,subject.name,`${q.pages.join(', ')}쪽 PDF`):''}${q.rubric?`<details><summary>채점 기준</summary><p>${e(q.rubric)}</p></details>`:''}`,small('분류 수정','exam-item-edit',q.id)]))}${btn('+ 문항 추가','exam-item-new')}</details>`;
 let output=picker+`<div class="section-body"><div class="item-toolbar">${html}<span class="sub">선택 답안을 입력하면 정답과 비교합니다.<br>빈칸은 확인 전이며 오답으로 세지 않습니다.</span></div>`;
 if(!data.items.length)output+=`<p>시험에 맞는 자료를 한 번 연결하세요. 기존 과목별 점수는 그대로 유지됩니다.</p>${itemCatalogCards(cat.data.catalogs,true)}${btn('문항 직접 등록','exam-item-new')}`;
 else if(!questions.length)output+='<p>이 과목에 등록된 문항이 없습니다.</p>';
 if(g&&questions.length){
  const known=questions.map(q=>responses.find(r=>r.item_id===q.id)).filter(Boolean),complete=known.length===questions.length&&known.every(r=>r.earned!=null);
  const score=subjectRecord(g,subject.id).score;
  const analysis=itemData('student:'+g.id,`/api/grades/${g.id}/concept-analysis`);
  const rates=itemCorrectRates(questions,data.responses,examRecords(x).map(r=>r.id));
  output+=`<div class="item-summary"><strong>응답 확인 ${known.length} / ${questions.length}문항</strong><span>등록 성적 ${scoreText(score)}점</span><span>문항 합계 ${complete?scoreText(known.reduce((n,r)=>n+r.earned,0))+'점':'확인 완료 후 계산'}</span></div><p class="sub">문항 응답을 저장해도 기존 성적표 점수를 덮어쓰지 않습니다. 합계가 다르면 원본 성적표와 채점 기준을 확인하세요.</p>`;
  output+=`<div class="item-board-legend"><span class="is-correct">✓ 정답</span><span class="is-wrong">× 오답 / 무응답</span><span class="is-partial">△ 부분 정답</span><span class="is-pending">? 확인 전 / 채점 확인</span><span class="item-rate-key">번호 아래: 전체 정답률</span></div>${itemNumberBoard(questions,responses,rates)}<p class="sub">번호를 누르면 응답을 수정할 수 있습니다.</p><details class="item-rate-help"><summary>정답률과 비교 표시 기준</summary><p>정답률은 같은 시험의 저장한 확인 답안 기준이며 부분 정답은 정답 수에 넣지 않습니다. 확인 전, 채점 확인 대상, 전원 정답 처리 문항은 제외합니다.</p><p class="sub">나만 정답 / 나만 오답은 3명 이상 모든 응시자의 답안이 확인됐을 때 표시합니다. 소수 정답은 확인된 3명 이상 중 정답률 50% 미만인 문항을 맞힌 경우입니다.</p></details><section class="item-wrong-section"><h3>틀린 문제 분석</h3><p class="sub">저장한 오답과 부분 정답만 표시합니다. 확인 전 문항은 오답으로 세지 않습니다.</p>${analysis.error?'<p role="alert">개념 분석을 불러오지 못했습니다. 잠시 후 다시 불러오세요.</p>':''}${itemWrongAnalysis(questions,known,analysis.data?.concepts,subject.name,rates)}<p class="sub">답안만으로 틀린 이유를 단정할 수는 없습니다. 표시된 개념과 원문을 함께 확인하세요.</p></section><details class="item-response-editor" id="item-response-editor"><summary>전체 응답 입력 및 수정</summary>`;
  output+=`<form class="item-form" id="item-responses" data-grade="${g.id}"><div class="table-wrap"><table class="item-answer-table"><thead><tr><th>문항</th><th>개념</th><th>학생 응답</th><th>정답</th><th>메모 / 부분 점수</th></tr></thead><tbody>${questions.map(q=>{const r=responses.find(r=>r.item_id===q.id);return `<tr data-question="${q.id}"><td><strong>${itemNumber(q)}</strong><span class="cell-sub">${scoreText(q.points)}점</span></td><td>${q.concepts.map(e).join(', ')}</td><td><select data-choice aria-label="${itemNumber(q)} 학생 응답">${itemOptions(q,r)}</select><span class="cell-sub item-result" data-result>${r?(r.choice==='exempt'?'전원 정답 (분석 제외)':r.choice==='review'?'채점 확인 필요':itemResult[r.result]):'확인 전'}</span></td><td>${q.kind==='choice'?q.answer+'번':'직접 채점'}</td><td><input data-memo aria-label="${itemNumber(q)} 메모" maxlength="300" value="${e(r?.memo||'')}" placeholder="확인 메모 (선택)">${q.kind==='written'?`<input data-earned aria-label="${itemNumber(q)} 부분 점수" type="number" min="0" max="${q.points}" step="0.01" value="${r?.result==='partial'?(r.earned??''):''}" placeholder="부분 점수 (선택)">`:''}</td></tr>`;}).join('')}</tbody></table></div><div class="item-save"><p class="form-error" role="alert"></p><button class="button">문항 응답 저장</button></div></form></details>`;
 }
 if(g)output+=`<form class="item-form item-scan" id="item-scan" data-grade="${g.id}"><h3>${e(subject.name)} OMR 보관</h3><p class="sub">스캔 PDF를 보관한 뒤 위에서 응답을 확인해 저장하세요. 현재 자동 판독은 적용하지 않습니다.</p><input type="hidden" name="subject_id" value="${subject.id}"><label class="field"><span>OMR PDF</span><input type="file" name="scan_pdf" accept="application/pdf,.pdf" required></label>${scan?`<a class="link" href="${ROOT}/api/grades/${g.id}/item-scan/${subject.id}" download>${e(scan.filename)}</a>`:''}<p class="form-error" role="alert"></p><button class="button secondary">OMR 저장</button></form>`;
 else output+='<p>응시학생을 등록하면 문항 응답과 OMR을 입력할 수 있습니다.</p>';
 return output+mapping+'</div>';
}
function examConceptPage(x){
 const picker=subjectPicker(x),subject=x.subjects.find(s=>String(s.id)===gradeSubject),{g,html}=itemStudentPicker(x);
 if(!g)return empty('응시학생을 먼저 선택하세요',btn('응시학생 선택','exam-step','2'));
 const entry=itemData('student:'+g.id,`/api/grades/${g.id}/concept-analysis`);
 const prefix=picker+`<div class="section-body"><div class="item-toolbar">${html}</div>`;
 if(!entry.data)return prefix+itemPending(entry)+'</div>';
 const data=entry.data,groups=data.concepts.filter(c=>c.subject===subject.name),needs=groups.filter(c=>c.review_count>0);
 const current=groups.filter(c=>c.current_total>0),repeats=needs.filter(c=>c.wrong_exam_count>1);
 const history=table(['시험','과목 성적','문항별 확인 (전체 과목)'],data.coverage.map(c=>{const ex=S.exams.find(ex=>ex.id===c.exam_id),sub=ex?.subjects.find(s=>s.name===subject.name),gr=S.grades.find(r=>r.exam_id===c.exam_id&&r.student_id===g.student_id);return [`${e(c.day)}<br>${e(c.title)}`,sub&&gr?scoreText(subjectRecord(gr,sub.id).score)+' / '+scoreText(sub.total):'자료 없음',c.confirmed?`${c.confirmed} / ${c.items}문항`:'문항 응답 없음, 오답 비교 제외'];}));
 return prefix+`<p class="item-note">${e(data.note)}</p><div class="item-metrics"><article><span>이번 시험에서 확인한 개념</span><strong>${current.length}개</strong></article><article><span>복습할 개념 (확인 기록 전체)</span><strong>${needs.length}개</strong></article><article><span>여러 회차에서 다시 틀린 개념</span><strong>${repeats.length}개</strong></article></div><details class="item-mapping" open><summary>1회차 성적과 이전 기록</summary>${history}<p class="sub">과목 점수만 있는 회차는 성적 확인용입니다. 문항 응답이 있어야 같은 개념의 반복 오답을 비교할 수 있습니다. 시험 난도는 서로 다를 수 있습니다.</p></details>`+
 (needs.length?`<div class="concept-list">${needs.map(c=>`<article class="concept-card"><div class="row"><h3>${e(c.concept)}</h3><span class="concept-badge ${c.review_count?'needs-review':''}">${e(c.label)}</span></div><p class="sub">${c.units.map(e).join(', ')}</p><div class="concept-counts"><strong>정답 ${c.correct} / ${c.total}문항</strong><span>오답 ${c.wrong}, 부분 정답 ${c.partial}, 무응답 ${c.unanswered}</span><span>이번 시험 복습 대상 ${c.current_review} / 확인 ${c.current_total}문항</span></div><meter min="0" max="${c.total}" value="${c.correct}" aria-label="확인한 ${c.total}문항 중 정답 ${c.correct}문항"></meter><p>${e(c.guidance)}</p><details><summary>근거 문항 ${c.total}개 확인</summary>${table(['시험 / 문항','결과','선택 / 정답','메모 / 원본'],c.evidence.map(r=>[`${e(r.day)} ${e(r.exam)}<br>${itemNumber(r)}${r.context?` (${e(r.context)})`:''}`,itemResult[r.result],`${/^[1-5]$/.test(r.choice)?r.choice+'번':'선택 답안 미기록'} / ${r.kind==='choice'?r.answer+'번':'서술형'}`,`${e(r.memo)} ${r.catalog_id?itemPaper(r.catalog_id,c.subject,`${r.pages.join(', ')}쪽 PDF`):''}`]))}<p class="sub">같은 문항의 여러 개념은 근거를 공유합니다. 반복 기록 중 서로 다른 원문 문항은 ${c.unique_wrong_questions}개입니다.</p></details></article>`).join('')}</div>`:empty(groups.length?'확인된 기록에 복습할 오답 개념이 없습니다':'아직 개념별로 분석할 응답이 없습니다','6단계에서 이번 시험의 학생 응답을 확인해 저장하세요. OMR 없는 회차의 오답은 추정하지 않습니다.'))+'</div>';
}
async function itemAction(action,id){
 if(!gradeMayLeave())return;
 const x=S.exams.find(x=>String(x.id)===gradeExam);
 if(action==='exam-item-reload'){itemCache.clear();render();return;}
 if(action==='exam-item-library'){
  const r=await requestApi('/api/item-catalogs');if(!r.ok)throw Error('자료를 불러오지 못했습니다.');const data=await r.json();itemCache.set('catalogs',{data});
  modal('준비된 문항 분석 자료',itemCatalogCards(data.catalogs)+'<p>시험을 열고 6단계에서 해당 자료를 연결하세요. 두 회차 모두 같은 개념 분류 기준을 사용합니다.</p>');return;
 }
 if(!x)return;
 if(action==='exam-item-attach'){
  const c=itemCache.get('catalogs')?.data.catalogs.find(c=>c.id===id);if(!c)return;
  modal('시험 문항 연결',`<p><strong>${e(examLabel(x))}</strong>에 다음 자료를 연결합니다.</p><h3>${e(c.title)}</h3><p>시험 일자와 회차를 확인하세요. 5과목 118문항의 정답과 개념 분류가 등록됩니다.</p>`,async()=>{await api(`/api/exams/${x.id}/item-catalog`,{catalog_id:id});clearItemData(x.id);},'문항 연결');return;
 }
 if(action==='exam-item-new'||action==='exam-item-edit'){
  const q=itemCache.get('exam:'+x.id)?.data.items.find(q=>q.id===Number(id))||{subject_id:Number(gradeSubject),number:1,kind:'choice',points:4,answer:1,unit:'',concepts:[],summary:''};
  const options=(pairs,v)=>pairs.map(([key,label])=>`<option value="${key}" ${String(key)===String(v)?'selected':''}>${e(label)}</option>`).join('');
  modal(q.id?'문항 분류 수정':'문항 추가',`<div class="form-grid"><label class="field"><span>과목</span><select name="subject_id">${options(x.subjects.map(s=>[s.id,s.name]),q.subject_id)}</select></label><label class="field"><span>문항 유형</span><select name="kind">${options([['choice','선택형'],['written','서술형']],q.kind)}</select></label>${field('number','문항 번호',q.number,'number',{required:true,min:1,numberMax:1000})}${`<label class="field"><span>배점 *</span><input name="points" type="number" min="0.01" max="999999.99" step="0.01" value="${q.points}" required></label>`}${field('answer','객관식 정답 (1~5)',q.answer||1,'number',{min:1,numberMax:5})}${field('unit','단원',q.unit,'text',{required:true,max:100})}${field('concepts','개념 (쉼표로 구분)',q.concepts.join(', '),'text',{required:true,full:true,max:800})}${field('summary','문항 요약',q.summary,'text',{full:true,max:200})}</div><p class="sub">같은 개념은 같은 이름을 사용하세요. 응답이 있는 문항은 분류와 요약만 수정할 수 있습니다.</p>`,async d=>{await api(`/api/exams/${x.id}/items${q.id?'/'+q.id:''}`,{...d,concepts:d.concepts.split(',').map(s=>s.trim()).filter(Boolean)},q.id?'PUT':'POST');clearItemData(x.id);});
 }
}
document.addEventListener('click',event=>{
 const button=event.target.closest('[data-item-edit]');if(!button)return;
 const editor=$('#item-response-editor'),row=$(`#item-responses [data-question="${button.dataset.itemEdit}"]`);
 if(!editor||!row)return;
 editor.open=true;row.scrollIntoView({block:'center'});row.querySelector('[data-choice]').focus({preventScroll:true});
});
document.addEventListener('change',event=>{
 const t=event.target;
 if(t.id==='item-student'){if(!gradeMayLeave()){t.value=gradeStudent;return;}gradeStudent=t.value;render();}
 if(t.closest('.item-form')){gradeDirty=true;t.closest('.item-form').dataset.dirty='1';}
 if(t.matches('[data-choice]')){
  const q=itemCache.get('exam:'+gradeExam)?.data.items.find(q=>q.id===Number(t.closest('[data-question]').dataset.question));
  const v=t.value;const result=!v?'확인 전':v==='exempt'?'전원 정답 (분석 제외)':v==='review'?'채점 확인 필요':v==='blank'?'무응답':v==='partial'?'부분 정답':v==='correct'||v===String(q.answer)?'정답':'오답';
  t.closest('td').querySelector('[data-result]').textContent=result;
  const status=itemStatus({choice:v,result:result==='정답'?'correct':v==='partial'?'partial':v==='blank'?'unanswered':'wrong'});
  const button=$(`.item-number[data-item-edit="${q.id}"]`);
  if(button){button.className='item-number is-'+status.key;button.querySelector('small').textContent=status.mark;button.querySelector('.item-peer-tag')?.remove();button.setAttribute('aria-label',`${itemNumber(q)} ${status.label}, ${button.dataset.rateDescription}, 응답 수정`);button.title=`${itemNumber(q)} ${status.label}, ${button.dataset.rateDescription}`;}
 }
});
document.addEventListener('input',event=>{const form=event.target.closest('.item-form');if(form){gradeDirty=true;form.dataset.dirty='1';}});
document.addEventListener('submit',async event=>{
 const form=event.target;if(!form.matches('.item-form'))return;event.preventDefault();if(gradeSaving)return;
 const error=form.querySelector('.form-error');error.textContent='';
 const controls=[...form.querySelectorAll('input,select,textarea,button')].filter(t=>!t.disabled);
 try{
  if(form.id==='item-scan'){
   if($('#item-responses')?.dataset.dirty==='1')throw Error('입력한 문항 응답을 먼저 저장한 뒤 OMR을 올려 주세요.');
   await uploadGradeForm(`/api/grades/${form.dataset.grade}/item-scan`,form,'POST');
  }
  else{
   const entries=[...form.querySelectorAll('[data-question]')].map(row=>({item_id:Number(row.dataset.question),choice:row.querySelector('[data-choice]').value,memo:row.querySelector('[data-memo]').value,earned:row.querySelector('[data-earned]')?.value||null}));
   gradeSaving=true;controls.forEach(t=>t.disabled=true);
   await api(`/api/grades/${form.dataset.grade}/item-responses`,{entries},'PUT');
  }
  gradeDirty=false;clearItemData(gradeExam);render();toast('저장했습니다.');
 }catch(err){error.textContent=err.message;}
 finally{gradeSaving=false;controls.forEach(t=>t.disabled=false);}
});
