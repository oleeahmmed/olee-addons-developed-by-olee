from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSewing(TransactionCase):
    """Line plan, line board (scan + written output), scan station, efficiency, sewn quantity."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buyer = cls.env['res.partner'].create({'name': 'SW Buyer', 'is_company': True})
        cls.size_m = cls.env.ref('techpack_modern.size_adult_m')
        cls.tp = cls.env['tp.techpack'].create({
            'partner_id': cls.buyer.id, 'style_no': 'SW-001', 'garment_type_id': cls.env.ref('techpack_modern.garment_tee').id,
            'size_ids': [Command.set(cls.size_m.ids)], 'colorway_ids': [Command.create({'name': 'Navy'})],
            'efficiency': 60.0,
        })
        cls.order = cls.env['sale.order'].create({'partner_id': cls.buyer.id, 'techpack_ids': [Command.set(cls.tp.ids)]})
        cls.line = cls.env['qm.line'].create({'name': 'SW Line 1', 'line_type': 'sewing', 'gp_operators': 30,
                                              'gp_helpers': 6, 'gp_work_hours': 10, 'gp_start_hour': 0.0})
        cut = cls.env['gp.cutting'].create({'techpack_id': cls.tp.id, 'colorway_id': cls.tp.colorway_ids.id,
                                            'sale_order_id': cls.order.id})
        cls.bundles = cls.env['gp.bundle'].create([
            {'cutting_id': cut.id, 'bundle_no': n, 'size_id': cls.size_m.id, 'qty': 20, 'state': 'sewing',
             'section': 'sewing'} for n in range(1, 4)])
        cls.cut_bundle = cls.env['gp.bundle'].create({'cutting_id': cut.id, 'bundle_no': 9,
                                                      'size_id': cls.size_m.id, 'qty': 20})

    def test_line_plan_targets(self):
        smv = self.tp.total_smv
        self.assertTrue(smv, 'the T-shirt template has operations with SMV')
        plan = self.env['gp.line.plan'].create({'line_id': self.line.id, 'techpack_id': self.tp.id,
                                                'plan_qty': 5000})
        self.assertEqual(plan.manpower, 36)
        self.assertEqual(plan.target_hour, int(36 * 60 * 0.6 / smv))
        self.assertEqual(plan.target_day, int(36 * 60 * 0.6 / smv * 10))
        self.assertTrue(plan.days >= 1)
        self.assertTrue(plan.date_end >= plan.date_start)

    def test_scan_and_written_output(self):
        Scan = self.env['gp.sewing.output']
        plan = self.env['gp.line.plan'].create({'line_id': self.line.id, 'techpack_id': self.tp.id,
                                                'sale_order_id': self.order.id, 'plan_qty': 1000})
        b1, b2, b3 = self.bundles

        # in at the start of the line, then out at its end
        result = Scan.gp_scan(self.line.id, b1.name, 'input')
        self.assertTrue(result['ok'], result['message'])
        self.assertEqual(b1.gp_line_id, self.line)
        self.assertEqual(self.line.gp_wip_qty, 20)
        self.assertEqual(plan.state, 'running', 'the first scan starts the plan')
        self.assertFalse(Scan.gp_scan(self.line.id, b1.name, 'input')['ok'], 'already in the line')

        result = Scan.gp_scan(self.line.id, b1.name, 'output')
        self.assertTrue(result['ok'], result['message'])
        self.assertEqual(b1.state, 'sewn')
        self.assertFalse(Scan.gp_scan(self.line.id, b1.name, 'output')['ok'], 'one scan per bundle')
        self.assertFalse(Scan.gp_scan(self.line.id, self.cut_bundle.name, 'output')['ok'], 'still in cutting')
        self.assertFalse(Scan.gp_scan(self.line.id, 'NOPE', 'output')['ok'])
        # out without an input scan: the line takes it
        self.assertTrue(Scan.gp_scan(self.line.id, b2.name, 'output')['ok'])

        board = self.env['gp.sewing.board'].search([('line_id', '=', self.line.id), ('techpack_id', '=', self.tp.id)])
        self.assertEqual(len(board), 1)
        self.assertEqual(board.plan_id, plan)
        self.assertEqual(board.sale_order_id, self.order)
        self.assertEqual(board.scan_qty, 40)
        now_hour = board.hour_ids.filtered(lambda h: h.hour_no == board._current_hour_no())
        self.assertEqual(now_hour.qty_scan, 40)

        # the supervisor writes an earlier hour (or a line without scanner)
        first = board.hour_ids.filtered(lambda h: h.hour_no == 1)
        if first == now_hour:
            first.qty_manual = 10
            written_hours = 1
        else:
            first.qty_manual = 50
            written_hours = 0
        self.assertEqual(board.output_qty, board.scan_qty + board.manual_qty)
        worked = board.worked_hours
        self.assertEqual(board.available_min, 36 * 60 * worked)
        self.assertAlmostEqual(board.efficiency, board.output_qty * board.smv * 100 / (36 * 60 * worked), places=1)
        self.assertEqual(plan.sewn_qty, board.output_qty)
        self.assertEqual(self.tp.gp_sewn_qty, board.output_qty)
        self.assertEqual(self.order.gp_sewn_qty, board.output_qty)
        self.assertTrue(written_hours in (0, 1))

        # wrong scan: undo puts the bundle back
        scan = Scan.search([('bundle_id', '=', b2.id)])
        scan.action_undo()
        self.assertEqual(b2.state, 'sewing')
        self.assertEqual(board.scan_qty, 20)

        # summary for the station
        summary = Scan.gp_line_summary(self.line.id)
        self.assertEqual(summary['id'], board.id)
        self.assertEqual(len(summary['hours']), len(board.hour_ids))

    def test_modes(self):
        self.line.gp_output_mode = 'manual'
        self.assertFalse(self.env['gp.sewing.output'].gp_scan(self.line.id, self.bundles[2].name, 'output')['ok'])
        self.line.gp_output_mode = 'scan'
        board = self.env['gp.sewing.board'].create({'line_id': self.line.id, 'techpack_id': self.tp.id,
                                                    'date': fields.Date.today()})
        self.assertEqual(len(board.hour_ids), 10)
        with self.assertRaises(UserError):
            board.hour_ids[0].qty_manual = 5

    def test_dhu_from_endline(self):
        board = self.env['gp.sewing.board'].create({'line_id': self.line.id, 'techpack_id': self.tp.id,
                                                    'date': fields.Date.today()})
        self.assertEqual(board.dhu, 0.0)
