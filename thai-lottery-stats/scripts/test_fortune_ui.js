// Top #5 — Fortune (หมอดู) layer static contract test (no network, no writes).
// Run with: node scripts/test_fortune_ui.js
// Covers static/live.html (#fortune section, ids, copy, asset tokens), static/live.css
// (the appended .ft-* block: tokens, 44px targets, responsive rules, performance gates)
// and static/live.js (renderFortune wiring after the swarm load, story/stat lenses,
// permanent evidence strip, ticket drawer, guarded writes, no html sinks).
// Prints OK:/FAIL: lines, a summary, exits 1 on failure.
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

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

// ---------------------------------------------------------------------------
// 1. File existence
// ---------------------------------------------------------------------------
for (const file of ['live.html', 'live.css', 'live.js']) {
  check('static/' + file + ' exists', exists(file));
}
check('scripts/test_fortune_ui.js exists', fs.existsSync(__filename));

const H = norm(read('live.html'));
const C = norm(read('live.css'));
const J = norm(read('live.js'));

// ---------------------------------------------------------------------------
// 2. live.html — #fortune section, ids, copy, structure, asset tokens
// ---------------------------------------------------------------------------
check('fortune is a labelled panel section',
  /<section id="fortune"[^>]*class="panel"[^>]*aria-labelledby="fortune-title"/.test(H));
check('fortune eyebrow reads คำทำนายหมอดู · FORTUNE READING',
  H.includes('คำทำนายหมอดู · FORTUNE READING'));
check('fortune title heading is คำทำนายหมอดู',
  /<h2 id="fortune-title">คำทำนายหมอดู<\/h2>/.test(H));

const FORTUNE_IDS = ['fortune', 'fortune-title', 'fortune-toggle', 'fortune-reading',
  'fortune-evidence', 'fortune-tickets', 'fortune-ticket-detail', 'fortune-empty'];
for (const id of FORTUNE_IDS) {
  check('live.html has #' + id, H.includes('id="' + id + '"'));
}

check('fortune toggle is the exact button (btn, type, aria-pressed=false, aria-label, initial label)',
  /<button id="fortune-toggle" class="btn" type="button" aria-pressed="false" aria-label="สลับมุมมองหมอดู\/นักสถิติ">มุมนักสถิติ<\/button>/.test(H));
check('fortune toggle starts in story mode (aria-pressed=false, label names the view it switches to)',
  /id="fortune-toggle"[^>]*aria-pressed="false"[^>]*>มุมนักสถิติ</.test(H));
check('fortune label convention is documented in a comment',
  /toggle convention: the button label names the view a click switches TO/.test(H));
check('fortune mode badge starts at มุมหมอดู',
  /<span id="fortune-mode"[^>]*>มุมหมอดู<\/span>/.test(H));

check('#fortune-reading is an aria-live="polite" region',
  /<p id="fortune-reading"[^>]*aria-live="polite"/.test(H));
check('#fortune-reading exists as a <p> placeholder',
  /<p[^>]*id="fortune-reading"[^>]*><\/p>/.test(H));

check('evidence strip carries the fixed odds line verbatim',
  H.includes('หลักฐานติดเสมอ: 5 ชุด = 5/1,000,000 ต่องวด · 1 ชุด = 1/1,000,000'));
const evidenceTag = (H.match(/<[^>]*id="fortune-evidence"[^>]*>/) || [''])[0];
check('#fortune-evidence is a visible <p> (never starts hidden)',
  /^<p\b/.test(evidenceTag) && !/\bhidden\b/.test(evidenceTag), 'tag=' + evidenceTag);
check('evidence strip names 5/1,000,000 ต่องวด and 1/1,000,000', H.includes('5/1,000,000 ต่องวด') && H.includes('1/1,000,000'));

check('fortune empty state keeps the exact Thai copy',
  /<p id="fortune-empty"[^>]*>ยังไม่มีคำทำนายให้หมอดูอ่าน<\/p>/.test(H));
const emptyTag = (H.match(/<[^>]*id="fortune-empty"[^>]*>/) || [''])[0];
check('#fortune-empty starts visible (no hidden attribute)',
  /^<p\b/.test(emptyTag) && !/\bhidden\b/.test(emptyTag), 'tag=' + emptyTag);

