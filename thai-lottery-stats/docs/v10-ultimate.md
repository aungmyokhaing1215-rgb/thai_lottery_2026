# V10 ULTIMATE — Top 10 ไอเดียจาก brainstorm 205 ข้อ (2026-12-25)

ชุดนี้คือ 10 ข้อที่คัดจาก `.scratch/v10-brainstorm/IDEAS-RANKED.md` (brainstorm 205 ข้อ) แล้วลงมือทำจริงเมื่อ 2026-12-25 ทุกโมดูลเป็น pure function หรืออ่าน/เขียน sqlite ของตัวเองเท่านั้น — **ไม่เรียกเครือข่าย ไม่เรียก LLM ไม่อ่านข้อมูลจริงในเทสต์** ทุกชุดทดสอบใช้ข้อมูลสังเคราะห์ + temp sqlite และ **ไม่มี holdout**

- โมดูลใหม่ 9 ไฟล์: `swarm_ops.py`, `ev_report.py`, `swarm_rigor.py`, `swarm_rules.py`, `dream_journal.py`, `data_audit.py`, `llm_calibration.py`, `swarm_sweep.py`, `swarm_league.py`
- โมดูลเดิมที่ถูกเพิ่มแบบ additive: `swarm_hypotheses.py` (kind `gap_position`), `static/live.html` / `live.css` / `live.js` (Top #5 หมอดู layer)
- เอนด์พอยต์ใหม่ 9 เส้นใน `main.py` (ดูหัวข้อ "เอนด์พอยต์")
- ข้อจำกัดที่ย้ำทุกที่: **ไม่มีข้ออ้างว่าทำนายได้** — ชุด 5 ใบมีโอกาสถูกรางวัลที่ 1 = `5/1,000,000` ต่องวด (ใบเดียว `1/1,000,000`) เท่ากับตั๋วสุ่มทุกใบ

## ตาราง Top # → module → ฟังก์ชันหลัก → route

| Top # | module(s) | ฟังก์ชันหลัก | route |
|---|---|---|---|
| #1 | `swarm_ops.py` | `upcoming_draws`, `cutoff_at`, `status`, `settle_from_history` | `GET /api/ops/status`, `POST /api/ops/settle` |
| #2 | `ev_report.py` | `ticket_ev`, `tier_breakdown`, `edge_required`, `portfolio_summary`, `settle_ticket`, `realized_report` | `GET /api/ev/summary?date=` |
| #3 | `swarm_rigor.py` | `permutation_p`, `bh_fdr`, `ensure_schema`, `preregister`, `verify_prereg`, `null_gate_sim` | — |
| #4 | `swarm_rules.py` | `RULES`, `spread_k`, `select_rule`, `score`, `compare_rules` | `GET /api/super-swarm/rules?date=` |
| #5 | `static/live.html`, `live.css`, `live.js` | `renderFortune` (client-side, อ่าน `/api/super-swarm/live` เดิม) | — (ไม่เพิ่ม route) |
| #6 | `dream_journal.py` | `connection`, `log_dream`, `entries`, `dream_seed`, `dream_tickets`, `match_prob_at_least`, `malleability` | `POST /api/dream`, `GET /api/dream` |
| #7 | `data_audit.py` | `binomial_upper`, `anomaly_catalogue`, `ensure_schema`, `record_first_seen`, `first_seen_map` | `GET /api/super-swarm/anomalies` |
| #8 | `llm_calibration.py` | `validate_rows`, `log_loss_bits`, `brier`, `reliability_bins`, `dirichlet_alpha`, `stack`, `weight_audit` | `GET /api/super-swarm/calibration` |
| #9 | `swarm_sweep.py` + `swarm_hypotheses.py` (`gap_position`) | `grid_sweep`, `max_stat_null`, `canaries`, `pass_rule` | — |
| #10 | `swarm_league.py` | `binomial_upper`, `leaderboard`, `pbo`, `family_any_pass_prob` | `GET /api/super-swarm/league` |

## Top #1 — ops: `swarm_ops.py`

- `DRAW_DAYS = (1, 16)` และ `CUTOFF_HOUR = 16` (อ้าง `llm_god.py` DRAW_CUTOFF_HOUR) — งวดออกวันที่ 1 กับ 16 ของเดือน เวลาตัดของไทย (`THAILAND_TZ`, UTC+07:00)
- `upcoming_draws(today, count=3)` → ISO วันที่ถัดไป **หลังจาก** `today` เสมอ (ไม่คืนวันนี้แม้เป็นวันออก) เช่น `upcoming_draws(date(2026,12,25)) == ['2027-01-01','2027-01-16','2027-02-01']`
- `cutoff_at('2027-01-01') == '2027-01-01T16:00:00+07:00'`
- `status(*, now=None, db=None)` อ่าน `swarm_predictions` / `swarm_results` และ `god_v10` ผ่าน `llm_god.connection()`; คืน `ok`, `now`, `upcoming` (`target_date`, `cutoff`, `hours_to_cutoff`), `super_swarm` (`locked`, `settled`, `pending`, `pending_targets`, `latest_locked_at`), `v10` (`rows`, `unsettled`, `latest_target`, `latest_registered_at`), `flag` (`SUPER_SWARM_ENABLED`), `checks`
- `checks` 4 สัญญาณแยกกัน: `super_swarm_pending_nonempty` (pending > 0), `super_swarm_all_settled` (settled == locked), `super_swarm_no_overdue_pending` (ไม่มี pending ที่เลย cutoff 16:00 ไทย), `v10_no_overdue_unsettled` (ทุกแถว `result IS NULL` ยังไม่เลย cutoff)
- `settle_from_history(*, now=None, db=None, rows=None)` — `rows` default `draw_history.load_existing_history()` (เทสต์ต้องส่ง synthetic rows); จับคู่ `date == target_date` และ `prize1` เป็นเลข 6 หลักแล้วเรียก `super_swarm.settle(target, prize1, ...)`; คืน `{'settled': [{'target_date','actual','hit','matched_positions','control_hit'}], 'pending': [targets]}`; **first settlement wins** (`INSERT OR IGNORE` ใน `swarm_results` จึงไม่ settle ซ้ำ)

## Top #2 — EV: `ev_report.py`

พารามิเตอร์ตรงกับ `static/buyplan-ui.js` (`BP_TICKET_PRIZES` บรรทัด 90, `BP_TICKET_EXPECTED_RETURN = 48` บรรทัด 91, `ticketPrice: 80`)

| tier | label | prize (฿) | probability | expected (฿) |
|---|---|---|---|---|
| `prize1` | รางวัลที่ 1 | 6,000,000 | 1/1,000,000 | 6.00 |
| `near1` | ข้างเคียงที่ 1 | 100,000 | 2/1,000,000 | 0.20 |
| `prize2` | รางวัลที่ 2 | 200,000 | 5/1,000,000 | 1.00 |
| `prize3` | รางวัลที่ 3 | 80,000 | 10/1,000,000 | 0.80 |
| `prize4` | รางวัลที่ 4 | 40,000 | 50/1,000,000 | 2.00 |
| `prize5` | รางวัลที่ 5 | 20,000 | 100/1,000,000 | 2.00 |
| `front3` | เลขหน้า 3 ตัว | 4,000 | 2/1,000 | 8.00 |
| `back3` | เลขท้าย 3 ตัว | 4,000 | 2/1,000 | 8.00 |
| `bottom2` | เลขท้าย 2 ตัว | 2,000 | 1/100 | 20.00 |

- `ticket_ev()` = Σ prob × prize = **48.00 ฿** ต่อใบ (ส่วนที่มากที่สุดคือ `bottom2` 20 ฿, `front3`+`back3` 16 ฿)
- `edge_required(price=80.0)` → `lr = price / 48 = 1.6667×` (ต้องมี likelihood ratio เหนือ uniform ถึงจะคุ้มทุน) และ `bits = log2(lr) = 0.7370`; จ่าย 80฿ คาดหวังคืน 48฿ = **−40% ต่อใบ**
- `portfolio_summary(5 ใบ)` → `tickets 5`, `spend 400.0`, `expected_return 240.0`, `expected_net -160.0`, `edge_needed_lr 1.6667`
- `settle_ticket(ticket, actual)` ทำตาม `bpResolveTicket`: รางวัลทบกันข้ามหมวด (prize1, front3, back3, bottom2, near1, prize2, prize3, prize4, prize5), เฉพาะ digit string ตรงความกว้าง; `realized_report(rows)` → `draws, tickets, spend, realized_baht, expected_baht, delta` (delta = realized − tickets×48)

## Top #3 — rigor: `swarm_rigor.py`

- `permutation_p(observed, null_samples)` = `(1 + #{x >= observed}) / (1 + len(null_samples))`; null ว่างคืน `1.0` (พิสูจน์ไม่ได้)
- `bh_fdr(pvalues, q=0.05)` — เรียง p น้อย→มาก ให้ rank `r` (1-based) จาก `m` tests; คืน `{name: {'p', 'q', 'pass'}}` โดย `q = min(1, p * m / r)` และ `pass = p <= (r/m) * q`; เท่ากันเรียงตามชื่อเพื่อให้ผลคงที่
- hash-chain preregister: ตาราง `swarm_prereg(seq, name, payload, prev_hash, hash, created_at)`; `preregister(db, name, payload, now=...)` เก็บ `payload = swarm_store.dumps(payload)` และ `hash = sha256(f"{prev_hash}\n{name}\n{canonical}")` (hex) โดย `prev_hash` = hash แถวก่อน หรือ `'genesis'` สำหรับแถวแรก; `verify_prereg(db)` คำนวณใหม่ทุกแถว → `{'ok', 'count', 'broken_at'}`; โมดูลไม่มี update/delete (append-only)
- `null_gate_sim(draws=40, sims=2000, hit_prob=5/1e6, seed=0)` — จำลองโลก null: `draw_hits ~ Binomial(draws, hit_prob)` แล้ว gate ปัจจุบัน (`draw_hits > 0`) ผ่าน; คืน `sims, draws, hit_prob, passes, false_pass_rate, expected_pass_rate` โดย expected = `1 - (1 - hit_prob) ** draws` ≈ 0.0002 (2 ใน 10,000) ที่ draws 40

## Top #4 — selection rules: `swarm_rules.py`

ทุกกฎเป็น pure function ของ `(probs, seed)` — replay จาก frozen row ได้เป๊ะ; `probs` ต้องเป็น 6×10 บวกหมดและแต่ละแถวรวม 1 (ไม่ผ่าน → `ValueError('invalid digit probabilities')`)

| rule | กติกา | tie-break / หมายเหตุ |
|---|---|---|
| `spread-v1` | `llm_god_v10.spread(probs, seed)` เมื่อ `k == 5`; k อื่นเรียก `spread_k` | กฎ production: รับใบตามอันดับ product score โดยไม่มี digit ซ้ำกันในคอลัมน์ใด (ใช้ 5 ใบ pairwise Hamming 6) |
| `spread-k` | greedy เดียวกันกับ `llm_god_v10.spread` แต่หยุดที่ `k` (1..10); `k == 5` = `spread-v1` ทุกไบต์ | tie-break `np.random.Generator(PCG64(seed)).permutation(1_000_000)` |
| `argmax-v1` | top-`k` ตาม product score เฉย ๆ ไม่บังคับ digit ซ้ำ | tie-break เดียวกัน; `k == 5` ตรงกับ `llm_god_v10._replay(probs, seed, 'argmax-v1')` (= `llm_god_v5.search`) |
| `marginal-latin` | ต่อคอลัมน์เอา digit ที่ marginal probability top-5 (เสมอ → digit น้อยสุด); แถว `i` = `''.join(top[col][(i + col) % 5])` | ทุกคอลัมน์ใช้ 5 digit ไม่ซ้ำ (Latin square); `k < 5` ตัดแถวแรก; `k > 5` ขยายเป็น top-`k` และ `(i + col) % k` |

- `compare_rules(probs, seed)` ให้ทุกกฎบน input เดียวกัน (k=5) → `{rule: {'numbers', 'score_sum', 'digit_coverage', 'digit_mass'}}`
  - `score_sum` = Σ ใบตั๋ว ∏_col `probs[col][digit]` (`score(probs, tickets)`)
  - `digit_coverage` = จำนวน digit ไม่ซ้ำในแต่ละคอลัมน์ (6 ตัว)
  - `digit_mass` = ค่าเฉลี่ย 6 คอลัมน์ของผลรวม probability ของ digit ที่ใช้ในคอลัมน์นั้น (ตัววัด coverage ไม่ใช่ความน่าจะเป็นชนะ)
- `select_rule(rule, probs, seed, k=5)` คืน `k` ใบ 6 หลักไม่ซ้ำ; กฎไม่รู้จัก → `ValueError`; กฎ `argmax-v1` มี `score_sum` ≥ `spread-v1` เสมอ (top-k argmax คือชุดที่ผลรวม score สูงสุด)

## Top #5 — หมอดู layer: `#fortune` (Live Feed)

- `static/live.html` เพิ่ม `<section id="fortune" class="panel">` ต่อจาก `#super-swarm`: ids `fortune-title`, `fortune-toggle`, `fortune-reading`, `fortune-evidence`, `fortune-tickets`, `fortune-ticket-detail`, `fortune-empty`
- `live.js` `renderFortune(data)` อ่าน `selection`, `tests`, `teams`, `target_date` จาก `/api/super-swarm/live` ที่ fetch อยู่แล้ว (ไม่เพิ่ม timer/route); 2 มุมมอง: `story` (คำทำนายหมอดู) ↔ `stat` (ข้อความหลักฐานล้วน)
- `#fortune-evidence` แสดงตลอด («หลักฐานติดเสมอ: 5 ชุด = 5/1,000,000 ต่องวด · 1 ชุด = 1/1,000,000») toggle ไม่ซ่อน; `source === 'random_control'` ต้องพูดตรง ๆ ว่า «ชุดสุ่มควบคุม — ยังไม่มีสูตรผ่านเกณฑ์»
- `live.css` เฉพาะ `.ft-*` (Ledger tokens, ไม่มี `backdrop-filter`/`blur`/`animation`/`infinite`, ปุ่ม ≥44px); token ของ assets เปลี่ยนเป็น `?v=fortune-20261225` ทั้ง `live.css` และ `live.js`

## Top #6 — dream journal: `dream_journal.py`

- DB แยกของตัวเอง `astra_runtime/dream_journal.sqlite3` (patch `dream_journal.DB` หรือส่ง `db_path`); ตาราง `dream_entries(id, created_at, target_date, text, numbers, locked_at)`; **append-only** (มีแค่ INSERT/SELECT — ไม่มี update/delete), `locked_at` = เวลาที่ insert (Asia/Bangkok)
- ตั้งชื่อฟังก์ชันแบบ `dream_*` (`dream_seed`, `dream_tickets`) และ preimage ของ seed ใช้ prefix `dream:`; แยกจาก `omega_dream.py` และไม่ใช่ input ของ `llm_god_v10` / `super_swarm` ใด ๆ
- `log_dream(text, numbers=None, *, target_date=None, now=None, db=None)`: `text` non-empty; `numbers` = None, สตริง 6 หลัก (อ่านเป็น 6 หลัก), หรือ list 1..12 ของ digit เดียว (int 0–9 หรือ str '0'–'9'); `target_date` เป็น `YYYY-MM-DD`; คืนแถว `id, created_at, target_date, text, numbers (list[str]), locked_at`
- `dream_tickets(numbers, *, target_date, seed=None)`: `seed = int(sha256(f"dream:{target_date}:{'-'.join(digits)}").hexdigest()[:12], 16)` (หรือ seed ที่ส่งมา) แล้ว `llm_god_v10.spread(uniform 6×10 = 0.1, seed)` → 5 ใบ deterministic; **probs เป็น uniform** ดังนั้นโอกาสจึงเท่าตั๋วสุ่มทุกใบ (dream digits เป็นแค่ tie-break)
- `match_prob_at_least(m, positions=6)` = `Σ_{k=m..positions} C(positions,k) · 0.1^k · 0.9^(positions-k)` (m=6 → `1e-6`, m=5 → `5.5e-5`)
- `malleability(actual, tickets)` → `best_positions`, `p_at_least`, `note = 'post-hoc match probability — not evidence'` (ฝันเล่าหลังออกแล้วยืดหยุ่นได้ ไม่ใช่หลักฐาน)

## Top #7 — data provenance + anomaly: `data_audit.py`

- `binomial_upper(k, n, p)` = `Σ_{j=k..n} C(n,j) p^j (1-p)^(n-j)` (exact, `math.comb` + `fsum`; ถ้า overflow ใช้ log-space); edges: `k <= 0 → 1.0`, `k > n → 0.0`, `n < 0` หรือ `p` นอก [0,1] → `ValueError`
- `anomaly_catalogue(rows)` รับเฉพาะแถว mapping ที่ `date` เป็น `YYYY-MM-DD` จริงและ `prize1` เป็น 6 หลัก; คืน `{'rows': n, 'anomalies': [...]}` โดยแต่ละรายการมี `kind, count, expected, p_value, significant` (`significant = p < 0.05`, **uncorrected**)

| kind | นับอะไร | null | p_value |
|---|---|---|---|
| `palindromic_prize1` | `prize1 == prize1[::-1]` | `P = 1/1000` (10³ พาลินโดรมใน 10⁶), expected `n/1000` | `binomial_upper(count, n, 1/1000)` |
| `tail3_most_common` | suffix 3 หลักที่พบบ่อยสุด (เสมอ → suffix น้อยสุด; มี `value`, `note='uncorrected'`) | `P = 1/1000` ต่อ suffix, expected `n/1000` | `binomial_upper(count, n, 1/1000)` — **raw, ยังไม่คูณ 1000** เพราะสแกนทั้ง 1000 tail |
| `off_schedule_rows` | วันที่ يومไม่ใช่ 1 หรือ 16 | expected 0 | `None` (ไม่มี null ทางสถิติ) |
| `duplicate_dates` | จำนวน date string ที่ซ้ำ | — | `None` |
| `duplicate_prize1` | จำนวน prize1 ที่ซ้ำ | — | `None` |

- provenance ledger `swarm_draw_first_seen(date PRIMARY KEY, first_seen_at)`: `record_first_seen(db, rows, now=...)` = `INSERT OR IGNORE` → `{'new': [...], 'total': n}`; `first_seen_map(db)` = `{date: first_seen_at}`; วันที่เคยเห็นแล้วเก็บ `first_seen_at` เดิมตลอด (แถวประวัติที่บันทึกย้อนหลัง = «first seen by this ledger» ไม่ใช่หลักฐานเวลาเผยแพร่)

## Top #8 — calibration audit: `llm_calibration.py`

- แถว calibration = `{'probs': 6×10 nested list (แถวรวม 1 ± 1e-6), 'actual': '123456'}` ตรงกับ frozen payload ของ `llm_god_v10.forecast`; `validate_rows(rows)` ตรวจ shape/sum/actual
- `log_loss_bits(rows)` = ค่าเฉลี่ยต่อ (row × 6 ตำแหน่ง) ของ `-log2(max(p, 1e-12))` (floor เดียวกับ `llm_god_v10._comparison`; `log_loss_bits * ln 2` = ค่า nats ของ `_comparison`); uniform 0.1 ทุกช่อง → `log2(10) = 3.321928` bits; one-hot บน actual → 0
- `brier(rows)` = ค่าเฉลี่ยต่อ row ของ `Σ_pos Σ_digit (p - y)²`; uniform → `6 × ((0.1-1)² + 9×0.1²) = 5.4`
- `reliability_bins(rows, n_bins=10)` — ทุก cell `(row, position, digit)` แบ่งถัง `[k/n, (k+1)/n)` (`p == 1` อยู่ถังสุดท้าย), ทิ้งถังว่าง; คืน `lo, hi, n, mean_p, mean_y, gap` (`gap = mean_y - mean_p`: ลบ = over-confident, บวก = under-confident); Σ `n` = rows × 60
- `dirichlet_alpha(counts)` — method of moments: `n = Σ`, `p̄ = 1/K`, `var` = population variance ของ `p_i`; `alpha = p̄(1-p̄)/var - 1 - n`, clamp `[1e-3, 1e4]`; `var == 0` หรือ `n == 0` → `1e4` (uniform บริสุทธิ์)
- `stack(probs_list, weights)` — เฉลี่ยถ่วงน้ำหนัก ≥2 ตาราง 6×10 (weights list/tuple ยาวเท่ากัน หรือ dict index→w โดย index ที่ไม่ระบุ = 0), normalize ให้รวม 1; `weight_audit(rows)` — สรุป frozen `weights` ต่อ source: `rows, mean_weights, share` (mean normalize), `top` (เสมอ → ชื่อน้อยสุด), `entropy_bits` (0.0 เมื่อ source เดียว, 1.0 เมื่อ 2 source สัดส่วน 0.5/0.5)

## Top #9 — exhaustive sweep: `swarm_sweep.py`

- `grid_sweep(records, *, min_history=20, windows=WINDOWS)` — `WINDOWS = range(5, 61)` (56 ค่า) × 6 ตำแหน่ง = **336 cells**; แต่ละ cell เดิน walk-forward ดัชนี `min_history..len-1`: ทำนาย digit ที่พบบ่อยสุดใน `position` ของ `records[max(0, i - window):i]` (เสมอ → digit น้อยสุด) เทียบกับ `records[i][position]`; คืน `draws`, `n_cells`, `cells [{position, window, trials, correct, accuracy}]`, `max` (เรียงตาม `(accuracy, correct)`), `mean_accuracy`
- `max_stat_null(records, *, min_history=20, permutations=20, seed=0)` — โลก null = สลับค่า digit ภายในแต่ละคอลัมน์ตำแหน่งอย่างอิสระ (`random.Random(seed + k)`), ทำ sweep ใหม่ทั้งตารางแล้วเก็บ max accuracy; `p_value = (1 + #{null_max >= observed_max}) / (1 + permutations)`; 0 permutations → `1.0` (คอลัมน์ที่ค่าคงที่จะไม่เปลี่ยน — ตามธรรมชาติของ permutation)
- `canaries(records)` — ตรวจกับโลกที่สลับคอลัมน์แล้ว (seed คงที่ `CANARY_SEED = 0`): mean accuracy ต้องอยู่ใน `[0.05, 0.20]` รอบเส้นโอกาส 0.10 → `{'permuted_accuracy', 'ok'}`
- `pass_rule(accuracy, null_p, *, alpha=0.05)` — ต้อง `accuracy > 0.10` **และ** `null_p < alpha` (gate ต้องเป็น null ของการค้นหาเอง ไม่ใช่ threshold คงที่)
- เพิ่ม kind `gap_position` ใน `swarm_hypotheses.py` (params `position` 0..5, `max_gap` 5..200): ทำนาย digit ที่ไม่เคยออกนานสุดในหน้าต่าง `max_gap` งวดก่อนหน้า

## Top #10 — league: `swarm_league.py`

- `leaderboard(entries)` — entries `{'name', 'draws', 'hits', 'expected', 'log_loss'}`; เติม `p_value = binomial_upper(hits, draws, min(1, expected/draws))` (เมื่อ expected > 0 และ draws > 0), `excess = hits - expected`, `family_p = min(1, p_value × len(entries))` (Bonferroni เหนือทั้ง family), `rank` (1-based)
  - เรียง: แถวที่มี `log_loss` (finite) ก่อน โดย ascending (ต่ำดี; uniform = ln 10), แล้ว `p_value` ascending (None ท้าย), แล้วชื่อ; **hits ถูกแสดงแต่ไม่เคยใช้เป็นตัวเรียง** («rank by proper score, not by luck»)
  - คืน `{'n', 'rows', 'best_by_log_loss'}`
- `pbo(matrix, s=8)` — Probability of Backtest Overfitting แบบ CSCV (matrix T observation × N config, ค่ามาก = ดี): แบ่ง `s` block ต่อเนื่อง (`floor(T/s)*s` แถว, ส่วน remainder ตัดทิ้ง), สลับ choose `s//2` block เป็น in-sample (IS) เทียบ complement เป็น OOS; เลือกคอลัมน์ best IS mean → OOS rank (midrank, 1 = best) → `omega = (N + 1 - rank) / (N + 1)`; overfit เมื่อ `omega <= 0.5`; PBO = สัดส่วน splits ที่ overfit; คืน `{'pbo', 'splits', 'n_configs', 'n_observations'}`; `s=8` → `C(8,4) = 70` splits; noise ล้วน PBO ≈ 0.5, คอลัมน์ที่ dominate จริง ≈ 0; invalid `s` (odd/<2), `T < 2s`, `N < 2` → `ValueError`
- `family_any_pass_prob(draws, family=20, hit_prob=5/1e6)` = `1 - (1 - hit_prob) ** (draws × family)` (คำนวณผ่าน `-expm1(draws*family*log1p(-hit_prob))`); ที่ draws 40 × family 20 = `0.003992` เทียบกับ gate เดี่ยว = `0.000200` (family ทำ chance «ผ่าน» สูงขึ้น ~20 เท่า); `hit_prob` default `swarm_stats.EXPECTED_PER_DRAW = 5/1,000,000`
- `binomial_upper` ของโมดูลนี้เป็น exact tail ตัวเดียวกับ Top #7 (แต่ implement แยกในโมดูล)

## เอนด์พอยต์ (`main.py`, เพิ่มก่อน `if __name__ == '__main__':`)

- `GET /api/ops/status` → `swarm_ops.status()` (มี `ok: true` ในตัว; keys `upcoming`, `super_swarm`, `v10`, `checks`)
- `POST /api/ops/settle` → body JSON `{}` (ไม่บังคับ) → `{'ok': true, **settle_from_history()}`; `ValueError` → 422
- `GET /api/ev/summary?date=` → `{'ok', 'date', 'ticket_price', 'edge_required', 'tiers', 'portfolio'}`; `portfolio` = `ev_report.portfolio_summary(pred['numbers'])` เมื่อ `super_swarm.get_prediction(date)` มีค่า ไม่งั้น `None`; วันที่ผิด → 422
- `GET /api/super-swarm/anomalies` → `{'ok': true, **data_audit.anomaly_catalogue(draw_history.load_existing_history())}`
- `GET /api/super-swarm/rules?date=` → อ่านแถว `god_v10` ของวันนั้น (`SELECT forecast FROM god_v10 WHERE day=?`), parse `probs` + `seed` → `swarm_rules.compare_rules(np.asarray(probs, float), int(seed))` → `{'ok': true, 'target_date', 'rules'}`; ไม่มีแถว → 404 `no frozen V10 row for this date`
- `GET /api/super-swarm/league` → `first_prize.board()` สร้าง entries (`name`, `draws`, `hits`, `expected`, `log_loss: None`) แบบ defensive จากฟิลด์ของ board → `{'ok': true, **swarm_league.leaderboard(entries)}`
- `GET /api/super-swarm/calibration` → อ่าน `god_v10` แถวที่ `result` ไม่ NULL, สร้าง `rows_cal = [{'probs': frozen['probs'], 'actual': result['actual']}]` → `{'ok', 'rows', 'log_loss_bits', 'brier', 'reliability_bins', 'weight_audit'}`; ไม่มีแถว → ค่า None-safe (`log_loss_bits/brier` None, `reliability_bins` `[]`)
- `POST /api/dream` → body `{'text': str, 'numbers': list?, 'target_date': str?}` → `dream_journal.log_dream(...)` → `{'ok': true, 'entry': row}`; body ผิด → 422
- `GET /api/dream?target_date=` → `{'ok': true, 'entries': dream_journal.entries(target_date=...)}`

## วิธีรันเทสต์ (จาก sandbox root, `PYTHONPATH=.`, venv python)

```sh
PYTHONPATH=. <venv python> scripts/test_swarm_ops.py            # 30 tests
PYTHONPATH=. <venv python> scripts/test_ev_report.py           # 28 tests
PYTHONPATH=. <venv python> scripts/test_swarm_rigor.py         # 18 tests
PYTHONPATH=. <venv python> scripts/test_swarm_rules.py         # 32 tests
PYTHONPATH=. <venv python> scripts/test_dream_journal.py       # 22 tests
PYTHONPATH=. <venv python> scripts/test_data_audit.py          # 29 tests
PYTHONPATH=. <venv python> scripts/test_llm_calibration.py     # 47 tests
PYTHONPATH=. <venv python> scripts/test_swarm_league.py        # 38 tests
PYTHONPATH=. <venv python> scripts/test_swarm_sweep.py         # 23 tests
# รวม 9 ชุดใหม่ = 267 tests; suite ของ route ใหม่: scripts/test_ultimate_api.py (t18)
node scripts/test_fortune_ui.js                                # 154 checks
node scripts/test_super_swarm_ui.js                            # 196 checks (อัปเดต token fortune-20261225)
node scripts/test_docs_contract.js                             # 6 checks
```

- ทุกชุดใช้ temp sqlite (`mock.patch.object(swarm_store, 'DB', ...)`, `mock.patch.object(llm_god, 'DB', ...)`, `mock.patch.object(dream_journal, 'DB', ...)`, `mock.patch.object(first_prize, 'DB', ...)`) + แถวสังเคราะห์ + fake call — ไม่มี network, ไม่มี LLM call, ไม่อ่าน `lottery_cache.csv`

## ข้อจำกัดและความซื่อสัตย์

- **ไม่มี holdout** — ไม่มีการกันข้อมูลส่วนหนึ่งไว้ทดสอบซ้ำ และ **ไม่มีข้ออ้างว่าทำนายได้**; ตัวเลขทุกชุดมีโอกาส `5/1,000,000` ต่องวด (ใบละ `1/1,000,000`) เท่ากับตั๋วสุ่ม
- EV ที่ 80฿ คือ −40% ต่อใบ (`lr = 1.6667×`, `0.7370 bits`) — โมดูล `ev_report` รายงานตามจริง ไม่ได้บอกว่ามีทางชนะ edge
- p-value ของ `anomaly_catalogue` เป็น **uncorrected** (มี note บน `tail3_most_common`); `significant` = «น่าดู» ไม่ใช่หลักฐานว่าเลขไม่สุ่ม
- `malleability` = ความน่าจะเป็นหลังเหตุการณ์ ไม่ใช่หลักฐาน; `dream_tickets` ใช้ probs uniform โดยตั้งใจ (dream digits เป็นแค่ tie-break)
- `pbo` ตอบคำถาม «ผู้ชนะ in-sample เสถียรไหม» ไม่ได้ตอบ «มีใครชนะ uniform ไหม»; `null_gate_sim`/`family_any_pass_prob` เป็นการเตือนว่า gate `draw_hits > 0` ผ่านได้ง่ายแค่ไหนในโลกสุ่ม
- `preregister` เป็น ledger hash-chain ภายในเครื่อง ไม่ใช่ timestamp ที่พิสูจน์กับภายนอก; `record_first_seen` บันทึก «เมื่อ ledger เห็น», ไม่ใช่ «เมื่อมีการเผยแพร่»
- งานทั้งหมดในชุดนี้แตะเฉพาะไฟล์ของตัวเอง ไม่แตะ production data paths (`astra_runtime/*.sqlite3` จริง) — เทสต์และ route ใช้ DB จริงเฉพาะตอนรันแอปจริงเท่านั้น
