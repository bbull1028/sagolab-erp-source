'use strict';
const exportOptions={q:'',student_id:'',month:'',attendance:true,journal:true,grades:true};
let exportBusy=false;
function exportsPage(){
 exportOptions.month ||= S.today.slice(0,7);
 const f=exportOptions,s=student(f.student_id),mon=f.month;
 const choices=S.students.filter(x=>matches(x,f.q)||x.id===Number(f.student_id));
 const counts={attendance:S.attendance.filter(x=>x.student_id===s?.id&&x.day.startsWith(mon)).length,journal:S.consultations.filter(x=>x.student_id===s?.id&&x.day.startsWith(mon)).length,grades:S.grades.filter(x=>x.student_id===s?.id&&x.day.startsWith(mon)).length};
 const sections=[['attendance','월간 출석부','클래스별 출결과 날짜별 메모'],['journal','상담 · 학생 일지','이 달에 작성한 상담과 개인 기록'],['grades','성적표','시험별 점수 · 동일 시험 평균 · 성적 메모']];
 return head('자료 내보내기','한 학생의 한 달 기록을 학원 양식의 PDF 한 파일로 모읍니다.')+
 `<section class="section export-panel"><div class="section-head"><h2>학생과 출력 월</h2><span class="badge">관리자용 기록</span></div><div class="section-body"><div class="export-fields">
 <label>학생 검색<input id="export-search" type="search" value="${e(f.q)}" placeholder="이름 · 학교 · 연락처"></label>
 <label>학생 선택<select id="export-student">${opts(choices.map(x=>[x.id,`${x.name} · ${x.school||'학교 미입력'} ${x.grade} (#${x.id})`]),f.student_id,'학생을 선택하세요')}</select></label>
 <label>출력 월<input id="export-month" type="month" value="${e(mon)}" min="1900-01" max="9998-12" required></label></div>
 <div class="export-heading"><h2>포함할 기록</h2><p class="sub">필요한 항목만 선택하세요. 각 항목은 새 페이지에서 시작합니다.</p></div>
 <div class="export-options">${sections.map(([key,label,desc])=>`<label class="export-option"><input type="checkbox" data-export-section="${key}" ${f[key]?'checked':''}><span><strong>${label}</strong><span class="cell-sub">${desc}</span></span><span class="badge">${s?counts[key]+'건':'—'}</span></label>`).join('')}</div>
 <div class="export-footer"><div><strong>${s?e(s.name)+' · '+e(mon):'학생을 먼저 선택하세요'}</strong><p class="sub">저장된 기록을 출력합니다. 기록이 없는 항목은 ‘기록 없음’으로 표시됩니다.</p></div><button type="button" class="button" data-action="export-download" ${!s||!sections.some(([key])=>f[key])||exportBusy?'disabled':''}>${exportBusy?'PDF 만드는 중…':'선택한 기록 PDF 받기'}</button></div>
 </div></section><p class="export-note">상담·학생 일지는 개인 기록이므로 PDF에도 그대로 포함됩니다. 시험지 PDF 파일은 성적 관리에서 따로 받을 수 있습니다.</p>`;
}
async function exportDownload(){
 if(exportBusy)return;
 const f=exportOptions,s=student(f.student_id),sections=['attendance','journal','grades'].filter(key=>f[key]);
 if(!s||!sections.length){toast('학생과 출력할 항목을 선택하세요.');return;}
 const params=new URLSearchParams({student_id:s.id,month:f.month,sections:sections.join(',')});
 const filename=`월간기록_${s.name.replace(/[<>:"/\\|?*\x00-\x1f]/g,'_')}_${f.month}.pdf`;
 exportBusy=true;render();
 try{
  const r=await requestApi('/api/pdf/monthly?'+params);
  if(!r.ok){const result=await r.json().catch(()=>({}));throw new Error(result.error||'PDF를 만들지 못했습니다. 다시 시도하세요.');}
  const blob=await r.blob(),link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download=filename;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),10000);
  toast('월간 기록 PDF를 내려받았습니다. 서버의 비공개 출력 폴더에도 보관됩니다.');
 }finally{exportBusy=false;if(page==='exports')render();}
}
document.addEventListener('change',event=>{
 const t=event.target;
 if(t.id==='export-student'){exportOptions.student_id=t.value;render();}
 if(t.id==='export-month'){if(t.value&&t.validity.valid){exportOptions.month=t.value;render();}else t.value=exportOptions.month;}
 if(t.dataset.exportSection){exportOptions[t.dataset.exportSection]=t.checked;render();}
});
document.addEventListener('input',event=>{
 if(event.target.id!=='export-search')return;
 exportOptions.q=event.target.value;
 const choices=S.students.filter(x=>matches(x,exportOptions.q)||x.id===Number(exportOptions.student_id));
 document.getElementById('export-student').innerHTML=opts(choices.map(x=>[x.id,`${x.name} · ${x.school||'학교 미입력'} ${x.grade} (#${x.id})`]),exportOptions.student_id,'학생을 선택하세요');
});
