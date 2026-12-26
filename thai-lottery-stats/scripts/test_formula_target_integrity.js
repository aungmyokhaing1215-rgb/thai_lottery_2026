// Formula server forecasts must belong to the selected draw before they can become visible.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'static', 'formula-calculators.js'), 'utf8')
  .replace(/\r\n?/g, '\n');
function extractFunction(name) {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = new RegExp('function\\s+' + escaped + '\\s*\\([^)]*\\)\\s*\\{', 'm').exec(source);
  assert(match, `missing function ${name}`);
  let i = match.index + match[0].length, depth = 1;
  while (i < source.length && depth) {
    if (source[i] === '{') depth++;
    else if (source[i] === '}') depth--;
    i++;
  }
  assert.equal(depth, 0, `unterminated function ${name}`);
  return source.slice(match.index, i);
}

const helpersSource = extractFunction('_formulaResponseTargetMatches') + '\n'
  + extractFunction('_formulaResponseHasValidCandidates');

const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(helpersSource, sandbox);
assert.equal(sandbox._formulaResponseTargetMatches({ target_date: '2026-11-01' }, '2026-11-01'), true);
assert.equal(sandbox._formulaResponseTargetMatches({ target_date: '2026-10-16' }, '2026-11-01'), false);
assert.equal(sandbox._formulaResponseTargetMatches({ numbers: ['000001'] }, '2026-11-01'), false);
assert.equal(sandbox._formulaResponseTargetMatches({ target_date: 20261101 }, '2026-11-01'), false);
assert.equal(sandbox._formulaResponseHasValidCandidates({ numbers: ['000001', '000002', '000003', '000004', '000005'] }), true);
assert.equal(sandbox._formulaResponseHasValidCandidates({ numbers: ['000001', '000002', '000003', '000004', '000001'] }), false);
assert.equal(sandbox._formulaResponseHasValidCandidates({ numbers: ['000001', '000002', '000003', '000004', '12345'] }), false);
assert.equal(sandbox._formulaResponseHasValidCandidates({ numbers: ['000001', '000002', '000003', '000004', 5] }), false);
assert.equal(sandbox._formulaResponseHasValidCandidates({ numbers: ['000001', '000002', '000003', '000004'] }), false);

// Extract the actual guard/render branches from the production source. Anchors must be
// present and unique so a moved or removed branch fails loudly instead of silently
// falling back to a test-only reimplementation.
function extractBetween(label, startAnchor, endAnchor) {
  const occurrences = needle => source.split(needle).length - 1;
  assert.equal(occurrences(startAnchor), 1, `${label}: start anchor must occur exactly once`);
  assert.equal(occurrences(endAnchor), 1, `${label}: end anchor must occur exactly once`);
  const start = source.indexOf(startAnchor);
  const end = source.indexOf(endAnchor, start + startAnchor.length);
  assert(end > start, `${label}: end anchor must follow start anchor`);
  return source.slice(start, end);
}

const seams = {
  v10: extractBetween('LLM GOD V10 branch',
    "v10Stage=String(v10Result?.status||'');",
    '  llmGodHtml=`<div class="formula-llm-god-current">'),
  v2Retry: extractBetween('LLM GOD V2 retry branch',
    "sourceState='';",
    '  const [v4Result,v5Result,v6Result,v7Result,v8Result,v9Result]=await Promise.all'),
};

const clone = value => JSON.parse(JSON.stringify(value));
const DAY = '2026-11-01';
const OTHER_DAY = '2026-10-16';
const VALID_NUMBERS = ['000001', '000002', '000003', '000004', '000005'];

function makeSandbox(globals = {}) {
  const context = {
    window: { _formulaCalculationRequestId: 1, llmGodTicketSet: null },
    _formulaEmptyStateHtml: message => `EMPTY:${message}`,
    _mkFormulaCard: title => `CARD:${title}`,
    setFormulaLoading: () => {},
    ...globals,
  };
  vm.createContext(context);
  vm.runInContext(helpersSource, context);
  return context;
}

function v10Fixture({ date = DAY, numbers = VALID_NUMBERS } = {}) {
  const response = {
    ok: true,
    status: 'ok',
    protocol: 'llm-god-v10',
    numbers: numbers.slice(),
    comparison: {},
    omega: {},
  };
  if (date !== undefined) response.target_date = date;
  return response;
}

function runV10(response, day) {
  const context = makeSandbox({
    sourceState: '',
    v4Result: { ok: true },
    v5Result: { ok: true },
    v6Result: { ok: true },
    v7Result: { ok: true },
    v8Result: { ok: true },
    v9Result: { ok: true },
  });
  const code = `(async function(){
    const predDateStr=${JSON.stringify(day)};
    const v10Result=${JSON.stringify(response)};
    let llmGodHtml='';
    let llmGodCards=0;
    let v10Stage;
${seams.v10}
    return {llmGodHtml,llmGodCards,ticketSet:window.llmGodTicketSet};
  })()`;
  return vm.runInContext(code, context);
}

