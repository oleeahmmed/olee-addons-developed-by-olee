from odoo import api, fields, models
from odoo.exceptions import UserError

from .qm_endline import HOURS

HOUR_LABELS = dict(HOURS)
TALLY_FIELDS = {
    'ok': ('checked_qty',),
    'defect': ('checked_qty', 'defective_qty'),
    'rework_ok': ('rework_ok_qty',),
    'reject': ('reject_qty',),
}


class QmQuick(models.AbstractModel):
    """Quick Entry of the QA floor (quality_modern.QuickEntry): tap, not type.

    Every tap is written at once to the usual records (end-line sheet of the day, traffic
    light round, needle register, metal check), so their forms, reports and alerts stay the
    single source; this only makes the entry short.
    """
    _name = 'qm.quick'
    _description = 'Quality Quick Entry'

    # ------------------------------------------------------------------ common
    @api.model
    def load(self):
        lines = self.env['qm.line'].search([])
        defects = self.env['qm.defect'].search([])
        # most used defects first (end-line and inspections), then the library order
        used = {}
        for model in ('qm.endline.defect', 'qm.inspection.defect'):
            for defect, qty in self.env[model]._read_group([], ['defect_id'], ['qty:sum']):
                used[defect.id] = used.get(defect.id, 0) + (qty or 0)
        defects = defects.sorted(lambda d: (-used.get(d.id, 0), d.sequence, d.id))
        return {
            'lines': [{'id': line.id, 'name': line.name, 'floor': line.floor or '', 'type': line.line_type}
                      for line in lines],
            'defects': [{'id': d.id, 'name': d.name, 'code': d.code or '', 'area': d.area} for d in defects],
        }

    # ------------------------------------------------------------------ end-line tally
    @api.model
    def endline_state(self, line_id):
        """Today's open sheet of the line (made when missing) with its hours and totals."""
        line = self.env['qm.line'].browse(line_id).exists()
        if not line:
            raise UserError(self.env._('Choose a line.'))
        Sheet = self.env['qm.endline.sheet']
        today = fields.Date.context_today(self)
        sheet = Sheet.search([('line_id', '=', line.id), ('date', '=', today), ('state', '=', 'draft')],
                             order='id desc', limit=1)
        if not sheet:
            sheet = Sheet.create({'line_id': line.id, 'date': today})
        return self._endline_data(sheet)

    def _endline_data(self, sheet):
        def row(hour):
            return {
                'id': hour.id, 'key': hour.hour, 'label': HOUR_LABELS.get(hour.hour, hour.hour),
                'checked': hour.checked_qty, 'defective': hour.defective_qty, 'defects': hour.defect_count,
                'rework_ok': hour.rework_ok_qty, 'reject': hour.reject_qty, 'dhu': round(hour.dhu, 2),
                'fpy': round(hour.fpy, 1), 'over': hour.over_target,
            }
        top = {}
        for line in sheet.defect_ids:
            top[line.defect_id.id] = top.get(line.defect_id.id, 0) + line.qty
        return {
            'id': sheet.id, 'name': sheet.name, 'target': sheet.target_dhu,
            'hours': [row(h) for h in sheet.hour_ids],
            'checked': sheet.checked_qty, 'ok': sheet.ok_qty, 'defective': sheet.defective_qty,
            'defects': sheet.defect_count, 'rework_ok': sheet.rework_ok_qty, 'reject': sheet.reject_qty,
            'pending': sheet.pending_rework_qty, 'dhu': round(sheet.dhu, 2), 'fpy': round(sheet.fpy, 1),
            'result': sheet.result,
            'top': sorted(({'id': k, 'qty': v} for k, v in top.items()), key=lambda d: -d['qty'])[:5],
        }

    @api.model
    def endline_add_hour(self, sheet_id):
        sheet = self.env['qm.endline.sheet'].browse(sheet_id)
        sheet.action_add_hour()
        return self._endline_data(sheet)

    @api.model
    def endline_tally(self, sheet_id, hour_id, kind, defect_ids=None, sign=1):
        """One tap: an OK piece, a defective piece (with its defect types), a reworked piece
        that passed, or a reject. sign=-1 takes the tap back (undo)."""
        if kind not in TALLY_FIELDS:
            raise UserError(self.env._('Unknown entry.'))
        sign = -1 if sign and sign < 0 else 1
        sheet = self.env['qm.endline.sheet'].browse(sheet_id).exists()
        hour = sheet.hour_ids.filtered(lambda h: h.id == hour_id)
        if not hour:
            raise UserError(self.env._('This hour is not on the sheet any more. Reload the page.'))
        if sheet.state != 'draft':
            raise UserError(self.env._('%s is closed.', sheet.name))
        vals = {}
        for fname in TALLY_FIELDS[kind]:
            vals[fname] = max(hour[fname] + sign, 0)
        if kind == 'ok' and sign < 0:
            # never fewer pieces checked than defective ones
            vals['checked_qty'] = max(vals['checked_qty'], hour.defective_qty)
        if kind == 'defect':
            defects = self.env['qm.defect'].browse(defect_ids or []).exists()
            vals['defect_count'] = max(hour.defect_count + sign * max(len(defects), 1), 0)
            if sign < 0:
                # take back: defective before checked, so the constraint holds
                hour.write({'defective_qty': vals.pop('defective_qty')})
            for defect in defects:
                self._endline_defect(sheet, hour.hour, defect, sign)
        hour.write(vals)
        return self._endline_data(sheet)

    def _endline_defect(self, sheet, hour_key, defect, sign):
        line = sheet.defect_ids.filtered(lambda d: d.hour == hour_key and d.defect_id == defect
                                         and not d.employee_id)[:1]
        if line:
            qty = line.qty + sign
            if qty > 0:
                line.qty = qty
            else:
                line.unlink()
        elif sign > 0:
            self.env['qm.endline.defect'].create({
                'sheet_id': sheet.id, 'hour': hour_key, 'defect_id': defect.id, 'qty': 1,
            })

    # ------------------------------------------------------------------ traffic light
    @api.model
    def tls_state(self, line_id):
        """Operators of the line's last round (to check again) and today's rounds so far."""
        Round = self.env['qm.tls.round']
        today = fields.Date.context_today(self)
        last = Round.search([('line_id', '=', line_id)], order='date desc, round_no desc, id desc', limit=1)
        rounds_today = Round.search([('line_id', '=', line_id), ('date', '=', today)], order='round_no')
        return {
            'next_round': (rounds_today[-1:].round_no or 0) + 1,
            'sample_size': last.sample_size or 7,
            'yellow_at': last.yellow_at or 1,
            'red_at': last.red_at or 2,
            'rows': [{
                'employee_id': c.employee_id.id, 'employee': c.employee_id.name,
                'operation': c.operation or '', 'machine': c.machine or '',
                'last_color': c.color, 'defects': 0,
            } for c in last.check_ids],
            'today': [{
                'id': r.id, 'name': r.name, 'round_no': r.round_no, 'green': r.green_count,
                'yellow': r.yellow_count, 'red': r.red_count, 'repeat': r.repeat_red_count, 'state': r.state,
            } for r in rounds_today],
        }

    @api.model
    def tls_save(self, line_id, rows, sample_size=7):
        rows = [r for r in rows or [] if r.get('employee_id')]
        if not rows:
            raise UserError(self.env._('Add at least one operator.'))
        rnd = self.env['qm.tls.round'].create({
            'line_id': line_id,
            'sample_size': sample_size or 7,
            'check_ids': [(0, 0, {
                'sequence': index,
                'employee_id': r['employee_id'],
                'operation': r.get('operation') or False,
                'machine': r.get('machine') or False,
                'checked_qty': sample_size or 7,
                'defect_qty': max(int(r.get('defects') or 0), 0),
            }) for index, r in enumerate(rows, 1)],
        })
        rnd.action_done()
        return {
            'id': rnd.id, 'name': rnd.name, 'round_no': rnd.round_no, 'green': rnd.green_count,
            'yellow': rnd.yellow_count, 'red': rnd.red_count, 'repeat': rnd.repeat_red_count,
            'alert': rnd.alert_ids[:1].name or False,
        }

    # ------------------------------------------------------------------ needle and metal
    @api.model
    def needle_save(self, vals):
        log = self.env['qm.needle.log'].create({
            'line_id': vals.get('line_id') or False,
            'employee_id': vals.get('employee_id'),
            'machine': vals.get('machine'),
            'needle_type': vals.get('needle_type') or False,
            'bundle_no': vals.get('bundle_no') or False,
            'parts_found': 'missing' if vals.get('missing') else 'all',
        })
        if log.parts_found == 'all':
            log.action_close()
        return {'id': log.id, 'name': log.name, 'state': log.state, 'alert': log.alert_ids[:1].name or False}

    @api.model
    def metal_save(self, vals):
        check = self.env['qm.metal.check'].create({
            'line_id': vals.get('line_id') or False,
            'detector': vals.get('detector'),
            'style_ref': vals.get('style_ref') or False,
            'test_fe': bool(vals.get('test_fe')),
            'test_non_fe': bool(vals.get('test_non_fe')),
            'test_sus': bool(vals.get('test_sus')),
            'checked_qty': max(int(vals.get('checked_qty') or 0), 0),
            'detected_qty': max(int(vals.get('detected_qty') or 0), 0),
        })
        if check.calibration_ok and not check.detected_qty:
            check.action_done()
        return {'id': check.id, 'name': check.name, 'result': check.result, 'state': check.state,
                'calibration_ok': check.calibration_ok}
