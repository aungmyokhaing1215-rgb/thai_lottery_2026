// DeepSeek Live — Ledger page contract test (static checks only; no network, no writes).
// Run with: node scripts/test_live_feed_ui.js
// Covers static/live.html, static/live.css, static/live.js after the OpenDesign Ledger redesign:
// theme tokens (light + dark), the hook/content contract (IDs, data-omega, 20 roles, 10 rounds,
// vote states), the performance gates (no backdrop-filter / blur / infinite animation), and the
// guarded render / 2 s poll / theme-toggle wiring. Prints OK:/FAIL: lines, a summary, exits 1 on failure.
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
const read = file => fs.readFileSync(path.join(ROOT, 'static', file), 'utf8');
const exists = file => fs.existsSync(path.join(ROOT, 'static', file));
const norm = s => String(s).replace(/\r\n/g, '\n');

let passed = 0;
const failures = [];
function check(label, cond, detail) {
  if (cond) {
    passed += 1;
    console.log('OK: ' + label);
  } else {
    failures.push(label);
    console.log('FAIL: ' + label + (detail ? ' — ' + detail : ''));
  }
}

const ROLES = [
  ['frequentist_statistician', 'นักสถิติความถี่นิยม'],
  ['bayesian_statistician', 'นักสถิติแบบเบย์'],
  ['experimental_designer', 'นักออกแบบการทดลอง'],
  ['multiple_testing_analyst', 'นักวิเคราะห์การทดสอบพหุคูณ'],
  ['power_and_effect_analyst', 'นักวิเคราะห์อำนาจทดสอบและขนาดผล'],
  ['ml_theorist', 'นักทฤษฎีแมชชีนเลิร์นนิง'],
  ['sequence_modeler', 'นักสร้างแบบจำลองลำดับ'],
  ['feature_and_signal_engineer', 'วิศวกรคุณลักษณะและสัญญาณ'],
  ['calibration_specialist', 'ผู้เชี่ยวชาญการปรับเทียบความเชื่อมั่น'],
  ['leakage_auditor', 'ผู้ตรวจสอบการรั่วไหลของข้อมูล'],
  ['pattern_miner', 'นักขุดค้นรูปแบบ'],
  ['time_series_analyst', 'นักวิเคราะห์อนุกรมเวลา'],
  ['regime_detector', 'ผู้ตรวจจับการเปลี่ยนสภาวะ'],
  ['anomaly_hunter', 'นักล่าความผิดปกติ'],
  ['null_hypothesis_critic', 'นักวิจารณ์สมมติฐานว่าง'],
  ['p_hacking_critic', 'นักวิจารณ์การแสวงหาค่า p'],
  ['selection_bias_critic', 'นักวิจารณ์อคติจากการคัดเลือก'],
  ['replication_judge', 'ผู้ตัดสินการทำซ้ำผลวิจัย'],
  ['evidence_synthesizer', 'นักสังเคราะห์หลักฐาน'],
  ['exploratory_verdict_judge', 'ผู้พิพากษาข้อสรุปเชิงสำรวจ'],
];
const PHASES = [
  'การประเมินแบบอำพราง',
  'การตรวจสอบข้อมูล',
  'การวิเคราะห์เชิงปริมาณ',
  'การโต้แย้งเพื่อท้าทายข้อสรุป',
  'การทำซ้ำผลวิจัย',
  'การปรับแก้การทดสอบพหุคูณ',
  'การวิเคราะห์กลไกเชิงสาเหตุ',
  'การประเมินความเสี่ยง',
  'การหาข้อยุติร่วม',
  'บทสรุปขั้นสุดท้าย',
];

const html = read('live.html');
const css = read('live.css');
const js = read('live.js');
const H = norm(html);
const C = norm(css);
const J = norm(js);

