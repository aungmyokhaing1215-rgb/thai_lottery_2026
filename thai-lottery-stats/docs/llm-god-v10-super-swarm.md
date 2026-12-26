# LLM GOD V10 — Super Swarm (10 ทีม × 20 บทบาท)

Super Swarm เป็นระบบวิจัย/คัดเลขแบบ **prospective** ภายในเครื่อง แยกไฟล์ฐานข้อมูลของตัวเอง (`astra_runtime/super_swarm.sqlite3`) ไม่แตะตาราง production ของ `llm_god.sqlite3`, `omega_*` หรือ `first_prize.sqlite3` และไม่เรียกเครือข่ายเอง — การเรียกโมเดลถูกฉีดเข้ามาทาง `call(role_id, prompt, round)` ดังนั้นเทสต์ใช้ fake call ได้ทั้งหมด

- โมดูลหลัก: `swarm_roster.py`, `swarm_store.py`, `swarm_stats.py`, `swarm_data.py`, `swarm_baseline.py`, `swarm_walkforward.py`, `swarm_controls.py`, `swarm_hypotheses.py`, `swarm_debate.py`, `swarm_select.py`, `super_swarm.py`
- เอนด์พอยต์ใน `main.py`: `GET /api/super-swarm/live`, `GET /api/super-swarm/results`, `POST /api/super-swarm/run` (ปิดอยู่โดยค่าเริ่มต้น)
- UI: Live Feed section `#super-swarm` ใน `static/live.html` / `static/live.js`

## ภาพรวม — 10 ทีม × 20 บทบาท

`swarm_roster.TEAMS` (10 ทีม) และ `swarm_roster.ROLES` (20 บทบาท) เป็นค่าคงที่ชุดเดียวกับ `TEAM_IDS`, `ROLE_IDS`, `TEAM_ROLES`, `ROLE_BY_ID`, `WORK_ITEM_TO_TEAM`; ไม่แทนที่ `omega_council`

| team id | ชื่อทีม (`name_th`) | work_item | บทบาท 1 (`role_id` — `label_th`) | บทบาท 2 (`role_id` — `label_th`) |
|---|---|---|---|---|
| `data` | ทีมตรวจข้อมูล | 1 | `data_quality_inspector` — ผู้ตรวจคุณภาพข้อมูล | `chronology_inspector` — ผู้ตรวจลำดับเวลา |
| `hypothesis` | ทีมตั้งสมมติฐาน | 2 | `pattern_explorer` — นักสำรวจรูปแบบ | `experiment_designer` — นักออกแบบการทดลอง |
| `leakage` | ทีมกันข้อมูลรั่ว | 3 | `feature_leakage_auditor` — ผู้ตรวจ feature | `selection_leakage_auditor` — ผู้ตรวจขั้นตอนคัดเลือกสูตร |
| `walkforward` | ทีมทดสอบตามเวลา | 4 | `backtest_engineer` — วิศวกร Backtest | `replication_inspector` — ผู้ตรวจการทำซ้ำ |
| `comparison` | ทีมเปรียบเทียบผล | 5 | `uniform_baseline_statistician` — นักสถิติฐานสุ่ม | `metrics_inspector` — ผู้ตรวจตัวชี้วัด |
| `challenge` | ทีมท้าทายผล | 6 | `false_positive_tester` — ผู้ทดสอบผลบวกลวง | `multiple_attempts_inspector` — ผู้ตรวจการลองหลายสูตร |
| `debate` | ทีมจัด AI Debate | 7 | `debate_moderator` — ผู้ดำเนินการอภิปราย | `evidence_inspector` — ผู้ตรวจหลักฐาน |
| `selection` | ทีมคัดเลข | 8 | `result_combiner` — วิศวกรรวมผล | `ticket_set_inspector` — ผู้ตรวจชุดเลข |
| `lock` | ทีมล็อกคำทำนาย | 9 | `storage_engineer` — วิศวกรจัดเก็บ | `registration_time_inspector` — ผู้ตรวจเวลาลงทะเบียน |
| `live_results` | ทีม Live Feed และตรวจผล | 10 | `ui_engineer` — วิศวกร UI | `post_draw_results_inspector` — ผู้ตรวจผลหลังงวด |

