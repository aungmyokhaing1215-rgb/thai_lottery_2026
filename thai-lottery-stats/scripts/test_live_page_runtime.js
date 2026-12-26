// Run from the project root with Node 22+ and Chrome while the local app serves port 8509.
// Chrome intercepts the live API and uses synthetic votes. The app serves only static files.
'use strict';

const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { once } = require('node:events');
const { setTimeout: delay } = require('node:timers/promises');

const origin = 'http://127.0.0.1:8509';
const date = '2027-01-01';
const roles = [
  'frequentist_statistician', 'bayesian_statistician', 'experimental_designer',
  'multiple_testing_analyst', 'power_and_effect_analyst', 'ml_theorist',
  'sequence_modeler', 'feature_and_signal_engineer', 'calibration_specialist',
  'leakage_auditor', 'pattern_miner', 'time_series_analyst', 'regime_detector',
  'anomaly_hunter', 'null_hypothesis_critic', 'p_hacking_critic',
  'selection_bias_critic', 'replication_judge', 'evidence_synthesizer',
  'exploratory_verdict_judge',
];
const snapshot = {
  date, status: 'done', model: 'Synthetic fixture',
  stages: ['analyse', 'propose', 'critique', 'select'].map(stage => ({ stage, status: 'done' })),
  events: [],
  omega: {
    council: {
      roles: 20, rounds: 10, calls: 200, tokens: 12345, completed: true,
      debate: Array.from({ length: 10 }, (_, i) => ({
        round: i + 1,
        votes: Object.fromEntries(roles.map(role => [role, i === 0 ? 'support' : 'reject'])),
      })),
    },
    dream: { worlds: 100000000 }, lab: { tested: 5 },
  },
};
const staticPaths = new Set(['/static/live.html', '/static/live.css', '/static/live.js']);

async function eventually(check, label) {
  for (let attempt = 0; attempt < 100; attempt++) {
    const value = await check();
    if (value) return value;
    await delay(100);
  }
  throw new Error('Timed out waiting for ' + label);
}

async function connect(url, handleEvent) {
  const ws = new WebSocket(url);
  await once(ws, 'open');
  let id = 0;
  const pending = new Map();
  ws.addEventListener('message', ({ data }) => {
    const response = JSON.parse(data);
    if (response.method) return handleEvent(response);
    const entry = pending.get(response.id);
    if (!entry) return;
    pending.delete(response.id);
    clearTimeout(entry.timer);
    if (response.error) entry.reject(new Error(response.error.message));
    else entry.resolve(response.result);
  });

  function send(method, params = {}) {
    assert.equal(ws.readyState, WebSocket.OPEN, 'Chrome socket is open');
    return new Promise((resolve, reject) => {
      const requestId = ++id;
      const timer = setTimeout(() => {
        pending.delete(requestId);
        reject(new Error('Chrome command timed out: ' + method));
      }, 12000);
      pending.set(requestId, { resolve, reject, timer });
      ws.send(JSON.stringify({ id: requestId, method, params }));
    });
  }
  return { send, close: () => ws.close() };
}

