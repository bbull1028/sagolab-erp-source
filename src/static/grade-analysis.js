'use strict';
// Chart geometry uses observed scores; the server remains the source of mean/stddev.
const GradeAnalysis = (()=>{
 function layout(values,average,stddev){
  const scores=values.filter(Number.isFinite).toSorted((a,b)=>a-b);
  if(!scores.length)return null;
  const low=scores[0],high=scores.at(-1),span=high-low;
  const quantile=p=>{const pos=(scores.length-1)*p,i=Math.floor(pos);return scores[i]+(scores[Math.min(i+1,scores.length-1)]-scores[i])*(pos-i);};
  const groups=[];
  for(const score of scores){if(groups.at(-1)?.score===score)groups.at(-1).count++;else groups.push({score,count:1});}
  const lower=average-stddev,upper=average+stddev;
  return {low,high,span,groups,q1:quantile(.25),q3:quantile(.75),
   lower,upper,bandLow:Math.max(low,lower),bandHigh:Math.min(high,upper),
   below:scores.filter(v=>v<lower-1e-9).length,above:scores.filter(v=>v>upper+1e-9).length,
   within:scores.filter(v=>v>=lower-1e-9&&v<=upper+1e-9).length,
   position:score=>span?(score-low)/span:.5};
 }
 const percent=(score,total)=>score==null?null:score/total*100;
 const delta=(score,average)=>Math.abs(score-average)<1e-9?0:score-average;
 return {layout,percent,delta};
})();
if(typeof module!=='undefined')module.exports=GradeAnalysis;

