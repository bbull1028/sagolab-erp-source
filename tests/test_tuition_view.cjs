const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const context=vm.createContext({document:{addEventListener(){}},S:{tuition:{receipts:[]}},e:s=>String(s)});
vm.runInContext(fs.readFileSync(require('node:path').join(__dirname,'../src/static/tuition.js'),'utf8'),context);
const run=code=>vm.runInContext(code,context);

test('completed first bundle points to the renewal, without adding the first fee',()=>{
 run(`a={cycles:[{sequence:1,complete:true,balance:175000,due_day:''},{sequence:2,complete:false,balance:175000,due_day:'2026-10-26',due_now:true}]}`);
 assert.equal(run('tuitionTarget(a).sequence'),2);
 assert.equal(run('tuitionDue(a)'),175000);
 run('a.cycles[1].balance=0; a.cycles[1].due_now=false');
 assert.equal(run('tuitionTarget(a).sequence'),2);
 assert.equal(run('tuitionDue(a)'),0);
});
test('recent receipt uses actual deposit date and excludes other accounts and voids',()=>{
 run(`S.tuition.receipts=[
 {id:1,student_id:1,class_id:1,day:'2026-10-28',amount:75000,void_reason:''},
 {id:2,student_id:1,class_id:1,day:'2026-09-25',amount:175000,void_reason:''},
 {id:3,student_id:1,class_id:1,day:'2026-11-01',amount:175000,void_reason:'중복'},
 {id:4,student_id:2,class_id:1,day:'2026-11-03',amount:175000,void_reason:''},
 {id:5,student_id:1,class_id:2,day:'2026-11-04',amount:175000,void_reason:''}];`);
 assert.equal(run('tuitionRecentReceipt({student_id:1,class_id:1}).day'),'2026-10-28');
 assert.equal(run('tuitionRecentReceipt({student_id:1,class_id:1}).amount'),75000);
 assert.equal(run('tuitionRecentReceipt({student_id:99,class_id:1})'),undefined);
});
test('deposit input has no earliest date, but keeps today as latest date',()=>{
 const html=run(`tuitionDateField('day','실제 입금일','2026-09-25',true,'2026-11-10','')`);
 assert.doesNotMatch(html,/\bmin=/);
 assert.match(html,/max="2026-11-10"/);
 assert.match(html,/value="2026-09-25"/);
});
test('automatic range and manual single date have distinct labels',()=>{
 assert.equal(run(`tuitionDueLabel({due_day:'2026-10-26',due_end:'2026-10-30'})`),'2026-10-26 ~ 10-30');
 assert.equal(run(`tuitionDueLabel({due_day:'2026-10-28',due_end:'2026-10-28'})`),'2026-10-28');
});