แต่ละบทบาทมี `instruction` (คำอธิบายสั้น ๆ) ซึ่งถูกส่งเข้า prompt ของ debate; `work_item` คือลำดับงาน 1–10 ใน brief และ `WORK_ITEM_TO_TEAM` แมปกลับเป็น team id

## กระบวนการ (`super_swarm.run`)

ลำดับใน `run(target_date, *, call=None, rows=None, now=None, db=None, min_history=20, wf_window=60, n_shuffles=1, n_no_signal=1)`:

1. **ตรวจข้อมูล** — `swarm_data.inspect_history(rows, generation_day=moment.date(), target_date=target)` โดย `moment` = `now` หรือเวลาปัจจุบันโซนไทย (`THAILAND_TZ`, UTC+7) และ `rows=None` จะโหลด `draw_history.load_existing_history()` (ถ้าล้มเหลวใช้ `[]`)
   - `date` ต้องเป็น `YYYY-MM-DD` ที่เป็นวันจริง; ผิด → issue `invalid_date` + drop; วันที่ซ้ำกันทั้งชุด → `SwarmDataError` (ยกออก ไม่เขียน DB)
   - แถวที่ `date > generation_day` หรือ `date >= target_date` → issue `future_row` + drop (กันข้อมูลรั่ว: ใช้เฉพาะงวดก่อนวันทำนาย)
   - `prize1` ต้องเป็น `str` ตรง `[0-9]{6}` (ศูนย์นำหน้าได้); ผิด → `incomplete_number` + drop; `leading_zero_rows` นับแถวที่ใช้ได้และขึ้นต้นด้วย `0` (เก็บไว้ ไม่ drop)
   - `used` เรียงเก่า→ใหม่; `fingerprint = sha256(swarm_store.dumps(used))` (hex)
   - คืน `ok`, `draws`, `fingerprint`, `issues`, `counts` (`invalid_date`, `future_row`, `incomplete_number`, `leading_zero`), `leading_zero_rows`, `generation_day`, `target_date`, `used`
   - `records` = `[item['prize1'] for item in used]`; seed ของ pipeline = `int(sha256('super-swarm:<target_date>').hexdigest()[:12], 16)`; `run_id` = `'ssw-'` + `sha256('super-swarm-run:<target_date>:<now_iso>')[:16]`
2. **Baseline 32 seeds** — `swarm_baseline.ensure_baselines(conn, target)` สร้าง 32 seed (`control_seed(date, i) = int(sha256('super-swarm-control:<date>:<i>')[:12], 16)`) × 5 เลขไม่ซ้ำจาก `llm_god_v10.spread(uniform 0.1, seed)` แล้ว `INSERT OR IGNORE` ลง `swarm_baselines`; คืนแถวจริงจาก DB (32 แถวเสมอ แม้เรียกซ้ำ)
3. **Walk-forward + negative controls** — ทำเฉพาะเมื่อ `len(records) > min_history`
   - `window_records = records[-wf_window:]` (ถ้า `wf_window <= 0` ใช้ `[]`); `settings = {'min_history': min_history, 'window': wf_window}`
   - `swarm_walkforward.walk_forward(window_records, predictor, seed=seed, settings=settings, min_history=min_history)`; `predictor(history, seed)` = `llm_god_v10.spread(frequency_probs(history), seed)` โดย `frequency_probs` นับความถี่ต่อตำแหน่งแบบ Laplace +1 จาก `records` ล่าสุดไม่เกิน 60 งวด (`WINDOW_RECORDS`) → 6×10 แถวผลรวมเป็น 1
   - walk-forward ทำนายดัชนี `range(min_history, len(records))` ทีละงวดโดยเห็นแค่ `records[:i]` คืน `draws`, `ticket_hits`, `draw_hits`, `hit_rate` (`None` ถ้า 0 งวด), `expected` (`draws * 5/1e6`), `ci95` (Wilson 95%, `[lo, hi]` หรือ `None`), `matched_counts` (7 ช่อง), `seed`, `settings`, `records_count`
   - `swarm_controls.run_controls(..., n_shuffles, n_no_signal)` รัน predictor เดิมกับ shuffle (`random.Random(seed + 1000 + k).shuffle(records)`) และ no-signal (`n` เลขสุ่มสม่ำเสมอจาก seed `seed + 2000 + k`) แล้วเทียบ `draw_hits`: `verdict = 'cannot_support_superiority'` ถ้า `max_control_hits >= main_draw_hits`; `'controls_do_not_show_signal'` ถ้าไม่มี control เลย หรือ main ชนะทุก control
   - ถ้าข้อมูลไม่พอ: `walkforward`/`negative_control` เป็น `None` และแถว `T-walkforward`, `T-controls` เป็น `skipped` (summary `'ข้อมูลไม่พอสำหรับ walk-forward'`)
