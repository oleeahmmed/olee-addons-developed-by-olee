from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestFloorLocation(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        env.user.group_ids = [Command.link(env.ref('stock.group_stock_multi_locations').id)]
        cls.warehouse = env['stock.warehouse'].search([('company_id', '=', env.company.id)], limit=1)
        cls.warehouse.manufacture_steps = 'mrp_one_step'
        Location = env['stock.location']
        Location.action_floor_enable_two_steps()
        cls.stock = cls.warehouse.lot_stock_id
        cls.plating = Location.create({'name': 'Electroplating', 'floor_section': True, 'floor_sequence': 10})
        cls.coating = Location.create({'name': 'DTM Coating', 'floor_section': True, 'floor_sequence': 20})
        cls.packing = Location.create({'name': 'Packing', 'floor_section': True, 'floor_sequence': 30})
        cls.internal = cls.warehouse.int_type_id
        cls.internal.active = True

        Product = env['product.product']
        cls.blank = Product.create({'name': 'Brass Blank', 'type': 'consu', 'is_storable': True})
        cls.chemical = Product.create({'name': 'Nickel Salt', 'type': 'consu', 'is_storable': True})
        cls.button = Product.create({'name': 'Metal Button 20L', 'type': 'consu', 'is_storable': True})
        cls.puller = Product.create({'name': 'Zipper Puller', 'type': 'consu', 'is_storable': True})
        env['mrp.bom'].create({
            'product_tmpl_id': cls.button.product_tmpl_id.id, 'product_qty': 100,
            'bom_line_ids': [Command.create({'product_id': cls.blank.id, 'product_qty': 100}),
                             Command.create({'product_id': cls.chemical.id, 'product_qty': 1})],
        })
        env['mrp.bom'].create({
            'product_tmpl_id': cls.puller.product_tmpl_id.id, 'product_qty': 1,
            'bom_line_ids': [Command.create({'product_id': cls.blank.id, 'product_qty': 1})],
        })
        env['stock.quant']._update_available_quantity(cls.blank, cls.stock, 5000)
        env['stock.quant']._update_available_quantity(cls.chemical, cls.stock, 100)
        cls.buyer = env['res.partner'].create({'name': 'Test Garments Ltd'})
        cls.order = env['sale.order'].create({
            'partner_id': cls.buyer.id, 'client_order_ref': 'PO-7788', 'warehouse_id': cls.warehouse.id,
            'order_line': [
                Command.create({'product_id': cls.button.id, 'product_uom_qty': 1000}),
                Command.create({'product_id': cls.puller.id, 'product_uom_qty': 200}),
            ],
        })
        cls.order.action_confirm()
        cls.order.action_floor_create_productions()
        productions = env['mrp.production'].search([('floor_sale_order_id', '=', cls.order.id)])
        cls.mo_button = productions.filtered(lambda p: p.product_id == cls.button)
        cls.mo_puller = productions.filtered(lambda p: p.product_id == cls.puller)
        cls.floor_user = env['res.users'].create({
            'name': 'Floor Supervisor', 'login': 'mfl_floor',
            'group_ids': [Command.set([env.ref('mrp.group_mrp_user').id, env.ref('stock.group_stock_user').id,
                                       env.ref('stock.group_stock_multi_locations').id])],
        })

    # ------------------------------------------------------------------ helpers
    def _qty(self, product, location):
        return product.with_context(location=location.id).qty_available

    def _start(self, production, section):
        """Draft MO: choose its section, confirm, validate the raw material issue."""
        production.location_src_id = section
        production.action_confirm()
        pick = production.picking_ids.filtered(lambda p: p.picking_type_id == self.warehouse.pbm_type_id)
        self.assertEqual(len(pick), 1)
        self.assertEqual(pick.location_dest_id, section, "Odoo's Pick Components brings the raw materials to the section")
        pick.action_assign()
        pick.move_ids.picked = True
        pick.button_validate()
        self.assertEqual(pick.state, 'done')
        return pick

    def _transfer(self, src, dest, codes, qty=None, user=None):
        picking = self.env['stock.picking']
        if user:
            picking = picking.with_user(user)
        form = Form(picking.with_context(restricted_picking_type_code='internal'))
        form.picking_type_id = self.internal
        form.location_id = src
        form.location_dest_id = dest
        for code in codes:
            form.floor_scan = code
        if qty is not None:
            with form.floor_line_ids.edit(0) as line:
                line.qty = qty
        transfer = form.save()
        transfer.button_validate()
        return transfer

    def _produce(self, production, qty):
        form = Form(production)
        form.qty_producing = qty
        form.save()
        production.move_raw_ids.picked = True
        res = production.button_mark_done()
        if isinstance(res, dict) and res.get('res_model') == 'mrp.production.backorder':
            Form.from_action(self.env, res).save().action_backorder()

    # ------------------------------------------------------------------ tests
    def test_sections_and_two_steps(self):
        self.assertEqual(self.warehouse.manufacture_steps, 'pbm')
        self.assertEqual(self.plating.location_id, self.warehouse.pbm_loc_id)
        self.assertEqual(self.plating.usage, 'internal')
        self.assertEqual(self.mo_button.state, 'draft', "left in draft: the section is chosen first")
        self.assertEqual(self.mo_button.floor_where, 'Not confirmed')
        self.assertEqual(self.order.floor_production_count, 2)
        self.assertIn(self.mo_button, self.order.mrp_production_ids)
        with self.assertRaises(UserError):
            self.env['stock.location'].action_floor_enable_two_steps()

    def test_issue_transfer_split_produce_deliver(self):
        mo = self.mo_button
        mo.location_src_id = self.plating
        mo.action_confirm()
        self.assertIn('Raw materials to issue', mo.floor_where)
        problem = mo._floor_cannot_leave(self.plating)
        self.assertIn('not issued', problem)
        # scanning it before the issue is refused
        form = Form(self.env['stock.picking'].with_context(restricted_picking_type_code='internal'))
        form.picking_type_id = self.internal
        form.location_id = self.plating
        form.floor_scan = mo.name
        self.assertFalse(form.floor_line_ids)

        pick = mo.picking_ids.filtered(lambda p: p.picking_type_id == self.warehouse.pbm_type_id)
        pick.action_assign()
        pick.move_ids.picked = True
        pick.button_validate()
        self.assertEqual(self._qty(self.blank, self.plating), 1000)
        self.assertEqual(mo.floor_where, 'Electroplating')
        self.assertEqual(self.plating.floor_production_count, 1)
        self._start(self.mo_puller, self.coating)

        # scan the order no in Electroplating: only its production order there is added
        transfer = self._transfer(self.plating, self.coating, [self.order.name], qty=600, user=self.floor_user)
        self.assertEqual(transfer.state, 'done')
        self.assertEqual(transfer.floor_order_names, self.order.name)
        self.assertEqual(transfer.floor_line_ids.production_id, mo, "the part that goes keeps the name")
        self.assertEqual(mo.product_qty, 600)
        rest = mo.production_group_id.production_ids - mo
        self.assertEqual(rest.product_qty, 400)
        self.assertEqual(mo.location_src_id, self.coating, "the Components Location follows the goods")
        self.assertEqual(rest.location_src_id, self.plating)
        self.assertEqual(self._qty(self.blank, self.plating), 400)
        self.assertEqual(self._qty(self.blank, self.coating), 600 + 200)
        self.assertEqual(mo.move_raw_ids.filtered(lambda m: m.product_id == self.blank).quantity, 600,
                         "reserved again in its new section")
        self.assertIn(transfer, mo.picking_ids)

        # several production orders on one transfer; electroplating again after coating
        transfer2 = self._transfer(self.coating, self.plating, [mo.name, self.mo_puller.name])
        self.assertEqual(len(transfer2.floor_line_ids), 2)
        self.assertEqual((mo | self.mo_puller).location_src_id, self.plating)
        # the same one twice, or one from another section: not added
        form = Form(self.env['stock.picking'].with_context(restricted_picking_type_code='internal'))
        form.picking_type_id = self.internal
        form.location_id = self.coating
        form.floor_scan = mo.name
        self.assertFalse(form.floor_line_ids)
        # more than there is: refused
        form = Form(self.env['stock.picking'].with_context(restricted_picking_type_code='internal'))
        form.picking_type_id = self.internal
        form.location_id = self.plating
        form.location_dest_id = self.packing
        form.floor_scan = mo.name
        with form.floor_line_ids.edit(0) as line:
            line.qty = 601
        with self.assertRaises(UserError):
            form.save().button_validate()

        # "Add all" of a section
        packing = self.env['stock.picking'].create({
            'picking_type_id': self.internal.id, 'location_id': self.plating.id, 'location_dest_id': self.packing.id})
        packing.action_floor_add_all()
        self.assertEqual(set(packing.floor_line_ids.production_id.ids), {mo.id, rest.id, self.mo_puller.id})
        packing.button_validate()
        self.assertEqual(packing.state, 'done')
        self.assertEqual(self._qty(self.blank, self.packing), 1200)

        # produce part of it in Packing: Odoo's backorder keeps the rest in the section
        self._produce(mo, 300)
        self.assertEqual(mo.state, 'done')
        self.assertEqual(self._qty(self.button, self.stock), 300)
        self.assertEqual(self._qty(self.blank, self.packing), 900)
        backorder = mo.production_group_id.production_ids.filtered(lambda p: p.state != 'done' and p != rest)
        self.assertEqual(backorder.product_qty, 300)
        self.assertEqual(backorder.location_src_id, self.packing)
        delivery = self.order.picking_ids.filtered(lambda p: p.picking_type_code == 'outgoing')
        self.assertEqual(delivery.move_ids.filtered(lambda m: m.product_id == self.button).quantity, 300,
                         "the order's delivery takes the finished goods")

        # scrap in a section shows on the tracking
        scrap = self.env['stock.scrap'].create({
            'product_id': self.button.id, 'scrap_qty': 5, 'production_id': rest.id,
            'location_id': self.packing.id, 'product_uom_id': self.button.uom_id.id,
        })
        self.env['stock.quant']._update_available_quantity(self.button, self.packing, 5)
        scrap.action_validate()

        # tracking by order no, buyer ref and production no
        Production = self.env['mrp.production']
        self.assertEqual(Production.floor_tracking_find(self.order.name), {'kind': 'order', 'id': self.order.id})
        self.assertEqual(Production.floor_tracking_find('po-7788'), {'kind': 'order', 'id': self.order.id})
        self.assertEqual(Production.floor_tracking_find(mo.name), {'kind': 'production', 'id': mo.id})
        data = Production.with_user(self.floor_user).floor_tracking_data('order', self.order.id)
        item = next(i for i in data['items'] if i['product_id'] == self.button.id)
        self.assertEqual((item['ordered'], item['finished'], item['wip'], item['waiting'], item['rejected']),
                         (1000, 300, 700, 0, 5))
        self.assertEqual(item['sections'], [{'name': 'Packing', 'qty': 700}])
        kinds = [h['kind'] for h in data['history']]
        self.assertIn('start', kinds)
        self.assertIn('finish', kinds)
        self.assertIn('reject', kinds)
        moves = [h for h in data['history'] if h['kind'] == 'move' and h['production'] == mo.name]
        self.assertEqual([(h['from'], h['to'], h['qty']) for h in reversed(moves)],
                         [('Electroplating', 'DTM Coating', 600), ('DTM Coating', 'Electroplating', 600),
                          ('Electroplating', 'Packing', 600)])
        self.assertTrue(data['deliveries'])
        pdata = Production.floor_tracking_data('production', rest.id)
        self.assertEqual(pdata['production']['where'], 'Packing')
        self.assertTrue(Production.with_user(self.floor_user).floor_tracking_search(''))
        self.assertEqual(item['status'], 'work')
        self.assertEqual([(s['key'], s['qty']) for s in item['stages']],
                         [('delivered', 0), ('ready', 300), ('work', 700), ('todo', 0)])
        overview = Production.with_user(self.floor_user).floor_tracking_overview()
        row = next(r for r in overview if r['id'] == self.order.id)
        self.assertEqual((row['status'], row['items'], row['sections']), ('work', 2, ['Packing']))

        # the rest is produced, then delivered to the buyer
        self._produce(backorder, 300)
        self._produce(rest, 400)
        self.assertEqual(self._qty(self.button, self.stock), 1000)
        self.assertEqual(self._qty(self.blank, self.packing), 200, "the puller's components are left")
        self.assertEqual(self._qty(self.chemical, self.packing), 0)
        move = delivery.move_ids.filtered(lambda m: m.product_id == self.button)
        self.assertEqual(move.quantity, 1000)
        move.picked = True
        delivery.move_ids.filtered(lambda m: m.product_id == self.puller).quantity = 0
        res = delivery.button_validate()
        if isinstance(res, dict) and res.get('res_model') == 'stock.backorder.confirmation':
            Form.from_action(self.env, res).save().process()
        self.assertEqual(self.order.order_line.filtered(lambda l: l.product_id == self.button).qty_delivered, 1000)
        data = Production.floor_tracking_data('order', self.order.id)
        item = next(i for i in data['items'] if i['product_id'] == self.button.id)
        self.assertEqual(item['status'], 'delivered')
        self.assertEqual(data['summary']['status'], 'partial', "the puller isn't delivered yet")

        # reports
        Report = self.env['ir.actions.report']
        for report, ids in (('report_order_tracking', self.order.ids), ('report_production_tracking', mo.ids),
                            ('report_floor_transfer', packing.ids)):
            self.assertTrue(Report._render_qweb_html('mrp_modern.%s' % report, ids)[0])

    def test_open_from_production_and_link_order(self):
        self._start(self.mo_puller, self.coating)
        action = self.mo_puller.action_floor_transfer()
        form = Form(self.env['stock.picking'].with_context(**action['context']))
        self.assertEqual(form.location_id, self.coating)
        self.assertEqual(len(form.floor_line_ids), 1)
        form.location_dest_id = self.packing
        transfer = form.save()
        transfer.button_validate()
        self.assertEqual(self.mo_puller.location_src_id, self.packing)
        html = self.env['ir.actions.report']._render_qweb_html('mrp_modern.report_floor_transfer', transfer.ids)[0]
        self.assertIn(self.mo_puller.name.encode(), html)

        # a new Section Transfer from the menu: Internal Transfer type; the scan says where from,
        # the user chooses where to; the stock is not a section
        form = Form(self.env['stock.picking'].with_context(restricted_picking_type_code='internal', floor_transfer=True))
        self.assertEqual(form.picking_type_id, self.internal)
        form.floor_scan = self.order.client_order_ref
        self.assertEqual(form.location_id, self.packing)
        self.assertFalse(form.location_dest_id)
        form.location_dest_id = self.stock
        with self.assertRaises(UserError):
            form.save().button_validate()

        # a production order made by hand, linked to the order afterwards
        mo = self.env['mrp.production'].create({'product_id': self.puller.id, 'product_qty': 10,
                                                'location_src_id': self.plating.id})
        mo.floor_sale_order_id = self.order
        self.assertIn(mo, self.order.mrp_production_ids)
        self.assertEqual(self.order.floor_production_count, 3)
