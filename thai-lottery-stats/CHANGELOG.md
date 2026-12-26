# Changelog — Thai Lottery Intelligence Dashboard

ประวัติ implementation แบบละเอียด อ้างอิงเมื่อไม่แน่ใจว่า decision เก่าตัดสินใจทำไม สำหรับสถานะปัจจุบันดู [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md)

## 2026-12-25 — V10 ULTIMATE: Top 10 ไอเดียจาก brainstorm 205 ข้อ

- **โมดูลใหม่ 9 ไฟล์** (Top #1–#4, #6–#10): `swarm_ops.py` (ปฏิทินงวด 1/16, cutoff 16:00 เวลาไทย, `status`, `settle_from_history`),
  `ev_report.py` (EV 48฿ @80฿, `edge_required` LR 1.6667× / 0.7370 bits, `tier_breakdown`, `portfolio_summary`, `settle_ticket`, `realized_report`),
  `swarm_rigor.py` (`permutation_p`, `bh_fdr`, hash-chain `preregister`/`verify_prereg`, `null_gate_sim`),
  `swarm_rules.py` (4 กฎคัดเลข `spread-v1`/`argmax-v1`/`marginal-latin`/`spread-k`, `compare_rules`),
  `dream_journal.py` (บันทึกความฝัน append-only ใน `astra_runtime/dream_journal.sqlite3`, `dream_seed`/`dream_tickets` seed `dream:<date>:<digits>`, `match_prob_at_least`, `malleability`),
  `data_audit.py` (`binomial_upper`, `anomaly_catalogue` palindromic 1/1000 + tail3 + off-schedule + duplicates, first-seen ledger),
  `llm_calibration.py` (`log_loss_bits` uniform log2(10) = 3.321928, `brier` 5.4, `reliability_bins`, `dirichlet_alpha` clamp [1e-3, 1e4], `stack`, `weight_audit`),
  `swarm_sweep.py` (grid 336 cells = 6 positions × 56 windows, `max_stat_null`, `canaries`, `pass_rule`),
  `swarm_league.py` (`leaderboard` เรียงตาม log loss ไม่ใช่ hits, `pbo` CSCV, `family_any_pass_prob`)
  · แก้ `swarm_hypotheses.py` แบบ additive: เพิ่ม kind `gap_position` (position 0..5, max_gap 5..200)
- **API**: เพิ่ม 9 routes ใน `main.py` — `GET /api/ops/status`, `POST /api/ops/settle`,
  `GET /api/ev/summary?date=`, `GET /api/super-swarm/anomalies`, `GET /api/super-swarm/rules?date=`,
  `GET /api/super-swarm/league`, `GET /api/super-swarm/calibration`, `POST /api/dream`, `GET /api/dream?target_date=`
  (lazy import ต่อ route, `ValueError` → 422, ไม่มี frozen row ของ `rules` → 404)
- **Live Feed**: section `#fortune` หมอดู layer บน `static/live.html` + `live.css` (`.ft-*`) + `live.js` (`renderFortune`
  ใน poll เดียวกัน อ่าน `/api/super-swarm/live`; สลับมุม `story`/`stat` โดย `#fortune-evidence` ไม่ถูกซ่อน; ประโยค «5 ชุด = 5/1,000,000 ต่องวด»
  ติดตลอด) · asset token เปลี่ยนเป็น `?v=fortune-20261225` ทั้ง `live.css` และ `live.js`
- **tests**: 9 ชุด Python ใหม่ 267 tests — `test_swarm_ops.py` 30, `test_ev_report.py` 28, `test_swarm_rigor.py` 18,
  `test_swarm_rules.py` 32, `test_dream_journal.py` 22, `test_data_audit.py` 29, `test_llm_calibration.py` 47,
  `test_swarm_league.py` 38, `test_swarm_sweep.py` 23 · `node scripts/test_fortune_ui.js` 154 checks ·
  `test_super_swarm_ui.js` 196 checks (อัปเดต token) · suite route ใหม่ `scripts/test_ultimate_api.py` ·
  ทุกชุดใช้ข้อมูลสังเคราะห์ + temp sqlite + fake call ไม่มี network/LLM — **ไม่มี holdout และไม่แตะข้อมูล/DB จริง**
- **docs**: `docs/v10-ultimate.md` (Top # → module → ฟังก์ชัน → route, สูตรสถิติทุกตัว, วิธีรันเทสต์, ข้อจำกัด)

## 2026-12-23 — LLM GOD V10 Super Swarm: 10 ทีม 20 บทบาท

- **โมดูลใหม่**: `swarm_roster.py` (10 ทีม × 20 บทบาท), `swarm_store.py` (DB แยก `astra_runtime/super_swarm.sqlite3`
  8 ตาราง: `swarm_runs`, `swarm_team_events`, `swarm_hypotheses`, `swarm_tests`, `swarm_debate_votes`,
  `swarm_predictions`, `swarm_baselines`, `swarm_results`; `SCHEMA_VERSION`/`PIPELINE_VERSION` = `super-swarm-v1`),
  `swarm_stats.py`, `swarm_data.py`, `swarm_baseline.py`, `swarm_walkforward.py`, `swarm_controls.py`,
  `swarm_hypotheses.py`, `swarm_debate.py`, `swarm_select.py` และ orchestrator `super_swarm.py`
  (ตรวจข้อมูล + fingerprint → baseline 32 seeds → walk-forward + negative controls → สมมติฐาน `freq_position` →
  AI Debate 10 รอบ × 20 บทบาท → selection gate → lock แบบ `INSERT OR IGNORE` → settle/summary)
- **API**: เพิ่ม `GET /api/super-swarm/live?date=`, `GET /api/super-swarm/results`,
  `POST /api/super-swarm/run` · ธง `SUPER_SWARM_ENABLED` ค่าเริ่มต้นปิด → `POST /run` คืน 403
  `{"ok": false, "error": "super-swarm disabled"}` · `/api/llm-god/v10` เดิมไม่ทริกเกอร์/ไม่แตะ Super Swarm
- **Live Feed**: section `#super-swarm` ใน `static/live.html` + `static/live.js`/`live.css`
  (10 ทีม × 20 บทบาท, debate 10 รอบ, tests `T-*`, ชุดเลขที่ล็อกไว้, ผลหลังงวดเทียบชุดสุ่ม 32 seeds)
- **tests**: `scripts/test_super_swarm_e2e.py` 8 tests (run → ตรวจ DB → run ซ้ำ → settle → API ผ่าน `TestClient`)
  + ชุด `scripts/test_super_swarm_*.py` ทั้ง 10 ไฟล์ (รวม e2e) รวม 156 tests · `node scripts/test_super_swarm_ui.js`
  196 checks · `node scripts/test_live_feed_ui.js` 245 checks — ผ่านทั้งหมด; ทุกชุดใช้ข้อมูลสังเคราะห์ +
  temp sqlite + fake `call` ไม่มี network/LLM call — **ไม่มี holdout และไม่แตะ DB จริง**
- **docs**: `docs/llm-god-v10-super-swarm.md`

## 2026-12-23 — DeepSeek Live: ปรับความสูง TIMELINE กับ OMEGA

- **Layout**: ให้ Grid ยืดสองการ์ดให้สูงเท่ากันบนเดสก์ท็อป ที่ 1024px ลงมายังคงเรียงแนวตั้งตามเนื้อหา
- **Runtime regression**: เพิ่ม `node scripts/test_live_page_runtime.js` สำหรับ Chrome headless กับเซิร์ฟเวอร์พอร์ต 8509
  · ใช้ข้อมูลจำลองที่ Chrome ตอบแทน Live API · ตรวจ 20 บทบาท 10 รอบ การเปลี่ยนยอดโหวต และการบันทึกธีม
  · ไม่มี blur, backdrop effect หรือ animation ขณะทดสอบ · 0 DOM mutations ใน 5 วินาทีระหว่าง 2 poll ที่ข้อมูลเหมือนเดิม
- **ผลวัด**: TIMELINE / OMEGA สูง 473.02 / 473.02px ที่ 1440px, 146.27 / 468.13px ที่ 768px
  และ 146.27 / 468.13px ที่ 390px · scrollWidth เท่ากับ viewport ทั้งสามขนาด

## 2026-12-23 — DeepSeek Live: redesign เป็น Ledger theme (light-first + dark) โดย OpenDesign

- **ที่มา**: หน้า `live.html` เดิมเป็น control room ธีมมืด cyan/violet (คนละชุดกับ Ledger ของแอป) และกระตุก —
  วัดได้: 5 panel ใช้ `backdrop-filter: blur(10px)`, ชั้น `.ambient` blur เต็มจอ + `animation: ambientDrift 20s infinite`,
  `live.js` rebuild `<article>` 8 ตัวทุก 2 วิ (36 DOM mutations / 4.3 วิ), `#latest` เขียนเวลาใหม่ทุก tick
- **OD run** (project `deepseek-live-ledger`, designSystem `cloudflare-kumo`, runtime `hermes` —
  `commandcode:deepseek/deepseek-v4.1-flash`): brief ระบุเกณฑ์วัด + hook/content contract + ตาราง 20 บทบาท × 10 รอบ;
  production run `95041bd3…` ส่ง `out/live.html` / `live.css` / `prototype.js` / `NOTES.md` (ผ่านการวัดเองแล้ว)
- **ผลลัพธ์**: เขียนใหม่ `static/live.html`, `static/live.css`, `static/live.js` — ลบ `static/debate.js` +
  `static/debate.css` (รวมเป็นไฟล์เดียว) · Ledger tokens: light `--bg #f4f6f8` / dark `--bg #0c1014`,
  brass `#b45309` / `#f0a868`, `IBM Plex Sans Thai` + `IBM Plex Mono`, radius 10px, 1px border
  · theme toggle เขียน `data-theme` + `localStorage.lottery_theme` (boot inline ใน `<head>` ก่อน paint)
  · คง hook เดิม: `#live-feed` / `#live-feed-title` / `#debate-body`, 7 `dd[data-omega]`, 10 ปุ่ม `data-round`,
  20 การ์ด `data-role`+`data-vote` (สนับสนุน/คัดค้าน/งดออกเสียง/รอเสียง), เฟส 10 รอบ, empty state
- **performance gates ที่วัดแล้ว**: `backdrop-filter` 0, `filter: blur` 0, `@keyframes` 0, idle animation 0,
  poll ที่ข้อมูลไม่เปลี่ยน = 0 DOM mutations (guarded `setText`/`setAttr` + signature short-circuit + reuse การ์ด),
  ปุ่มรอบ 44px, breakpoints 1179/768/760/640/560 (การ์ด 4/2/1 คอลัมน์, ปุ่มรอบ 10/5), contrast ≥4.5:1 ทั้ง 2 ธีม
  · `live.js` fetch `/api/llm-god/live` ทุก 2000ms + `AbortController` + `visibilitychange`; connection badge
  เป็น "กำลังเชื่อมต่อ..." เฉพาะ force/ยังไม่มีข้อมูล (ไม่กระพริบทุก poll)
- **tests**: `scripts/test_live_feed_ui.js` เขียนใหม่ 245 static checks (ของเดิม 138 checks อ้าง `debate.js`/
  `debate.css`/`lf-shell` ที่ไม่มีแล้ว) — ผ่าน · `test_live_debate.py` 5 · `test_llm_god_v10.py` 10 ·
  `test_llm_god_frontend_contract.js` 65 · architecture · accessibility 28 · cache-bust 6 · docs 6

## 2026-12-22 — LLM GOD V10 `spread-v1` (5 ชุดกระจายทุกตำแหน่ง) + DeepSeek Live: Live Feed ธีมมืด

- **ทำไม**: `v5.search` คัด top-5 ตาม product score ของ `probs` รายตำแหน่ง (แต่ละตำแหน่งอิสระกัน) →
  อันดับ 2–5 คือใบที่สลับ digit เดียวในตำแหน่งที่ "ถูกที่สุด" → งวด 2027-01-01 ได้ 493165, 293165,
  793165, 490165, 492165 (ท้าย `165` เหมือนกันหมด เพราะหลัก 4–6 เป็นตำแหน่งที่ probs เข้มที่สุด)
  ไม่ใช่บั๊กแซมเปลอร์ — เป็นเลขคณิตของ argmax บน factorized score
- **กฎ `spread-v1`** (`llm_god_v10.SELECTION`, `spread(probs, seed)`): ไล่ทุกใบตามอันดับ product score
  แบบเดียวกับ `v5.search` (tie-break `PCG64(seed).permutation(1e6)`) รับใบตั๋วเฉพาะเมื่อไม่มี digit ซ้ำ
  กับใบที่รับแล้วในตำแหน่งเดียวกัน → 5 ใบ pairwise Hamming 6; `control` ใช้กฎเดียวกันบน uniform
  · frozen JSON เก็บ `selection`/`control_selection`; แถวเก่าที่ไม่มีฟิลด์ replay แบบ `argmax-v1` ได้
  · `hit` = membership (`actual in numbers`) ทั้งใน `settle()` และ `omega_memory.audit()` (เดิม
  `rank <= 5` คนละนิยามกับชุดที่ซื้อ); `rank` ยังเป็นอันดับจาก `v5.search`
- **migration**: `reselect_pending(db)` + `scripts/reselect_god_v10.py` — แถว 2027-01-01 ที่ยังไม่ปิด
  เปลี่ยนเป็น 493165, 750859, 232494, 614080, 141916 (ทุกคอลัมน์มี 5 digit ไม่ซ้ำ), เก็บ
  `prior_numbers`/`prior_control`/`reselected_at` ไว้ตรวจย้อนหลัง — ผลรวม product score ของ 5 ใบ
  = 44% ของ top-5 argmax: กฎนี้ซื้อ coverage/uncorrelated ไม่ใช่ EV; โอกาสรางวัลที่ 1 ยัง 1/1,000,000 ต่อใบ
  (ดู `docs/llm-god-v10.md`)
- **DeepSeek Live — Live Feed**: แทน `.db-intro` + `#debate-body` ลอยด้วย `<section id="live-feed">`
  เดียว · `debate.js` เขียน DOM ใหม่ทั้งหมด (ไม่ inject `<style>`/`STYLE` อีกแล้ว — นั่นคือต้นเหตุการ์ด
  DEBATE LOG สีขาวกลางธีมมืด), ใช้ token ธีมของ `live.css`, 10 ปุ่มรอบ (คลิกแล้วอัปเดตป้ายเฟส/tally/
  การ์ด 20 บทบาท), 4 สถานะ สนับสนุน/คัดค้าน/งดออกเสียง/รอเสียง, empty state, คงรอบที่เลือกข้าม poll
  2 วินาที · `debate.css` เขียนใหม่-scope `#live-feed`, responsive 4/2/1 คอลัมน์ (≤860/≤520px),
  ปุ่มรอบ 10/5 คอลัมน์ (≤760px), tap ≥44px, `focus-visible`, `prefers-reduced-motion`
- **tests**: `scripts/test_llm_god_v10.py` (10 tests: spread/ties/replay/legacy/migration/audit) ·
  `scripts/test_live_feed_ui.js` (138 checks = 100 static + 38 vm/fake-DOM) — เขียวทั้งคู่;
  `test_live_debate.py`, `test_llm_god_v8.py`, `test_omega_run.py`, `test_llm_god_frontend_contract.js`
  (65), `test_frontend_architecture.js` ผ่าน · `test_cache_bust_sync.js` ยังแดงจากไฟล์ static ที่ค้าง
  modified มาก่อนหน้า (ไม่เกี่ยวกับงานนี้)

## 2026-11-16 (ต่อ) — แก้ตัวเลข expected hits ที่พิมพ์มือ: 0.388/462 → คำนวณจริง 0.3796/452

- **บั๊ก**: การ์ด PRD ADR README และ commit message พิมพ์ว่า "คาดหวังถูก **0.388 ครั้ง ใน 462 งวด**"
  แต่ไม่มีโค้ดไหนสร้างเลขนั้นได้ — `llm_god._pool_numbers` ให้ **451** งวด (ก่อน target) หรือ **452** (ทั้ง cache)
  ค่าที่ถูกคือ `5 × 167.98/10⁶ × 452 = 0.3796`
- **เจอโดย arena** (8 agents, 3 รอบ, 153.8 นาที) — จับได้สามฝ่ายอิสระ: judge รอบ 1, คู่แข่ง a002 ที่ยกเป็น
  attack [MAJOR], และผู้ชนะ a001 ที่เขียนใน §3 ว่า *"No rule I tried returns 462"*
- **แก้ที่ต้นเหตุ ไม่ใช่แก้ตัวเลข**: ลบค่าคงที่ `EXPECTED_HITS` ออกทั้งโมดูล เพิ่ม `_corpus_stats(pool_draws)`
  คืน `(corpus_draws, pool_mean_size, expected_hits)` จาก draws ที่ pipeline โหลดจริง แล้วเก็บทั้งสามลง payload
  · การ์ดอ่าน `response.expected_hits` / `response.corpus_draws` / `response.pool_mean_size` โดยมี literal
  เป็น fallback เท่านั้น · `_llmGodChance()` รับ `pool_mean_size` แทน 168 คงที่
- ตอนนี้ `test_llm_god.py` บังคับว่า **`llm_god` ต้องไม่มี attribute ชื่อ `EXPECTED_HITS`** — ถ้าใครเอา
  ค่าพิมพ์มือกลับมา เทสต์จะแดงทันที
- หมายเหตุบริบท: arena รอบนี้ตอบคำถามเดิม (E=1 ต่องวด) และหักล้าง brief ของผมเอง 2 ข้อ คือ
  1) "ช่อง p=0.20 ว่าง" ไม่จริง — `≥4 จาก 6 หลัก` ให้ p≈0.1915 และตะกร้าผสมไปถึง 1.006 โดยไม่ต้องขยายจำนวนใบ
  2) เลข 462 ข้างบน
  ผลลัพธ์เต็มอยู่ที่ `.scratch/llm-god/champion-a001.md` — **ยังไม่ได้นำดีไซน์ของผู้ชนะไปใช้** (เจ้าของเลือกให้คง
  กติกา 6 หลักเดิม)

## 2026-11-16 (ต่อ) — LLM GOD: สูตร 5 ชุดบน pool 1-5 ที่วัดกำลังก่อนออกแบบ แล้วพบว่าพิสูจน์ไม่ได้

