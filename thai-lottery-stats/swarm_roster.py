"""Super Swarm roster — 10 teams x 2 roles from the owner brief (2026-12-23).

Constants only. `omega_council` keeps its own 20 specialists for the legacy OMEGA debate
panel; nothing here replaces or imports it.
"""

TEAMS = (
    {'id': 'data', 'name_th': 'ทีมตรวจข้อมูล', 'work_item': 1,
     'roles': ('data_quality_inspector', 'chronology_inspector')},
    {'id': 'hypothesis', 'name_th': 'ทีมตั้งสมมติฐาน', 'work_item': 2,
     'roles': ('pattern_explorer', 'experiment_designer')},
    {'id': 'leakage', 'name_th': 'ทีมกันข้อมูลรั่ว', 'work_item': 3,
     'roles': ('feature_leakage_auditor', 'selection_leakage_auditor')},
    {'id': 'walkforward', 'name_th': 'ทีมทดสอบตามเวลา', 'work_item': 4,
     'roles': ('backtest_engineer', 'replication_inspector')},
    {'id': 'comparison', 'name_th': 'ทีมเปรียบเทียบผล', 'work_item': 5,
     'roles': ('uniform_baseline_statistician', 'metrics_inspector')},
    {'id': 'challenge', 'name_th': 'ทีมท้าทายผล', 'work_item': 6,
     'roles': ('false_positive_tester', 'multiple_attempts_inspector')},
    {'id': 'debate', 'name_th': 'ทีมจัด AI Debate', 'work_item': 7,
     'roles': ('debate_moderator', 'evidence_inspector')},
    {'id': 'selection', 'name_th': 'ทีมคัดเลข', 'work_item': 8,
     'roles': ('result_combiner', 'ticket_set_inspector')},
    {'id': 'lock', 'name_th': 'ทีมล็อกคำทำนาย', 'work_item': 9,
     'roles': ('storage_engineer', 'registration_time_inspector')},
    {'id': 'live_results', 'name_th': 'ทีม Live Feed และตรวจผล', 'work_item': 10,
     'roles': ('ui_engineer', 'post_draw_results_inspector')},
)

_ROLE_TEXT = {
    'data_quality_inspector': ('ผู้ตรวจคุณภาพข้อมูล',
        'ตรวจวันงวด แถวซ้ำ เลขไม่ครบ 6 หลัก ศูนย์นำหน้า และ fingerprint ของข้อมูลที่ใช้'),
    'chronology_inspector': ('ผู้ตรวจลำดับเวลา',
        'ตรวจลำดับเวลาและข้อมูลที่เข้ามาหลังเวลาตัดข้อมูล'),
    'pattern_explorer': ('นักสำรวจรูปแบบ',
        'เสนอสมมติฐานรูปแบบที่แปลงเป็นกฎคำนวณได้ พร้อมข้อมูลที่ใช้และเหตุผล'),
    'experiment_designer': ('นักออกแบบการทดลอง',
        'ออกแบบวิธีวัดและเงื่อนไขที่ถือว่าสมมติฐานล้มเหลว'),
    'feature_leakage_auditor': ('ผู้ตรวจ feature',
        'ยืนยันว่า feature ทุกตัวใช้เฉพาะข้อมูลก่อนเวลาทำนาย'),
    'selection_leakage_auditor': ('ผู้ตรวจขั้นตอนคัดเลือกสูตร',
        'ตรวจการเลือกสูตร การปรับพารามิเตอร์ การสร้างเลข และการจัดอันดับว่าไม่มีข้อมูลอนาคต'),
    'backtest_engineer': ('วิศวกร Backtest',
        'สร้าง walk-forward evaluation บนข้อมูลพัฒนาที่อนุญาต'),
    'replication_inspector': ('ผู้ตรวจการทำซ้ำ',
        'ตรวจ seed การตั้งค่า และการรันซ้ำได้'),
    'uniform_baseline_statistician': ('นักสถิติฐานสุ่ม',
        'เทียบผลกับเลขสุ่มสม่ำเสมอ 5 ชุดไม่ซ้ำในงวดเดียวกันหลาย seed'),
    'metrics_inspector': ('ผู้ตรวจตัวชี้วัด',
        'ตรวจนิยามตัวชี้วัด ผลหลัก 6 หลักครบ และคะแนนตรงบางหลัก'),
    'false_positive_tester': ('ผู้ทดสอบผลบวกลวง',
        'รัน negative controls โดยสลับผลหรือใช้ข้อมูลจำลองที่ไม่มีสัญญาณ'),
    'multiple_attempts_inspector': ('ผู้ตรวจการลองหลายสูตร',
        'ตรวจการลองหลายสูตรและบันทึกเมื่อผลยังสนับสนุนเหนือการสุ่มไม่ได้'),
    'debate_moderator': ('ผู้ดำเนินการอภิปราย',
        'จัด 10 รอบ รอบแรกอำพราง แล้วส่งข้อโต้แย้งและผลทดสอบย่อ'),
    'evidence_inspector': ('ผู้ตรวจหลักฐาน',
        'ตรวจรหัสหลักฐานและเก็บความเห็นต่าง'),
    'result_combiner': ('วิศวกรรวมผล',
        'รวมผลตามวิธีจัดอันดับที่กำหนดล่วงหน้า คืนเลข 5 ชุดที่ต่างกัน'),
    'ticket_set_inspector': ('ผู้ตรวจชุดเลข',
        'ตรวจรูปแบบ จำนวน และเลขซ้ำที่ขอบเขต API'),
    'storage_engineer': ('วิศวกรจัดเก็บ',
        'ล็อกชุดแรกของแต่ละงวดก่อนออกรางวัล บันทึกเวลา เลข เวอร์ชัน และ fingerprint'),
    'registration_time_inspector': ('ผู้ตรวจเวลาลงทะเบียน',
        'ตรวจเวลาลงทะเบียนและการกดซ้ำ/retry/การเปลี่ยนเลขหลังล็อก'),
    'ui_engineer': ('วิศวกร UI',
        'แสดงสถานะทีม รอบ Debate ผลทดสอบ และเหตุผลย่อของการเลือกบน Live Feed'),
    'post_draw_results_inspector': ('ผู้ตรวจผลหลังงวด',
        'นับทุกงวดที่ล็อกไว้รวมงวดที่ไม่ถูก และสรุปเทียบกับชุดสุ่มที่ลงทะเบียนไว้'),
}

TEAM_BY_ID = {team['id']: team for team in TEAMS}
TEAM_IDS = tuple(team['id'] for team in TEAMS)
TEAM_ROLES = {team['id']: team['roles'] for team in TEAMS}
WORK_ITEM_TO_TEAM = {team['work_item']: team['id'] for team in TEAMS}

ROLES = tuple(
    {'id': role_id, 'team': team['id'], 'label_th': _ROLE_TEXT[role_id][0],
     'instruction': _ROLE_TEXT[role_id][1]}
    for team in TEAMS for role_id in team['roles']
)
ROLE_BY_ID = {role['id']: role for role in ROLES}
ROLE_IDS = tuple(role['id'] for role in ROLES)
