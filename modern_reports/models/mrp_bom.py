from odoo import models


class MrpBom(models.Model):
    _name = 'mrp.bom'
    _inherit = ['mrp.bom', 'modern.reports.document']

    def _mr_report_xmlid(self):
        return 'modern_reports.action_report_bom_sheet'

    def _mr_component_rows(self):
        rows = []
        bom_qty = self.product_qty or 1.0
        for line in self.bom_line_ids:
            product = line.product_id
            rows.append({
                'type': 'product',
                'code': product.default_code or '',
                'title': product.with_context(display_default_code=False).display_name,
                'extra': '',
                'indent': 0,
                'qty': self._mr_qty(line.product_qty),
                'qty2': self._mr_number(line.product_qty / bom_qty, 'Product Unit'),
                'qty_value': line.product_qty,
                'uom': line.product_uom_id.name or '',
                'price': '', 'discount': 0.0, 'discount_str': '', 'taxes': '', 'amount': '',
            })
        return rows

    def _mr_operation_table(self):
        if not self.operation_ids:
            return None
        _ = self.env._
        return {
            'title': _('Operations'),
            'headers': [_('Operation'), _('Work Center'), _('Duration (min)')],
            'rows': [
                [operation.name, operation.workcenter_id.name or '',
                 self._mr_number(operation.time_cycle_manual, 'Product Unit')]
                for operation in self.operation_ids
            ],
        }

    def _mr_values(self, **options):
        self.ensure_one()
        _ = self.env._
        product = self.product_id or self.product_tmpl_id.product_variant_id
        template = self.product_tmpl_id
        values = self._mr_base_values()
        values['title'] = _('Bill of Materials')
        values['info_rows'] = self._mr_rows(
            (_('BoM Reference'), self.code or self.display_name),
            (_('Type'), dict(self._fields['type']._description_selection(self.env)).get(self.type, '')),
            (_('Last Updated'), self._mr_date(self.write_date.date()) if self.write_date else ''),
        )
        quantity = ' '.join(filter(None, [self._mr_qty(self.product_qty), self.product_uom_id.name]))
        code = product.default_code or template.default_code
        values['party'] = {
            'label': _('Finished Product'),
            'name': template.name,
            'contact': ' · '.join(part for part in (
                _('Item code: %s', code) if code else '', _('This bill is for %s', quantity)) if part),
            'vat_label': '', 'vat': '', 'ship_to': '',
        }
        values['show_prices'] = False
        values['qty_label'] = _('Quantity')
        values['qty2_label'] = _('Per 1 %s', self.product_uom_id.name or _('unit'))
        values['lines'] = self._mr_component_rows()
        table = self._mr_operation_table()
        values['extra_tables'] = [table] if table else []
        values['fill'] = False
        values['no_qty_total'] = True
        values['signatures'] = (_('Prepared By'), _('Checked By'), _('Approved By'))
        values['signature_index'] = -1
        values['footer_note'] = _('Quantities are for the batch size shown above.')
        return self._mr_finish(values)
