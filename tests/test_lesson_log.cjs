const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

function setup(){
 const element={addEventListener(){}};
 const document={body:{dataset:{}},addEventListener(){},querySelector:()=>element};
 const ctx=vm.createContext({document,window:{addEventListener(){}},location:{hash:'#lessons/1'},
  FormData:class {
   constructor(data){this.data=data;}
   get(name){return this.data[name]??'';}
   getAll(name){return this.data[name]??[];}
  }});
 const run=code=>vm.runInContext(code,ctx);
 for(const file of ['lessons.js','app.js']){
  const text=fs.readFileSync(path.join(__dirname,'../src/static',file),'utf8');
  run(text.split('nav();refresh().catch')[0]);
 }
 run(`S={today:'2026-12-16',classes:[{id:1,name:'과학 <A>',teacher:'담당자',active:1},{id:2,name:'수학',active:1}],
 students:[{id:1,name:'가',status:'재원'},{id:2,name:'나',status:'재원'}],
 enrollments:[{class_id:1,student_id:1,start:'2026-01-01'},{class_id:2,student_id:2,start:'2026-01-01'}],
 lessons:[
 {class_id:1,id:1,day:'2026-12-16',title:'첫 수업',content:'<b>하나</b>',student_ids:[1]},
 {class_id:1,id:2,day:'2026-12-16',title:'두 번째 수업',content:'둘',student_ids:[]},
 {class_id:1,id:3,day:'2026-12-09',title:'지난 주',content:'셋',student_ids:[1]},
 {class_id:1,id:4,day:'2026-11-25',title:'지난 달',content:'넷',student_ids:[1]},
 {class_id:2,id:5,day:'2026-12-16',title:'옆 반 수업',content:'다섯',student_ids:[2]}]};
 lessonClassId=1;`);
 return {run,ctx};
}

test('class tools expose the dated log and preserve all original actions',()=>{
 const {run}=setup(), html=run('classesPage()');
 for (const action of ['class-members','class-attendance','class-edit','class-delete']){
  assert.match(html,new RegExp('class="soft-action[^"]*" data-action="'+action+'" data-id="1"'));
 }
 assert.match(html,/href="#lessons\/1"/);
 assert.match(html,/수업 일지/);
 assert.match(html,/과학 &lt;A&gt;/);
});

test('class history shows every date newest first even on a day with no entry',()=>{
 const {run}=setup();
 for(const page of ['lessonsPage()', "F.lessons.scope='month';setLessonDay('2026-11-28');lessonsPage()"]){
  const html=run(page);
  assert.match(html,/두 번째 수업[\s\S]*첫 수업[\s\S]*지난 주[\s\S]*지난 달/);
  assert.doesNotMatch(html,/옆 반 수업/);
  assert.match(html,/data-action="lesson-all" aria-pressed="true"/);
 }
 assert.match(run('lessonsPage()'),/type="date" id="lesson-date" value="2026-11-28"/);
});

test('explicit date and month filters stay scoped to this class',()=>{
 const {run}=setup();
 const today=run("F.lessons.scope='day';lessonsPage()");
 assert.match(today,/type="date" id="lesson-date" value="2026-12-16"/);
 assert.match(today,/첫 수업/);
 assert.match(today,/두 번째 수업/);
 assert.match(today,/&lt;b&gt;하나&lt;\/b&gt;/);
 assert.doesNotMatch(today,/옆 반 수업|지난 주|지난 달/);
 const month=run("F.lessons.scope='month';lessonsPage()");
 assert.match(month,/지난 주/);
 assert.doesNotMatch(month,/지난 달|옆 반 수업/);
 const all=run("F.lessons.scope='all';lessonsPage()");
 assert.match(all,/지난 달/);
 assert.doesNotMatch(all,/옆 반 수업/);
 assert.match(run("lessonCards([S.lessons[0]],true)"),/#lessons\/1\/2026-12-16/);
});

test('draft text and deselected members survive class and day changes without mixing',()=>{
 const {run}=setup();
 run("rememberLesson({dataset:{class:'1',day:'2026-12-16'},teacher:'담당자',content:'임시 <내용>',lesson_student:[]})");
 const initial=run('lessonsPage()');
 assert.match(initial,/임시 &lt;내용&gt;/);
 assert.match(initial,/lesson-count">0명/);
 assert.doesNotMatch(run("setLessonDay('2026-12-17');lessonsPage()"),/임시/);
 assert.doesNotMatch(run("setLessonDay('2026-12-16');lessonClassId=2;lessonsPage()"),/임시/);
 assert.equal(run('lessonClassId=1;lessonsPage()'),initial);
});

test('saving needs only the body and respects the selected date and roster',()=>{
 const {run}=setup();
 const payload=run("lessonPayload({content:'내용',lesson_student:['1'],teacher:'담당자'},'1','2026-01-03')");
 assert.deepEqual({...payload,student_ids:[...payload.student_ids]},
  {title:'수업 일지',class_id:1,teacher:'담당자',student_ids:[1],day:'2026-01-03',content:'내용'});
 assert.throws(()=>run("lessonPayload({content:'   '},'1','2026-01-03')"),/수업 내용을/);
});