// ---------------------------------------------------------------------------
// 1. live.html — structure, theme boot, hooks, exact Thai copy
// ---------------------------------------------------------------------------
check('live.html is a Thai document, light by default',
  /<html[^>]*lang="th"[^>]*data-theme="light"/.test(H));
check('title names DeepSeek Live', /<title>[^<]*DeepSeek Live/.test(H));
check('meta description present', /<meta[^>]*name="description"/.test(H));
check('viewport meta present', /<meta[^>]*name="viewport"/.test(H));
check('skip link to #current present', /class="skip-link"[^>]*href="#current"/.test(H));
check('inline head theme boot reads lottery_theme before </head>',
  H.indexOf("localStorage.getItem('lottery_theme')") > 0
  && H.indexOf("localStorage.getItem('lottery_theme')") < H.indexOf('</head>'));
check('inline head theme boot maps the value to data-theme',
  /dataset\.theme\s*=\s*d\s*\?\s*'dark'\s*:\s*'light'/.test(H));
check('live.css is linked', /<link[^>]*href="live\.css(\?[^"]*)?"[^>]*>/.test(H));
check('Live page does not load old debate.css', !/debate\.css/.test(H));
check('Live page does not load old debate.js', !/debate\.js/.test(H));
check('live.js is the page script', /<script[^>]*src="live\.js(\?[^"]*)?"[^>]*><\/script>/.test(H));
check('page has no embedded sample snapshot', !H.includes('__LIVE_SNAPSHOT__'));
check('page has no inline <style> block', !H.includes('<style'));
check('page has no inline style attributes', !/ style="/.test(H));

const IDS = ['connection', 'date', 'latest', 'model', 'status', 'current', 'description',
  'stages', 'events', 'live-feed', 'live-feed-title', 'debate-body', 'omega', 'theme-toggle',
  'theme-toggle-label'];
for (const id of IDS) {
  check('live.html has #' + id, H.includes('id="' + id + '"'));
}
check('live.html keeps heading ids', ['stages-title', 'events-title', 'omega-title'].
  every(id => H.includes('id="' + id + '"')));
check('live-feed is a labelled section', /<section id="live-feed"[^>]*aria-labelledby="live-feed-title"/.test(H));
check('live-feed title is AI Council · AI Debate',
  /<h2 id="live-feed-title">AI Council · AI Debate<\/h2>/.test(H));
check('theme toggle is a real button with aria-pressed',
  /<button id="theme-toggle"[^>]*type="button"[^>]*aria-pressed="false"/.test(H));
check('connection badge has data-state', /<span id="connection"[^>]*data-state=/.test(H));
check('date input is type=date', /<input id="date"[^>]*type="date"/.test(H));

const COPY = [
  'LLM GOD V10 · CONTROL ROOM',
  'DeepSeek Live',
  'ห้องควบคุมรอบปัจจุบัน',
  'โมเดล', 'สถานะ', 'อัปเดตล่าสุด', 'งวดวันที่', 'การเชื่อมต่อ',
  'PIPELINE', 'ขั้นตอนการทำงาน', 'analyse · propose · critique · select',
  'LIVE FEED', 'AI Council · AI Debate',
  'อัปเดตอัตโนมัติทุก 2 วินาที · 20 บทบาท · 10 รอบ',
  '4 ขั้นตอนด้านบนใช้ทำนายรายงวด ส่วนการอภิปราย 20 บทบาท 10 รอบเริ่มเมื่อสั่งวิจัย OMEGA แบบออนไลน์เท่านั้น',
  'ผลโหวตนี้ประเมินว่าโมเดลทำได้ดีกว่าการสุ่มหรือไม่ ใช้ข้อมูลจำลองและโมเดลเดียวกันทุกบทบาท ไม่มีผลต่อเลขทำนาย',
  'TIMELINE', 'เหตุการณ์', 'OMEGA', 'ผลวิจัย OMEGA',
  'Council', 'Dream', 'Lab',
  'บทบาท', 'รอบ', 'การเรียก', 'โทเค็น', 'เสร็จสิ้น', 'สถานการณ์จำลอง', 'สมมติฐาน',
  'LIVE TELEMETRY', 'ข้อมูลจะอัปเดตอัตโนมัติ',
];
for (const text of COPY) {
  check('copy kept verbatim: ' + text.slice(0, 40), H.includes(text));
}

const OMEGA_KEYS = ['council.roles', 'council.rounds', 'council.calls', 'council.tokens',
  'council.completed', 'dream.worlds', 'lab.tested'];
check('exactly 7 dd[data-omega] cells', (H.match(/data-omega="/g) || []).length === 7,
  'count=' + (H.match(/data-omega="/g) || []).length);
for (const key of OMEGA_KEYS) {
  check('dd[data-omega] ' + key, H.includes('data-omega="' + key + '"'));
}

// ---------------------------------------------------------------------------
// 2. live.css — Ledger tokens, both themes, gates, responsive, a11y
// ---------------------------------------------------------------------------
check('old debate.css and debate.js are removed from static/',
  !exists('debate.css') && !exists('debate.js'));
check('light token block declares data-theme="light"', C.includes('[data-theme="light"]'));
check('dark token block declares data-theme="dark"', C.includes('[data-theme="dark"]'));
check('light --bg is Ledger #f4f6f8', C.includes('--bg: #f4f6f8;'));
check('dark --bg is Ledger #0c1014', C.includes('--bg: #0c1014;'));
check('light --accent is Ledger brass #b45309', C.includes('--accent: #b45309;'));
check('dark --accent is Ledger brass #f0a868', C.includes('--accent: #f0a868;'));
for (const token of ['--surface', '--surface-2', '--fg', '--fg-2', '--muted', '--border',
  '--border-soft', '--success', '--success-soft', '--danger', '--danger-soft', '--warn',
  '--warn-soft', '--font-body', '--font-mono', '--radius-xl', '--tap', '--shadow-card']) {
  check('token defined: ' + token, C.includes(token + ':'));
}
check('Ledger fonts are IBM Plex Sans Thai / IBM Plex Mono',
  /--font-body: "IBM Plex Sans Thai"/.test(C) && /--font-mono: "IBM Plex Mono"/.test(C));
check('radius scale stays at Ledger 10px', C.includes('--radius-xl: 10px;'));
check('44px touch floor token present', C.includes('--tap: 44px;'));

const FORBIDDEN_CSS = [
  ['no backdrop-filter rules', /backdrop-filter\s*:/],
  ['no filter: blur(...) rules', /filter\s*:\s*[^;]*blur\(/],
  ['no infinite animation', /animation[^;]*\binfinite\b/],
  ['no @keyframes', /@keyframes\b/],
  ['no will-change', /will-change\s*:/],
  ['no old cyan #37e6ff', /#37e6ff/i],
  ['no old violet #9a6bff', /#9a6bff/i],
  ['no old background #050914', /#050914/i],
];
for (const [label, re] of FORBIDDEN_CSS) {
  check(label, !re.test(C), 'matched ' + (C.match(re) || [''])[0]);
}
check('reduced motion disables animation/transition', /@media \(prefers-reduced-motion: reduce\)/.test(C));
for (const bp of [1024, 1179, 768, 760, 640, 560]) {
  check('responsive breakpoint max-width:' + bp + 'px',
    new RegExp('@media \\(max-width: ' + bp + 'px\\)').test(C));
}
for (const cls of ['.lf ', '.lf-head', '.lf-state', '.lf-progress', '.lf-council', '.lf-rounds',
  '.lf-round', '.lf-phase', '.lf-phase-tag', '.lf-phase-name', '.lf-tally', '.lf-count',
  '.lf-roles', '.lf-role', '.lf-empty', '.lf-empty-title', '.lf-empty-text', '.vote-chip',
  '.vote-chip--support', '.vote-chip--reject', '.vote-chip--abstain', '.vote-chip--waiting']) {
  check('live.css styles ' + cls.trim(), C.includes(cls.trim() + ' ') || C.includes(cls.trim() + '{')
    || C.includes(cls.trim() + ',') || C.includes(cls.trim() + ':'));
}
check('round buttons have a 44px min-height via --tap', /\.lf-round\s*\{[^}]*min-height:\s*var\(--tap\)/.test(C));
check('role grid declares columns', /\.lf-roles\s*\{[^}]*grid-template-columns/.test(C));
check('dark theme has a complete own surface/fg/accent set',
  /\[data-theme="dark"\]\s*\{[\s\S]*?--surface:/.test(C)
  && /\[data-theme="dark"\]\s*\{[\s\S]*?--fg:/.test(C));

// ---------------------------------------------------------------------------
// 3. live.js — data contract, guarded writes, poll, theme, hooks
// ---------------------------------------------------------------------------
check('live.js is one strict IIFE', /\n\(function \(\) \{\n\s*'use strict';/.test(J)
  && /}\)\(\);\s*$/.test(J));
check('API path is /api/llm-god/live', J.includes("'/api/llm-god/live'"));
check('POLL_MS is exactly 2000', /var POLL_MS = 2000;/.test(J));
check('one poll setInterval only', (J.match(/setInterval/g) || []).length === 1);
check('setInterval calls load(false)', /setInterval\(function \(\) \{ load\(false\); \}, POLL_MS\)/.test(J));
check('polling stops when document.hidden', J.includes('document.hidden') && J.includes("addEventListener('visibilitychange'"));
check('fetch uses AbortController + no-store', J.includes('new AbortController()') && J.includes("cache: 'no-store'"));
check('fetch URL accepts a date query', /url = API \+ \(requested \? '\?date=' \+ encodeURIComponent\(requested\) : ''\)/.test(J));
check('date change refetches and rewrites the URL', J.includes('load(true);') && J.includes("url.searchParams.set('date', date)"));
check('connection badge states cover connecting/done/failed',
  J.includes('กำลังเชื่อมต่อ...') && J.includes('เชื่อมต่อแล้ว') && J.includes('ขาดการเชื่อมต่อ')
  && J.includes("setConnection('เชื่อมต่อแล้ว', 'done')") && J.includes("setConnection('ขาดการเชื่อมต่อ', 'failed')"));
check('connection badge does not flicker on silent polls', J.includes('if (force || !hasData) setConnection'));
check('theme key is lottery_theme', J.includes("var THEME_KEY = 'lottery_theme';"));
check('theme toggle button is wired', J.includes("themeToggle: $('theme-toggle')") && J.includes('applyTheme(currentTheme()'));
check('theme toggle updates aria-pressed and label', J.includes("setAttr(refs.themeToggle, 'aria-pressed'") && J.includes('เปลี่ยนเป็นธีมมืด'));
check('no window.renderDebate global assignment (old API removed)', !/window\.renderDebate\s*=/.test(J));
check('no __LIVE_SNAPSHOT__ / forceEmpty leftovers', !J.includes('__LIVE_SNAPSHOT__') && !J.includes('forceEmpty'));
check('no innerHTML writes', !J.includes('innerHTML'));
check('no requestAnimationFrame loop', !J.includes('requestAnimationFrame'));
check('no will-change', !J.includes('will-change'));

check('ROUND_COUNT is 10', /var ROUND_COUNT = 10;/.test(J));
check('ROLE_COUNT derives from ROLES', /var ROLE_COUNT = ROLES\.length;/.test(J));
for (const [id, label] of ROLES) {
  check('role id present: ' + id, J.includes("'" + id + "'"));
  check('role label present: ' + label, J.includes("'" + label + "'"));
}
for (const phase of PHASES) {
  check('phase present: ' + phase, J.includes("'" + phase + "'"));
}
for (const [token, label] of [['support', 'สนับสนุน'], ['reject', 'คัดค้าน'],
  ['abstain', 'งดออกเสียง'], ['waiting', 'รอเสียง']]) {
  check('vote label ' + label, J.includes("label: '" + label + "'"));
  check('vote chip class .vote-chip--' + token, J.includes("vote-chip vote-chip--" + token));
}
check('tally uses the four labels', J.includes("['support', 'สนับสนุน'") && J.includes("['waiting', 'รอเสียง'"));
check('empty state copy present', J.includes("EMPTY_TITLE = 'ยังไม่มีข้อมูลการโต้วาที'")
  && J.includes('เมื่อ AI Council ส่งเสียงในแต่ละรอบ ข้อมูลการอภิปรายจะแสดงที่นี่'));

check('round buttons carry data-round and aria-pressed',
  J.includes("setAttribute('data-round'") && J.includes("setAttribute('aria-pressed'"));
check('role cards carry data-role and data-vote',
  J.includes("setAttribute('data-role'") && J.includes("setAttribute('data-vote'"));
check('council stat cells carry data-lf', J.includes("setAttribute('data-lf'"));
check('omega cells read dd[data-omega]', J.includes("querySelectorAll('dd[data-omega]')"));
check('round group is labelled', J.includes("setAttribute('aria-label', 'เลือกรอบการอภิปราย')"));
check('role list is labelled', J.includes("setAttribute('aria-label', 'สถานะรายบทบาท')"));
check('phase tag is two-digit round number', J.includes("'เฟสของรอบ ' + String(state.selected + 1).padStart(2, '0')"));
check('state line switches complete/incomplete',
  J.includes("complete ? 'จบแล้ว · ผลที่บันทึกไว้' : 'ยังไม่สมบูรณ์'"));
check('progress line format kept',
  J.includes("'คำตอบ ' + totals.cast + ' / ' + TOTAL_VOTES + ' · รอบ ' + totals.fullRounds + ' / ' + ROUND_COUNT"));
check('default selection = first incomplete round else round 10',
  J.includes('data.findIndex(function (row) { return row.indexOf(\'waiting\') >= 0; })')
  && J.includes('return index < 0 ? ROUND_COUNT - 1 : index;'));
check('clicking a round updates in place', J.includes('function selectRound(index)') && J.includes('updateDebate(st, st.data, debateView.council, index)'));

check('guarded text writer exists', J.includes('function setText(node, value)') && J.includes('if (node.textContent !== text)'));
check('guarded attribute writer exists', J.includes('function setAttr(node, name, value)') && J.includes('if (node.getAttribute(name) !== value)'));
check('render short-circuits an unchanged snapshot', J.includes('if (lastSig === sig && !opts.force) return false;'));
check('latest timestamp only moves on change', J.includes('if (moved) setText(refs.latest'));
check('stage cards are reused, not rebuilt every poll', J.includes('while (box.children.length > stages.length) box.removeChild'));
check('event rows are reused, not rebuilt every poll', J.includes('while (box.children.length > items.length) box.removeChild'));
check('debate cards are reused once built', J.includes("debateView && debateView.mode === 'data' && debateView.body === body && body.contains(debateView.root)"));
check('poll signature comparison exists', J.includes('if (debateView.sig === sig) return;'));
check('hero wording logic kept', J.includes('function hero(stages, status, statusLabel)') && J.includes('เสร็จสิ้น'));
check('stage labels/descriptions kept', J.includes("var STAGE_ACTION =") && J.includes('ตรวจสอบรูปแบบและสถิติจากผลการออกรางวัลย้อนหลัง'));

// ---------------------------------------------------------------------------

console.log('\n' + passed + ' checks passed, ' + failures.length + ' failed');
if (failures.length) {
  console.log('FAILED: ' + failures.join(' | '));
  process.exitCode = 1;
}