const ticketsTag = (H.match(/<[^>]*id="fortune-tickets"[^>]*>/) || [''])[0];
check('#fortune-tickets is a hidden <div class="ft-tickets"> container',
  /^<div\b/.test(ticketsTag) && ticketsTag.includes('class="ft-tickets"') && /\bhidden\b/.test(ticketsTag),
  'tag=' + ticketsTag);
const detailTag = (H.match(/<[^>]*id="fortune-ticket-detail"[^>]*>/) || [''])[0];
check('#fortune-ticket-detail is a hidden <div class="ft-detail"> drawer',
  /^<div\b/.test(detailTag) && detailTag.includes('class="ft-detail"') && /\bhidden\b/.test(detailTag),
  'tag=' + detailTag);

// placement: directly after #super-swarm, still inside <main>
const swarmAt = H.indexOf('id="super-swarm"');
const fortuneAt = H.indexOf('id="fortune"');
const splitAt = H.indexOf('<div class="split">');
check('fortune section sits after #super-swarm', swarmAt > 0 && fortuneAt > swarmAt);
check('#super-swarm closes before #fortune starts', H.slice(swarmAt, fortuneAt).includes('</section>'));
check('#fortune closes before the .split grid starts',
  splitAt > fortuneAt && H.slice(fortuneAt, splitAt).includes('</section>'));
check('fortune lives inside <main>', H.indexOf('<main') < fortuneAt && fortuneAt < H.indexOf('</main>'));

// existing super-swarm hooks stay untouched
for (const id of ['sw-prior', 'ss-empty', 'sw-error', 'sw-selection', 'sw-teams',
  'sw-debate', 'sw-tests', 'sw-results', 'sw-results-body']) {
  check('existing super-swarm hook kept: #' + id, H.includes('id="' + id + '"'));
}
check('existing super-swarm empty/error copy kept',
  H.includes('ยังไม่มีข้อมูล Super Swarm') && H.includes('เชื่อมต่อ Super Swarm ไม่ได้'));

const labelledBy = [...H.matchAll(/aria-labelledby="([^"]+)"/g)].map(m => m[1]);
check('every aria-labelledby target exists',
  labelledBy.length > 0 && labelledBy.every(id => H.includes('id="' + id + '"')),
  'missing=' + labelledBy.filter(id => !H.includes('id="' + id + '"')).join(','));
