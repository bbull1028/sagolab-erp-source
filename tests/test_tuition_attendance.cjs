const {test}=require('node:test');
const assert=require('node:assert/strict');
const dates=require('../src/static/tuition-attendance.js');
const accounts=[{student_id:1,class_id:10,start_day:'2026-11-01'},{student_id:2,class_id:10},{student_id:1,class_id:20}];
const record=(day,status='출석',student_id=1,class_id=10)=>({day,status,student_id,class_id});

test('shows only actual attendance, late, makeup and clinic dates, without empty days',()=>{
 const input=['출석','지각','보강','클리닉','결석','조퇴','공결',''].map((s,i)=>record(`2026-11-0${i+1}`,s));
 const result=dates.view(input,accounts,'2026-11-10','2026-11-10');
 assert.equal(result.rows.length,1);
 assert.deepEqual(result.rows[0].entries.map(e=>e.status),['출석','지각','보강','클리닉']);
 assert.equal(input.length,8);
});
test('six-week window includes its endpoints and respects October cutoff',()=>{
 const result=dates.view([record('2026-10-01'),record('2026-10-02'),record('2026-11-13'),record('2026-11-14')],accounts,'2026-11-13','2026-11-13');
 assert.equal(result.start,'2026-10-02');assert.equal(result.end,'2026-11-13');
 assert.deepEqual(result.rows[0].entries.map(e=>e.day),['2026-10-02','2026-11-13']);
 assert.equal(dates.view([],accounts,'2026-10-05','2026-11-10').start,'2026-10-01');
});
test('historical query excludes later records and future query is capped at today',()=>{
 const input=[record('2026-10-04'),record('2026-11-01'),record('2026-11-11')];
 assert.deepEqual(dates.view(input,accounts,'2026-10-31','2026-11-10').rows[0].entries.map(e=>e.day),['2026-10-04']);
 assert.equal(dates.view(input,accounts,'2026-12-01','2026-11-10').end,'2026-11-10');
});
test('weeks run Monday to Sunday across month and year boundaries',()=>{
 assert.equal(dates.monday('2026-11-01'),'2026-10-26');assert.equal(dates.monday('2026-11-02'),'2026-11-02');
 assert.equal(dates.monday('2027-01-03'),'2026-12-28');assert.equal(dates.shift('2028-03-01',-1),'2028-02-29');
 const result=dates.view([record('2026-11-02'),record('2026-11-01')],accounts,'2026-11-10','2026-11-10');
 assert.deepEqual(result.rows[0].weeks.map(w=>[w.start,w.end]),[['2026-10-26','2026-11-01'],['2026-11-02','2026-11-08']]);
});
test('class/student filters do not mix records and display is independent of fee start date',()=>{
 const result=dates.view([record('2026-10-04'),record('2026-10-04','클리닉',1,20),record('2026-10-04','출석',2,10),record('2026-10-04','출석',1,null)],accounts.slice(0,1),'2026-11-10','2026-11-10');
 assert.equal(result.rows.length,1);assert.equal(result.rows[0].entries.length,1);
 assert.equal(result.rows[0].entries[0].class_id,10);
});