- **วัดกำลังก่อนวาดดีไซน์**: pool 1-5 = 168 เลข (1 + ข้างเคียง 2 + prize2 5 + prize3 10 + prize4 50 +
  prize5 100) · 452 จาก 761 งวดมีข้อมูลครบ · 5 บัตรคาดหวังถูก **0.3796 ครั้งทั้งประวัติ** ≈ 1 ครั้ง/1,191 งวด
  (~50 ปี) · พิสูจน์ edge +50% ต้อง 37,371 งวด (~1,557 ปี) → สูตรนี้ ship เป็น **ทดลองถาวร** และการ์ด
  ต้องพกตัวเลขนี้ ไม่ใช่เชิงอรรถ
- **ตัด "นับแยกตามชั้นรางวัล" ออกด้วยตัวเลข**: E[คะแนน] เท่ากันเป๊ะทุกชุด 5 ใบ — 59.000000 (ถ่วงตามเงินรางวัล),
  0.000830 (เท่ากัน), 0.063130 (1/จำนวนใบในชั้น) เพราะบัตรทุกใบมีโอกาสเท่ากันในทุกชั้น และ P(ถูก >1 ใบ/งวด)
  ≈ 7e-9 · เป็นการแสดงผล ไม่ใช่การวัด
- เพิ่ม `llm_god.py` — protocol `llm-god-v1`, DB แยก `astra_runtime/llm_god.sqlite3` · pipeline 4 ขั้น
  (`analyse` → `propose` → `critique` → `select`) บน `deepseek/deepseek-v4.1-flash`, temperature 0 ·
  ขั้น `analyse` ได้ประวัติทั้งเล่ม (~133k tokens จาก context 1M) · retry 1 ครั้งด้วย budget ×3 ·
  ขั้นที่ล้มทั้งสองครั้งหยุด pipeline และบันทึกว่าหยุดที่ขั้นไหน (ไม่เติมเลขสำรอง)
- **8 arm = 4 การวิเคราะห์ × 2 ขนาดชุด** และแต่ละ arm ได้ **factsheet ที่คำนวณต่างกันจริง** (มี test บังคับ
  ว่าทั้งสี่แบบไม่ซ้ำ) เพราะประวัติอยู่ใน prompt เดียวแล้ว การ slice ข้อมูลแบบ RLL จึงไม่ทำให้ arm ต่างกัน
- **bandit ให้คะแนนด้วย prize-1 proxy** (mean 1.495846) และเก็บ pool-168 (mean 3.7103, sd 0.5487 จาก
  การจำลอง 3,000 ซ้ำ) ไว้ในคอลัมน์ `r_pool` เป็นตัวอ่านประกอบ — pool ให้สัญญาณแน่นกว่า (34 งวด/arm
  สำหรับ +10% เทียบกับ 360) แต่อิ่มตัว `P(r≥3)=1.0`
- **หน้าจอไม่รอ**: 4 calls = 36-104 วินาที จึงเพิ่ม `ensure_precomputed()` — `GET /api/llm-god/formula`
  ตอบ `pending`/`running` แล้ว thread เดียวเขียน record · ทุกสถานะ (pending/running/unavailable พร้อมชื่อขั้น/
  ปกติ/งวดปิด/protocol เก่า) มีข้อความของตัวเอง ไม่มีสถานะใดถูกแสดงเป็น "การ์ดว่าง"
- **wiring ครบ 15 จุด**: `_formulaGroupKey` (ต้องมาก่อน branch ตัวอักษรเดี่ยว ไม่งั้น card ตกไปกลุ่ม A),
  `isGroup`, `counts.LLMGOD`, `_GRP`, `BP_GROUP_MAP` + `bpGroupsForSources`, panel + option ใน index.html,
  Picks allowlist, prospective row และ `?v=` bump ครั้งเดียวทั้งไฟล์
- **ไม่ทำซ้ำบั๊กของ RLL**: แถว prospective push ด้วย **group key** `'LLMGOD'` ไม่ใช่ label (ของ RLL ใช้ label
  ทำให้ `_GRP` lookup พลาดและแถวออกมาเป็น `var(--text3)`) และ reward sweep ต่อไว้ที่ **ทั้งสอง**
  cache-write path
- แก้ pre-existing red 2 ตัวที่ค้างจากงาน RLL: `let _rllEvidenceCache` และ `let _formulaEmptyBound`
  ที่ top level ทำให้ `test_frontend_architecture` แดง (กฎ "no loose global UI state") → เปลี่ยนเป็น
  `Object.seal({...})`
- tests: `test_llm_god.py` 26, `test_llm_god_loop_hook.py` 7, `test_llm_god_frontend_contract.js` 33

## 2026-11-16 (ต่อ) — ปิด loop ของ reward และทำให้ ban list ที่บังคับ = ที่พิมพ์ให้โมเดลเห็น

- **loop ไม่เคยปิด**: `POST /api/rll/resolve` เป็นทางเดียวที่ reward จะเข้าระบบ และไม่มีใครเรียกมันเลย
  นับจากวัน ship → `rll_rewards` = 0 แถว, `rll_arms` = 0 แถว, ทุก arm อยู่ที่ n = 0 มาตลอด
  แปลว่าคำว่า "เรียนรู้" ยังไม่เคยถูกทดสอบแม้แต่ครั้งเดียว
- แก้: `rll.resolve_pending(history=None, dry_run=False)` เดินดู forecast ที่เก็บไว้ทุกใบแล้วให้คะแนนเฉพาะ
  ใบที่ **มีผลใน cache แล้ว** — ใบที่ยังไม่ออกผลรายงานเป็น `pending` และไม่เดา · idempotent เพราะ `resolve`
  เป็น append-only บน `(target_date, protocol)`
- ต่อให้ปิดเองใน 2 จุดที่เขียน cache: `_invalidate_dataframe()` (hook ของ automation หลัง `append_draw`)
  และ `/api/refresh` (ปุ่มรีเฟรช ซึ่งเดินคนละทางและจะถูกมองข้ามถ้าต่อแค่จุดแรก) ทั้งคู่เรียก sweep
  **หลังปล่อย lock** และกลืน exception ไว้ ไม่ให้ sweep ที่พังล้มการอัปเดต cache
- เพิ่ม `scripts/rll_resolve_pending.py` (`--dry-run`, `--json`) สำหรับเซิร์ฟเวอร์ที่ปิดอยู่ หรือรันไล่เก็บ
- **ban list ที่บังคับไม่เท่ากับที่พิมพ์**: arm `pool-weighted` รวบเลขต้องห้ามได้ 1,328 ตัวจาก 8 งวด
  แต่ prompt พิมพ์ได้แค่ 400 (`[:400]`) ขณะที่ parser บังคับครบ 1,328 → โมเดลตอบเลขที่ตัวเองไม่เคยเห็นว่าห้าม
  แล้วโดน reject, เสีย call หนึ่งครั้ง และหลังจาก retry งวดนั้นกลายเป็น `unavailable` ถาวร
- แก้: `BANNED_LIMIT = 400` เป็นค่าคงที่ตัวเดียว และ `_build_prompt` คืน **ชุดเดียวกับที่พิมพ์**
  → วัดจริงทุก arm: digit-hot/gap/markov 60=60, pool-weighted **400=400**, calendar 40=40, control 0=0
- เทสต์: `scripts/test_rll.py` 22 (เพิ่ม 5 — ban list ที่พิมพ์ต้องเท่ากับที่บังคับ, pending ไม่เดาผล,
  ให้คะแนนครั้งเดียว, dry-run ไม่เขียน, ข้าม record ที่ unavailable) · `scripts/test_rll_loop_hook.py` 7
  (sweep ถูกเรียกจาก cache write, sweep ที่พังไม่ล้ม cache, sweep นอก mutex, ปุ่ม refresh ก็ปิด loop,
  end-to-end: งวดที่ออกแล้วให้ r ตรงและ arm ขยับ) · พิสูจน์แล้วว่าแดง 5 ตัวกับโค้ดก่อนแก้
- การ์ดอ่าน `arm_state_before` ที่ snapshot ไว้ตอนทำนาย (ถูกต้องสำหรับ audit) ทำให้หลัง loop ปิดแล้วยังขึ้น
  "เล่นมาแล้ว 0 งวด" ตลอดไป → `_live_context()` แนบ `arm_state_now` + `reward` **ตอนอ่าน** โดยไม่เขียนทับ
  record (ตรวจแล้วว่า payload ที่เก็บยังไม่มี key พวกนี้) และการ์ดเพิ่มบรรทัด "ผลของงวดนี้: r = N …"
  พร้อมข้อความ "ยังไม่ออกผล — ระบบให้คะแนนเองเมื่อผลเข้ามาในแคช (ไม่มีการเดาผล)" เมื่อยังไม่มีผล
  · วัดบนหน้าจริง (พอร์ต 8512, DB สำเนาที่ seed ผลไว้): 9 steps, "เล่นมาแล้ว 1 งวด", "ผลของงวดนี้: r = 4 … ไม่ถูกรางวัล"
- หนี้ที่ยังค้าง: **ยังไม่มี draw ใหม่ให้ตัดสินในข้อมูลจริง** — cache ล่าสุดคือ 2026-11-01 และ forecast ที่เก็บไว้คือ
  2026-11-16 กับ 2026-12-01 ทั้งคู่ยัง `pending` จนกว่าผลจะออก (ทดสอบ end-to-end ด้วย history ปลอมเท่านั้น)

## 2026-11-16 — RLL: บั๊กวันที่, การ์ดที่กล้าบอกเพดานของตัวเอง, และตัวเลขกำลังที่กลับด้าน

- **บั๊ก**: `formula_forecast()` เรียก `astra.validate_astra_target_date` (บังคับ target > วันนี้)
  **ก่อน** อ่าน record ที่บันทึกไว้ ผลคือ (ก) วันหวยออกก่อน 16:00 หน้าเว็บเลือกงวดวันนี้เองแต่ endpoint ตอบ 422
  (ข) record 2026-11-16 ที่จ่ายเงินยิงไปแล้วเมื่อ 3 พ.ย. **อ่านไม่ได้อีกเลย** เพราะเลยวันที่ไปแล้ว
  และ (ค) ข้อความ 422 บอกว่า "ต้องมีข้อมูล 20 งวด" ทั้งที่ history มี 761 งวด → ผมไล่หาข้อมูลที่ไม่มีอยู่จริง
- แก้: อ่าน store **ก่อน** ตรวจวัน · `_target_is_open()` ให้งวดวันนี้เปิดถึง 16:00 (`DRAW_CUTOFF_HOUR`)
  ตามที่ `nextDrawInfo()` ของหน้าเว็บใช้ · เพิ่ม `rll.ClosedTarget` แยกจาก "ข้อมูลไม่พอ" และ main.py แยกข้อความ
  3 ทาง (งวดปิด / วันที่ผิดรูป / ข้อมูลไม่พอ) — ไม่มีการรวมเป็นข้อความเดียวอีก
- **การ์ดเดิมโกหกเรื่องค่าสุ่ม**: พิมพ์ "เทียบค่าสุ่ม 1.496" แต่ 1.495846 คือ null ของห้าชุด**อิสระ**
  ชุดที่ prompt สั่งให้แต่ละหลักไม่ซ้ำกันมี E[r] = **1.574580** (พิสูจน์ด้วย DP บน pmf, ตรงกับ Python ทุกหลัก)
  → การ์ดให้เครดิต +5.26% ที่มาจากรูปทรงของชุด ไม่ใช่การทำนาย ขณะที่โอกาสถูกเงินรางวัลคงที่ 5/1e6
- แก้: `_rllChanceForSet()` คำนวณ E[r] ของชุดจริงใน JS (base-7 DP, 6 หลัก × 7^k สถานะ) แล้วการ์ดพิมพ์ค่านั้น
  พร้อมบรรทัดเพดานและ "+25%/+50% ของ 1.496 สูงกว่าเพดาน จึงเป็นไปไม่ได้"
- **ตัวเลขกำลังการทดลองกลับด้าน**: +50% ของ 1.496 = 2.244 สูงกว่าเพดาน 1.5746 → แถว 120/480/960 งวดใน ADR-0009
  เป็น lift ที่ไม่มีอยู่จริง ที่มีจริงคือ lift เต็มเพดาน +5.26% ซึ่งต้อง ~1,249 งวด/arm (~7,500 งวด, ~312 ปี)
  ที่ power 80% (pmf ตรง, Welch t, bisect)
- เทสต์: `scripts/test_rll.py` 17 (เพิ่ม 6 — งวดที่ปิด, งวดวันนี้ก่อน/หลัง 16:00, วันไม่ใช่วันหวย,
  วันที่ผิดรูป, record ต้องอ่านได้หลังเลยงวด) · `test_rll_frontend_contract.js` 21 (เพิ่ม 7 — DP ตรงเพดาน,
  pmf ไม่หายมวล, ชุดซ้ำ = 0.6, การ์ดใช้ค่าของชุดจริง, ไม่พิมพ์ 1.496 เป็นตัวเทียบ) · พิสูจน์ว่าแดงได้จริงทั้งสองฝั่ง
- หนี้ที่ยังค้าง: `TARGET` ในเทสต์เคย hard-code เป็น 2026-11-16 แล้วเน่าตามปฏิทิน (7/11 error) — เปลี่ยนเป็น
  วันหวยถัดไปแบบ dynamic แล้ว และ **loop ยังไม่ปิด**: `POST /api/rll/resolve` ยังไม่มีใครเรียก rewards จึงยัง 0

## 2026-11-04 — Empty state ของแผงผลสูตร — ดีไซน์โดย OpenDesign (แก้แผงว่างเปล่า)

- **แก้ข้อผิดพลาดที่รายงานไว้ก่อนหน้า**: ปุ่ม `pred-main-btn-formula` ไม่ได้พัง — มันเปิดแท็บได้และผลขึ้นในแท็บกลุ่ม
  ตามปกติ ที่ว่างเพราะผมไปสลับ `.active` เองระหว่างตรวจ (บันทึกไว้ตรง ๆ ว่าเป็นการรายงานผิด)
- ของจริงที่เจอ: เปิดแท็บ "สูตรคำนวณ" **ก่อนเคยกดคำนวณ** → แผงว่าง 0 ตัวอักษร 0 ปุ่ม ไม่มีข้อความ
  (`{hasRun:false, len:0, buttons:0, ariaLive:null}`) ผู้ใช้ใหม่ไม่รู้ว่าต้องกดอะไร
- ดีไซน์โดย **OpenDesign** (project `lottery-stats-od-redesign`, run `f71f576e…`, `hermes` /
  `commandcode:deepseek/deepseek-v4.1-flash`) จาก `FIX-BRIEF.md` → ส่งมอบ `10-empty-state.html`,
  CSS block `/* FORMULA EMPTY STATE */`, `10-empty-state.md` (วัด 360/390/1440 + contrast)
- port เข้าแอป: `_formulaEmptyPanelHtml()` ใน `formula-engine.js` + CSS ใน `app.css` (เปลี่ยนแค่ชื่อ token,
  ตัด `:focus-visible` override ออกเพื่อให้ outline ของแอปทำงาน) · 2 สถานะ: `no-run` (มีปุ่ม
  "คำนวณทุกสูตร" → เรียก `#f-run-formulas`) และ `no-match` (ไม่มีปุ่ม) · `role="status"`, ธีมไทยล้วน
- วัดในแอปจริง: กว้าง 560 px (1440) / 330 px (390) · ปุ่มสูง 44 px · overflow 0 · ระยะจาก bottom bar 64 px
  · กดปุ่มในสถานะว่างแล้วคำนวณจริงใน 3 วินาที แล้วสถานะหายไปเอง
- **บทเรียนที่ฝังเป็นเทสต์**: คอมเมนต์ CSS ที่มี `*/` อยู่ข้างใน (`--space-*/--radius`) ปิดคอมเมนต์ก่อนเวลา
  ทำให้เบราว์เซอร์ทิ้ง rule `.formula-empty` ทั้งก้อนแบบเงียบ ๆ → `test_formula_empty_state_contract.js`
  นับ `/*` กับ `*/` ต้องเท่ากัน (วันนี้ 47/47)
- เทสต์: `test_formula_empty_state_contract.js` 19 checks · cache token → `empty3-20261105`

## 2026-11-04 — Evidence strip ในแผง RLL + endpoint `/api/rll/research` (ADR-0010)

- ผลการค้นหาสมมติฐานขึ้นมาเป็น **แถบหลักฐานใต้การ์ด RLL** (ไม่ใช่ตัวเลขลอยในเอกสาร): 5 บรรทัด —
  สมมติฐานที่ทดสอบ 587 · งวดที่ใช้ตัดสิน 464 · ผลดีที่สุด (z) +3.00 · เกณฑ์ตรวจจับ (z) 3.99 · p-value 0.567
  พร้อมบรรทัดสรุป `ไม่พบอะไรเหนือความบังเอิญ · holdout ไม่ถูกแตะ`
- ดีไซน์โดย **OpenDesign** (project `lottery-stats-od-redesign`, run `cb51abe4…`, agent `hermes` /
  `commandcode:deepseek/deepseek-v4.1-flash`) จาก `EVIDENCE-BRIEF.md` ที่ล็อกสัญญา markup ไว้ล่วงหน้า —
  ส่งมอบ `08-rll.html` (3 สถานะ), CSS block `HYPOTHESIS EVIDENCE STRIP (hs-v3)` และ `09-hs-evidence.md`
  · port เข้า `static/app.css` โดยเปลี่ยนเฉพาะชื่อ token ไม่แตะโครงสร้าง
- `GET /api/rll/research` อ่านจาก `data/rll_research_summary.json` (ไฟล์ที่ commit ไว้) ไม่คำนวณสด —
  ถ้าไฟล์หายตอบ `{available:false}` แล้วแถบไม่เรนเดอร์เลย (ไม่โชว์เลขปลอม)
- `scripts/rll_hypothesis_watch.py --summary` เขียนไฟล์นั้นใหม่ทุกครั้งที่รันจริง → UI กับหลักฐานตรงกันเสมอ
- สถานะ 3 แบบ: `null` (ปกติ, เงียบ), `alert` (มีอะไรผ่านเกณฑ์, accent), `unavailable` (ยังไม่มีผล)
- วัดจริงในเบราว์เซอร์: กว้าง 520px ที่ 1440 (cap), 330px ที่ 390, overflow 0px ทั้งสองขนาด,
  คอนทราสต์ต่ำสุด 5.20:1 (ผ่าน AA ทั้ง light/dark), ตัวเลข mono + tabular-nums ชิดขวา
- เทสต์: `scripts/test_rll_evidence_contract.js` (28 checks), `scripts/test_rll_research_api.py` (4),
  `test_rll_hypothesis_watch.py` (6) · cache token → `evidence1-20261105`
