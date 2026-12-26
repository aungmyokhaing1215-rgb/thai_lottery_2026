// ─── E. สายมู/ความเชื่อ (อ้างอิงวันที่งวด + โหราศาสตร์ไทย) ───────────────────────
// คืน array ของ object สูตรความเชื่อ ใช้ร่วมกันทั้งหน้าคำนวณและ backtest
function _formulaEsc(v){
  return String(v??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

function _formulaGroupLabel(group){
  return ({
    A:'A · พื้นบ้าน',B:'B · ล็อตเตอรี่พลัส',C:'C · พิชิตโชค',D:'D · Arithmetic',
    E:'E · สายมู',F:'F · Rolling',G:'G · แม่นขั้นเทพ',H:'H · มิสเตอร์ซี',I:'I · จักรพรรดิ',J:'J · เจ้าสัว',HM:'HM · Hermes Pool 1-4',FANO:'ระนาบฟาโน · รางวัลที่ 1'
  })[group]||group||'-';
}

function _formulaConsensusType(num,target){
  const n=String(num);
  const t=String(target||'').toLowerCase();
  if(n.length===1)return {key:'digit',label:'เลขวิ่ง'};
  if(t.includes('front'))return {key:'front3',label:'หน้า 3'};
  if(t.includes('back')||t.includes('ท้าย'))return {key:'back3',label:'ท้าย 3'};
  if(t.includes('prize1'))return {key:'prize1',label:'รางวัลที่ 1'};
  if(n.length===3)return {key:'top3',label:'3 ตัวบน'};
  if(n.length===2)return {key:'bottom2',label:'2 ตัว'};
  return {key:'other',label:'อื่น ๆ'};
}

function _formulaBacktestEdgeByName(){
  const map=new Map();
  for(const row of LotteryServerData.formula.backtestRows||[]){
    const clean=String(row.name||'').replace(/\s+/g,' ').trim();
    if(clean)map.set(clean,row.edge||0);
    const code=clean.match(/^([A-Z]\d+)/)?.[1];
    if(code)map.set(code,row.edge||0);
  }
  return map;
}

function _formulaBacktestRowsByName(){
  const map=new Map();
  for(const row of LotteryServerData.formula.backtestRows||[]){
    const clean=String(row.name||'').replace(/\s+/g,' ').trim();
    if(clean)map.set(clean,row);
    const code=clean.match(/^([A-Z]+\d+)/)?.[1];
    if(code)map.set(code,row);
  }
  return map;
}

function _formulaTitleCode(title,source){
  const group=String(source||'').trim()[0]||'';
  const t=String(title||'');
  const direct=t.match(/^([DX]\d+)/)?.[1];
  if(direct)return direct;
  const n=t.match(/(?:แม่นขั้นเทพ|มิสเตอร์ซี)\s*(\d+)/)?.[1];
  if(group&&n)return `${group}${n}`;
  return '';
}

function _formulaBacktestProfileForTitle(title,source){
  const map=_formulaBacktestRowsByName();
  const clean=String(title||'').replace(/\s+/g,' ').trim();
  const code=_formulaTitleCode(clean,source);
  let row=(code&&map.get(code))||map.get(clean)||null;
  if(!row){
    const tokens=clean.split(/[\s·:()\-—]+/).filter(t=>t.length>1&&!/^\d+$/.test(t));
    let bestScore=0;
    for(const [name,candidate] of map.entries()){
      const rowTokens=String(name).split(/[\s·:()\-—]+/).filter(t=>t.length>1&&!/^[A-Z]?\d+$/.test(t));
      const overlap=tokens.filter(t=>rowTokens.includes(t)).length;
      if(overlap>bestScore){bestScore=overlap;row=candidate;}
    }
    if(bestScore<2)row=null;
  }
  if(!row)return null;
  const r200=row.rolling?.[200]||null;
  const edge200=r200&&r200.total>=180?r200.edge:null;
  return {...row,edge200,degraded:edge200!=null&&edge200<-5};
}

function _formulaBacktestEdgeForTitle(title,source,edgeMap){
  const clean=String(title||'').replace(/\s+/g,' ').trim();
  const code=_formulaTitleCode(clean,source);
  if(code&&edgeMap.has(code))return edgeMap.get(code)||0;
  if(edgeMap.has(clean))return edgeMap.get(clean)||0;
  const tokens=clean.split(/[\s·:()\-—]+/).filter(t=>t.length>1&&!/^\d+$/.test(t));
  let best=0,bestScore=0;
  for(const [name,edge] of edgeMap.entries()){
    const rowTokens=String(name).split(/[\s·:()\-—]+/).filter(t=>t.length>1&&!/^[A-Z]?\d+$/.test(t));
    const overlap=tokens.filter(t=>rowTokens.includes(t)).length;
    if(overlap>bestScore){bestScore=overlap;best=edge||0;}
  }
  return bestScore>=2?best:0;
}

function _collectFormulaConsensus(){
  const root=document.getElementById('formula-results-ALL');
  if(!root)return [];
  const edgeMap=_formulaBacktestEdgeByName();
  const byKey=new Map();
  const cards=[...root.querySelectorAll('.formula-card')];
  for(const card of cards){
    const title=(card.querySelector('.card-title')?.textContent||'').trim();
    const source=(card.querySelector('.card-title + div')?.textContent||'').trim();
    const group=card.getAttribute('data-group')||'?';
    const target=(card.querySelector('.formula-chip.target')?.textContent||'').trim();
    const raw=[...card.querySelectorAll('.formula-result-row span')]
      .map(el=>(el.textContent||'').trim())
      .filter(v=>/^\d{1,6}$/.test(v));
    const nums=[...new Set(raw)];
    if(!nums.length)continue;
    const widthPenalty=1/Math.sqrt(Math.max(nums.length,1));
    const edge=_formulaBacktestEdgeForTitle(title,source,edgeMap);
    for(const num of nums){
      const type=_formulaConsensusType(num,target);
      const key=`${type.key}:${num}`;
      if(!byKey.has(key)){
        byKey.set(key,{num,typeKey:type.key,typeLabel:type.label,formulaCount:0,groups:new Set(),sources:[],weighted:0,edgeBoost:0});
      }
      const rec=byKey.get(key);
      rec.formulaCount++;
      rec.groups.add(group);
      rec.weighted+=widthPenalty;
      if(edge>0)rec.edgeBoost+=Math.min(edge,20)/20;
      rec.sources.push({title,source,group,target,count:nums.length,edge});
    }
  }
  return [...byKey.values()].map(rec=>{
    const groupCount=rec.groups.size;
    const score=(rec.formulaCount*10)+(groupCount*9)+(rec.weighted*14)+(rec.edgeBoost*7);
    const badges=[];
    if(rec.formulaCount>=5)badges.push('HOT');
    if(groupCount>=3)badges.push('STRONG');
    if(rec.edgeBoost>0)badges.push('BACKTEST+');
    if(rec.formulaCount===1)badges.push('NEW');
    return {...rec,groupCount,score,badges};
  }).sort((a,b)=>b.score-a.score||b.formulaCount-a.formulaCount||a.num.localeCompare(b.num));
}

function _formulaConsensusChip(item){
  const sources=item.sources
    .sort((a,b)=>a.count-b.count||a.title.localeCompare(b.title))
    .slice(0,8);
  const more=item.sources.length-sources.length;
  const srcHtml=sources.map(s=>`<span class="consensus-source" data-group="${_formulaEsc(s.group)}" title="${_formulaEsc(s.source)}">${_formulaEsc(s.title)}${s.count>1?` <b>${s.count}ช.</b>`:''}</span>`).join('');
  const badgeHtml=item.badges.map(b=>`<span class="consensus-badge ${b.toLowerCase().replace('+','plus')}">${b}</span>`).join('');
  return `<details class="consensus-chip type-${_formulaEsc(item.typeKey)}">
    <summary>
      <span class="consensus-num">${_formulaEsc(item.num)}</span>
      <span class="consensus-mini">x${item.formulaCount}</span>
    </summary>
    <div class="consensus-detail">
      <div class="consensus-line"><span>${_formulaEsc(item.typeLabel)}</span><span>Score ${item.score.toFixed(1)}</span></div>
      <div class="consensus-stats">${item.formulaCount} สูตร · ${item.groupCount} หมวด · น้ำหนัก ${item.weighted.toFixed(2)}</div>
      <div class="consensus-badges">${badgeHtml||'<span class="consensus-badge soft">WATCH</span>'}</div>
      <div class="consensus-sources">${srcHtml}${more>0?`<span class="consensus-source more">+${more}</span>`:''}</div>
      <div class="consensus-note">สูตรที่ปล่อยเลขน้อยจะได้น้ำหนักมากกว่าสูตรชุดใหญ่ เพื่อลดเลขซ้ำหลอก</div>
    </div>
  </details>`;
}

function _renderFormulaConsensusHeatmap(items){
  const digitStats=Array.from({length:10},(_,d)=>({d,count:0,score:0}));
  for(const item of items){
    for(const ch of item.num){
      const d=parseInt(ch,10);
      if(Number.isFinite(d)){
        digitStats[d].count+=item.formulaCount;
        digitStats[d].score+=item.score;
      }
    }
  }
  const max=Math.max(...digitStats.map(x=>x.score),1);
  return `<div class="consensus-heatmap">
    ${digitStats.map(x=>{
      const alpha=.08+(x.score/max)*.34;
      return `<div class="consensus-heat" style="background:rgba(245,158,11,${alpha.toFixed(3)})"><b>${x.d}</b><span>${x.count}</span></div>`;
    }).join('')}
  </div>`;
}

function _formulaFinalCopy(type){
  const items=_collectFormulaConsensus().filter(x=>x.formulaCount>1);
  const pick=(key,n)=>items.filter(x=>x.typeKey===key).slice(0,n).map(x=>x.num);
  const nums=type==='top3'?pick('top3',10):type==='bottom2'?pick('bottom2',10):type==='digit'?pick('digit',5):[
    ...pick('top3',6),...pick('bottom2',6),...pick('digit',4)
  ];
  const text=[...new Set(nums)].join(' ');
  if(text&&typeof copyPredNumber==='function')copyPredNumber(text);
}

function _renderFormulaFinalPicks(){
  const el=document.getElementById('formula-final');
  if(!el)return;
  const items=_collectFormulaConsensus().filter(x=>x.formulaCount>1);
  if(!items.length){el.classList.remove('active');el.innerHTML='';return;}
  const pick=(key,n)=>items.filter(x=>x.typeKey===key).slice(0,n);
  const block=(label,arr)=>`<div class="formula-final-block"><div class="formula-final-label">${label}</div><div class="formula-final-row">${arr.length?arr.map(_formulaConsensusChip).join(''):'<span class="formula-insight-empty">ยังไม่มีเลขซ้ำเด่น</span>'}</div></div>`;
  const btRows=Array.isArray(LotteryServerData.formula.backtestRows)?LotteryServerData.formula.backtestRows:[];
  const bestFormula=btRows.filter(r=>Number.isFinite(r?.edge)).sort((a,b)=>b.edge-a.edge)[0];
  const btEmpty=btRows.length
    ? '<span class="formula-insight-empty">— · ไม่มีข้อมูลครบสำหรับจัดอันดับสูตร</span>'
    : '<span class="formula-insight-empty">รัน Backtest เพื่อจัดอันดับสูตร</span>';
  const btHtml=bestFormula
    ? `<div class="formula-final-block"><div class="formula-final-label">สูตร Backtest เด่น</div><div class="formula-final-row"><span class="formula-quality bt">${_formulaEsc(bestFormula.edge>=0?'+':'')}${bestFormula.edge.toFixed(1)}%</span><span class="formula-insight-empty">${_formulaEsc(bestFormula.name)}</span></div></div>`
    : `<div class="formula-final-block"><div class="formula-final-label">สูตร Backtest เด่น</div><div class="formula-final-row">${btEmpty}</div></div>`;
  el.innerHTML=`<div class="formula-final-card">
    <div class="formula-final-head">
      <div class="formula-final-title">เลขที่หลายสูตรเห็นตรงกัน</div>
      <div class="formula-final-actions">
        <button class="dash-link" onclick="_formulaFinalCopy('top3')">คัดลอก 3 ตัวบน</button>
        <button class="dash-link" onclick="_formulaFinalCopy('bottom2')">คัดลอก 2 ตัว</button>
        <button class="dash-link" onclick="_formulaFinalCopy('all')">คัดลอกชุดรวม</button>
      </div>
    </div>
    <div class="formula-final-grid">
      ${block('3 ตัวบนเด่นสุด',pick('top3',5))}
      ${block('2 ตัวเด่นสุด',pick('bottom2',5))}
      ${block('เลขวิ่งเด่นสุด',pick('digit',5))}
      ${btHtml}
    </div>
  </div>`;
  el.classList.add('active');
  bindFormulaConsensusDetails();
}

function setFormulaConsensusFilter(type){
  LotteryUiState.formula.consensusFilter=type||'all';
  _renderFormulaInsights();
}

function bindFormulaConsensusDetails(){
  document.querySelectorAll('#formula-insights .consensus-chip').forEach(detail=>{
    detail.addEventListener('toggle',()=>{
      if(!detail.open)return;
      document.querySelectorAll('#formula-insights .consensus-chip[open]').forEach(other=>{
        if(other!==detail)other.open=false;
      });
    });
  });
}

function _renderFormulaInsights(){
  const el=document.getElementById('formula-insights');
  if(!el)return;
  const allItems=_collectFormulaConsensus();
  const filtered=allItems.filter(x=>x.formulaCount>1&&(LotteryUiState.formula.consensusFilter==='all'||x.typeKey===LotteryUiState.formula.consensusFilter));
  const topPicks=[
    ['3 ตัวบนเด่น',allItems.filter(x=>x.typeKey==='top3'&&x.formulaCount>1).slice(0,5)],
    ['2 ตัวเด่น',allItems.filter(x=>x.typeKey==='bottom2'&&x.formulaCount>1).slice(0,5)],
    ['เลขวิ่งเด่น',allItems.filter(x=>x.typeKey==='digit'&&x.formulaCount>1).slice(0,5)],
  ];
  const filters=[
    ['all','ทั้งหมด'],['digit','เลขวิ่ง'],['bottom2','2 ตัว'],['top3','3 ตัวบน'],['front3','หน้า 3'],['back3','ท้าย 3'],['prize1','รางวัลที่ 1']
  ];
  const filterHtml=filters.map(([key,label])=>`<button class="consensus-filter ${LotteryUiState.formula.consensusFilter===key?'active':''}" onclick="setFormulaConsensusFilter('${key}')">${label}</button>`).join('');
  const topHtml=topPicks.map(([title,items])=>`<div class="consensus-pick-card">
    <div class="formula-insight-title">${title}</div>
    <div class="consensus-chip-row">${items.length?items.map(_formulaConsensusChip).join(''):'<span class="formula-insight-empty">ยังไม่มีเลขซ้ำเด่น</span>'}</div>
  </div>`).join('');
  const listHtml=filtered.length
    ? filtered.slice(0,24).map(_formulaConsensusChip).join('')
    : '<div class="formula-tab-empty" style="display:block;grid-column:1/-1">ยังไม่มีเลขซ้ำในกลุ่มนี้</div>';
  const showListOpen=LotteryUiState.formula.consensusFilter!=='all';
  el.innerHTML=`<div class="consensus-board">
    <div class="consensus-head">
      <div>
        <div class="consensus-title">เลขซ้ำจากหลายสูตร</div>
      </div>
      <div class="consensus-filters">${filterHtml}</div>
    </div>
    <div class="consensus-top-grid">${topHtml}</div>
    <details class="consensus-all-details" ${showListOpen?'open':''}>
      <summary>${showListOpen?'ผลลัพธ์ตามตัวกรอง':'ดูเลขซ้ำทั้งหมด'}</summary>
      <div class="consensus-list">${listHtml}</div>
    </details>
    <details class="consensus-heat-details">
      <summary>ดู Digit Heatmap</summary>
      ${_renderFormulaConsensusHeatmap(allItems)}
    </details>
  </div>`;
  el.classList.add('active');
  bindFormulaConsensusDetails();
}

function resetFormulaFilters(){
  const q=document.getElementById('formula-search');
  const t=document.getElementById('formula-target-filter');
  if(q)q.value='';
  if(t)t.value='';
  filterFormulaCards();
}

function filterFormulaCards(){
  const tools=document.getElementById('formula-tools');
  const countEl=document.getElementById('formula-filter-count');
  const active=document.querySelector('.formula-results-panel.active');
  if(!active||LotteryUiState.formula.activeTab==='BT'||!LotteryUiState.formula.hasRun){
    if(tools)tools.classList.remove('active');
    if(countEl)countEl.textContent='';
    return;
  }
  if(tools)tools.classList.add('active');
  const query=(_fv('formula-search')||'').toLowerCase();
  const target=(_fv('formula-target-filter')||'').toLowerCase();
  const cards=[...active.querySelectorAll('.formula-card')];
  let visible=0;
  cards.forEach(card=>{
    const text=(card.textContent||'').toLowerCase();
    const targetText=(card.querySelector('.formula-chip.target')?.textContent||'').toLowerCase();
    const ok=(!query||text.includes(query))&&(!target||targetText.includes(target));
    card.style.display=ok?'':'none';
    if(ok)visible++;
  });
  let empty=active.querySelector('.formula-filter-empty');
  if(!empty){
    empty=document.createElement('div');
    empty.className='formula-tab-empty formula-filter-empty';
    empty.style.cssText='display:none;grid-column:1/-1';
    empty.textContent='ไม่พบสูตรที่ตรงกับตัวกรอง';
    active.appendChild(empty);
  }
  empty.style.display=(cards.length&&visible===0)?'block':'none';
  if(countEl)countEl.textContent=cards.length?`แสดง ${visible}/${cards.length} สูตร`:'';
}

const _THAI_DAYS=['อาทิตย์','จันทร์','อังคาร','พุธ','พฤหัสบดี','ศุกร์','เสาร์'];
const _KAMLANG=[6,15,8,17,19,21,10]; // เลขกำลังวัน อา-ส
function _beliefData(day,mon,year2,dateStr){
  function uniq(a){return[...new Set(a)];}
  function d2(n){n=((Math.round(n)%100)+100)%100;return String(n).padStart(2,'0');}
  function digsOf(nums){return uniq(nums.join('').split(''));}
  let wd=0;
  if(dateStr){const[y,m,dd]=dateStr.split('-').map(Number);wd=new Date(y,m-1,dd).getDay();}
  const out=[];

  // E1 เลขวันที่หวยออก
  const e1nums=uniq([d2(day),d2(mon),d2(day+mon),d2(day*mon),d2(year2),String(day%10)+String(mon%10)]);
  out.push({name:'E1 เลขวันที่หวยออก',icon:'📅',
    lines:[`งวดวันที่ ${day}/${mon}/${year2}`,`วัน=${day} เดือน=${mon} ปีพ.ศ.=${year2}`,`เลขวัน·เดือน·ผลรวม·ผลคูณ`],
    nums:e1nums,digits:digsOf(e1nums)});

  // E2 เลขกำลังวัน (โหราศาสตร์ไทย)
  const k=_KAMLANG[wd];
  const e2nums=uniq([d2(k),d2(k).split('').reverse().join(''),d2(k+day),d2(k+mon)]);
  out.push({name:'E2 เลขกำลังวัน',icon:'🪐',
    lines:[`งวดออกวัน${_THAI_DAYS[wd]}`,`กำลังวัน${_THAI_DAYS[wd]} = ${k}`,`เลขกำลัง·กลับเลข·บวกวัน/เดือน`],
    nums:e2nums,digits:digsOf(e2nums)});

  // E3 เลขมงคล พ.ศ.
  const sumYMD=day+mon+year2;
  const e3nums=uniq([d2(year2),d2(2500+year2),d2(sumYMD),d2(year2+day),d2(year2+mon)]);
  out.push({name:'E3 เลขมงคล พ.ศ.',icon:'🔢',
    lines:[`ปี พ.ศ. 25${String(year2).padStart(2,'0')}`,`ผลรวม วัน+เดือน+ปี = ${sumYMD}`,`เลขท้ายปี·ผลรวมมงคล`],
    nums:e3nums,digits:digsOf(e3nums)});

  // E4 เลขเด็ดยอดนิยม (เลขเบิ้ล/เลขตอง/9 มงคล) — แปรตามวันที่
  const seed=(day*7+mon*3+year2)%10;
  const e4nums=uniq([String(seed)+String(seed),String((seed+1)%10)+String((seed+1)%10),'99',d2(seed*11),d2(seed+90)]);
  out.push({name:'E4 เลขเด็ดยอดนิยม',icon:'✨',
    lines:[`สายมูยอดฮิต งวดนี้`,`เลขเบิ้ลเด่น = ${seed}${seed}`,`เลขเบิ้ล·เลข 9 มงคล (แปรตามวันที่งวด)`],
    nums:e4nums,digits:digsOf(e4nums)});

  return out;
}
// เปิดค้นข่าวเลขเด็ดงวดที่เลือก (เปิด Google ในแท็บใหม่ — ดึงความเชื่อจริง ณ งวดนั้น)
function searchLuckyNews(extra){
  const dateStr=document.getElementById('f-target-date').value||'';
  let label='งวดล่าสุด';
  if(dateStr){const[y,m,d]=dateStr.split('-').map(Number);label=`${d}/${m}/${y+543}`;}
  const q=encodeURIComponent(`${extra} หวย งวด ${label}`);
  window.open(`https://www.google.com/search?q=${q}`,'_blank');
}
function _computeBeliefCards(day,mon,year2,dateStr){
  return _beliefData(day,mon,year2,dateStr).map(f=>{
    const numHtml=`<div style="display:flex;flex-wrap:wrap;gap:5px;margin-top:6px">${f.nums.map(n=>`<span style="font-family:'IBM Plex Mono',monospace;font-size:1rem;background:rgba(236,72,153,.12);border:1px solid #ec489966;color:var(--text);padding:4px 11px;border-radius:7px;font-weight:700">${n}</span>`).join('')}</div>`;
    const runHtml=`<div style="margin-top:8px;font-size:.82rem;color:var(--text2)">เลขวิ่ง: <b style="color:var(--text);font-family:'IBM Plex Mono',monospace">${f.digits.join(' ')}</b></div>`;
    return _mkFormulaCard(`${f.icon} ${f.name}`,'E. สายมู/ความเชื่อ',f.lines,[],numHtml+runHtml);
  });
}


// ─── สูตรเจ้าพ่อ Claude (หมวด D) — คำนวณเลขเต็มตรงๆ จากงวดก่อน ไม่ใช่พูลเลขเดี่ยว ───
// ใช้ร่วมกันทั้งการ์ดและ backtest เพื่อให้ตรงกันเป๊ะ
// DSUM (วัน+เดือน+ปี พ.ศ. 2 หลัก ของงวดถัดไป) ใช้ร่วมกับ Group J's bottom2 leg (ISSUE-13) —
// แยกเป็นฟังก์ชันเดียวเพื่อไม่ให้มีสองจุดคำนวณค่าเดียวกัน
function _dsumValue(nextDay,nextMonth,nextYear2){
  return nextDay+nextMonth+nextYear2;
}

function _claudeFormulas(ctx){
  const {p6,t3,b2,bk1,bk2,drawday,nextDay,nextMonth,nextYear2}=ctx;
  const P=parseInt(p6)||0,B2=parseInt(b2)||0,BK1=parseInt(bk1)||0,BK2=parseInt(bk2)||0,T3=parseInt(t3)||0;
  const pad2=n=>String(((Math.round(n)%100)+100)%100).padStart(2,'0');
  const pad3=n=>String(((Math.round(n)%1000)+1000)%1000).padStart(3,'0');
  const pad6=n=>String(((Math.round(n)%1000000)+1000000)%1000000).padStart(6,'0');
  const rev=s=>s.split('').reverse().join('');
  const uniq=a=>[...new Set(a)];
  const DSUM=_dsumValue(nextDay,nextMonth,nextYear2);
  const b2a=parseInt(b2[0]||'0'),b2b=parseInt(b2[1]||'0');

  // D1 ท้าย 2 ตัว — 10 สูตรย่อย, แหล่งที่มาหลากหลาย ไม่ซ้ำกัน
  const d1=uniq([
    pad2(B2),                               // ①ท้าย2งวดก่อนซ้ำ
    rev(pad2(B2)),                          // ②กลับเลขท้าย2
    pad2(99 - B2),                          // ③เลขสลับขั้ว (99-ท้าย2)
    pad2(P%100 + B2),                       // ④ท้าย2รางวัล + ท้าย2ล่าง
    pad2(BK1%100 + BK2%100),               // ⑤ท้าย2ของท้าย3ทั้งคู่
    pad2(P%100),                            // ⑥ท้าย2รางวัลที่1
    pad2(BK1%100),                          // ⑦ท้าย2ของท้าย3ชุด1
    pad2(DSUM + b2b),                       // ⑧วัน+เดือน+ปี+หน่วยล่าง
    pad2(nextDay*nextMonth + b2a),          // ⑨วัน×เดือน+สิบล่าง
    pad2(Math.floor(P/100)%100),            // ⑩หน้า2ของท้าย4รางวัล
  ]);

  // D2 หน้า 3 ตัว — 6 สูตรย่อย ให้ "เลข 3 หลักจริง"
  const d2=uniq([
    pad3(Math.floor(P/1000) + BK1),         // ①3หน้ารางวัล + ท้าย3ชุด1
    pad3(P%1000 + nextDay*nextMonth),       // ②3ท้ายรางวัล + วัน×เดือน
    pad3(BK1 + BK2 + T3),                   // ③ท้าย3ทั้งคู่ + 3ตัวบน
    rev(pad3(Math.floor(P/1000))),          // ④กลับ3หน้ารางวัล
    pad3(BK1 + nextDay*10 + nextMonth),    // ⑤ท้าย3ชุด1 + วันเดือน
    pad3(P%1000 + B2),                      // ⑥3ท้ายรางวัล + ท้าย2
  ]);

  // D3 ท้าย 3 ตัว — 6 สูตรย่อย ให้ "เลข 3 หลักจริง"
  const d3=uniq([
    pad3(BK1 + BK2),                        // ①ท้าย3สองชุดบวกกัน
    pad3(P%1000 + nextDay),                 // ②3ท้ายรางวัล + วัน
    rev(pad3(BK1)),                         // ③กลับท้าย3ชุด1
    pad3(BK2 + nextMonth*nextYear2),        // ④ท้าย3ชุด2 + เดือน×ปี
    pad3(BK1 + B2*10),                      // ⑤ท้าย3ชุด1 + ท้าย2×10
    pad3(Math.floor(P/1000) + BK2),        // ⑥3หน้ารางวัล + ท้าย3ชุด2
  ]);

  // D4 รางวัลที่ 1 — เลข 6 หลักเต็ม + ท้าย 2 ตัวสำหรับ backtest
  const d4full=uniq([
    pad6(P + BK1*BK2),                      // ①รางวัล + ท้าย3คูณ
    pad6(P + nextDay*nextMonth*nextYear2),  // ②รางวัล + วัน×เดือน×ปี
    rev(p6),                                // ③กลับเลขรางวัล
  ]);
  const d4two=uniq([
    pad2(P + B2),                           // ①รางวัล + ท้าย2
    pad2(Math.floor(P/100)%100 + T3),       // ②(พัน-ร้อย) + 3ตัวบน
    pad2(P%100 + nextYear2),                // ③ท้าย2รางวัล + ปี
  ]);

  return {d1,d2,d3,d4full,d4two};
}

function _codexDateParts(row, fallbackIso=''){
  if(row?.date){
    const [d,m,y]=String(row.date).split('/').map(Number);
    if(d&&m&&y) return {day:d, month:m, year:y};
  }
  if(fallbackIso){
    const [y,m,d]=fallbackIso.split('-').map(Number);
    if(d&&m&&y) return {day:d, month:m, year:y};
  }
  return {day:1, month:1, year:2568};
}

const CODEX_DEFAULT_COEFFS={sameDay:14,sameMonth:4,count:1.4,f80:4,f24:5,overdue:0.18,lastNumDecay:0.7};

// Preset coefficient sets for backtest comparison only (ISSUE-4) — the live
// "ทำนาย" tab / _codexCards always use CODEX_DEFAULT_COEFFS (baseline), never these.
const CODEX_COEFF_PRESETS=[
  {key:'baseline',label:'X1 Codex Sharp',coeffs:CODEX_DEFAULT_COEFFS},
  {key:'recency_heavy',label:'X10 Codex Recency-heavy',coeffs:{sameDay:10,sameMonth:3,count:1.0,f80:8,f24:10,overdue:0.10,lastNumDecay:0.7}},
  {key:'sameday_heavy',label:'X11 Codex Sameday-heavy',coeffs:{sameDay:24,sameMonth:8,count:1.0,f80:3,f24:3,overdue:0.12,lastNumDecay:0.7}},
  {key:'overdue_heavy',label:'X12 Codex Overdue-heavy',coeffs:{sameDay:10,sameMonth:3,count:1.0,f80:3,f24:3,overdue:0.5,lastNumDecay:0.7}},
  {key:'balanced',label:'X13 Codex Balanced',coeffs:{sameDay:6,sameMonth:6,count:2,f80:5,f24:5,overdue:0.3,lastNumDecay:0.85}},
];

// ─── I. จักรพรรดิ — digit-position frequency scorer (ISSUE-6) ─────────────────
// Builds the previous draw's combined prize 1-5 pool (near1 + prize2 + prize3 +
// prize4 + prize5 — same pool the pool6/pool_tail3 field types match against).
// Excludes prize1 itself since จักรพรรดิ only looks at the "secondary" prizes.
function _buildPrize1to5Pool(row){
  const pool=[];
  ['near1_1','near1_2','prize2_1','prize2_2','prize2_3','prize2_4','prize2_5',
   'prize3_1','prize3_2','prize3_3','prize3_4','prize3_5','prize3_6','prize3_7','prize3_8','prize3_9','prize3_10'
  ].forEach(k=>{
    const raw=String(row?.[k]||'').trim();
    if(!raw)return; // blank field → not real data, skip (don't let padStart manufacture "000000")
    const v=raw.padStart(6,'0');
    if(/^\d{6}$/.test(v))pool.push(v);
  });
  ['prize4','prize5'].forEach(k=>{
    for(const tok of String(row?.[k]||'').trim().split(/\s+/)){if(/^\d{6}$/.test(tok))pool.push(tok);}
  });
  return pool; // near1+prize2-5 pool; excludes prize1 itself
}

// Reusable digit-position frequency scorer — counts digit occurrences per
// position (0-5) across a pool of 6-digit numbers, ranks digits per position
// by frequency (ties broken by ascending digit value). Reused by จักรพรรดิ and
// any future formula targeting the same pool (e.g. ISSUE-7's จักรพรรดิทองคำ).
function _digitPosFreq(pool6){
  if(!Array.isArray(pool6)||pool6.length===0)return null;
  const counts=Array.from({length:6},()=>new Array(10).fill(0));
  for(const num of pool6){
    if(!/^\d{6}$/.test(num))continue;
    for(let pos=0;pos<6;pos++)counts[pos][Number(num[pos])]++;
  }
  return counts.map(posCounts=>
    posCounts.map((count,digit)=>({digit:String(digit),count}))
      .sort((a,b)=>b.count-a.count || Number(a.digit)-Number(b.digit))
  );
}

// สร้าง candidate สุดท้ายแบบ round-robin ต่อหลัก (candidate diversity fix รอบ 2 — เดิม
// (round 1) สร้าง cartesian pool ใหญ่แล้วคัดด้วย Hamming distance ซึ่งวัดผิดมิติ: ระยะห่าง
// รวมทั้งชุดขยับขึ้นจริงแต่ความหลากหลาย "ต่อหลัก" (ต่อคอลัมน์) ยังต่ำ แถมขยาย cap ต่อหลัก
// เพื่อแก้ (top-8) จะทำให้ cartesian ระเบิดเป็น 8⁶=262,144 ชุดต่อการคำนวณ 1 ครั้ง — แก้ใหม่
// โดยสร้างตรงจาก ranked list ต่อหลัก (ไม่ต้องมี cartesian pool เลย) การันตี K หลักไม่ซ้ำต่อ
// ตำแหน่งแบบเป๊ะด้วยการสร้าง ไม่ใช่ fallback/relax:
// - candidate i (0..topN-1), หลัก p ใช้ rankedPerPosition[p] อันดับที่ (r + lap*(p+1)) % K
//   โดย lap=floor(i/K), r=i%K
// - candidate 0 (lap=0,r=0) เป็นอันดับ 1 (เก่งสุด) ทุกตำแหน่งเสมอ — ตรงกับที่เคยรับประกันไว้
// - candidate 0..K-1 (lap 0) แต่ละหลักใช้อันดับเดียวกันทุกตำแหน่ง (0,1,2,...,K-1 ตามลำดับ) —
//   ครบ K หลักไม่ซ้ำต่อตำแหน่งอยู่แล้วจากแค่ K แถวแรกนี้
// - candidate ที่เกิน K (lap>=1) หมุนอันดับแบบเยื้องต่อตำแหน่ง (offset (p+1)*lap) ไม่ให้ทั้งแถว
//   ซ้ำกับแถวก่อนหน้าเป๊ะ (พิสูจน์ด้วยมือ+เทสกับกรณี worst-case ที่ทุกตำแหน่งมี ranking เดียวกัน)
function _imperialRoundRobin(rankedPerPosition, topN=10, K=8){
  const candidates=[];
  for(let i=0;i<topN;i++){
    const lap=Math.floor(i/K), r=i%K;
    let digits='';
    for(let p=0;p<rankedPerPosition.length;p++){
      const idx=(r+lap*(p+1))%K;
      digits+=rankedPerPosition[p][idx];
    }
    candidates.push(digits);
  }
  return candidates;
}


// จักรพรรดิทองคำ (ISSUE-7, ปรับ round 2) — เดิมผสม 80% freqScore + 20% ความใกล้เคียงเลขคณิต
// ของ "ทั้งชุด 6 หลัก" ซึ่งใช้ไม่ได้กับสถาปัตยกรรม round-robin ที่สร้างทีละหลักอิสระต่อกัน —
// ปรับเป็นผสม**ต่อหลัก**แทน: แต่ละหลัก จัดอันดับ 10 ตัวเลข (0-9) ใหม่ด้วย 0.8×(ความถี่ปรกติ
// ด้วยความถี่สูงสุดของหลักนั้น) + 0.2×(ความใกล้เคียงกับหลักที่ตรงกันของเลขเป้าหมาย (รางวัลที่1
// + วัน×เดือน×ปี ของงวดถัดไป) mod 1,000,000, normalize ด้วย 9) แล้วสร้าง candidate ผ่าน
// _imperialRoundRobin เหมือนจักรพรรดิ — ยังคงให้ผลต่างจากจักรพรรดิจริง (จัดอันดับต่อหลักต่างกัน)
// แค่เปลี่ยนหน่วยจาก "ทั้งชุด" เป็น "ต่อหลัก" ให้เข้ากับสถาปัตยกรรมใหม่
function _codexPool(rows, col, width, targetIso, topN, coeffs){
  const c=coeffs||CODEX_DEFAULT_COEFFS;
  const target=_codexDateParts(null,targetIso);
  const clean=(rows||[])
    .filter(r=>r && r[col] != null && String(r[col]).trim() !== '')
    .map(r=>({num:String(r[col]).padStart(width,'0').slice(-width), date:_codexDateParts(r)}))
    .reverse(); // oldest -> newest, so recency windows and lag are stable
  const total=clean.length;
  const all=Array.from({length:10**width},(_,i)=>String(i).padStart(width,'0'));
  const pos={};
  clean.forEach((r,i)=>{
    if(!pos[r.num]) pos[r.num]=[];
    pos[r.num].push(i);
  });
  const recent80=clean.slice(-80).map(r=>r.num);
  const recent24=clean.slice(-24).map(r=>r.num);
  const f80=_freqMap(recent80), f24=_freqMap(recent24);
  const lastNum=clean.length ? clean[clean.length-1].num : '';
  return all.map(num=>{
    const hits=pos[num]||[];
    const count=hits.length;
    const overdue=count ? total-hits[hits.length-1]-1 : total;
    let sameDay=0, sameMonth=0;
    for(const i of hits){
      if(clean[i].date.day===target.day) sameDay++;
      if(clean[i].date.month===target.month) sameMonth++;
    }
    let score =
      sameDay*c.sameDay +
      sameMonth*c.sameMonth +
      count*c.count +
      (f80[num]||0)*c.f80 +
      (f24[num]||0)*c.f24 +
      Math.min(overdue,160)*c.overdue;
    if(num===lastNum) score*=c.lastNumDecay;
    return {num,score};
  }).sort((a,b)=>b.score-a.score).slice(0,topN).map(x=>x.num);
}

function _codexUnion(parts, limit){
  const out=[];
  for(const arr of parts){
    for(const n of arr||[]){
      if(n && !out.includes(n)){
        out.push(n);
        if(out.length>=limit) return out;
      }
    }
  }
  return out;
}

function _codexHistoryForTarget(targetIso){
  if(!LotteryServerData.formula.history.length) return [];
  if(!targetIso) return LotteryServerData.formula.history.slice();
  const target=new Date(targetIso);
  return LotteryServerData.formula.history.filter(r=>{
    if(!r.date) return false;
    return _parseThai(r.date)<target;
  });
}

function _codexFormulas(rows, targetIso, coeffs){
  const hist=(rows||[]).filter(Boolean);
  const bottomSharp=_codexPool(hist,'bottom2',2,targetIso,10,coeffs);
  const front3=_codexUnion([
    _codexPool(hist,'front3_1',3,targetIso,3,coeffs),
    _codexPool(hist,'front3_2',3,targetIso,3,coeffs),
  ],6);
  const back3=_codexUnion([
    _codexPool(hist,'back3_1',3,targetIso,3,coeffs),
    _codexPool(hist,'back3_2',3,targetIso,3,coeffs),
  ],6);
  const prize1Last2=_codexPool(hist,'top2',2,targetIso,3,coeffs);
  return {bottomSharp,front3,back3,prize1Last2};
}

function _plDigits(row){
  const val=(col,w)=>String(row?.[col]||'').padStart(w,'0').slice(-w);
  const p=val('prize1',6),t=val('top3',3),b=val('bottom2',2),f1=val('front3_1',3),f2=val('front3_2',3),k1=val('back3_1',3),k2=val('back3_2',3);
  const n=x=>Number.isFinite(parseInt(x,10))?parseInt(x,10):0;
  const r={
    'prize1[0]':n(p[0]),'prize1[1]':n(p[1]),'prize1[2]':n(p[2]),'prize1[3]':n(p[3]),'prize1[4]':n(p[4]),'prize1[5]':n(p[5]),
    'top3[0]':n(t[0]),'top3[1]':n(t[1]),'top3[2]':n(t[2]),
    'bottom2[0]':n(b[0]),'bottom2[1]':n(b[1]),
    'front3_1[0]':n(f1[0]),'front3_1[1]':n(f1[1]),'front3_1[2]':n(f1[2]),
    'front3_2[0]':n(f2[0]),'front3_2[1]':n(f2[1]),'front3_2[2]':n(f2[2]),
    'back3_1[0]':n(k1[0]),'back3_1[1]':n(k1[1]),'back3_1[2]':n(k1[2]),
    'back3_2[0]':n(k2[0]),'back3_2[1]':n(k2[1]),'back3_2[2]':n(k2[2]),
  };
  r.front_units=(r['front3_1[2]']+r['front3_2[2]'])%10;
  r.back_units=(r['back3_1[2]']+r['back3_2[2]'])%10;
  r.all_units=(r['front3_1[2]']+r['front3_2[2]']+r['back3_1[2]']+r['back3_2[2]'])%10;
  r.p_front3=(r['prize1[0]']+r['prize1[1]']+r['prize1[2]'])%10;
  return r;
}

function _plDateShift(row, targetIso, add=0){
  let d=1,m=1;
  if(targetIso){const parts=targetIso.split('-').map(Number);m=parts[1]||1;d=parts[2]||1;}
  else if(row?.date){const dt=_parseThai(row.date);d=dt.getDate();m=dt.getMonth()+1;}
  return (d+m+add)%10;
}

function _patternLinkFormulas(prev, targetIso){
  const d=_plDigits(prev);
  const v=(key,add=0)=>((d[key]||0)+add)%10;
  const pairRules=[
    ['prize1[1]',1,'prize1[2]',3],
    ['back3_2[2]',4,'front_units',3],
    ['front3_1[0]',8,'prize1[0]',3],
    ['prize1[1]',1,'back3_1[1]',4],
    ['top3[0]',8,'back3_1[0]',7],
    ['prize1[3]',8,'back3_1[0]',7],
    ['bottom2[0]',4,'front3_1[2]',2],
    ['front3_2[2]',0,'prize1[0]',8],
    ['back3_1[0]',9,'front3_2[1]',6],
    ['prize1[1]',1,'front3_1[0]',2],
    ['bottom2[0]',4,'top3[2]',0],
    ['back3_2[0]',3,'prize1[5]',0],
    ['back_units',8,'top3[1]',2],
    ['bottom2',8,'front3_1[0]',2],
    ['front_units',7,'front3_1[2]',2],
  ];
  const bottom2=[...new Set(pairRules.map(([a,aa,b,bb])=>`${v(a,aa)}${v(b,bb)}`))];
  const tripleRules=[
    ['prize1[0]',9,'day_month',5,'front3_2[2]',2],
    ['prize1[0]',9,'top3[0]',0,'front3_2[2]',2],
    ['prize1[0]',9,'prize1[3]',0,'front3_2[2]',2],
    ['back3_2[1]',3,'back3_2[2]',9,'day_month',9],
    ['top3[0]',0,'front3_1[1]',0,'day_month',9],
    ['prize1[3]',0,'front3_1[1]',0,'day_month',9],
    ['all_units',4,'p_front3',0,'prize1[1]',0],
    ['back3_1[0]',8,'all_units',9,'top3[1]',0],
    ['front3_2[2]',7,'day_month',5,'prize1[4]',0],
    ['prize1[4]',5,'p_front3',0,'front3_2[2]',5],
  ];
  const get=(key,add=0)=>key==='day_month'?_plDateShift(prev,targetIso,add):v(key,add);
  const any3=[...new Set(tripleRules.map(([a,aa,b,bb,c,cc])=>`${get(a,aa)}${get(b,bb)}${get(c,cc)}`))];
  return {bottom2Tight:bottom2.slice(0,5),bottom2Wide:bottom2.slice(0,10),any3:any3.slice(0,10)};
}

function _patternLinkCards(prev, targetIso){
  const P=_patternLinkFormulas(prev,targetIso);
  const numRow=(nums,color='#38bdf8')=>`<div style="display:flex;flex-wrap:wrap;gap:5px;margin-top:6px">${nums.map(n=>`<span style="font-family:'IBM Plex Mono',monospace;font-size:.92rem;background:${color}1a;border:1px solid ${color}66;color:${color};padding:3px 9px;border-radius:6px;font-weight:700">${n}</span>`).join('')}</div>`;
  return [
    _mkFormulaCard('X5 Pattern Link — 2 ตัวคัดเข้ม','F. Pattern Link',
      ['เชื่อมตำแหน่งงวดก่อนกับ 2 ตัวล่างงวดถัดไปจาก pattern ที่ผ่าน train/test',
       'ใช้กฎเดี่ยวที่เคยให้ edge ดีกว่าสุ่ม เช่น prize1[1]+1 → หลักสิบ และ prize1[2]+3 → หลักหน่วย',
       `คัดเฉพาะ ${P.bottom2Tight.length} ชุดแรกเพื่อใช้เป็นสูตรเน้นแม่น`],
      P.bottom2Tight,'เหมาะสำหรับใช้เป็นตัวตัดร่วมกับ Predict และสูตรอื่น'),
    _mkFormulaCard('X6 Pattern Link — 2 ตัวครอบคลุม','F. Pattern Link',
      ['รวม top pattern หลายตัวเพื่อเพิ่ม coverage',
       'แนวคิดจากผลทดลอง: top 10 pattern ให้ hit สูงกว่าสุ่มเมื่อยอมรับจำนวนเลขมากขึ้น',
       `คัด ${P.bottom2Wide.length} ชุดเพื่อให้ Decision Center เลือกเฉพาะที่ซ้ำกับแหล่งอื่น`],
      P.bottom2Wide,'ใช้ในโหมดสมดุล/ลุ้นสูง'),
    _mkFormulaCard('X7 Pattern Link — 3 หลักเชื่อมโยง','F. Pattern Link',
      ['คำนวณ 3 หลักจาก pattern ข้ามตำแหน่ง เช่น prize1[0]+9, day+month+5, front3_2[2]+2',
       '3 หลักมีความแกว่งสูงกว่า 2 ตัว จึงควรใช้เป็นแรงหนุน ไม่ใช้เดี่ยว',
       `คัด ${P.any3.length} ชุดสำหรับเทียบกับ 3 ตัวบน/หน้า/ท้าย`],
      P.any3,'สูตรนี้ควรผ่าน consensus ก่อนนำไปใช้')
  ];
}

function _codexCards(rows, targetIso){
  const C=_codexFormulas(rows,targetIso);
  const numRow=nums=>`<div style="display:flex;flex-wrap:wrap;gap:5px;margin-top:6px">${nums.map(n=>`<span style="font-family:'IBM Plex Mono',monospace;font-size:.92rem;background:rgba(132,204,22,.10);border:1px solid #84cc1666;color:var(--text);padding:3px 9px;border-radius:6px;font-weight:700">${n}</span>`).join('')}</div>`;
  return [
    _mkFormulaCard(
      'X1 Codex Sharp — ท้าย 2 ตัว','F. เจ้าพ่อ Codex',
      ['ให้คะแนนเลข 00-99 จากวันเดียวกัน, เดือนเดียวกัน, ความถี่รวม, 80/24 งวดล่าสุด และเลขค้าง',
       'ตัดคะแนนเลขที่เพิ่งออกงวดก่อนเล็กน้อย เพื่อลด lag-repeat',
       `Fair match กับ Claude D1: ทาย ${C.bottomSharp.length} เลขเท่ากัน`],
      [],numRow(C.bottomSharp)
    ),
    _mkFormulaCard(
      'X2 Codex Front — หน้า 3 ตัว','F. เจ้าพ่อ Codex',
      ['คำนวณแยกหน้า 3 ชุด 1 และชุด 2 แล้วรวมเลขคะแนนสูงสุดแบบไม่ซ้ำ',
       'ใช้สัญญาณ rolling history ชุดเดียวกับ X1',
       `Fair match กับ Claude D2: ทาย ${C.front3.length} เลขเท่ากัน`],
      [],numRow(C.front3)
    ),
    _mkFormulaCard(
      'X3 Codex Back — ท้าย 3 ตัว','F. เจ้าพ่อ Codex',
      ['คำนวณแยกท้าย 3 ชุด 1 และชุด 2 แล้วรวมเลขคะแนนสูงสุดแบบไม่ซ้ำ',
       'สูตรนี้ยังเป็นสนามยาก แต่ช่วยให้เทียบกับ Claude แบบเลขเต็มได้ตรงประเภท',
       `Fair match กับ Claude D3: ทาย ${C.back3.length} เลขเท่ากัน`],
      [],numRow(C.back3)
    ),
    _mkFormulaCard(
      'X4 Codex Prize Tail — ท้าย 2 รางวัลที่ 1','F. เจ้าพ่อ Codex',
      ['ใช้ประวัติ 2 ตัวบน/top2 เพื่อทายท้าย 2 ของรางวัลที่ 1',
       'เป็นวิธีที่ตรงกว่าเอาเลข 6 หลักมาบวกกันแบบล้วน ๆ',
       `Fair match กับ Claude D4: ทาย ${C.prize1Last2.length} เลขเท่ากัน`],
      [],numRow(C.prize1Last2)
    ),
  ];
}


// ─── LLM GOD. 5 ชุด ครอบคลุม pool 1-5 · 4 ขั้นตอนต่องวด ───────────────────────
// The field is pool6: a ticket wins something when it matches ANY of the 168 numbers across prizes 1-5.
// The honest ceiling is brutal and belongs on the card, not only in the docs: five tickets expect a fraction
// of one hit across the draws that carry a complete pool — the server measures the exact figure and the card
// prints it, because the previously shipped 0.388/462 came from a hand-typed constant no code reproduced.
const LLMGOD_POOL_SIZE=168;
// Fallbacks only. The card reads corpus_draws / pool_mean_size / expected_hits from the response, because the
// server measures them from the draws it actually loaded. These literals cover a response that predates those
// fields and use the whole-cache basis (452 complete-pool draws) that /api/llm-god/state reports. The shipped
// 0.388/462 was a hand-typed number no line of code could regenerate; never reintroduce one.
const LLMGOD_EXPECTED_HITS=0.3796;
const LLMGOD_USABLE_DRAWS=452;
function _llmGodChance(numbers,poolSize){
  const set=(numbers||[]).map(String).filter(n=>/^[0-9]{6}$/.test(n));
  if(!set.length)return null;
  // Every ticket has the same per-draw chance against the pool, so the set's only real parameter is how
  // many distinct tickets survive the parser. Computed from the set that is on screen, never a constant.
  const size=Number(poolSize)>0?Number(poolSize):LLMGOD_POOL_SIZE;
  const p=1-Math.pow(1-size/1e6,new Set(set).size);
  return {pPerDraw:p,pct:p*100,perHit:1/p,k:new Set(set).size,poolSize:size};
}
function _llmGodV9Card(v,day){
  if(!v?.ok||v.protocol!=='llm-god-v9'||v.target_date!==day||!Array.isArray(v.numbers)||
     v.numbers.length!==5||new Set(v.numbers).size!==5||!v.numbers.every(x=>typeof x==='string'&&/^[0-9]{6}$/.test(x)))return '';
  const fmt=x=>{
    if(typeof x!=='number'||!Number.isFinite(x))return '—';
    if(x===0)return '0';
    if(Number.isSafeInteger(x))return String(x);
    const r=Number(x.toPrecision(5));
    return Number.isFinite(r)?String(r):'—';
  };
  const keyOk=k=>typeof k==='string'&&/^[A-Za-z0-9_]+$/.test(k);
  const obj=o=>(o&&typeof o==='object'&&!Array.isArray(o))?o:null;
  const has=(o,k)=>!!obj(o)&&Object.prototype.hasOwnProperty.call(o,k);
  const pairs=(o,keys)=>keys.filter(k=>keyOk(k)&&has(o,k)).map(k=>`${k}:${fmt(o[k])}`).join(', ')||'—';
  const comp=obj(v.comparison)||{};
  const lines=[];
  lines.push(`<div>รอบทดลอง ${fmt(v.trial_count)} · หลักฐาน ${v.evidence===true?'มี':v.evidence===false?'ไม่มี':'—'} · เป็นการสำรวจเท่านั้น</div>`);
  const common=typeof comp.common==='number'&&Number.isFinite(comp.common)?comp.common:null;
  const wins=(common!==null&&common>0&&obj(comp.wins))?pairs(comp.wins,['v2','v3','v4','v5','v6','v7','v8','v9','control']):'—';
  lines.push(`<div>ถูก ${fmt(comp.hits)} จาก ${fmt(comp.draws)} งวด · งวดร่วม ${fmt(comp.common)} · ชนะเฉพาะงวดร่วม ${wins}</div>`);
  const ci=Array.isArray(comp.ci)&&comp.ci.length===2?comp.ci:[null,null];
  lines.push(`<div>MRR ${fmt(comp.mrr)} · log_loss ${fmt(comp.log_loss)} · Brier ${fmt(comp.brier)} · ECE ${fmt(comp.ece)} · CI [${fmt(ci[0])}, ${fmt(ci[1])}] · p ${fmt(comp.p_value)}</div>`);
  lines.push(`<div>จำนวนเลขซ้ำในงวดเดียวกัน · ไม่ใช่คะแนนอิสระ ${pairs(v.agreement,['v2','v3','v4','v5','v6','v7','v8'])}</div>`);
  const r=obj(v.result);
  if(r){
    const actual=(typeof r.actual==='string'&&/^[0-9]{6}$/.test(r.actual))?r.actual:'—';
    const ranks=obj(r.ranks)?Object.keys(r.ranks).filter(keyOk).sort().map(k=>`${k}:${fmt(r.ranks[k])}`).join(', ')||'—':'—';
    lines.push(`<div>ผลจริง ${actual} · ${r.hit===true?'ถูก':r.hit===false?'ไม่ถูก':'—'} · อันดับ ${fmt(r.rank)} · อันดับรายรุ่น {${ranks}}</div>`);
  }else lines.push(`<div>ผลจริง —</div>`);
  const sim=obj(v.simulation);
  if(sim){
    const gs=obj(sim.groups)||{};
    const parts=['uniform','weak','serial','shift','adversarial','decay'].filter(k=>has(gs,k)).map(k=>{
      const g=obj(gs[k])||{};
      return `${k}{n ${fmt(g.n)} · flags ${fmt(g.flags)} · mean_gain ${fmt(g.mean_gain)} · shuffled_flags ${fmt(g.shuffled_flags)} · mean_shuffled_gain ${fmt(g.mean_shuffled_gain)}}`;
    }).join(' ');
    lines.push(`<div>ผลจำลอง ${fmt(sim.worlds)} สถานการณ์ · ค่าเฉลี่ย gain เทียบการสุ่มเท่าเทียม · ${parts||'—'}</div>`);
  }
  const summary=`ข้อมูลฝึก ${fmt(v.training)} งวด · งวดร่วม ${fmt(comp.common)} งวด · ${fmt(v.trial_count)} รอบทดลอง · เป็นการสำรวจเท่านั้น · โอกาสเมื่อสุ่มเท่าเทียม 0.0005% · shadow ไม่มีการเพิ่มเข้าแผนซื้อ`;
  return _mkFormulaCard('LLM GOD V9 · รางวัลที่ 1','LLM GOD V9',lines,v.numbers,summary,'ทดลอง');
}
function _llmGodV8Card(v,day){
  if(!v?.ok||v.protocol!=='llm-god-v8'||v.target_date!==day||!Array.isArray(v.numbers)||
     v.numbers.length!==5||new Set(v.numbers).size!==5||!v.numbers.every(x=>typeof x==='string'&&/^[0-9]{6}$/.test(x)))return '';
  const dash='—';
  const keyRe=/^[A-Za-z0-9_]+$/;
  const obj=x=>(x&&typeof x==='object'&&!Array.isArray(x))?x:{};
  const display=x=>{
    if(typeof x==='number'&&Number.isFinite(x)){
      if(Number.isInteger(x))return String(x);
      const r=Number(x.toPrecision(5));
      return r===0?dash:String(r);
    }
    if(typeof x==='string'&&/^[0-9]{6}$/.test(x))return x;
    return dash;
  };
  const metric=display;
  const row=(label,value)=>`<div class='formula-line'><span>${label}</span>: <span>${value}</span></div>`;
  const cmp=obj(v.comparison);
  const wins=obj(cmp.wins);
  const res=(v.result&&typeof v.result==='object'&&!Array.isArray(v.result))?v.result:null;
  const agree=obj(v.agreement);
  const diag=obj(v.diagnostics);
  const sim=(v.simulation&&typeof v.simulation==='object'&&!Array.isArray(v.simulation))?v.simulation:null;
  const common=display(cmp.common);
  const hits=display(cmp.hits);
  const draws=display(cmp.draws);
  const ci=Array.isArray(cmp.ci)&&cmp.ci.length>=2?`[${display(cmp.ci[0])}, ${display(cmp.ci[1])}]`:dash;
  const winKeys=['v2','v3','v4','v5','v6','v7','v8','control'];
  const winsText=winKeys.map(k=>`${k.toUpperCase()} ${display(wins[k])}`).join(' · ');
  const agreeKeys=['v2','v3','v4','v5','v6','v7'];
  const agreeText=agreeKeys.filter(k=>Object.prototype.hasOwnProperty.call(agree,k)).map(k=>`${k.toUpperCase()} ${display(agree[k])}`).join(' · ')||dash;
  const rankText=res?display(res.rank):dash;
  const ranks=res?obj(res.ranks):{};
  const ranksText=Object.entries(ranks).filter(([k])=>keyRe.test(k)).map(([k,r])=>`${k} ${typeof r==='number'&&Number.isFinite(r)?display(r):dash}`).join(' · ')||dash;
  const diagnosticsText=Object.entries(diag).filter(([k,x])=>keyRe.test(k)&&typeof x==='number'&&Number.isFinite(x)).map(([k,x])=>`${k}=${display(x)}`).join(' · ')||dash;
  const simGroups=sim?obj(sim.groups):{};
  const simText=sim?Object.entries(simGroups).filter(([k])=>keyRe.test(k)).map(([k,g0])=>{
    const g=obj(g0);
    return `${k} n=${display(g.n)} flags=${display(g.flags)} shuffled_flags=${display(g.shuffled_flags)} mean_gain=${display(g.mean_gain)} mean_shuffled_gain=${display(g.mean_shuffled_gain)} log vs random`;
  }).join(' · ')||dash:dash;
  const actualText=res?display(res.actual):dash;
  const hitText=res?(res.hit===true?'ตรง':res.hit===false?'ไม่ตรง':dash):dash;
  const evidence=v.evidence===true?'พบสัญญาณเบื้องต้น':'ยังไม่พบสัญญาณ';
  const lines=[
    `<div class='formula-line'><span>V8 ถูก ${hits} จาก ${draws} งวด</span></div>`,
    row('จำนวนงวดร่วม', common),
    row('ผลรางวัล', `actual ${actualText} · hit ${hitText}`),
    row('อันดับ (rank)', rankText),
    row('อันดับรายโมเดล', ranksText),
    row('เลขซ้ำกับรุ่นอื่น (ไม่ใช่คะแนนเสียงอิสระ)', agreeText),
    row('จำนวนครั้งที่ถูกในงวดร่วม', winsText),
    row('MRR', metric(cmp.mrr)),
    row('Log loss', metric(cmp.log_loss)),
    row('Brier', metric(cmp.brier)),
    row('ECE', metric(cmp.ece)),
    row('p-value', metric(cmp.p_value)),
    row('CI', ci),
    row('หลักฐานเชิงสำรวจ', evidence),
    row('การตรวจสัญญาณ', diagnosticsText),
    row('จำนวนงวดโดยประมาณสำหรับกำลังทดสอบ 80% (เพิ่ม 0.1 / 0.5 / 1 จุดเปอร์เซ็นต์)', `${display(diag.power_n?.['0.001'])} · ${display(diag.power_n?.['0.005'])} · ${display(diag.power_n?.['0.01'])}`),
    row('ข้อมูลจำลอง', `${display(sim?.worlds)} worlds · ${simText}`),
    `<div class='formula-note'>เป็นการสำรวจเท่านั้น · 0.0005% · ยังไม่มีหลักฐานว่าเหนือการสุ่ม</div>`
  ];
  const summary=`ข้อมูลฝึก ${display(v.training)} งวด · งวดร่วม ${common} งวด · ${display(v.trial_count)} รอบทดลอง · เป็นการสำรวจเท่านั้น 0.0005%`;
  return _mkFormulaCard('LLM GOD V8 · รางวัลที่ 1','LLM GOD V8',lines,v.numbers,summary,'ทดลอง');
}
function _llmGodV7Card(v,day){
  if(!v?.ok||v.protocol!=='llm-god-v7'||v.target_date!==day||!Array.isArray(v.numbers)||
     v.numbers.length!==5||new Set(v.numbers).size!==5||!v.numbers.every(x=>typeof x==='string'&&/^[0-9]{6}$/.test(x)))return '';
  const esc=x=>String(x??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
  const num=x=>{
    if(x===null||x===undefined||x==='')return '—';
    const y=Number(x);
    if(!Number.isFinite(y))return '—';
    if(Number.isInteger(y))return String(y);
    return String(Number(y.toPrecision(5)));
  };
  const cmp=v.comparison&&typeof v.comparison==='object'?v.comparison:{};
  const wins=cmp.wins&&typeof cmp.wins==='object'?cmp.wins:{};
  const common=num(cmp.common);
  const trials=Array.isArray(v.trials)?v.trials.length:null;
  const ci=Array.isArray(cmp.ci)&&cmp.ci.length===2?cmp.ci:null;
  const lines=[];
  lines.push(`ข้อมูลฝึก ${num(v.training)} งวด · จำนวนการทดลอง ${num(trials)} ครั้ง`);
  lines.push(`V7 ถูก ${num(cmp.hits)} จาก ${num(cmp.draws)} งวด`);
  lines.push(`จำนวนครั้งที่ถูกบนงวดร่วม ${common} งวด (นับเฉพาะงวดร่วม): V2=${num(wins.v2)} · V3=${num(wins.v3)} · V4=${num(wins.v4)} · V5=${num(wins.v5)} · V6=${num(wins.v6)} · V7=${num(wins.v7)} · กลุ่มควบคุม=${num(wins.control)}`);
  lines.push(`MRR=${num(cmp.mrr)} · log loss=${num(cmp.log_loss)} · Brier=${num(cmp.brier)} · ECE=${num(cmp.ece)} · p-value=${num(cmp.p_value)} · ช่วงเชื่อมั่น 95%=${ci?`[${num(ci[0])}, ${num(ci[1])}]`:'—'}`);
  lines.push(`หลักฐาน: ${v.evidence?'มีข้อมูลเบื้องต้น':'ไม่มี'} · เป็นการสำรวจเท่านั้น · ยังไม่มีข้อสรุปว่าเหนือการสุ่ม`);
  lines.push('เกณฑ์สุ่มล้วน 5 เลข: 0.0005% ต่องวด');
  const res=v.result&&typeof v.result==='object'?v.result:null;
  if(res){
    lines.push(`ผลที่ตรวจ: เลขจริง ${esc(res.actual)} · ถูกหรือไม่ ${res.hit?'ใช่':'ไม่'} · อันดับ ${num(res.rank)}`);
    lines.push(`log loss=${num(res.log_loss)} · Brier=${num(res.brier)}`);
    const rk=res.ranks&&typeof res.ranks==='object'&&!Array.isArray(res.ranks)?res.ranks:{};
    const ranks=Object.entries(rk).filter(([k])=>/^[A-Za-z0-9_]+$/.test(k)).map(([k,x])=>`${k}=${num(x)}`);
    if(ranks.length)lines.push('อันดับรุ่น (จาก 1,000,000): '+ranks.join(' · '));
  }
  const sim=v.simulation&&typeof v.simulation==='object'?v.simulation:null;
  lines.push('หมายเหตุ: การจำลองเป็นข้อมูลสังเคราะห์ ไม่ใช่ข้อมูลจริง');
  if(sim){
    lines.push(`การจำลอง ${num(sim.worlds)} โลก · ข้อมูลสังเคราะห์ ไม่ใช่ข้อมูลจริง`);
    const gs=sim.groups&&typeof sim.groups==='object'?sim.groups:{};
    Object.entries(gs).forEach(([k,g])=>{
      if(!g||typeof g!=='object')return;
      lines.push(`กลุ่ม ${esc(k)}: จำนวนรอบ ${num(g.n)} · ธง ${num(g.flags)} · ธงหลังสลับ ${num(g.shuffled_flags)} · ค่าเฉลี่ย natural log likelihood ที่ดีกว่าการสุ่มสม่ำเสมอ ${num(g.mean_gain)}`);
    });
  }
  const summary=`ข้อมูลฝึก ${num(v.training)} งวด · งวดร่วม ${common} งวด · เป็นการสำรวจเท่านั้น`;
  return _mkFormulaCard('LLM GOD V7 · รางวัลที่ 1','LLM GOD V7',lines,v.numbers,summary,'ทดลอง');
}
function _llmGodV6Card(v,day){
  if(!v?.ok||v.protocol!=='llm-god-v6'||v.target_date!==day||!Array.isArray(v.numbers)||
     v.numbers.length!==5||new Set(v.numbers).size!==5||!v.numbers.every(x=>typeof x==='string'&&/^[0-9]{6}$/.test(x)))return '';
  const esc=x=>String(x).replace(/[&<>']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;'}[ch])).split(String.fromCharCode(34)).join('&quot;');
  const lines=[];
  const safeInt=x=>{const n=Number(x);return Number.isFinite(n)?Math.max(0,Math.trunc(n)):null;};
  const fmt=x=>{const n=safeInt(x);return n===null?'—':String(n).replace(/\B(?=(\d{3})+(?!\d))/g,',');};
  const asciiKey=k=>typeof k==='string'&&/^[A-Za-z0-9_]+$/.test(k);
  const firstInt=(...vals)=>{for(const x of vals){const n=safeInt(x);if(n!==null)return n;}return null;};
  const training=safeInt(v.training)||0;
  const trials=Array.isArray(v.trials)?v.trials:[];
  const comparison=v.comparison&&typeof v.comparison==='object'?v.comparison:{};
  const wins=comparison.wins&&typeof comparison.wins==='object'?comparison.wins:{};
  const common=firstInt(comparison.common)??0;
  const standaloneHits=comparison.hits;
  const standaloneDraws=comparison.draws;
  lines.push(`ข้อมูลฝึก ${fmt(training)} งวด · ทดลอง ${fmt(trials.length)} ครั้ง`);
  if(training===0)lines.push('สถานะข้อมูลฝึก: เริ่มจากการสุ่ม');
  lines.push(`V6 เดี่ยว: ตรง ${fmt(standaloneHits)}/${fmt(standaloneDraws)} งวด`);
  lines.push(`งวดที่เทียบคู่ร่วม (common): ${fmt(common)} งวด`);
  const pairs=Object.entries(wins).filter(([key])=>asciiKey(key));
  if(pairs.length)lines.push(`จำนวนครั้งที่ตรงในงวดร่วม (hit counts, ไม่ใช่นับชนะ): ${pairs.map(([key,value])=>`${key} ${fmt(value)}/${fmt(common)}`).join(' · ')}`);
  else lines.push(`จำนวนครั้งที่ตรงในงวดร่วม (hit counts, ไม่ใช่นับชนะ): —/${fmt(common)}`);
  if(v.result&&typeof v.result==='object'){
    const result=v.result;
    const actual=typeof result.actual==='string'&&/^[0-9]{6}$/.test(result.actual)?result.actual:'—';
    lines.push(`ผลงวดที่เลือก: ${actual} · ${result.hit?'ตรง':'ไม่ตรง'} · อันดับ ${fmt(result.rank)}/${fmt(1000000)}`);
    const rankPairs=result.ranks&&typeof result.ranks==='object'?Object.entries(result.ranks).filter(([key])=>asciiKey(key)):[];
    if(rankPairs.length)lines.push(`อันดับแต่ละโมเดล (จาก 1,000,000): ${rankPairs.map(([key,value])=>`${key} ${fmt(value)}/${fmt(1000000)}`).join(' · ')}`);
    else lines.push('อันดับแต่ละโมเดล (จาก 1,000,000): —');
  }else{
    lines.push('ผลงวดที่เลือก: ยังไม่ตัดสิน');
  }
  if(v.evidence!==undefined&&v.evidence!==null){
    let evidenceText='';
    if(typeof v.evidence==='string')evidenceText=v.evidence;
    else if(typeof v.evidence==='number'||typeof v.evidence==='boolean')evidenceText=String(v.evidence);
    else if(typeof v.evidence==='object'){
      const parts=[];
      for(const [key,value] of Object.entries(v.evidence)){
        if(!asciiKey(key)||value===undefined)continue;
        let shown='';
        if(typeof value==='number'||typeof value==='boolean'||typeof value==='string')shown=String(value);
        else if(value!==null){try{shown=JSON.stringify(value);}catch{shown='—';}}
        if(shown!=='')parts.push(`${key}: ${shown}`);
      }
      evidenceText=parts.join(' · ');
    }
    if(evidenceText!=='')lines.push(`หลักฐานสำรวจ (exploratory validation signal เท่านั้น): ${esc(evidenceText)} · เป็นเพียงสัญญาณประกอบ ไม่ใช่ข้อสรุปหรือคำยืนยัน`);
  }
  if(v.simulation&&typeof v.simulation==='object'){
    const groups=v.simulation.groups&&typeof v.simulation.groups==='object'?v.simulation.groups:{};
    lines.push('แบบทดสอบสมมติฐานอย่างง่าย (simple hypothesis benchmark) · ไม่ใช่ V6 · ไม่ใช่ผลทำนายจริง');
    const groupEntries=Object.entries(groups).filter(([key,group])=>asciiKey(key)&&group&&typeof group==='object');
    if(groupEntries.length){
      for(const [key,group] of groupEntries){
        const n=fmt(group.n);
        const falseAlarm=key==='uniform'?' · สัญญาณหลอก':'';
        lines.push(`${key}: flags ${fmt(group.flags)}/${n} · shuffled_flags ${fmt(group.shuffled_flags)}/${n}${falseAlarm}`);
      }
    }else{
      lines.push('ไม่พบกลุ่มแบบทดสอบสมมติฐาน');
    }
  }
  const summary=`ข้อมูลฝึก ${fmt(training)} งวด · งวดร่วม ${fmt(common)} งวด · ยังไม่มีข้อสรุป`;
  return _mkFormulaCard('LLM GOD V6 · รางวัลที่ 1','LLM GOD V6',lines,v.numbers,summary,'ทดลอง');
}

function _llmGodV5Card(v,day){
  if(!v?.ok||v.protocol!=='llm-god-v5'||v.target_date!==day||!Array.isArray(v.numbers)||
     v.numbers.length!==5||new Set(v.numbers).size!==5||!v.numbers.every(x=>typeof x==='string'&&/^[0-9]{6}$/.test(x)))return '';
  const c=v.comparison,w=c.wins,r=v.result,s=v.simulation;
  const labels={uniform:'สุ่ม',bayes:'เบย์',recent:'งวดล่าสุด',transition:'การเปลี่ยนเลข',repeat:'เลขซ้ำ',change:'จุดเปลี่ยน',tanh:'Tanh',relu:'ReLU'};
  const summary=`ผลตรง 6 หลักจาก ${Number(c.common)} งวดร่วม · V5 ${Number(w.v5)} · V4 ${Number(w.v4)} · V3 ${Number(w.v3)} · V2 ${Number(w.v2)} · สุ่ม ${Number(w.control)}`;
  const lines=[
    'ตรวจครบ 1,000,000 เลข · 5 เลขไม่ซ้ำมีโอกาส 0.0005% หากสุ่มยุติธรรม · ไม่เพิ่มในแผนซื้อ',
    `ผล V5 ถูก ${Number(c.hits)} จาก ${Number(c.draws)} งวด · ก่อนเลือกเลขนี้มีข้อมูล ${Number(v.training)} งวด`,
    v.change==null?'รอครบ 12 งวดก่อนใช้โครงข่ายประสาทและตรวจจุดเปลี่ยน':`น้ำหนักสมมติฐานว่าการแจกแจงเปลี่ยนกลางช่วง ${(100*Number(v.change)).toFixed(1)}% ไม่ใช่โอกาสถูกรางวัล`,
    'น้ำหนัก · '+Object.entries(labels).map(([k,l])=>l+' '+(100*Number(v.weights[k])).toFixed(1)+'%').join(' · '),
    r?`อันดับเลขรางวัล ${Number(r.rank).toLocaleString('en-US')} จากหนึ่งล้าน · ${r.hit?'ถูก':'ไม่ถูก'}รางวัลที่ 1`:'รอผลจริงของงวดนี้',
    c.draws?`คะแนน Brier รายหลัก ${Number(c.brier).toFixed(4)} (สุ่ม 0.9000 ยิ่งต่ำยิ่งดี) · ค่าคลาดเคลื่อนการสอบเทียบ ${Number(c.calibration.ece).toFixed(4)} จาก ${Number(c.calibration.n)} หลัก`:'ยังไม่มีผลจริงสำหรับสอบเทียบ',
    'ผลจำลองใช้ทดสอบระบบ ยังไม่มีหลักฐานว่าแม่นเหนือสุ่มในงวดจริง'
  ];
  if(s?.version===v.protocol){
    lines.push(`ผลจำลอง ${Number(s.worlds).toLocaleString('en-US')} ชุด · จำนวนที่ผ่านเกณฑ์หลักฐาน 20 เท่า ก่อน / หลังสลับงวด`);
    for(const [key,label] of Object.entries({uniform:'สุ่มล้วน (สัญญาณหลอก)',bias:'เอนเอียง',serial:'ขึ้นกับงวดก่อน',shift:'เปลี่ยนกลางทาง'})){
      const g=s.groups[key];
      lines.push(`${label} · ${Number(g.original.flags)} / ${Number(g.shuffled.flags)} จาก ${Number(g.original.n)} ชุด`);
    }
  }
  return _mkFormulaCard('LLM GOD V5 · รางวัลที่ 1','LLM GOD V5',lines,v.numbers,summary,'ทดลอง');
}

function _llmGodV4Card(v,day){
  if(!v?.ok||v.protocol!=='llm-god-v4'||v.target_date!==day||!Array.isArray(v.numbers)||
     v.numbers.length!==5||new Set(v.numbers).size!==5||!v.numbers.every(x=>typeof x==='string'&&/^[0-9]{6}$/.test(x)))return '';
  const c=v.comparison, w=c.wins, r=v.result, a=v.audit;
  const labels={bayes:'เบย์',recent:'งวดล่าสุด',transition:'การเปลี่ยนเลข',neural:'โครงข่ายประสาท',genetic:'พันธุกรรม',uniform:'สุ่มสม่ำเสมอ'};
  const summary=`ตรวจแล้ว ${Number(c.common)} งวดร่วม · V4 ถูก ${Number(w.v4)} · V3 ถูก ${Number(w.v3)} · V2 ถูก ${Number(w.v2)} · ชุดสุ่มถูก ${Number(w.control)}`;
  const lines=[
    'ประเมินเลข 000000–999999 อิสระจากชุด V2/V3 · เลขไม่ซ้ำ 5 ชุดมีโอกาสตรงรางวัลที่ 1 เท่ากับ 0.0005% เมื่อสุ่มยุติธรรม',
    `ใช้ผล V4 ก่อนงวดนี้ ${Number(v.training)} งวด · ${v.training===0?'เริ่มต้นด้วยการสุ่มเมื่อคะแนนเท่ากัน':v.training<12?'รอครบ 12 งวดเพื่อฝึกโครงข่ายประสาท':'เปิดใช้โครงข่ายประสาทแล้ว'}`,
    'น้ำหนักแบบจำลอง · '+Object.entries(labels).map(([k,label])=>label+' '+(100*Number(v.weights[k])).toFixed(1)+'%').join(' · '),
    a.n?`ตรวจสูตรพันธุกรรมกับ ${Number(a.n)} งวดที่แยกไว้ · ผลต่างคะแนนล็อกเทียบสุ่ม ${Number(a.validation).toFixed(3)} · ${a.veto?'พักสูตรรอบนี้':'ยังอยู่ในชุดทดลอง'}`:'รอผลจริงเพื่อประเมินสูตรพันธุกรรม',
    r?`เลขรางวัล ${String(r.actual).replace(/[^0-9]/g,'')} อยู่ลำดับ ${Number(r.ranks.ensemble).toLocaleString('en-US')} จาก 1,000,000 · ${r.hit?'ติด 5 อันดับแรก':'ไม่ติด 5 อันดับแรก'}`:'รอประกาศผลเพื่อจัดอันดับเลขรางวัลจริง',
    `ผล V4 ทั้งหมด ${Number(c.hits)} ครั้งจาก ${Number(c.draws)} งวด`,
    'ยังไม่มีหลักฐานว่าเหนือการสุ่ม · ไม่เพิ่มเลขเข้าแผนซื้อ'
  ];
  if(v.review){
    const check=v.review;
    lines.push(`ตรวจผลรวมความน่าจะเป็นแล้ว · จำนวนโมเดลเทียบเท่าตามน้ำหนัก ${Number(check.effective_models).toFixed(2)} จาก 6`);
    if(check.overfit_warning)lines.push('เตือน · สูตรพันธุกรรมทำได้ดีกว่าสุ่มในช่วงฝึก แต่ต่ำกว่าสุ่มในช่วงตรวจสอบ');
  }
  if(r?.lost_in_blend)lines.push('หลุดจาก 5 อันดับแรกตอนรวมคะแนน · แบบที่เลือกตรง '+r.expert_hits.filter(k=>Object.hasOwn(labels,k)).map(k=>labels[k]).join(' · '));
  if(r)lines.push('อันดับแยกตามแบบ · '+Object.entries(labels).map(([k,label])=>label+' '+Number(r.ranks[k])).join(' · '));
  if(c.draws)lines.push(`อันดับเฉลี่ย ${Number(c.mean_rank).toFixed(1)} · จำลองอันดับสุ่ม 9,999 รอบ ค่า p เชิงสำรวจ ${Number(c.rank_p).toFixed(4)}`);
  return _mkFormulaCard('LLM GOD V4 · รางวัลที่ 1','LLM GOD V4',lines,v.numbers,summary,'ทดลอง');
}

function _llmGodV3Card(v,day){
  if(!v||v.protocol!=='llm-god-v3'||v.target_date!==day||!Array.isArray(v.numbers)||
     v.numbers.length!==5||new Set(v.numbers).size!==5||!v.numbers.every(n=>typeof n==='string'&&/^[0-9]{6}$/.test(n)))return '';
  const d=v.diagnostics, c=v.comparison, r=v.result;
  const lines=[
    'รางวัลที่ 1 · โอกาสตามการสุ่ม 0.0005% ต่องวดสำหรับ 5 เลขไม่ซ้ำ',
    `เทียบเฉพาะ ${Number(c.draws)} งวดที่มีผลทั้งคู่ · V3 ถูก ${Number(c.v3)} · V2 ถูก ${Number(c.v2)} · ชุดสุ่มถูก ${Number(c.random)} · คาดหมาย ${Number(c.expected).toFixed(6)} ครั้งต่อชุด`,
    r?`งวดนี้ V3 ${r.v3?'ถูก':'ไม่ถูก'}รางวัลที่ 1 · V2 ${r.v2?'ถูก':'ไม่ถูก'}รางวัลที่ 1 · ตรงมากสุด ${Number(r.v3_positions)} และ ${Number(r.v2_positions)} หลักตามลำดับ`:'รอผลรางวัลที่ 1 จากแคช',
    `ใช้ตัวเลือกจาก LLM ร่วมกับ V2 จำนวน ${Number(v.candidate_count)} เลข · เลือกตรงกัน ${Number(v.overlap)} จาก 5 เลข`,
    'ประเมินในเครื่อง 5 แบบ · เบย์ · น้ำหนักงวดล่าสุด · การเปลี่ยนเลข · คู่หลักติดกัน · คะแนนวิจารณ์ของ LLM',
    `เรียนรู้จาก ${Number(v.training_draws)} งวดก่อนหน้า · เมื่อถอดทีละแบบ มี ${v.unstable.length} เลขที่หลุดจากชุดอย่างน้อยหนึ่งครั้ง`,
    'ยังไม่มีหลักฐานว่าแม่นกว่าสุ่ม · แสดงเพื่อเปรียบเทียบเท่านั้น ไม่เพิ่มเลขในแผนซื้อ'
  ];
  if(r){
    const why=r.v3?'เลือกเลขตรงทั้ง 6 หลัก':!r.in_candidates?'เลขรางวัลอยู่นอกชุดที่ LLM เสนอ':
      r.rejected?'เลขรางวัลถูกคัดออกในขั้นวิจารณ์':'มีเลขรางวัลในตัวเลือก แต่ไม่ติด 5 อันดับสุดท้าย';
    lines.push(`ตรวจผล · ${why} · มี ${r.winning_models.length} จาก 5 แบบที่จัดเลขรางวัลไว้ใน 5 อันดับแรก`);
  }
  if(d.trials){
    lines.push(`จำลองสุ่ม ${Number(d.trials)} รอบ เทียบ ${Number(d.n)} งวด · เอนโทรปีต่ำสุด ${Number(d.entropy)} บิต · จุดเปลี่ยนที่เด่นที่สุดหลังงวดที่ ${Number(d.split)} ในช่วงนี้`,
      `ค่า p ปรับแล้วสำหรับความถี่ / เอนโทรปี / จุดเปลี่ยน ตามลำดับ ${d.adjusted_p.map(x=>Number(x).toFixed(3)).join(' / ')} · ${d.flag?'พบสัญญาณให้ตรวจสอบ ยังสรุปความแม่นไม่ได้':'ยังไม่พบสัญญาณชัดเจน'}`);
  }else lines.push(`รอผลร่วมให้ครบ 10 งวดก่อนตรวจความผิดปกติ (${Number(d.n)}/10)`);
  const tickets=v.numbers.map(x=>`<strong style="font:700 1rem monospace;padding:.35rem .55rem;border:1px solid currentColor;border-radius:6px">${x}</strong>`).join('');
  const summary=`<p>ตรงรางวัลที่ 1 จาก ${Number(c.draws)} งวดร่วม · V3 ${Number(c.v3)} ครั้ง · V2 ${Number(c.v2)} ครั้ง · สุ่ม ${Number(c.random)} ครั้ง</p>`;
  return _mkFormulaCard('LLM GOD V3 · รางวัลที่ 1','LLM GOD V3 · รางวัลที่ 1',lines,[],
    `<div style="display:flex;gap:.5rem;flex-wrap:wrap;color:var(--teal,#2dd4bf)">${tickets}</div>${summary}`,'ทดลอง');
}

function _llmGodCards(response){
  const row=nums=>`<div style="display:flex;flex-wrap:wrap;gap:5px;margin-top:6px">${nums.map(n=>`<span style="font-family:'IBM Plex Mono',monospace;font-size:.92rem;background:rgba(167,139,250,.10);border:1px solid #a78bfa66;color:var(--text);padding:3px 9px;border-radius:6px;font-weight:700">${n}</span>`).join('')}</div>`;
  const live=(response.arm_state_now||{})[response.arm];
  const state=live||(response.arm_state_before||{})[response.arm]||{n:0,sum_r:0};
  const n=Number(state.n)||0;
  const observed=n?Number(state.sum_r)/n:null;
  const reward=response.reward&&Number.isFinite(Number(response.reward.r))?response.reward:null;
  const rewardLine=reward
    ?`ผลของงวดนี้: ตรงรางวัลที่ 1 สูงสุด ${reward.r} หลัก${reward.r_pool!=null&&Number.isFinite(Number(reward.r_pool))?` · เทียบกับ pool 1-5 (168 เลข) ตรงสูงสุด ${reward.r_pool} หลัก`:''}${reward.payout?' · ถูกรางวัลที่ 1':' · ไม่ถูกรางวัลที่ 1'}`
    :'ผลของงวดนี้: ยังไม่ออกผล — ระบบให้คะแนนเองเมื่อผลเข้ามาในแคช (ไม่มีการเดาผล)';
  const chance=_llmGodChance(response.numbers,response.pool_mean_size);
  const chanceLine=chance
    ?`รางวัลรวม Pool 1–5 · โอกาสต่องวดของชุดนี้ ${chance.pct.toFixed(4)}% — ${chance.k} ใบ distinct เทียบ pool ${chance.poolSize.toLocaleString('en-US',{maximumFractionDigits:2})} เลข · เฉลี่ยถูก 1 ครั้งต่อ ${chance.perHit.toLocaleString('en-US',{maximumFractionDigits:0})} งวด`
    :'โอกาสต่องวดคำนวณไม่ได้ (ไม่มีเลขครบห้าใบในคำตอบนี้)';
  const stages=(response.stages||[]).map(s=>`${s.stage}:${s.status}${Number.isFinite(s.latency_ms)?` ${(s.latency_ms/1000).toFixed(1)}s`:''}`).join(' · ');
  return _mkFormulaCard(
    'LLM GOD V2 · 5 ชุด Pool 1-5','LLM GOD · 5 ชุด Pool 1-5',
    [`V2 · รางวัลที่ 1 ตรง 6 หลัก · เลขไม่ซ้ำ 5 ชุดมีโอกาส 0.0005% ต่องวด (1 ใน 200,000)`,
     `ผล V2 ที่ตรวจแล้ว ${Number(response.exact_first?.hits||0)} ครั้งจาก ${Number(response.exact_first?.resolved||0)} งวด · ค่าสุ่มคาดหมาย ${Number(response.exact_first?.expected||0).toFixed(6)} ครั้ง`,
     `คะแนนประกอบ · ค่าสุ่มเฉลี่ยสำหรับเลขชุดนี้ ${response.set_mean==null?'—':Number(response.set_mean).toFixed(4)} หลัก`,
     `arm ที่ถูกเลือก: ${response.arm} · เล่นมาแล้ว ${n} งวด · คะแนนดิบ = จำนวนหลักที่ตรงของชุดที่ใกล้รางวัลที่ 1 ที่สุด (0–6)`,
     `4 ขั้นตอน: ${stages||'—'} · รวม ${response.usage_total_tokens?Number(response.usage_total_tokens).toLocaleString('en-US'):'—'} tokens`,
     `ประวัติที่ป้อนให้โมเดล ${response.pool_draws||0} งวด (pool 1-5 ครบ) จาก ${response.history_draws||0} งวด · ${response.model||'—'} · อุณหภูมิ 0`,
     chanceLine,
     `ความคาดหวังที่ต้องบอกตรง ๆ: ${Number(response.expected_hits??LLMGOD_EXPECTED_HITS).toFixed(4)} ครั้ง ใน ${Number(response.corpus_draws??LLMGOD_USABLE_DRAWS).toLocaleString('en-US')} งวดที่มี pool ครบ (จากข้อมูลจริงที่ระบบโหลด) — ประมาณ 1 ครั้งต่อ 50 ปี`,
     rewardLine,
     `คะแนนเฉลี่ยหลังปรับค่าสุ่มของ arm นี้ ${observed==null?'—':observed.toFixed(3)} เทียบกับค่าสุ่ม ${Number(response.chance?.mean||0).toFixed(3)} · ตัวเลข pool 1-5 ของชุดนี้เป็นเพียงตัวอ่านประกอบ ไม่ใช่คะแนนที่ bandit ใช้`,
     'ยังไม่มีหลักฐานว่าสูตรนี้ดีกว่าการสุ่ม และพิสูจน์ไม่ได้ในชั่วอายุคน: บัตร 6 หลักทุกใบมีโอกาสเท่ากันในทุกชั้นรางวัล สิ่งที่ได้คือ 5 ใบที่เอาไปซื้อได้จริง ไม่ใช่โอกาสที่ดีกว่า',
     'ทุกใบมี EV เท่ากัน (ประมาณ −40% ต่อใบ) — สูตรไม่เปลี่ยน EV',
     'บันทึกผลครั้งแรกแล้วไม่คำนวณซ้ำ (ไม่มีปุ่มสุ่มใหม่) · หนึ่ง pipeline ต่องวด'],
    [], row(response.numbers||[]),
    'ทดลอง'
  );
}

function _formulaEmptyStateHtml(message){
  const state=document.createElement('div');
  state.className='formula-tab-empty';
  state.style.cssText='display:block;grid-column:1/-1';
  state.setAttribute('role','status');
  state.textContent=message;
  return state.outerHTML;
}

function _formulaResponseTargetMatches(response,target){
  return typeof response?.target_date==='string'&&response.target_date===target;
}

function _formulaResponseHasValidCandidates(response,count=5){
  if(!Array.isArray(response?.numbers)||response.numbers.length!==count)return false;
  return response.numbers.every(number=>typeof number==='string'&&/^[0-9]{6}$/.test(number))
    &&new Set(response.numbers).size===count;
}

function runAllFormulas(options={}){
  const calculation=_runAllFormulas(options);
  const calculationId=Number(window._formulaCalculationRequestId)||0;
  return calculation.catch(()=>{
    if(calculationId===window._formulaCalculationRequestId){
      window._formulaCalculationPending=false;
      syncFormulaSnapshotButton();
    }
    if(typeof window!=='undefined'&&typeof window.setPageStatus==='function')window.setPageStatus('formula-status','คำนวณสูตรไม่สำเร็จ ลองใหม่อีกครั้ง');
    return false;
  });
}

async function _runAllFormulas({userInitiated=false}={}){
  if(LotteryUiState.formula.sourceStale){
    if(typeof toast==='function')toast('ผลสูตรใช้ข้อมูลก่อนรีเฟรช · โหลดข้อมูลล่าสุดก่อนคำนวณ','error');
    return false;
  }
  if(LotteryUiState.formula.autoFillPending)return false;
  const calculationId=(Number(window._formulaCalculationRequestId)||0)+1;
  window._formulaCalculationRequestId=calculationId;
  window._formulaCalculationPending=false;
  if(!_validateFormulaInputs()){
    LotteryUiState.formula.hasRun=false;
    syncFormulaSnapshotButton();
    if(typeof window!=='undefined'&&typeof window.setPageStatus==='function')window.setPageStatus('formula-status','มีช่องข้อมูลต้องตรวจสอบก่อนคำนวณ');
    return;
  }
  window._formulaCalculationPending=true;
  LotteryUiState.formula.hasRun=false;
  syncFormulaSnapshotButton();
  setFormulaLoading('ขั้น 1/2 · กำลังคำนวณสูตรพื้นฐานจากข้อมูลอ้างอิง...');
  const prize1=_fv('f-prize1').padStart(6,'0');
  const top3=_fv('f-top3').padStart(3,'0');
  const bottom2=_fv('f-bottom2').padStart(2,'0');
  const front31=_fv('f-front3-1').padStart(3,'0');
  const front32=_fv('f-front3-2').padStart(3,'0');
  const back31=_fv('f-back3-1').padStart(3,'0');
  const back32=_fv('f-back3-2').padStart(3,'0');
  const drawday=parseInt(_fv('f-drawday'))||1;
  const bday=parseInt(_fv('f-bday'))||0;
  const bmon=parseInt(_fv('f-bmon'))||0;
  const byear=parseInt(_fv('f-byear'))||0;

  // ดึงงวดปัจจุบัน (next draw date) จาก f-target-date
  const predDateStr=document.getElementById('f-target-date').value||'';
  let nextDay=1, nextMonth=1, nextYear2=68;
  if(predDateStr){
    const [y,m,d]=predDateStr.split('-').map(Number);
    nextDay=d; nextMonth=m; nextYear2=(y+543)%100;
  }

  const cards=[];

  // ══ A. สูตรกูชอบ facebook ══

  // 1. สูตรบวกเลขบนล่าง
  try{
    const digits=[...top3,...bottom2].map(Number);
    const total=digits.reduce((a,b)=>a+b,0);
    const d1=total%10;
    const d2=Math.floor(total/10)%10;
    const highlights=[...new Set([d1,d2])].map(String);
    cards.push(_mkFormulaCard(
      'สูตรบวกเลขบนล่าง','A. สูตรกูชอบ',
      [`3ตัวบน: ${top3} + 2ตัวล่าง: ${bottom2}`,`ผลรวมทุกหลัก: ${top3}+${bottom2} = ${digits.join('+')} = ${total}`,`เลขเด่น: หลักสิบ=${d2}, หลักหน่วย=${d1}`],
      highlights,'ใช้ตัวเลขเด่นเป็นตัวนำในงวดถัดไป'
    ));
  }catch(e){}

  // 2. สูตรเลขคี่เลขคู่
  try{
    const allNums=[...prize1,...top3,...bottom2,...back31,...back32].map(Number);
    const odd=allNums.filter(d=>d%2!==0).length;
    const even=allNums.filter(d=>d%2===0).length;
    const trend=odd>even?'งวดนี้มีเลขคี่มาก → งวดหน้ามักออกเลขคู่':'งวดนี้มีเลขคู่มาก → งวดหน้ามักออกเลขคี่';
    const hint=odd>even?['0','2','4','6','8']:['1','3','5','7','9'];
    cards.push(_mkFormulaCard(
      'สูตรเลขคี่เลขคู่','A. สูตรกูชอบ',
      [`เลขคี่ทั้งหมด: ${odd} ตัว, เลขคู่: ${even} ตัว`,trend],
      hint,'เลขเด่นที่ควรให้ความสนใจ'
    ));
  }catch(e){}

  // 3. สูตรคูณหลักร้อย×หลักสิบ (จากรางวัลที่ 1)
  try{
    const d100=parseInt(prize1[3]||'0');
    const d10=parseInt(prize1[4]||'0');
    const prod=d100*d10;
    const result=prod%10;
    cards.push(_mkFormulaCard(
      'สูตรคูณหลักร้อย × หลักสิบ','A. สูตรกูชอบ',
      [`รางวัลที่ 1: ${prize1}`,`หลักร้อย(ตัวที่4)=${d100} × หลักสิบ(ตัวที่5)=${d10} = ${prod}`,`เลขเด่น = หลักหน่วย = ${result}`],
      [String(result)]
    ));
  }catch(e){}

  // 4. สูตรวันหวยออก
  try{
    const dayMap={1:['อาทิตย์(0,1)','จันทร์(2,3)','อังคาร(4,5)','พุธ(6,7)'],16:['พฤหัส(1,4)','ศุกร์(5,7)','เสาร์(2,8,9)']};
    const nums1=[0,1,2,3,4,5,6,7];
    const nums16=[1,2,4,5,7,8,9];
    const recNums=drawday===16?nums16:nums1;
    cards.push(_mkFormulaCard(
      `สูตรวันหวยออก (งวดวันที่ ${drawday})`,`A. สูตรกูชอบ`,
      [`งวดออกวันที่ ${drawday}`,`เลขนำโชคตามวัน: ${(dayMap[drawday]||dayMap[1]).join(', ')}`],
      recNums.map(String)
    ));
  }catch(e){}

  // 5. สูตรอมตะ (36 คู่)
  try{
    const p=prize1.padStart(6,'0');
    const dPhan=parseInt(p[2]); // หลักพัน (ตำแหน่งที่ 3)
    const dSib=parseInt(p[4]);  // หลักสิบ (ตำแหน่งที่ 5)
    const X=(dPhan+dSib)%10;
    const g1=[X,(X+1)%10,(X+2)%10,(X+3)%10,(X+4)%10,(X+6)%10];
    const g2start=(g1[5]+1)%10;
    const g2=[g2start,(g2start+1)%10,(g2start+2)%10,(g2start+3)%10,(g2start+4)%10,(g2start+5)%10];
    const gridHtml=`<div style="display:flex;flex-direction:column;gap:3px;margin-top:6px">`+
      g1.map(a=>`<div style="display:flex;gap:3px">`+
        g2.map(b=>`<span style="font-family:'IBM Plex Mono',monospace;font-size:.82rem;background:var(--surface2);border:1px solid var(--border2);color:var(--text);padding:2px 5px;border-radius:4px;min-width:26px;text-align:center">${a}${b}</span>`).join('')+
      `</div>`).join('')+`</div>`;
    cards.push(_mkFormulaCard(
      'สูตรอมตะ','A. สูตรกูชอบ',
      [`รางวัลที่1: ${p} → หลักพัน(${dPhan}) + หลักสิบ(${dSib}) = ${dPhan+dSib} → X = ${X}`,
       `ชุด 1 (6 ตัว): ${g1.join(', ')}  (X…X+4 แล้วข้าม +2)`,
       `ชุด 2 (6 ตัว): ${g2.join(', ')}  (ต่อจากชุด1+1 นับ 6 ตัว)`,
       `จับคู่ 36 คู่ (ชุด1=สิบ, ชุด2=หน่วย):`],
      [],gridHtml
    ));
  }catch(e){}

  // ══ B. สูตรล็อตเตอรี่พลัส ══

  // 5. สูตรเลขสองตัวล่าง (วัน+เดือน+ปี+หน่วยล่าง)
  try{
    const unit2=parseInt(bottom2[1]||'0');
    let sum=nextDay+nextMonth+nextYear2+unit2;
    if(sum>99) sum-=100;
    const result=_pad(sum,2);
    const rev=result[1]+result[0];
    cards.push(_mkFormulaCard(
      'สูตรเลขสองตัวล่าง (Lottery+)','B. สูตรล็อตเตอรี่พลัส',
      [`วัน(${nextDay})+เดือน(${nextMonth})+ปี(${nextYear2}) = ${nextDay+nextMonth+nextYear2}`,`+หน่วยล่าง(${unit2}) = ${nextDay+nextMonth+nextYear2+unit2}${sum!==nextDay+nextMonth+nextYear2+unit2?' → -100 = '+sum:''}`,`เลขเด่น: ${result} | กลับคู่: ${rev}`],
      [result,rev],'ถ้าเลขซ้ำกับงวดก่อน ให้กลับคู่เสมอ'
    ));
  }catch(e){}

  // 6. สูตรรางวัลที่ 1 (วันเกิด+ราศี)
  if(bday&&bmon&&byear){
    try{
      const zodiacNum=[8,6,9,4,7,3,5,2,8,10,8,6]; // ราศีแต่ละเดือน (ม.ค.ถึงธ.ค.)
      const zodiacName=['มกร','กุมภ์','มีน','เมษ','พฤษภ','เมถุน','กรกฎ','สิงห์','กันย์','ตุลย์','พิจิก','ธนู'];
      const birthY2=(byear-543)%100;
      let sum=bday+bmon+birthY2+nextDay+nextMonth;
      const zodIdx=nextMonth-1;
      const zodNum=zodiacNum[zodIdx]%10;
      sum+=zodNum;
      const result=_pad(sum%100,2);
      cards.push(_mkFormulaCard(
        'สูตรรางวัลที่ 1 (วันเกิด+ราศี)','B. สูตรล็อตเตอรี่พลัส',
        [`วันเกิด ${bday}/${bmon}/${byear} → ${bday}+${bmon}+${birthY2} = ${bday+bmon+birthY2}`,`+งวด(${nextDay}+${nextMonth}) = ${bday+bmon+birthY2+nextDay+nextMonth}`,`+เลขราศีพิจิก(${zodiacName[zodIdx]})=${zodNum} → รวม=${sum} → เลขเด่น=${result}`,`ชุดแนะนำ: ${result}, ${result[1]}${result[0]}, ${prize1[3]}${result}, ${prize1[2]}${result}`],
        [result,result[1]+result[0]],'ทริค: ถ้าซ้ำกับงวดก่อน กลับคู่เสมอ'
      ));
    }catch(e){}
  } else {
    cards.push(_mkFormulaCard(
      'สูตรรางวัลที่ 1 (วันเกิด+ราศี)','B. สูตรล็อตเตอรี่พลัส',
      ['ต้องกรอก วัน/เดือน/ปีเกิด (พ.ศ.) ก่อน'],[],'กรอกข้อมูลวันเกิดด้านบน'
    ));
  }

  // ══ C. สูตรลับพิชิตโชค ══

  // 7. สูตรผันผวนเป็นตัวเงิน (จาก 3ตัวล่างชุด1)
  try{
    const b=back31.padStart(3,'0');
    const r_h=b[0], r_t=b[1], r_u=b[2];
    // ขั้น1: แถว1=[r_h,r_t] แถว2=[r_u,r_u] บวกไม่ทด
    const step1_h=(parseInt(r_h)+parseInt(r_u))%10;
    const step1_t=(parseInt(r_t)+parseInt(r_u))%10;
    const step1=`${step1_h}${step1_t}`;
    // ขั้น2: บวกร้อยมาลัย (step1_h+step1_t) mod 10
    const step2=(step1_h+step1_t)%10;
    // ขั้น3: step1 ลบ step2step2 ไม่ยืม
    const res_h=Math.abs(step1_h-step2)%10;
    const res_t=Math.abs(step1_t-step2)%10;
    const result=`${res_h}${res_t}`;
    cards.push(_mkFormulaCard(
      'สูตรผันผวนเป็นตัวเงิน','C. สูตรลับพิชิตโชค (คุณยายสวัสดิ์)',
      [`3ตัวล่างชุด1: ${b} → ร้อย=${r_h} สิบ=${r_t} หน่วย=${r_u}`,`ขั้น1: [${r_h}+${r_u}]mod10=[${step1_h}], [${r_t}+${r_u}]mod10=[${step1_t}] → ${step1}`,`ขั้น2: (${step1_h}+${step1_t})mod10 = ${step2}`,`ขั้น3: |${step1_h}-${step2}|=${res_h}, |${step1_t}-${step2}|=${res_t} → เลขเด่น: ${result}`],
      [result,result[1]+result[0]],'ใช้ได้กับ 3ตัวบน รางวัลที่1 และ 2ตัวล่าง'
    ));
  }catch(e){}

  // 8. สูตร 2530 ปีทอง
  try{
    const p=prize1.padStart(6,'0');
    // ใช้ 4 หลักหลัง (พัน-ร้อย-สิบ-หน่วย) + 2530 ไม่ทด
    const p4=p.slice(2); // xxxxXX → X4 = p[2..5]
    const add='2530';
    const r=p4.split('').map((d,i)=>(parseInt(d)+parseInt(add[i]))%10).join('');
    cards.push(_mkFormulaCard(
      'สูตร 2530 ปีทอง','C. สูตรลับพิชิตโชค (คุณยายสวัสดิ์)',
      [`รางวัลที่ 1: ${prize1} → ใช้หลักพัน-ร้อย-สิบ-หน่วย: ${p4}`,`บวก 2530 (ไม่ทดเศษ): ${p4} + 2530 = ${r}`,`ทำนาย 4 หลักท้ายรางวัลที่ 1 (Backtest: เทียบตำแหน่ง)`],
      [r],'เปรียบเทียบ 4 หลักท้ายรางวัลที่ 1 ตรงตำแหน่ง'
    ));
  }catch(e){}

  // 9. สูตรหงส์ฟ้าถล่มปฐพี
  try{
    const p=prize1.padStart(6,'0');
    // แถว1=แสน+หมื่น, แถว2=พัน+ร้อย, แถว3=สิบ+หน่วย, แถว4=bottom2
    const rows=[
      [parseInt(p[0]),parseInt(p[1])],
      [parseInt(p[2]),parseInt(p[3])],
      [parseInt(p[4]),parseInt(p[5])],
      [parseInt(bottom2[0]||0),parseInt(bottom2[1]||0)]
    ];
    // บวกแต่ละคอลัมน์ มีการทด
    const colA=rows[0][0]+rows[1][0]+rows[2][0]+rows[3][0];
    const colB=rows[0][1]+rows[1][1]+rows[2][1]+rows[3][1];
    const carry=Math.floor(colB/10);
    const step1_t=(colA+carry)%10;
    const step1_u=colB%10;
    const step1=`${step1_t}${step1_u}`;
    // เอา step1 (2หลัก→3หลัก ถ้าสั้น pad) บวก back32 (ครั้งที่3→ใช้ชุด2)
    const b2=back32.padStart(3,'0');
    const s1_padded=step1.padStart(3,'0');
    let final=0;
    const fa=s1_padded.split('').map(Number);
    const fb=b2.split('').map(Number);
    const raw=fa.map((d,i)=>d+fb[i]);
    // มีทด
    let carry2=0, res=[];
    for(let i=2;i>=0;i--){const s=raw[i]+carry2;res.unshift(s%10);carry2=Math.floor(s/10);}
    const result3=res.join('');
    cards.push(_mkFormulaCard(
      'สูตรหงส์ฟ้าถล่มปฐพี','C. สูตรลับพิชิตโชค (คุณยายสวัสดิ์)',
      [`รางวัลที่1: ${p} + 2ตัวล่าง: ${bottom2}`,`แยกคู่ [${p[0]}${p[1]}]+[${p[2]}${p[3]}]+[${p[4]}${p[5]}]+[${bottom2}] (บวกทด) → ${step1}`,`${step1} + 3ตัวล่างชุด2(${b2}) = ${result3}`,`เลขเด่น: ${result3}`],
      [result3,result3.slice(1)],'ใช้ 3ตัวล่างชุด2 แทน หมุนครั้งที่3'
    ));
  }catch(e){}

  // ══ D. เจ้าพ่อ Claude — arithmetic creative formulas ══
  const p6=prize1.padStart(6,'0');
  const t3=top3.padStart(3,'0');
  const b2=bottom2.padStart(2,'0');
  const bk1=back31.padStart(3,'0');
  const bk2=back32.padStart(3,'0');

  function _digs(arr,k){return[...new Set(arr.map(n=>String(((Math.round(n)%10)+10)%10)))].slice(0,k);}
  function _chip(txt,hl){return `<span style="font-family:'IBM Plex Mono',monospace;font-size:1rem;background:${hl?'rgba(34,211,238,.14)':'var(--surface2)'};border:1px solid ${hl?'#22d3ee66':'var(--border2)'};color:var(--text);padding:4px 11px;border-radius:7px;font-weight:700">${txt}</span>`;}
  function _numRow(nums){return `<div style="display:flex;flex-wrap:wrap;gap:5px;margin-top:6px">${nums.map(n=>`<span style="font-family:'IBM Plex Mono',monospace;font-size:.92rem;background:var(--surface2);border:1px solid var(--border2);color:var(--text);padding:3px 9px;border-radius:6px">${n}</span>`).join('')}</div>`;}
  function _runChips(ds){return `<div style="margin-top:4px">เลขวิ่ง: ${ds.map(d=>_chip(d,true)).join(' ')}</div>`;}
  const p1sumD=p6.split('').map(Number).reduce((a,b)=>a+b,0);

  const _D=_claudeFormulas({p6,t3,b2,bk1,bk2,drawday,nextDay,nextMonth,nextYear2});

  // D1 สายธารรากตัวเลข — ท้าย 2 ตัว (เลขเต็มจากสูตรย่อย)
  cards.push(_mkFormulaCard(
    'D1 สายธารรากตัวเลข — ท้าย 2 ตัว','D. เจ้าพ่อ Claude',
    [`อ้างอิงงวดก่อน → prize1:${p6} ท้าย2:${b2} ท้าย3:${bk1}/${bk2}`,
     `①ซ้ำท้าย2 ②กลับท้าย2 ③สลับขั้ว(99-B2) ④ท้าย2รางวัล+B2 ⑤ท้าย2×2ชุดบวก ⑥ท้าย2รางวัล ⑦ท้าย2ชุด1 ⑧วันเดือนปี+หน่วย ⑨วัน×เดือน+สิบ ⑩หน้า2ท้าย4รางวัล`,
     `เกณฑ์ถูก: เลขท้าย 2 ตัวออกตรงกับชุดนี้`],
    [],`<div style="font-size:.82rem;color:var(--text2);margin-bottom:2px">เลขท้าย 2 ตัวที่ทำนาย (${_D.d1.length} ชุด):</div>`+_numRow(_D.d1)
  ));

  // D2 มังกรวาด — หน้า 3 ตัว
  cards.push(_mkFormulaCard(
    'D2 มังกรวาด — หน้า 3 ตัว','D. เจ้าพ่อ Claude',
    [`อ้างอิงงวดก่อน → prize1:${p6} ท้าย3:${bk1}/${bk2}`,
     `①3หน้า+ท้าย3 ②3ท้าย+วัน×เดือน ③ท้าย3×2+3บน ④กลับ3หน้า ⑤ท้าย3+วันเดือน ⑥3ท้าย+ท้าย2`,
     `เกณฑ์ถูก: เลขหน้า 3 ตัวออกตรงกับชุดนี้`],
    [],`<div style="font-size:.82rem;color:var(--text2);margin-bottom:2px">เลขหน้า 3 ตัวที่ทำนาย (${_D.d2.length} ชุด):</div>`+_numRow(_D.d2)
  ));

  // D3 หักล้างชะตา — ท้าย 3 ตัว
  cards.push(_mkFormulaCard(
    'D3 หักล้างชะตา — ท้าย 3 ตัว','D. เจ้าพ่อ Claude',
    [`อ้างอิงงวดก่อน → ท้าย3:${bk1}/${bk2} prize1:${p6}`,
     `①ท้าย3×2บวก ②3ท้าย+วัน ③กลับท้าย3ชุด1 ④ท้าย3ชุด2+เดือน×ปี ⑤ท้าย3+B2×10 ⑥3หน้า+ท้าย3ชุด2`,
     `เกณฑ์ถูก: เลขท้าย 3 ตัวออกตรงกับชุดนี้`],
    [],`<div style="font-size:.82rem;color:var(--text2);margin-bottom:2px">เลขท้าย 3 ตัวที่ทำนาย (${_D.d3.length} ชุด):</div>`+_numRow(_D.d3)
  ));

  // D4 วงจรชีวิต — รางวัลที่ 1
  cards.push(_mkFormulaCard(
    'D4 วงจรชีวิต — รางวัลที่ 1','D. เจ้าพ่อ Claude',
    [`อ้างอิงงวดก่อน → prize1:${p6}`,
     `เลข6หลัก: ①(รางวัล+ท้าย3คูณ) ②(รางวัล+วัน×เดือน×ปี) ③กลับเลขรางวัล`,
     `เกณฑ์ถูก (backtest): ท้าย 2 ตัวของรางวัลที่ 1 ออกตรง`],
    [],`<div style="font-size:.82rem;color:var(--text2);margin-bottom:2px">เลข 6 หลักเต็มที่ทำนาย:</div>`+_numRow(_D.d4full)+`<div style="margin-top:8px;font-size:.82rem;color:var(--text2)">ท้าย 2 ตัวรางวัลที่ 1 (${_D.d4two.length} ชุด):</div>`+_numRow(_D.d4two)
  ));

  // ══ E. สายมู/ความเชื่อ — อ้างอิงวันที่งวด + โหราศาสตร์ไทย ══
  const eCards=_computeBeliefCards(nextDay,nextMonth,nextYear2,predDateStr);
  const codexCards=_codexCards(_codexHistoryForTarget(predDateStr),predDateStr);
  const patternCards=_patternLinkCards({prize1,top3,bottom2,front3_1:front31,front3_2:front32,back3_1:back31,back3_2:back32},predDateStr);
  const thepCards=_maenKhanThepCards({p6:prize1,t3:top3,b2:bottom2,f31:front31,f32:front32,bk1:back31,bk2:back32});
  const misterCCards=_misterCCards({p6:prize1,t3:top3,b2:bottom2,f31:front31,bk1:back31,bk2:back32});
  // LLM GOD: one visible V10 forecast per draw, computed ahead of the page. Older v4-v9 calls and the
  // formula endpoint stay as background writers only, so they are awaited even when earlier steps fail and
  // are never rendered as old cards here. Pending, running, unavailable and validation errors each get their
  // own message instead of an empty card, and every await is followed by a stale-request guard.
  let llmGodCards=0;
  let llmGodHtml='';
  window.llmGodTicketSet=null;
  const v6Request=api(`llm-god/v6?date=${encodeURIComponent(predDateStr)}`,
    {suppressNetworkToast:true,suppressSpinnerAnnouncement:true}).catch(()=>null);
  const v8Request=api(`llm-god/v8?date=${encodeURIComponent(predDateStr)}`,
    {suppressNetworkToast:true,suppressSpinnerAnnouncement:true}).catch(()=>null);
  const v9Request=api(`llm-god/v9?date=${encodeURIComponent(predDateStr)}`,
    {suppressNetworkToast:true,suppressSpinnerAnnouncement:true}).catch(()=>null);
  const v7Request=api(`llm-god/v7?date=${encodeURIComponent(predDateStr)}`,
    {suppressNetworkToast:true,suppressSpinnerAnnouncement:true}).catch(()=>null);
  const v5Request=api(`llm-god/v5?date=${encodeURIComponent(predDateStr)}`,
    {suppressNetworkToast:true,suppressSpinnerAnnouncement:true}).catch(()=>null);
  const v4Request=api(`llm-god/v4?date=${encodeURIComponent(predDateStr)}`,
    {suppressNetworkToast:true,suppressSpinnerAnnouncement:true}).catch(()=>null);
  let sourceState='';
  try{
    let response=await api(`llm-god/formula?date=${encodeURIComponent(predDateStr)}`,{suppressNetworkToast:true,suppressSpinnerAnnouncement:true});
    if(calculationId!==window._formulaCalculationRequestId)return false;
    let targetMatches=_formulaResponseTargetMatches(response,predDateStr);
    if(userInitiated&&response?.status==='unavailable'&&targetMatches&&calculationId===window._formulaCalculationRequestId){
      response=await api(`llm-god/retry?date=${encodeURIComponent(predDateStr)}`,{method:'POST',headers:{'X-LLM-Retry':'1'}});
      if(calculationId!==window._formulaCalculationRequestId)return false;
      targetMatches=_formulaResponseTargetMatches(response,predDateStr);
    }
    const numbersOk=Array.isArray(response?.numbers)&&response.numbers.length===5&&response.numbers.every(n=>/^[0-9]{6}$/.test(String(n)));
    const stage=String(response?.status||'');
    if(stage==='pending'||stage==='running'){
      sourceState=stage;
    }else if(stage==='unavailable'&&response?.reason){
      sourceState='unavailable';
    }else if(!response?.ok||stage==='unavailable'||!numbersOk||!targetMatches){
      sourceState='unavailable';
    }
  }catch(e){
  }

  const [v4Result,v5Result,v6Result,v7Result,v8Result,v9Result]=await Promise.all([v4Request,v5Request,v6Request,v7Request,v8Request,v9Request]);
  if(calculationId!==window._formulaCalculationRequestId)return false;

  let v10Result=null;
  try{
    v10Result=await api(`llm-god/v10?date=${encodeURIComponent(predDateStr)}`,{suppressNetworkToast:true,suppressSpinnerAnnouncement:true});
  }catch(e){
    v10Result=null;
  }
  if(calculationId!==window._formulaCalculationRequestId)return false;

  const v10Stage=String(v10Result?.status||'');
  const v10Numbers=Array.isArray(v10Result?.numbers)?v10Result.numbers:[];
  const v10NumbersOk=v10Numbers.length===5
    &&new Set(v10Numbers).size===5
    &&v10Numbers.every(n=>typeof n==='string'&&/^[0-9]{6}$/.test(n));
  const v10Matches=v10Result?.ok===true
    &&v10Stage==='ok'
    &&v10Result?.protocol==='llm-god-v10'
    &&v10Result?.target_date===predDateStr
    &&v10NumbersOk;

  const backgroundFailed=[v4Result,v5Result,v6Result,v7Result,v8Result,v9Result]
    .some(result=>!result||result.ok===false);
  if(v10Stage==='pending'||v10Stage==='running'){
    llmGodHtml=_formulaEmptyStateHtml(sourceState==='unavailable'||backgroundFailed
      ?'LLM GOD V10 ยังคำนวณไม่เสร็จและมีขั้นตอนก่อนหน้าล้มเหลว — กรุณากด คำนวณทุกสูตร'
      :v10Stage==='running'
        ?'LLM GOD V10 กำลังคำนวณอยู่เบื้องหลัง — หน้านี้ไม่ต้องรอ กดอีกครั้งอีกสักครู่ผลจะขึ้นเอง'
        :'LLM GOD V10 เริ่มคำนวณเบื้องหลังแล้ว — ยังไม่มีผลของงวดนี้');
  }else if(v10Stage==='unavailable'||v10Result?.ok===false||!v10Result){
    const stopped=v10Stage==='unavailable'&&Boolean(v10Result?.reason);
    llmGodHtml=_formulaEmptyStateHtml(stopped
      ?'LLM GOD V10 หยุดกลางทางสำหรับงวดนี้ — ไม่มีการเติมเลขสำรอง — กรุณากด คำนวณทุกสูตร'
      :'LLM GOD V10 ยังไม่พร้อมสำหรับงวดนี้ — ตรวจสอบการเชื่อมต่อแล้วลองใหม่');
  }else if(!v10Matches){
    llmGodHtml=_formulaEmptyStateHtml('ผล LLM GOD V10 ไม่ตรงกับงวดหรือรูปแบบข้อมูลไม่ถูกต้อง กรุณาลองใหม่');
  }else{
    window.llmGodTicketSet={date:predDateStr,numbers:v10Numbers.slice()};
    const numeric=value=>typeof value==='number'&&Number.isFinite(value);
    const metric=value=>numeric(value)?String(value):'-';
    const comp=v10Result.comparison||{};
    const result=v10Result.result;
    const actualOk=Boolean(result)&&typeof result.actual==='string'&&/^[0-9]{6}$/.test(result.actual);
    const hitOk=Boolean(result)&&typeof result.hit==='boolean';
    const rankOk=Boolean(result)&&numeric(result.rank);
    const sourcesOk=numeric(v10Result.sources);
    const trainingOk=numeric(v10Result.training);
    const lines=[
      `แหล่งที่มา: ${sourcesOk?v10Result.sources:'-'}`,
      `การฝึก: ${trainingOk?v10Result.training:'-'}`,
      `ผลจริง: ${actualOk?result.actual:'-'}${actualOk&&hitOk?' · '+(result.hit?'ตรง':'ไม่ตรง'):''}${rankOk?' · อันดับ '+result.rank:''}`,
      `งวดที่ทดสอบ: ${metric(comp.draws)} · ครั้งที่ถูก: ${metric(comp.hits)} · ครั้งที่กลุ่มควบคุมถูก: ${metric(comp.control_hits)}`,
      `mrr: ${metric(comp.mrr)} · log_loss: ${metric(comp.log_loss)}`
    ];
    const omegaData=v10Result&&v10Result.omega&&typeof v10Result.omega==='object'?v10Result.omega:{};
    const omegaSection=name=>omegaData[name]&&typeof omegaData[name]==='object'?omegaData[name]:{};
    const omegaText=value=>numeric(value)?String(value):'ไม่มีข้อมูล';
    const omegaCouncil=omegaSection('council'), omegaLab=omegaSection('lab'), omegaDream=omegaSection('dream');
    const omegaSummary=v10Result&&v10Result.comparison&&v10Result.comparison.summary&&typeof v10Result.comparison.summary==='object'?v10Result.comparison.summary:{};
    const omegaDone=omegaCouncil.completed===true?'ครบ':omegaCouncil.completed===false?'ยังไม่ครบ':'ไม่มีข้อมูล';
    lines.push(
      `OMEGA (จำลอง/ทดลองเท่านั้น ไม่ใช่ผลจริง ไม่กระทบตัวเลขจริง)`,
      `บทบาท ${omegaText(omegaCouncil.roles)}/20 · รอบ ${omegaText(omegaCouncil.rounds)}/10 · calls ${omegaText(omegaCouncil.calls)} · tokens ${omegaText(omegaCouncil.tokens)} · สถานะ ${omegaDone}`,
      `สมมติฐานทดสอบ ${omegaText(omegaLab.tested)}/100000 · รับ ${omegaText(omegaLab.accepted)} · worlds ${omegaText(omegaDream.worlds)}/100000000 · negative controls ${omegaText(omegaLab.negative_controls)}`,
      `ผลจริงเทียบเมื่อถอดส่วน LLM ออก · paired_gain ${omegaText(omegaSummary.paired_gain)} · brier ${omegaText(omegaSummary.brier)} · ece ${omegaText(omegaSummary.ece)} · งวด ${omegaText(omegaSummary.draws)}`
    );
    if(numeric(omegaDream.uniform_gain)) lines.push(`ผลจำลองสุ่มเท่าเทียม · log gain (${omegaDream.uniform_gain})`);
    const summary=`รวม ${sourcesOk?v10Result.sources:'-'} โมเดล · เรียนรู้จาก ${trainingOk?v10Result.training:'-'} งวด · โอกาสเมื่อสุ่มเท่าเทียม 0.0005%`;
    const card=_mkFormulaCard('LLM GOD V10 · รางวัลที่ 1','LLM GOD V10',lines,v10Numbers,summary,'ทดลอง');
    if(card){llmGodHtml=card;llmGodCards=1;}
    else llmGodHtml=_formulaEmptyStateHtml('ไม่มีผล LLM GOD V10 สำหรับงวดนี้ · ระบบไม่สร้างคำทำนายย้อนหลัง');
  }

  llmGodHtml=`<div class="formula-llm-god-current"><a href="/static/live.html?date=${encodeURIComponent(predDateStr)}" target="_blank" rel="noopener" style="display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;background:#061a22;border:1px solid #155e75;color:#67e8f9;font-size:11px;font-weight:500;line-height:1;text-decoration:none;box-shadow:none;white-space:nowrap;vertical-align:middle;margin:0 6px 6px 0;"><span aria-hidden="true" style="width:6px;height:6px;border-radius:50%;background:#22d3ee;box-shadow:0 0 6px #22d3ee;display:inline-block;flex:0 0 auto;"></span>DeepSeek Live</a>${llmGodHtml||_formulaEmptyStateHtml('ไม่มีผล LLM GOD V10 สำหรับงวดนี้ · ตรวจวันและการเชื่อมต่อเซิร์ฟเวอร์')}</div>`;

  // กระจายการ์ดเข้า container ตามกลุ่ม
  const grouped=_groupFormulaCards(cards.concat(thepCards,misterCCards));
  const groupA=grouped.A.join('');
  const groupB=grouped.B.join('');
  const groupC=grouped.C.join('');
  const groupD=grouped.D.join('');
  const groupG=grouped.G.join('');
  const groupH=grouped.H.join('');
  const groupF=codexCards.concat(patternCards).join('');
  const groupAll=cards.concat(codexCards,patternCards,thepCards,misterCCards,eCards,llmGodHtml).join('');
  setFormulaLoading('ขั้น 2/2 · คำนวณส่วนหลักแล้ว กำลังจัดทำผลรวมและข้อมูลอ้างอิง...');
  _renderFormulaSummary({grouped,codexCards,patternCards,eCards,llmGodCards,targetDate:predDateStr});

  document.getElementById('formula-results-A').innerHTML=_formulaPanelHtml(groupA,'A');
  document.getElementById('formula-results-B').innerHTML=_formulaPanelHtml(groupB,'B');
  document.getElementById('formula-results-C').innerHTML=_formulaPanelHtml(groupC,'C');
  document.getElementById('formula-results-D').innerHTML=_formulaPanelHtml(groupD,'D');
  document.getElementById('formula-results-F').innerHTML=_formulaPanelHtml(groupF,'Rolling Stats');
  document.getElementById('formula-results-G').innerHTML=_formulaPanelHtml(groupG,'แม่นขั้นเทพ');
  document.getElementById('formula-results-H').innerHTML=_formulaPanelHtml(groupH,'มิสเตอร์ซี');
  document.getElementById('formula-results-E').innerHTML=_formulaPanelHtml(eCards.join(''),'สายมู');
  document.getElementById('formula-results-LLMGOD').innerHTML=_formulaPanelHtml(llmGodHtml,'LLM GOD');
  document.getElementById('formula-results-ALL').innerHTML=_formulaPanelHtml(groupAll,'สูตรคำนวณรวม');
  document.getElementById('formula-empty').style.display='none';
  if(typeof buildReportProvenance==='function'){
    const reportSettings={group:LotteryUiState.formula.activeTab};
    const reportSource={
      source:'loaded_or_manual_inputs',
      input_draw:{prize1,top3,bottom2,front31,front32,back31,back32,drawday,bday,bmon,byear},
      history_cutoff:LotteryReports.latestEligibleDate(LotteryServerData.formula.history,predDateStr),
    };
    window._formulaReportProvenance=buildReportProvenance('formula',predDateStr,reportSettings,reportSource);
    showReportDraft('formula',window._formulaReportProvenance);
  }
  LotteryUiState.formula.hasRun=true;
  _renderFormulaFinalPicks();
  _renderFormulaInsights();

  // เก็บ context ที่ผ่านการคำนวณแล้ว → ใช้เป็นฐานสร้างผลรางวัลของแต่ละหมวด
  switchFormulaTab(LotteryUiState.formula.activeTab);
  filterFormulaCards();
  if(calculationId===window._formulaCalculationRequestId)window._formulaCalculationPending=false;
  if(typeof window!=='undefined'&&typeof window.setPageStatus==='function')window.setPageStatus('formula-status','คำนวณสูตรเสร็จแล้ว');
  syncFormulaSnapshotButton();
}