function analysisSigned(value){return `${value>0?'+':''}${scoreText(value)}`;}
function analysisTick(value,d){const step=d.span/Math.max(1,d.groups.length-1),digits=step?Math.min(6,Math.max(2,Math.ceil(-Math.log10(step))+1)):2;return Number(value.toFixed(digits)).toString();}
function analysisDistribution(a,d,records){
 const left=110,width=940,top=55,scale=v=>left+d.position(v)*width,peak=Math.max(...d.groups.map(g=>g.count));
 const plotHeight=Math.max(170,peak*28),base=top+plotHeight,boxY=base+100,rowHeight=plotHeight/peak;
 const ticks=d.groups.map(g=>g.score),levels=peak<=6?Array.from({length:peak+1},(_,i)=>i):[0,1,Math.ceil(peak/2),peak];
 // Keep exact x positions; omit crowded tick text rather than moving student dots.
 const labels=new Set([d.low,d.high]),labelWidth=v=>String(v).length*10+16;
 let last=d.low;
 for(const v of ticks.slice(1,-1)){if(scale(v)-scale(last)>=(labelWidth(v)+labelWidth(last))/2&&scale(d.high)-scale(v)>=(labelWidth(v)+labelWidth(d.high))/2){labels.add(v);last=v;}}
 const grouped=new Map();for(const g of records.filter(g=>Number.isFinite(g.score))){if(!grouped.has(g.score))grouped.set(g.score,[]);grouped.get(g.score).push(g);}
 return `<svg class="analysis-svg distribution-svg" viewBox="0 0 1160 ${boxY+35}" role="img" aria-label="학생 한 명당 점 하나, 최저 ${d.low}점부터 최고 ${d.high}점까지 실제 점수 분포"><title>학생별 정확한 점수 · 평균 ${scoreText(a.average)} · 표준편차 ${scoreText(a.stddev)}</title>
 <rect x="${scale(d.bandLow)}" y="${top-15}" width="${Math.max(0,scale(d.bandHigh)-scale(d.bandLow))}" height="${plotHeight+15}" class="analysis-sigma-band"/>
 ${levels.map(n=>`<line x1="${left}" x2="${left+width}" y1="${base-n*rowHeight}" y2="${base-n*rowHeight}" class="analysis-grid"/><text x="${left-18}" y="${base-n*rowHeight+6}" text-anchor="end">${n}</text>`).join('')}
 <text x="10" y="24" class="analysis-small">동점 인원</text>
 <line x1="${left}" x2="${left+width}" y1="${base}" y2="${base}" class="analysis-axis"/>
 ${ticks.map(v=>`<line x1="${scale(v)}" x2="${scale(v)}" y1="${base}" y2="${base+7}" class="analysis-axis"/>${labels.has(v)?`<text x="${scale(v)}" y="${base+34}" text-anchor="middle">${v}</text>`:''}`).join('')}
 <text x="${left+width+25}" y="${base+34}" class="analysis-small">점수</text>
 <line x1="${scale(a.average)}" x2="${scale(a.average)}" y1="${top-22}" y2="${base}" class="analysis-mean"/>
 ${[d.lower,d.upper].filter(v=>a.stddev>0&&v>=d.low&&v<=d.high).map(v=>`<line x1="${scale(v)}" x2="${scale(v)}" y1="${top}" y2="${base}" class="analysis-sigma-line"/>`).join('')}
 ${[...grouped].map(([score,students])=>students.map((g,i)=>`<circle cx="${scale(score)}" cy="${base-(i+1)*rowHeight}" r="9" class="analysis-point" tabindex="0" aria-label="${e(name(g.student_id))} · ${score}점"><title>${e(name(g.student_id))} · ${score}점</title></circle>`).join('')).join('')}
 <text x="10" y="${boxY+6}" class="analysis-small">중앙 50%</text><line x1="${scale(d.low)}" x2="${scale(d.high)}" y1="${boxY}" y2="${boxY}" class="analysis-whisker"/>
 ${[d.low,d.high].map(v=>`<line x1="${scale(v)}" x2="${scale(v)}" y1="${boxY-10}" y2="${boxY+10}" class="analysis-whisker"/>`).join('')}
 <rect x="${scale(d.q1)}" y="${boxY-15}" width="${Math.max(1,scale(d.q3)-scale(d.q1))}" height="30" class="analysis-box"/><line x1="${scale(a.median)}" x2="${scale(a.median)}" y1="${boxY-20}" y2="${boxY+20}" class="analysis-median"/>
 </svg>`;
}
function analysisStudentPlot(a,d,records){
 const scored=records.filter(g=>g.score!=null).toSorted((a,b)=>b.score-a.score||name(a.student_id).localeCompare(name(b.student_id),'ko'));
 const left=155,width=370,scale=v=>left+d.position(v)*width,height=90+scored.length*52;
 const ticks=d.span?[d.low,(d.low+d.high)/2,d.high]:[d.low];
 return `<svg class="analysis-svg student-position-svg" viewBox="0 0 740 ${height}" role="img" aria-label="학생별 점수 위치와 평균 차이"><title>선택 과목 점수 높은 순 · 가로축 최저~최고점</title>
 <rect x="${scale(d.bandLow)}" y="45" width="${Math.max(0,scale(d.bandHigh)-scale(d.bandLow))}" height="${height-65}" class="analysis-sigma-band"/>
 ${ticks.map(v=>`<line x1="${scale(v)}" x2="${scale(v)}" y1="45" y2="${height-20}" class="analysis-grid"/><text x="${scale(v)}" y="26" text-anchor="middle">${analysisTick(v,d)}</text>`).join('')}
 <text x="590" y="26" text-anchor="middle">점수</text><text x="685" y="26" text-anchor="middle">평균 차이</text>
 <line x1="${scale(a.average)}" x2="${scale(a.average)}" y1="45" y2="${height-20}" class="analysis-mean"/>
 ${scored.map((g,i)=>{const y=72+i*52,delta=GradeAnalysis.delta(g.score,a.average),cls=delta<0?'analysis-below':'analysis-above';return `<g><title>${e(name(g.student_id))}: ${scoreText(g.score)}점, 평균 대비 ${analysisSigned(delta)}점${a.stddev?`, Z ${analysisSigned(delta/a.stddev)}`:''}</title><text x="135" y="${y+6}" text-anchor="end">${e(name(g.student_id).slice(0,7))}</text><line x1="${scale(a.average)}" x2="${scale(g.score)}" y1="${y}" y2="${y}" class="analysis-stem ${cls}"/><circle cx="${scale(g.score)}" cy="${y}" r="7" class="${cls}"/><text x="590" y="${y+6}" text-anchor="middle" class="analysis-score">${scoreText(g.score)}</text><text x="685" y="${y+6}" text-anchor="middle" class="${cls}">${analysisSigned(delta)}</text></g>`;}).join('')}</svg>`;
}
function analysisProfiles(exam,selected,records){
 if(exam.subjects.length===1){
  const a=selected.analysis;
  return `<div class="analysis-table-scroll">${table(['학생','점수','Z 점수'],records.map(g=>[e(name(g.student_id)),g.score==null?'미채점':scoreText(g.score),g.score==null||!a.stddev?'—':analysisSigned(GradeAnalysis.delta(g.score,a.average)/a.stddev)]))}</div><p class="analysis-note">Z = (점수 − 평균) ÷ 표준편차. 이 시험 응시자 안에서의 상대 위치입니다. 모두 동점이면 표시하지 않습니다.</p>`;
 }
 const heads=['학생',...exam.subjects.map(s=>`<button class="analysis-subject-link" type="button" data-action="exam-analysis-subject" data-id="${s.id}" ${s.id===selected.id?'aria-current="true"':''}>${e(s.name)}<span>${scoreText(s.total)}점 만점</span></button>`)];
 const rows=examRecords(exam).map(g=>[e(name(g.student_id)),...exam.subjects.map(s=>{const score=subjectRecord(g,s.id).score,p=GradeAnalysis.percent(score,s.total),level=p==null?'empty':Math.min(4,Math.floor(p/20));return `<span class="analysis-heat heat-${level} ${s.id===selected.id?'heat-selected':''}" title="${e(name(g.student_id))} · ${e(s.name)} · ${p==null?'미채점':`${scoreText(score)} / ${scoreText(s.total)}점 (${scoreText(p)}%)`}">${score==null?'—':scoreText(score)}</span>`;})]);
 rows.push(['과목 평균',...exam.subjects.map(s=>s.analysis.average==null?'—':scoreText(s.analysis.average))]);
 return `<div class="analysis-table-scroll analysis-heatmap">${table(heads,rows)}</div><div class="analysis-heat-legend"><span>만점 대비 비율</span>${[0,1,2,3,4].map(i=>`<span class="heat-${i}">${i*20}~${(i+1)*20}%</span>`).join('')}<span>— 미채점</span></div><p class="analysis-note">칸의 숫자는 실제 점수입니다. 과목 이름을 누르면 해당 과목의 분석으로 전환합니다. 시험별 난이도를 보정한 비교는 아닙니다.</p>`;
}
function examAnalysis(exam){
 const picker=subjectPicker(exam),selected=exam.subjects.find(s=>String(s.id)===gradeSubject),a=selected.analysis;
 const records=examRecords(exam).map(g=>subjectRecord(g,selected.id));
 if(!a.count)return picker+empty('입력된 점수가 아직 없습니다',btn('3단계 점수 입력','exam-step','3'));
 const d=GradeAnalysis.layout(records.map(g=>g.score),a.average,a.stddev);
 const metrics=[['평균',scoreText(a.average),'점'],['표준편차',scoreText(a.stddev),'점'],['중앙값',scoreText(a.median),'점'],['최저 ↔ 최고',`${scoreText(d.low)} ~ ${scoreText(d.high)}`,'점'],['채점 인원',`${a.count} / ${records.length}`,'명']];
 return picker+`<div class="section-body analysis-dashboard"><div class="analysis-summary"><div><span class="analysis-eyebrow">SCORE INSIGHT</span><h3>${e(selected.name)} · 점수의 중심과 퍼짐</h3><p>${d.span?`${scoreText(d.low)}~${scoreText(d.high)}점에 분포 · 최고·최저 차이 ${scoreText(d.span)}점`:`채점한 ${a.count}명 모두 ${scoreText(d.low)}점`}</p></div><span class="analysis-range-tag">${d.span?'실제 점수 구간 확대':'전원 동일 점수'}</span></div>
 <div class="analysis-metrics">${metrics.map(([label,value,unit])=>`<div><span>${label}</span><strong>${value}<small>${unit}</small></strong></div>`).join('')}</div>
 <section class="analysis-panel analysis-distribution"><div class="analysis-panel-head"><div><h3>점수 분포 · 표준편차</h3><p>최저점과 최고점 사이를 펼쳐 봅니다. 점에 마우스를 올리면 학생을 확인할 수 있습니다.</p></div></div>
 <div class="analysis-legend"><span><i class="legend-dot"></i>학생 1명 = 점 1개</span><span><i class="legend-mean"></i>평균 ${scoreText(a.average)}</span><span><i class="legend-band"></i>평균 ± 1표준편차</span><span><i class="legend-median"></i>중앙값 ${scoreText(a.median)}</span></div>
 <div class="analysis-wide-scroll">${analysisDistribution(a,d,records)}</div>
 <div class="analysis-quartiles"><span>최저 <b>${scoreText(d.low)}</b></span><span>하위 25% 지점 <b>${scoreText(d.q1)}</b></span><span>중앙값 <b>${scoreText(a.median)}</b></span><span>상위 25% 지점 <b>${scoreText(d.q3)}</b></span><span>최고 <b>${scoreText(d.high)}</b></span></div>
 <div class="analysis-insights"><article><span>평균 주변의 학생</span><strong>${d.within}<small> / ${a.count}명</small></strong><p>${scoreText(d.lower)}~${scoreText(d.upper)}점, 평균 ± 1표준편차 안에 있습니다.</p></article><article><span>중앙 50%의 점수 범위</span><strong>${scoreText(d.q1)} ~ ${scoreText(d.q3)}<small>점</small></strong><p>사분위 범위 ${scoreText(d.q3-d.q1)}점 · 중간 점수들의 퍼짐을 보여줍니다.</p></article><article><span>평균 주변 범위의 바깥</span><strong>아래 ${d.below}<small>명</small> · 위 ${d.above}<small>명</small></strong><p>${a.stddev?'평균 ± 1표준편차 바깥의 인원입니다. 학생별 오답·코멘트와 함께 살펴보세요.':'점수가 모두 같아 학생 간 점수 차이가 없습니다.'}</p></article></div>
 <p class="analysis-note">점 하나는 학생 한 명입니다. 실제 점수 위치에 표시하며, 같은 점수는 세로로 쌓습니다. 표준편차 범위는 최저점과 최고점 사이에 표시합니다.</p></section>
 <div class="analysis-lower"><section class="analysis-panel"><div class="analysis-panel-head"><div><h3>학생별 위치 · 평균과의 거리</h3><p>점수 높은 순 · 파란 점은 평균 이상, 주황 점은 평균 미만</p></div></div><div class="analysis-student-scroll">${analysisStudentPlot(a,d,records)}</div>${a.pending?`<p class="analysis-note">미채점 ${a.pending}명은 점수 위치에서 제외했습니다.</p>`:''}</section>
 <section class="analysis-panel"><div class="analysis-panel-head"><div><h3>${exam.subjects.length>1?'학생 × 과목 점수표':'학생별 표준화 위치'}</h3><p>${exam.subjects.length>1?'과목별 점수를 색으로 함께 읽습니다.':'평균에서 표준편차 몇 배만큼 떨어져 있는지 봅니다.'}</p></div></div>${analysisProfiles(exam,selected,records)}</section></div>
 <details class="analysis-method"><summary>계산 기준 보기</summary><p>선택 과목의 채점된 ${a.count}명 기준, 미채점 ${a.pending}명 제외, 0점 포함. 표준편차는 이 응시 집단 전체를 기준으로 계산합니다. 사분위수는 정렬한 점수의 위치를 선형 보간합니다. 학생 수가 적으면 한 명의 점수에도 분포가 크게 달라질 수 있습니다. 정규분포를 가정하거나 전국 등급으로 환산하지 않습니다.</p></details>
 <div class="exam-save-bar">${btn('학생별 결과 코멘트 작성','exam-step','5',false)}</div></div>`;
}
