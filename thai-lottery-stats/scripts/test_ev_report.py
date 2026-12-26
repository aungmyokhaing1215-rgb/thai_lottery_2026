"""Synthetic-only tests for `ev_report` (Top #2 EV math). No network, DB, or real data."""
import math
import re
import sys
import unittest
from pathlib import Path
from typing import Any, cast

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import ev_report  # noqa: E402

BUYPLAN_JS = REPO_ROOT / 'static' / 'buyplan-ui.js'
TICKETS = ['123456', '234567', '345678', '456789', '567890']


def make_actual(**overrides):
    """A full draw_history-style row; defaults never match the test tickets."""
    row = {
        'date': '2027-01-01',
        'prize1': '999999',
        'front3_1': '111',
        'front3_2': '222',
        'back3_1': '333',
        'back3_2': '444',
        'bottom2': '99',
        'near1_1': '888888',
        'near1_2': '777777',
        'prize2_1': '210001',
        'prize2_2': '210002',
        'prize2_3': '210003',
        'prize2_4': '210004',
        'prize2_5': '210005',
        'prize3_1': '310001',
        'prize3_2': '310002',
        'prize3_3': '310003',
        'prize3_4': '310004',
        'prize3_5': '310005',
        'prize3_6': '310006',
        'prize3_7': '310007',
        'prize3_8': '310008',
        'prize3_9': '310009',
        'prize3_10': '310010',
        'prize4': ' '.join(f'4100{i:02d}' for i in range(1, 51)),
        'prize5': ' '.join(f'510{i:03d}' for i in range(1, 101)),
    }
    row.update(overrides)
    return row


class PrizeTableTest(unittest.TestCase):
    def test_ticket_ev_is_48(self):
        self.assertEqual(ev_report.ticket_ev(), 48.0)
        self.assertEqual(ev_report.EXPECTED_RETURN, 48.0)
        self.assertEqual(ev_report.TICKET_PRICE, 80.0)
        # The stake does not change the prize-table payout sum.
        self.assertEqual(ev_report.ticket_ev(price=50), 48.0)

    def test_tier_breakdown_rows_and_contributions(self):
        rows = ev_report.tier_breakdown()
        self.assertEqual(len(rows), 9)
        self.assertEqual([r['tier'] for r in rows], [t[0] for t in ev_report.TIERS])
        self.assertEqual([r['label'] for r in rows], [t[1] for t in ev_report.TIERS])
        for row, (tier, _label, prize, prob) in zip(rows, ev_report.TIERS):
            with self.subTest(tier=tier):
                self.assertEqual(set(row), {'tier', 'label', 'prize', 'probability', 'expected'})
                self.assertEqual(row['prize'], prize)
                self.assertAlmostEqual(row['probability'], prob, places=15)
                self.assertAlmostEqual(row['expected'], prize * prob, places=9)
        self.assertEqual(sum(r['expected'] for r in rows), 48.0)

        by_tier = {r['tier']: r for r in rows}
        expected = {
            'prize1': 6.0, 'near1': 0.2, 'prize2': 1.0, 'prize3': 0.8, 'prize4': 2.0,
            'prize5': 2.0, 'front3': 8.0, 'back3': 8.0, 'bottom2': 20.0,
        }
        for tier, value in expected.items():
            with self.subTest(tier=tier):
                self.assertAlmostEqual(by_tier[tier]['expected'], value, places=12)

    def test_js_prize_table_and_return_parity(self):
        text = BUYPLAN_JS.read_text(encoding='utf-8')

        block = re.search(r'const\s+BP_TICKET_PRIZES\s*=\s*\{([^}]*)\}', text)
        self.assertIsNotNone(block, 'BP_TICKET_PRIZES object not found')
        assert block is not None
        pairs = {key: int(value) for key, value in re.findall(r'(\w+)\s*:\s*(\d+)', block.group(1))}
        self.assertEqual(len(pairs), 9)
        self.assertEqual(set(pairs), {tier for tier, *_ in ev_report.TIERS})
        for tier, _label, prize, _prob in ev_report.TIERS:
            with self.subTest(tier=tier):
                self.assertEqual(pairs[tier], prize)

        ret = re.search(r'const\s+BP_TICKET_EXPECTED_RETURN\s*=\s*(\d+)\s*;', text)
        self.assertIsNotNone(ret, 'BP_TICKET_EXPECTED_RETURN not found')
        assert ret is not None
        self.assertEqual(int(ret.group(1)), ev_report.EXPECTED_RETURN)

        cfg = re.search(r'const\s+BP_DEFAULT_CONFIG\s*=\s*\{([^}]*)\}', text)
        self.assertIsNotNone(cfg, 'BP_DEFAULT_CONFIG not found')
        assert cfg is not None
        price = re.search(r'ticketPrice\s*:\s*(\d+)', cfg.group(1))
        self.assertIsNotNone(price, 'ticketPrice not found in BP_DEFAULT_CONFIG')
        assert price is not None
        self.assertEqual(float(price.group(1)), ev_report.TICKET_PRICE)

        # JS derivation comment (static/buyplan-ui.js:86-89): payout / 1,000,000 == 48.
        payout = (6_000_000 + 2 * 100_000 + 5 * 200_000 + 10 * 80_000 + 50 * 40_000
                  + 100 * 20_000 + 2 * 1000 * 4_000 + 2 * 1000 * 4_000 + 10_000 * 2_000)
        self.assertEqual(payout, 48_000_000)
        self.assertEqual(payout / 1_000_000, 48)

    def test_edge_required(self):
        edge = ev_report.edge_required()
        self.assertEqual(set(edge), {'price', 'expected_return', 'ticket_ev', 'lr', 'bits'})
        self.assertEqual(edge['price'], 80.0)
        self.assertEqual(edge['expected_return'], 48.0)
        self.assertEqual(edge['ticket_ev'], 48.0)
        self.assertAlmostEqual(edge['lr'], 80 / 48, places=12)
        self.assertAlmostEqual(edge['lr'], 1.6667, places=4)
        self.assertAlmostEqual(edge['bits'], math.log2(80 / 48), places=12)
        self.assertEqual(round(edge['bits'], 4), 0.7370)

        dearer = ev_report.edge_required(100)
        self.assertEqual(dearer['price'], 100.0)
        self.assertAlmostEqual(dearer['lr'], 100 / 48, places=12)
        self.assertAlmostEqual(dearer['bits'], math.log2(100 / 48), places=12)

        with self.assertRaises(ValueError):
            ev_report.edge_required(0)


