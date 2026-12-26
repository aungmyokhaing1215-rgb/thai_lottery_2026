# LLM-GOD V10 — spread-v1

V10 เป็นระบบทำนายแบบ prospective ภายในเครื่อง (ไม่เรียกเครือข่าย) ใช้เฉพาะผล V10 ในอดีตที่ settled แล้วเท่านั้น

## วิธีคิดเลข

- ดึง 5 ตัวเลขจาก 8 แหล่ง: V2..V9 (`inputs`) → ทำ Laplace smoothing ต่อตำแหน่งเป็นตาราง 6×10 ต่อแหล่ง (นับ 1 ทุกช่อง + จำนวนที่พบ)
- ถ่วงน้ำหนักแต่ละแหล่งด้วย `weights` ที่คำนวณจากผล V10 ที่ settled ก่อนหน้า (log loss ของแหล่ง + โทษเมื่อแหล่งใช้เลขซ้ำกัน) แล้วผสมเป็น `probs` 6×10
- seed มาจาก `sha256('llm-god-v10' + target_date)` และ `control_seed` มาจาก `sha256('llm-god-v10control' + target_date)`; แถวที่ลงทะเบียนแล้วจะไม่ถูกสร้างซ้ำ (`INSERT OR IGNORE`)

## กฎ `spread-v1`

1. คิด product score ของทุกใบตั๋ว 6 หลักจาก `probs` เหมือน `llm_god_v5.search` (index = เลขตั๋วเป็นจำนวนเต็ม) และตัด tie ด้วย `PCG64(seed).permutation(10**6)` ตามลำดับเดียวกับ `v5.search`
2. ไล่ตามอันดับแล้วรับใบตั๋วเฉพาะเมื่อไม่มี digit ใดซ้ำกับใบที่รับแล้วในตำแหน่งเดียวกัน (`used = [set() for _ in range(6)]`) → ใบที่ได้ทั้ง 5 ใบมี pairwise Hamming distance 6 (ไม่มี digit ซ้ำในคอลัมน์ใดเลย)
3. หยุดที่ 5 ใบ คืนตามลำดับที่รับ; ใบแรกยังเป็น product-argmax ของอันดับนั้น; กำหนดโดย `(probs, seed)` แน่นอน
4. `control` ใช้กฎเดียวกันบน uniform `(6,10) × 0.1` (procedure-matched null)
5. frozen JSON เก็บ `selection` และ `control_selection` = `'spread-v1'`; แถวเก่าที่ไม่มีฟิลด์นี้ replay ด้วย `'argmax-v1'` (`v5.search`) ได้
6. `hit` = `actual in numbers` (membership) ไม่ใช่ `rank <= 5`; `rank` ยังเป็นอันดับ product score จาก `v5.search`

## Migration แถวที่ยังไม่ปิด

```sh
python scripts/reselect_god_v10.py   # พิมพ์ {"changed": [...]} บรรทัดเดียว
```

`llm_god_v10.reselect_pending(db)` เปลี่ยนเฉพาะแถวที่ `result IS NULL`, `protocol == 'llm-god-v10'` และยังไม่ใช่ `spread-v1`: คำนวณ `numbers`/`control` ใหม่จาก `probs`, `seed`, `control_seed` ที่ frozen ไว้, เก็บค่าเดิมเป็น `prior_numbers`/`prior_control`, บันทึก `reselected_at` (เวลาไทย) แถวที่มีผลแล้วไม่ถูกแตะ; รันซ้ำได้และคืน `[]`

## ต้นทุนที่ซื่อสัตย์ (cost note)

- ผลรวม product score ของ 5 ใบใน `spread-v1` **ต่ำกว่า** (หรืออย่างมากเท่ากับ) top-5 แบบ argmax เสมอ เพราะทั้งคู่เป็น 5 ใบจากตั๋วทั้งหมด และ top-5 argmax คือชุดที่ผลรวมสูงสุด
- ตรวจจากโค้ดกับอินพุตสังเคราะห์ V10 (8 แหล่ง × 5 ใบ): spread ≈ `4.57e-05` เทียบกับ top-5 argmax ≈ `2.05e-04` (≈22%)
- แถว 2027-01-01 ที่ยังไม่ปิด (reselected 2026-12-22): `1.33e-05` เทียบกับ top-5 argmax `3.03e-05` (≈44%) — ตรวจจาก `probs` ที่ frozen ไว้จริงหลัง reselect
- กฎนี้ซื้อ **digit coverage / ใบที่ uncorrelated กัน** ไม่ได้ซื้อ EV ที่สูงขึ้น
- ทุกใบตั๋วยังมีโอกาส `1/1,000,000` สำหรับรางวัลที่ 1 เท่าเดิม ไม่มีข้ออ้างเรื่อง edge
