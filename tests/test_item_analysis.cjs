const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
function context(){
 const ctx=vm.createContext({console,document:{addEventListener(){}},location:{hash:'#grades'},ROOT:'',
  e:v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),
  name:id=>'학생 '+id,scoreText:v=>v==null?'—':String(v),btn:(label,a,id)=>`<button data-action="${a}" data-id="${id}">${label}</button>`,
  small:(label)=>label,empty:(label,body='')=>label+body,table:(head,rows)=>rows.flat().join('|')});
 vm.runInContext(fs.readFileSync('src/static/grades.js','utf8'),ctx);
 vm.runInContext(fs.readFileSync('src/static/item-analysis.js','utf8'),ctx);
 vm.runInContext(`S={grades:[{id:10,exam_id:1,student_id:1,score:80},{id:11,exam_id:1,student_id:2,score:60}],subject_scores:[],exams:[]};
 x={id:1,title:'시험',day:'2026-11-14',subjects:[{id:0,name:'국어',total:100}]};S.exams=[x];gradeExam='1';
 q={id:1,subject_id:0,number:1,kind:'choice',points:4,answer:2,unit:'단원',concepts:['개념 <script>'],pages:[1],catalog_id:'',rubric:''};
 itemCache.set('catalogs',{data:{catalogs:[]}});itemCache.set('exam:1',{data:{items:[q],responses:[],scans:[]}});
 for(const id of [10,11])itemCache.set('student:'+id,{data:{concepts:[],coverage:[]}});`,ctx);
 return ctx;
}
test('response form keeps unknown distinct from confirmed blank and escapes tags',()=>{
 const ctx=context(),html=vm.runInContext('examItemsPage(x)',ctx);
 assert.match(html,/value="" selected>확인 전/);assert.match(html,/value="blank" >무응답 확인/);
 assert.match(html,/개념 &lt;script>/);assert.doesNotMatch(html,/<script>/);
 assert.match(html,/기존 성적표 점수를 덮어쓰지 않습니다/);assert.match(html,/자동 판독은 적용하지 않습니다/);
});
test('student selection never borrows another student response',()=>{
 const ctx=context();vm.runInContext(`itemCache.get('exam:1').data.responses=[{grade_id:11,item_id:1,choice:'4',result:'wrong'}]`,ctx);
 assert.match(vm.runInContext('examItemsPage(x)',ctx),/value="" selected>확인 전/);
 vm.runInContext(`gradeStudent='2'`,ctx);assert.match(vm.runInContext('examItemsPage(x)',ctx),/value="4" selected>4번 선택/);
});
test('administrative full credit and pending grading stay visible when editing',()=>{
 const ctx=context();
 vm.runInContext(`itemCache.get('exam:1').data.responses=[{grade_id:10,item_id:1,choice:'exempt',result:'correct',earned:4,memo:'취소 문항'}]`,ctx);
 let html=vm.runInContext('examItemsPage(x)',ctx);
 assert.match(html,/value="exempt" selected>전원 정답 \(분석 제외\)/);
 vm.runInContext(`q.kind='written';itemCache.get('exam:1').data.responses=[{grade_id:10,item_id:1,choice:'review',result:'partial',earned:null,memo:'채점 확인'}]`,ctx);
 html=vm.runInContext('examItemsPage(x)',ctx);
 assert.match(html,/value="review" selected>채점 확인 필요/);
 assert.match(html,/문항 합계 확인 완료 후 계산/);
});
test('concept view shows missing prior coverage without invented comparisons',()=>{
 const ctx=context();vm.runInContext(`itemCache.set('student:10',{data:{concepts:[],coverage:[{exam_id:1,title:'과거 시험',day:'2026-11-07',items:118,confirmed:0}],note:'미입력은 오답이 아닙니다.'}})`,ctx);
 const html=vm.runInContext('examConceptPage(x)',ctx);
 assert.match(html,/문항 응답 없음, 오답 비교 제외/);assert.match(html,/OMR 없는 회차의 오답은 추정하지 않습니다/);
 assert.match(html,/80 \/ 100/);
});
test('repeated concept keeps exact evidence and denominators',()=>{
 const ctx=context();vm.runInContext(`itemCache.set('student:10',{data:{coverage:[],note:'확인 자료만',concepts:[{subject:'국어',concept:'근거 판단',units:['읽기'],review_count:2,wrong_exam_count:1,current_total:3,current_review:2,correct:1,total:3,wrong:2,partial:0,unanswered:0,label:'시험 내 반복',guidance:'조건을 확인하세요',unique_wrong_questions:2,evidence:[{day:'2026-11-14',exam:'시험 <x>',number:1,kind:'choice',result:'wrong',choice:'4',answer:2,pages:[1],catalog_id:'test',memo:'<img>'}]}]}})`,ctx);
 const html=vm.runInContext('examConceptPage(x)',ctx);assert.match(html,/정답 1 \/ 3문항/);assert.match(html,/시험 내 반복/);assert.match(html,/4번 \/ 2번/);assert.doesNotMatch(html,/<img>/);
});
test('number board distinguishes correct, wrong, partial, pending and administrative credit',()=>{
 const ctx=context();
 const html=vm.runInContext(`itemNumberBoard([1,2,3,4,5,6].map(id=>({...q,id,number:id,kind:id===3?'written':'choice'})),[
 {item_id:1,choice:'2',result:'correct'}, {item_id:2,choice:'1',result:'wrong'},
 {item_id:3,choice:'partial',result:'partial'}, {item_id:4,choice:'review',result:'partial'},
 {item_id:5,choice:'exempt',result:'correct'}])`,ctx);
 assert.match(html,/is-correct" data-item-edit="1"/);assert.match(html,/is-wrong" data-item-edit="2"/);
 assert.match(html,/is-partial" data-item-edit="3"/);assert.match(html,/is-pending" data-item-edit="4"/);
 assert.match(html,/is-correct" data-item-edit="5"/);assert.match(html,/is-pending" data-item-edit="6"/);
 assert.match(html,/서술형 3번 부분 정답/);assert.match(html,/전원 정답 \(분석 제외\)/);
});
test('only confirmed wrong, unanswered and partial questions appear in analysis',()=>{
 const ctx=context();
 const html=vm.runInContext(`itemWrongAnalysis([1,2,3,4,5,6,7].map(id=>({...q,id,number:id,summary:'요약 <img>',kind:id===3?'written':'choice'})),[
 {item_id:1,choice:'2',result:'correct'}, {item_id:2,choice:'1',result:'wrong'},
 {item_id:3,choice:'partial',result:'partial',earned:0}, {item_id:4,choice:'review',result:'partial'},
 {item_id:5,choice:'exempt',result:'correct'}, {item_id:7,choice:'blank',result:'unanswered'}],[],'국어')`,ctx);
 for(const id of [2,3,7])assert.match(html,new RegExp('data-item-edit="'+id+'"'));
 for(const id of [1,4,5,6])assert.doesNotMatch(html,new RegExp('data-item-edit="'+id+'"'));
 assert.match(html,/0 \/ 4점/);assert.match(html,/요약 &lt;img>/);assert.doesNotMatch(html,/<img>/);
});
test('main view keeps full editor collapsed and analysis above it',()=>{
 const html=vm.runInContext('examItemsPage(x)',context());
 assert.match(html,/<details class="item-response-editor" id="item-response-editor">/);
 assert.ok(html.indexOf('문항별 정오표')<html.indexOf('틀린 문제 분석'));
 assert.ok(html.indexOf('틀린 문제 분석')<html.indexOf('전체 응답 입력 및 수정'));
 assert.match(html,/<\/form><\/details>/);
});
test('concept page omits concepts with no review evidence',()=>{
 const ctx=context();vm.runInContext(`itemCache.set('student:10',{data:{coverage:[],note:'',concepts:[{subject:'국어',concept:'전부 맞은 개념',review_count:0,current_total:2}]}})`,ctx);
 const html=vm.runInContext('examConceptPage(x)',ctx);
 assert.doesNotMatch(html,/전부 맞은 개념/);assert.match(html,/복습할 오답 개념이 없습니다/);
});
test('correct rate counts complete answers across examinees, excluding pending and exempt records',()=>{
 const ctx=context();
 const result=vm.runInContext(`itemCorrectRates([q],[
 {item_id:1,grade_id:10,choice:'2',result:'correct'},
 {item_id:1,grade_id:11,choice:'1',result:'wrong'},
 {item_id:1,grade_id:12,choice:'partial',result:'partial',earned:2},
 {item_id:1,grade_id:13,choice:'blank',result:'unanswered'},
 {item_id:1,grade_id:14,choice:'review',result:'partial'},
 {item_id:1,grade_id:15,choice:'exempt',result:'correct'},
 {item_id:1,grade_id:16,choice:'',result:'wrong'},
 {item_id:1,grade_id:17,choice:'correct',result:'correct'},
 {item_id:1,grade_id:99,choice:'correct',result:'correct'},
 {item_id:2,grade_id:10,choice:'correct',result:'correct'}
 ],[10,11,12,13,14,15,16,17]).get(1)`,ctx);
 assert.equal(result.correct,2);assert.equal(result.total,5);assert.equal(result.exempt,1);
});
test('rates are shared by students and scoped to the selected question and subject',()=>{
 const ctx=context();vm.runInContext(`itemCache.get('exam:1').data.responses=[
 {grade_id:10,item_id:1,choice:'2',result:'correct'},
 {grade_id:11,item_id:1,choice:'4',result:'wrong'}]`,ctx);
 let html=vm.runInContext('examItemsPage(x)',ctx);assert.match(html,/class="item-rate"[^>]*>50%/);
 assert.match(html,/정답 1명 \/ 확인 2명/);
 vm.runInContext(`gradeStudent='2'`,ctx);html=vm.runInContext('examItemsPage(x)',ctx);
 assert.match(html,/class="item-rate"[^>]*>50%/);
 vm.runInContext(`x.subjects.push({id:3,name:'추가 과목',total:100});gradeSubject='3';itemCache.get('exam:1').data.items.push({...q,id:2,subject_id:3});itemCache.get('exam:1').data.responses.push({grade_id:10,item_id:2,choice:'2',result:'correct'})`,ctx);
 html=vm.runInContext('examItemsPage(x)',ctx);assert.match(html,/class="item-rate"[^>]*>100%/);
 assert.doesNotMatch(html,/class="item-rate"[^>]*>50%/);
});
test('rates distinguish zero correct from no data and cancellation, and round to one decimal',()=>{
 const ctx=context();
 const html=vm.runInContext(`itemNumberBoard([1,2,3,4].map(id=>({...q,id,number:id})),[],new Map([
 [1,{correct:0,total:2,exempt:0}],[2,{correct:0,total:0,exempt:0}],
 [3,{correct:0,total:0,exempt:2}],[4,{correct:2,total:3,exempt:0}]]))`,ctx);
 assert.match(html,/class="item-rate"[^>]*>0%/);assert.match(html,/class="item-rate"[^>]*>—/);
 assert.match(html,/class="item-rate"[^>]*>제외/);assert.match(html,/class="item-rate"[^>]*>66\.7%/);
 assert.match(html,/확인된 답안 없음/);assert.match(html,/정답 2명 \/ 확인 3명/);
 assert.doesNotMatch(html,/NaN|Infinity/);
});
test('peer exceptions identify unique and minority results without asserting uniqueness for incomplete cohorts',()=>{
 const ctx=context();
 const tag=(choice,result,correct,total,participants)=>{
  ctx.input={choice,result};ctx.rate={correct,total,participants,exempt:0};
  return vm.runInContext('itemRateInfo(input,rate).tag',ctx);
 };
 assert.equal(tag('2','correct',1,5,5),'나만 정답');
 assert.equal(tag('2','correct',2,5,5),'소수 정답');
 assert.equal(tag('1','wrong',4,5,5),'나만 오답');
 assert.equal(tag('blank','unanswered',4,5,5),'나만 오답');
 assert.equal(tag('2','correct',3,5,5),'');
 assert.equal(tag('1','wrong',4,5,6),'');
 assert.equal(tag('2','correct',1,5,6),'소수 정답');
 assert.equal(tag('2','correct',1,2,2),'');
 assert.equal(tag('review','partial',4,4,5),'');
 assert.equal(tag('exempt','correct',0,4,5),'');
 assert.equal(tag('partial','partial',4,5,5),'');
});
test('question buttons expose peer flags and wrong analysis compares only other examinees',()=>{
 const ctx=context();
 const html=vm.runInContext(`itemNumberBoard([q],[{item_id:1,choice:'1',result:'wrong'}],new Map([[1,{correct:4,total:5,participants:5}]]))`,ctx);
 assert.match(html,/<span class="item-peer-tag">나만 오답<\/span>/);
 const wrong=vm.runInContext(`itemWrongAnalysis([q],[{item_id:1,choice:'1',result:'wrong'}],[],'국어',new Map([[1,{correct:4,total:5,participants:5}]]))`,ctx);
 assert.match(wrong,/다른 학생 4명 중 4명 정답/);assert.match(wrong,/나만 오답/);
});
