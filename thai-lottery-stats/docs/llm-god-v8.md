# god_v8_equipment (ออฟไลน์)
ตรวจ CSV ข้อมูลอุปกรณ์แบบออฟไลน์ ไม่ใช้เครือข่าย:
    python -m scripts.god_v8_equipment equipment.csv
    python -m scripts.god_v8_equipment equipment.csv --outcomes outcomes.csv

ฟิลด์ที่ต้องมี: `machine_id,ball_set_id,draw_date,source_url,announced_at,draw_at` โดย `source_url` ต้องเป็น HTTPS, `draw_date` ไม่ซ้ำ, เวลาเป็น timezone-aware, `announced_at` ก่อน `draw_at`, และวันที่ตามเวลาท้องถิ่นกรุงเทพฯ (+07:00) ของ `draw_at` ต้องตรงกับ `draw_date`; ฟิลด์เสริม `video_url,timestamp_seconds,temperature,humidity,maintenance` ตรวจเมื่อมีค่า (อุณหภูมิ/ความชื้นเป็นตัวเลข, ความชื้น 0-100); ถ้าไฟล์อุปกรณ์มีคอลัมน์ forecast หรือ outcome/result/prediction/actual/prize ใด ๆ (ไม่สนตัวพิมพ์) จะถูกปฏิเสธเสมอ

`--outcomes` ใช้ CSV แยกที่มี `date,prize1` โดย `prize1` ต้องเป็นเลข ASCII 6 หลักพอดี จากนั้นสรุป:
- `equipment`: จำนวนเลข 0-9 ต่อ `machine_id`
- `groups`: แยกกลุ่มตาม `machine_id`, `ball_set_id`, `maintenance`, ช่วงอุณหภูมิ (`<20`, `20-30`, `>=30`, `unknown`) และช่วงความชื้น (`<40`, `40-60`, `>=60`, `unknown`) แต่ละกลุ่มมี `n`, `positions` (ตำแหน่ง 1-6 พร้อม `n` และ `counts` ต่อเลข) และ `standard_error` = sqrt(0.09/n) ภายใต้สมมติฐานเลขสุ่มโอกาส 0.1 ต่อตำแหน่ง (เป็น null เมื่อ n=0)
- `uncertainty`: จำนวน draw/outcome/จับคู่ได้ และจำนวนที่ขาดคู่

ข้อจำกัด: ข้อมูลนี้เป็นการนับเชิงบรรยาย/สังเกตเท่านั้น ไม่ใช่การทดสอบเชิงสาเหตุหรือแบบสุ่ม ไม่ใช่แบบจำลองพยากรณ์; กลุ่มที่เล็กและค่าสิ่งแวดล้อมที่ขาด (จัดเป็น `unknown`) ทำให้ข้อสรุปไม่แน่นอน และ standard error ดังกล่าวเป็นค่า null ตามสมมติฐานสุ่มเท่านั้น
