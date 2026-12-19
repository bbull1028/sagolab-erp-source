(function(root,factory){
 const api=factory();
 if(typeof module==='object'&&module.exports)module.exports=api;
 else root.TuitionAttendance=api;
})(typeof globalThis==='object'?globalThis:this,function(){
 'use strict';
 const statuses=new Set(['출석','지각','보강','클리닉']);
 function shift(day,amount){const d=new Date(day+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+amount);return d.toISOString().slice(0,10);}
 function monday(day){const d=new Date(day+'T00:00:00Z');return shift(day,-((d.getUTCDay()+6)%7));}
 function view(records,accounts,referenceDay,today,cutoff='2026-10-01'){
  const end=referenceDay>today?today:referenceDay,start=shift(end,-42)>cutoff?shift(end,-42):cutoff;
  const rows=accounts.map(account=>{
   const entries=records.filter(r=>r.student_id===account.student_id&&r.class_id===account.class_id&&r.day>=start&&r.day<=end&&statuses.has(r.status)).toSorted((a,b)=>a.day.localeCompare(b.day));
   const weeks=new Map();
   for(const entry of entries){const week=monday(entry.day);if(!weeks.has(week))weeks.set(week,[]);weeks.get(week).push(entry);}
   return {account,entries,weeks:[...weeks].map(([start,entries])=>({start,end:shift(start,6),entries}))};
  }).filter(row=>row.entries.length);
  return {start,end,rows};
 }
 return {view,shift,monday};
});