- deploy: รีสตาร์ท uvicorn :8509 ด้วยโค้ดใหม่, ตรวจ `/api/rll/research` = 200 และแผงเรนเดอร์แถบจริง

## 2026-11-03/04 — Offline hypothesis search: 587 สมมติฐานจาก LLM, ไม่มีตัวไหนผ่าน (ADR-0010)

- เครื่องมือวิจัย `scripts/rll_hypothesis_search.py` — ให้ LLM คิด "สมมติฐาน" เป็น **data spec** (JSON)
  ไม่ใช่โค้ด: operator ทั้งหมดเป็นของ harness → ไม่มีทางรันโค้ดแปลกปลอมหรือ peek อนาคต
  (feature สร้างจาก `rows[:index]` เท่านั้น) · เลือกผู้สมัครด้วยการ enumerate ทั้ง 1000 combos
- **สามรุ่นของ operator family**: v1 ต่อหลัก (freq/gap/markov/weekday) → v2 เพิ่ม exact pair + digit sum +
  exclusion → **v3 เพิ่ม pair sum (19 cell), pair difference mod 10 (10 cell), sum mod 10, โครงสร้างในเลข
  (ซ้ำ/เรียงขึ้น/จำนวนคู่) และ markov ที่ lag 2-3 งวด** · assembler เปลี่ยนจาก round-robin เป็น top-k
  ทั้ง 1000 → คะแนนข้ามรุ่นเทียบกันไม่ได้ (protocol เป็นส่วนหนึ่งของสัญญา)
- เป้าที่วัดได้: 3 หลักท้ายของ pool รางวัล 1-4 บนงวดที่มี ≥55 tail (**464 จาก 761 งวด** ตั้งแต่ 2006-12-30) ·
  gate 60/20/20: train 206 งวด (2012-04-16→2021-02-01) · validation 69 · holdout 69 (ไม่ถูกแตะเลย)
- **587 สมมติฐาน, 152,182 token** (v1 38,363 · v2 53,999 · v3 59,820) จาก `deepseek/deepseek-v4.1-flash`
  · **ผ่าน screen 0/587** · top z = **+3.00** (`gap120-sum-prize1-120-excl2`) — **ตัวเดิมจาก v2 ไม่ขยับ**
  แม้เพิ่ม 219 ข้อใน v3 · z-distribution mean −0.17 sd 0.94
- **permutation 200 รอบ: p = 0.567** (null p50 3.14, p95 3.99) → ผลที่ดีที่สุด *ต่ำกว่ามัธยฐานของการสุ่ม*
  และที่ 587 สมมติฐาน z ≥ 3.5 ถูกยิงโดยความบังเอิญ 36/200 = 18% → เกณฑ์จริงคือ **z ≥ 4.0**
  (เท่ากับต้องเห็นผลต่าง ≥ +13.9 pp / +29% ถึงจะตรวจจับได้ที่ n=206)
- บั๊กที่เจอและแก้ (มี test คุมทุกตัว): salvage parser เมื่อ JSON ถูกตัด · validator บังคับ 3 positions
  ทำให้ pure-exclusion หาย 20 ข้อ · **validator ตัด `markov2/markov3` ทิ้งเงียบ ๆ** ทำให้รอบ lag ทั้งรอบ
  ไม่มี term lag จริง (เจอเพราะแยก z ตาม family) · และ null รุ่นแรก shuffle ข้ามยุคทำให้ p เพี้ยน (0.219→0.94)
- `scripts/test_rll_hypothesis_search.py` 21 tests (ไม่ใช้เน็ต): leak-free features, chance reproduction,
  joint coupling (2×2 minor), shape/struct/lag wiring, exclusion mask, sum clustering, null centring
- report: `docs/research/2026-11-rll-hypothesis-search.md` · ชุด 587 ข้อ: `docs/research/rll-hypotheses-2026-11.json`
  · ไม่แตะ `rll.sqlite3` และไม่มีอะไรขึ้น UI
- `scripts/rll_hypothesis_watch.py` — รัน sweep เดิมซ้ำ **เฉพาะเมื่อมีงวดใหม่** (ไม่ยอมรันซ้ำบนข้อมูลเดิม),
  append JSONL log ทุกรอบ, gate = p95 ของ null ของรอบนั้น (วันนี้ 3.99), exit 2 เมื่อมีอะไรผ่าน gate
  → baseline 2026-11-04: data as of 2026-11-01, best z +3.00, p 0.567
  (เทสต์ `scripts/test_rll_hypothesis_watch.py` 5 ตัว รวม end-to-end refusal)

## 2026-11-03 — Reinforcement Learn LLM (RLL) · สูตร bandit ที่ใช้ LLM สด (ADR-0009)

- เพิ่มสูตรใหม่ชื่อ **Reinforcement Learn LLM** — six-arm multi-armed bandit ที่ใช้ LLM สดหนึ่งครั้งต่องวด (การเลือก arm ไม่ขึ้นกับ feature ของงวด)
  reward = จำนวนหลักที่ตรงของชุดที่ใกล้ที่สุด (0–6) ไม่ใช่เงินรางวัล · ค่าสุ่ม exact mean 1.495846, sd 0.717875
- Thompson sampling ด้วย σ ของ null และ prior `n0=48` ต่อ arm · อัปเดตเฉพาะ arm ที่ถูกเล่น · seed ของการเลือก
  arm มาจาก `SHA-256(target_date+protocol)` เพื่อให้ *การเลือก* reproducible แม้ผลจากโมเดลจะไม่
- protocol `rll-v1`: คำนวณครั้งแรกเมื่อมีคนอ่าน `GET /api/rll/formula?date=` (ไม่คำนวณตอนเปิดหน้า), prompt
  ลำดับตายตัวพร้อม no-reuse list, parse เข้ม 5 ตัวไม่ซ้ำ, retry ได้ครั้งเดียวเฉพาะ 429/5xx/timeout/parse,
  `INSERT OR IGNORE` → **ไม่มีทางสุ่มใหม่**, ล้มเหลวถูกเก็บเป็น `unavailable`
- เข้า Picks ผ่าน allowlist เฉพาะกลุ่ม RLL (edge 0, weight 1.0) พร้อม badge ทดลอง + ป้าย "ไม่มีหลักฐาน" ·
  เลขแนะนำยังไม่เกิดเพราะต้องมี ≥2 กลุ่มใน field เดียวกัน (ADR-0001) และ UI บอกตรง ๆ
- Backtest แสดงแถวเดียวแบบ prospective ("—" ทั้งอัตราถูกและ edge, expected = งวดหลังเปิดตัว × 5/10⁶)
- กำลังการทดลอง (simulated 1,200 reps): +100% ต้อง 120 งวด · +50% ต้อง 480 งวด (~20 ปี) · +25% ต้อง 960 งวด ·
  payout +100% ต้อง 1.57M งวด (~65,407 ปี) — สูตรนี้จึงเป็นทดลองถาวร
- ทดสอบแล้วจริง: call สด 4 ครั้ง HTTP 200 (17.4–23.9 วิ), `response_raw` 5,321 B ที่ sha256 ตรงกับที่บันทึก,
  อ่านซ้ำได้ record เดิมใน 3 วิโดยไม่เรียกโมเดล · `scripts/test_rll.py` 11/11 ·
  `scripts/test_rll_frontend_contract.js` 14/14 · suite อื่นคงเดิม
- เอกสาร: `docs/adr/0009-rll-live-llm-formula.md`, `PRD-rll-formula.md`, CLAUDE.md, README ทั้งสองภาษา ·
  ลบส่วน Luna ที่ค้างใน CLAUDE.md (โค้ดถูกลบไปแล้ว) และ bump cache token เป็น `rll2-20261103`

## 2026-11-03 — แก้ baseline ของ `dcFormulaBaseP` สำหรับ field รางวัลที่ 1 / pool

- `dcFormulaBaseP` ไม่มี case ของ `prize1_exact`, `pool6`, `pool6_14`, `pool_tail3`
  แล้วตกไปที่ `return 0` — "ไม่มี baseline" จึงอ่านเป็น "โอกาส 0%" และ hit ใด ๆ
  กลายเป็น edge บวกจนผ่าน gate ของ Picks (`decision-center.js` `edge>0`)
- เพิ่มสี่ field ด้วยสูตรเดียวกับ `FORMULA_BT_FIELD_META` และเปลี่ยน fallback เป็น
  `null` แบบเดียวกับ `back3` เพื่อไม่ให้ field ที่ไม่รู้จักได้ edge จากเลข 0
- วัดจริง 42 สูตร × 200 งวด: เปลี่ยน 2 แถว (I1 pool6, HM pool6_14) — edge 0 → −0.168
  และ −0.066, weight 1.000 → 0.995 / 0.998, **gate flip 0** เพราะทั้งคู่ยัง 0 hit
  วันนี้จึงยังไม่ขยับ Picks; เคสที่แก้จริงคือ field ที่ baseline ใหญ่ (pool_tail3 81.4%):
  สูตรที่ถูก 50% เดิมได้ edge +50 (weight 1.8) ใหม่ได้ −31.4 (ตก gate)
- เพิ่ม `scripts/test_dc_formula_basep.js` เทียบทุก field กับ `_formulaBaselineForField`
  ที่ k=1,5,10 และพิสูจน์แล้วว่าใส่บั๊กกลับเข้าไปเทสต์แดง
- bump cache token เป็น `dcbasep-20261103`; JS suite เหลือ 5 ไฟล์ที่แดงอยู่ก่อนแล้ว
  (accessibility, astra_automation_ui, frontend_architecture, predict_mix_ui_contract,
  ux_audit_fixes) — Python suite เขียวทั้งหมด

## 2026-11-02 — ระนาบฟาโน v4 · self-seed แทน incumbent v1–v3 (ADR-0008)

- v4 สร้าง incumbent เองในโมดูล: greedy weighted pair-cover (beam เดิม เลือกทีละเลข
  จากมวลคู่ที่ยังไม่ถูกครอบคลุม, tie-break จาก seed ของงวดเป้าหมาย) แล้วขัดเกลาด้วย
  coordinate ascent — provenance `optimizer_base_version: 'self-seeded'` พร้อม
  `optimizer_seed_score` / `optimizer_base_score`
- ลบ `build_v1`/`build_v2`/`build_v3`, `VERSION_V1..V3`, `NAME_V1..V3`,
  `OPTIMIZER_RANDOM_STARTS` — `_best_uncovered_candidate`/`_tie_key`/`BEAM_WIDTH`
  ยังอยู่เพราะเป็น seed ของ v4 แล้ว ไม่ใช่ของ v2 · record เก่ายังอ่านได้ด้วย
  version string เดิม
- เพิ่ม `scripts/test_fano_v4_self_seed.py` ที่เรียก `build()` และ
  `formula_forecast()` จริง (เคสเดิม: ลบ v3 แล้ว suite เขียวแต่ runtime พัง)
  และแทน `test_fano_beam_search_parity.py` ด้วย `test_fano_optimizer_parity.py`
- Re-baseline 24 งวด (2025-11-16 … 2026-11-01): คะแนน pair-cover เฉลี่ย
  1.14019 → 1.14055 · เลขตรงเดิม 18/24 งวด เหลือ 4.25/5 เฉลี่ย · hit รางวัลที่ 1
  ตรง 0/0 (ยังไม่มีหลักฐานทางบวกหรือลบ) · เวลาสร้าง 0.32 → 0.28 วินาที
- seed แบบ "8 พอร์ตสุ่ม perturb" ที่ ADR ร่างไว้ถูกวัดก่อนแล้วพบว่าทำคะแนนตก
  1.16% (แย่ลง 22/24) จึงไม่ใช้ — เก็บผลไว้เทียบใน ADR-0008 และใน `.scratch/`

## 2026-10-15 — ระนาบฟาโน v4 · Variable Neighborhood Cover

- ต่อจากพอร์ต v3 ด้วย deterministic simulated annealing ที่ลองเปลี่ยนทีละ 1–3
  หลักหรือแทนเลขทั้งชุด เพื่อหนี local optimum จากการปรับทีละหลักอย่างเดียว
- ลองซ้ำ 5 รอบด้วย seed จากงวดเป้าหมายและ fingerprint ประวัติก่อนงวด แล้ว
  ขัดเกลาพอร์ตแต่ละรอบด้วย coordinate ascent; คงกติกา pair-cover, เลขไม่ซ้ำ
  5 ชุด และ Hamming distance อย่างน้อย 3
- Formula, Backtest และทะเบียนทดลองใช้ v4; v1–v3 ยังแยกไว้เทียบผลอนาคต
- อัปเดต PRD, UI, cache token, README และ Wayfinder map
- No tests or backtests were run for this change.

## 2026-10-15 — ระนาบฟาโน v3 · Joint Pair Cover

- เปลี่ยนสูตรหลักเป็นการปรับเลขทั้งพอร์ต 5 ชุดร่วมกัน โดยให้คะแนนจากน้ำหนัก
  รูปแบบเลขคู่ที่ครอบคลุมในตำแหน่งทั้ง 15 คู่
- ใช้ deterministic multi-start coordinate ascent จาก v1, v2 และชุดเริ่มต้นสุ่ม
  12 ชุด; รักษาระยะ Hamming ระหว่างเลขอย่างน้อย 3
- หน้า Formula และ Backtest ใช้ v3; ทะเบียนอนาคตยังแยก v1 และ v2 เพื่อเทียบรุ่น
- อัปเดต PRD, UI, API guard, README และ Wayfinder map
- No tests or backtests were run for this change.

## 2026-10-15 — ระนาบฟาโน v2 · ถ่วงน้ำหนักคู่

- เปลี่ยนสูตรหลักจากการเลือก codeword 5 ชุด เป็น greedy weighted pair-cover:
  นับรูปแบบเลขสองหลักตามคู่ตำแหน่งทั้ง 15 คู่จากประวัติก่อนงวด แล้วเลือก
  candidate ทีละชุดโดยอัปเดตคู่ที่ครอบคลุมแล้ว
- ใช้เลข 0–9 ได้ทุกตำแหน่ง, alpha=0.5 smoothing, beam search width 512
  และเว้นระยะ Hamming ระหว่าง candidate อย่างน้อย 3
- คง v1 ในทะเบียนทดลองเป็นอีกวิธี เพื่อให้อ่านรายการเดิมได้และเปรียบเทียบรุ่น
  ใหม่ในงวดอนาคต; หน้า Formula และ Backtest ใช้ v2
- ปรับ PRD, คำอธิบายหน้าเว็บ และรายงานรุ่นสูตรให้ตรงกับกติกาใหม่
- No tests or backtests were run for this change.

## 2026-10-15 — ระนาบฟาโน v1 · สมมติฐาน

- เพิ่มสูตรทดลองแยกในหน้าสูตร: จัดอันดับเลขสองอันดับต่อหลักจากประวัติทั้งหมด
  แล้วสร้าง 5 candidate จาก Fano incidence codewords; ใช้ข้อมูลก่อนงวดเป้าหมายเท่านั้น
- เชื่อม Backtest แบบ walk-forward และทะเบียนทดลองอนาคต K=5 โดยวัดเฉพาะรางวัลที่ 1
  ตรง 6 หลัก เทียบ baseline 5/1,000,000 และไม่รวมใน consensus Picks
- ระบุชัดว่าการันตี 27 ใบของ Lotto อังกฤษ 6/59 เป็นการถูกอย่างน้อย 2 ลูก
  ไม่ใช้กับหวยไทย และ Fano ไม่ได้พิสูจน์ว่าเพิ่มโอกาสถูกรางวัลที่ 1
- ระบุเพิ่มเติมว่าสูตรในแอปยืม incidence มาทำ codebook เท่านั้น ไม่ได้ใช้
  โครงสร้างในภาพที่ให้จุดแทนเลขเป็นคู่และเส้นแทนตั๋วหกลูก
- บันทึกกติกาและข้อจำกัดไว้ที่ `PRD-fano-plane-hypothesis.md`

## 2026-10-14 — Luna v1 in normal formula Backtest

- Added Luna's canonical five-number forecasts to the ordinary formula
  Backtest, generated on the server from all valid first-prize draws before
  each historical target date.
- Scored only exact six-digit first-prize hits and displayed the 5/1,000,000
  random baseline, Wilson intervals, and a sample-size warning. Luna remains
  outside combined Picks and secondary-prize scoring.
- No historical Backtest or tests were run for this change.

## 2026-10-14 — Luna v1 in formula calculation

- Added Luna v1 as a selectable formula group, calculated from every accessible
  valid first-prize draw strictly before the selected target date.
- The read-only calculation reuses Luna's existing smoothed last-digit model and
  five-prefix sampler; it does not register forecasts or score past outcomes.
- Initially kept Luna out of normal formula Backtest and consensus Picks; the
  later Backtest integration is recorded above. The card labels its history,
  smoothing, prefix policy, and experimental status.
- No tests or backtests were run for this change.

## 2026-10-14 — Luna v1 first-prize hypothesis

- Added a server-generated prospective method using a smoothed final-digit
  count from every accessible prior draw; unsupported prefix digits remain
  uniform and five prefixes are sampled without replacement.
- Prospective Astra/Sigma base models and Luna use the full accessible valid
  first-prize history; Sigma H/D retain their fixed 24-draw signal window.
  Normal Astra reporting keeps its existing limit.
- Added Luna to the explicit experiment action and both registry views. No
  historical backtest, real prediction or tests were run for this change.




## 2026-10-14 — Frontend architecture ownership

- One shared GET/POST API client; successful refresh invalidates query records.
- Separate API/source data and feature UI stores with private backing values.
- Private Astra UI state, shared chart/report facades and Decision Center domain entry point.
- Architecture checks enforce network/state ownership and cover query races and UI isolation.
- Verification: 35 JavaScript suites passed; fixture-only browser startup and Astra/Sigma routing showed no console errors.
- Existing calculations, target semantics and saved-report schemas remain intact.


## 2026-10-14 — Shared data status, report lineage and frontend modules

- Read-only `/api/data-status`: latest draw, per-category structural coverage,
  invalid/duplicate/future date rows, stale marker, cache digest and checked time.
- Method guide and explicit draft/saved report labels; immutable appended browser
  snapshots, first Decision Center report per target, available provenance and JSON export.
- Split page and formula code into classic-script modules; manifest and HTML share
  one order/version, and synthetic tests consume the same source files.
- Structured safe API errors, partial-category Predict status and truthful refresh errors.
- Verification: 34 JavaScript suites and 44 targeted synthetic Python tests passed; fixture-only browser startup and Astra selection showed no console errors.
- Updated architecture and English/Thai usage docs. Existing formulas and holdout
  decisions unchanged; no data refresh, real inference or publication performed.


