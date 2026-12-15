from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSpareParts(TransactionCase):

    def test_issue_parts_moves_stock_and_costs_machine(self):
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        needle = self.env['product.product'].create({'name': 'TEST needle DBx1', 'is_storable': True,
                                                     'standard_price': 5.0})
        self.env['stock.quant']._update_available_quantity(needle, warehouse.lot_stock_id, 100)
        machine = self.env['maintenance.equipment'].create({'name': 'TEST-SNL-P1'})
        request = self.env['maintenance.request'].create({
            'name': 'Needle breaking', 'equipment_id': machine.id, 'maintenance_type': 'corrective',
            'mx_part_ids': [(0, 0, {'product_id': needle.id, 'qty': 4})],
        })
        self.assertTrue(request.mx_parts_to_issue)
        request.action_mx_issue_parts()
        line = request.mx_part_ids
        self.assertEqual(line.state, 'issued')
        self.assertEqual(line.move_id.state, 'done')
        self.assertEqual(needle.with_context(location=warehouse.lot_stock_id.id).qty_available, 96)
        self.assertEqual(request.mx_parts_cost, 20.0)
        self.assertEqual(machine.mx_parts_cost, 20.0)
        self.assertFalse(request.mx_parts_to_issue)
        # issuing again does nothing
        request.action_mx_issue_parts()
        self.assertEqual(len(self.env['stock.move'].search([('product_id', '=', needle.id)])), 1)
