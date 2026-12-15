from datetime import date, timedelta

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMerchandising(TransactionCase):
    """Colour × size breakdown, fabric calculator, line plan, TNA and sample measurements."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buyer = cls.env['res.partner'].create({'name': 'MD Buyer', 'is_company': True})
        cls.tee = cls.env.ref('techpack_modern.garment_tee')
        cls.size_s = cls.env.ref('techpack_modern.size_adult_s')
        cls.size_m = cls.env.ref('techpack_modern.size_adult_m')
        cls.size_l = cls.env.ref('techpack_modern.size_adult_l')

    def _techpack(self, **vals):
        return self.env['tp.techpack'].create(dict({
            'partner_id': self.buyer.id, 'style_no': 'MD-001', 'garment_type_id': self.tee.id,
            'colorway_ids': [(0, 0, {'name': 'Navy'}), (0, 0, {'name': 'White'})],
        }, **vals))

    # ------------------------------------------------------------------ breakdown

    def test_breakdown_sets_quantities(self):
        tp = self._techpack()
        navy, white = tp.colorway_ids
        m, l, s = str(self.size_m.id), str(self.size_l.id), str(self.size_s.id)
        tp.breakdown = {
            'ratio': {s: 1, m: '2', l: 0},
            'rows': {str(navy.id): {m: 100, l: '50'}, str(white.id): {m: 30, 'x': 5, s: -3}},
        }
        self.assertEqual(tp.breakdown['ratio'], {s: 1, m: 2}, 'zero and text are dropped')
        self.assertEqual(tp.breakdown['rows'][str(white.id)], {m: 30})
        self.assertEqual((navy.qty, white.qty, tp.order_qty), (150, 30, 180))
        table = tp.breakdown_table()
        self.assertEqual(table['total'], 180)
        self.assertEqual([row['name'] for row in table['rows']], ['Navy', 'White'])
        self.assertEqual(table['totals'][table['sizes'].index('M')], 130)
        # a new revision keeps the breakdown on its own colourways
        new = self.env['tp.techpack'].browse(tp.action_new_revision()['res_id'])
        self.assertEqual(new.order_qty, 180)
        self.assertEqual(new.breakdown['rows'][str(new.colorway_ids[0].id)], {m: 100, l: 50})

    # ------------------------------------------------------------------ fabric

    def test_fabric_calculator(self):
        tp = self._techpack()
        body = tp.bom_ids.filtered(lambda line: line.name == 'Body fabric')
        self.assertEqual((body.gsm, body.cons_basis), (160, 'dozen'))
        body.action_fabric_from_spec()
        # base size M: body 72 + sleeve 21 + 6, half chest 52 + 4
        self.assertEqual((body.cons_length, body.cons_width), (99, 56))
        self.assertAlmostEqual(body.consumption, 2.129, places=3)   # 99 × 56 × 2 × 160 × 12 ÷ 10^7
        # average size of the order: half M, half L
        m, l = str(self.size_m.id), str(self.size_l.id)
        tp.breakdown = {'ratio': {}, 'rows': {str(tp.colorway_ids[0].id): {m: 100, l: 100}}}
        body.action_fabric_from_spec()
        self.assertEqual((body.cons_length, body.cons_width), (100.5, 57.2))
        self.assertAlmostEqual(body.consumption, 2.207, places=3)   # 100.5 × 57.2 × 2 × 160 × 12 ÷ 10^7
        # price per kg built up like a mill quote
        body.write({'yarn_price': 3.0, 'knit_charge': 0.3, 'dye_charge': 1.2, 'finish_charge': 0.2})
        self.assertAlmostEqual(body.unit_price, 4.7)
        self.assertAlmostEqual(body.cost_dozen, body.consumption * (1 + body.wastage / 100) * 4.7, places=2)
        # a trim keeps the consumption typed in
        thread = tp.bom_ids.filtered(lambda line: line.category == 'thread')
        self.assertEqual((thread.consumption, thread.cons_basis), (180, 'pcs'))

    # ------------------------------------------------------------------ line plan

    def test_line_plan(self):
        tp = self._techpack(line_operators=30, working_hours=10, efficiency=60, order_qty=12000)
        self.assertAlmostEqual(tp.total_smv, 4.17)
        self.assertAlmostEqual(tp.pitch_time, 4.17 / 30, places=3)
        self.assertEqual((tp.target_full_hr, tp.target_hr, tp.target_day), (432, 259, 2590))
        self.assertAlmostEqual(tp.line_days, 12000 / (30 * 60 / 4.17 * 0.6 * 10), places=1)
        side_seam = tp.operation_ids.filtered(lambda op: op.name == 'Side seam with care label')
        self.assertEqual(side_seam.target_full_hr, 86)          # 60 ÷ 0.70
        self.assertAlmostEqual(side_seam.manpower, 0.70 * 30 / 4.17, places=2)
        self.assertAlmostEqual(sum(tp.operation_ids.mapped('manpower')), 30, places=1)
        needs = {name: machines for name, _mp, machines in tp.machine_needs()}
        self.assertEqual(sum(needs.values()), sum(machines for _n, _mp, machines in tp.machine_needs()))
        self.assertIn('Machine', tp.machine_summary)

    # ------------------------------------------------------------------ TNA

    def test_tna_plan_and_auto_done(self):
        ex_factory = date.today() + timedelta(days=60)
        tp = self._techpack(ex_factory_date=ex_factory)
        tp.action_tna_plan()
        templates = self.env['tp.tna.template'].search([])
        self.assertEqual(len(tp.tna_line_ids), len(templates))
        pp = tp.tna_line_ids.filtered(lambda line: line.code == 'pp_sample')
        self.assertEqual(pp.planned_date, ex_factory - timedelta(days=30))
        # 60 days left: everything planned more than 60 days before ex-factory is late already
        late = tp.tna_line_ids.filtered(lambda line: line.planned_date < date.today())
        self.assertTrue(late)
        self.assertEqual(tp.tna_late_count, len(late))
        self.assertEqual(late[0].status, 'late')
        self.assertIn(tp, self.env['tp.techpack'].search([('tna_late_count', '>', 0)]))
        # approving the PP sample closes its task
        sample = self.env['tp.sample'].create({'techpack_id': tp.id, 'sample_type': 'pp'})
        sample.action_sent()
        sample.action_approve()
        self.assertEqual(pp.actual_date, sample.comment_date)
        self.assertEqual(pp.status, 'done')
        # lab dips: all colours approved closes the task
        lab = tp.tna_line_ids.filtered(lambda line: line.code == 'lab_dip')
        tp.colorway_ids[0].lab_dip_state = 'approved'
        self.assertFalse(lab.actual_date)
        tp.colorway_ids[1].lab_dip_state = 'approved'
        self.assertTrue(lab.actual_date)
        # new ex-factory date: open tasks move, done tasks stay
        tp.ex_factory_date = ex_factory + timedelta(days=10)
        tp.action_tna_plan()
        self.assertEqual(len(tp.tna_line_ids), len(templates))
        cutting = tp.tna_line_ids.filtered(lambda line: line.code == 'cutting')
        self.assertEqual(cutting.planned_date, ex_factory + timedelta(days=10 - 22))
        self.assertEqual(pp.planned_date, ex_factory - timedelta(days=30), 'a done task keeps its plan')

    # ------------------------------------------------------------------ sample measurements

    def test_sample_measurements(self):
        tp = self._techpack()
        sample = self.env['tp.sample'].create({'techpack_id': tp.id, 'sample_type': 'fit', 'size_id': self.size_m.id})
        self.assertEqual(len(sample.measure_ids), tp.pom_count, 'loaded from the spec sheet of size M')
        chest = sample.measure_ids.filtered(lambda line: line.code == 'B')
        body = sample.measure_ids.filtered(lambda line: line.code == 'A')
        self.assertEqual((chest.spec, chest.tol_minus, chest.tol_plus, chest.critical), (52, 1, 1, True))
        chest.actual = 53.5
        body.actual = 70.5   # 72 − 1.5: on the limit
        self.assertEqual((chest.diff, chest.result), (1.5, 'fail'))
        self.assertEqual(body.result, 'pass')
        self.assertEqual((sample.measure_count, sample.measure_fail_count), (2, 1))
        # another size: reload
        sample.size_id = self.size_l
        sample.action_load_measures()
        self.assertEqual(sample.measure_ids.filtered(lambda line: line.code == 'B').spec, 54.5)
        self.assertEqual(sample.measure_count, 0)