4. **สมมติฐาน** — ทำเฉพาะเมื่อมี `call` (`round 0`, role `pattern_explorer`)
   - prompt ภาษาไทยขอ 2–4 ข้อเป็น JSON array keys: `statement`, `kind`, `params`, `data_used`, `rationale`, `metric`, `fail_if`
   - `swarm_hypotheses.KINDS = ('freq_position',)`; schema: `params.position` เป็น int 0..5, `params.window` เป็น int 5..60; ค่าเริ่มต้น `metric='digit_accuracy'`, `fail_if='digit_accuracy <= 0.10'`, `data_used=''`, `rationale=''`
   - `parse` ทน code fence และข้อความห่อ (หาร `[...]`); `validate` เติม default และตรวจ shape; `hid` = `H-1`, `H-2`, … ; `save` = `INSERT OR IGNORE` status `proposed`
   - `evaluate_saved` วัดทุกข้อใน `swarm_hypotheses`: จากดัชนี `min_history` ถึงท้ายชุด `history = records[max(0, i - window):i]` ทำนาย digit ที่พบบ่อยสุดในตำแหน่ง `position` (เสมอกันเลือก digit น้อยสุด) เทียบกับ `records[i][position]` → `trials`, `correct`, `digit_accuracy`, `passed = digit_accuracy > 0.10`, `measure`, `fail_if`; อัปเดต `status` เป็น `passed`/`failed` และเก็บ `result` เป็น JSON
5. **AI Debate 10 รอบ** — ทำเฉพาะเมื่อมี `call` (`swarm_debate.ROUNDS = 10`)
   - `evidence = {'summary': ...ข้อความสรุปจากข้อมูล/walk-forward/controls/สมมติฐาน, 'codes': [tid ของแถวใน swarm_tests ที่ status == 'ok']}` → ใน `run` รหัสคือ `T-data`, `T-baseline`, `T-walkforward`, `T-controls`, `T-hypotheses` (รหัส `T-<tid>` ในตาราง `swarm_tests`; `T-debate` ถูกบันทึกหลังจบ debate)
   - ทุกแถว `ok` ของ `swarm_tests` คือ **decision criterion**: vote ต้องอ้าง `evidence_code` ที่มีอยู่จริงใน `codes` ไม่งั้นถูกนับเป็น `abstain` / `invalid_evidence`
   - รอบ 1 **blind**: prompt มีเพียง label/instruction ของบทบาท + evidence summary + รหัสหลักฐานที่ใช้ได้ + "ตอบ JSON เดียว {vote, reason, evidence_code}" — **ไม่มี tally ก่อนหน้า**
   - รอบ 2–10: เพิ่ม `รอบก่อน: support X / reject Y / abstain Z` + เหตุผลสั้นไม่เกิน 3 รายการ (ตัด 80 ตัวอักษร, ไม่ซ้ำ, **ไม่ระบุ role id**) + ชื่อ phase จาก `omega_council.PHASES[(round - 1) % len(PHASES)]`
   - `parse_vote`: JSON ผิด/`vote` ไม่อยู่ใน `('support','reject','abstain')` → `abstain` + reason `invalid_response`; `evidence_code` หายหรือไม่อยู่ใน `valid_codes` → `abstain` + reason `invalid_evidence`; reason เก็บไม่เกิน 140 ตัวอักษร (`REASON_LIMIT`)
   - บทบาทเริ่มต้น = `swarm_roster.ROLE_IDS` (20 บทบาท) → 10 รอบ × 20 = 200 โหวต ต่อแถว `swarm_debate_votes` แบบ `INSERT OR IGNORE` (PK `target_date, round, role_id`)
   - แสดงความเห็นต่างได้ผ่าน `reject`/`abstain`; `tally` นับ 3 แบบ; `verdict` = `support` (support > reject), `reject` (reject > support), `split` (เท่ากัน) — **ผลโหวตไม่ใช่เกณฑ์ตัดสินเลข** เกณฑ์คือผล tests/gate ในข้อ 6
