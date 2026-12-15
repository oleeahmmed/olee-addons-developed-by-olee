"""Daily Production Report (DPR): one day of the factory on one page. Line-wise sewing (manpower,
SMV, target, output, efficiency, DHU) and order × style flow (cut → sewing input → sewing output →
finishing → packed → shipped), each as "today" and "till today", with the balances."""
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models

FLOW = ('order', 'cut', 'input', 'output', 'finish', 'packed', 'shipped')


class GpDpr(models.TransientModel):
    _name = 'gp.dpr'
    _description = 'Daily Production Report'

    date = fields.Date(required=True, default=fields.Date.context_today)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    report_html = fields.Html('Report', compute='_compute_report_html', sanitize=False)

    @api.depends('date', 'company_id')
    def _compute_report_html(self):
        for dpr in self:
            dpr.report_html = self.env['ir.qweb']._render('production_modern.dpr_body', {'data': dpr._gp_dpr_data()}) \
                if dpr.date else ''

    # ------------------------------------------------------------------ data
    def _gp_day_bounds(self):
        """The report day as UTC datetimes in the user's time zone."""
        tz = pytz.timezone(self.env.user.tz or 'UTC')
        start = tz.localize(datetime.combine(self.date, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        return start, start + timedelta(days=1)

    def _gp_dpr_lines(self):
        boards = self.env['gp.sewing.board'].search(
            [('date', '=', self.date), ('company_id', '=', self.company_id.id)], order='line_id, id')
        rows = []
        for board in boards:
            rows.append({
                'line': board.line_id.name, 'style': board.techpack_id.style_no or '',
                'buyer': board.buyer_id.name or '', 'order': board.sale_order_id.name or '',
                'manpower': board.operators + board.helpers, 'smv': board.smv, 'hours': board.worked_hours,
                'target': board.target_qty, 'output': board.output_qty, 'variance': board.variance_qty,
                'efficiency': board.efficiency, 'dhu': board.dhu,
            })
        total = {key: sum(r[key] for r in rows) for key in ('manpower', 'target', 'output', 'variance')}
        produced = sum(boards.mapped('produced_min'))
        available = sum(boards.mapped('available_min'))
        total['efficiency'] = produced * 100 / available if available else 0.0
        checked = sum(boards.mapped('checked_qty'))
        total['dhu'] = sum(boards.mapped('defect_qty')) * 100 / checked if checked else 0.0
        return rows, total

    def _gp_dpr_flow(self):
        """{(order, techpack): {kind: [today, till today]}} for every order and style that moved
        today or is still open (cut but not all shipped)."""
        start, stop = self._gp_day_bounds()
        company = self.company_id.id
        flow = {}

        def add(order, techpack, kind, qty, today):
            if not techpack:
                return
            cell = flow.setdefault((order, techpack), {k: [0, 0] for k in FLOW})[kind]
            cell[1] += qty
            if today:
                cell[0] += qty

        for cut in self.env['gp.cutting'].search([('company_id', '=', company), ('date', '<=', self.date),
                                                  ('state', 'not in', ('draft', 'laying', 'cancel'))]):
            add(cut.sale_order_id, cut.techpack_id, 'cut', cut.ok_qty, cut.date == self.date)
        for scan in self.env['gp.sewing.output'].search([('company_id', '=', company), ('date', '<=', self.date),
                                                         ('kind', '=', 'input')]):
            add(scan.sale_order_id, scan.techpack_id, 'input', scan.qty, scan.date == self.date)
        for board in self.env['gp.sewing.board'].search([('company_id', '=', company), ('date', '<=', self.date)]):
            add(board.sale_order_id, board.techpack_id, 'output', board.output_qty, board.date == self.date)
        for entry in self.env['gp.finishing.entry'].search([('company_id', '=', company), ('date', '<=', self.date),
                                                            ('process', '=', 'poly')]):
            add(entry.sale_order_id, entry.techpack_id, 'finish', entry.qty, entry.date == self.date)
        for carton in self.env['gp.carton'].search([('company_id', '=', company), ('state', '=', 'packed'),
                                                    ('packed_date', '<', stop)]):
            add(carton.sale_order_id, carton.techpack_id, 'packed', carton.qty, carton.packed_date >= start)
        moves = self.env['stock.move'].search([
            ('company_id', '=', company), ('state', '=', 'done'), ('date', '<', stop),
            ('location_dest_id.usage', '=', 'customer'), ('sale_line_id.tp_techpack_id', '!=', False)])
        for move in moves:
            add(move.sale_line_id.order_id, move.sale_line_id.tp_techpack_id, 'shipped', int(move.product_qty),
                move.date >= start)
        orders = self.env['sale.order'].browse({order.id for order, _tp in flow if order})
        for line in orders.order_line.filtered(lambda l: l.tp_techpack_id and not l.display_type):
            key = (line.order_id, line.tp_techpack_id)
            if key in flow:
                flow[key]['order'][1] += int(line.product_uom_qty)
        rows = []
        for (order, techpack), cells in flow.items():
            moved_today = any(cells[k][0] for k in FLOW)
            open_order = cells['cut'][1] and cells['shipped'][1] < (cells['order'][1] or cells['cut'][1])
            if not (moved_today or open_order):
                continue
            rows.append({
                'buyer': (order.partner_id or techpack.partner_id).name or '', 'order': order.name or '',
                'po': order.client_order_ref or '', 'style': techpack.style_no or '',
                'ship_date': order.tp_ex_factory_date if order else False,
                'cells': cells,
                'cut_balance': cells['order'][1] - cells['cut'][1],
                'line_wip': cells['input'][1] - cells['output'][1],
                'ship_balance': cells['order'][1] - cells['shipped'][1],
            })
        rows.sort(key=lambda r: (r['buyer'], r['order'], r['style']))
        total = {k: [sum(r['cells'][k][0] for r in rows), sum(r['cells'][k][1] for r in rows)] for k in FLOW}
        return rows, total

    def _gp_dpr_data(self):
        self.ensure_one()
        line_rows, line_total = self._gp_dpr_lines()
        flow_rows, flow_total = self._gp_dpr_flow()
        return {
            'date': self.date, 'company': self.company_id,
            'line_rows': line_rows, 'line_total': line_total,
            'flow_rows': flow_rows, 'flow_total': flow_total,
            'flow_keys': [('cut', self.env._('Cutting')), ('input', self.env._('Sewing Input')),
                          ('output', self.env._('Sewing Output')), ('finish', self.env._('Finishing')),
                          ('packed', self.env._('Packed')), ('shipped', self.env._('Shipped'))],
        }

    # ------------------------------------------------------------------ actions
    def action_previous_day(self):
        self.date -= timedelta(days=1)
        return self._gp_reopen()

    def action_next_day(self):
        self.date += timedelta(days=1)
        return self._gp_reopen()

    def _gp_reopen(self):
        return {'type': 'ir.actions.act_window', 'res_model': 'gp.dpr', 'res_id': self.id,
                'views': [[False, 'form']], 'target': 'current', 'name': self.env._('Daily Production Report')}

    def action_print(self):
        return self.env.ref('production_modern.action_report_dpr').report_action(self)
