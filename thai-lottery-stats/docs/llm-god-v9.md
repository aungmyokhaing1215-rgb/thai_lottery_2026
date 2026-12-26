# LLM-GOD V9 — README (ทดลอง / shadow เท่านั้น)

V9 เป็นระบบทดลองแบบ shadow-only ไม่ใช้แทง (no buy) ไม่เชื่อมต่อเครือข่าย และไม่สร้างไฟล์ผลลัพธ์ เป็นการทดลองโดย attention และ dropout ถูกกำหนดค่าคงที่ ไม่ใช่แบบจำลอง deep learning ที่ฝึกแล้ว

## API สรุป
`GET /api/llm-god/v9?date=YYYY-MM-DD` เรียกจากเชลล์ได้ เช่น `curl -s 'http://localhost/api/llm-god/v9?date=YYYY-MM-DD'`

- ใช้เฉพาะผล V9 ในอดีตที่ settled แล้วเท่านั้น
- รายงาน 5 ตัวเลข โดยเทียบ shadow กับค่ากลางร่วม (common) ของ V2–V8
- fair odds = 5/1,000,000 = 0.0005% (ไม่ใช่ 5 ต่อ 1)

## กฎ validation
ต้องมีผล settled อย่างน้อย 12 รายการ ใช้ 48 รายการล่าสุด และ validation 6 รายการ; ถ้าไม่ครบเงื่อนไขให้ใช้ uniform

## Simulation
`python -m scripts.god_v9_simulation --db lab.sqlite --worlds 1000000`

`mean_gain` เป็นค่าลอการิทึม (log) ไม่ใช่ hit rate

## Causal (แยกต่างหาก)
`scripts.god_v9_causal.analyze(rows, outcomes)` เป็น observational เท่านั้น ไม่ใช่ causal และไม่ฟันธงทางกายภาพ

## Video (ไม่บังคับ)
ต้องติดตั้ง `opencv-python-headless` (และ NumPy) เองแบบออฟไลน์; ถ้าไม่มี OpenCV คำสั่งวิดีโอจะแจ้งข้อผิดพลาด และ unittest จะข้ามอัตโนมัติ

`python -m scripts.god_v9_video clip.avi --video-start 2026-01-01T00:00:00Z --cutoff 2026-01-01T00:00:01Z`

- รับเฉพาะไฟล์ `.avi` ในเครื่องผ่าน `CAP_OPENCV_MJPEG`; ปฏิเสธ URL, path UNC/เครือข่าย และนามสกุลอื่นก่อน resolve
- `--video-start` และ `--cutoff` ต้องเป็น timezone-aware (UTC หรือ `Z`); `--cutoff` คือเวลาออกรางวัลแบบไม่รวม (exclusive): คำนวณ `video_start + frame_index/fps` ใน UTC ก่อนอ่านแต่ละเฟรม และหยุดก่อนเฟรมที่ถึงหรือเกิน cutoff; ปฏิเสธ `video_start >= cutoff`
- ผลลัพธ์เป็น JSON ทาง stdout; ไม่สร้างไฟล์; เป็นการ detection/tracking หลายวัตถุเท่านั้น ไม่มีข้อสรุปทางกายภาพหรือสาเหตุ