function v2Fixture({ status = 'ok', date = DAY, numbers = VALID_NUMBERS, ok = true } = {}) {
  const response = { ok, status, numbers: numbers.slice() };
  if (date !== undefined) response.target_date = date;
  return response;
}

function runV2Retry(initial, retry, day, userInitiated = true) {
  const calls = [];
  const context = makeSandbox({
    __calls: calls,
    api: async url => {
      calls.push(url);
      return url.includes('llm-god/retry') ? clone(retry) : clone(initial);
    },
  });
  const code = `(async function(){
    const predDateStr=${JSON.stringify(day)};
    const calculationId=1;
    const userInitiated=${userInitiated ? 'true' : 'false'};
    let sourceState;
${seams.v2Retry}
    return {sourceState,calls:__calls};
  })()`;
  return vm.runInContext(code, context);
}

function deleteTarget(response) {
  delete response.target_date;
  return response;
}

(async () => {
  // Visible LLM GOD V10 branch: target gate and candidate gate are inline, and only
  // an accepted response may set window.llmGodTicketSet.
  const validV10 = await runV10(v10Fixture(), DAY);
  assert.equal(validV10.llmGodCards, 1, 'LLM GOD V10 must render a card for the selected draw');
  assert(validV10.llmGodHtml.includes('CARD:LLM GOD V10'), 'LLM GOD V10 must use the production render branch');
  assert.deepStrictEqual(clone(validV10.ticketSet), { date: DAY, numbers: VALID_NUMBERS },
    'LLM GOD V10 must set the ticket set only for the selected draw');
  assert(!validV10.llmGodHtml.includes('EMPTY:'));

  const badProtocol = v10Fixture();
  badProtocol.protocol = 'llm-god-v9';
  for (const [label, response] of [
    ['wrong target date', v10Fixture({ date: OTHER_DAY })],
    ['missing target date', deleteTarget(v10Fixture())],
    ['wrong protocol', badProtocol],
    ['duplicate candidate', v10Fixture({ numbers: ['000001', '000002', '000003', '000004', '000001'] })],
    ['malformed candidate', v10Fixture({ numbers: ['000001', '000002', '000003', '000004', '12345'] })],
  ]) {
    const result = await runV10(response, DAY);
    assert.equal(result.llmGodCards, 0, `LLM GOD V10 must reject ${label}`);
    assert.equal(result.ticketSet, null, `LLM GOD V10 must not set a ticket set for ${label}`);
    assert(result.llmGodHtml.includes('EMPTY:'), `LLM GOD V10 must show an empty state for ${label}`);
    assert(!result.llmGodHtml.includes('CARD:'), `LLM GOD V10 must not render a card for ${label}`);
  }

  // LLM GOD V2 retry: only an unavailable response for the selected draw may trigger
  // the retry, and the retry response must be target/candidate-checked again.
  const retriedValid = await runV2Retry(v2Fixture({ status: 'unavailable' }), v2Fixture(), DAY, true);
  assert.equal(retriedValid.calls.length, 2, 'V2 retry must make a second request after an unavailable selected-draw response');
  assert(retriedValid.calls[1].includes('llm-god/retry'), 'V2 retry must call the retry endpoint');
  assert.equal(retriedValid.sourceState, '', 'V2 retry must accept a matching valid retry response');

  for (const [label, retryResponse] of [
    ['wrong target date', v2Fixture({ date: OTHER_DAY })],
    ['missing target date', deleteTarget(v2Fixture())],
    ['malformed candidate', v2Fixture({ numbers: ['000001', '000002', '000003', '000004', '12345'] })],
  ]) {
    const result = await runV2Retry(v2Fixture({ status: 'unavailable' }), retryResponse, DAY, true);
    assert.equal(result.calls.length, 2, `V2 retry must still make the retry request for ${label}`);
    assert.equal(result.sourceState, 'unavailable', `V2 retry must reject retry response with ${label}`);
  }

  for (const [label, initial] of [
    ['wrong target date', v2Fixture({ status: 'unavailable', date: OTHER_DAY })],
    ['missing target date', deleteTarget(v2Fixture({ status: 'unavailable' }))],
  ]) {
    const result = await runV2Retry(initial, v2Fixture(), DAY, true);
    assert.equal(result.calls.length, 1, `V2 must not retry when the initial response has ${label}`);
    assert.equal(result.sourceState, 'unavailable', `V2 must reject initial response with ${label}`);
  }

  const notInitiated = await runV2Retry(v2Fixture({ status: 'unavailable' }), v2Fixture(), DAY, false);
  assert.equal(notInitiated.calls.length, 1, 'V2 retry must require user initiation');
  assert.equal(notInitiated.sourceState, 'unavailable');

  console.log('PASS: formula target behavior for LLM GOD V10 and V2 retry');
})().catch(error => {
  console.error(error);
  process.exit(1);
});