6. **Selection gate** — `swarm_select.select(target, walkforward=wf, negative_control=ctl, control_mean_draw_hits=None, probs=..., seed=seed)`
   - `gate_pass = bool(wf and wf.draw_hits > 0 and ctl.verdict != 'cannot_support_superiority' and (control_mean_draw_hits is None or wf.draw_hits > control_mean_draw_hits) and probs is not None and seed is not None)`
   - ใน `run`: `control_mean_draw_hits=None`; `probs = frequency_probs(records)` เฉพาะเมื่อ `call is not None` และ `wf` มีอยู่ และ `wf['draw_hits'] > 0`; `seed` = pipeline seed
   - ผ่าน: `numbers = llm_god_v10.spread(probs, int(seed))`, `source='signal'`, `rationale='gate passed — สัญญาณผ่านเกณฑ์'`
   - ไม่ผ่าน (หรือไม่มี call): `numbers = llm_god_v10.spread(uniform, fallback_seed(target))` โดย `fallback_seed = int(sha256('super-swarm-fallback:<target_date>')[:12], 16)`, `source='random_control'`, `rationale='ยังไม่มีสูตรผ่านเกณฑ์ — ชุดสุ่มควบคุม'`
   - `swarm_select.validate_numbers` บังคับ 5 สายอักขระ 6 หลักไม่ซ้ำกันเสมอ
7. **Lock** — `super_swarm.lock_prediction(target, numbers, control=baselines[0]['numbers'], control_seeds=[seed เป็น str ของทั้ง 32 baseline], data_fingerprint=data.fingerprint, source=sel.source, rationale=sel.rationale, run_id=run_id, now=moment)`
   - ตรวจ `numbers`/`control` ด้วย `validate_numbers`; `control_seeds` ต้องเป็น list ไม่ว่างของ str/int (ไม่รับ bool)
   - ถ้ามีแถวของ `target_date` แล้ว → คืน `{'created': False, 'record': <แถวเดิม>}` (เลขเดิม เวลาเดิม ไม่แก้แม้เลยเวลาตัดข้อมูล)
   - ถ้ายังไม่มีและ `llm_god._target_is_open(target, moment)` เป็น False → `SwarmLockError('target closed')` (งวดวันนี้เปิดถึง 16:00 น. ไทยเฉพาะวันที่ 1/16 ของเดือน; งวดอนาคตเปิด; งวดอดีตปิด)
   - `INSERT OR IGNORE` ลง `swarm_predictions` (PK `target_date`) แล้วอ่านแถวจริงกลับ → `created = (rowcount == 1)`; เก็บ `locked_at` (`now_iso`), `numbers`, `control`, `control_seeds`, `pipeline_version`, `data_fingerprint`, `source`, `rationale`, `run_id`