check('no inline style attributes introduced', !/ style="/.test(H));
check('no inline <style> block', !H.includes('<style'));
check('no embedded snapshot placeholder', !H.includes('__LIVE_SNAPSHOT__'));

// asset tokens bumped by this slice
check('live.css cache token is fortune-20261225',
  /<link[^>]*href="live\.css\?v=fortune-20261225"[^>]*>/.test(H));
check('live.js cache token is fortune-20261225',
  /<script[^>]*src="live\.js\?v=fortune-20261225"[^>]*><\/script>/.test(H));
check('old swarm-20261223 token is gone from live.html', !H.includes('swarm-20261223'));
check('exactly two fortune-20261225 tokens (css + js)',
  (H.match(/\?v=fortune-20261225/g) || []).length === 2,
  'count=' + (H.match(/\?v=fortune-20261225/g) || []).length);

// ---------------------------------------------------------------------------
// 3. live.css — appended .ft-* block: tokens, gates, responsive, 44px targets
// ---------------------------------------------------------------------------
const marker = 'Fortune — หมอดู layer';
const ftStart = C.indexOf(marker);
check('live.css has the appended Fortune block', ftStart > 0);
const ssStart = C.indexOf('Super Swarm — 10 teams');
check('Fortune block is appended after the Super Swarm block',
  ssStart > 0 && ftStart > ssStart);
check('Fortune block is appended after the reduced-motion media query',
  ftStart > C.indexOf('prefers-reduced-motion: reduce'));
const FT = ftStart >= 0 ? C.slice(ftStart) : '';
check('Fortune block runs to the end of live.css', FT.trimEnd().endsWith('}'));

const escapeSel = sel => sel.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const hasSel = sel => new RegExp(escapeSel(sel) + '(?![a-z0-9_-])').test(FT);

const FT_CLASSES = ['.ft-head-meta', '.ft-reading', '.ft-note', '.ft-evidence', '.ft-empty',
  '.ft-tickets', '.ft-ticket', '.ft-detail', '.ft-detail-head', '.ft-detail-tag',
  '.ft-detail-number', '.ft-detail-odds', '.ft-detail-note', '.ft-detail-evidence'];
for (const cls of FT_CLASSES) {
  check('live.css .ft block styles ' + cls, hasSel(cls));
}
check('.ft block styles the toggle', hasSel('#fortune-toggle'));
check('.ft block styles the mode badge', hasSel('#fortune-mode'));
check('.ft block defines enough rules', (FT.match(/\.ft-[a-z-]+/g) || []).length >= 20,
  'count=' + (FT.match(/\.ft-[a-z-]+/g) || []).length);

check('.ft-tickets is a 5-column grid on desktop',
  /\.ft-tickets\s*\{[^}]*grid-template-columns:\s*repeat\(5,\s*minmax\(0,\s*1fr\)\)/.test(FT));
check('.ft-tickets falls back to 3 columns at 1024px',
  /@media \(max-width: 1024px\)\s*\{\s*\.ft-tickets\s*\{[^}]*grid-template-columns:\s*repeat\(3,\s*minmax\(0,\s*1fr\)\)/.test(FT));
check('.ft-tickets falls back to 2 columns at 640px',
  /@media \(max-width: 640px\)\s*\{\s*\.ft-tickets\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(FT));
check('ticket buttons carry a 44px touch target (min-height: var(--tap))',
  /\.ft-ticket\s*\{[^}]*min-height:\s*var\(--tap\)/.test(FT));
check('toggle button carries a 44px touch target (min-height: var(--tap))',
  /#fortune-toggle\s*\{[^}]*min-height:\s*var\(--tap\)/.test(FT));
check('pressed/expanded ticket state is styled',
  /\.ft-ticket\[aria-expanded="true"\]\s*\{[^}]*background:\s*var\(--accent\)/.test(FT));
check('toggle pressed state is styled',
  /#fortune-toggle\[aria-pressed="true"\]\s*\{[^}]*background:\s*var\(--accent\)/.test(FT));
check('evidence strip has a fixed left rule',
  /\.ft-evidence\s*\{[^}]*border-left:\s*3px solid var\(--accent\)/.test(FT));
check('empty state is muted and dashed',
  /\.ft-empty\s*\{[^}]*border:\s*1px dashed var\(--border-strong\)[^}]*color:\s*var\(--muted\)/.test(FT));

const FT_FORBIDDEN = [
  ['no backdrop-filter in .ft block', /backdrop-filter\s*:/],
  ['no filter: blur() in .ft block', /filter\s*:\s*[^;]*blur\(/],
  ['no animation: in .ft block', /animation\s*:/],
  ['no infinite keyword in .ft block', /\binfinite\b/],
  ['no @keyframes in .ft block', /@keyframes\b/],
  ['no will-change in .ft block', /will-change\s*:/],
];
for (const [label, re] of FT_FORBIDDEN) {
  check(label, !re.test(FT), 'matched ' + (FT.match(re) || [''])[0]);
}
const hexMatch = FT.match(/#[0-9a-fA-F]{3,8}\b/);
check('.ft block uses theme tokens only (no raw hex colours)', !hexMatch, 'matched ' + (hexMatch || [''])[0]);
check('.ft block resolves colours through var(--…)', (FT.match(/var\(--/g) || []).length >= 40,
  'count=' + (FT.match(/var\(--/g) || []).length);
const usedTokens = [...new Set([...FT.matchAll(/var\((--[a-z0-9-]+)\)/g)].map(m => m[1]))];
const missingTokens = usedTokens.filter(t => !C.includes(t + ':'));
check('every token used by the .ft block is defined in live.css',
  usedTokens.length >= 15 && missingTokens.length === 0, 'missing=' + missingTokens.join(','));
check('.ft block avoids fixed pixel widths (390px safety)', !/[^-]width:\s*\d+px/.test(FT),
  'matched ' + ((FT.match(/[^-]width:\s*\d+px/) || [''])[0]));
check('.ft block keeps min-width: 0 on layout boxes', (FT.match(/min-width:\s*0;/g) || []).length >= 12,
  'count=' + (FT.match(/min-width:\s*0;/g) || []).length);
check('.ft block keeps wrap safety on text (overflow-wrap: anywhere)', (FT.match(/overflow-wrap:\s*anywhere;/g) || []).length >= 10,
  'count=' + (FT.match(/overflow-wrap:\s*anywhere;/g) || []).length);
check('both themes exist so .ft tokens flip with data-theme',
  C.includes('[data-theme="light"]') && C.includes('[data-theme="dark"]'));

// ---------------------------------------------------------------------------
// 4. live.js — renderFortune wiring, lenses, permanent evidence, drawer, guards
// ---------------------------------------------------------------------------
check('live.js is still one strict IIFE',
  /\n\(function \(\) \{\n\s*'use strict';/.test(J) && /\}\)\(\);\s*$/.test(J));
check('live.js has a single IIFE wrapper', (J.match(/^\(function \(\) \{/gm) || []).length === 1);
check('live.js parses as a script', (() => {
  try { new vm.Script(J); return true; } catch (e) { return false; }
})());

check('live.js reads the already-fetched /api/super-swarm/live payload',
  J.includes("var SW_API = '/api/super-swarm/live';") && J.includes('/api/super-swarm/live'));
check('renderFortune function exists', J.includes('function renderFortune(raw)'));

const swarmCallAt = J.indexOf('renderSwarm(data);\n      renderFortune(data);');
check('renderFortune(data) is called from the same place as renderSwarm(data) (after the swarm load/render)',
  swarmCallAt > 0, 'missing adjacent call');
check('renderFortune(data) sits after renderSwarm(data) inside loadSwarm',
  J.indexOf('renderFortune(data);') > J.indexOf('renderSwarm(data);') && J.indexOf('renderSwarm(data);') > 0);

const FT_START = J.indexOf('/* ---- fortune');
const FT_END = J.indexOf('/* ---- top-level render');
check('live.js has the fortune section block', FT_START > 0 && FT_END > FT_START);
const FJ = FT_START >= 0 && FT_END > FT_START ? J.slice(FT_START, FT_END) : '';

check('fortune block does not fetch (re-renders from the cached payload)',
  FJ.length > 0 && !/\bfetch\s*\(/.test(FJ));
check('fortune block uses createElement/textContent via swNode + document.createElement',
  FJ.includes("document.createElement('button')") && FJ.includes('swNode('));
check('fortune block builds detached nodes (DocumentFragment) before replaceChildren',
  FJ.includes('document.createDocumentFragment()') && J.includes('refs.fortuneTickets.replaceChildren(buildFortuneTickets(numbers))'));

const HTML_SINKS = /innerHTML|outerHTML|insertAdjacentHTML|document\.write/;
check('no untrusted html sinks in the fortune block', !HTML_SINKS.test(FJ),
  'matched ' + (FJ.match(HTML_SINKS) || [''])[0]);
check('no html sinks anywhere in live.js', !HTML_SINKS.test(J));

check('fortune refs are wired to the section ids',
  J.includes("fortuneModeBadge: $('fortune-mode')") && J.includes("fortuneToggle: $('fortune-toggle')")
  && J.includes("fortuneReading: $('fortune-reading')") && J.includes("fortuneEvidence: $('fortune-evidence')")
  && J.includes("fortuneTickets: $('fortune-tickets')") && J.includes("fortuneDetail: $('fortune-ticket-detail')")
  && J.includes("fortuneEmpty: $('fortune-empty')"));

check('empty copy constant matches the html empty state',
  J.includes("var FORTUNE_EMPTY = 'ยังไม่มีคำทำนายให้หมอดูอ่าน';"));
check('empty state shows when no selection / no numbers',
  J.includes('if (!hasSelection)') && J.includes('setHidden(refs.fortuneEmpty, false)')
  && J.includes('setHidden(refs.fortuneTickets, true)'));
check('tickets are revealed when a selection arrives',
  J.includes('setHidden(refs.fortuneTickets, false)') && J.includes('setHidden(refs.fortuneEmpty, true)'));

// toggle: two lenses, cache-busted label convention
check('toggle flips fortuneMode story <-> stat from the cached payload without refetching',
  J.includes("fortuneMode = fortuneMode === 'stat' ? 'story' : 'stat';")
  && J.includes('renderFortune(); /* cached payload: switch lens without refetching */'));
check('toggle reflects mode in aria-pressed (false story / true stat)',
  J.includes("setAttr(refs.fortuneToggle, 'aria-pressed', mode === 'stat' ? 'true' : 'false')"));
check('toggle label names the view it switches to (มุมนักสถิติ / มุมหมอดู)',
  J.includes("var FORTUNE_TOGGLE_LABEL = { story: 'มุมนักสถิติ', stat: 'มุมหมอดู' };"));
check('mode badge names the active view',
  J.includes("var FORTUNE_MODE_LABEL = { story: 'มุมหมอดู', stat: 'มุมนักสถิติ' };"));
check('toggle wiring exists', /if \(refs\.fortuneToggle\) \{\s*refs\.fortuneToggle\.addEventListener\('click'/.test(J));

// story reading carries its evidence
const storyFn = (FJ.match(/function fortuneStoryText\(data, selection, numbers\) \{[\s\S]*?\n  \}/) || [''])[0];
check('story-mode reading function exists', storyFn.length > 0);
check('story reading quotes the target date', storyFn.includes('data.target_date'));
check('story reading quotes the locked numbers', storyFn.includes("numbers.join(' · ')"));
check('story reading quotes the fixed odds line', storyFn.includes('1/1,000,000') && storyFn.includes('5/1,000,000 ต่องวด'));
check('story reading states the odds-equality caveat',
  storyFn.includes('ตัวเลขทุกชุดมีโอกาสเท่ากันภายใต้สมมติฐานการออกรางวัลแบบสุ่ม'));
check('story source line exists', J.includes("random_control: 'ชุดสุ่มควบคุม — ยังไม่มีสูตรผ่านเกณฑ์'"));
check('story reading uses the random_control source line',
  storyFn.includes('FORTUNE_SOURCE_LINE[selection.source]'));
check('control arm copy is plain: ชุดสุ่มควบคุม — ยังไม่มีสูตรผ่านเกณฑ์',
  J.includes('ชุดสุ่มควบคุม — ยังไม่มีสูตรผ่านเกณฑ์') && J.includes('ชุดสุ่มควบคุม'));

// stat reading is plain evidence, no mystical words
const statFn = (FJ.match(/function fortuneStatText\(data, selection, numbers\) \{[\s\S]*?\n  \}/) || [''])[0];
check('stat-mode reading function exists', statFn.length > 0);
check('stat reading lists the tests summary line', statFn.includes('fortuneTestsLine(tests)'));
check('stat reading quotes the locked numbers and source', statFn.includes("numbers.join(' · ')")
  && statFn.includes('fortuneSourceText(selection.source)'));
check('stat reading carries the fixed odds without mystical words',
  statFn.includes('5/1,000,000 ต่องวด'));
check('stat reading has no mystical words (คำทำนาย / หมอดู / ทำนาย / ดวง / ลาง)',
  !/(คำทำนาย|หมอดู|ทำนาย|ดวง|ลาง|เซียมซี)/.test(statFn), 'matched ' + ((statFn.match(/(คำทำนาย|หมอดู|ทำนาย|ดวง|ลาง|เซียมซี)/) || [''])[0]));

// evidence strip: permanent, never hidden by the mode switch
check('evidence base constant matches the html strip',
  J.includes("var FORTUNE_EVIDENCE_BASE = 'หลักฐานติดเสมอ: 5 ชุด = 5/1,000,000 ต่องวด · 1 ชุด = 1/1,000,000';"));
check('evidence text adds the walk-forward line from T-walkforward or —',
  J.includes("fortuneTestSummary(tests, 'T-walkforward') || '—'") && J.includes("'walk-forward: '"));
check('evidence text adds the negative-control verdict from T-controls or —',
  J.includes("fortuneTestSummary(tests, 'T-controls') || '—'") && J.includes("'negative control: '"));
check('evidence text adds source and locked_at',
  J.includes("'source: ' + fortuneSourceText(selection.source)") && J.includes("'locked_at: '"));
check('evidence text names the no-selection state', J.includes('ยังไม่มีชุดเลขที่ล็อก'));
check('evidence strip is rewritten on every render', J.includes('setText(refs.fortuneEvidence, evidence);'));
check('evidence strip is never hidden by the toggle or render',
  !J.includes('setHidden(refs.fortuneEvidence') && !J.includes('fortuneEvidence.hidden')
  && !/refs\.fortuneEvidence[^;\n]*hidden/.test(J));
check('evidence strip is not display-toggled by mode', !/fortune-evidence[^\n]*hidden/.test(J));
check('evidence strip is visible and intact in the html', evidenceTag.length > 0 && !/\bhidden\b/.test(evidenceTag));

// ticket buttons + detail drawer
check('ticket buttons expose dataset.fortuneNumber', J.includes('button.dataset.fortuneNumber = value;'));
check('ticket lookup uses [data-fortune-number]', J.includes("querySelectorAll('[data-fortune-number]')"));
check('ticket button text is exactly the six digits', J.includes('button.textContent = value;'));
check('ticket button is type=button with aria-expanded + aria-controls',
  FJ.includes("button.type = 'button'") && J.includes("button.setAttribute('aria-expanded', 'false')")
  && J.includes("button.setAttribute('aria-controls', 'fortune-ticket-detail')"));
check('ticket buttons are built as <button class="ft-ticket">', J.includes("button.className = 'ft-ticket'"));
check('clicking a ticket toggles the detail drawer',
  FJ.includes('function toggleFortuneTicket(value)') && FJ.includes("button.addEventListener('click', function () { toggleFortuneTicket(value); })"));
check('detail drawer shows the ticket number', J.includes("swNode('strong', 'ft-detail-number', number)"));
check('detail drawer shows โอกาสตรงรางวัลที่ 1 = 1/1,000,000',
  J.includes("swNode('p', 'ft-detail-odds', 'โอกาสตรงรางวัลที่ 1 = 1/1,000,000')"));
check('detail drawer shows the odds-equality note',
  J.includes("swNode('p', 'ft-detail-note', 'ตัวเลขทุกชุดมีโอกาสเท่ากันภายใต้สมมติฐานการออกรางวัลแบบสุ่ม')"));
check('detail drawer carries the evidence line',
  J.includes("swNode('p', 'ft-detail-evidence', evidence)"));
check('detail drawer opens with aria-expanded=true / hidden=false and closes back',
  J.includes("setAttr(buttons[i], 'aria-expanded', buttons[i].dataset.fortuneNumber === fortuneOpen ? 'true' : 'false')")
  && J.includes('setHidden(refs.fortuneDetail, false)') && J.includes('setHidden(refs.fortuneDetail, true)'));

// guarded writes
check('unchanged fortune payload/mode short-circuits all DOM writes',
  J.includes('if (fortuneSig === sig) return;'));
check('fortune signature covers payload-derived text and mode',
  /var sig = JSON\.stringify\(\[hasSelection, numbers, reading, evidence, mode\]\);/.test(J));
check('fortune signature is assigned before writing', J.indexOf('fortuneSig = sig;') > J.indexOf('if (fortuneSig === sig) return;'));
check('renderFortune runs inside the same loadSwarm as renderSwarm (no extra poll timer)',
  (J.match(/setInterval/g) || []).length === 1);
check('fortune writes go through the guarded setText/setAttr/setHidden writers',
  FJ.includes('setText(refs.fortuneReading, reading)') && FJ.includes("setAttr(refs.fortuneToggle, 'aria-pressed'")
  && FJ.includes('setHidden(refs.fortuneDetail, false)'));
check('no window.renderFortune global', !/window\.renderFortune\s*=/.test(J));

// ---------------------------------------------------------------------------

console.log('\n' + passed + ' checks passed, ' + failures.length + ' failed');
if (failures.length) {
  console.log('FAILED: ' + failures.join(' | '));
  process.exitCode = 1;
}
