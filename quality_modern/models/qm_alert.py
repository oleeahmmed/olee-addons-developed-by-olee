from odoo import api, fields, models
from odoo.exceptions import UserError

from .qm_defect import SEVERITIES


class QmAlertStage(models.Model):
    _name = 'qm.alert.stage'
    _description = 'Quality Alert Stage'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    fold = fields.Boolean(string='Folded in Kanban')
    done = fields.Boolean(string='Closing Stage', help='Alerts in this stage are solved.')


class QmAlert(models.Model):
    """A quality problem and what is done about it (CAPA: corrective and preventive action)."""
    _name = 'qm.alert'
    _description = 'Quality Alert'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'priority desc, id desc'
    _check_company_auto = True

    def _default_stage(self):
        return self.env['qm.alert.stage'].search([], limit=1)

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    title = fields.Char(required=True, tracking=True)
    description = fields.Html()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    stage_id = fields.Many2one('qm.alert.stage', string='Stage', default=_default_stage, tracking=True,
                               group_expand='_read_group_stage_ids', index=True, copy=False)
    done = fields.Boolean(related='stage_id.done', store=True)
    priority = fields.Selection(
        [('0', 'Normal'), ('1', 'Low'), ('2', 'High'), ('3', 'Very High')], default='0', index=True)
    severity = fields.Selection(SEVERITIES, default='major', tracking=True)
    team_id = fields.Many2one('qm.team', string='Team', check_company=True, tracking=True)
    user_id = fields.Many2one('res.users', string='Responsible', tracking=True,
                              default=lambda self: self.env.user, domain="[('share', '=', False)]")
    tag_ids = fields.Many2many('qm.alert.tag', string='Tags')
    color = fields.Integer()
    product_id = fields.Many2one('product.product', string='Product / Style', check_company=True)
    lot_id = fields.Many2one('stock.lot', string='Lot / Serial', check_company=True,
                             domain="[('product_id', '=', product_id)]")
    partner_id = fields.Many2one('res.partner', string='Vendor / Buyer')
    line_id = fields.Many2one('qm.line', string='Line / Section')
    defect_id = fields.Many2one('qm.defect', string='Defect')
    affected_qty = fields.Float(string='Affected Qty', digits='Product Unit')
    picking_id = fields.Many2one('stock.picking', string='Transfer', check_company=True)
    production_id = fields.Many2one('mrp.production', string='Manufacturing Order', check_company=True)
    check_id = fields.Many2one('qm.check', string='Quality Check', check_company=True)
    inspection_id = fields.Many2one('qm.inspection', string='Inspection', check_company=True)
    fabric_inspection_id = fields.Many2one('qm.fabric.inspection', string='Fabric Inspection', check_company=True)
    tls_round_id = fields.Many2one('qm.tls.round', string='Traffic Light Round', check_company=True, index='btree_not_null')
    endline_sheet_id = fields.Many2one('qm.endline.sheet', string='End-line Sheet', check_company=True, index='btree_not_null')
    needle_log_id = fields.Many2one('qm.needle.log', string='Broken Needle', check_company=True, index='btree_not_null')
    metal_check_id = fields.Many2one('qm.metal.check', string='Metal Detection', check_company=True, index='btree_not_null')
    reason_id = fields.Many2one('qm.reason', string='Root Cause')
    disposition = fields.Selection(
        [('use', 'Use as is'), ('rework', 'Rework'), ('scrap', 'Scrap'), ('return', 'Return to vendor')],
        string='Disposition', tracking=True, help='What happens to the defective goods.')
    scrap_ids = fields.One2many('stock.scrap', 'qm_alert_id', string='Scraps')
    scrap_count = fields.Integer(compute='_compute_scrap_count')
    reason_category = fields.Selection(related='reason_id.category', store=True, string='6M')
    containment_action = fields.Html(string='Containment', help='What was done at once (hold, sort, rework).')
    corrective_action = fields.Html(string='Corrective Action')
    preventive_action = fields.Html(string='Preventive Action')
    date_deadline = fields.Date(string='Deadline', tracking=True)
    date_close = fields.Datetime(string='Closed On', readonly=True, copy=False)
    days_open = fields.Integer(compute='_compute_days_open')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.alert') or 'New'
        return super().create(vals_list)

    def write(self, vals):
        if 'stage_id' in vals:
            stage = self.env['qm.alert.stage'].browse(vals['stage_id'])
            vals['date_close'] = fields.Datetime.now() if stage.done else False
        return super().write(vals)

    @api.model
    def _read_group_stage_ids(self, stages, domain):
        return stages.search([])

    def _compute_display_name(self):
        for alert in self:
            alert.display_name = ' - '.join(part for part in (alert.name, alert.title) if part)

    def _compute_days_open(self):
        now = fields.Datetime.now()
        for alert in self:
            end = alert.date_close or now
            alert.days_open = (end - alert.create_date).days if alert.create_date else 0


    @api.depends('scrap_ids')
    def _compute_scrap_count(self):
        for alert in self:
            alert.scrap_count = len(alert.scrap_ids)

    # ---- disposition -----------------------------------------------------

    def action_qm_scrap(self):
        """Defective goods to the scrap location: Odoo's own Scrap, filled from the alert."""
        self.ensure_one()
        self.disposition = 'scrap'
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Scrap'),
            'res_model': 'stock.scrap',
            'views': [[False, 'form']],
            'target': 'new',
            'context': {
                'default_qm_alert_id': self.id,
                'default_product_id': self.product_id.id,
                'default_lot_id': self.lot_id.id,
                'default_scrap_qty': self.affected_qty or 1.0,
                'default_picking_id': self.picking_id.id,
                'default_production_id': self.production_id.id,
                'default_origin': self.name,
                'default_company_id': self.company_id.id,
            },
        }

    def action_qm_return(self):
        """Back to the vendor: Odoo's own Return on the done receipt."""
        self.ensure_one()
        picking = self.picking_id
        if not picking or picking.state != 'done' or picking.picking_type_id.code != 'incoming':
            raise UserError(self.env._('Return to vendor needs a done receipt on the alert (Source → Transfer).'))
        self.disposition = 'return'
        action = self.env['ir.actions.act_window']._for_xml_id('stock.act_stock_return_picking')
        action['context'] = {'active_id': picking.id, 'active_ids': picking.ids, 'active_model': 'stock.picking'}
        return action

    def action_qm_rework(self):
        """Back to production for rework: a to-do for whoever runs the order (or the alert owner)."""
        for alert in self:
            alert.disposition = 'rework'
            user = alert.production_id.user_id or alert.user_id or self.env.user
            alert.activity_schedule(
                'mail.mail_activity_data_todo', user_id=user.id,
                summary=self.env._('Rework %(qty)s × %(product)s', qty='%g' % (alert.affected_qty or 0),
                                   product=alert.product_id.display_name or alert.title),
                note=self.env._('Quality alert %s: send the goods back to the line for rework.', alert.name))
        return True

    def action_view_scraps(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('stock.action_stock_scrap')
        action['domain'] = [('qm_alert_id', '=', self.id)]
        action['context'] = {}
        return action


class QmAlertTag(models.Model):
    _name = 'qm.alert.tag'
    _description = 'Quality Alert Tag'

    name = fields.Char(required=True, translate=True)
    color = fields.Integer()

    _name_uniq = models.Constraint('unique(name)', 'Tag names must be unique.')