class SettleTicketTest(unittest.TestCase):
    def test_prize1_only(self):
        result = ev_report.settle_ticket('123456', make_actual(prize1='123456'))
        self.assertEqual(result['wins'], [
            {'tier': 'prize1', 'label': 'รางวัลที่ 1', 'amount': 6_000_000},
        ])
        self.assertEqual(result['total'], 6_000_000.0)
        self.assertIsInstance(result['total'], float)

    def test_front3_either_column(self):
        first = ev_report.settle_ticket('123777', make_actual(front3_1='123'))
        self.assertEqual([w['tier'] for w in first['wins']], ['front3'])
        self.assertEqual(first['wins'][0]['label'], 'เลขหน้า 3 ตัว')
        self.assertEqual(first['wins'][0]['amount'], 4_000)
        self.assertEqual(first['total'], 4_000.0)

        second = ev_report.settle_ticket('987111', make_actual(front3_2='987'))
        self.assertEqual([w['tier'] for w in second['wins']], ['front3'])
        self.assertEqual(second['total'], 4_000.0)

    def test_back3_either_column(self):
        first = ev_report.settle_ticket('333456', make_actual(back3_1='456'))
        self.assertEqual([w['tier'] for w in first['wins']], ['back3'])
        self.assertEqual(first['wins'][0]['label'], 'เลขท้าย 3 ตัว')
        self.assertEqual(first['wins'][0]['amount'], 4_000)
        self.assertEqual(first['total'], 4_000.0)

        second = ev_report.settle_ticket('345789', make_actual(back3_2='789'))
        self.assertEqual([w['tier'] for w in second['wins']], ['back3'])
        self.assertEqual(second['total'], 4_000.0)

    def test_bottom2(self):
        result = ev_report.settle_ticket('987656', make_actual(bottom2='56'))
        self.assertEqual([w['tier'] for w in result['wins']], ['bottom2'])
        self.assertEqual(result['wins'][0]['label'], 'เลขท้าย 2 ตัว')
        self.assertEqual(result['total'], 2_000.0)

    def test_near1_either_column(self):
        for field in ('near1_1', 'near1_2'):
            with self.subTest(field=field):
                result = ev_report.settle_ticket('654321', make_actual(**{field: '654321'}))
                self.assertEqual([w['tier'] for w in result['wins']], ['near1'])
                self.assertEqual(result['wins'][0]['label'], 'ข้างเคียงที่ 1')
                self.assertEqual(result['total'], 100_000.0)

    def test_prize2_and_prize3_membership(self):
        p2 = ev_report.settle_ticket('220003', make_actual(prize2_3='220003'))
        self.assertEqual([w['tier'] for w in p2['wins']], ['prize2'])
        self.assertEqual(p2['wins'][0]['label'], 'รางวัลที่ 2')
        self.assertEqual(p2['total'], 200_000.0)

        p3 = ev_report.settle_ticket('330010', make_actual(prize3_10='330010'))
        self.assertEqual([w['tier'] for w in p3['wins']], ['prize3'])
        self.assertEqual(p3['wins'][0]['label'], 'รางวัลที่ 3')
        self.assertEqual(p3['total'], 80_000.0)

    def test_prize4_and_prize5_lists(self):
        p4 = ev_report.settle_ticket('410025', make_actual())
        self.assertEqual([w['tier'] for w in p4['wins']], ['prize4'])
        self.assertEqual(p4['wins'][0]['label'], 'รางวัลที่ 4')
        self.assertEqual(p4['total'], 40_000.0)

        p5 = ev_report.settle_ticket('510075', make_actual())
        self.assertEqual([w['tier'] for w in p5['wins']], ['prize5'])
        self.assertEqual(p5['wins'][0]['label'], 'รางวัลที่ 5')
        self.assertEqual(p5['total'], 20_000.0)

    def test_prize4_and_prize5_whitespace_split(self):
        p4 = ev_report.settle_ticket(
            '410025', make_actual(prize4='  410001\t410025\n410050  '))
        self.assertEqual([w['tier'] for w in p4['wins']], ['prize4'])
        self.assertEqual(p4['total'], 40_000.0)

        p5 = ev_report.settle_ticket(
            '510100', make_actual(prize5='510001 510099 510100'))
        self.assertEqual([w['tier'] for w in p5['wins']], ['prize5'])
        self.assertEqual(p5['total'], 20_000.0)

    def test_full_table_stacks_all_nine_tiers_in_js_order(self):
        ticket = '123456'
        actual = make_actual(
            prize1=ticket,
            front3_1=ticket[:3],
            back3_1=ticket[-3:],
            bottom2=ticket[-2:],
            near1_2=ticket,
            prize2_4=ticket,
            prize3_7=ticket,
            prize4=f'{ticket} ' + ' '.join(f'4100{i:02d}' for i in range(1, 50)),
            prize5=f'{ticket} ' + ' '.join(f'510{i:03d}' for i in range(1, 100)),
        )
        result = ev_report.settle_ticket(ticket, actual)
        self.assertEqual([w['tier'] for w in result['wins']], [
            'prize1', 'front3', 'back3', 'bottom2', 'near1',
            'prize2', 'prize3', 'prize4', 'prize5',
        ])
        self.assertEqual([w['label'] for w in result['wins']], [
            'รางวัลที่ 1', 'เลขหน้า 3 ตัว', 'เลขท้าย 3 ตัว', 'เลขท้าย 2 ตัว',
            'ข้างเคียงที่ 1', 'รางวัลที่ 2', 'รางวัลที่ 3', 'รางวัลที่ 4', 'รางวัลที่ 5',
        ])
        self.assertEqual([w['amount'] for w in result['wins']], [
            6_000_000, 4_000, 4_000, 2_000, 100_000, 200_000, 80_000, 40_000, 20_000,
        ])
        self.assertEqual(result['total'], 6_450_000.0)

    def test_missing_columns_count_as_misses(self):
        prize1_only = ev_report.settle_ticket('123456', {'prize1': '123456'})
        self.assertEqual([w['tier'] for w in prize1_only['wins']], ['prize1'])
        self.assertEqual(ev_report.settle_ticket('123456', {}), {'wins': [], 'total': 0.0})
        self.assertEqual(ev_report.settle_ticket('123456', cast(Any, None)),
                         {'wins': [], 'total': 0.0})

    def test_non_string_or_wrong_width_fields_do_not_win(self):
        actual = make_actual(
            prize1=123456, front3_1=123, back3_1=456, bottom2=56,
            near1_1=654321, prize2_1=220003, prize3_1=330010,
            prize4=['410025'], prize5=None,
        )
        self.assertEqual(ev_report.settle_ticket('123456', actual),
                         {'wins': [], 'total': 0.0})

        wrong = make_actual(prize1='1234567', front3_1='1234', back3_1='4567',
                            bottom2='567', prize4='41002', prize5='51007')
        self.assertEqual(ev_report.settle_ticket('123456', wrong),
                         {'wins': [], 'total': 0.0})

    def test_padding_mirrors_bpPad(self):
        result = ev_report.settle_ticket('12345', make_actual(prize1='012345'))
        self.assertEqual([w['tier'] for w in result['wins']], ['prize1'])
        self.assertEqual(result['total'], 6_000_000.0)
        self.assertEqual(ev_report.settle_ticket(cast(Any, 12345), make_actual(prize1='012345')),
                         result)

    def test_return_shape(self):
        result = ev_report.settle_ticket('123456', make_actual())
        self.assertEqual(set(result), {'wins', 'total'})
        self.assertIsInstance(result['total'], float)


