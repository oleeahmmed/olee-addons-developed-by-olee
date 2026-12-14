from odoo import api, fields, models
from odoo.exceptions import UserError


class QmFabricInspection(models.Model):
    """Fabric inspection by the 4-point system (ASTM D5430).

    Each defect scores 1 to 4 points by its length (≤ 3", 3–6", 6–9", > 9" or a hole).
    Points per 100 square yards = total points × 3600 / (yards inspected × cuttable width in inches).
    A roll above the acceptance limit (usually 40) is rejected; the lot passes when the average
    of all rolls is within the limit and no roll is rejected (or as the buyer allows).
    """
    _name = 'qm.fabric.inspection'
    _description = 'Fabric Inspection (4-Point)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Reference', required=True, copy=False, readonly=True, default='New')
    state = fields.Selection([('draft', 'Draft'), ('progress', 'In Progress'), ('done', 'Done'),
                              ('cancel', 'Cancelled')], default='draft', required=True, tracking=True, copy=False)
    result = fields.Selection([('pending', 'Pending'), ('pass', 'Passed'), ('fail', 'Failed')],
                              compute='_compute_totals', store=True, tracking=True)
    date = fields.Datetime(default=fields.Datetime.now, required=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    inspector_id = fields.Many2one('res.users', string='Inspector', default=lambda self: self.env.user,
                                   domain="[('share', '=', False)]")
    partner_id = fields.Many2one('res.partner', string='Supplier / Mill', tracking=True)
    picking_id = fields.Many2one('stock.picking', string='Receipt', check_company=True)
    product_id = fields.Many2one('product.product', string='Fabric', check_company=True, tracking=True)
    lot_id = fields.Many2one('stock.lot', string='Lot', check_company=True, domain="[('product_id', '=', product_id)]")
    buyer_po = fields.Char(string='Buyer PO / Style')
    color = fields.Char(string='Colour / Shade')
    composition = fields.Char()
    width_spec = fields.Float(string='Spec Width (in)', digits=(16, 2))
    gsm_spec = fields.Float(string='Spec GSM')
    gsm_actual = fields.Float(string='Actual GSM')
    acceptance_points = fields.Float(string='Acceptance (pts / 100 yd²)', default=40.0, required=True)
    roll_ids = fields.One2many('qm.fabric.roll', 'inspection_id', string='Rolls', copy=False)
    roll_count = fields.Integer(compute='_compute_totals', store=True, string='Roll Count')
    total_length = fields.Float(compute='_compute_totals', store=True, string='Inspected (yd)', digits=(16, 2))
    ticket_length = fields.Float(compute='_compute_totals', store=True, string='Ticket (yd)', digits=(16, 2))
    total_points = fields.Integer(compute='_compute_totals', store=True)
    points_per_100 = fields.Float(compute='_compute_totals', store=True, string='Avg pts / 100 yd²', digits=(16, 2))
    rejected_rolls = fields.Integer(compute='_compute_totals', store=True)
    note = fields.Html(string='Remarks')
    alert_ids = fields.One2many('qm.alert', 'fabric_inspection_id', string='Alerts')
    alert_count = fields.Integer(compute='_compute_alert_count')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('qm.fabric.inspection') or 'New'
        return super().create(vals_list)

    @api.depends('roll_ids.actual_length', 'roll_ids.ticket_length', 'roll_ids.width', 'roll_ids.total_points',
                 'roll_ids.result', 'acceptance_points', 'state')
    def _compute_totals(self):
        for inspection in self:
            rolls = inspection.roll_ids
            inspection.roll_count = len(rolls)
            inspection.total_length = sum(rolls.mapped('actual_length'))
            inspection.ticket_length = sum(rolls.mapped('ticket_length'))
            inspection.total_points = sum(rolls.mapped('total_points'))
            area = sum(roll.actual_length * roll.width for roll in rolls)
            inspection.points_per_100 = inspection.total_points * 3600.0 / area if area else 0.0
            inspection.rejected_rolls = len(rolls.filtered(lambda r: r.result == 'fail'))
            if inspection.state == 'draft' or not rolls:
                inspection.result = 'pending'
            elif inspection.rejected_rolls or inspection.points_per_100 > inspection.acceptance_points:
                inspection.result = 'fail'
            else:
                inspection.result = 'pass'

    def _compute_alert_count(self):
        for inspection in self:
            inspection.alert_count = len(inspection.alert_ids)

    @api.onchange('picking_id')
    def _onchange_picking(self):
        if self.picking_id:
            self.partner_id = self.picking_id.partner_id
            products = self.picking_id.move_ids.product_id
            if len(products) == 1:
                self.product_id = products

    def action_start(self):
        self.write({'state': 'progress'})
        return True

    def action_done(self):
        for inspection in self:
            if not inspection.roll_ids:
                raise UserError(self.env._('Add the inspected rolls of %s first.', inspection.name))
        self.write({'state': 'done'})
        return True

    def action_reset(self):
        self.write({'state': 'draft'})
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_create_alert(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'qm.alert',
            'views': [[False, 'form']],
            'target': 'current',
            'context': {
                'default_fabric_inspection_id': self.id,
                'default_title': self.env._('Fabric rejected: %s', self.name),
                'default_product_id': self.product_id.id,
                'default_partner_id': self.partner_id.id,
                'default_picking_id': self.picking_id.id,
                'default_lot_id': self.lot_id.id,
                'default_priority': '2',
            },
        }

    def action_view_alerts(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('quality_modern.action_qm_alert_window')
        action['domain'] = [('fabric_inspection_id', '=', self.id)]
        action['context'] = {'default_fabric_inspection_id': self.id}
        return action


class QmFabricRoll(models.Model):
    _name = 'qm.fabric.roll'
    _description = 'Inspected Fabric Roll'
    _order = 'inspection_id, sequence, id'

    sequence = fields.Integer(default=10)
    inspection_id = fields.Many2one('qm.fabric.inspection', required=True, ondelete='cascade', index=True)
    roll_no = fields.Char(string='Roll No.', required=True)
    shade = fields.Char(string='Shade / Batch')
    ticket_length = fields.Float(string='Ticket (yd)', digits=(16, 2))
    actual_length = fields.Float(string='Actual (yd)', digits=(16, 2), required=True)
    width = fields.Float(string='Width (in)', digits=(16, 2), required=True,
                         default=lambda self: self.env.context.get('default_width') or 0.0)
    points_1 = fields.Integer(string='1 pt', help='Defects up to 3 inches.')
    points_2 = fields.Integer(string='2 pts', help='Defects over 3 up to 6 inches.')
    points_3 = fields.Integer(string='3 pts', help='Defects over 6 up to 9 inches.')
    points_4 = fields.Integer(string='4 pts', help='Defects over 9 inches, and holes.')
    total_points = fields.Integer(compute='_compute_points', store=True, string='Points')
    points_per_100 = fields.Float(compute='_compute_points', store=True, string='Pts / 100 yd²', digits=(16, 2))
    length_diff = fields.Float(compute='_compute_points', store=True, string='Short / Excess (yd)', digits=(16, 2))
    result = fields.Selection([('pass', 'Pass'), ('fail', 'Reject')], compute='_compute_points', store=True)
    remarks = fields.Char()

    @api.depends('points_1', 'points_2', 'points_3', 'points_4', 'actual_length', 'ticket_length', 'width',
                 'inspection_id.acceptance_points')
    def _compute_points(self):
        for roll in self:
            roll.total_points = roll.points_1 + 2 * roll.points_2 + 3 * roll.points_3 + 4 * roll.points_4
            area = roll.actual_length * roll.width
            roll.points_per_100 = roll.total_points * 3600.0 / area if area else 0.0
            roll.length_diff = roll.actual_length - roll.ticket_length if roll.ticket_length else 0.0
            roll.result = 'fail' if roll.points_per_100 > roll.inspection_id.acceptance_points else 'pass'