async function inspect() {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), 'live-ledger-chrome-'));
  const executable = process.env.CHROME_BIN ||
    'C:/Program Files/Google/Chrome/Application/chrome.exe';
  const chrome = spawn(executable, [
    '--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-proxy-server', '--disable-background-networking',
    '--no-first-run', '--remote-debugging-port=0', '--user-data-dir=' + profile, 'about:blank',
  ], { windowsHide: true, stdio: 'ignore' });
  let launchError;
  chrome.on('error', error => { launchError = error; });
  let cdp;
  try {
    const port = await eventually(async () => {
      if (launchError) throw launchError;
      if (chrome.exitCode !== null) throw new Error('Chrome exited during startup');
      const flag = await fs.readFile(path.join(profile, 'DevToolsActivePort'), 'utf8')
        .catch(error => { if (error.code !== 'ENOENT') throw error; return ''; });
      return flag.split(/\r?\n/)[0];
    }, 'Chrome DevTools');
    const tabs = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
    let polls = 0;
    const errors = [];
    cdp = await connect(tabs.find(tab => tab.type === 'page').webSocketDebuggerUrl, event => {
      if (event.method === 'Runtime.exceptionThrown') errors.push(event.params.exceptionDetails.text);
      if (event.method !== 'Fetch.requestPaused') return;
      const { request, requestId } = event.params;
      const url = new URL(request.url);
      if (url.origin === origin && url.pathname === '/api/llm-god/live') {
        if (request.method !== 'GET' || url.searchParams.get('date') !== date) {
          errors.push('Unexpected live API request: ' + request.method + ' ' + url);
        }
        polls++;
        cdp.send('Fetch.fulfillRequest', {
          requestId, responseCode: 200,
          responseHeaders: [{ name: 'Content-Type', value: 'application/json' }],
          body: Buffer.from(JSON.stringify(snapshot)).toString('base64'),
        }).catch(error => errors.push(error.message));
        return;
      }
      const allow = url.origin === origin && staticPaths.has(url.pathname) && request.method === 'GET';
      cdp.send(allow ? 'Fetch.continueRequest' : 'Fetch.failRequest', {
        requestId, ...(allow ? {} : { errorReason: 'BlockedByClient' }),
      }).catch(error => errors.push(error.message));
    });

    async function evaluate(expression) {
      const { result, exceptionDetails } = await cdp.send('Runtime.evaluate', {
        expression, returnByValue: true, awaitPromise: true,
      });
      assert.ok(!exceptionDetails, exceptionDetails?.exception?.description || exceptionDetails?.text);
      return result.value;
    }

    await cdp.send('Runtime.enable');
    await cdp.send('Page.enable');
    await cdp.send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });

    for (const width of [1440, 768, 390]) {
      await cdp.send('Emulation.setDeviceMetricsOverride', {
        width, height: 1000, deviceScaleFactor: 1, mobile: false,
      });
      if (width === 1440) {
        await cdp.send('Page.navigate', { url: origin + '/static/live.html?date=' + date });
        await eventually(() => evaluate('document.querySelectorAll("[data-role]").length === 20'), 'synthetic votes');
        await evaluate('document.fonts.ready.then(() => true)');
      }
      const layout = await evaluate(`(() => {
        const events = document.querySelector('#events').closest('.panel').getBoundingClientRect();
        const omega = document.querySelector('#omega').getBoundingClientRect();
        return {
          timeline: events.height, omega: omega.height, eventsBottom: events.bottom,
          eventsTop: events.top, omegaTop: omega.top,
          scrollWidth: document.documentElement.scrollWidth, innerWidth,
        };
      })()`);
      assert.equal(layout.innerWidth, width);
      assert.equal(layout.scrollWidth, width, 'horizontal overflow at ' + width);
      if (width === 1440) {
        assert.equal(layout.eventsTop, layout.omegaTop, 'desktop panels share the same row');
        assert.equal(layout.timeline, layout.omega, 'desktop panel heights match');
      } else {
        assert.ok(layout.eventsBottom <= layout.omegaTop, 'panels stack at ' + width);
      }
      console.log(width + 'px: Timeline ' + layout.timeline + 'px, OMEGA ' +
        layout.omega + 'px, scrollWidth ' + layout.scrollWidth + 'px');
    }

    const checks = await evaluate(`(() => {
      const styles = Array.from(document.querySelectorAll('*'), element => getComputedStyle(element));
      return {
        roles: document.querySelectorAll('[data-role]').length,
        rounds: document.querySelectorAll('[data-round]').length,
        pressed: document.querySelectorAll('[aria-pressed="true"]').length,
        effects: styles.filter(style =>
          (style.backdropFilter && style.backdropFilter !== 'none') || /blur\\(/i.test(style.filter)
        ).length,
        animations: document.getAnimations().length,
      };
    })()`);
    assert.deepEqual(checks, { roles: 20, rounds: 10, pressed: 1, effects: 0, animations: 0 });

    const beforePolls = polls;
    const mutations = await evaluate(`new Promise(resolve => {
      let count = 0;
      const observer = new MutationObserver(records => { count += records.length; });
      observer.observe(document.documentElement, {
        subtree: true, childList: true, attributes: true, characterData: true,
      });
      setTimeout(() => {
        count += observer.takeRecords().length;
        observer.disconnect();
        resolve(count);
      }, 5000);
    })`);
    assert.ok(polls - beforePolls >= 2, 'observed at least two identical live API polls');
    assert.equal(mutations, 0, 'unchanged polling should leave the DOM untouched');

    const tally = await evaluate(`(() => {
      const before = document.querySelector('.lf-tally').textContent;
      const first = document.querySelector('[data-round="1"]');
      first.click();
      return {
        before, after: document.querySelector('.lf-tally').textContent,
        selected: first.getAttribute('aria-pressed'),
        supports: document.querySelectorAll('[data-role][data-vote="support"]').length,
      };
    })()`);
    assert.notEqual(tally.before, tally.after);
    assert.equal(tally.selected, 'true');
    assert.equal(tally.supports, 20);

    const theme = await evaluate(`(() => {
      const root = document.documentElement;
      const button = document.querySelector('#theme-toggle');
      const toggle = () => {
        button.click();
        return [root.dataset.theme, localStorage.getItem('lottery_theme')];
      };
      return [toggle(), toggle()];
    })()`);
    assert.deepEqual(theme, [['dark', 'dark'], ['light', 'light']]);
    assert.deepEqual(errors, []);
    console.log('PASS: 20 roles, 10 rounds, tally, theme, 0 blur/backdrop effects, 0 animations, ' +
      mutations + ' mutations in 5s across ' + (polls - beforePolls) + ' identical polls');
  } finally {
    if (cdp) {
      await cdp.send('Browser.close').catch(() => {});
      cdp.close();
    }
    if (chrome.exitCode === null && chrome.pid) {
      await Promise.race([once(chrome, 'exit'), delay(2000)]);
      if (chrome.exitCode === null) chrome.kill();
    }
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 150 });
  }
}

inspect().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