class PortfolioSummaryTest(unittest.TestCase):
    def test_contract_example_five_tickets(self):
        summary = ev_report.portfolio_summary(
            ['111111', '222222', '333333', '444444', '555555'])
        self.assertEqual(set(summary), {
            'tickets', 'spend', 'expected_return', 'expected_net', 'edge_needed_lr'})
        self.assertEqual(summary['tickets'], 5)
        self.assertEqual(summary['spend'], 400.0)
        self.assertEqual(summary['expected_return'], 240.0)
        self.assertEqual(summary['expected_net'], -160.0)
        self.assertAlmostEqual(summary['edge_needed_lr'], 80 / 48, places=12)

    def test_custom_price(self):
        summary = ev_report.portfolio_summary(['111111', '222222'], price=100)
        self.assertEqual(summary['tickets'], 2)
        self.assertEqual(summary['spend'], 200.0)
        self.assertEqual(summary['expected_return'], 96.0)
        self.assertEqual(summary['expected_net'], -104.0)
        self.assertAlmostEqual(summary['edge_needed_lr'], 100 / 48, places=12)

    def test_expected_return_is_independent_of_digits(self):
        for numbers in (['000000', '999999'], ['123456', '654321'], TICKETS):
            with self.subTest(numbers=numbers):
                summary = ev_report.portfolio_summary(numbers)
                self.assertEqual(summary['expected_return'], 48.0 * len(numbers))
                self.assertEqual(summary['expected_net'], -32.0 * len(numbers))

    def test_empty_portfolio(self):
        summary = ev_report.portfolio_summary([])
        self.assertEqual(summary['tickets'], 0)
        self.assertEqual(summary['spend'], 0.0)
        self.assertEqual(summary['expected_return'], 0.0)
        self.assertEqual(summary['expected_net'], 0.0)
        self.assertAlmostEqual(summary['edge_needed_lr'], 80 / 48, places=12)

    def test_rejects_bad_numbers(self):
        for case in (None, '123456', ['12345'], ['1234567'], [123456], ['abcdef'],
                     [None], 123456):
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    ev_report.portfolio_summary(case)


