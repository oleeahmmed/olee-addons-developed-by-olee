from odoo import models


class MrpProduction(models.Model):
    _name = 'mrp.production'
    _inherit = ['mrp.production', 'modern.reports.document']

    def _mr_report_xmlid(self):
        return 'mrp.action_report_production_order'

    def _mr_sale_order(self):
        production = self.sudo()
        if 'sale_line_id' not in production._fields:
            return self.env['sale.order']
        orders = production.sale_line_id.order_id | production.reference_ids.sale_ids
        return orders[:1]

    def _mr_component_rows(self):
        rows = []
        for move in self.move_raw_ids.filtered(lambda m: m.state != 'cancel'):
            product = move.product_id
            rows.append({
                'type': 'product',
                'code': product.default_code or '',
                'title': product.with_context(display_default_code=False).display_name,
                'extra': (move.description_picking or '').replace('\n', ' ') if (
                    move.description_picking
                    and move.description_picking.strip() not in (product.name.strip(), product.display_name.strip())
                ) else '',
                'indent': 0,
                'qty': self._mr_qty(move.product_uom_qty),
                'qty2': self._mr_qty(move.quantity),
                'qty_value': move.product_uom_qty,
                'uom': move.product_uom.name or '',
                'price': '', 'discount': 0.0, 'discount_str': '', 'taxes': '', 'amount': '',
            })
        return rows

    def _mr_operation_table(self):
        if not self.workorder_ids:
            return None
        _ = self.env._
        return {
            'title': _('Operations'),
            'headers': [_('Operation'), _('Work Center'), _('Planned Duration (min)'), _('Done By'), _('Date')],
            'rows': [
                [order.name, order.workcenter_id.name or '', self._mr_number(order.duration_expected, 'Product Unit'), '', '']
                for order in self.workorder_ids
            ],
        }

    def _mr_values(self, **options):
        self.ensure_one()
        _ = self.env._
        product = self.product_id
        sale = self._mr_sale_order()
        values = self._mr_base_values()
        values['title'] = _('Production Order')
        values['barcode'] = self._mr_barcode(self.name)
        values['info_rows'] = self._mr_rows(
            (_('Production No.'), self.name),
            (_('Order Date'), self._mr_date(self.create_date.date()) if self.create_date else ''),
            (_('Planned Start'), self._mr_date(self.date_start.date()) if self.date_start else ''),
            (_('Deadline'), self._mr_date(self.date_deadline.date()) if self.date_deadline else ''),
            (_('Source'), self.origin),
        )
        quantity = ' '.join(filter(None, [self._mr_qty(self.product_qty), self.product_uom_id.name]))
        values['party'] = {
            'label': _('Finished Product'),
            'name': product.with_context(display_default_code=False).display_name,
            'contact': ' · '.join(part for part in (
                _('Item code: %s', product.default_code) if product.default_code else '',
                _('Quantity: %s', quantity),
            ) if part),
            'vat_label': '', 'vat': '', 'ship_to': '',
        }
        values['side_rows'] = self._mr_rows(
            (_('Buyer'), sale.partner_id.name if sale else ''),
            (_('Buyer PO / Ref.'), sale.client_order_ref if sale else ''),
            (_('Delivery Date'), self._mr_date(sale.commitment_date) if sale and sale.commitment_date else ''),
            (_('Bill of Materials'), self.bom_id.display_name if self.bom_id else ''),
            (_('Responsible'), self.user_id.name),
            (_('Components From'), self.location_src_id.display_name),
        )
        values['fill_ins'] = [_('Section / Line'), _('Shift'), _('Batch / Lot')]
        values['show_prices'] = False
        values['qty_label'] = _('Required')
        values['qty2_label'] = _('Reserved')
        values['blank_cols'] = [_('Issued'), _('Returned'), _('Wastage')]
        values['lines'] = self._mr_component_rows()
        table = self._mr_operation_table()
        values['extra_tables'] = [table] if table else []
        values['fill'] = False
        values['no_qty_total'] = True
        values['signatures'] = (_('Prepared By'), _('Production Manager'), _('Store Issued By'), _('Floor Received By'))
        values['signature_index'] = -1
        values['footer_note'] = _('Issue material against this order only. Return unused material to the store.')
        return self._mr_finish(values)