8. **Settle / summary** — `run` เรียก `results_summary()` ท้ายสุดเพื่อรายงานสถานะ; `super_swarm.settle(target_date, actual)` บันทึกผลจริง (ครั้งแรกเท่านั้น)
   - `actual` ต้องเป็น 6 หลัก; ต้องมี locked prediction ไม่งั้น `ValueError`
   - `INSERT OR IGNORE` ลง `swarm_results` (PK `target_date`); คืน `settled`, `target_date`, `actual`, `hit` (`actual in numbers`), `matched_positions` (max จำนวนหลักตรงตำแหน่งของ 5 ใบ), `control_hit` (`actual in control`)
   - `results_summary()` รวม `swarm_predictions` + `swarm_results` + `swarm_baselines` ผ่าน `swarm_baseline.summarise`: นับเฉพาะ `target_date` ที่มีทั้ง prediction และ result → `draws`, `ticket_hits` (จำนวนใบที่ตรง), `draw_hits` (งวดที่มีใบตรง ≥1), `hit_rate` (`None` ถ้า 0 งวด), `expected = draws * 5/1e6`, `ci95` (Wilson z=1.96 หรือ `None`), `control` (`seeds`, `per_seed`, `mean_draw_hits`, `any_hit_draws`), `partial` (`matched_counts` 7 ช่อง = max matched positions ต่องวด, `tail3_hits`, `bottom2_hits`) และเพิ่ม `pending` (locked แต่ยังไม่ settle) + `control_hit_draws`
9. **บันทึกสถานะทีม/การทดสอบ/run** — `swarm_team_events` 20 แถว (10 ทีม × 2 บทบาท, `INSERT OR REPLACE`, PK `target_date, team_id, role_id`) โดย role status ∈ `ok`/`failed`/`skipped`; `swarm_tests` 6 แถว `T-data` (`data`), `T-baseline` (`baseline`), `T-walkforward` (`walkforward`), `T-controls` (`negative_control`), `T-hypotheses` (`hypothesis`), `T-debate` (`debate`) แต่ละแถวมี `status` (`ok`/`skipped`/`failed`), `summary`, `detail` JSON; `swarm_runs` 1 แถว/งวด `INSERT OR REPLACE` status `done`, `payload` = สรุป `draws`, `fingerprint`, `selection`, `walkforward`, `negative_control`, `hypotheses`, `debate`, `lock`

`run` คืน report: `ok`, `target_date`, `run_id`, `data {draws, fingerprint}`, `walkforward`, `negative_control`, `hypotheses` (list หรือ `None`), `debate` (`None` ถ้าไม่มี call), `selection`, `lock`, `results`

## Data model — `astra_runtime/super_swarm.sqlite3`

- `swarm_store.DB` = `ROOT / 'astra_runtime' / 'super_swarm.sqlite3'` (อ่านค่าที่ call time; เทสต์ patch เป็น temp path); `swarm_store.connection(db_path=None)` เปิด sqlite3 `Row` แล้ว `ensure_schema` (`CREATE TABLE IF NOT EXISTS`); JSON เก็บผ่าน `dumps` (compact, `sort_keys=True`, `ensure_ascii=False`) / `loads`; เวลาเก็บผ่าน `now_iso` (`+07:00`)
- `SCHEMA_VERSION = 'super-swarm-v1'`, `PIPELINE_VERSION = 'super-swarm-v1'` (`pipeline_version` ถูกเก็บใน `swarm_predictions` และส่งเป็น `protocol` ใน live)