class RealizedReportTest(unittest.TestCase):
    def test_hit_draw_winning_prize1(self):
        rows = [{'numbers': TICKETS, 'actual': make_actual(prize1='123456')}]
        report = ev_report.realized_report(rows)
        self.assertEqual(set(report), {
            'draws', 'tickets', 'spend', 'realized_baht', 'expected_baht', 'delta'})
        self.assertEqual(report, {
            'draws': 1, 'tickets': 5, 'spend': 400.0, 'realized_baht': 6_000_000.0,
            'expected_baht': 240.0, 'delta': 5_999_760.0,
        })

    def test_miss_draw(self):
        rows = [{'numbers': TICKETS, 'actual': make_actual()}]
        report = ev_report.realized_report(rows)
        self.assertEqual(report, {
            'draws': 1, 'tickets': 5, 'spend': 400.0, 'realized_baht': 0.0,
            'expected_baht': 240.0, 'delta': -240.0,
        })

    def test_hit_delta_exceeds_miss_delta_by_the_jackpot(self):
        hit = ev_report.realized_report(
            [{'numbers': TICKETS, 'actual': make_actual(prize1='123456')}])
        miss = ev_report.realized_report([{'numbers': TICKETS, 'actual': make_actual()}])
        self.assertEqual(hit['delta'] - miss['delta'], 6_000_000.0)

    def test_multi_draw_aggregate(self):
        rows = [
            {'numbers': TICKETS, 'actual': make_actual(prize1='123456')},
            {'numbers': TICKETS, 'actual': make_actual(bottom2='56')},
        ]
        report = ev_report.realized_report(rows)
        self.assertEqual(report['draws'], 2)
        self.assertEqual(report['tickets'], 10)
        self.assertEqual(report['spend'], 800.0)
        self.assertEqual(report['realized_baht'], 6_002_000.0)
        self.assertEqual(report['expected_baht'], 480.0)
        self.assertEqual(report['delta'], 6_001_520.0)

    def test_empty_rows(self):
        empty = {'draws': 0, 'tickets': 0, 'spend': 0.0, 'realized_baht': 0.0,
                 'expected_baht': 0.0, 'delta': 0.0}
        self.assertEqual(ev_report.realized_report([]), empty)
        self.assertEqual(ev_report.realized_report(None), empty)

    def test_rejects_non_mapping_row(self):
        with self.assertRaises(ValueError):
            ev_report.realized_report([['123456']])


if __name__ == '__main__':
    unittest.main()
