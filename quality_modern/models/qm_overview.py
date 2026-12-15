from datetime import timedelta

from odoo import api, fields, models

from .constants import DHU_STAGES, FLOW_STEPS, STAGES


class QmOverview(models.AbstractModel):
    """Numbers of the Quality overview (quality_modern.overview), read in one call."""
    _name = 'qm.overview'
    _description = 'Quality Overview'

    @api.model
    def get_data(self, days=30):
        Inspection = self.env['qm.inspection']
        Plan = self.env['qm.plan']
        now = fields.Datetime.now()
        since = now - timedelta(days=days)
        today_start = fields.Datetime.to_datetime(fields.Date.context_today(self))
        done_recent = [('state', '=', 'done'), ('date', '>=', since)]

        # one row per stage: open now, and what closed in the period
        open_by_stage = dict(Inspection._read_group(
            [('state', 'in', ('draft', 'progress'))], ['stage'], ['__count']))
        closed = Inspection._read_group(
            done_recent, ['stage', 'result'], ['__count', 'total_checked:sum', 'total_defects:sum'])
        per_stage = {stage: {'pass': 0, 'fail': 0, 'checked': 0, 'defects': 0} for stage, _label in STAGES}
        for stage, result, count, checked, defects in closed:
            row = per_stage[stage]
            if result in ('pass', 'fail'):
                row[result] += count
            row['checked'] += checked or 0
            row['defects'] += defects or 0
        stages = []
        for number, (key, label, short, icon) in enumerate(FLOW_STEPS, start=1):
            if key == 'plan':
                stages.append({
                    'key': key, 'step': number, 'label': label, 'short': short, 'icon': icon,
                    'open': Plan.search_count([('state', '=', 'draft')]),
                    'pass': Plan.search_count([('state', 'in', ('approved', 'running'))]),
                    'fail': 0, 'rate': None, 'dhu': None,
                })
                continue
            row = per_stage[key]
            judged = row['pass'] + row['fail']
            stages.append({
                'key': key, 'step': number, 'label': label, 'short': short, 'icon': icon,
                'open': open_by_stage.get(key, 0),
                'pass': row['pass'],
                'fail': row['fail'],
                'rate': round(row['pass'] * 100 / judged) if judged else None,
                'dhu': ('%.2f' % (row['defects'] * 100.0 / row['checked']))
                       if key in DHU_STAGES and row['checked'] else None,
            })

        passed = sum(row['pass'] for row in per_stage.values())
        failed = sum(row['fail'] for row in per_stage.values())
        sewing = [row for stage, row in per_stage.items() if stage in DHU_STAGES]
        sewing_checked = sum(row['checked'] for row in sewing)
        alerts_open = self.env['qm.alert'].search_count([('done', '=', False)])
        kpis = {
            'plans_active': Plan.search_count([('state', 'in', ('approved', 'running'))]),
            'plans_draft': Plan.search_count([('state', '=', 'draft')]),
            'plans_risk': Plan.search_count([('state', 'in', ('approved', 'running')), ('has_failure', '=', True)]),
            'today': Inspection.search_count([('date', '>=', today_start), ('state', '!=', 'cancel')]),
            'open': sum(open_by_stage.values()),
            'pass_rate': round(passed * 100 / (passed + failed)) if passed + failed else None,
            'closed': passed + failed,
            'failed': failed,
            'dhu': '%.2f' % (sum(row['defects'] for row in sewing) * 100.0 / sewing_checked) if sewing_checked else None,
            'checked': sewing_checked,
            'alerts_open': alerts_open,
            'alerts_critical': self.env['qm.alert'].search_count([('done', '=', False), ('severity', '=', 'critical')]),
            'ship_soon': Plan.search_count([
                ('state', 'in', ('approved', 'running')),
                ('ship_date', '<=', fields.Date.context_today(self) + timedelta(days=14)),
            ]),
        }

        # plans in production, nearest ship date first
        plans = Plan.search([('state', 'in', ('approved', 'running', 'draft'))], limit=8,
                            order='ship_date asc nulls last, id desc')
        plan_rows = [{
            'id': plan.id,
            'name': plan.name,
            'style': plan.style_ref or plan.product_id.display_name or '',
            'buyer': plan.partner_id.display_name or '',
            'ship_date': fields.Date.to_string(plan.ship_date) if plan.ship_date else False,
            'state': plan.state,
            'progress': plan.progress,
            'cleared': plan.shipment_status == 'cleared',
            'risk': plan.has_failure,
            'steps': [{'key': step['key'], 'short': step['short'], 'status': step['status']}
                      for step in plan._flow_steps()],
        } for plan in plans]

        defects = self.env['qm.inspection.defect']._read_group(
            [('date', '>=', since), ('state', '!=', 'cancel')], ['defect_id'], ['qty:sum'], order='qty:sum desc',
            limit=8)
        lines = Inspection._read_group(
            done_recent + [('line_id', '!=', False), ('stage', 'in', DHU_STAGES)], ['line_id'],
            ['total_defects:sum', 'total_checked:sum'])
        line_rows = sorted(({
            'id': line.id, 'name': line.display_name,
            'dhu': defects_sum * 100.0 / checked_sum if checked_sum else 0.0,
            'target': line.target_dhu,
        } for line, defects_sum, checked_sum in lines), key=lambda row: -row['dhu'])[:8]
        alerts = self.env['qm.alert'].search([('done', '=', False)], limit=6)
        failures = Inspection.search([('state', '=', 'done'), ('result', '=', 'fail')], limit=6)
        step_icons = {key: icon for key, _label, _short, icon in FLOW_STEPS}
        return {
            'kpis': kpis,
            'stages': stages,
            'plans': plan_rows,
            'defects': [{'id': defect.id, 'name': defect.display_name, 'qty': qty or 0}
                        for defect, qty in defects if defect],
            'lines': [dict(row, dhu='%.2f' % row['dhu'], dhu_value=row['dhu']) for row in line_rows],
            'alerts': [{'id': alert.id, 'name': alert.name, 'title': alert.title, 'severity': alert.severity,
                        'stage': alert.stage_id.name or '', 'user': alert.user_id.name or ''} for alert in alerts],
            'failures': [{'id': inspection.id, 'name': inspection.name, 'stage': inspection.stage,
                          'stage_label': dict(STAGES)[inspection.stage],
                          'stage_icon': step_icons.get(inspection.stage, 'fa-search'),
                          'style': inspection.style_ref or inspection.product_id.display_name or '',
                          'date': fields.Datetime.to_string(inspection.date)} for inspection in failures],
        }