| ตาราง | คอลัมน์ (PK ตัวหนา) |
|---|---|
| `swarm_runs` | **target_date**, run_id, status, created_at, finished_at, payload |
| `swarm_team_events` | **target_date, team_id, role_id**, status, summary, payload |
| `swarm_hypotheses` | **target_date, hid**, statement, kind, params, data_used, rationale, metric, fail_if, status, result, created_at |
| `swarm_tests` | **target_date, tid**, kind, status, summary, detail, created_at |
| `swarm_debate_votes` | **target_date, round, role_id**, vote, reason, evidence_code, created_at |
| `swarm_predictions` | **target_date**, locked_at, numbers, control, control_seeds, pipeline_version, data_fingerprint, source, rationale, run_id |
| `swarm_baselines` | **target_date, seed_idx**, seed, numbers |
| `swarm_results` | **target_date**, actual, settled_at, hit, matched_positions, control_hit, payload |

## API (`main.py`)

- `GET /api/super-swarm/live?date=YYYY-MM-DD` — อ่าน DB อย่างเดียว ไม่รัน pipeline; date ผิดรูปแบบ/ไม่ใช่วันจริง → 422 (`llm_god._canonical_target`); ไม่ส่ง `date` → 422
  · คืน `{ok, protocol, target_date, is_prior, flag: {enabled}, teams, debate: {rounds}, tests, selection}`
  · `teams` = 10 ทีมตาม `swarm_roster.TEAMS`: `{team_id, name_th, work_item, status, roles: [{role_id, label_th, status, summary}]}`; role ที่ไม่มีแถวใน `swarm_team_events` ได้ `status='pending'`, `summary=''`; team status: มี `failed` → `failed`, ไม่งั้นมี `ok` → `ok`, ไม่งั้นมี `skipped` → `skipped`, ไม่งั้น `not_run`
  · `debate.rounds` = `[{round, votes: [{role_id, vote, reason, evidence_code}]}]` เรียงตามเลขรอบ และ votes เรียงตามลำดับ `ROLE_IDS` (ไม่มีใน roster ต่อท้ายตามชื่อ)
  · `tests` = `[{tid, kind, status, summary}]` เรียง `ORDER BY tid`; `selection` = `null` ถ้ายังไม่ล็อก หรือ `{locked: True, numbers, source, rationale, locked_at, data_fingerprint}`
  · `is_prior` = `target_date < วันนี้ (ตามเวลาไทย)` → `True` แปลว่าเป็นงวดก่อนหน้า (โหมดดูย้อนหลัง), `False` = วันนี้/อนาคต — ไม่ได้แปลว่าล็อกแล้วหรือยัง
  · ข้อผิดพลาด DB/อื่น ๆ → 500 `{ok: False, error: ..., error_code: 'calculation_failed', retryable: True}` ผ่าน `_api_failure`
- `GET /api/super-swarm/results` — `{ok: True, ...super_swarm.results_summary()}` → `draws`, `ticket_hits`, `draw_hits`, `hit_rate`, `expected`, `ci95`, `control`, `partial`, `pending`, `control_hit_draws`; ผิดพลาด → 500 `_api_failure(e, ok=False)`
- `POST /api/super-swarm/run` — body JSON `{"date": "YYYY-MM-DD"}`
  · ธงปิด (ค่าเริ่มต้น) → **403** `{"ok": false, "error": "super-swarm disabled"}`
  · body ไม่ใช่ object หรือ `date` ไม่ใช่ string → 422; `ValueError` จาก `run` → 422 `{"detail": "<message>"}`
  · สำเร็จ → 200 `{"ok": true, "report": <report จาก super_swarm.run>}` (เรียก `super_swarm.run(body['date'])` — ใช้ `call=None` และโหลดข้อมูลจริงจาก `draw_history.load_existing_history()`)
  · ข้อผิดพลาดอื่น → 500 `_api_failure(e, ok=False)`

## UI — Live Feed section `#super-swarm`

- `static/live.html` มี `<section id="super-swarm" class="panel" aria-labelledby="super-swarm-title">`
  หลัง `#live-feed` ภายใน `<main>`; `static/live.css` เป็นสไตล์เฉพาะ `.ss-*`
