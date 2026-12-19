const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const sheet=require('../src/static/attendance.js');
const state={today:'2026-12-09',students:[{id:1,name:'검증학생',school:'검증중',grade:'1'}],classes:[{id:1,name:'검증반'}],enrollments:[],attendance:[{id:7,student_id:1,class_id:1,day:'2026-12-01',status:'출석',memo:'메모'}],attendance_fees:[{id:2,student_id:1,class_id:1,day:'2026-12-01',fee_due:1,fee_paid:1},{id:3,student_id:1,class_id:null,day:'2026-12-02',fee_due:0,fee_paid:1},{id:4,student_id:1,class_id:1,day:'2026-12-03',fee_due:1,fee_paid:0}]};
const filter={scope:'class',class_id:'1'};

test('fee records merge without altering original attendance or leaking between scopes',()=>{
 const snapshot=JSON.stringify(state),records=sheet.records(state,filter);
 assert.equal(records.get('1/2026-12-01').status,'출석');
 assert.equal(records.get('1/2026-12-01').id,7);
 assert.equal(records.get('1/2026-12-01').fee_paid,1);
 assert.equal(records.get('1/2026-12-03').status,'');
 assert.equal(records.size,2);
 assert.equal(sheet.records(state,{scope:'student',student_id:'1'}).size,1);
 assert.equal(JSON.stringify(state),snapshot);
 assert.equal(sheet.roster({...state,attendance:[]},filter).length,1);
 assert.equal(sheet.canEdit(state,filter,1,'2026-12-03',records.get('1/2026-12-03')),true);
});

test('draft sends only changed fields, supports clear/undo, and preserves other writers',()=>{
 const original={status:'출석',memo:'메모',fee_due:1,fee_paid:0};
 assert.deepEqual(sheet.changes(original,{...original,fee_paid:true}),{fee_paid:true});
 assert.deepEqual(sheet.changes(original,{...original,status:'지각'}),{status:'지각',memo:'메모'});
 assert.deepEqual(sheet.changes(original,{...original,status:''}),{status:'',memo:''});
 assert.deepEqual(sheet.changes(original,{...original,fee_due:false}),{fee_due:false});
 assert.deepEqual(sheet.changes(original,{...original,fee_due:true}),{});
 assert.deepEqual(sheet.changes({}, {status:'',fee_paid:true}),{fee_paid:true});
});

test('actual attendance view shows both controls and marks while preserving the attendance selection',()=>{
 const node={addEventListener(){}};
 const context=vm.createContext({document:{body:{dataset:{}},querySelector:()=>node,addEventListener(){}},window:{addEventListener(){}},location:{hash:''},AttendanceSheet:sheet});
 const source=fs.readFileSync(path.join(__dirname,'../src/static/app.js'),'utf8').split('nav();refresh().catch')[0];
 vm.runInContext(source,context);
 vm.runInContext(`S=${JSON.stringify(state)};F.attendance.class_id='1';F.attendance.start='2026-12-01';F.attendance.month='2026-12';`,context);
 const html=vm.runInContext('attendancePage()',context);
 assert.match(html,/data-attendance-fee="fee_due"/);
 assert.match(html,/data-attendance-fee="fee_paid"/);
 assert.match(html,/aria-label="수강료 발생"/);
 assert.match(html,/aria-label="수강료 납부"/);
 assert.match(html,/value="출석" selected/);
 assert.match(html,/원비 장부 금액에 자동 반영되지 않습니다/);
});
