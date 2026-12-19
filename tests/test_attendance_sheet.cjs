const {test}=require('node:test');
const assert=require('node:assert/strict');
const sheet=require('../src/static/attendance.js');

const state={
 today:'2026-10-29',
 students:[{id:1,name:'가학생'},{id:2,name:'나학생'},{id:3,name:'다학생'},{id:4,name:'라학생'},{id:5,name:'마학생'}],
 enrollments:[
  {student_id:1,class_id:10,start:'2026-10-10',end:null},
  {student_id:2,class_id:10,start:'2026-09-01',end:'2026-10-15'},
  {student_id:3,class_id:20,start:'2026-01-01',end:null},
  {student_id:4,class_id:10,start:'2026-11-01',end:null}],
 attendance:[
  {student_id:5,class_id:10,day:'2026-10-05',status:'지각',memo:'기존 이력'},
  {student_id:1,class_id:10,day:'2026-10-10',status:'출석',memo:''},
  {student_id:1,class_id:20,day:'2026-10-10',status:'결석',memo:''},
  {student_id:1,class_id:null,day:'2026-10-10',status:'보강',memo:'개별'},
  {student_id:3,class_id:10,day:'2026-09-30',status:'출석',memo:''}]
};
const filter={scope:'class',class_id:'10',month:'2026-10'};

test('calendar handles leap years, short months and year rollover',()=>{
 assert.equal(sheet.days('2024-02').length,29);
 assert.equal(sheet.days('2026-02').length,28);
 assert.equal(sheet.days('2026-04').at(-1),'2026-04-30');
 assert.equal(sheet.days('2026-10').at(-1),'2026-10-31');
 assert.equal(sheet.shiftMonth('2026-12',1),'2027-01');
 assert.equal(sheet.shiftMonth('2026-01',-1),'2025-12');
});
test('class roster follows assignments regardless of dates and retains historical records',()=>{
 assert.deepEqual(sheet.roster(state,filter).map(s=>s.id),[1,2,3,4,5]);
 assert.deepEqual(sheet.roster(state,{...filter,month:'2026-11'}).map(s=>s.id),[1,2,3,4,5]);
 assert.deepEqual(sheet.roster(state,{...filter,class_id:'20'}).map(s=>s.id),[1,3]);
 const updated={...state,enrollments:[...state.enrollments,{student_id:3,class_id:10,start:'2026-10-29',end:null}]};
 assert.deepEqual(sheet.roster(updated,filter).map(s=>s.id),[1,2,3,4,5]);
});
test('assigned students can be marked before start and after end; unassigned students cannot',()=>{
 assert.equal(sheet.canEdit(state,filter,1,'2026-10-09'),true);
 assert.equal(sheet.canEdit(state,filter,1,'2026-10-10'),true);
 assert.equal(sheet.canEdit(state,filter,2,'2026-10-15'),true);
 assert.equal(sheet.canEdit(state,filter,2,'2026-10-16'),true);
 assert.equal(sheet.canEdit(state,filter,5,'2026-10-05',state.attendance[0]),true);
 assert.equal(sheet.canEdit(state,filter,5,'2026-10-06'),false);
});
test('records remain available across date windows without leaking between classes or individual scope',()=>{
 const records=sheet.records(state,filter);
 assert.equal(records.size,3);
 assert.equal(records.get(sheet.key(1,'2026-10-10')).status,'출석');
 const individual={scope:'student',student_id:'1',month:'2026-10'};
 assert.deepEqual(sheet.roster(state,individual).map(s=>s.id),[1]);
 assert.equal(sheet.records(state,individual).get(sheet.key(1,'2026-10-10')).status,'보강');
 assert.equal(sheet.records(state,{...filter,month:'2026-11'}).size,3);
 assert.equal(sheet.records(state,individual).size,1);
});

test('timeline starts at first actual attendance; enrollment dates do not set the range',()=>{
 const range=sheet.timeline(state,filter);
 assert.equal(range.first,'2026-09-30');
 assert.equal(range.last,'2028-09-29');
 assert.equal(range.start,'2026-10-29');
 assert.equal(range.end,'2026-11-28');
 assert.equal(range.days.length,31);
 const empty=sheet.timeline({...state,attendance:[]},filter);
 assert.equal(empty.first,state.today);
 assert.equal(empty.last,'2028-10-28');
 const individual=sheet.timeline(state,{scope:'student',student_id:'1'});
 assert.equal(individual.first,'2026-10-10');
});
test('date windows cross month, leap day and year boundaries one day at a time',()=>{
 for(const [start,end] of [['2024-02-01','2024-03-02'],['2026-12-20','2027-01-19']]){
  const range=sheet.timeline(state,{...filter,start});
  assert.equal(range.start,start);assert.equal(range.end,end);
  assert.equal(new Set(range.days).size,31);
  assert.equal(range.days[1],sheet.addDays(start,1));
 }
});
test('future and past month jumps are not restricted to the initial two years',()=>{
 for(const start of ['2016-04-01','2036-08-01']){
  const range=sheet.timeline(state,{...filter,start});
  assert.equal(range.start,start);
  assert.ok(range.first<=start);assert.ok(range.last>=range.end);
 }
});
test('slider expands repeatedly at either end without changing the displayed day',()=>{
 let f={...filter,start:'2026-09-30'};
 let range=sheet.timeline(state,f);
 for(let i=0;i<5;i++){
  f={...f,...sheet.extendRange(range)};
  const expanded=sheet.timeline(state,f);
  assert.ok(expanded.first<range.first);
  assert.equal(expanded.start,range.start);
  f.start=expanded.first;range=sheet.timeline(state,f);
 }
 assert.ok(range.first<'2022-01-01');
 f={...filter};range=sheet.timeline(state,f);
 for(let i=0;i<5;i++){
  f.start=sheet.addDays(range.last,-30);range=sheet.timeline(state,f);
  f={...f,...sheet.extendRange(range)};
  const expanded=sheet.timeline(state,f);
  assert.ok(expanded.last>range.last);
  assert.equal(expanded.start,range.start);
  range=expanded;
 }
 assert.ok(range.last>'2032-01-01');
});
test('later saved history remains reachable and the displayed window is always small',()=>{
 const updated={...state,attendance:[...state.attendance,{student_id:1,class_id:10,day:'2035-03-15',status:'출석'}]};
 const range=sheet.timeline(updated,filter);
 assert.equal(range.last,'2035-03-15');
 assert.equal(range.days.length,31);
});