- `static/live.js` เก็บ `SW_API = '/api/super-swarm/live'` และ `SW_RESULTS_API =
  '/api/super-swarm/results'`; หลัง poll หลัก (`/api/llm-god/live` ทุก `POLL_MS = 2000` ms)
  จะเรียก `loadSwarm(date)` แล้ว `loadSwarmResults()` (มี `AbortController` + sequence guard)
- แสดง `teams` 10 การ์ด (`data-sw-team`, `data-sw-role`, `data-status`), `debate.rounds`
  (`data-sw-round`, `data-sw-vote`), `tests` (`data-sw-test`), `selection`
  (ชุดเลขที่ล็อกไว้ + source + rationale + locked_at + fingerprint); `is_prior` เปิดป้าย
  `#sw-prior`; error แสดง `#sw-error`; DB ว่าง/ไม่พบข้อมูลแสดง empty state `#ss-empty`
- ป้ายสถานะ/แหล่งที่มา/โหวต: `SW_STATUS` (`ok` เสร็จ, `skipped` ข้าม, `failed` ล้มเหลว,
  `not_run` ยังไม่เริ่ม, `pending` รอ), `SW_SOURCE` (`signal` สัญญาณผ่านเกณฑ์,
  `random_control` ชุดสุ่มควบคุม), `SW_VOTE` (`support` สนับสนุน, `reject` คัดค้าน,
  `abstain` งดออกเสียง)
- `renderSwarmResults` แสดงการ์ด `#sw-results` เฉพาะเมื่อ `draws > 0`:
  `draws`, `ticket_hits`, `draw_hits`, `hit_rate`, `expected`, `ci95`,
  `control.mean_draw_hits`, `pending`, `control_hit_draws`

## ธง `SUPER_SWARM_ENABLED`

- `super_swarm.enabled()` = `os.environ.get('SUPER_SWARM_ENABLED', '').lower() in ('1', 'true', 'yes')`; ค่าเริ่มต้น (ไม่ตั้ง / `0` / `false` / อื่น ๆ) = ปิด
- ธงคุมเฉพาะ `POST /api/super-swarm/run` (403 เมื่อปิด) และปรากฏใน `live.flag.enabled`; `GET /live` และ `GET /results` อ่านได้เสมอแม้ธงปิด
- หน้า/เส้นทางปกติ `/api/llm-god/v10` (และ V2–V9/OMEGA) **ไม่เรียกใช้ Super Swarm เลย** — `super_swarm` ถูกเรียกจาก 3 เส้นทาง `/api/super-swarm/*` และเทสต์เท่านั้น

## Testing

ทุกชุดเป็น `unittest` มาตรฐาน ปิดท้ายด้วย `unittest.main()`; ใช้ temp sqlite (`mock.patch.object(swarm_store, 'DB', Path(tmp)/...)`) + ข้อมูลสังเคราะห์ + fake `call`; ไม่มี network, ไม่มี LLM/API call, ไม่อ่านข้อมูลจริง, ไม่มี holdout, ไม่แตะ `astra_runtime/` จริง รันจาก root ของโปรเจกต์:

```sh
PYTHONPATH=. <venv python> scripts/test_super_swarm_data.py        # 26 tests — กติกาข้อมูล + fingerprint
PYTHONPATH=. <venv python> scripts/test_super_swarm_baseline.py    # 19 tests — 32 seeds, summarise, Wilson, partial
PYTHONPATH=. <venv python> scripts/test_super_swarm_walkforward.py # 15 tests — walk-forward, shuffle, controls, verdict
PYTHONPATH=. <venv python> scripts/test_super_swarm_hypotheses.py  # 15 tests — freq_position, propose/save/evaluate
PYTHONPATH=. <venv python> scripts/test_super_swarm_debate.py      # 14 tests — 10 รอบ, parse_vote, tally, verdict
PYTHONPATH=. <venv python> scripts/test_super_swarm_select.py      # 14 tests — gate, fallback, validate_numbers
PYTHONPATH=. <venv python> scripts/test_super_swarm_lock.py        # 14 tests — lock immutable, settle, results
PYTHONPATH=. <venv python> scripts/test_super_swarm_run.py         # 14 tests — pipeline เต็มแบบ synthetic
PYTHONPATH=. <venv python> scripts/test_super_swarm_api.py         # 17 tests — 3 routes ผ่าน TestClient
PYTHONPATH=. <venv python> scripts/test_super_swarm_e2e.py         # 8 tests — run → DB → run ซ้ำ → settle → API

node scripts/test_super_swarm_ui.js    # static checks ของ section #super-swarm
node scripts/test_live_feed_ui.js      # static/vm checks ของ Live Feed
node scripts/test_docs_contract.js     # contract ของ README/CLAUDE/CONTEXT/DEVELOPMENT_PLAN
```

