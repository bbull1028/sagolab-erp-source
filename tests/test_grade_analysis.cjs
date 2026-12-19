const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const analysis=require('../src/static/grade-analysis.js');
const close=(actual,expected)=>assert.ok(Math.abs(actual-expected)<1e-8,`${actual} != ${expected}`);

test('observed score axis expands 86 through 100 with no zero baseline',()=>{
 const d=analysis.layout([86,97,100,91,86,100,95],655/7,5.58);
 assert.equal(d.low,86);assert.equal(d.high,100);assert.equal(d.span,14);
 assert.equal(d.position(86),0);assert.equal(d.position(100),1);assert.equal(d.position(93),.5);
 assert.equal(d.groups.reduce((s,g)=>s+g.count,0),7);assert.deepEqual(d.groups,[{score:86,count:2},{score:91,count:1},{score:95,count:1},{score:97,count:1},{score:100,count:2}]);
 assert.equal(d.q1,88.5);assert.equal(d.q3,98.5);assert.equal(d.within,3);
});
test('one or identical scores do not invent a score interval or divide by zero',()=>{
 for(const values of [[0],[100,100,100]]){
  const v=values[0],d=analysis.layout(values,v,0);
  assert.equal(d.low,v);assert.equal(d.high,v);assert.equal(d.position(v),.5);
  assert.equal(d.groups.length,1);assert.equal(d.groups[0].count,values.length);
  assert.equal(d.within,values.length);assert.equal(d.below,0);assert.equal(d.above,0);
 }
 assert.equal(analysis.layout([null,null],null,null),null);
});
test('missing scores are excluded, zero is counted, decimals and maximum land exactly once',()=>{
 const d=analysis.layout([null,0,25,50,75,100,undefined],50,25);
 assert.deepEqual(d.groups.map(g=>g.score),[0,25,50,75,100]);assert.ok(d.groups.every(g=>g.count===1));assert.equal(d.within,3);assert.equal(d.below,1);assert.equal(d.above,1);
 const tiny=analysis.layout([99.98,99.99,100],99.99,.0081649);
 assert.equal(tiny.groups.reduce((s,g)=>s+g.count,0),3);close(tiny.q1,99.985);close(tiny.q3,99.995);
});
test('sigma band stays inside observed scores and proportions respect subject totals',()=>{
 const d=analysis.layout([0,0,0,100],25,Math.sqrt(1875));
 assert.equal(d.bandLow,0);close(d.bandHigh,25+Math.sqrt(1875));
 assert.equal(analysis.percent(30,50),60);assert.equal(analysis.percent(0,50),0);assert.equal(analysis.percent(null,100),null);
 assert.equal(analysis.delta(100,100),0);
});
test('actual view handles empty, tied and multi-subject records without invalid SVG coordinates',()=>{
 const escaped=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
 const context=vm.createContext({e:escaped,scoreText:v=>v==null?'—':Number(v.toFixed(2)).toString(),name:id=>id===1?'<검증학생>':'검증 '+id,
  subjectPicker:()=>'',gradeSubject:'0',empty:s=>s,btn:s=>s,table:(heads,rows)=>JSON.stringify({heads,rows}),
  examRecords:x=>x.records,subjectRecord:(g,sid)=>sid===0?g:{...g,score:g.extra??null}});
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/static/grade-analysis.js'),'utf8'),context);
 const run=x=>{context.exam=x;return vm.runInContext('examAnalysis(exam)',context);};
 const a={count:2,pending:0,average:100,stddev:0,median:100,minimum:100,maximum:100};
 const exam={subjects:[{id:0,name:'국어',total:100,analysis:a}],records:[{student_id:1,score:100},{student_id:2,score:100}]};
 let html=run(exam);assert.ok(html.includes('모두 100점'));assert.ok(html.includes('&lt;검증학생&gt;'));assert.ok(!/NaN|Infinity/.test(html));
 exam.subjects.push({id:2,name:'영어',total:50,analysis:{...a,average:25}});exam.records[0].extra=25;
 html=run(exam);assert.ok(html.includes('학생 × 과목'));assert.ok(html.includes('exam-analysis-subject'));assert.ok(html.includes('heat-2'));assert.ok(html.includes('heat-empty'));
 exam.subjects[0].analysis={count:0,pending:2};assert.ok(run(exam).includes('입력된 점수가 아직 없습니다'));
});

test('narrow decimal intervals have distinct axis labels and subject buttons switch the analysis',async()=>{
 const context=vm.createContext({document:{addEventListener(){}},render(){},toast(){},confirm:()=>true});
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/static/grade-analysis.js'),'utf8'),context);
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/static/grades.js'),'utf8'),context);
 const labels=vm.runInContext(`(()=>{const d=GradeAnalysis.layout([99.98,99.99,100],99.99,.008);return d.groups.map(g=>analysisTick(g.score,d));})()`,context);
 assert.equal(new Set(labels).size,labels.length);
 await vm.runInContext("gradeAction('exam-analysis-subject',4)",context);
 assert.equal(vm.runInContext('gradeSubject',context),'4');
});

test('distribution plots every student at the exact score, stacks ties and keeps missing scores out',()=>{
 const context=vm.createContext({e:s=>String(s).replaceAll('<','&lt;'),scoreText:String,name:id=>'학생 '+id});
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../src/static/grade-analysis.js'),'utf8'),context);
 for(const values of [[85,86,89,92,93,96,96,null],[99.98,99.99,100],[0],Array(30).fill(90)]){
  context.values=values;
  const svg=vm.runInContext(`(()=>{const scores=values.filter(Number.isFinite),average=scores.reduce((s,v)=>s+v,0)/scores.length,a={average,stddev:0,median:average};return analysisDistribution(a,GradeAnalysis.layout(values,average,0),values.map((score,i)=>({student_id:i+1,score})));})()`,context);
  const dots=[...svg.matchAll(/<circle cx="([^"]+)" cy="([^"]+)" r="9" class="analysis-point"[^>]*><title>학생 (\d+) · ([^<]+)점<\/title>/g)];
  const scores=values.filter(Number.isFinite),low=Math.min(...scores),high=Math.max(...scores),seen=new Map();
  assert.equal(dots.length,scores.length);assert.ok(!/NaN|Infinity|analysis-histogram/.test(svg));
  for(const [,x,y,id,score] of dots){
   const value=values[Number(id)-1];assert.equal(Number(score),value);close(Number(x),110+(high===low?.5:(value-low)/(high-low))*940);
   const ys=seen.get(value)||[];assert.ok(ys.every(previous=>Math.abs(previous-Number(y))>=28));ys.push(Number(y));seen.set(value,ys);
  }
 }
});
