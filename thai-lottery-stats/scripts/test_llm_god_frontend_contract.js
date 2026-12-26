// LLM GOD frontend contract — the card must quote the set it is showing, and carry the honest ceiling.
// Run with: node scripts/test_llm_god_frontend_contract.js
//
// Written with indexOf + brace matching rather than regex escaping: the RLL effort lost several rounds to
// escaping bugs in this exact kind of test.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ROOT = path.join(__dirname, '..');
const read = f => fs.readFileSync(path.join(ROOT, 'static', f), 'utf8');

let passed = 0;
function check(label, cond) {
  if (!cond) throw new Error('FAIL: ' + label);
  console.log('OK: ' + label);
  passed++;
}

function block(source, name) {
  const start = source.indexOf('function ' + name + '(');
  if (start < 0) throw new Error('missing function ' + name);
  let depth = 0, i = source.indexOf('{', start);
  for (let j = i; j < source.length; j++) {
    if (source[j] === '{') depth++;
    else if (source[j] === '}') { depth--; if (depth === 0) return source.slice(start, j + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}

const calc = read('formula-calculators.js');
const engine = read('formula-engine.js');
const evaluation = read('formula-evaluation.js');
const buyplan = read('buyplan-ui.js');
const decision = read('decision-center.js');
const index = fs.readFileSync(path.join(ROOT, 'static', 'index.html'), 'utf8');

// 1. the chance figure is computed from the tickets on screen, never a constant
const chanceBlock = block(calc, '_llmGodChance');
check('chance is computed from the set', /new Set\(set\)\.size/.test(chanceBlock));
check('chance uses the 168-number pool constant', /LLMGOD_POOL_SIZE/.test(chanceBlock));
check('pool constant is 168', /const LLMGOD_POOL_SIZE=168;/.test(calc));
check('expected-hits fallback is 0.3796', /const LLMGOD_EXPECTED_HITS=0\.3796;/.test(calc));
check('corpus fallback is 452 draws', /const LLMGOD_USABLE_DRAWS=452;/.test(calc));
// The figure must come from the response, not the literal: that literal is exactly what shipped wrong.
check('card reads expected_hits from the response', /response\.expected_hits\?\?LLMGOD_EXPECTED_HITS/.test(calc));
check('card reads corpus_draws from the response', /response\.corpus_draws\?\?LLMGOD_USABLE_DRAWS/.test(calc));
check('chance uses the measured pool size', /_llmGodChance\(response\.numbers,response\.pool_mean_size\)/.test(calc));

// 2. the card carries the honesty lines
const cardBlock = block(calc, '_llmGodCards');
check('card quotes the expected hits', /LLMGOD_EXPECTED_HITS/.test(cardBlock));
check('card names the corpus the expectation is over', /LLMGOD_USABLE_DRAWS/.test(cardBlock));
check('card states every ticket has equal odds', /โอกาสเท่ากันในทุกชั้นรางวัล/.test(cardBlock));
check('card refuses the better-odds claim', /ไม่ใช่โอกาสที่ดีกว่า/.test(cardBlock));
check('card carries the ทดลอง badge', /'ทดลอง'/.test(cardBlock));
check('card shows the stage statuses', /s\.stage.*s\.status/.test(cardBlock));

// 3. the render seam handles every state without rendering a blank card
const seam = calc.slice(calc.indexOf('llm-god/formula?date='), calc.indexOf("document.getElementById('formula-results-LLMGOD')"));
check('seam calls the llm-god endpoint', seam.includes('llm-god/formula?date='));
check('seam handles pending', /stage==='pending'/.test(seam));
check('seam handles running', /stage==='running'/.test(seam));
check('seam handles unavailable with a stage name', /stage==='unavailable'/.test(seam) && /response\?\.reason/.test(seam));
check('seam validates five six-digit tickets', /numbersOk/.test(seam) && /length===5/.test(seam));
check('panel is written', index.includes('id="formula-results-LLMGOD"'));

// 4. group registration everywhere a group has to exist
const godKeyAt = engine.indexOf("if(s.startsWith('LLM GOD'))return 'LLMGOD';");
const letterFallbackAt = engine.indexOf("if(s.startsWith('A.'))return 'A';");
check('group key branch exists', godKeyAt >= 0);
check('group key resolves before the single-letter fallback',
  godKeyAt >= 0 && letterFallbackAt >= 0 && godKeyAt < letterFallbackAt);
check('group selector knows the key', engine.includes("'H','E','LLMGOD'"));
check('summary counts the cards', /LLMGOD:llmGodCards/.test(engine) && /llmGodCards=0/.test(engine));
check('summary row exists', engine.includes('LLM GOD · V10'));
check('V3 label precedes legacy pool label',engine.indexOf("if(title.startsWith('LLM GOD V3'))return 'Target: รางวัลที่ 1 ตรง 6 หลัก'")>=0 &&
  engine.indexOf("if(title.startsWith('LLM GOD V3'))")<engine.indexOf("if(title.startsWith('LLM GOD'))"));
check('target label exists', engine.includes("if(title.startsWith('LLM GOD'))return 'Target: Pool 1-5 (168 เลข)'"));
check('group colour map has the key', evaluation.includes("'LLMGOD':['LLM GOD · 5 ชุด Pool 1-5','#a78bfa']"));
check('buy plan mirror has the key', buyplan.includes("LLMGOD: ['LLM GOD · 5 ชุด Pool 1-5', '#a78bfa']"));
check('buy plan resolves the multi-word source',
  buyplan.includes("(upper.startsWith('LLM GOD')||upper.startsWith('LLMGOD'))?'LLMGOD':"));
check('selector option exists', index.includes('value="LLMGOD"'));

// 5. the backtest row is pushed on pool6, keyed by the group KEY (RLL's row passes the label and misses)
check('prospective row is pushed', evaluation.includes("name:'LLM GOD · 5 ชุด Pool 1-5',group:'LLMGOD'"));
check('prospective row uses the pool6 field', evaluation.includes("field:'pool6',typeLabel:'Pool 6หลัก',board:'Pool 1-5'"));
check('prospective expectation uses 168 numbers', evaluation.includes('expectedHits:llmGodDraws*5*168/1e6'));

// 6. the Picks allow-list is keyed on the explicit group
check('picks gate allows the group', decision.includes("fr.group==='LLMGOD'"));

// 7. behaviour of the pure helper
const sandbox = {Number, Math, Set, console};
vm.createContext(sandbox);
vm.runInContext(
  'const LLMGOD_POOL_SIZE=168;' + block(calc, '_llmGodChance') + '; this.f=_llmGodChance;',
  sandbox);
const five = sandbox.f(['111111', '222222', '333333', '444444', '555555']);
check('five tickets give one distinct count', five && five.k === 5);
check('per-draw chance is 5x168/1e6 within rounding',
  Math.abs(five.pct - (1 - Math.pow(1 - 168 / 1e6, 5)) * 100) < 1e-9);
check('duplicates collapse the count', sandbox.f(['111111', '111111']).k === 1);
check('no numbers means no figure', sandbox.f([]) === null);

sandbox._mkFormulaCard = (name, title, lines) => lines.join(' ');
vm.runInContext(cardBlock, sandbox);
const v2 = sandbox._llmGodCards({
  protocol:'llm-god-v2', numbers:['000001','000002','000003','000004','000005'],
  exact_first:{hits:1,resolved:2,expected:0.00001}, set_mean:1,
  expected_hits:0.01, corpus_draws:12, reward:{r:5,r_pool:null,payout:false}
});
check('first prize appears before secondary pool odds', v2.includes('0.0005%') && v2.indexOf('0.0005%') < v2.indexOf('รางวัลรวม'));
check('card uses resolved counts and exact null', v2.includes('1 ครั้งจาก 2 งวด') && v2.includes('0.000010'));
check('five positions is a miss and missing pool is not zero', v2.includes('ไม่ถูกรางวัลที่ 1') && !v2.includes('ตรงสูงสุด null'));

vm.runInContext(block(calc,'_llmGodV3Card'),sandbox);
const v3={protocol:'llm-god-v3',target_date:'2031-01-01',numbers:['000001','000002','000003','000004','000005'],
  comparison:{draws:2,v2:0,v3:1,random:0,expected:0.00001},diagnostics:{n:2,trials:0},
  unstable:[],overlap:2,candidate_count:30,training_draws:2};
const renderV3 = data=>sandbox._llmGodV3Card(data,'2031-01-01');
check('V3 compares matched dates only',renderV3(v3).includes('V3 ถูก 1 · V2 ถูก 0'));
check('V3 handles insufficient history',renderV3(v3).includes('(2/10)'));
check('V3 rejects wrong date',renderV3({...v3,target_date:'2031-01-16'})==='');
check('V3 rejects malformed numbers',renderV3({...v3,numbers:['<img>',...v3.numbers.slice(1)]})==='');
check('V3 diagnostics displayed',renderV3({...v3,diagnostics:{n:12,trials:999,entropy:1,split:6,
  adjusted_p:[0.003,0.003,0.003],flag:true}}).includes('0.003 / 0.003 / 0.003'));

vm.runInContext(block(calc,'_llmGodV4Card'),sandbox);
const v4={protocol:'llm-god-v4',ok:true,target_date:v3.target_date,numbers:v3.numbers,
  weights:{},training:0,audit:{n:0},comparison:{common:0,wins:{v2:0,v3:0,v4:0,control:0},draws:0,hits:0}};
sandbox._mkFormulaCard=(title,source,steps,nums,note)=>[title,...steps,...nums,note].join(' ');
const render4=v=>sandbox._llmGodV4Card(v,v3.target_date);
check('V4 cold start and padding',render4(v4).includes('000001')&&render4(v4).includes('เริ่มต้นด้วยการสุ่ม'));
check('V4 disallows duplicate sets',render4({...v4,numbers:Array(5).fill('999999')})==='');
check('V4 ignores stale replies',render4({...v4,target_date:'2031-02-01'})==='');
check('V4 ranks and common counts',render4({...v4,result:{actual:'000001',ranks:{ensemble:45},hit:false}}).includes('ลำดับ 45 จาก')&&render4(v4).includes('0 งวดร่วม'));
check('V4 endpoint independent of V2 response',calc.indexOf('const v4Request=api(')>=0&&calc.indexOf('const v4Request=api(')<calc.indexOf('llm-god/formula?date='));

vm.runInContext(block(calc,'_llmGodV5Card'),sandbox);
const v5={...v4,protocol:'llm-god-v5',comparison:{...v4.comparison,wins:{...v4.comparison.wins,v5:0}},
  simulation:JSON.parse(fs.readFileSync(path.join(ROOT,'docs','god-v5-simulation.json'),'utf8'))};
vm.runInContext(block(calc,'_llmGodV6Card'),sandbox);
const v6={...v5,protocol:'llm-god-v6',training:0,evidence:{n:6,signal:'weak'},
  comparison:{...v5.comparison,hits:2,draws:9,common:3,wins:{...v5.comparison.wins,v6:1}},
  simulation:{worlds:100000,groups:{uniform:{n:100000,flags:120,shuffled_flags:130},bias:{n:100000,flags:110,shuffled_flags:120},serial:{n:100000,flags:90,shuffled_flags:100},shift:{n:100000,flags:80,shuffled_flags:85}}}};
const render6=v=>sandbox._llmGodV6Card(v,v3.target_date);
const render5=v=>sandbox._llmGodV5Card(v,v3.target_date);
check('V5 displays control and benchmark',render5(v5).includes('สัญญาณหลอก')&&render5(v5).includes('10,000'));
check('V5 shows cold start',render5(v5).includes('รอครบ 12 งวด'));
check('V5 rejects wrong target',render5({...v5,target_date:'2030-01-01'})==='');
check('V5 rejects repeated tickets',render5({...v5,numbers:Array(5).fill('000001')})==='');
check('V5 independent endpoint',calc.includes('llm-god/v5?date='));
check('V5 displays calibration and rank',render5({...v5,result:{rank:124,hit:false},
  comparison:{...v5.comparison,draws:1,brier:.9,calibration:{n:6,ece:.2}}}).includes('0.9000'));
check('V6 displays simple hypothesis benchmark and flags only uniform as false alarms',
  render6(v6).includes('ไม่ใช่ V6')&&render6(v6).includes('uniform: flags 120/100,000')&&
  render6(v6).includes('shuffled_flags 130/100,000')&&render6(v6).includes('สัญญาณหลอก')&&
  !render6(v6).split('bias:')[1].includes('สัญญาณหลอก'));
check('V6 shows cold start using training:0',render6({...v6,training:0}).includes('เริ่มจากการสุ่ม'));
check('V6 shows exploratory evidence without claims',render6({...v6,evidence:{n:6,signal:'weak'}}).includes('exploratory validation signal')&&render6({...v6,evidence:{n:6,signal:'weak'}}).includes('n: 6'));
check('V6 rejects repeated tickets',render6({...v6,numbers:Array(5).fill('000001')})==='');
check('V6 independent endpoint',calc.includes('llm-god/v6?date='));
const v6Ranked=render6({...v6,result:{actual:'654321',rank:124,hit:false,ranks:{v6:456,v5:789,control:1000000,'<img src=x>':1}}});
check('V6 shows selected draw rank out of 1,000,000 and sanitized model ranks',
  v6Ranked.includes('124/1,000,000')&&v6Ranked.includes('v6 456/1,000,000')&&
  v6Ranked.includes('v5 789/1,000,000')&&!v6Ranked.includes('<img'));
const v6Mismatch=render6({...v6,training:5,
  comparison:{...v6.comparison,hits:2,draws:9,common:3,wins:{v6:1,v5:2}}});
check('V6 keeps standalone hits/draws separate, treats wins as hit counts, and uses common in summary',
  v6Mismatch.includes('V6 เดี่ยว: ตรง 2/9')&&v6Mismatch.includes('งวดที่เทียบคู่ร่วม (common): 3 งวด')&&
  v6Mismatch.includes('v6 1/3')&&v6Mismatch.includes('v5 2/3')&&v6Mismatch.includes('งวดร่วม 3 งวด')&&
  !v6Mismatch.includes('งวดร่วม 7 งวด'));

console.log('\n' + passed + ' checks passed');