- `test_super_swarm_e2e.py`: `run()` ด้วย fake call (round 0 = hypothesis array, round ≥1 = vote `support` อ้าง `T-walkforward`), ตรวจ report, แถว DB ทั้ง 8 ตาราง, รันซ้ำ (lock `created=False`, เลขเดิม), `settle` + `results_summary`, แล้วยิง API ผ่าน `TestClient(main.app)` (ไม่ใช้ `with` → lifespan/draw cache worker ไม่เริ่ม): live 10 ทีม × 2 บทบาท, debate 10 รอบ รอบแรก 20 โหวต, tests ครบ 6 tid, selection locked ตรงกับ lock, `is_prior False`, `flag.enabled False`; results `draws 1`; POST `/run` 403 เมื่อธงปิด และ 200 + report passthrough เมื่อธงเปิดพร้อม stub `super_swarm.run`
- `test_super_swarm_api.py` ตรวจ route เดี่ยว ๆ ด้วย DB ว่าง/ข้อมูลปลอม; `test_super_swarm_run.py` ตรวจ pipeline กรณีไม่มี call, call ล้มเหลว, ประวัติสั้น, duplicate dates

## ข้อจำกัดที่ยังไม่พิสูจน์

- **synthetic only** — เทสต์ทั้งหมดใช้ข้อมูลสังเคราะห์และ temp DB; ยังไม่มี official backtest บนข้อมูลจริง/ห้ามใช้ holdout ในชุดทดสอบนี้
- โหวตของ **20 บทบาทใช้โมเดลเดียวกัน** (role ละ 1 call จากโมเดลเดียว) จึงไม่ใช่หลักฐานอิสระ 20 ชุด — เป็น structured vote + evidence audit เท่านั้น ไม่ใช่หลักฐานทางสถิติ
- **gate ปัจจุบันไม่ผ่านโดยไม่มีสัญญาณที่วัดได้** → ได้ `source = 'random_control'` (ชุดสุ่ม uniform แบบ deterministic ต่อ `target_date`); expected = `5 / 1,000,000` ต่องวด และ Wilson CI กว้างมากเมื่อ draws น้อย
- `freq_position` เป็น kind เดียวที่รองรับ (position 0..5, window 5..60, threshold `digit_accuracy > 0.10`); ยังไม่มี official backtest บนข้อมูลจริง
- walk-forward/controls จะถูก `skipped` เมื่อ `len(records) <= min_history` และ `probs`/gate จะไม่ทำงานถ้าไม่มี `call` → ตกไป `random_control` เสมอ
- `verdict` ของ AI Debate (`support`/`reject`/`split`) เป็นเพียงความเห็นที่ถูกบันทึก; เกณฑ์ตัดสินเลขคือ tests/gate ไม่ใช่คะแนนโหวต
- ค่า `expected`/`ci95`/`partial` อธิบายแบบ frequentist บน draws ที่มีจำกัด; ตัวเลขจาก synthetic ไม่ได้ยืนยัน edge ใด ๆ และไม่ควรตีความเป็นหลักฐานความสามารถทำนาย