## 2026-10-08 — astra automation: งวดใหม่ → cache → รายงานถาวร (local delivery)

ขอบเขตที่อนุมัติใน `PRD-astra-automation.md`: รับเฉพาะงวดที่ใหม่กว่าแคชเดิม แล้วคำนวณ frozen astra สำหรับงวดอนาคต ไม่แก้ผลเก่า ไม่ backtest/tune/เปิด holdout และไม่แทน ranker เดิม

- เพิ่ม `astra_source.py`, `astra_storage.py`, `astra_automation.py`; worker ผูก FastAPI lifespan ตรวจทุก 900 วินาที มี durable deadline, shared OS writer lock, retry/catch-up oldest-first สูงสุด 4 งวดต่อรอบ และ kill switch `ASTRA_AUTO_ENABLED=0`
- ใช้ปฏิทิน GLO และผลจาก Sanook; ตรวจวัน/จำนวน/รูปแบบ/ความไม่ซ้ำก่อน append, รองรับข้อความท้ายบทความที่ขึ้นบรรทัดใหม่โดยไม่ตัดเลขเกินทิ้ง; คงทุก byte ของผลเดิม
- เก็บ snapshot แบบ immutable ใน `astra_runtime/automation.sqlite3`, อ่านกลับตรวจ exact key/payload; GET `/api/astra/automation` ไม่ poll/infer/write; แท็บ astra ใช้รายงานบันทึกก่อน และแยก manual ว่า “ยังไม่บันทึก”
- รองรับงวดเลื่อนด้วยปุ่มเลือกเฉพาะ astra ไม่เปลี่ยน shared date; strict schema/provenance และ stale-request/ABA guards; ทดสอบ keyboard/light/dark/mobile; assets `hermes44`
- ทดสอบจริง: Python 177 cases/13 suites ผ่าน; Node 30/31 ไฟล์ผ่าน เหลือ docs contract เดิม 2 ข้อใน CLAUDE.md ที่ห้ามแก้; UI เดิม 448 + automation 224 synthetic cases
- วงจรแหล่งจริงรอบสำเร็จ: เพิ่มเฉพาะ 2026-09-16 และ 2026-10-01, cache 781 → 783 rows; คำนวณ 1 ครั้ง บันทึก 1 snapshot สำหรับ 2026-10-16 เมื่อ 2026-10-08T18:21:05.026539+07:00 ใช้ข้อมูลถึง 2026-10-01; repeat tick ไม่เรียกแหล่งข้อมูล/คำนวณซ้ำ
- ยืนยัน actual API/DOM: 25 เลขตรงกับ snapshot ทุกตัว ไม่มี inference เพิ่ม, SQLite ไม่เปลี่ยนระหว่างอ่าน; รายงานเดิมและ source ที่ป้องกัน 7 ไฟล์ hash ไม่เปลี่ยน; หลักฐานอยู่ `.scratch/astra-automation-2026-10-08/`
- งานอัตโนมัติทำเฉพาะตอน backend/เครือข่ายพร้อม ไม่ต้องเปิดแท็บค้าง แต่ไม่ใช่บริการ 24/7; ยังไม่ stage/commit/push/deploy; synthetic tests ไม่พิสูจน์ความแม่น

## 2026-10-08 — astra-v1: สูตรทดลองแยก 7 หมวด (local delivery)

อ้างอิง `PRD-astra.md` ที่เจ้าของอนุมัติ: เพิ่ม `astra.py`, read-only `GET /api/predict/astra?date=YYYY-MM-DD`, CLI `scripts/predict_astra.py --target-date YYYY-MM-DD` และแท็บ **astra** ในหน้าทำนาย-สูตร จำนวนเลข 5/2/2/1/5/5/5 แยกรางวัลที่ 1, หน้า3, ท้าย3ทางการ, ท้าย2, ที่2, ที่3 และที่4 ไม่ใช่ pool รวม

- สูตรคงที่: ประวัติที่มีอยู่ไม่เกิน 200 งวด, อย่างน้อย 20 งวดใช้ได้ต่อหมวด, positional smoothing + adjacent-digit backoff และน้ำหนักตามอายุงวดที่ล็อกก่อนอ่านผลจริง แต่ละงวดมีมวลน้ำหนักเท่ากันไม่ว่าหมวดนั้นมีกี่รางวัล
- ค้น top-k แยก last-digit state พร้อม numeric dominance guard: reviewer พบว่าคะแนน prefix ต่างกันอาจรวมเป็น exact tie หลังบวก suffix จึงเพิ่ม regression แบบ exhaustive ครบโดเมน 6 หลักและแก้การ prune โดยไม่ปัดคะแนนหรือเปลี่ยนสูตร
- API/CLI ปฏิเสธวันนี้/อดีต/วันที่ไม่ canonical ก่อนเปิดไฟล์; missing/invalid cache fail closed ไม่ refresh ไม่สร้างผลรางวัล และไม่ใช้ loader เดิมที่ดึงข้อมูลได้
- UI แสดง 7 หัวข้อเสมอ, provenance/cutoff/counts, ป้ายทดลอง, loading/error/empty/partial, ป้องกันผลเก่าทับงวดใหม่, escape ข้อมูล และรองรับ keyboard/light/dark/mobile; static asset version `hermes42`
- ไม่เปลี่ยน `/api/predict/all`, Prize1 ranker, `analyzer.py`, `formula-engine.js`, Mix/Picks/Buy Plan หรือหลักฐาน holdout เดิม; ไม่อ้างความแม่นจาก synthetic tests
- หลักฐาน: engine 38 tests, API/CLI 10 tests, UI 448 synthetic cases; Chrome fixture-only ที่ 375/767/768/1280/1440px ไม่มี overflow; known documentation contract failures 2 ข้อใน `CLAUDE.md` ยังอยู่นอกขอบเขต
- สถานะส่งมอบ: focused independent re-review APPROVE แล้ว; รัน CLI ครั้งเดียวเมื่อ 2026-10-08T15:14:18.312300+07:00 สำหรับ target 2026-10-16 ได้ครบ 25 เลข; cutoff ทุกหมวด 2026-09-01 มีคำเตือนข้อมูลเก่า; cache hash ก่อน/หลังตรงกัน ไม่มี write/network attempts; รายงานอยู่ `.scratch/astra-2026-10-08/astra-v1-2026-10-16.json`; ยังไม่ commit/push/deploy

## 2026-08-11 — HyperUI design system port (light-first + dark toggle) — gold brand primary



เริ่ม rollout "ใช้ HyperUI คุม theme ทุกโปรเจค" ที่ lottery_stats (ทำกับ switch-wr-tool → portfolio-tracker → printer-monitor มาก่อน) — ตามสกิล `hyperui-spa-theme-port` + canonical spec · grilling ครบ 3 ข้อ (ล็อกใน `.scratch/hyperui-redesign/issues/02`):



- **D1 — single brand primary = GOLD:** light ใช้ `#b45309` (amber-700 อ่านบนขาว) / dark ใช้ `#ffd60a`; `--accent` น้ำเงินถูกปลดจากบทบาท interactive → กลายเป็นทอง (sweep blue-accent rgba → gold-soft) · **กลุ่มสีสูตรคง hex เดิม** (semantic ไม่แตะ)

