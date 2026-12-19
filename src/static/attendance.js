'use strict';
const AttendanceSheet=(()=>{
 const key=(studentId,day)=>`${studentId}/${day}`;
 function days(month){
  const [year,number]=month.split('-').map(Number),count=new Date(Date.UTC(year,number,0)).getUTCDate();
  return Array.from({length:count},(_,i)=>`${month}-${String(i+1).padStart(2,'0')}`);
 }
 function shiftMonth(month,amount){
  const [year,number]=month.split('-').map(Number),date=new Date(Date.UTC(year,number-1+amount,1));
  return date.toISOString().slice(0,7);
 }
 function addDays(day,amount){const date=new Date(day+'T00:00:00Z');date.setUTCDate(date.getUTCDate()+amount);return date.toISOString().slice(0,10);}
 const distance=(first,last)=>Math.round((Date.parse(last+'T00:00:00Z')-Date.parse(first+'T00:00:00Z'))/86400000);
 function joinedRecords(state){
  const fullKey=a=>`${a.student_id}/${a.class_id??0}/${a.day}`,merged=new Map(state.attendance.map(a=>[fullKey(a),{...a}]));
  for(const fee of state.attendance_fees||[]){const k=fullKey(fee),record=merged.get(k)||{student_id:fee.student_id,class_id:fee.class_id,day:fee.day,status:'',memo:''};merged.set(k,{...record,fee_due:fee.fee_due,fee_paid:fee.fee_paid});}
  return [...merged.values()];
 }
 function changes(original,value){
  const result={},status=value.status||'',memo=value.memo||'';
  if(status!==(original.status||'')||(status&&memo!==(original.memo||''))){result.status=status;result.memo=status?memo:'';}
  for(const key of ['fee_due','fee_paid'])if(!!value[key]!==!!original[key])result[key]=!!value[key];
  return result;
 }
 function roster(state,filter){
  if(filter.scope==='student')return state.students.filter(s=>s.id===Number(filter.student_id));
  const cid=Number(filter.class_id),ids=new Set(state.enrollments.filter(r=>r.class_id===cid).map(r=>r.student_id));
  joinedRecords(state).filter(a=>a.class_id===cid).forEach(a=>ids.add(a.student_id));
  return state.students.filter(s=>ids.has(s.id)).toSorted((a,b)=>a.name.localeCompare(b.name,'ko')||a.id-b.id);
 }
 function records(state,filter){
  const cid=filter.scope==='class'?Number(filter.class_id):null;
  return new Map(joinedRecords(state).filter(a=>a.class_id===cid&&(filter.scope==='class'||a.student_id===Number(filter.student_id))).map(a=>[key(a.student_id,a.day),a]));
 }
 function canEdit(state,filter,sid,day,existing){
  return filter.scope==='student'||!!existing||state.enrollments.some(r=>r.student_id===sid&&r.class_id===Number(filter.class_id));
 }
 function timeline(state,filter){
  const dates=[...records(state,filter).values()].map(a=>a.day).sort();
  let first=dates[0]||state.today;
  const anniversary=new Date(first+'T00:00:00Z'),month=anniversary.getUTCMonth();
  anniversary.setUTCFullYear(Math.min(9999,anniversary.getUTCFullYear()+2));
  if(anniversary.getUTCMonth()!==month)anniversary.setUTCDate(0);
  let last=addDays(anniversary.toISOString().slice(0,10),-1);
  if(dates.at(-1)>last)last=dates.at(-1);
  if(filter.rangeStart&&filter.rangeStart<first)first=filter.rangeStart;
  if(filter.rangeEnd&&filter.rangeEnd>last)last=filter.rangeEnd;
  let requested=filter.start||state.today;
  requested=requested<'1900-01-01'?'1900-01-01':requested>'9998-12-01'?'9998-12-01':requested;
  if(requested<first)first=requested;
  if(addDays(requested,30)>last)last=addDays(requested,30);
  first=first<'1900-01-01'?'1900-01-01':first;last=last>'9998-12-31'?'9998-12-31':last;
  const count=Math.min(31,distance(first,last)+1),maxOffset=distance(first,last)+1-count;
  const offset=distance(first,requested);
  const start=addDays(first,offset),end=addDays(start,count-1);
  return {first,last,start,end,offset,maxOffset,days:Array.from({length:count},(_,i)=>addDays(start,i))};
 }
 function extendRange(range){
  return {rangeStart:range.offset===0?([addDays(range.first,-366),'1900-01-01'].sort().at(-1)):range.first,
   rangeEnd:range.offset===range.maxOffset?([addDays(range.last,366),'9998-12-31'].sort()[0]):range.last};
 }
 return {key,days,shiftMonth,roster,records,canEdit,addDays,timeline,extendRange,joinedRecords,changes};
})();
if(typeof module!=='undefined')module.exports=AttendanceSheet;
