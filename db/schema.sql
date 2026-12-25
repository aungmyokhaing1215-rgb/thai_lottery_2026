CREATE TABLE IF NOT EXISTS thai_lottery_3up (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    draw_date DATE NOT NULL UNIQUE,
    first_prize_6d CHAR(6) NOT NULL,
    prize_3up CHAR(3) NOT NULL,
    source_ref VARCHAR(120) DEFAULT 'vicha-w/thai-lotto-archive',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_thai_lottery_draw_date (draw_date),
    INDEX idx_thai_lottery_prize_3up (prize_3up)
);
