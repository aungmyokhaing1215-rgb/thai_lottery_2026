// Super Swarm Live Feed slice — static contract test (no network, no writes).
// Run with: node scripts/test_super_swarm_ui.js
// Covers static/live.html (Super Swarm section + existing hooks), static/live.css (the
// appended .ss-* block, theme tokens, performance gates, responsive rules) and
// static/live.js (fetch/render wiring, status/vote/source copy, guarded writes,
// staleness guards, 2 s poll untouched). Prints OK:/FAIL: lines, a summary, exits 1 on failure.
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
check('scripts/test_super_swarm_ui.js exists', fs.existsSync(__filename));

const html = read('live.html');
const css = read('live.css');
const js = read('live.js');
const H = norm(html);
const C = norm(css);
const J = norm(js);

// ---------------------------------------------------------------------------
// 2. live.html — Super Swarm section, ids, copy, structure, version bump
// ---------------------------------------------------------------------------
check('super-swarm is a labelled panel section',
  /<section id="super-swarm"[^>]*class="panel"[^>]*aria-labelledby="super-swarm-title"/.test(H));
check('super-swarm title heading is Super Swarm',
  /<h2 id="super-swarm-title">Super Swarm<\/h2>/.test(H));
check('super-swarm eyebrow names 10 teams · 20 roles',
  H.includes('SUPER SWARM · 10 ทีม · 20 บทบาท'));

const SWARM_IDS = ['super-swarm', 'super-swarm-title', 'sw-prior', 'super-swarm-body',
  'ss-empty', 'sw-error', 'sw-selection', 'sw-teams', 'sw-debate', 'sw-tests',
  'sw-results', 'sw-results-title', 'sw-results-body'];
for (const id of SWARM_IDS) {
  check('live.html has #' + id, H.includes('id="' + id + '"'));
}

check('prior badge keeps the exact Thai copy',
  /<span id="sw-prior" class="badge" hidden>กำลังดูผลรอบก่อน<\/span>/.test(H));
check('swarm body is an aria-live region',
  /<div id="super-swarm-body" class="ss-body" aria-live="polite">/.test(H));
check('empty state keeps the exact Thai copy',
  /<p class="ss-empty" id="ss-empty">ยังไม่มีข้อมูล Super Swarm<\/p>/.test(H));
check('error line keeps the exact Thai copy and starts hidden',
  /<p class="ss-error" id="sw-error" hidden>เชื่อมต่อ Super Swarm ไม่ได้<\/p>/.test(H));
check('results section is labelled by sw-results-title and starts hidden',
  /<section id="sw-results"[^>]*aria-labelledby="sw-results-title"[^>]*hidden>/.test(H));
check('results title copy is ผลหลังงวดเทียบชุดสุ่ม',
  /<h3 id="sw-results-title">ผลหลังงวดเทียบชุดสุ่ม<\/h3>/.test(H));

const LAZY = [
  ['sw-selection', 'ss-selection', 'div'],
  ['sw-teams', 'ss-teams', 'div'],
  ['sw-debate', 'ss-debate', 'div'],
  ['sw-tests', 'ss-tests', 'ul'],
];
for (const [id, cls, tag] of LAZY) {
  check('#' + id + ' is a hidden <' + tag + ' class="' + cls + '">', H.includes('<' + tag + ' id="' + id + '" class="' + cls + '" hidden>'));
}
check('#sw-results-body is the results container',
  H.includes('<div id="sw-results-body" class="ss-results-body"></div>'));

const liveFeedAt = H.indexOf('id="live-feed"');
const swarmAt = H.indexOf('id="super-swarm"');
const splitAt = H.indexOf('<div class="split">');
check('super-swarm is placed after #live-feed', liveFeedAt > 0 && swarmAt > liveFeedAt);
check('#live-feed closes before #super-swarm starts',
  H.slice(liveFeedAt, swarmAt).includes('</section>'));
check('super-swarm closes before the .split grid starts',
  splitAt > swarmAt && H.slice(swarmAt, splitAt).includes('</section>'));
check('super-swarm lives inside <main>', H.indexOf('<main') < swarmAt && swarmAt < H.indexOf('</main>'));

const labelledBy = [...H.matchAll(/aria-labelledby="([^"]+)"/g)].map(m => m[1]);
check('every aria-labelledby target exists',
  labelledBy.length > 0 && labelledBy.every(id => H.includes('id="' + id + '"')),
  'missing=' + labelledBy.filter(id => !H.includes('id="' + id + '"')).join(','));
