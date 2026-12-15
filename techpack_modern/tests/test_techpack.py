from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestTechPack(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buyer = cls.env['res.partner'].create({'name': 'TP Buyer', 'is_company': True})
        cls.tee = cls.env.ref('techpack_modern.garment_tee')
        cls.adult = cls.env.ref('techpack_modern.range_adult')
        cls.size_m = cls.env.ref('techpack_modern.size_adult_m')
        cls.size_s = cls.env.ref('techpack_modern.size_adult_s')
        cls.size_l = cls.env.ref('techpack_modern.size_adult_l')

    def _techpack(self, **vals):
        return self.env['tp.techpack'].create(dict({
            'partner_id': self.buyer.id, 'style_no': 'TST-001', 'style_name': 'Test tee',
            'garment_type_id': self.tee.id,
        }, **vals))

    def _row(self, tp, code):
        return next(r for r in tp.spec_sheet['rows'] if r['code'] == code)

    def test_new_techpack_from_garment_type(self):
        tp = self._techpack()
        self.assertTrue(tp.name.startswith('TP/'))
        self.assertEqual(tp.size_range_id, self.adult)
        self.assertEqual(len(tp.size_ids), 7)
        self.assertEqual(tp.base_size_id, self.size_m)
        self.assertEqual(tp.pom_count, len(self.tee.pom_ids))
        self.assertEqual(len(tp.operation_ids), len(self.tee.operation_ids))
        self.assertAlmostEqual(tp.total_smv, self.tee.total_smv)
        self.assertEqual(len(tp.bom_ids), len(self.tee.bom_ids))
        # graded from the base size: chest 52 at M, grade 2.5
        chest = self._row(tp, 'B')
        self.assertEqual(chest['values'][str(self.size_m.id)], 52)
        self.assertEqual(chest['values'][str(self.size_l.id)], 54.5)
        self.assertEqual(chest['values'][str(self.size_s.id)], 49.5)
        self.assertTrue(chest['critical'])

    def test_spec_sheet_write_is_cleaned(self):
        tp = self._techpack()
        tp.spec_sheet = {'rows': [
            {'code': 'A', 'name': 'Body length', 'tol_minus': '1.5', 'tol_plus': 'x', 'grade': 2,
             'values': {str(self.size_m.id): '72,0', str(self.size_l.id): '', 'bad': 'abc'}},
            {'code': '', 'name': ''},  # empty rows go away
        ]}
        rows = tp.spec_sheet['rows']
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]['key'])
        self.assertEqual(rows[0]['tol_minus'], 1.5)
        self.assertEqual(rows[0]['tol_plus'], 0.0)
        self.assertEqual(rows[0]['values'], {str(self.size_m.id): 72.0}, 'a decimal comma is a number, text is dropped')
        tp.spec_sheet = {'rows': [{'code': 'A', 'name': 'Body length', 'values': {str(self.size_m.id): 72}}]}
        table = tp.spec_table()
        self.assertEqual([name for _id, name in table['sizes']][:3], ['XS', 'S', 'M'])
        self.assertEqual(table['rows'][0]['cells'][2], 72)
        self.assertEqual(table['rows'][0]['cells'][0], '')

    def test_template_rows_for_the_widget(self):
        tp = self._techpack()
        rows = tp.get_spec_template(self.tee.id, [self.size_s.id, self.size_m.id, self.size_l.id], self.size_m.id)
        body = next(r for r in rows if r['code'] == 'A')
        self.assertEqual(body['values'], {str(self.size_s.id): 70, str(self.size_m.id): 72, str(self.size_l.id): 74})

    def test_costing(self):
        tp = self._techpack(cpm=0.08, efficiency=50, commercial_pct=0, margin_pct=0, target_fob=3.0, order_qty=1200)
        tp.bom_ids.unlink()
        tp.write({'bom_ids': [
            Command.create({'category': 'fabric', 'name': 'Jersey', 'consumption': 3.0, 'cons_basis': 'dozen',
                            'wastage': 10, 'unit_price': 4.0}),
            Command.create({'category': 'label', 'name': 'Main label', 'consumption': 1, 'cons_basis': 'pcs',
                            'unit_price': 0.02}),
        ], 'artwork_ids': [Command.create({'kind': 'print', 'name': 'Chest print', 'cost_pc': 0.10})]})
        fabric = tp.bom_ids.filtered(lambda b: b.category == 'fabric')
        self.assertAlmostEqual(fabric.qty_per_pc, 0.275)
        self.assertAlmostEqual(tp.fabric_cost, 13.2)  # 3.3 kg/dz × 4.0
        self.assertAlmostEqual(tp.trims_cost, 0.24)
        self.assertAlmostEqual(tp.emb_cost, 1.2)
        smv = tp.total_smv
        self.assertAlmostEqual(tp.cm_cost, smv * 0.08 * 12 * 2, places=2)  # ÷ 50% efficiency
        self.assertAlmostEqual(tp.fob_dozen, 13.2 + 0.24 + 1.2 + tp.cm_cost, places=2)
        self.assertAlmostEqual(tp.fob_pc, tp.fob_dozen / 12, places=2)
        self.assertAlmostEqual(tp.fob_gap, 3.0 - tp.fob_pc, places=2)
        self.assertAlmostEqual(tp.order_value, tp.fob_pc * 1200, delta=0.05)
        tp.write({'commercial_pct': 5, 'margin_pct': 10})
        self.assertAlmostEqual(tp.fob_dozen, tp.total_cost * 1.05 * 1.10, places=1)

    def test_completeness_and_workflow(self):
        tp = self._techpack()
        self.assertIn('Sketch', tp.missing_sections)
        self.assertIn('Colourways', tp.missing_sections)
        tp.write({
            'image_front': 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
            'colorway_ids': [Command.create({'name': 'Navy', 'pantone': '19-4052 TCX'})],
            'fold_method': 'standard', 'pcs_per_carton': 36,
        })
        tp.bom_ids.filtered(lambda b: b.category == 'fabric').write({'unit_price': 4.0})
        self.assertEqual(tp.completeness, 100, tp.missing_sections)
        self.assertEqual(tp.pending_approvals, 1, 'the lab dip waits')
        tp.colorway_ids.lab_dip_state = 'approved'
        self.assertTrue(tp.colorway_ids.lab_dip_date)
        self.assertEqual(tp.pending_approvals, 0)

        with self.assertRaises(UserError):
            tp.action_production()
        tp.action_send_buyer()
        self.assertEqual(tp.state, 'sent')
        self.assertTrue(tp.sent_date)
        tp.action_approve()
        tp.action_production()
        self.assertEqual(tp.state, 'production')

    def test_send_needs_spec(self):
        tp = self.env['tp.techpack'].create({'partner_id': self.buyer.id, 'style_no': 'EMPTY'})
        with self.assertRaises(UserError):
            tp.action_send_buyer()

    def test_revision(self):
        tp = self._techpack()
        tp.action_send_buyer()
        action = tp.action_new_revision()
        rev1 = self.env['tp.techpack'].browse(action['res_id'])
        self.assertEqual(tp.state, 'superseded')
        self.assertEqual((rev1.name, rev1.revision, rev1.previous_id, rev1.origin_id), (tp.name, 1, tp, tp))
        self.assertEqual(rev1.state, 'draft')
        self.assertEqual(rev1.spec_sheet, tp.spec_sheet)
        self.assertEqual(len(rev1.operation_ids), len(tp.operation_ids))
        self.assertFalse(rev1.operation_ids & tp.operation_ids)
        self.assertEqual(rev1.revision_count, 2)
        self.assertEqual(rev1.display_name, 'TST-001 · Test tee (Rev 1)')
        with self.assertRaises(UserError):
            tp.action_new_revision()
        rev2 = self.env['tp.techpack'].browse(rev1.action_new_revision()['res_id'])
        self.assertEqual(rev2.revision, 2)

    def test_samples(self):
        tp = self._techpack()
        action = tp.action_new_sample()
        self.assertEqual(action['context']['default_sample_type'], 'proto')
        first = self.env['tp.sample'].with_context(**action['context']).create({})
        self.assertEqual((first.round_no, first.size_id), (1, self.size_m))
        first.action_sent()
        self.assertEqual(tp.pending_approvals, 1)
        first.buyer_comments = 'Chest too wide'
        first.action_reject()
        again = self.env['tp.sample'].browse(first.action_resubmit()['res_id'])
        self.assertEqual((again.sample_type, again.round_no, again.state), ('proto', 2, 'plan'))
        self.assertIn('Chest too wide', again.action_taken)
        again.action_sent()
        again.action_approve()
        self.assertEqual(tp.action_new_sample()['context']['default_sample_type'], 'fit', 'the next sample type')
        self.assertIn('Proto Sample', tp.last_sample_state)

    def test_sale_order_link_and_product(self):
        tp = self._techpack()
        order = self.env['sale.order'].create({'partner_id': self.buyer.id, 'techpack_ids': [Command.set(tp.ids)]})
        self.assertEqual(tp.sale_order_ids, order)
        self.assertEqual(order.techpack_count, 1)
        self.assertEqual(order.action_view_techpacks()['res_id'], tp.id)
        tp.action_create_product()
        codes = tp.product_tmpl_id.product_variant_ids.mapped('default_code')
        self.assertTrue(codes and all(code.startswith('TST-001') for code in codes))

    def test_reports_render(self):
        tp = self._techpack(colorway_ids=[Command.create({'name': 'Navy', 'hex_color': '#1f3a93', 'qty': 600})],
                            artwork_ids=[Command.create({'kind': 'print', 'name': 'Logo', 'cost_pc': 0.1})])
        for xmlid in ('techpack_modern.action_report_techpack', 'techpack_modern.action_report_cost_sheet'):
            html, _type = self.env['ir.actions.report']._render_qweb_html(xmlid, tp.ids)
            self.assertIn(b'TST-001', html)
        html = self.env['ir.actions.report']._render_qweb_html('techpack_modern.action_report_techpack', tp.ids)[0]
        self.assertIn(b'Chest width', html)
        self.assertIn(b'Navy', html)