- **D2 — dark = HyperUI gray** มาตรฐานข้ามโปรเจค (#111827/#1f2937/#374151) แทน #161618 family เดิม

- **D3 — เดินทั้งใบ** (ตั๋ว 03→07) รีวิวรวม



**สิ่งทำ:** re-value token ทั้งชุด (เก็บชื่อ var เดิม เปลี่ยนค่า) ใน `:root` (light) + `[data-theme='dark']` · เพิ่ม `--gold-soft`/`--fill` + status `--*-soft`/`--*-text` · เลิก glass/blur → flat (sidebar ทึบ) · sweep white-rgba + pastel dark-only (ปุ่ม/tab/digit/table/input) · theme bridge: no-FOUC inline script ใน index.html + `localStorage['lottery_theme']` (default light) + ปุ่ม toggle 🌙/☀️ ใน sidebar footer + `_applyTheme/getTheme/toggleTheme` ใน app.js



**Verify:** node suite 17/17 เขียว · headless-CDP: default light (body gray-50) → toggle dark (#111827) → reload คงอยู่ → กลับ light · predict render · **0 JS errors** · bump `?v=hermes3 → hermes5`



**รายละเอียด:** `docs/design/hyperui-v2-tokens.md` (port specifics + known follow-ups)





## 2026-08-11 — Hermes ท้าย3 ×2: HM2 (ใต้ดิน · ท้าย 3 ของ pool 1-4) + HM3 (ทางการ · เลขท้าย 3 ตัว 4,000฿) — ทดลองถาวรทั้งคู่



PRD: `PRD-hm2-hermes-tail3.md` · กำเนิดจากผลจริงของ HM (ถูก 2/457 = 6.6× chance) — เจ้าของเห็นว่ากลไกจับสัญญาณจริงแต่เป้าเต็ม 6 หลักโหดเกินไป → แตกเป้าท้าย 3 ตัว 2 สนาม: (1) **ใต้ดิน** (ท้าย 3 ของ pool 1–4, ~64/1000 — ถูกบ่อย ~700 เท่า, mark "ใต้ดิน" ติดชื่อตามเจ้าของสั่ง) (2) **ทางการ** (เลขท้าย 3 ตัว `back3_1`/`back3_2` · 4,000฿ — ออกรางวัลแยกอิสระ uniform → ungateable by construction)



**สูตร:** `_hermesTail3Formula` (HM2) — weighted digit freq เฉพาะตำแหน่งท้าย (3,4,5) ของ pool 1-4 (65 เลข, 5:2:1) → ประกอบ 3 หลัก 10 ชุด round-robin (K=8) · `_hermesOfficialTail3Formula` (HM3) — กระจกเงา: เฉพาะตำแหน่งหน้า (0,1,2) → ยิง field `back3` เดิม (board ที่ C3 อยู่แล้ว — ไม่สร้าง field ใหม่, กติกาคงที่ข้อ 1 ผ่าน) · field ใหม่ `pool14_tail3` (board "Pool 1-4", baseline 1−(1−0.0639)^k ≈ 48.3%/งวด ที่ k=10 — คาด ~221 ครั้ง/457 งวด)



**หมายเหตุคณิตศาสตร์ (เอกสารตามจริง):** candidate 0–7 ของ HM2 ซ้อนกับ tail3 ของ HM พอดี (lap=0 round-robin + ranking ตำแหน่งท้ายชุดเดียวกัน — ตามโครงสร้าง ไม่ใช่บั๊ก) · ชุด 8–9 (lap=1) ต่าง → HM2 มี candidate ใหม่ 2 ชุด; จุดขายคือเป้าอ่อนลง (ถูกบ่อย) ไม่ใช่กลไกใหม่



**ผลจริง (วัดตรง engine + ข้อมูลจริง, 457 งวด):** HM2 ถูก **203 ครั้ง** (คาด chance 220.9) = **0.92×** — pct 44.4% vs baseline 48.3% → **edge −3.9pts** (−1.7σ — อยู่ใน noise ตามที่ PRD ประกาศล่วงหน้า; ถูกบ่อยจริงแต่ไม่เหนือสุ่ม) · HM3 ถูก **9 ครั้ง** (คาด chance 9.1) = **0.99×** — pct 1.97% ≈ chance 1.98% เป๊ะ (ยืนยันฟิสิกส์ "ออกรางวัลแยกอิสระ"; ตาราง board เดิม baseline k/10 = 1.0% → edge +1pt หลอกที่เตือนไว้ — ความจริงคือ edge ≈ 0) · **ข้อสังเกตซื่อตรง:** HM เต็ม 6 หลักเคยเหนือ chance 6.6× แต่ HM2 ซึ่งใช้สัญญาณเดียวกันกลับ 0.92× → โน้มว่า 6.6× ของ HM คือโชค ไม่ใช่สัญญาณจริง — คำตัดสิน ทดลองถาวร ไม่เปลี่ยน



**พื้นผิว:** การ์ดอธิบายวิธีคิด 3 การ์ด (HM/HM2/HM3 — note "สำหรับหวยใต้ดิน (ท้าย 3 ตัว)" บน HM2, "ออกรางวัลแยกอิสระ → chance ล้วน" บน HM3) · batch ทำนาย + badge ทดลอง (group 'HM' — reuse สี/กลไกเดิม, ไม่แตะ `_GRP`/`BP_GROUP_MAP`) · backtest: แถว HM2 (board "Pool 1-4", typeLabel "ท้าย3 ใต้ดิน") + แถว HM3 (board 3-digit exact เดิม) · ตารางเปรียบเทียบ Board Pool 1-4 เดิม guard `length===6` (preds 3 หลักไม่ถูกนับ — กัน 0/457 หลอกตา) · สรุป tab สูตรคำนวณ label → "สูตร Hermes (pool 1-4)" · `_formulaTargetLabel` เพิ่ม pattern ทางการ/ใต้ดิน (เรียงก่อน /Pool 1-4/) · `_formulaConsensusType` รู้จัก "ท้าย" (ไทย)



**เทส:** `scripts/test_hermes_tail3.js` ใหม่ (49 checks: K=8 / ตำแหน่งท้าย-หน้าแยกพิสูจน์ด้วย flip-fixture / candidate 0 = "013" คำนวณมือ / overlap ≤ 8 กับ tail3(HM) / HM3 distinct เต็มชุด / batch / hit / label / cards / bpGroups) + อัปเดต `test_hermes_pool14.js` (การ์ด 1 → 3 ใบ) · suite **17 ไฟล์เขียว** · browser verify ครบ · bump `?v=hermes2 → hermes3`



**หมายเหตุ dev:** ไม่แตะ app.js เลย (group key / BP_GROUP_MAP / DC_RECO_FIELDS เดิมครอบคลุมหมด) — การ์ด/แถว/table ได้เองจากกลไกเดิม





## 2026-08-08 — Hermes Pool 1-4 (HM): สูตรทายเลขเต็ม 6 หลัก เป้า pool รางวัล 1–4 — ทดลองถาวร



PRD: `PRD-hermes-pool-1-4.md` · สเปกตกลงผ่าน grilling ครบ 5 ข้อ (ล่าโจ๊กเกอร์ cover / 66 เลขเคร่งครัด ไม่รวมข้างเคียง / น้ำหนัก 5:2:1 ตามเงินจริง / เข้า batch ด้วย group `'HM'` / การ์ดอธิบายวิธีคิดบน tab สูตรคำนวณ — เจ้าของสั่ง) · ตอบเป้าหมาย "ทำนายเพื่อถูกรางวัลที่ 1/2/3/4"



**สูตร:** `_hermesPool14Formula` — นับความถี่รายหลัก (ตำแหน่ง 1-6) จาก pool รางวัล 2/3/4 ของงวดก่อนหน้า (65 เลข — `_buildPrize1to4Pool` คืน `[{num, w}]`, ไม่รวมที่1/ข้างเคียง/ที่5) **ถ่วงน้ำหนักตามมูลค่าเงินจริง 5:2:1** (prize2 ×1.0 / prize3 ×0.4 / prize4 ×0.2 — ค่าคงที่ design ประกาศล่วงหน้า ไม่ search ตาม ADR-0003) → จัดอันดับ 0–9 ต่อหลัก → ประกอบ 10 ชุดผ่าน `_imperialRoundRobin` (K=8) — ไม่ใช้เลขคณิต/วันที่ (อินพุต = งวดก่อนหน้า 1 งวดเท่านั้น) · **ทดลองถาวร** per ADR-0003 (J2 precedent: 457 งวด × 10 ชุด × 66/10⁶ ≈ 0.30 expected chance hits → ไม่มี gate แยกฝีมือจากโชคได้)



**ผลจริง (ยืนยันด้วยสคริปต์ตรง — engine จริง + ข้อมูล API, 457 งวดที่มี pool 1-4):** ถูก **2 ครั้ง** (คาดโดยบังเอิญ 0.30) — `685863` @ งวด 01/02/2024 และ `086093` @ งวด 30/12/2021 **ทั้งคู่เป็นรางวัลที่ 4 (40,000฿)** · pct 0.438% vs baseline 0.066% → **edge +0.37%** (~6.7× อัตราสุ่ม; P(≥2 hits | λ=0.30) ≈ 3.7%) — น่าสนใจแต่ n=2 เล็กเกินกว่าจะสรุป → คำตัดสินทดลองถาวรไม่เปลี่ยน · ตารางเปรียบเทียบ Board Pool 1-4 (50 งวดล่าสุด): 0 hit ทุกสูตร (I1/I2/J2/Mix/Hermes) = "เทียบไม่ได้" ตามที่ PRD ประกาศ — 2 hits อยู่นอก window นี้



**Refactor group key (กัน H ปน — mine ที่เจอตอน grill):** `dcRecommendedNumbers` (app.js) เปลี่ยน extraction เป็น `fr.group || name[0]` — Hermes carry `group:'HM'` → 'H' (มิสเตอร์ซี) ไม่เข้า `experimentalGroups` → เลขแนะนำของมิสเตอร์ซีไม่ติดป้ายทดลองปลอม (H-pollution test) · `_formulaGroupKey` รู้จัก 'HM' (การ์ดไม่ตก data-group='A' ไปปนพื้นบ้าน) · `_GRP['HM']` + `BP_GROUP_MAP.HM` สี `#2dd4bf` (drift-guard `test_bp_group_map_sync.js` บังคับ sync) · `bpGroupsForSources` รู้จัก prefix HM



**พื้นผิว:** การ์ดอธิบายวิธีคิด 4 ขั้นตอน (tab สูตรคำนวณ — panel `formula-results-HM` ใหม่ + dropdown "HM · Hermes Pool 1-4 (ทดลอง)", render เป็น section แยกแบบ I/J) · batch ทำนาย (การ์ด + badge ทดลอง) · backtest แถว field **`pool6_14`** (board "Pool 1-4", baseline 66/10⁶ ต่อ candidate) + **ตารางเปรียบเทียบ Board Pool 1-4** (`_renderPool14Comparison` — ทุก pool6 producer วัดซ้ำกับ hit-set 66 เลข เกณฑ์เดียวกัน) · เข้า Picks/เลขแนะนำ computation ระดับเดียวกับ J2 (pool6 family ไม่อยู่ใน `DC_RECO_FIELDS` — design เดิม ไม่แก้)



**เทส:** `scripts/test_hermes_pool14.js` ใหม่ (40 checks: pool builder/น้ำหนัก 1.0-0.4-0.2/10 ชุด K=8/distinct จาก I1-I2-J2-Mix/skip/H-pollution/backward-compat group key/การ์ด/bpGroupsForSources) + อัปเดต `test_tycoon_formula.js` (trust groups = J + HM) · suite **15 ไฟล์เขียว** · browser verify ครบ (dropdown/การ์ด/backtest/ตารางเปรียบเทียบ — 0 hit 50 งวด แสดงผลถูก, ไม่มี console error) · bump `?v=macos6 → hermes1`



**หมายเหตุ dev:** `_renderBtTable` ตัวจริงอยู่ที่ **app.js** (formula-engine.js มี `_renderBtTableLegacy` = dead code) — boardOrder ต้องเพิ่ม 'Pool 1-4' และเรียก `_renderPool14Comparison` ที่ app.js; ถ้าจะแตะตาราง backtest ระวังเผลอไปแก้ Legacy



## 2026-07-09 — จัดชุดซื้อ: อธิบายเหตุผลรายเลข/รายบาท (explainability layer)



จัดชุดซื้อ: อธิบายเหตุผลรายเลข/รายบาท — group dots, strength word (หนุนแรง/กลาง/เบา), ⭐ เลขแนะนำ, และแถวกาง "ทำไมได้เลขนี้/เงินเท่านี้" ทั้งโหมดแทงรายเลขและลอตเตอรี่ใบ. Display-only, ไม่แตะ logic เลข/เงิน. เพิ่ม helper `bpGroupsForSources`/`bpStrengthWord`/`bpRowExplainHtml`/`bpTicketExplainHtml`; ทดสอบใน test_buyplan_build.js (+25) / test_buyplan_ticket.js (+6).



## 2026-07-09 — จัดชุดซื้อ (Buy Plan): แผนใช้เงินจริง + EV คู่ + ledger บาท — ISSUE-17→20



PRD: `PRD-buy-plan-tab.md` · ADR: `docs/adr/0004-buy-plan-tab-dual-ev-and-honest-pnl.md` (2 โหมดแยกกัน, EV คู่ทฤษฎีนำ, บันทึกล็อกเป็น ledger บาทจริง) · glossary ใน `CONTEXT.md`: จัดชุดซื้อ, ชุดซื้อ, EV คู่, แก้เอง (ตกลงผ่าน grilling ก่อนเขียนโค้ด) · หน้า sidebar ที่ 5 (`page-buyplan`, `loadBuyPlan`) · client-side ล้วน ใช้ fetch ที่ Decision Center ทำอยู่แล้ว ไม่มี endpoint ใหม่



**ปรัชญา (ADR-0004):** หน้านี้ตอบคำถามที่หน้าอื่นไม่ตอบ — "มีงบ X ควรซื้ออะไร ตัวละเท่าไหร่ ระยะยาวเสียเท่าไหร่จริงๆ" · ledger บาทสะสมมักโชว์ยอดขาดทุนที่โตขึ้น = ฟีเจอร์ทำงานถูกต้อง ไม่ใช่บั๊ก (งานคือวางแผน+บัญชีที่ซื่อสัตย์ ไม่ใช่ภาพลวงกำไร)



**สอง seam บริสุทธิ์ (unit test แบบ vm-extract, fixture ล้วน ไม่แตะ DOM/network — `scripts/test_buyplan_build.js`/`_resolve.js`/`_ticket.js`):**

- `bpBuildPlan(input) → plan` — logic จัดสรรทั้งสองโหมดอยู่หลังฟังก์ชันเดียว

- `bpResolvePlan(plan, actualDrawRow) → resolution` — ผลลัพธ์เป็นบาทต่อแถว (stake × payout ที่ **freeze ไว้ในแผน**), net = returned − spent · reuse convention lookup ISO→แถวประวัติแบบไทย (`dcActualForDate`) จาก track record ของ Decision Center



**ISSUE-17 — หน้า + โหมดแทงรายเลข:** budget (ปุ่มด่วน 200/500/1,000 + พิมพ์เอง) + risk preset คุมเฉพาะสัดส่วนเงิน 2 หลัก (`bottom2`+`prize1_last2`) ต่อ 3 หลัก (`back3`) — เซฟ 80/20, กลาง 50/50, ใจถึง 20/80 (risk ไม่เปลี่ยนว่าเลือกเลขไหน) · จัดสรรตามคะแนน Pick (`dcBuildScoreRows`) ×1.5 boost เลขแนะนำ, ขั้นต่ำ 20฿/ปัด 10฿/สูงสุด 10 เลขต่อ tier, ต่ำกว่าขั้นต่ำตัดทิ้งแล้วเกลี่ยใหม่, เศษปัดไปเลขอันดับ 1 → รวมเท่างบเป๊ะ · EV คู่: ทฤษฎีล้วน (baseline 1/100, 1/1000) นำเสมอ −5%/บาทที่ ×95/×950, adjusted (`p = baseline + Edge`) เตือน "อาจเป็น noise ไม่ใช่กำไร" เมื่อ ≥0 · ป้ายทดลองส่งต่อจากสูตร J ไปแถวในแผน (ADR-0003, แสดงผลอย่างเดียว) · config (payout/min/round/ticket price) + prefs (mode/budget/risk) ใน localStorage



**ISSUE-18 — แก้ก่อนเซฟ + ล็อก + resolve บาท + ledger:** ทุกแถวแก้ได้ (เปลี่ยน stake / ลบ [ไม่เกลี่ยใหม่ ผู้ใช้คุมเอง] / เพิ่มเลขเอง) ติดป้าย **แก้เอง** เก็บผ่าน save→resolve เพื่อแยก P/L ระบบล้วนกับที่คนแก้ · ปุ่ม "บันทึกชุดนี้" (ไม่ auto-save — บันทึกการตัดสินใจของผู้ใช้ ไม่ใช่ความเห็นระบบ) freeze mode/budget/risk/date/ทุกแถว/config-by-value/EV ณ ตอนเซฟ ลง `lottery_buyplan_history` (key แยกจากทุก snapshot store เดิม) · immutable หลังเซฟ ลบได้ทั้งชุดเท่านั้น — config เปลี่ยนทีหลังไม่แตะ P/L ที่บันทึกไว้ (พิสูจน์ใน browser: เปลี่ยน pay2→80 แผนที่เซฟยังจ่าย ×95) · `bpResolvePlan` hit เป๊ะต่อชนิด (`bottom2` vs 2ตัวล่าง, `prize1_last2` vs ท้าย2 ที่1, `back3` vs ท้าย3 ที่1) + `bpLedger` สะสม "ซื้อ N ชุด รวม X ได้คืน Y = net −Z" เทียบ random-play · resolve อัตโนมัติตอนเปิดหน้า



**ISSUE-19 — โหมดลอตเตอรี่ใบ (ตั๋วออนไลน์):** งบ→จำนวนใบเต็มที่ราคาที่ตั้ง · `bpMergeTicketCandidates` รวมเลข 6 หลักจาก I/J2 `pool6` + ทำนายรางวัลที่ 1 (beam) + **Mix (เป็น source มีป้ายชื่อ ไม่ใช่กลุ่มสูตร** — กันนับสูตรแม่ซ้ำ) · จัดใบตาม risk: เซฟ = กระจายท้าย 2 ต่างกัน, ใจถึง = อัดใบซ้ำใบบนสุด, กลาง = ระหว่างกลาง · ทุกใบมีบันได เต็ม6 → ท้าย3 → ท้าย2 สำหรับตอนตั๋วหมด · `bpComputeTicketEv`: ตารางรางวัลรัฐบาลจ่ายคาดหวัง **48฿/ใบ** (6M + 2×100k + 5×200k + 10×80k + 50×40k + 100×20k + หน้า3/ท้าย3/ท้าย2) = −40% ที่ 80฿ โชว์เทียบ −5% ของแทงรายเลข (~8 เท่า/บาท) · `bpResolveTicket` เทียบตารางเต็ม (ที่1/ข้างเคียง/ที่2–5/หน้า3/ท้าย3/ท้าย2, รางวัลซ้อนได้ตามกติกา, prize4/5 เป็น string คั่น space) — งวดที่ไม่มีคอลัมน์ Sanook ติดธง **unverifiable** ไม่นับเป็นพลาด · `bpLedger` random-play เป็น mode-aware (−32฿/ใบ ตั๋ว vs −5%/บาท แทงเลข) · บันทึกแผนตั๋วต้องเก็บ `qty`+`ladder` (บั๊กที่เจอตอน verify: mapping เดิมตกไป ทำให้ resolve นับผิด — แก้แล้ว)



**ISSUE-20 — ปุ่มเชื่อมจาก Mix + เอกสารปิดงาน:** ปุ่ม "จัดชุดซื้อจากเลขชุดนี้ →" บน hero หน้า Mix (`bpFromMix` → เปิดโหมดลอตเตอรี่ใบ, banner "มาจากหน้า Mix") — budget-cuts ของ Mix ไม่ถูกแตะ (แค่เพิ่มปุ่ม ไม่แก้ logic) · อัปเดต CLAUDE.md (pages list 7 + section Buy Plan), DEVELOPMENT_PLAN.md (Phase 7), CHANGELOG นี้ · ตรวจ glossary CONTEXT.md ตรงกับที่สร้างจริง



**CSS/assets:** block `.bp-*` ใหม่ท้าย `app.css` (ตาม macOS dark palette) · bump `?v=buyplan1→4` ครบ 3 ไฟล์ทุกรอบที่แก้



## 2026-07-08 — สูตร Mix "ไม่รู้ซื้อเหี้ยไรดี" + หน้าใหม่ "ไม่รู้ซื้ออะไรดี"



Glossary ใหม่ใน `CONTEXT.md`: ไม่รู้ซื้อเหี้ยไรดี (Mix), ไม่รู้ซื้ออะไรดี (page) — สเปกทั้งหมดตกลงผ่าน grilling ก่อนเขียนโค้ด



**สูตร Mix (meta-formula):** สร้างเลข 6 หลัก ~10 ชุดจากการ**โหวตรายหลัก**ของผลลัพธ์ทุกกลุ่มสูตร A–J (ไม่รวมหน้าทำนาย/Predict) — `_mixCompute`/`_computeMixRow` ใน `formula-engine.js` · กติกา: หนึ่งกลุ่ม = หนึ่งเสียงต่อหลัก (normalize มวลโหวตต่อกลุ่ม, ไม่ถ่วง Edge — Edge ข้าม field เทียบกันไม่แฟร์และเสี่ยง overfit) · หลัก 1–3 ฟังเฉพาะ `front3` (D, F) กัน I/J2 ครอบครึ่งหน้า, fallback ไป I/J2 เมื่อ front3 ว่างทั้งหมด · หลัก 4–6 ฟังทุก field ที่ map ท้ายเลขได้ (top3/back3/back3exact ชิดขวา, bottom2/prize1_last2 → หลัก 5–6, bottom2_unit → หลัก 6, prize1_last4_digits ตัดหลักแรกทิ้ง) + เลขเต็ม I/J2 · ประกอบชุดผ่าน `_imperialRoundRobin` (K=8) เหมือนกลุ่ม I



**จงใจไม่เข้า Picks/เลขแนะนำ (กัน double-count):** Mix เป็นอนุพันธ์ของทุกกลุ่ม ถ้าเข้าเลขแนะนำจะเห็นด้วยกับสูตรแม่ตัวเองเสมอ — บังคับด้วยโครงสร้าง: ไม่อยู่ใน `_computeFormulasBatch` เลย ผู้บริโภคต้องเรียก `_computeMixRow` เพิ่มเอง (มีแค่ backtest กับหน้าใหม่) พิสูจน์ใน browser: `dcComputeFormulaResults` 41 แถวไม่มี Mix, `dcRecommendedNumbers` ไม่มี Mix · **ไม่ติดป้ายทดลอง** (ตัดสินใจใน grilling): ความเป็น "สายสนุก" สื่อผ่านหน้าแยกของตัวเองแทน



**Backtest:** แถว `ไม่รู้ซื้อเหี้ยไรดี · เลขเต็ม6หลัก` field `pool6` group badge "MIX · รวมทุกสูตร" (สีทอง `#f2ca73`) — เข้าตารางเฉพาะงวดที่มี pool6 producer (เงื่อนไขเดียวกับที่ I/J ข้ามงวดไร้ข้อมูล Sanook เพื่อ baseline แฟร์) · ทดสอบจริง 20 งวด: 0 hits, edge −0.2% (ตามคาด — pool6 hit หายากพอๆ กับ I1/I2)



**หน้าใหม่ "ไม่รู้ซื้ออะไรดี" (sidebar ที่ 4, `page-mix`, `loadMixPage` ใน `app.js`):** 6 ส่วน — (1) hero เลขอันดับ 1 ใหญ่ + 9 ชุดรอง (2) ผังโหวตรายหลัก 6 ช่อง โชว์เลขผู้ชนะ+กลุ่มที่โหวต+% (3) มิเตอร์ฉันทามติ = ค่าเฉลี่ยสัดส่วนกลุ่มที่โหวตเลขผู้ชนะต่อหลัก (4) Track Record แยก localStorage `lottery_mix_snapshots` (cap 60, auto-save ทุกครั้งที่เปิดหน้า, hit = 1 ใน 10 ชุดตรง pool รางวัลที่ 1–5) + trend chart rolling 5 งวด (5) เลขตัดงบน้อย (ตัดหัว/ท้ายชุดอันดับ 1 — ติดป้าย "ไม่ใช่ Pick" กันสับสนกับหน้าสรุปงวดนี้) (6) ปุ่มสุ่มหยิบ 1 ใบถ่วงน้ำหนักตามอันดับ · CSS ใหม่ block `.mix-*` ท้าย `app.css` · bump `?v=mix-page1` ครบ 3 ไฟล์



**หมายเหตุ dev:** เปลี่ยน port ใน `.claude/launch.json` เป็น 8510 เพราะ 8509 ถูกยึดโดยโปรเซสเก่าที่ระบุตัว/ปิดไม่ได้ (netstat ชี้ PID ที่ไม่มีอยู่แล้ว)



## 2026-07-08 — เจ้าสัว (Group J): สูตรจากการค้นหาระบบตัวแรก + ป้ายทดลอง — ISSUE-13→16



PRD: `PRD-group-j-tycoon-formula.md` · ADR: `docs/adr/0003-group-j-promotion-gate-and-experimental-participation.md` (gate เข้มแบบ train/validation/holdout, ป้ายทดลอง = แสดงผลอย่างเดียวไม่ gate การมีส่วนร่วม) · glossary ใหม่ใน `CONTEXT.md`: เจ้าสัว (Group J), ทดลอง, Promotion Gate, Holdout



**ที่มา:** กลุ่มสูตรแรกที่ได้จาก**การค้นหาระบบ** (systematic search เหนือครอบครัวสูตรเลขคณิตที่ประกาศไว้ล่วงหน้า — เลขจากงวดก่อนหน้าเดียว + วันที่งวดเป้าหมาย, atom แบบเดียวกับกลุ่ม D) แทนที่จะเป็นภูมิปัญญาพื้นบ้านหรือ hand-tuned — ทำให้ overfitting เป็นความเสี่ยงหลักตั้งแต่ต้น (FABLE ตายเพราะแบบนี้มาแล้ว) จึงตกลง gate เข้มกว่าเดิมก่อนเริ่มค้นหา: แบ่ง train(464)/validation(150)/holdout(127) จาก 742 คู่งวด ประเมิน holdout ครั้งเดียวจบแล้ว "ใช้ไปแล้ว" ห้ามค้นซ้ำจนกว่าจะมีงวดใหม่สะสม



**ISSUE-13 — J1 เจ้าสัว (ท้าย 2 ตัว) + สร้างกลไกป้ายทดลองจริงครั้งแรก:** prototype search (`scripts/proto_group_j_bottom2_search.py`, ลบแล้ว) ค้นหา 165 สูตรเลขคณิต ได้ finalist `pad2(|BK2 − DSUM|)` (BK2 = ท้าย3ชุด2ของงวดก่อน, DSUM = วัน+เดือน+ปี พ.ศ.2หลัก ของงวดถัดไป — เพิ่ม `_dsumValue` helper แยกออกจาก `_claudeFormulas` ของกลุ่ม D เพื่อใช้ร่วมกัน ไม่ใช่คำนวณซ้ำสองที่) — **train Edge +0.72%, validation Edge +1.67%, holdout Edge −0.21% (1/127 hit) ไม่ผ่าน gate ชัดเจน ไม่ใช่กรณีก้ำกึ่ง** ตาม ADR-0003 decision #5 สูตรที่ไม่ผ่าน gate ยังคงขึ้นระบบติดป้าย**ทดลอง**แทนการลบ (ต่างจาก FABLE) แม้ concept ทดลองจะถูกกำหนดไว้ในกติกาคงที่ตั้งแต่ต้น แต่ไม่เคยมีกลไกแสดงผลจริง — เพิ่ม `trust` field บนผล formula, badge สีเหลืองอำพัน (`.trust-badge` ใน `app.css`) ที่ dropdown กลุ่มสูตร/แถว backtest/การ์ดหน้าทำนาย, `_GRP['J']` badge ใหม่ (สีเขียวมรกต `#10b981` ไม่ซ้ำกลุ่มอื่น)



**ISSUE-14 — ส่งต่อป้ายทดลองไปยัง Picks และเลขแนะนำ:** `dcBuildScoreRows` (Pick aggregation, หน้า Decision Center ใหม่เท่านั้น — เวอร์ชัน `*Old` ที่ freeze ไว้มีจุดเรียก `add()` หน้าตาเหมือนกันเป๊ะ ต้องแก้ด้วย sed ระบุเลขบรรทัดแทน string-match เพื่อไม่ให้โดนแก้ผิดตัว) เก็บ `trust` แบบ "ใครสนับสนุนสูตรทดลองสักตัวก็ติดป้าย" (ไม่ใช่ต้องทุกตัว) ทั้งสองจุดที่เรียก `add()` (ทาง `formulaResults` ตรงที่มี edge gate และทาง `formulaMatches` ที่ไม่มี gate) · `dcRecommendedNumbers` เช็คว่ากลุ่มที่เห็นตรงกันมีกลุ่มทดลองปนไหม · เป็นป้ายแสดงผลอย่างเดียว ไม่แตะ score/rank ใดๆ (พิสูจน์ด้วย regression test เทียบค่าที่คำนวณมือ)



**ISSUE-15 — J2 เจ้าสัว (เลขเต็ม 6 หลัก / pool6):** ใช้ `_buildPrize1to5Pool`/`_digitPosFreq`/`_imperialRoundRobin` ร่วมกับกลุ่ม I โดยตรง (ไม่ก็อปปี้) ผสม 80% ความถี่ + 20% ความใกล้เคียงกับ atom ของกลุ่ม J เอง (`|BK2 − DSUM|` จาก J1) แทนเลขคณิตกลุ่ม D ที่จักรพรรดิทองคำใช้ — จงใจให้ต่างจาก I1/I2 เพื่อไม่ให้เลขแนะนำนับ J ซ้ำกับ I โดยไม่ได้ตั้งใจ (ยืนยันด้วยเทสว่า candidate ต่างกันจริงบนข้อมูล realistic) **ติดป้ายทดลองถาวร**ตาม ADR-0003 — pool ~456 งวด 10 candidate คาดถูกโดยบังเอิญไม่ถึง 1 ครั้งตลอดประวัติศาสตร์ ไม่มี gate ใดแยกฝีมือจากโชคได้ในสนามนี้ ไม่ต้องเพิ่มกลไกป้ายใหม่ ใช้ของ ISSUE-13 ต่อได้เลยตามที่ตั้งใจไว้



**ISSUE-16 — เอกสาร + ลบไฟล์ throwaway:** บันทึกผลตัวเลขจาก prototype search ลงถาวรใน `CLAUDE.md`/`DEVELOPMENT_PLAN.md`/`CHANGELOG.md` (ที่นี่) แล้วลบ `scripts/proto_group_j_bottom2_search.py` และ `scripts/NOTES-group-j-bottom2-search.md` ตามธรรมเนียม prototype skill



**ทดสอบ:** TDD ทุก issue — `test_tycoon_formula.js` (9 checks: arithmetic ตรง, skip เมื่อข้อมูลขาดไม่มี fallback, D1 regression หลัง prefactor, integration กับ `_computeFormulasBatch`, `_GRP.J` สีไม่ซ้ำ, badge render ทั้ง `_mkFormulaCard`/`_renderBtTable`), `test_experimental_badge_propagation.js` ใหม่ (21 checks: propagation "any" semantics ทั้งสองทาง, regression คะแนน/อันดับไม่เปลี่ยนเมื่อไม่มีสูตรทดลอง), `test_tycoon_pool6_leg.js` ใหม่ (15 checks: candidate ถูกต้องตรงกับคำนวณมือ, distinct จาก I1/I2, skip guards, integration) · แก้ตามไปด้วย: `DC_RECO_PRODUCER_GROUPS.bottom2` เดิม 7 ผิดตั้งแต่ J1 ขึ้นระบบ (ตอนนี้มีผู้ผลิตจริง 8 กลุ่ม) — จับได้จาก drift-guard test ของมันเอง (`test_reco_producer_groups.js`) ไม่ใช่บั๊กที่มองข้าม · verify ใน browser จริง (preview tools) ทุก issue: J1/J2 โชว์ทั้งหน้าทำนายและตาราง backtest พร้อม badge ทดลอง, บังคับ fixture ผ่าน `dcScoreHtml`/`dcRecoCardHtml` จริงในเบราว์เซอร์ยืนยัน badge render ด้วย CSS ที่คำนวณถูกต้อง (พื้นหลังอำพัน, border-radius 999px), ไม่มี console error ตลอด



## 2026-07-07 — Rebrand "สรุปงวดนี้" + เลขแนะนำ (cross-formula convergence) — ISSUE-8→12



PRD: `PRD-decision-center-rebrand-recommended-number.md` · ADR: `docs/adr/0001` (นิยาม convergence) + `docs/adr/0002` (ห้ามยกเว้น backtest) · glossary ใหม่ใน `CONTEXT.md`: เลขแนะนำ, Formula group, Field type



**นิยามเลขแนะนำ (ตกลงผ่าน grilling ก่อนเขียนโค้ด):** เลขที่ **2+ กลุ่มสูตรตัวอักษรต่างกัน** (A–I, key ด้วย `name[0]`; X ทั้งหมด = กลุ่ม F/Codex เดียว) ทายตรงกันเป๊ะทั้งเลขและ **field type** (ห้าม merge ข้าม field แม้ยาวเท่ากัน — ต่างจาก `dcConsensusCandidates` เดิมที่ merge และถูกคงไว้ไม่แตะ) · สูตรย่อยกลุ่มเดียวกันตรงกันไม่นับ (I1+I2 ไม่ใช่ 2 กลุ่ม) · ผลตามมาที่ยอมรับ: `pool6`/`back3`/`prize1_last4_digits`/`bottom2_unit` มีผู้ผลิตกลุ่มเดียว จึงไม่มีทางเกิดเลขแนะนำ (structural ไม่ใช่ hardcode) · จัดอันดับ: จำนวนกลุ่ม desc → combined Edge desc → เลข asc · ไม่มีเลขเข้าเกณฑ์ = empty state ตรงๆ ห้าม backfill



**ISSUE-8 — แท็บ (OLD VER):** ก่อน rebrand ก๊อปหน้าสรุปงวดนี้เดิมทั้งหน้าเป็นแท็บย่อยที่ 4 (ฟังก์ชัน `*Old` ~30 ตัว + div id `-old`) เพื่อให้ rebrand แตะหน้าหลักได้อิสระ · บั๊กที่ review จับได้แล้วแก้: CSS class โดน rename ผิด (`dc-snapshot-list-old` ไม่มี rule ใน app.css → layout พัง) และ OLD VER แชร์ key `lottery_dc_snapshots` กับหน้า live ทำให้ปุ่มลบของ OLD VER ลบ Track Record จริงด้วย → แยกเป็น `lottery_dc_snapshots_old` seed ครั้งเดียวผ่าน flag `_seeded` (null-check เฉยๆ จะ reseed ทันทีหลัง clear — เจอเองตอน verify)



**ISSUE-9 — เอนจิน + UI หลัก:** `dcRecommendedNumbers(formulaResults,btMap)` pure function ใหม่ · บอร์ด `.dc-reco-*` บนสุดของหน้า (การ์ดต่อ field, explainer "A + D เห็นตรงกัน", ปุ่มดูเลขอื่นที่เข้าเกณฑ์, coverage badge x/5 นับเฉพาะ field ที่มีสิทธิ์) ใช้ token ธีมเดิมล้วน · แก้จาก review: explainer ต้อง map X→F ก่อน sort (ไม่งั้นได้ "G + H + F") · **พบ+แก้บั๊ก cache:** `app.css` ไม่มี `?v=` มาก่อน browser เสิร์ฟ CSS เก่าแบบเงียบๆ — เพิ่ม cache-bust ให้ครบ 3 ไฟล์ + บันทึกใน CLAUDE.md



**ISSUE-10 — Track Record + Edge ของตัวเอง:** auto-snapshot เก็บ top เลขแนะนำต่อ field (`s.reco`) · badge ถูก/ไม่ถูก/รอผลต่อรายการใน Track Record (reuse `dcCheckHit` เดิม) · baseline ใหม่ตามจำนวนกลุ่มผู้ผลิต: `dcRecoBaseline = C(G,2) × pRandom² × 100` (pRandom = 1/100 สำหรับ field 2 หลัก, ~5/1000 สำหรับ 3 หลัก) — ยิ่งหลายกลุ่มผลิต convergence ยิ่งเกิดง่าย บาร์ยิ่งสูง · Edge = hit rate จริง (unconditional ต่องวดที่มีผล) − baseline แสดงเป็นการ์ดแยก ไม่ปนกับ Edge สูตรหรือ Final Confidence · **บั๊กที่ review จับได้แล้วแก้:** นับกลุ่ม bottom2 ผิดเป็น 6 จริงๆ คือ **7** — สูตร E สายมูปล่อย `field:'bottom2'` ผ่าน dynamic loop (`f.name+…`) grep ตรงๆ เลยนับไม่เจอ → แก้เป็น 7 (baseline 0.21%) + เพิ่ม `scripts/test_reco_producer_groups.js` รัน engine จริงใน vm เทียบค่าคงที่กับความเป็นจริง กัน drift ในอนาคต



**ISSUE-11 — กราฟแนวโน้มเลขแนะนำ:** `dcRecoHitRateTrend` convention เดียวกับกราฟ Pick (resolved-only, 20 งวดล่าสุด, rolling 5) แต่ (ก) งวดถูกถ้าเลขแนะนำ ≥1 ตัวถูก (ข) **งวดที่ไม่มีเลขแนะนำถูกตัดออก ไม่นับเป็นพลาด** (สัญญาณที่ไม่ได้ทายอะไรพลาดไม่ได้ — deviation จาก spec ตรงตัวที่จงใจและติดป้ายใน UI) · canvas แยกจากกราฟ Pick (เส้นทอง) ไม่ merge · refactor จาก review: แยก `dcRollingRate` ใช้ร่วมสองกราฟ (OLD VER คง inline เดิม)



**ISSUE-12 — แถบเทียบเลขแนะนำ vs Pick อันดับ 1:** `dcRecoTopOverall` (comparator เดียวกับใน field: กลุ่ม → edge → เลข, tie-break ตัวที่สามเพิ่มตาม review) + `dcRecoCompareStripHtml` แสดงเคียงกัน verdict = เขียว (ตรงกัน) / ≠ (คนละเลข) · อ่านจากผลที่คำนวณแล้วเท่านั้น ไม่ fetch เพิ่ม ไม่แตะ `dcBuildScoreRows` · rename `dcRecoExplainHtml`→`dcRecoExplainText` (คืน plain text แต่ชื่อ Html ล่อให้เกิดบั๊ก escape ในอนาคต)



**ทดสอบ:** TDD ทุก issue (เทสเขียน red ก่อนฟังก์ชันเกิด) — `test_recommended_numbers.js` (23 checks), `test_decision_track_record.js` ขยาย 25→45, `test_reco_producer_groups.js` ใหม่ (7) · verify ใน browser จริงทุกขั้น: convergence จริงบน bottom2 (A+D+F → "62") และ front3 (D+F → "471"), Hit/Miss/Pending ถูกต้องกับ snapshot สังเคราะห์งวดที่มีผลจริง, กราฟ rolling ให้ [100,50,66.7] ตาม pattern ที่ inject, strip โชว์ทั้งเคสตรง (=เขียว) และไม่ตรง (62≠642), OLD VER ไม่กระทบทุกรอบ, ไม่มี console error



## 2026-07-07 — จักรพรรดิ/จักรพรรดิทองคำ: แก้ candidate กระจุกตัว รอบ 2 (round-robin ต่อหลัก)



**ทำไมต้องแก้รอบ 2:** รอบแรก (ด้านล่าง, `PRD-imperial-formula-candidate-diversity.md`) วัดผิดมิติ — average pairwise Hamming distance ขยับขึ้นจริง (1.80→2.53) แต่ user ตัดสิน "กระจุกไหม" จาก **ความหลากหลายต่อหลัก (ต่อคอลัมน์)** ซึ่งยังต่ำอยู่ (ครึ่งนึงของหลักมีแค่ 2-3 ตัวไม่ซ้ำจาก 10 candidate) user ส่งภาพผลรางวัลที่ 4 จริงมาเทียบ ("กูอยากได้แบบนี้") ซึ่งแทบทุกหลักไม่ซ้ำกันเลยตลอดทั้งชุด ดู `PRD-imperial-formula-diversity-round-robin.md` สำหรับ grilling session รอบ 2 เต็ม (4 คำถาม — ตกลงเป้าวัดใหม่เป็น "จำนวนหลักไม่ซ้ำต่อตำแหน่ง", ตกลง K=8 จาก 10 (ไม่ใช่ K=10 เต็ม เพราะจะทำให้ freqScore ไม่มีผลต่อว่าหลักไหนโผล่เลย เหลือแค่ตัวเรียงลำดับ), พบปัญหา performance ของแนวทาง cartesian ที่ top-8 (8⁶=262,144 ชุด/ครั้ง) จึงเปลี่ยนสถาปัตยกรรมทั้งหมด)



**แก้:** ลบ `_imperialCandidates`/`_imperialDiverseSelect` (กลไกรอบ 1) ทิ้งทั้งคู่ แทนที่ด้วย `_imperialRoundRobin(rankedPerPosition, topN=10, K=8)` — สร้าง candidate ตรงจาก ranked list ต่อหลัก (ไม่มี cartesian pool เลย): candidate `i` หลัก `p` = อันดับที่ `(i%K + floor(i/K)*(p+1)) % K` ของหลักนั้น การันตี K=8 หลักไม่ซ้ำต่อตำแหน่งแบบเป๊ะด้วยการสร้าง (ไม่ใช่ fallback/relax แบบรอบ 1) เร็วกว่าเดิมมาก (O(topN×6) ไม่ขึ้นกับ K) — candidate 0 ยังเป็นอันดับ 1 (เก่งสุด) ทุกตำแหน่งเหมือนเดิม `_imperialFormula` ใช้ ranking ความถี่ล้วนจาก `_digitPosFreq` ตรงๆ ส่วน `_imperialGoldFormula` ปรับ blend จาก "ทั้งชุด 6 หลัก" เป็น **ต่อหลัก** (80% ความถี่ + 20% ความใกล้เคียงต่อหลักกับเลขเป้าหมาย) เพื่อให้เข้ากับสถาปัตยกรรมใหม่ ยังคงต่างจากจักรพรรดิจริง (ยืนยันด้วยเทส "genuinely disagree")



**ยืนยันด้วยข้อมูลจริง (งวด 01/07/2026) — กระจายเต็มตามเป้า:** จำนวนหลักไม่ซ้ำต่อตำแหน่งของทั้ง I1 และ I2 เป็น **`[8,8,8,8,8,8]`** ทุกตำแหน่ง (จากที่รอบ 1 ยังเหลือ `[1,3,3,2,2,3]`/`[1,2,2,2,2,2]`) — ตัวอย่างจริง I1: `482455 256024 324349 507197 910663 678988 749201 861776 227681 300906` (candidate 0 เหมือนรอบ 1 เป๊ะ ตามที่ตั้งใจไว้ว่าตัวเก่งสุดต้องไม่เปลี่ยน)



**Edge:** รัน backtest จริงกับ 455 งวดเทียบรอบ 1 (before) vs รอบ 2 (after) — จักรพรรดิทองคำยังคง 0/455, edge −0.1679% เท่าเดิม ส่วนจักรพรรดิขยับจาก 0/455 (−0.1679%) เป็น **1/455, edge +0.0519%** — ขยับขึ้นจากการที่ candidate set เปลี่ยนไปโดนเลขนึงเข้าพอดี 1 งวด ไม่ใช่หลักฐานว่าสูตรแม่นขึ้นจริง (baseline คาดหวัง ~0.76 ครั้งถูกจาก 455 งวดอยู่แล้ว 1 ครั้งยังอยู่ในกรอบ noise ปกติเป๊ะ) รายงานตามจริงตามธรรมเนียมโปรเจกต์ ไม่ได้ตั้งใจไล่ตัวเลขนี้



**ทดสอบ:** เขียนเทส TDD ก่อนแก้โค้ด เขียน `scripts/test_imperial_formula.js` ใหม่เกือบทั้งไฟล์ (unit test ตรงของ `_imperialRoundRobin`: candidate 0 = อันดับ 1 ทุกตำแหน่งเสมอ, ไม่มีแถวซ้ำ, กระจายเป๊ะ K=8 ต่อตำแหน่ง, อันดับ 8-9 ไม่โผล่เลย, ทดสอบกรณี worst-case ทุกตำแหน่งมี ranking เดียวกันเป๊ะยังไม่ซ้ำแถว (พิสูจน์ด้วยมือ+ยืนยันด้วยเทส ตรงตาม `999999 888888 777777 666666 555555 444444 333333 222222 876543 765432`), กรณี topN≤K, เช็คว่า `_imperialCandidates`/`_imperialDiverseSelect` ไม่เหลือในโค้ดแล้ว) ผ่านทั้งหมด พร้อม test เดิมทุกไฟล์ไม่มี regression



## 2026-07-07 — จักรพรรดิ/จักรพรรดิทองคำ: แก้ candidate กระจุกตัว (candidate diversity fix)



**สาเหตุ** (ผู้ใช้สังเกตเห็นเอง ระหว่าง grilling session): candidate ~10 ชุดที่ I1/I2 ให้มาแต่ละงวดคล้ายกันหมด ต่างกันแค่ 1-2 หลัก ขณะที่เลขรางวัลจริงกระจายเต็มทุกหลัก — สาเหตุคือ `_imperialCandidates` เดิมคัดมาแค่ top-2 ความถี่ต่อหลัก แล้วจัดอันดับด้วย freqScore รวม ทำให้ candidate อันดับรองๆ เป็นแค่ "เพื่อนบ้าน" ของจุดคะแนนสูงสุดจุดเดียว (สลับ 1-2 หลักจากตัวที่ดีที่สุด) ไม่ใช่การกระจายจริง ดู `PRD-imperial-formula-candidate-diversity.md` สำหรับรายละเอียดเต็มของ grilling session (7 คำถาม กว่าจะเจอ root cause นี้ — เริ่มจากถามว่าจะ retroactive-gate I1/I2 ไหม, ตัดสินใจไม่แตะเรื่อง label/gate รอบนี้, ปฏิเสธไอเดียเพิ่ม `pool_tail3` metric เพราะเข้าข่าย metric-shopping, จนมาเจอปัญหา clustering จริงจากที่ user สังเกต)



**แก้:** ขยาย top-2 → **top-3** ความถี่ต่อหลักใน `_imperialCandidates` (เพดาน candidate ก่อน dedupe จาก 64 เป็น 729) + เพิ่มฟังก์ชันร่วมใหม่ `_imperialDiverseSelect(candidates, scoreKey, topN, minDist=2)` — เดินตาม candidate ที่เรียงคะแนนมากไปน้อย เลือกตัวคะแนนสูงสุดก่อนเสมอ แล้วรับตัวถัดไปเฉพาะที่ห่าง (Hamming distance) จากทุกตัวที่เลือกไปแล้วอย่างน้อย `minDist` หลัก ถ้าเดินจนหมดแล้วยังไม่ครบ `topN` จะผ่อน `minDist` ลงทีละ 1 แล้วเริ่มใหม่ (ไม่มีทางคืนค่าน้อยกว่า topN ที่ขอ ถ้ามี candidate ไม่ซ้ำพอ) — `_imperialFormula` (จักรพรรดิ, ให้คะแนนด้วย `freqScore`) และ `_imperialGoldFormula` (จักรพรรดิทองคำ, ให้คะแนนด้วย `blended`) เรียกใช้ฟังก์ชันร่วมนี้แทนที่ `.sort().slice(0,topN)` เดิม



**ยืนยันแล้วว่า Edge ไม่เปลี่ยน (ตามที่คาดไว้ล่วงหน้า ไม่ใช่ผลข้างเคียงที่ไม่ตั้งใจ):** รัน backtest จริงกับข้อมูล 455 งวดที่มี Sanook ครบ เทียบ before (top-2, sort/slice ธรรมดา) vs after (top-3, diverse-select) ทั้งคู่ยังคง **0/455 ครั้งถูก, edge −0.1679%** เท่ากันเป๊ะทั้งก่อนและหลัง — ตรงตามที่ตกลงกันไว้ตอน grilling ว่าเพดาน edge ที่แท้จริงของสูตรที่อ้างอิงงวดก่อนหน้าเดียวควรใกล้ 0 อยู่แล้ว (หวยรัฐบาลออกแบบมาสุ่มจริง) งานนี้ไม่ได้ทำเพื่อไล่ edge แต่ทำเพื่อลบ artifact ที่ candidate กระจุกตัว



**ยืนยันด้วยข้อมูลจริง (งวด 01/07/2026):** จำนวนหลักที่ไม่ซ้ำกันต่อตำแหน่ง (position 1-6) ของ I1 จาก `[1,2,2,2,2,2]` (before) เป็น `[1,3,3,2,2,3]` (after) — กระจายมากขึ้นชัดเจนในตำแหน่งที่สัญญาณความถี่ไม่ได้เด่นสุดขั้ว ส่วนตำแหน่งที่ 1 (หลักแรก) ยังคงเหลือหลักเดียวทั้งคู่ เพราะสัญญาณความถี่ที่ตำแหน่งนั้นเด่นชัดมากจนเป็นตัวเลือกที่ดีที่สุดในทุก candidate จริงๆ (ไม่ใช่บั๊ก — diverse-select ยังให้น้ำหนักคะแนนก่อนเสมอ ไม่ใช่กระจายแบบสุ่มล้วน)



**ทดสอบ:** เขียนเทส TDD ก่อนแก้โค้ด เพิ่มใน `scripts/test_imperial_formula.js` (3 เช็คใหม่: diverse-select กระจายกว่า naive top-N จริง + เก็บตัวคะแนนสูงสุดไว้เสมอ, minDist ผ่อนอัตโนมัติเมื่อ candidate กระจายไม่พอ ไม่คืนค่าน้อยกว่า topN, `_imperialFormula` ต่อสายกับ `_imperialDiverseSelect` จริงบนข้อมูล realistic fixture ไม่ใช่แค่นิยามทิ้งไว้เฉยๆ) ผ่านทั้งหมด พร้อม test เดิมทุกไฟล์ (`test_codexpool_coeffs.js`, `test_codexpool_presets.js`, `test_pool_field_rename.js`, `test_decision_track_record.js`) ไม่มี regression



**หมายเหตุ verify:** ไม่สามารถเปิด browser preview ได้ตรงๆ ในรอบนี้ (พอร์ต 8509 ถูกใช้โดย session อื่นที่รันเซิร์ฟเวอร์อยู่ก่อนแล้ว) จึงยืนยันด้วยการเรียกฟังก์ชันตรงจาก Node กับข้อมูลจริงที่ดึงจากเซิร์ฟเวอร์ที่รันอยู่ (`/api/prize-history`) แทน — เทียบ before/after เห็นผลตรงตามคาด



## 2026-07-07 — ปรับปรุงหน้า "สรุปงวดนี้" (Decision Center): ตัดซ้ำซ้อน + track record + edge badge



**ตัดข้อมูลซ้ำซ้อน** (ตกลงกับ user ผ่าน grilling session ก่อนเริ่มโค้ด): รวม hero board (การ์ดบนสุด) กับ "Final Confidence Score" เป็นก้อนเดียว (เดิมแยก 2 ที่คำนวณจาก `scored` ตัวเดียวกันแต่โชว์คนละ layout) · ย้ายการ์ด "Prize1 เน้นสุด"/"เลขหนุนข้ามหมวด" จาก panel "Decision Center" (ถูกลบทั้ง panel) เข้า hero แบบละเอียด (ใช้ `predDetailHtml` แทน chip ธรรมดา) · ลบการ์ด "หน้า 3 เด่น" แยก (ซ้ำเป๊ะกับ "เลขหน้า 3 ตัว" ใน hero) · ลบการ์ด "Next Actions" (ข้อความ static ไม่เปลี่ยนตามข้อมูลจริง)



**เพิ่ม Track Record + กราฟแนวโน้มอัตราถูก:** เปลี่ยนปุ่ม "บันทึก Snapshot" (manual) เป็น **auto-save ทุกครั้งที่เปิดหน้า** (`dcAutoSaveSnapshot`, cap 20→60 รายการ, localStorage เดิม) · เพิ่ม `dcActualForDate`/`dcCheckHit`/`dcSnapshotResult` เช็คว่าเลขที่เคยแนะนำถูกผลจริงไหม (นิยาม: 6 หลักต้องตรง รางวัลที่ 1 เป๊ะ, 3 หลักถูกถ้าตรงกับ 1 ใน 5 ชุด 3 หลักที่ออกจริง (3บน/3หน้า×2/3หลัง×2), 2 หลักต้องตรง 2 ตัวล่างเป๊ะ, งวดที่ยังไม่ออกผล = "รอผล" ไม่นับรวมสถิติ) · รวม "Snapshot งวด" เดิมกับ track record เป็นการ์ดเดียว (แสดง badge ถูก/ไม่ถูก/รอผลต่อแถว) · เพิ่ม `dcHitRateTrend` (rolling 5 งวด, 20 งวดล่าสุดที่มีผล) วาดเป็น line chart ด้วย Chart.js ตัวเดิมที่มีอยู่แล้ว (`mkChart`)



**เพิ่ม edge badge ต่อเลขที่แนะนำ:** `dcBuildScoreRows` เก็บ `r.topEdge` (backtest edge สูงสุดจากสูตรที่หนุนเลขนั้น) แสดงเป็น badge สีเขียว/แดงตามเครื่องหมายต่อจาก score/100 ทุกจุดที่ใช้ `dcScoreHtml`



**ยืนยันแล้ว:** เขียนเทส TDD ก่อนแก้โค้ด (`scripts/test_decision_track_record.js`, 25 checks: `dcActualForDate`/`dcCheckHit`/`dcSnapshotResult`/`dcHitRateTrend` รวม edge case "รอผล" และ `take`-truncation, edge tracking ใน `dcBuildScoreRows`) ผ่านทั้งหมด พร้อม test เดิมทั้ง 4 ไฟล์ (`test_imperial_formula.js` ฯลฯ) ไม่มี regression · ตรวจใน browser จริงผ่าน preview tools: seed snapshot ย้อนหลังด้วยผลจริงจาก `/api/prize-history` verify ว่า hit-check ตรง (เช่น bottom2 งวด 16/06/2026 คือ "48" ตรงกับที่ทาย → ถูก, งวด 01/07/2026 bottom2 จริงคือ "62" ไม่ตรงกับที่ทาย → ไม่ถูก) และกราฟ rolling ให้ค่าตรงตามคำนวณมือ (100,100,100,100,80) · ไม่มี console error



**บั๊ก dev ที่เจอระหว่าง verify (ไม่ใช่บั๊กโค้ด):** `static/app.js` โหลดแบบไม่มี cache-busting query string (ต่างจาก `formula-engine.js?v=...`) ทำให้ browser ใช้ JS เก่าจาก cache ค้างแม้ server จะ serve ไฟล์ใหม่แล้ว (`curl` ยืนยันไฟล์ถูกต้อง แต่ `typeof dcAutoSaveSnapshot` ในเบราว์เซอร์ยัง `undefined`) — แก้โดยเพิ่ม `?v=dc-track-record1` ต่อท้าย `app.js` ใน `index.html`



## 2026-07-07 — แก้ total ของจักรพรรดิ/จักรพรรดิทองคำ ไม่ให้นับงวดที่ทายไม่ได้



**สาเหตุ:** ลองรัน backtest ด้วยข้อมูลย้อนหลังเยอะขึ้น (599 งวด แทน 200) เพื่อดูว่า edge ของจักรพรรดิ/จักรพรรดิทองคำ (ที่เท่ากันเป๊ะในผลก่อนหน้า) จะต่างกันไหมเมื่อมีข้อมูลมากขึ้น — พบว่า `total` ที่รายงาน (599) เจือจางด้วยงวดที่ไม่มีข้อมูล Sanook ในงวดก่อนหน้า (144 จาก 599 งวด) ซึ่งจักรพรรดิ/จักรพรรดิทองคำ**ทายไม่ได้ตั้งแต่แรก** (preds ว่างเปล่า) ไม่ใช่ "ทายแล้วพลาด" — แต่ `_computeFormulasBatch` เดิม push ผลลัพธ์เข้า backtest เสมอแม้ preds ว่าง ทำให้ถูกนับเป็น miss โดยอัตโนมัติ เจือจาง sample size ที่มีความหมายจริง



**แก้:** `_computeFormulasBatch`'s I-section เช็ค `if(_I.length)`/`if(_IG.length)` ก่อน push ผลลัพธ์ (ตรงกับที่ `_imperialCards` ฝั่งหน้า "ทำนาย" ทำอยู่แล้ว) — ยืนยันแล้วว่า `total` เปลี่ยนจาก 599 เป็น 455 (ตรงกับจำนวนงวดที่มีข้อมูล Sanook บนงวดก่อนหน้าจริง) โดยกลุ่มสูตรอื่นที่ไม่พึ่ง Sanook data (A-H) ยัง `total=599` เหมือนเดิมไม่กระทบ



**ผลลัพธ์ backtest ที่ 455 งวด (ข้อมูลเต็มที่มี):** จักรพรรดิ กับ จักรพรรดิทองคำ ยัง 0/455 ครั้งถูกทั้งคู่ edge เท่ากันเป๊ะ (−0.168%) — ไม่ใช่บั๊ก ยังเป็นผลจาก baseline ที่ต่ำมาก (~0.168%/งวด) ต่อให้มีข้อมูลเต็มที่ก็ยังมีโอกาสสูงที่จะเจอ 0 ครั้งถูกทั้งคู่ (ดูเหตุผลเต็มในรายการก่อนหน้า)



## 2026-07-07 — เพิ่มสูตรจักรพรรดิทองคำ กลุ่ม I (ISSUE-7)



**รีแฟกเตอร์:** แยก `_imperialCandidates(ranked)` ออกจาก `_imperialFormula` (cartesian expansion + dedupe ของเลข 2 อันดับแรกต่อหลัก) ให้ทั้งจักรพรรดิและจักรพรรดิทองคำเรียกใช้ร่วมกัน ไม่มี logic ซ้ำ — ยืนยันแล้วว่า จักรพรรดิ ให้ผลลัพธ์เหมือนเดิมทุกประการหลังรีแฟกเตอร์



**เพิ่ม `_imperialGoldFormula(prevRow, nextDay, nextMonth, nextYear2, topN)`:** ผสมคะแนน 80% ความถี่ (freqScore, normalize ด้วยคะแนนสูงสุดที่เป็นไปได้) + 20% ความใกล้เคียงกับเลขคณิต `(รางวัลที่1 + วัน×เดือน×ปี ของงวดถัดไป) mod 1,000,000` (สูตรเดียวกับกลุ่ม D) แสดงเป็น "I2 จักรพรรดิทองคำ" ทั้งในตาราง backtest (field `pool6`) และหน้า "ทำนาย" (การ์ดที่ 2 ใต้กลุ่ม I เดิม)



**บั๊กสำคัญที่พบระหว่างทดสอบกับข้อมูลจริง (ไม่ใช่แค่ fixture สังเคราะห์):** ออกแบบแรกใช้ "ความใกล้เคียง" แบบ exact-match ต่อหลัก (ตรงเป๊ะ=1 ไม่ตรง=0) — ทดสอบกับข้อมูลจริงพบว่าจักรพรรดิทองคำให้ผลลัพธ์**เหมือนจักรพรรดิทุกตัวอักษร** เพราะผู้สมัคร (candidate) มาจากเลข 2 อันดับแรกของความถี่เท่านั้น (สูงสุด 2 ตัวต่อหลัก จาก 10 ตัว) โอกาสที่เลขคณิตเป้าหมายจะตรงเป๊ะกับ 1 ใน 2 ตัวนั้นต่ำมาก ทำให้ closeness=0 ทุกชุดเสมอ คะแนนผสมเลยตกไปเป็นแค่ freqScore ล้วนๆ (20% ไม่มีผลจริงเลย) — แก้โดยเปลี่ยนเป็นระยะห่างเชิงตัวเลข `9-|เลขชุด−เลขเป้าหมาย|` ต่อหลัก (normalize ด้วย 54) แทน exact-match ยืนยันแล้วว่าหลังแก้ จักรพรรดิ กับ จักรพรรดิทองคำ ให้ candidate set ต่างกันจริงทุกงวดที่ทดสอบ (ทั้งจาก test script และเทียบกับข้อมูลจริงใน browser)



**หมายเหตุความจริงจาก manual browser check:** แม้ candidate set ต่างกันจริงทุกงวด แต่ edge ในตาราง backtest (หน้าต่าง 20/50/200 งวดที่มีในระบบ) ออกมาเท่ากันเป๊ะ — ไม่ใช่บั๊ก แต่เป็นผลจากคณิตศาสตร์: baseline ของ field `pool6` ต่ำมาก (~0.168%/งวด สำหรับเลข 6 หลักตรง pool ~168 เลข) ทั้งสองสูตรเลยได้ 0 ครั้งถูกในช่วงข้อมูลที่มี — เมื่อถูก 0 ครั้งเท่ากัน edge (`%แม่นจริง − baseline`) จะเท่ากันเสมอไม่ว่า candidate set จะต่างกันแค่ไหน (baseline ขึ้นกับจำนวนชุดทำนาย ไม่ใช่ตัวตนของชุด) ไม่ได้พยายามบิดข้อมูลให้ดูต่างกัน เพราะขัดกติกาข้อ 1



**ยืนยันแล้ว:** ทุก test script ผ่าน (`test_imperial_formula.js` 8 การตรวจสอบ รวมถึง distinctness proof บน realistic fixture, `test_codexpool_presets.js`, `test_codexpool_coeffs.js`, `test_pool_field_rename.js`), backtest table 40 แถว, หน้า "ทำนาย" กลุ่ม I มี 2 การ์ด (I1+I2), ไม่มี console error, standards/spec review (2 agent) ผ่านไม่มี hard violation



## 2026-07-06 — เพิ่มสูตรจักรพรรดิ กลุ่ม I (ISSUE-6)



**เพิ่ม 3 ฟังก์ชันใน `static/formula-engine.js`:** `_buildPrize1to5Pool(row)` (สร้าง pool จาก near1+prize2-5 ของงวดก่อนหน้าเดียว, ไม่รวม prize1) · `_digitPosFreq(pool6)` (นับความถี่เลขแต่ละหลัก 1-6 จาก pool, ranking พร้อม tie-break แบบเรียงเลขน้อยไปมาก — reusable, ISSUE-7 จะใช้ต่อ) · `_imperialFormula(prevRow, topN)` (เลือก 2 อันดับแรกต่อหลัก, ผสม cartesian ทั้ง 6 หลัก, คัดคะแนนรวมสูงสุด ~10 ชุด, คืนค่าว่างถ้าไม่มีข้อมูล pool)



**Wiring ครบทั้ง 2 จุด:** backtest table (แถว "I1 จักรพรรดิ" field `pool6` badge "I · จักรพรรดิ" สี `#c084fc`) และหน้า "ทำนาย" (dropdown กลุ่มสูตรใหม่ตัว I, panel `formula-results-I`, นับรวมในสรุปยอดสูตรทั้งหมด)



**บั๊กที่พบระหว่าง implement (คนละ workflow phase เจอเอง แก้เอง):** `String(v||'').padStart(6,'0')` ทำให้ field ว่างเปล่ากลายเป็น `"000000"` ปลอมที่ผ่าน regex `/^\d{6}$/` — แก้โดยเช็ค `.trim()` ว่าง**ก่อน** pad เสมอ



**Gap ที่พบตอน verify แล้วแก้เพิ่ม (main loop, หลัง workflow):** workflow เข้าใจผิดว่า wiring หน้า "ทำนาย" เสร็จแล้ว (เพราะเรียก `_computeFormulasBatch` ตรงๆ ทดสอบ) แต่จริงๆ ฟังก์ชันนั้นใช้แค่ฝั่ง backtest — หน้า "ทำนาย" จริงสร้างการ์ดเองแยกต่างหากผ่าน `runAllFormulas()`/`_codexCards`-style function คนละเส้นทาง เพิ่ม `_imperialCards(prevRow)` ตามแพทเทิร์นเดียวกับ `_codexCards` แล้ว wire เข้า `runAllFormulas()` จริง — พบว่าหน้า "ทำนาย" เดิมโหลดจาก `/api/history` (ไม่มีคอลัมน์ Sanook) เปลี่ยนเป็น `/api/prize-history` (superset คอลัมน์เดิมครบ + near1/prize2-5) แทน ไม่ต้องเพิ่ม fetch ใหม่



**ยืนยันแล้ว:** ทุก test script ผ่าน (`test_imperial_formula.js`, `test_codexpool_presets.js`, `test_codexpool_coeffs.js`, `test_pool_field_rename.js`), backtest table 39 แถว, หน้า "ทำนาย" กลุ่ม F/Codex ยังทำงานปกติหลังเปลี่ยน endpoint, ไม่มี console error



**ยังไม่ทำ:** ISSUE-7 (จักรพรรดิทองคำ — ผสม `_digitPosFreq` เดิมกับเลขคณิตกลุ่ม D)



## 2026-07-06 — ลบ FABLE ทั้งหมด (ISSUE-5)



FABLE ไม่ผ่าน promotion gate หลังจากพยายาม tune หลายรอบ (grid search, rolling W50/W100/W200, validation/live) — ตัดสินใจยกเลิกทั้งหมดแทนที่จะพัฒนาต่อ (ดู DEVELOPMENT_PLAN.md Phase 4)



**ลบ:** `fable_formula.py` ทั้งไฟล์ · 4 endpoints (`/api/fable`, `/api/fable-backtest`, `/api/fable-grid-search`, `/api/fable-holdout-report`) จาก `main.py` · ~600 บรรทัดของ FABLE UI/state/Lab ใน `static/formula-engine.js` · markup ของ FABLE tab ใน `static/index.html` · CSS ของ FABLE ใน `static/app.css` · การผูก FABLE เข้า Decision Center ใน `static/app.js` (API call, การ์ดแสดงผล, filter `startsWith('FB')` 2 จุดที่ไม่จำเป็นอีกต่อไป) · scripts ที่ทดสอบ FABLE (`scripts/test_fable_rolling_windows.py`, `scripts/test_fable_grid_search_rolling.py`)



**เก็บไว้ (ไม่ใช่ของ FABLE โดยเฉพาะ):** กลไก backtest ที่เทียบว่าเลขที่ทายตรงกับ pool รางวัล 1-5 ของงวดนั้นไหม — เปลี่ยนชื่อ field type จาก `fable6`/`fable_pool3` เป็น `pool6`/`pool_tail3` (และ `fablePool`/`fablePoolT3` เป็น `pool6Set`/`poolTail3Set`) ยืนยันด้วย regression test (`scripts/test_pool_field_rename.js`) ว่า baseline formula และ hit-check logic เหมือนเดิมทุกประการ ไม่มีผลกระทบต่อ backtest ที่มีอยู่



**อัปเดตเอกสาร:** CLAUDE.md และ DEVELOPMENT_PLAN.md ลบการอ้างอิง FABLE ที่ยัง active ออก แทนที่ด้วยบันทึกการยกเลิก + ชี้ไปยัง Phase 5 (จักรพรรดิ/จักรพรรดิทองคำ — ดู PRD-replace-fable-with-imperial-formulas.md)



**ยืนยันแล้ว:** app โหลดผ่าน, ไม่มี console error, ไม่มี "fable" หลงเหลือในโค้ด (`grep` ทั้ง repo), backtest table ยังทำงานปกติ (38 แถว A-H ครบ), Decision Center โหลดได้ปกติ



## 2026-07-06 — FABLE grid-search top-5 rolling compare + Group F coefficient presets



**ISSUE-1/2 (FABLE):** แยก `fable_rolling_windows()` ออกจาก `fable_backtest()` ให้ reuse ได้ (ผ่าน `_prepared` context กัน prep ซ้ำ) แล้วต่อยอดใน `fable_grid_search()`: หลัง evaluate 20 configs ด้วย train/holdout ตามเดิม เลือก **top 5 ตาม holdout score** (ไม่ใช่ `stable` flag เพราะวันที่ไม่มี config ไหนผ่านเลยก็ยังต้องเห็นตารางเทียบ) แล้วรัน rolling W50/W100/W200 เฉพาะกลุ่มนั้นผ่าน engine เดียวกับ `/api/fable-backtest?gate=true` (verify แล้วว่าตัวเลขตรงกันเป๊ะ ไม่มี logic สองชุด) ไม่มีการ persist ผลข้าม session ตามที่ตกลง



**ISSUE-3/4 (Formula Group F):** parameterize coefficient ของ `_codexPool`/`_codexFormulas` (เดิม hardcode 7 ค่า) เป็น `CODEX_DEFAULT_COEFFS` + เพิ่ม `CODEX_COEFF_PRESETS` 5 ชุด (baseline, recency-heavy, sameday-heavy, overdue-heavy, balanced) โผล่เป็นแถว `X10-X13` แยกในตาราง backtest หลัก (กลุ่ม D และสูตรพื้นบ้านอื่นไม่แตะ เพราะเป็นเลขคณิตตายตัว tune ไม่ได้จริง) หน้า "ทำนาย" ยังใช้ baseline อย่างเดียวเสมอ — ยืนยันด้วย `_codexCards`/`_codexFormulas` เส้นทาง predict ไม่อ้าง `CODEX_COEFF_PRESETS` เลย



**หมายเหตุ dev:** เจอ server ที่รันอยู่ (PID เก่า) ไม่มี `--reload` เลยเสิร์ฟโค้ดเก่าตอน verify ในเบราว์เซอร์ — ต้อง restart ผ่าน `.claude/launch.json`; และเจอ browser cache ค้าง static JS แม้ restart แล้ว ต้อง bump cache-busting query string ใน `index.html` (`?v=codex-presets1`)



## 2026-07-06 — แยกไฟล์ frontend + จัดระเบียบ path project



**แยก static/index.html (3006 บรรทัด) ออกเป็น 3 ไฟล์:**

- `static/app.css` — CSS ทั้งหมด (685 บรรทัด)

- `static/app.js` — core JS: init, api(), showPage/switchPredTab, loadXxx page loaders, Chart.js wiring (1750 บรรทัด)

- `static/index.html` — เหลือแค่ markup (568 บรรทัด)

- `static/formula-engine.js` — เดิม ไม่แตะ

- Script load order: formula-engine.js ก่อน app.js (app.js เรียก `init()` ท้ายไฟล์ที่ต้องพึ่งฟังก์ชันใน formula-engine.js)

- ยืนยันแล้ว: ไม่มีชื่อฟังก์ชันชนกันระหว่าง app.js/formula-engine.js, syntax ผ่าน, ทุก asset โหลด HTTP 200 ผ่าน server จริง



**ย้าย dev/debug script เข้า `scripts/`:** `debug.py`, `sweep.py`, `_rebuild_analyzer.py`, `test_scrape.py`, `test_multi_year.py`, `scrape_all.py` — เพิ่ม `sys.path` fix ให้แต่ละไฟล์ resolve project root เองเวลารันจาก `scripts/`



**จัดระเบียบ path — บังคับให้ lottery_stats มีแต่ไฟล์ของโปรเจกต์นี้เท่านั้น:**

- ลบ `tools/NewHireFormatter/` (C# HR tool ปนมา) — เช็คแล้วมีต้นฉบับอยู่ที่ `Desktop/claude/Codex/NewHireFormatter` แล้ว ลบสำเนาปลอดภัย

- ลบ `scripts/*bitn*.ps1` + ไฟล์เกี่ยวข้อง (network switch audit toolkit, 11 ไฟล์) — ไม่มีสำเนาที่อื่นในทั้ง workspace, ผู้ใช้ยืนยันให้ลบถาวรหลังเช็ค

- ย้าย `.streamlit/` เข้า `archive/` (config ของ Streamlit dashboard เก่าที่ archive ไปแล้วพร้อม `app.py`)

- ย้าย `app.py` (Streamlit เก่า, ไม่มีไฟล์ไหน import) เข้า `archive/`

- ลบไฟล์ log ค้าง: `enrich_err.txt` (0 byte), `enrich_log.txt`

- ย่อ `AGENTS.md` เป็น pointer ชี้ CLAUDE.md (เดิมเป็นสำเนา CLAUDE.md เวอร์ชันเก่าที่พูดถึง Watchlist/ML/8-pages ที่ถอดไปแล้ว — ข้อมูลขัดกัน)



**⚠️ ความผิดพลาดที่เกิดระหว่างทำ + วิธีแก้:** ตอนลบกลุ่มไฟล์ bitn เผลอลบ `scripts/run_here.ps1` ไปด้วย เพราะเห็นอยู่ติดกันใน listing แรกเลยเข้าใจผิดว่าเป็นไฟล์ในกลุ่มเดียวกัน — ทั้งที่จริงเป็นไฟล์ของโปรเจกต์นี้ (root `run_here.bat` เรียกใช้ตรงๆ) ไฟล์เดิมไม่อยู่ใน git กู้คืนต้นฉบับไม่ได้ **เขียนใหม่แทนที่** โดยอิงพฤติกรรมจาก `run.bat` (หา venv ที่ `%LOCALAPPDATA%\lottery_stats_runtime\.venv`, ติดตั้ง `requirements-api.txt`, รัน uvicorn) เพิ่มส่วนสร้าง venv อัตโนมัติตามที่ `run.bat` comment ใบ้ไว้ว่า `run_here.bat` ทำหน้าที่ "automatic setup" — ไฟล์ใหม่ผ่าน PowerShell syntax parse แล้ว แต่**ยังไม่ได้รันทดสอบจริงแบบ end-to-end** ควรลองรัน `run_here.bat` เองอีกครั้งเพื่อยืนยัน



## 2026-07-03 — macOS Dark restyle + UX audit fixes

- Restyle ทั้งแอปเป็น macOS dark: vibrancy sidebar + traffic lights, system-blue accent, segmented-control tabs, push buttons, translucent scrollbars

- แก้จาก UX audit: font-size ฐาน 17px (เดิมเล็กสุด ~10px), toast แจ้งเมื่อ API error, confirm ก่อนลบ FABLE snapshot, disabled button state, sticky table header ทึบแสง

- แก้ sub-tab สูตรที่เยอะเกิน (11 ปุ่ม) → รวม 8 กลุ่มสูตรหลักเป็น dropdown เดียว, เหลือปุ่มแยกแค่ ALL/FABLE/Backtest

- เหตุผลเลข FABLE จาก `title` tooltip (hover-only) → ปุ่มกดเปิด/ปิดข้อความ (keyboard/touch เข้าถึงได้)

- แก้ `launch.json` ให้ชี้ venv python ที่ถูกต้อง + `--app-dir lottery_stats --reload`



## 2026-07-02 — FABLE Phase 4 (4.5–4.13) + Gate Hardening + Decision Center rehearsal



**Signals เพิ่มทีละสัญญาณ พร้อม experiment:**

- `near_miss`: เลขใกล้ ±1 และเลขซ้ำใน pool history

- `slice_transition`: pattern ข้ามงวด head3→tail3, tail3→tail2

- `diversity_penalty`: greedy ranking ลด prefix/suffix ซ้ำในชุด final picks

- `draw_day`: แก้บั๊ก "เลือกงวด 1 ส.ค. กับ 16 ส.ค. ได้เลขเดิม" — เพิ่มน้ำหนักเลขจาก pool ของงวดในอดีตที่ slot วันตรงกัน (1.0) + เดือนตรงกัน (+0.6) คูณ recency; ยืนยันว่า `/api/fable?date=` ให้ผลต่างกันตามวันที่แล้ว



**Runtime optimization:** precompute pool/date arrays แทนเรียก `_draw_pool()`/`iterrows()` ซ้ำทุกงวด, cache `_neighbor_map`/`_all_slices` แทน regenerate — เร็วขึ้น 13–26% (ยืนยัน edge ตัวเลขไม่เปลี่ยนก่อน-หลัง)



**Gate hardening:** เพิ่ม validation/live window (ช่วงเก่ากว่า rolling ไม่ทับกัน) ให้ promotion gate ต้องพิสูจน์ generalization ข้ามช่วงเวลา ไม่ใช่แค่ overfit 200 งวดล่าสุด — แยก `_walk_forward_eval()` ใช้ engine เดียวกันทั้ง rolling/validation/live



**Decision Center rehearsal:** เพิ่มการ์ด "🧪 FABLE — สูตรทดลอง" ใน Decision Center แสดงเลขแบบ dashed border พร้อมข้อความชัดว่ายังไม่นับคะแนน — ยืนยันว่า config ชื่อขึ้นต้น `FB` ถูกกรองออกจาก `dcBuildScoreRows()` แล้ว (ไม่มีน้ำหนักรั่วเข้าคะแนนจริง)



**ผลทดลอง draw_day weight (200 งวด, window=100):**



| drawday_w | tail2 edge | tail3 edge |

|---|---:|---:|

| 0.0 | +0.155 | −0.025 |

| 0.25 (default) | +0.145 | +0.020 |

| 0.5 | +0.140 | +0.045 |



Grid search (80 งวด train/holdout) กลับให้ `drawday_off` ดีกว่า `default_v2`/`drawday_on_050` ทั้ง train และ holdout — สรุปว่าสัญญาณนี้ยังอยู่ระดับ noise ไม่ชัดว่าช่วยจริง ไม่กระทบ promotion gate (ยังไม่ผ่านทั้งคู่)



**Bug สำคัญที่แก้ระหว่างทาง:** `/api/fable-grid-search` และ `/api/fable-holdout-report` ไม่เคยคำนวณ `draw_day` เลยเพราะใช้ path คำนวณคนละตัวจาก `_score_tails` (`_tail_feature_table`/`_rank_feature_table`) — เพิ่ม `dates`/`target_ts` ให้ตรงกันแล้ว



**Runtime issue ที่เจอ:** server dev ที่รันไม่มี `--reload` เป็น process เก่าจากก่อน session — แก้ไข `.claude/launch.json` แล้ว restart ยืนยันผ่าน browser จริง



## 2026-07-02 — FABLE v1→v2 (Phase 4.1–4.4)

- v1: ทายเลขท้าย 2/3 ตัวจาก pool รางวัล 1–4 (~66 เลข/งวด) — signals: cross-frequency, digit-position, momentum, anti-lag

- v2: ขยาย pool เป็นรางวัล 1–5 (~168 เลข/งวด รวม prize5) + เพิ่ม **เลข 6 หลัก** (จับคู่ head3×tail3 คะแนนสูงสุด) เพราะเป้าหมายจริงคือถูกรางวัล ไม่ใช่แค่เลขท้าย

- Backtest 100 งวด: 6 หลักตรงตัว 0 hit (โอกาส ~0.17%/งวด), tail2 edge +0.3, tail3 edge −0.26 — ยังไม่ชนะสุ่ม

- เพิ่ม tab "✨ FABLE" ในหน้าสูตรคำนวณ, เข้าตาราง Backtest เป็น board แยก "FABLE (pool 1-5)" baseline ของตัวเอง



## 2026-07-02 — Phase 3.7: Desktop-First UI Cleanup

- ถอดเมนู/หน้า Watchlist และ ML Prediction ออกจาก sidebar (ไม่ได้ใช้จริงใน workflow) — เก็บ backend endpoints ไว้เป็น reference

- Sidebar เหลือ 5 หน้า: Dashboard / ทำนาย-สูตร / ตารางความถี่ / ผลย้อนหลัง / Backtest

- ตัดสินใจ: UI เป็น desktop-first ไม่ลงทุน mobile-friendly เพิ่มนอกจากแก้บั๊กที่ทำ desktop พัง

- QA ผ่าน desktop widths 1366/1440/1920px



## 2026-07-02 — Phase 3: UI ปรับปรุงรวม

- Shared control bar (date + ประเภทหวย) เหนือ tabs หน้าทำนาย/สูตร แทนที่แต่ละ tab มี date ของตัวเอง

- Dashboard: การ์ด "สูตรเด่นงวดนี้" จาก backtest ล่าสุด

- Decision Center: เพิ่มสัญญาณจากรางวัลรอง (prize2/3 10 งวดล่าสุด) แยกจาก metric backtest

- Mobile 480px ทดสอบผ่าน (ก่อนตัดสินใจ desktop-first ใน 3.7)

- Frontend cutoff งวดวันนี้ปรับเป็น 16:00 Bangkok



## 2026-07-02 — Phase 2: ปรับสูตรเดิมให้สอดคล้อง Database

- Backtest: เพิ่มคอลัมน์ "ถูกรอง" เช็กเลขทายตรงเลขท้าย near1/prize2/prize3/prize4/prize5 (นับแยกจาก hit/edge เดิม)

- แก้บั๊ก `/api/prize-history` ไม่คืน front3/back3 ครบ (backtest ต้องใช้)

- เพิ่ม rolling-window edge W50/W100/W200 — badge "⚠ ต่ำกว่าสุ่ม" เมื่อ W200 edge < −5%



## 2026-07-01/02 — Phase 1: Sanook data source + prize4/5

- เพิ่ม `sanook_scraper.py` ดึงรางวัลที่ 2/3 (+ข้างเคียง) เสริม myhora.com (ที่มีแค่รางวัล 1)

- ขยายดึงรางวัลที่ 4 (50 ใบ)/5 (100 ใบ) — เก็บเป็น string คั่น space ในคอลัมน์เดียว ไม่แตกเป็น 150 คอลัมน์

- Backfill: enriched 456/777 งวด (Sanook มีข้อมูลย้อนถึง ~2549, หยุดอัตโนมัติเมื่อไม่พบ 30 งวดติด)

- แก้บั๊ก timezone: `clientDraws()` ใช้ `getTimezoneOffset()` ผิดสูตรบน Windows UTC+7 ทำให้วันที่หวยออกวันนี้แสดงผิด — เปลี่ยนเป็น `7*3600*1000` ตรงๆ

- Merge หน้าทำนาย + สูตรคำนวณ + สรุปงวดนี้ (Decision Center) เป็นหน้าเดียวแบบ tabs

## 2026-10-14 — Prospective first-prize registry

Added fixed k=5 future-only immutable forecast registry, exact prize1 baseline, Astra component ablations, normalized v1 log loss/calibration diagnostic, explicit formula/Mix/Predict registration and JSON export. Clarified Mix pool/vote labels. No historical holdout or live predictions executed.

## 2026-10-14 — HyperUI audit fixes

Consolidated duplicate core component CSS, flat gray surfaces and body/mono font tokens; removed desktop traffic-light decoration. Added themed 44px sort buttons, paired status text colors, consistent gold active tabs, readable board-local summaries and target anchors. Mapping diagnostics and metric legend collapse; cross-target raw-hit summary removed. Local asset version: hyperuiaudit20261014. No historical backtests executed.

## 2026-10-14 — Astra prospective results in Backtest

Added read-only Astra v1/Sigma prospective panels in formula and sidebar Backtest with empty/pending states, isolated target filtering and link to explicit registration. No historical evaluation or automatic prediction/registration.

## 2026-10-14 — Full frontend audit repairs

Resolved twelve audit findings across report integrity, canonical date provenance, honest Dashboard metrics, theme controls/charts, mobile nav, advanced settings, score disclosures and test contracts. New synthetic regression tests; all 36 frontend suites pass and 150 browser layout checks recorded. Version fullauditfix20261014. Saved historical records retained; no real-data evaluation.

## 2026-10-14 — Correct official back-3 formula baselines

Formula Backtest now evaluates HM3 as an exact three-digit match against either of the two official back-3 results, using the two-slot chance baseline. C3's exact three-digit pick and its two-digit suffix pick are separate rows with separate targets and baselines. Updated the front-3 two-result baseline to the exact union probability as well. The lottery formulas themselves and the historical holdout policy are unchanged; no backtest was run.

## 2026-10-15 — ระนาบฟาโน v5 Adaptive Rank Codebook

Added the top fixed per-position rank-signal configuration from the one-million
variant adaptive search to the Fano formula tab, exploratory normal formula
Backtest, and future-only first-prize registry. Preserved v1-v4 and kept v5 out
of consensus Picks. The UI labels its 2/759 discovery result post-hoc because
those same 759 draws selected the configuration; it is not independent
validation. No tests or new backtests were run for this implementation.