check('no inline style attributes introduced', !/ style="/.test(H));
check('no inline <style> block', !H.includes('<style'));
check('no embedded snapshot placeholder', !H.includes('__LIVE_SNAPSHOT__'));

// Asset token bumped to fortune-20261225 by the Top #5 หมอดู (fortune) layer slice;
// live.html gained #fortune, so both cache-bust tokens moved with it.
check('live.css cache token is fortune-20261225',
  /<link[^>]*href="live\.css\?v=fortune-20261225"[^>]*>/.test(H));
check('live.js cache token is fortune-20261225',
  /<script[^>]*src="live\.js\?v=fortune-20261225"[^>]*><\/script>/.test(H));
check('old ledger-20261223 / swarm-20261223 tokens are gone',
  !H.includes('ledger-20261223') && !H.includes('swarm-20261223'));
check('exactly two fortune-20261225 tokens (css + js)',
  (H.match(/\?v=fortune-20261225/g) || []).length === 2,
  'count=' + (H.match(/\?v=fortune-20261225/g) || []).length);

check('old hooks are still present',
  ['live-feed', 'debate-body', 'omega', 'stages', 'events', 'date', 'theme-toggle']
    .every(id => H.includes('id="' + id + '"')));
check('old data-omega cells untouched (7)', (H.match(/data-omega="/g) || []).length === 7);
check('omega title/group headings still present',
  ['omega-title', 'events-title', 'live-feed-title', 'stages-title'].every(id => H.includes('id="' + id + '"')));

// ---------------------------------------------------------------------------
// 3. live.css — appended .ss-* block: tokens, gates, responsive, semantics
// ---------------------------------------------------------------------------
const marker = 'Super Swarm — 10 teams';
const blockStart = C.indexOf(marker);
check('live.css has the appended Super Swarm block', blockStart > 0);
const SS = blockStart >= 0 ? C.slice(blockStart) : '';
check('the Super Swarm block is appended at the end of live.css',
  blockStart > C.indexOf('prefers-reduced-motion: reduce'));

const escapeSel = sel => sel.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const hasSel = sel => new RegExp(escapeSel(sel) + '(?![a-z0-9_-])').test(SS);

const SS_CLASSES = ['.ss-head-meta', '.ss-body', '.ss-empty', '.ss-error', '.ss-teams', '.ss-team',
  '.ss-team-head', '.ss-team-name', '.ss-status', '.ss-role-status', '.ss-test-status', '.ss-roles',
  '.ss-role', '.ss-role-head', '.ss-role-name', '.ss-role-summary', '.ss-debate', '.ss-round',
  '.ss-round-head', '.ss-round-no', '.ss-round-count', '.ss-votes', '.ss-vote', '.ss-vote-role',
  '.ss-vote-reason', '.ss-vote-code', '.ss-tests', '.ss-test', '.ss-test-id', '.ss-test-kind',
  '.ss-test-summary', '.ss-selection', '.ss-selection-grid', '.ss-selection-head',
  '.ss-selection-title', '.ss-source', '.ss-numbers', '.ss-number', '.ss-rationale',
  '.ss-selection-meta', '.ss-mono', '.ss-results', '.ss-results-body', '.ss-metrics', '.ss-metric',
  '.ss-metric-value'];
for (const cls of SS_CLASSES) {
  check('live.css .ss block styles ' + cls, hasSel(cls));
}
check('.ss block defines enough rules', (SS.match(/\.ss-[a-z-]+/g) || []).length >= 60,
  'count=' + (SS.match(/\.ss-[a-z-]+/g) || []).length);

check('team grid is 5 columns on desktop',
  /\.ss-teams\s*\{[^}]*grid-template-columns:\s*repeat\(5,\s*minmax\(0,\s*1fr\)\)/.test(SS));
check('team grid falls back to 2 columns at 1179px',
  /@media \(max-width: 1179px\)\s*\{\s*\.ss-teams\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(SS));
check('team grid falls back to 1 column at 767px',
  /@media \(max-width: 767px\)\s*\{\s*\.ss-teams\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/.test(SS));
check('debate grid is 2 columns on desktop',
  /\.ss-debate\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(SS));
check('round grid collapses at 760px',
  /@media \(max-width: 760px\)\s*\{\s*\.ss-debate\s*\{[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\)/.test(SS));
check('number grid collapses to 2 columns at 560px',
  /@media \(max-width: 560px\)\s*\{\s*\.ss-numbers\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(SS));
check('results grid falls back to 2 columns at 1024px',
  /@media \(max-width: 1024px\)\s*\{\s*\.ss-metrics\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(SS));
check('.ss-numbers is a 5-column grid on desktop',
  /\.ss-numbers\s*\{[^}]*grid-template-columns:\s*repeat\(5,\s*minmax\(0,\s*1fr\)\)/.test(SS));
check('.ss-metrics is a grid with columns declared',
  /\.ss-metrics\s*\{[^}]*grid-template-columns:/.test(SS));

check('empty state is muted', /\.ss-empty\s*\{[^}]*color:\s*var\(--muted\)/.test(SS));
check('prior badge uses the warning tokens',
  /#sw-prior\s*\{[^}]*background:\s*var\(--warn-soft\)[^}]*color:\s*var\(--warn-text\)/.test(SS));
check('ok status uses the success tokens',
  /\.ss-status\[data-status="ok"\][\s\S]{0,160}?background:\s*var\(--success-soft\)[\s\S]{0,80}?color:\s*var\(--success-text\)/.test(SS));
check('failed status uses the danger tokens',
  /\.ss-status\[data-status="failed"\][\s\S]{0,160}?background:\s*var\(--danger-soft\)[\s\S]{0,80}?color:\s*var\(--danger-text\)/.test(SS));
check('skipped status uses the warning tokens',
  /\.ss-status\[data-status="skipped"\][\s\S]{0,160}?background:\s*var\(--warn-soft\)[\s\S]{0,80}?color:\s*var\(--warn-text\)/.test(SS));
check('not_run/pending status is dashed muted',
  /\.ss-status\[data-status="not_run"\][\s\S]{0,400}?border-style:\s*dashed[\s\S]{0,120}?color:\s*var\(--muted\)/.test(SS));
check('support vote chip reuses success tokens',
  /\.ss-vote \.vote-chip--support\s*\{[^}]*var\(--success-soft\)/.test(SS));
check('reject vote chip reuses danger tokens',
  /\.ss-vote \.vote-chip--reject\s*\{[^}]*var\(--danger-soft\)/.test(SS));
check('abstain vote chip reuses warning tokens',
  /\.ss-vote \.vote-chip--abstain\s*\{[^}]*var\(--warn-soft\)/.test(SS));
check('selection numbers use accent tokens',
  /\.ss-number\s*\{[^}]*background:\s*var\(--accent-soft\)[^}]*color:\s*var\(--accent-ink\)/.test(SS));

const SS_FORBIDDEN = [
  ['no backdrop-filter in .ss block', /backdrop-filter\s*:/],
  ['no filter: blur() in .ss block', /filter\s*:\s*[^;]*blur\(/],
  ['no animation: in .ss block', /animation\s*:/],
  ['no infinite keyword in .ss block', /\binfinite\b/],
  ['no @keyframes in .ss block', /@keyframes\b/],
  ['no will-change in .ss block', /will-change\s*:/],
];
for (const [label, re] of SS_FORBIDDEN) {
  check(label, !re.test(SS), 'matched ' + (SS.match(re) || [''])[0]);
}
const hexMatch = SS.match(/#[0-9a-fA-F]{3,8}\b/);
check('.ss block uses theme tokens only (no raw hex colours)', !hexMatch, 'matched ' + (hexMatch || [''])[0]);
check('.ss block resolves colours through var(--…)',
  (SS.match(/var\(--/g) || []).length >= 60,
  'count=' + (SS.match(/var\(--/g) || []).length);
check('.ss block avoids fixed pixel widths (390px safety)', !/[^-]width:\s*\d+px/.test(SS),
  'matched ' + ((SS.match(/[^-]width:\s*\d+px/) || [''])[0]));
check('.ss block keeps min-width: 0 on layout boxes',
  (SS.match(/min-width:\s*0;/g) || []).length >= 20,
  'count=' + (SS.match(/min-width:\s*0;/g) || []).length);
check('.ss block keeps wrap safety on text', (SS.match(/overflow-wrap:\s*anywhere;/g) || []).length >= 15);

// ---------------------------------------------------------------------------
// 4. live.js — swarm API wiring, renderers, copy maps, guards
// ---------------------------------------------------------------------------
check('live.js is still one strict IIFE',
  /\n\(function \(\) \{\n\s*'use strict';/.test(J) && /}\)\(\);\s*$/.test(J));
check('live.js has a single IIFE wrapper', (J.match(/^\(function \(\) \{/gm) || []).length === 1);
check('live.js parses as a script', (() => {
  try { new vm.Script(J); return true; } catch (e) { return false; }
})());

check('SW_API points at /api/super-swarm/live', J.includes("var SW_API = '/api/super-swarm/live';"));
check('SW_RESULTS_API points at /api/super-swarm/results', J.includes("var SW_RESULTS_API = '/api/super-swarm/results';"));
check('live.js contains the live endpoint path', J.includes('/api/super-swarm/live'));
check('live.js contains the results endpoint path', J.includes('/api/super-swarm/results'));

check('super-swarm live fetch carries the ?date= param',
  J.includes("var url = SW_API + (requested ? '?date=' + encodeURIComponent(requested) : '');"));
check('live fetch still keeps its own ?date= param',
  /url = API \+ \(requested \? '\?date=' \+ encodeURIComponent\(requested\) : ''\)/.test(J));
check('loadSwarm(requested) is kicked from load after render(data)',
  J.indexOf('loadSwarm(requested);') > J.indexOf('render(data);')
  && J.indexOf('loadSwarm(requested);') > 0);
check('loadSwarmResults() is kicked from load after render(data)',
  J.indexOf('loadSwarmResults();') > J.indexOf('render(data);'));
check('swarm fetches are non-blocking (not awaited in load)',
  !J.includes('await loadSwarm(') && !J.includes('await loadSwarmResults('));
check('swarm fetch uses AbortController + no-store',
  /async function loadSwarm\(requested\)[\s\S]{0,260}?swController\.abort\(\)[\s\S]{0,260}?new AbortController\(\)/.test(J)
  && /loadSwarm[\s\S]{0,420}?cache: 'no-store'/.test(J));
check('live poll timing untouched (POLL_MS 2000, one setInterval, load(false))',
  /var POLL_MS = 2000;/.test(J)
  && (J.match(/setInterval/g) || []).length === 1
  && /setInterval\(function \(\) \{ load\(false\); \}, POLL_MS\)/.test(J));
check('date changes still refetch and rewrite the URL',
  J.includes('load(true);') && J.includes("url.searchParams.set('date', date)"));

check('renderer keeps the old staleness guard', J.includes('if (my !== seq || requested !== date) return;'));
check('swarm fetch has its own seq/date staleness guard',
  J.includes('if (my !== swSeq || requested !== date) return;'));
check('swarm results fetch has its own seq guard', J.includes('if (my !== swResultsSeq) return;'));

check('loadSwarm function exists', J.includes('async function loadSwarm(requested)'));
check('loadSwarmResults function exists', J.includes('async function loadSwarmResults()'));
check('renderSwarm function exists', J.includes('function renderSwarm(raw)'));
check('renderSwarmResults function exists', J.includes('function renderSwarmResults(raw)'));
check('showSwarmError function exists', J.includes('function showSwarmError()'));

check('swarm DOM is built with createElement + textContent',
  J.includes('function swNode(tag, cls, text)')
  && J.includes('document.createElement(tag)')
  && J.includes('node.textContent = String(text)'));
check('no untrusted html sinks in live.js',
  !/innerHTML|outerHTML|insertAdjacentHTML|document\.write/.test(J));
check('no requestAnimationFrame / will-change in live.js',
  !J.includes('requestAnimationFrame') && !J.includes('will-change'));

check('team blocks expose data-sw-team (dataset.swTeam)',
  J.includes('dataset.swTeam') || J.includes('data-sw-team'));
check('team card is an article built per team', J.includes("swNode('article', 'ss-team')"));
check('round blocks expose data-sw-round (dataset.swRound)',
  J.includes('dataset.swRound') || J.includes('data-sw-round'));
check('test rows expose data-sw-test (dataset.swTest)',
  J.includes('dataset.swTest') || J.includes('data-sw-test'));
check('selection numbers expose data-sw-number (dataset.swNumber)',
  J.includes('dataset.swNumber') || J.includes('data-sw-number'));
check('role rows carry data-sw-role', J.includes("'data-sw-role'"));
check('vote rows carry data-sw-vote', J.includes("'data-sw-vote'"));
check('result cells carry data-sw-result', J.includes("'data-sw-result'"));
check('status chips carry data-status', J.includes("chip.setAttribute('data-status'"));
check('swarm blocks avoid old debate selectors (data-role/data-round)',
  !/setAttribute\('data-role'/.test(J.slice(J.indexOf('/* ---- super swarm')))
  && !/setAttribute\('data-round'/.test(J.slice(J.indexOf('/* ---- super swarm'))));

check('status map covers ok/skipped/failed/not_run/pending',
  J.includes("ok: 'เสร็จ'") && J.includes("skipped: 'ข้าม'")
  && J.includes("failed: 'ล้มเหลว'") && J.includes("not_run: 'ยังไม่เริ่ม'")
  && J.includes("pending: 'รอ'"));
check('vote labels support/reject/abstain are Thai',
  J.includes("label: 'สนับสนุน'") && J.includes("label: 'คัดค้าน'") && J.includes("label: 'งดออกเสียง'"));
check('vote chips reuse .vote-chip semantic classes',
  J.includes('vote-chip vote-chip--support')
  && J.includes('vote-chip vote-chip--reject')
  && J.includes('vote-chip vote-chip--abstain'));
check('source labels for signal and random control',
  J.includes("signal: 'สัญญาณผ่านเกณฑ์'") && J.includes("random_control: 'ชุดสุ่มควบคุม'"));
check('empty copy constant', J.includes("var SW_EMPTY = 'ยังไม่มีข้อมูล Super Swarm';"));
check('error copy constant', J.includes("var SW_ERROR = 'เชื่อมต่อ Super Swarm ไม่ได้';"));
check('empty state is shown when teams are empty',
  J.includes('if (!teams.length)') && J.includes('setHidden(refs.swEmpty, false)'));
check('prior badge follows data.is_prior',
  J.includes('data.is_prior') && J.includes('setHidden(refs.swPrior, !('));
check('swarm error state toggles #sw-error',
  J.includes('setHidden(refs.swError, false)') && J.includes('setHidden(refs.swError, true)'));
check('swarm blocks are hidden while empty',
  ['refs.swTeams', 'refs.swDebate', 'refs.swTests', 'refs.swSelection']
    .every(ref => J.includes('setHidden(' + ref + ', true)')));
check('swarm blocks are revealed when data arrives',
  J.includes('setHidden(refs.swTeams, false);')
  && /setHidden\(refs\.swDebate, debate\.length === 0\)/.test(J)
  && J.includes('setHidden(refs.swSelection, false);')
  && /setHidden\(refs\.swTests, tests\.length === 0\)/.test(J));
check('unchanged swarm payload skips all DOM writes',
  /if \(swarmSig === sig\) \{\s*setHidden\(refs\.swError, true\);\s*return;/.test(J));
check('unchanged results payload skips all DOM writes', J.includes('if (swarmResultsSig === sig) return;'));
check('swarm guarded view reuses replaceChildren', J.includes('refs.swTeams.replaceChildren(buildSwarmTeams(teams))'));
check('selection lists all five numbers in order',
  J.includes('(Array.isArray(selection.numbers) ? selection.numbers : []).forEach'));
check('selection renders source, rationale, locked_at and fingerprint',
  J.includes('SW_SOURCE[selection.source]') && J.includes('selection.rationale')
  && J.includes('selection.locked_at') && J.includes('selection.data_fingerprint')
  && J.includes('.slice(0, 12)'));

for (const key of ['draws', 'ticket_hits', 'draw_hits', 'hit_rate', 'expected', 'ci95',
  'control_mean', 'pending', 'control_hit_draws']) {
  check('results cell key present: ' + key, J.includes("'" + key + "'"));
}
check('results block hidden when draws === 0', J.includes('draws <= 0') && J.includes('setHidden(refs.swResults, true)'));
check('results block shown when draws > 0', J.includes('setHidden(refs.swResults, false)'));
check('results fetch uses cache no-store', /fetch\(SW_RESULTS_API, \{ cache: 'no-store'/.test(J));
check('results controls read control.mean_draw_hits', J.includes('control.mean_draw_hits'));

// old renderer contract bits that must survive the slice
check('guarded writers still in use', J.includes('function setText(node, value)')
  && J.includes('function setAttr(node, name, value)') && J.includes('function setHidden(node, hide)'));
check('old render short-circuit intact', J.includes('if (lastSig === sig && !opts.force) return false;'));
check('old renderers reuse stage/event/debate nodes', J.includes('while (box.children.length > stages.length) box.removeChild')
  && J.includes('while (box.children.length > items.length) box.removeChild')
  && J.includes('if (debateView.sig === sig) return;'));
check('theme toggle wiring intact', J.includes("themeToggle: $('theme-toggle')")
  && J.includes("setAttr(refs.themeToggle, 'aria-pressed'"));
check('connection copy intact', J.includes('กำลังเชื่อมต่อ...') && J.includes('เชื่อมต่อแล้ว') && J.includes('ขาดการเชื่อมต่อ'));
check('no window.renderDebate global', !/window\.renderDebate\s*=/.test(J));

// ---------------------------------------------------------------------------

console.log('\n' + passed + ' checks passed, ' + failures.length + ' failed');
if (failures.length) {
  console.log('FAILED: ' + failures.join(' | '));
  process.exitCode = 1;
}
