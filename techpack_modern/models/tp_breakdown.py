"""Colour × size order breakdown of a tech pack.

Stored as Json on the tech pack, edited by the widget `tp_breakdown`:
    {'ratio': {size id: parts}, 'rows': {colourway id: {size id: pieces}}}
Saving it sets each colourway's quantity and the order quantity (the grand total), so fabric
consumption, the line plan and the order value all work from the same numbers.
"""
from odoo import api, fields, models


class TpTechpack(models.Model):
    _inherit = 'tp.techpack'

    breakdown = fields.Json('Colour / Size Breakdown', default=lambda self: {'ratio': {}, 'rows': {}}, copy=True)
    breakdown_total = fields.Integer('Breakdown Total', compute='_compute_breakdown_total')

    @api.depends('breakdown')
    def _compute_breakdown_total(self):
        for tp in self:
            rows = (tp.breakdown or {}).get('rows') or {}
            tp.breakdown_total = sum(sum(cells.values()) for cells in rows.values())

    # ------------------------------------------------------------------ cleaning and sync

    @api.model
    def _clean_breakdown(self, data):
        """Whole positive numbers only, keys as strings of ids."""
        def numbers(cells):
            clean = {}
            for key, value in (cells or {}).items():
                try:
                    number = int(round(float(str(value).replace(',', '.'))))
                except (TypeError, ValueError):
                    continue
                if number > 0 and str(key).isdigit():
                    clean[str(key)] = number
            return clean

        data = data or {}
        rows = {str(key): numbers(cells) for key, cells in (data.get('rows') or {}).items() if str(key).isdigit()}
        return {'ratio': numbers(data.get('ratio')), 'rows': {key: cells for key, cells in rows.items() if cells}}

    def _sync_breakdown(self):
        """Colourway quantities and the order quantity from the breakdown (when it has one)."""
        for tp in self:
            rows = (tp.breakdown or {}).get('rows') or {}
            if not rows:
                continue
            for colorway in tp.colorway_ids:
                qty = sum((rows.get(str(colorway.id)) or {}).values())
                if colorway.qty != qty:
                    colorway.qty = qty
            total = sum(sum(cells.values()) for cells in rows.values())
            if total and tp.order_qty != total:
                tp.order_qty = total

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'breakdown' in vals:
                vals['breakdown'] = self._clean_breakdown(vals['breakdown'])
        records = super().create(vals_list)
        records._sync_breakdown()
        return records

    def write(self, vals):
        if 'breakdown' in vals:
            vals['breakdown'] = self._clean_breakdown(vals['breakdown'])
        result = super().write(vals)
        if 'breakdown' in vals or 'colorway_ids' in vals:
            self._sync_breakdown()
        return result

    def copy(self, default=None):
        """A copy (new revision) gets new colourway ids: move their breakdown rows with them."""
        new = super().copy(default)
        rows = (self.breakdown or {}).get('rows') or {}
        if rows and len(self.colorway_ids) == len(new.colorway_ids):
            mapping = {str(old.id): str(fresh.id) for old, fresh in zip(self.colorway_ids, new.colorway_ids)}
            new.breakdown = dict(self.breakdown, rows={mapping[key]: cells for key, cells in rows.items() if key in mapping})
        return new

    # ------------------------------------------------------------------ reading

    def size_quantities(self):
        """{size: pieces} of the whole order, in size order (empty without a breakdown)."""
        self.ensure_one()
        rows = (self.breakdown or {}).get('rows') or {}
        totals = {}
        for size in self._ordered_sizes():
            qty = sum((cells.get(str(size.id)) or 0) for cells in rows.values())
            if qty:
                totals[size] = qty
        return totals

    def breakdown_table(self):
        """The breakdown as a table for reports:
        {'sizes': [name], 'rows': [{'name', 'cells': [qty], 'total'}], 'totals': [qty], 'total'}"""
        self.ensure_one()
        sizes = self._ordered_sizes()
        rows_data = (self.breakdown or {}).get('rows') or {}
        rows = []
        for colorway in self.colorway_ids:
            cells_data = rows_data.get(str(colorway.id)) or {}
            cells = [cells_data.get(str(size.id), 0) for size in sizes]
            if any(cells):
                rows.append({'name': colorway.name, 'cells': cells, 'total': sum(cells)})
        totals = [sum(row['cells'][index] for row in rows) for index in range(len(sizes))]
        return {'sizes': sizes.mapped('name'), 'rows': rows, 'totals': totals, 'total': sum(totals)}

    def _spec_average(self, names):
        """Average value of the first spec row whose name contains one of `names`, weighted by
        the pieces per size of the breakdown (the base size alone without one)."""
        self.ensure_one()
        row = next((r for r in (self.spec_sheet or {}).get('rows') or []
                    if any(name in (r.get('name') or '').lower() for name in names)), None)
        if not row:
            return 0.0
        values = row.get('values') or {}
        weights = {str(size.id): qty for size, qty in self.size_quantities().items()}
        weighted = [(float(values[key]), qty) for key, qty in weights.items() if values.get(key) not in (None, '')]
        if weighted:
            return sum(value * qty for value, qty in weighted) / sum(qty for _value, qty in weighted)
        base = values.get(str(self.base_size_id.id))
        return float(base) if base not in (None, '') else 0.0
