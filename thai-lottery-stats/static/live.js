/* DeepSeek Live — Ledger renderer (production).
   Polls /api/llm-god/live every 2000 ms; every text/attribute write is
   guarded, so an unchanged poll performs zero DOM mutations. */
(function () {
  'use strict';

  var ROLES = [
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
    ['exploratory_verdict_judge', 'ผู้พิพากษาข้อสรุปเชิงสำรวจ']
  ];

  var PHASES = [
    'การประเมินแบบอำพราง',
    'การตรวจสอบข้อมูล',
    'การวิเคราะห์เชิงปริมาณ',
    'การโต้แย้งเพื่อท้าทายข้อสรุป',
    'การทำซ้ำผลวิจัย',
    'การปรับแก้การทดสอบพหุคูณ',
    'การวิเคราะห์กลไกเชิงสาเหตุ',
    'การประเมินความเสี่ยง',
    'การหาข้อยุติร่วม',
    'บทสรุปขั้นสุดท้าย'
  ];

  var VOTE = {
    support: { label: 'สนับสนุน', cls: 'vote-chip vote-chip--support' },
    reject: { label: 'คัดค้าน', cls: 'vote-chip vote-chip--reject' },
    abstain: { label: 'งดออกเสียง', cls: 'vote-chip vote-chip--abstain' },
    waiting: { label: 'รอเสียง', cls: 'vote-chip vote-chip--waiting' }
  };

  var TALLY = [
    ['support', 'สนับสนุน', 'lf-count--support'],
    ['reject', 'คัดค้าน', 'lf-count--reject'],
    ['abstain', 'งดออกเสียง', 'lf-count--abstain'],
    ['waiting', 'รอเสียง', 'lf-count--waiting']
  ];

  var ROUND_COUNT = 10;
  var ROLE_COUNT = ROLES.length;
  var TOTAL_VOTES = ROUND_COUNT * ROLE_COUNT;
  var EMPTY_TITLE = 'ยังไม่มีข้อมูลการโต้วาที';
  var EMPTY_TEXT = 'เมื่อ AI Council ส่งเสียงในแต่ละรอบ ข้อมูลการอภิปรายจะแสดงที่นี่';
  var POLL_MS = 2000;
  var THEME_KEY = 'lottery_theme';
  var RE_DATE = /^\d{4}-\d{2}-\d{2}$/;

  var SW_API = '/api/super-swarm/live';
  var SW_RESULTS_API = '/api/super-swarm/results';
  var SW_STATUS = { ok: 'เสร็จ', skipped: 'ข้าม', failed: 'ล้มเหลว', not_run: 'ยังไม่เริ่ม', pending: 'รอ' };
  var SW_SOURCE = { signal: 'สัญญาณผ่านเกณฑ์', random_control: 'ชุดสุ่มควบคุม' };
  var SW_VOTE = {
    support: { label: 'สนับสนุน', cls: 'vote-chip vote-chip--support' },
    reject: { label: 'คัดค้าน', cls: 'vote-chip vote-chip--reject' },
    abstain: { label: 'งดออกเสียง', cls: 'vote-chip vote-chip--abstain' }
  };
  var SW_EMPTY = 'ยังไม่มีข้อมูล Super Swarm';
  var SW_ERROR = 'เชื่อมต่อ Super Swarm ไม่ได้';

  var STAGE = { analyse: 'วิเคราะห์', propose: 'เสนอ', critique: 'วิจารณ์', select: 'คัดเลือก' };
  var STAGE_TITLE = { analyse: 'วิเคราะห์สถิติ', propose: 'เสนอชุดเลข', critique: 'ตรวจจุดอ่อน', select: 'คัดเลือก 5 ชุด' };
  var STAGE_ACTION = {
    analyse: 'ตรวจสอบรูปแบบและสถิติจากผลการออกรางวัลย้อนหลัง เพื่อดูแนวโน้มของตัวเลข',
    propose: 'สร้างชุดตัวเลขผู้สมัครจากสถิติย้อนหลังเพื่อนำไปตรวจสอบในขั้นถัดไป',
    critique: 'ให้คะแนนชุดตัวเลขผู้สมัครแต่ละชุด และปฏิเสธชุดที่ได้คะแนนต่ำหรือไม่ผ่านเงื่อนไขโดยตัดออกจากรายการ',
    select: 'เลือกชุดตัวเลข 5 ชุดสุดท้ายที่แตกต่างกันและผ่านเงื่อนไขจากชุดที่เหลือ'
  };
  var STATUS = { idle: 'ว่าง', waiting: 'รอ', running: 'กำลังทำงาน', done: 'เสร็จสิ้น', failed: 'ล้มเหลว' };
  var STATES = new Set(['waiting', 'running', 'done', 'failed']);

  var $ = function (id) { return document.getElementById(id); };
  var refs = {
    connection: $('connection'),
    date: $('date'),
    latest: $('latest'),
    model: $('model'),
    status: $('status'),
    current: $('current'),
    description: $('description'),
    stages: $('stages'),
    events: $('events'),
    debateBody: $('debate-body'),
    swPrior: $('sw-prior'),
    swEmpty: $('ss-empty'),
    swError: $('sw-error'),
    swTeams: $('sw-teams'),
    swDebate: $('sw-debate'),
    swTests: $('sw-tests'),
    swSelection: $('sw-selection'),
    swResults: $('sw-results'),
    swResultsBody: $('sw-results-body'),
    fortuneModeBadge: $('fortune-mode'),
    fortuneToggle: $('fortune-toggle'),
    fortuneReading: $('fortune-reading'),
    fortuneEvidence: $('fortune-evidence'),
    fortuneTickets: $('fortune-tickets'),
    fortuneDetail: $('fortune-ticket-detail'),
    fortuneEmpty: $('fortune-empty'),
    themeToggle: $('theme-toggle'),
    themeToggleLabel: $('theme-toggle-label')
  };

  var API = '/api/llm-god/live';
  var params = new URLSearchParams(window.location.search);
  var date = RE_DATE.test(params.get('date') || '') ? params.get('date') : '';
  var editingDate = false;
  var lastSig = null;
  var pollTimer = null;
  var debateView = null;
  var swarmSig = null;
  var swarmResultsSig = null;
  var swSeq = 0;
  var swController = null;
  var swResultsSeq = 0;

  /* ---- formatters (wording reused from the production live script) -------- */

  var fmtTime = new Intl.DateTimeFormat('th-TH', { timeZone: 'Asia/Bangkok', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
  var fmtDateTime = new Intl.DateTimeFormat('th-TH', { timeZone: 'Asia/Bangkok', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });

  function num(value) {
    return value === null || value === undefined || value === '' ? NaN : Number(value);
  }
  function fmtNum(value) {
    return Number.isFinite(num(value)) ? num(value).toLocaleString('th-TH') : '—';
  }
  function fmtCount(value) {
    if (typeof value === 'boolean' || value === null || value === undefined || value === '') return '—';
    var n = Number(value);
    return Number.isFinite(n) ? n.toLocaleString('th-TH') : '—';
  }
  function fmtDuration(ms) {
    var v = num(ms);
    if (!Number.isFinite(v) || v < 0) return '—';
    if (v < 60000) return (v / 1000).toFixed(1) + ' วินาที';
    return Math.floor(v / 60000) + ' นาที ' + Math.floor((v % 60000) / 1000) + ' วินาที';
  }
  function attemptOf(value) {
    var n = num(value);
    return Number.isFinite(n) && n >= 1 ? Math.trunc(n) : null;
  }
  function attemptLabel(a) {
    return a === null ? '' : 'ครั้งที่ ' + a + (a > 1 ? ' (ลองใหม่)' : '');
  }
  function durationLabel(ms) {
    var v = num(ms);
    return Number.isFinite(v) && v >= 0 ? 'ใช้เวลา ' + fmtDuration(v) : '';
  }
  function tokenLabel(value) {
    return Number.isFinite(num(value)) ? fmtNum(value) + ' โทเค็น' : '';
  }
  function fmtEventTime(t) {
    var d = (t === null || t === undefined) ? null : new Date(t);
    return d && !Number.isNaN(d.getTime()) ? fmtDateTime.format(d) : 'ไม่ได้บันทึกเวลา';
  }
  function stageName(value) { return STAGE[value] || (typeof value === 'string' ? value : ''); }
  function stageTitle(value) { return STAGE_TITLE[value] || stageName(value); }
  function stageLabel(status) { return STATUS[status] || status || ''; }
  function isWaiting(stage) { return !stage || stage.status === 'waiting' || !STATES.has(stage.status); }
  function attemptText(stage) {
    var a = attemptOf(stage.attempt);
    return a === null ? '' : attemptLabel(a);
  }
  function stageMetaParts(stage) {
    return [attemptText(stage), durationLabel(stage.elapsed_ms), tokenLabel(stage.tokens)];
  }
  function runMeta(stage) {
    if (!stage) return '';
    var parts = stageMetaParts(stage).filter(Boolean);
    return parts.length ? ' · ' + parts.join(' · ') : '';
  }
  function eventDetails(event) {
    if (isWaiting(event)) return 'รอขั้นตอนก่อนหน้า';
    var parts = [stageLabel(event.status), fmtEventTime(event.time)];
    if (attemptText(event)) parts.push(attemptText(event));
    return parts.join(' · ');
  }
  function findLast(arr, fn) {
    for (var i = arr.length - 1; i >= 0; i--) if (fn(arr[i])) return arr[i];
    return null;
  }
  function hero(stages, status, statusLabel) {
    var active = null;
    if (status === 'failed') active = findLast(stages, function (s) { return s && s.status === 'failed'; }) || stages[stages.length - 1] || null;
    else if (status === 'done') active = stages[stages.length - 1] || null;
    else active = stages.find(function (s) { return s && s.status === 'running'; }) || findLast(stages, function (s) { return s && s.status === 'failed'; }) || null;
    var state = status === 'failed' ? 'failed' : status === 'done' ? 'done' : active && active.status === 'failed' ? 'failed' : active && active.status === 'done' ? 'done' : active && active.status === 'running' ? 'running' : status;
    var name = active ? stageTitle(active.stage) || stageLabel(active) || statusLabel : '';
    var action = active && STAGE_ACTION[active.stage] ? STAGE_ACTION[active.stage] : '';
    var meta = runMeta(active);
    if (state === 'failed') {
      var whereF = name ? 'ที่ขั้น' + name : '';
      return { title: 'หยุดทำงาน' + whereF, description: 'หยุดทำงาน' + whereF + (action ? ' — ' + action : '') + meta };
    }
    if (state === 'done') {
      var whereD = name ? 'ที่ขั้น' + name : '';
      return { title: 'เสร็จสิ้น' + whereD, description: 'เสร็จสิ้น' + whereD + (action ? ' — ' + action : '') + meta };
    }
    if (state === 'running' && active) {
      return { title: name || stageLabel(active), description: (action || (stageLabel(active) + ' ' + stageName(active.stage)).trim()) + meta };
    }
    if (state === 'waiting') return { title: 'รอขั้นตอนก่อนหน้า', description: 'รอขั้นตอนก่อนหน้า' };
    if (state === 'idle') return { title: 'ยังไม่เริ่มทำงาน', description: 'ยังไม่เริ่มทำงาน' };
    return { title: name || statusLabel || '', description: (name || statusLabel || '') + meta };
  }

  /* ---- guarded DOM writes ------------------------------------------------- */

  function setText(node, value) {
    if (!node) return false;
    var text = (value === null || value === undefined) ? '' : String(value);
    if (node.textContent !== text) {
      node.textContent = text;
      return true;
    }
    return false;
  }
  function setAttr(node, name, value) {
    if (!node) return false;
    if (node.getAttribute(name) !== value) {
      node.setAttribute(name, value);
      return true;
    }
    return false;
  }
  function setHidden(node, hide) {
    if (!node) return false;
    if (node.hidden !== hide) {
      node.hidden = hide;
      return true;
    }
    return false;
  }

  /* ---- theme -------------------------------------------------------------- */

  function currentTheme() {
    return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
  }
  function updateThemeButton(theme) {
    var dark = theme === 'dark';
    setAttr(refs.themeToggle, 'aria-pressed', dark ? 'true' : 'false');
    setAttr(refs.themeToggle, 'aria-label', dark ? 'เปลี่ยนเป็นธีมสว่าง' : 'เปลี่ยนเป็นธีมมืด');
    setText(refs.themeToggleLabel, dark ? 'ธีมมืด' : 'ธีมสว่าง');
  }
  function applyTheme(theme, persist) {
    var next = theme === 'dark' ? 'dark' : 'light';
    if (document.documentElement.dataset.theme !== next) document.documentElement.dataset.theme = next;
    if (persist) {
      try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* storage unavailable */ }
    }
    updateThemeButton(next);
  }

  /* ---- connection / date -------------------------------------------------- */

  function setConnection(text, state) {
    setText(refs.connection, text);
    setAttr(refs.connection, 'data-state', state);
  }

  if (refs.date) {
    refs.date.value = date;
    refs.date.addEventListener('focus', function () { editingDate = true; });
    refs.date.addEventListener('input', function () { editingDate = true; });
    refs.date.addEventListener('blur', function () { editingDate = false; });
    refs.date.addEventListener('change', function () {
      editingDate = false;
      date = RE_DATE.test(refs.date.value) ? refs.date.value : '';
      try {
        var url = new URL(window.location.href);
        if (date) url.searchParams.set('date', date); else url.searchParams.delete('date');
        window.history.replaceState(null, '', url.href);
      } catch (e) { /* history unavailable */ }
      load(true);
    });
  }

  /* ---- pipeline stages ---------------------------------------------------- */

  function createStage() {
    var art = document.createElement('article');
    art.className = 'stage';
    var top = document.createElement('div');
    top.className = 'stage-top';
    var step = document.createElement('span');
    step.className = 'stage-step';
    var code = document.createElement('span');
    code.className = 'stage-code';
    var rule = document.createElement('span');
    rule.className = 'stage-rule';
    rule.setAttribute('aria-hidden', 'true');
    var status = document.createElement('span');
    status.className = 'status-chip stage-status';
    top.append(step, code, rule, status);
    var title = document.createElement('h3');
    title.className = 'stage-title';
    var action = document.createElement('p');
    action.className = 'stage-action';
    var meta = document.createElement('p');
    meta.className = 'stage-meta';
    var attempt = document.createElement('span');
    var duration = document.createElement('span');
    var tokens = document.createElement('span');
    meta.append(attempt, duration, tokens);
    art.append(top, title, action, meta);
    return art;
  }

  function renderStages(stages) {
    var box = refs.stages;
    if (!box) return;
    while (box.children.length > stages.length) box.removeChild(box.lastElementChild);
    while (box.children.length < stages.length) box.appendChild(createStage());
    stages.forEach(function (raw, index) {
      var stage = (raw && typeof raw === 'object') ? raw : {};
      var art = box.children[index];
      var status = STATES.has(stage.status) ? stage.status : 'waiting';
      setAttr(art, 'data-status', status);
      setText(art.querySelector('.stage-step'), String(index + 1).padStart(2, '0'));
      setText(art.querySelector('.stage-code'), typeof stage.stage === 'string' ? stage.stage : '');
      setText(art.querySelector('.stage-status'), stageLabel(stage.status) || '—');
      setText(art.querySelector('.stage-title'), stageTitle(stage.stage) || '—');
      var waiting = isWaiting(stage);
      setText(art.querySelector('.stage-action'), waiting ? 'รอขั้นตอนก่อนหน้า' : (STAGE_ACTION[stage.stage] || ''));
      var parts = stageMetaParts(stage);
      var metas = art.querySelectorAll('.stage-meta span');
      for (var i = 0; i < metas.length; i++) {
        setText(metas[i], parts[i] || '');
        setHidden(metas[i], !parts[i]);
      }
    });
  }

  /* ---- timeline events ---------------------------------------------------- */

  function createEvent() {
    var art = document.createElement('article');
    art.className = 'event';
    var body = document.createElement('div');
    body.className = 'event-body';
    var title = document.createElement('strong');
    title.className = 'event-title';
    var detail = document.createElement('p');
    detail.className = 'event-detail';
    body.append(title, detail);
    art.append(body);
    return art;
  }

  function renderEvents(events) {
    var box = refs.events;
    if (!box) return;
    var items = events.length ? events : [{ __empty: true }];
    while (box.children.length > items.length) box.removeChild(box.lastElementChild);
    while (box.children.length < items.length) box.appendChild(createEvent());
    items.forEach(function (raw, index) {
      var item = (raw && typeof raw === 'object') ? raw : {};
      var art = box.children[index];
      var status;
      var title;
      var detail;
      if (item.__empty) {
        status = 'waiting';
        title = 'ยังไม่มีเหตุการณ์';
        detail = 'รอขั้นตอนก่อนหน้าเพื่อบันทึกเหตุการณ์แรก';
      } else {
        status = STATES.has(item.status) ? item.status : 'waiting';
        title = stageName(item.stage) || '—';
        detail = eventDetails(item);
      }
      setAttr(art, 'data-status', status);
      setText(art.querySelector('.event-title'), title);
      setText(art.querySelector('.event-detail'), detail);
    });
  }

  /* ---- OMEGA cells -------------------------------------------------------- */

  function omegaValue(omega, path) {
    return String(path || '').split('.').filter(Boolean).reduce(function (obj, key) {
      return (obj === null || obj === undefined) ? undefined : obj[key];
    }, omega);
  }
  function formatOmega(value) {
    if (value === null || value === undefined || (typeof value === 'object' && !Array.isArray(value))) return '—';
    if (Array.isArray(value)) return fmtNum(value.length);
    if (typeof value === 'number') return fmtNum(value);
    if (typeof value === 'boolean') return value ? 'ใช่' : 'ไม่ใช่';
    return String(value);
  }
  function renderOmega(omega) {
    document.querySelectorAll('dd[data-omega]').forEach(function (dd) {
      setText(dd, formatOmega(omegaValue(omega, dd.getAttribute('data-omega'))));
    });
  }

  /* ---- debate ------------------------------------------------------------- */

  function normalizeDebate(source) {
    if (!Array.isArray(source) || source.length === 0) return null;
    var data = Array.from({ length: ROUND_COUNT }, function () { return new Array(ROLE_COUNT).fill('waiting'); });
    source.forEach(function (item) {
      if (!item || typeof item !== 'object') return;
      var round = Number(item.round);
      if (!Number.isInteger(round) || round < 1 || round > ROUND_COUNT) return;
      var votes = item.votes;
      if (!votes || typeof votes !== 'object' || Array.isArray(votes)) return;
      ROLES.forEach(function (role, index) {
        var id = role[0];
        var value = Object.prototype.hasOwnProperty.call(votes, id) ? votes[id] : undefined;
        if (value === 'support' || value === 'reject' || value === 'abstain') data[round - 1][index] = value;
      });
    });
    return data;
  }

  function totalsOf(data) {
    var cast = 0;
    var fullRounds = 0;
    data.forEach(function (row) {
      var rowCast = 0;
      row.forEach(function (vote) { if (vote !== 'waiting') rowCast++; });
      cast += rowCast;
      if (rowCast === ROLE_COUNT) fullRounds++;
    });
    return { cast: cast, fullRounds: fullRounds };
  }

  function defaultSelection(data) {
    var index = data.findIndex(function (row) { return row.indexOf('waiting') >= 0; });
    return index < 0 ? ROUND_COUNT - 1 : index;
  }

  function buildEmpty() {
    var root = document.createElement('div');
    root.className = 'lf-empty';
    var title = document.createElement('strong');
    title.className = 'lf-empty-title';
    title.textContent = EMPTY_TITLE;
    var text = document.createElement('span');
    text.className = 'lf-empty-text';
    text.textContent = EMPTY_TEXT;
    root.append(title, text);
    return root;
  }

  function buildDebate(data, selected) {
    var root = document.createElement('div');
    root.className = 'lf';
    root.setAttribute('data-state', 'incomplete');

    var head = document.createElement('div');
    head.className = 'lf-head';
    var state = document.createElement('span');
    state.className = 'lf-state';
    var progress = document.createElement('span');
    progress.className = 'lf-progress';
    head.append(state, progress);

    var councilList = document.createElement('dl');
    councilList.className = 'lf-council';
    var councilRefs = {};
    [['roles', 'บทบาท'], ['rounds', 'รอบ'], ['calls', 'การเรียก'], ['tokens', 'โทเค็น']].forEach(function (pair) {
      var cell = document.createElement('div');
      var dt = document.createElement('dt');
      dt.textContent = pair[1];
      var dd = document.createElement('dd');
      dd.textContent = '—';
      dd.setAttribute('data-lf', pair[0]);
      cell.append(dt, dd);
      councilList.append(cell);
      councilRefs[pair[0]] = dd;
    });

    var rounds = document.createElement('div');
    rounds.className = 'lf-rounds';
    rounds.setAttribute('role', 'group');
    rounds.setAttribute('aria-label', 'เลือกรอบการอภิปราย');
    var buttons = [];
    for (var i = 0; i < ROUND_COUNT; i++) {
      (function (index) {
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'lf-round';
        button.setAttribute('data-round', String(index + 1));
        button.setAttribute('aria-pressed', 'false');
        button.textContent = 'รอบ ' + (index + 1);
        button.addEventListener('click', function () { selectRound(index); });
        rounds.append(button);
        buttons.push(button);
      })(i);
    }

    var phase = document.createElement('div');
    phase.className = 'lf-phase';
    var phaseTag = document.createElement('span');
    phaseTag.className = 'lf-phase-tag';
    var phaseName = document.createElement('strong');
    phaseName.className = 'lf-phase-name';
    phase.append(phaseTag, phaseName);

    var tallyBox = document.createElement('ul');
    tallyBox.className = 'lf-tally';
    var counts = {};
    TALLY.forEach(function (entry) {
      var li = document.createElement('li');
      li.className = 'lf-count ' + entry[2];
      var label = document.createElement('span');
      label.className = 'lf-count-label';
      label.textContent = entry[1];
      var value = document.createElement('strong');
      value.className = 'lf-count-value';
      value.textContent = '0';
      li.append(label, value);
      tallyBox.append(li);
      counts[entry[0]] = value;
    });

    var roles = document.createElement('ul');
    roles.className = 'lf-roles';
    roles.setAttribute('aria-label', 'สถานะรายบทบาท');
    var cards = ROLES.map(function (role) {
      var item = document.createElement('li');
      item.className = 'lf-role';
      item.setAttribute('data-role', role[0]);
      item.setAttribute('data-vote', 'waiting');
      var name = document.createElement('span');
      name.className = 'lf-role-name';
      name.textContent = role[1];
      var vote = document.createElement('span');
      vote.className = VOTE.waiting.cls;
      vote.textContent = VOTE.waiting.label;
      item.append(name, vote);
      roles.append(item);
      return { item: item, vote: vote };
    });

    root.append(head, councilList, rounds, phase, tallyBox, roles);

    return {
      root: root,
      state: state,
      progress: progress,
      council: councilRefs,
      buttons: buttons,
      phaseTag: phaseTag,
      phaseName: phaseName,
      counts: counts,
      cards: cards,
      data: data,
      selected: selected
    };
  }

  function updateDebate(state, data, council, selected) {
    state.data = data;
    state.selected = Math.min(ROUND_COUNT - 1, Math.max(0, selected));
    var totals = totalsOf(data);
    var complete = totals.cast === TOTAL_VOTES && totals.fullRounds === ROUND_COUNT;

    setAttr(state.root, 'data-state', complete ? 'complete' : 'incomplete');
    setText(state.state, complete ? 'จบแล้ว · ผลที่บันทึกไว้' : 'ยังไม่สมบูรณ์');
    setText(state.progress, 'คำตอบ ' + totals.cast + ' / ' + TOTAL_VOTES + ' · รอบ ' + totals.fullRounds + ' / ' + ROUND_COUNT);

    setText(state.council.roles, fmtCount(council.roles));
    setText(state.council.rounds, fmtCount(council.rounds));
    setText(state.council.calls, fmtCount(council.calls));
    setText(state.council.tokens, fmtCount(council.tokens));

    state.buttons.forEach(function (button, index) {
      setAttr(button, 'aria-pressed', index === state.selected ? 'true' : 'false');
    });

    var row = data[state.selected];
    setText(state.phaseTag, 'เฟสของรอบ ' + String(state.selected + 1).padStart(2, '0'));
    setText(state.phaseName, PHASES[state.selected]);

    var tally = { support: 0, reject: 0, abstain: 0, waiting: 0 };
    row.forEach(function (vote) { tally[vote]++; });
    TALLY.forEach(function (entry) {
      setText(state.counts[entry[0]], String(tally[entry[0]]));
    });

    state.cards.forEach(function (card, index) {
      var vote = row[index];
      var meta = VOTE[vote] || VOTE.waiting;
      setAttr(card.item, 'data-vote', vote);
      setText(card.vote, meta.label);
      if (card.vote.className !== meta.cls) card.vote.className = meta.cls;
    });
  }

  function debateSig(data, council, selected) {
    return JSON.stringify(data) + '|' + JSON.stringify([council.roles, council.rounds, council.calls, council.tokens]) + '|' + selected;
  }

  function selectRound(index) {
    if (!debateView || debateView.mode !== 'data' || !debateView.st) return;
    if (!Number.isInteger(index) || index < 0 || index >= ROUND_COUNT) return;
    var st = debateView.st;
    if (st.selected === index) return;
    updateDebate(st, st.data, debateView.council, index);
    debateView.sig = debateSig(st.data, debateView.council, st.selected);
  }

  function renderDebate(omega) {
    var body = refs.debateBody;
    if (!body) return;
    var council = (omega && omega.council && typeof omega.council === 'object') ? omega.council : {};
    var data = normalizeDebate(council.debate);
    var metrics = { roles: council.roles, rounds: council.rounds, calls: council.calls, tokens: council.tokens };

    if (!data) {
      if (debateView && debateView.mode === 'empty' && debateView.body === body && body.contains(debateView.root)) return;
      var emptyRoot = buildEmpty();
      body.replaceChildren(emptyRoot);
      debateView = { body: body, root: emptyRoot, mode: 'empty', st: null, council: metrics, sig: '' };
      return;
    }

    if (debateView && debateView.mode === 'data' && debateView.body === body && body.contains(debateView.root)) {
      var st = debateView.st;
      var sig = debateSig(data, metrics, st.selected);
      if (debateView.sig === sig) return;
      debateView.council = metrics;
      updateDebate(st, data, metrics, st.selected);
      debateView.sig = debateSig(data, metrics, st.selected);
      return;
    }

    var selected = defaultSelection(data);
    var built = buildDebate(data, selected);
    body.replaceChildren(built.root);
    updateDebate(built, data, metrics, selected);
    debateView = { body: body, root: built.root, mode: 'data', st: built, council: metrics, sig: debateSig(data, metrics, selected) };
  }

  /* ---- super swarm -------------------------------------------------------- */

  function swNode(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function swStatus(status) {
    return SW_STATUS[status] || (typeof status === 'string' ? status : '');
  }
  function swChip(cls, status) {
    var chip = swNode('span', cls, swStatus(status) || '—');
    chip.setAttribute('data-status', typeof status === 'string' ? status : '');
    return chip;
  }

  function buildSwarmTeams(teams) {
    var frag = document.createDocumentFragment();
    teams.forEach(function (raw) {
      var team = (raw && typeof raw === 'object') ? raw : {};
      var teamId = team.team_id === null || team.team_id === undefined ? '' : String(team.team_id);
      var card = swNode('article', 'ss-team');
      card.dataset.swTeam = teamId;
      card.setAttribute('data-status', typeof team.status === 'string' ? team.status : 'not_run');
      var head = swNode('div', 'ss-team-head');
      head.append(swNode('h3', 'ss-team-name', team.name_th || teamId || '—'));
      head.append(swChip('ss-status', team.status));
      card.append(head);
      var roles = swNode('ul', 'ss-roles');
      (Array.isArray(team.roles) ? team.roles : []).forEach(function (rawRole) {
        var role = (rawRole && typeof rawRole === 'object') ? rawRole : {};
        var roleId = role.role_id === null || role.role_id === undefined ? '' : String(role.role_id);
        var item = swNode('li', 'ss-role');
        item.setAttribute('data-sw-role', roleId);
        var row = swNode('div', 'ss-role-head');
        row.append(swNode('span', 'ss-role-name', role.label_th || roleId || '—'));
        row.append(swChip('ss-role-status', role.status));
        item.append(row);
        if (role.summary) item.append(swNode('p', 'ss-role-summary', role.summary));
        roles.append(item);
      });
      card.append(roles);
      frag.append(card);
    });
    return frag;
  }

  function buildSwarmDebate(rounds) {
    var frag = document.createDocumentFragment();
    rounds.forEach(function (rawRound) {
      var entry = (rawRound && typeof rawRound === 'object') ? rawRound : {};
      var round = Number(entry.round);
      var block = swNode('article', 'ss-round');
      block.dataset.swRound = Number.isFinite(round) ? String(round) : '';
      var votes = Array.isArray(entry.votes) ? entry.votes : [];
      var head = swNode('div', 'ss-round-head');
      head.append(swNode('span', 'ss-round-no', 'รอบ ' + (Number.isFinite(round) ? String(round) : '—')));
      head.append(swNode('span', 'ss-round-count', votes.length + ' เสียง'));
      block.append(head);
      var list = swNode('ul', 'ss-votes');
      votes.forEach(function (rawVote) {
        var vote = (rawVote && typeof rawVote === 'object') ? rawVote : {};
        var key = typeof vote.vote === 'string' ? vote.vote : '';
        var meta = SW_VOTE[key] || { label: key || '—', cls: 'vote-chip vote-chip--waiting' };
        var item = swNode('li', 'ss-vote');
        item.setAttribute('data-sw-vote', key);
        item.append(swNode('span', meta.cls, meta.label));
        item.append(swNode('span', 'ss-vote-role', vote.role_id ? String(vote.role_id) : ''));
        if (vote.reason) item.append(swNode('span', 'ss-vote-reason', vote.reason));
        if (vote.evidence_code) item.append(swNode('span', 'ss-vote-code', vote.evidence_code));
        list.append(item);
      });
      block.append(list);
      frag.append(block);
    });
    return frag;
  }

  function buildSwarmTests(tests) {
    var frag = document.createDocumentFragment();
    tests.forEach(function (rawTest) {
      var test = (rawTest && typeof rawTest === 'object') ? rawTest : {};
      var tid = test.tid === null || test.tid === undefined ? '' : String(test.tid);
      var status = typeof test.status === 'string' ? test.status : '';
      var row = swNode('li', 'ss-test');
      row.dataset.swTest = tid;
      row.setAttribute('data-status', status);
      row.append(swNode('span', 'ss-test-id', tid));
      row.append(swNode('span', 'ss-test-kind', test.kind ? String(test.kind) : ''));
      row.append(swChip('ss-test-status', status));
      row.append(swNode('span', 'ss-test-summary', test.summary ? String(test.summary) : ''));
      frag.append(row);
    });
    return frag;
  }

  function buildSwarmSelection(selection) {
    var box = swNode('div', 'ss-selection-grid');
    var head = swNode('div', 'ss-selection-head');
    head.append(swNode('h3', 'ss-selection-title', 'ชุดเลขที่ล็อกไว้'));
    head.append(swNode('span', 'ss-source', SW_SOURCE[selection.source] || (selection.source ? String(selection.source) : '')));
    box.append(head);
    var numbers = swNode('ol', 'ss-numbers');
    (Array.isArray(selection.numbers) ? selection.numbers : []).forEach(function (value) {
      var text = value === null || value === undefined ? '' : String(value);
      var item = swNode('li', 'ss-number', text);
      item.dataset.swNumber = text;
      numbers.append(item);
    });
    box.append(numbers);
    if (selection.rationale) box.append(swNode('p', 'ss-rationale', selection.rationale));
    var meta = swNode('p', 'ss-selection-meta');
    if (selection.locked_at) meta.append(swNode('span', 'ss-mono', 'ล็อกเมื่อ ' + String(selection.locked_at)));
    if (selection.data_fingerprint) meta.append(swNode('span', 'ss-mono', 'fingerprint ' + String(selection.data_fingerprint).slice(0, 12)));
    box.append(meta);
    return box;
  }

  function showSwarmError() {
    setText(refs.swError, SW_ERROR);
    setHidden(refs.swError, false);
    if (!swarmSig) setHidden(refs.swEmpty, true);
  }

  function renderSwarm(raw) {
    var data = (raw && typeof raw === 'object') ? raw : null;
    var teams = (data && data.ok && Array.isArray(data.teams)) ? data.teams : [];
    setHidden(refs.swPrior, !(data && data.is_prior));

    if (!teams.length) {
      swarmSig = '';
      setText(refs.swEmpty, SW_EMPTY);
      setHidden(refs.swEmpty, false);
      setHidden(refs.swError, true);
      setHidden(refs.swTeams, true);
      setHidden(refs.swDebate, true);
      setHidden(refs.swTests, true);
      setHidden(refs.swSelection, true);
      return;
    }

    var debate = (data.debate && Array.isArray(data.debate.rounds)) ? data.debate.rounds : [];
    var tests = Array.isArray(data.tests) ? data.tests : [];
    var selection = (data.selection && typeof data.selection === 'object') ? data.selection : null;
    var sig = JSON.stringify([data.target_date || '', teams, debate, tests, selection]);
    if (swarmSig === sig) {
      setHidden(refs.swError, true);
      return; /* unchanged poll: zero DOM writes apart from clearing a prior error */
    }
    swarmSig = sig;

    setHidden(refs.swEmpty, true);
    setHidden(refs.swError, true);

    if (refs.swTeams) {
      refs.swTeams.replaceChildren(buildSwarmTeams(teams));
      setHidden(refs.swTeams, false);
    }
    if (refs.swDebate) {
      refs.swDebate.replaceChildren(buildSwarmDebate(debate));
      setHidden(refs.swDebate, debate.length === 0);
    }
    if (refs.swTests) {
      refs.swTests.replaceChildren(buildSwarmTests(tests));
      setHidden(refs.swTests, tests.length === 0);
    }
    if (refs.swSelection) {
      if (selection) {
        refs.swSelection.replaceChildren(buildSwarmSelection(selection));
        setHidden(refs.swSelection, false);
      } else {
        refs.swSelection.replaceChildren();
        setHidden(refs.swSelection, true);
      }
    }
  }

  function swStat(value) {
    var n = num(value);
    if (!Number.isFinite(n)) return '—';
    if (n !== 0 && Math.abs(n) < 0.001) return n.toExponential(2);
    return n.toLocaleString('th-TH', { maximumFractionDigits: 4 });
  }
  function swPercent(value) {
    var n = num(value);
    return Number.isFinite(n) ? (n * 100).toLocaleString('th-TH', { maximumFractionDigits: 2 }) + '%' : '—';
  }
  function swInterval(ci) {
    if (!Array.isArray(ci) || ci.length < 2) return '—';
    var lo = num(ci[0]);
    var hi = num(ci[1]);
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) return '—';
    return swPercent(lo) + ' – ' + swPercent(hi);
  }
  function swMetric(label, value, key) {
    var cell = swNode('div', 'ss-metric');
    cell.append(swNode('dt', '', label));
    var dd = swNode('dd', 'ss-metric-value', value);
    dd.setAttribute('data-sw-result', key);
    cell.append(dd);
    return cell;
  }

  function renderSwarmResults(raw) {
    var data = (raw && typeof raw === 'object' && raw.ok) ? raw : null;
    var sig = data ? JSON.stringify(data) : '';
    if (swarmResultsSig === sig) return;
    swarmResultsSig = sig;
    var draws = data ? num(data.draws) : NaN;
    if (!data || !Number.isFinite(draws) || draws <= 0) {
      if (refs.swResultsBody) refs.swResultsBody.replaceChildren();
      setHidden(refs.swResults, true);
      return;
    }
    if (!refs.swResultsBody || !refs.swResults) return;
    var control = (data.control && typeof data.control === 'object') ? data.control : null;
    var grid = swNode('dl', 'ss-metrics');
    grid.append(swMetric('งวดที่ตัดสิน', fmtCount(data.draws), 'draws'));
    grid.append(swMetric('ตั๋วที่ตรง', fmtCount(data.ticket_hits), 'ticket_hits'));
    grid.append(swMetric('งวดที่ถูก', fmtCount(data.draw_hits), 'draw_hits'));
    grid.append(swMetric('อัตราถูก', swPercent(data.hit_rate), 'hit_rate'));
    grid.append(swMetric('คาดหวังจากการสุ่ม', swStat(data.expected), 'expected'));
    grid.append(swMetric('ช่วงเชื่อมั่น 95%', swInterval(data.ci95), 'ci95'));
    grid.append(swMetric('เฉลี่ยชุดสุ่ม', control ? swStat(control.mean_draw_hits) : '—', 'control_mean'));
    grid.append(swMetric('รอผล', fmtCount(data.pending), 'pending'));
    grid.append(swMetric('งวดที่ชุดสุ่มถูก', fmtCount(data.control_hit_draws), 'control_hit_draws'));
    refs.swResultsBody.replaceChildren(grid);
    setHidden(refs.swResults, false);
  }

  /* ---- fortune (หมอดู layer) ---------------------------------------------- */

  var FORTUNE_EMPTY = 'ยังไม่มีคำทำนายให้หมอดูอ่าน';
  var FORTUNE_EVIDENCE_BASE = 'หลักฐานติดเสมอ: 5 ชุด = 5/1,000,000 ต่องวด · 1 ชุด = 1/1,000,000';
  var FORTUNE_SOURCE = {
    signal: 'สัญญาณผ่านเกณฑ์ (signal)',
    random_control: 'ชุดสุ่มควบคุม (random_control)'
  };
  /* Story line must state the control arm plainly, never dress it up. */
  var FORTUNE_SOURCE_LINE = {
    signal: 'สัญญาณผ่านเกณฑ์ (signal)',
    random_control: 'ชุดสุ่มควบคุม — ยังไม่มีสูตรผ่านเกณฑ์'
  };
  /* Toggle convention: the button label names the view a click switches TO.
     story → label มุมนักสถิติ (aria-pressed="false"); stat → label มุมหมอดู (aria-pressed="true"). */
  var FORTUNE_TOGGLE_LABEL = { story: 'มุมนักสถิติ', stat: 'มุมหมอดู' };
  var FORTUNE_MODE_LABEL = { story: 'มุมหมอดู', stat: 'มุมนักสถิติ' };

  var fortuneMode = 'story';
  var fortuneData = null;
  var fortuneSig = null;
  var fortuneOpen = '';

  function fortuneNumbersOf(selection) {
    if (!selection || !Array.isArray(selection.numbers)) return [];
    return selection.numbers
      .map(function (value) { return value === null || value === undefined ? '' : String(value); })
      .filter(function (value) { return value !== ''; });
  }
  function fortuneSourceText(source) {
    return FORTUNE_SOURCE[source] || (source ? String(source) : '—');
  }
  function fortuneTestSummary(tests, tid) {
    for (var i = 0; i < tests.length; i++) {
      var test = tests[i];
      if (test && test.tid === tid) return test.summary ? String(test.summary) : '';
    }
    return '';
  }
  /* test rows from super_swarm.run: T-data, T-baseline, T-walkforward,
     T-controls, T-hypotheses, T-debate — each mapped to "tid: summary". */
  function fortuneTestsLine(tests) {
    var parts = [];
    tests.forEach(function (rawTest) {
      var test = (rawTest && typeof rawTest === 'object') ? rawTest : null;
      if (!test || !test.tid) return;
      parts.push(String(test.tid) + ': ' + (test.summary ? String(test.summary) : '—'));
    });
    return parts.join(' · ');
  }
  function fortuneEvidenceText(data, selection) {
    var tests = (data && Array.isArray(data.tests)) ? data.tests : [];
    var parts = [FORTUNE_EVIDENCE_BASE];
    if (selection) {
      parts.push('walk-forward: ' + (fortuneTestSummary(tests, 'T-walkforward') || '—'));
      parts.push('negative control: ' + (fortuneTestSummary(tests, 'T-controls') || '—'));
      parts.push('source: ' + fortuneSourceText(selection.source));
      parts.push('locked_at: ' + (selection.locked_at ? String(selection.locked_at) : '—'));
    } else {
      parts.push('ยังไม่มีชุดเลขที่ล็อก');
    }
    return parts.join(' · ');
  }
  function fortuneStoryText(data, selection, numbers) {
    var date = data && data.target_date ? String(data.target_date) : '—';
    var sourceLine = FORTUNE_SOURCE_LINE[selection.source]
      || (selection.source ? String(selection.source) : 'ไม่ระบุแหล่งที่มา');
    return 'คำทำนายงวดวันที่ ' + date + ': หมอดูเห็นเลข ' + numbers.join(' · ')
      + ' · ' + sourceLine
      + ' · โอกาสถูกรางวัลที่ 1 = 1/1,000,000 ต่อชุด รวม 5 ชุด = 5/1,000,000 ต่องวด'
      + ' · ตัวเลขทุกชุดมีโอกาสเท่ากันภายใต้สมมติฐานการออกรางวัลแบบสุ่ม';
  }
  function fortuneStatText(data, selection, numbers) {
    var date = data && data.target_date ? String(data.target_date) : '—';
    var tests = (data && Array.isArray(data.tests)) ? data.tests : [];
    return 'สรุปหลักฐาน งวดวันที่ ' + date + ': ชุดเลขที่ล็อกไว้ ' + numbers.length + ' ชุด = ' + numbers.join(' · ')
      + ' · แหล่งที่มา: ' + fortuneSourceText(selection.source)
      + ' · ผลทดสอบ: ' + (fortuneTestsLine(tests) || '—')
      + ' · โอกาสถูกรางวัลที่ 1 = 5/1,000,000 ต่องวด (1 ชุด = 1/1,000,000)'
      + ' · ล็อกเมื่อ ' + (selection.locked_at ? String(selection.locked_at) : '—');
  }
  function fortuneDetailNodes(number, evidence) {
    var frag = document.createDocumentFragment();
    var head = swNode('div', 'ft-detail-head');
    head.append(swNode('span', 'ft-detail-tag', 'หลักฐานของชุดนี้'));
    head.append(swNode('strong', 'ft-detail-number', number));
    frag.append(head);
    frag.append(swNode('p', 'ft-detail-odds', 'โอกาสตรงรางวัลที่ 1 = 1/1,000,000'));
    frag.append(swNode('p', 'ft-detail-note', 'ตัวเลขทุกชุดมีโอกาสเท่ากันภายใต้สมมติฐานการออกรางวัลแบบสุ่ม'));
    frag.append(swNode('p', 'ft-detail-evidence', evidence));
    return frag;
  }
  function buildFortuneTickets(numbers) {
    var frag = document.createDocumentFragment();
    numbers.forEach(function (value, index) {
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'ft-ticket';
      button.dataset.fortuneNumber = value;
      button.setAttribute('aria-expanded', 'false');
      button.setAttribute('aria-controls', 'fortune-ticket-detail');
      button.setAttribute('aria-label', 'ชุดที่ ' + (index + 1) + ': ' + value);
      button.textContent = value;
      button.addEventListener('click', function () { toggleFortuneTicket(value); });
      frag.appendChild(button);
    });
    return frag;
  }
  function applyFortuneOpen() {
    var box = refs.fortuneTickets;
    var buttons = box ? box.querySelectorAll('[data-fortune-number]') : [];
    for (var i = 0; i < buttons.length; i++) {
      setAttr(buttons[i], 'aria-expanded', buttons[i].dataset.fortuneNumber === fortuneOpen ? 'true' : 'false');
    }
    if (!refs.fortuneDetail) return;
    if (fortuneOpen) {
      var evidence = refs.fortuneEvidence ? String(refs.fortuneEvidence.textContent || '') : '';
      refs.fortuneDetail.replaceChildren(fortuneDetailNodes(fortuneOpen, evidence));
      setHidden(refs.fortuneDetail, false);
    } else {
      refs.fortuneDetail.replaceChildren();
      setHidden(refs.fortuneDetail, true);
    }
  }
  function toggleFortuneTicket(value) {
    fortuneOpen = fortuneOpen === value ? '' : value;
    applyFortuneOpen();
  }
  function renderFortune(raw) {
    if (raw && typeof raw === 'object') fortuneData = raw;
    var data = fortuneData;
    var selection = (data && data.selection && typeof data.selection === 'object') ? data.selection : null;
    var numbers = fortuneNumbersOf(selection);
    var hasSelection = !!(selection && numbers.length > 0);
    var mode = fortuneMode === 'stat' ? 'stat' : 'story';
    var evidence = fortuneEvidenceText(hasSelection ? data : null, hasSelection ? selection : null);
    var reading = hasSelection
      ? (mode === 'stat' ? fortuneStatText(data, selection, numbers) : fortuneStoryText(data, selection, numbers))
      : '';
    var sig = JSON.stringify([hasSelection, numbers, reading, evidence, mode]);
    if (fortuneSig === sig) return; /* unchanged poll / mode: zero DOM writes */
    fortuneSig = sig;

    setAttr(refs.fortuneToggle, 'aria-pressed', mode === 'stat' ? 'true' : 'false');
    setText(refs.fortuneToggle, FORTUNE_TOGGLE_LABEL[mode]);
    setText(refs.fortuneModeBadge, FORTUNE_MODE_LABEL[mode]);
    /* the evidence strip is permanent: it is only rewritten, never hidden */
    setText(refs.fortuneEvidence, evidence);
    setText(refs.fortuneReading, reading);

    if (!hasSelection) {
      fortuneOpen = '';
      if (refs.fortuneTickets) refs.fortuneTickets.replaceChildren();
      setHidden(refs.fortuneTickets, true);
      if (refs.fortuneDetail) refs.fortuneDetail.replaceChildren();
      setHidden(refs.fortuneDetail, true);
      setText(refs.fortuneEmpty, FORTUNE_EMPTY);
      setHidden(refs.fortuneEmpty, false);
      return;
    }

    setHidden(refs.fortuneEmpty, true);
    if (numbers.indexOf(fortuneOpen) < 0) fortuneOpen = '';
    if (refs.fortuneTickets) {
      refs.fortuneTickets.replaceChildren(buildFortuneTickets(numbers));
      setHidden(refs.fortuneTickets, false);
    }
    applyFortuneOpen();
  }

  /* ---- top-level render --------------------------------------------------- */

  function render(raw, options) {
    var opts = options || {};
    var data = (raw && typeof raw === 'object') ? raw : {};
    var sig = JSON.stringify(data);
    if (lastSig === sig && !opts.force) return false;

    var moved = lastSig !== sig || !!opts.touchLatest;
    lastSig = sig;

    if (refs.date && !date && !editingDate && document.activeElement !== refs.date && RE_DATE.test(data.date || '')) {
      if (refs.date.value !== data.date) refs.date.value = data.date;
    }

    var stages = Array.isArray(data.stages) ? data.stages : [];
    var events = Array.isArray(data.events) ? data.events : [];
    var status = typeof data.status === 'string' ? data.status : '';
    var overall = STATUS[status] || status || '';

    setText(refs.status, overall || '—');
    setText(refs.model, data.model === null || data.model === undefined ? '—' : String(data.model));

    var heading = hero(stages, status, overall);
    setText(refs.current, heading.title);
    setText(refs.description, heading.description);

    renderStages(stages);
    renderEvents(events);

    var omega = (data.omega && typeof data.omega === 'object') ? data.omega : {};
    renderOmega(omega);
    renderDebate(omega);

    if (moved) setText(refs.latest, fmtTime.format(new Date()));
    return true;
  }

  /* ---- fetch + poll: 2000 ms; guarded render is a no-op when unchanged ---- */

  var seq = 0, controller = null, busy = false, hasData = false;
  async function load(force) {
    if (busy && !force) return;
    if (controller) controller.abort();
    controller = new AbortController();
    var my = ++seq, requested = date;
    busy = true;
    if (force || !hasData) setConnection('กำลังเชื่อมต่อ...', 'pending');
    try {
      var url = API + (requested ? '?date=' + encodeURIComponent(requested) : '');
      var res = await fetch(url, { signal: controller.signal, cache: 'no-store', headers: { Accept: 'application/json' } });
      if (res && res.ok === false) throw new Error('HTTP ' + res.status);
      var data = await res.json();
      if (my !== seq || requested !== date) return;
      render(data);
      hasData = true;
      setConnection('เชื่อมต่อแล้ว', 'done');
      loadSwarm(requested);
      loadSwarmResults();
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      if (my === seq) setConnection('ขาดการเชื่อมต่อ', 'failed');
    } finally { if (my === seq) busy = false; }
  }

  async function loadSwarm(requested) {
    if (swController) swController.abort();
    var ctrl = new AbortController();
    swController = ctrl;
    var my = ++swSeq;
    try {
      var url = SW_API + (requested ? '?date=' + encodeURIComponent(requested) : '');
      var res = await fetch(url, { signal: ctrl.signal, cache: 'no-store', headers: { Accept: 'application/json' } });
      if (res && res.ok === false) throw new Error('HTTP ' + res.status);
      var data = await res.json();
      if (my !== swSeq || requested !== date) return;
      renderSwarm(data);
      renderFortune(data);
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      if (my === swSeq && requested === date) showSwarmError();
    }
  }

  async function loadSwarmResults() {
    var my = ++swResultsSeq;
    try {
      var res = await fetch(SW_RESULTS_API, { cache: 'no-store', headers: { Accept: 'application/json' } });
      if (res && res.ok === false) throw new Error('HTTP ' + res.status);
      var data = await res.json();
      if (my !== swResultsSeq) return;
      renderSwarmResults(data);
    } catch (err) { /* results block stays hidden; the live block reports the connection */ }
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }
  function startPolling() {
    stopPolling();
    if (!document.hidden) pollTimer = setInterval(function () { load(false); }, POLL_MS);
  }

  document.addEventListener('visibilitychange', function () {
    if (document.hidden) stopPolling(); else startPolling();
  });

  if (refs.themeToggle) {
    refs.themeToggle.addEventListener('click', function () {
      applyTheme(currentTheme() === 'dark' ? 'light' : 'dark', true);
    });
  }

  if (refs.fortuneToggle) {
    refs.fortuneToggle.addEventListener('click', function () {
      fortuneMode = fortuneMode === 'stat' ? 'story' : 'stat';
      renderFortune(); /* cached payload: switch lens without refetching */
    });
  }

  applyTheme(currentTheme(), false);
  startPolling();
  load(true);
})();
