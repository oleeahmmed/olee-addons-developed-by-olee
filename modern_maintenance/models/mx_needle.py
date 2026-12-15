"""Needle register: every needle change on the floor, old needle (or all its broken pieces) back.

Buyers' needle policy (no metal in a garment): a new needle is given only against the old one.
A broken needle must come back in full — every piece found and taped to the register — or the
garments sewn on that machine since the last check are held and passed through the metal detector.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError

REASONS = [
    ('broken', 'Broken'),
    ('blunt', 'Blunt / damaged point'),
    ('bent', 'Bent'),
    ('routine', 'Routine change'),
    ('style', 'Style / fabric change'),
    ('new', 'New machine / first fit'),
]
RETURNS = [
    ('complete', 'Complete (all pieces back)'),
    ('missing', 'Piece missing'),
    ('none', 'Nothing to return'),
]
STATES = [
    ('draft', 'Requested'),
    ('issued', 'Issued'),
    ('missing', 'Piece missing'),
    ('cleared', 'Cleared'),
    ('cancel', 'Cancelled'),
]


class MxNeedle(models.Model):
    _name = 'mx.needle'
    _description = 'Needle Register'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _check_company_auto = True

    name = fields.Char('Reference', required=True, copy=False, readonly=True, default='New')
    date = fields.Datetime('Date', required=True, default=fields.Datetime.now, index=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    equipment_id = fields.Many2one('maintenance.equipment', string='Machine', required=True,
                                   check_company=True, index=True, tracking=True)
    line = fields.Char('Line / Floor', compute='_compute_line', store=True, readonly=False)
    employee_id = fields.Many2one('hr.employee', string='Operator', check_company=True, tracking=True)
    product_id = fields.Many2one('product.product', string='Needle', check_company=True,
                                 domain=[('type', '=', 'consu')],
                                 help="Needle product in the store: issuing it takes it out of stock.")
    needle_type = fields.Char('Needle Type / Size', help="e.g. DBx1 #11, DCx27 #14, ball point.")
    qty = fields.Integer('Needles', default=1, required=True)
    reason = fields.Selection(REASONS, required=True, default='broken', tracking=True)
    old_return = fields.Selection(RETURNS, string='Old Needle', tracking=True,
                                  help="Broken: every piece must be found and taped to the register.")
    pieces_found = fields.Integer('Pieces Found', default=0,
                                  help="Broken needle: how many pieces were found (point, shank…).")
    bundle_ref = fields.Char('Bundle / Garments Held',
                             help="Bundle or garments sewn on this machine since the last check, held for "
                                  "metal detection while a piece is missing.")
    detector_ok = fields.Boolean('Passed Metal Detector', tracking=True,
                                 help="The held garments went through the metal detector with no reading.")
    state = fields.Selection(STATES, default='draft', required=True, copy=False, tracking=True, index=True)
    issued_by = fields.Many2one('res.users', string='Issued By', readonly=True, copy=False)
    move_id = fields.Many2one('stock.move', string='Stock Move', readonly=True, copy=False)
    unit_cost = fields.Float('Unit Cost', digits='Product Price', readonly=True, copy=False)
    note = fields.Text('Note')

    @api.depends('equipment_id')
    def _compute_line(self):
        for record in self:
            record.line = record.equipment_id.mx_line or record.line

    @api.onchange('reason')
    def _onchange_reason(self):
        if self.reason == 'new':
            self.old_return = 'none'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('mx.needle') or 'New'
        return super().create(vals_list)

    # ------------------------------------------------------------------ actions

    def _mx_take_from_store(self):
        """New needle out of the store: a done move to "Maintenance consumption"."""
        self.ensure_one()
        product = self.product_id
        if not product or not product.is_storable:
            return
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.company_id.id)], limit=1)
        if not warehouse:
            raise UserError(self.env._("No warehouse for %s: create one in Inventory first.",
                                       self.company_id.name))
        dest = self.env['maintenance.request']._mx_consume_location(self.company_id)
        move = self.env['stock.move'].sudo().create({
            'product_id': product.id,
            'product_uom_qty': self.qty,
            'product_uom': product.uom_id.id,
            'location_id': warehouse.lot_stock_id.id,
            'location_dest_id': dest.id,
            'company_id': self.company_id.id,
            'origin': self.name,
        })
        move._action_confirm()
        move._action_assign()
        move.quantity = self.qty
        move.picked = True
        move._action_done()
        self.write({'move_id': move.id, 'unit_cost': product.standard_price})

    def action_issue(self):
        """Store / supervisor gives the new needle against the old one."""
        for record in self.filtered(lambda r: r.state == 'draft'):
            if record.qty <= 0:
                raise UserError(self.env._("%s: at least one needle.", record.name))
            if not record.old_return:
                raise UserError(self.env._(
                    "%s: record what came back of the old needle first (complete, piece missing or "
                    "nothing to return).", record.name))
            if record.reason == 'broken' and record.old_return == 'complete' and record.pieces_found < 2:
                raise UserError(self.env._(
                    "%s: a broken needle is complete only when all its pieces (at least 2) are found.",
                    record.name))
            record._mx_take_from_store()
            missing = record.old_return == 'missing'
            record.write({'state': 'missing' if missing else 'cleared', 'issued_by': self.env.user.id})
            if missing:
                record._mx_alert_missing()
        return True

    def _mx_alert_missing(self):
        """Piece missing: tell the maintenance managers / QA to hold and check the garments."""
        self.ensure_one()
        self.message_post(body=self.env._(
            "Needle piece missing on %(machine)s — hold the garments sewn on it (%(bundle)s) and pass "
            "them through the metal detector.",
            machine=self.equipment_id.display_name, bundle=self.bundle_ref or self.env._("bundle not given")))
        managers = self.env.ref('maintenance.group_equipment_manager').sudo().user_ids.filtered(
            lambda u: self.company_id in u.company_ids)
        for user in managers[:5]:
            self.activity_schedule('mail.mail_activity_data_todo', user_id=user.id,
                                   summary=self.env._("Needle piece missing: %s", self.equipment_id.display_name))

    def action_clear(self):
        """Missing piece found, or the held garments passed the metal detector."""
        for record in self.filtered(lambda r: r.state == 'missing'):
            if not record.detector_ok and record.old_return == 'missing':
                raise UserError(self.env._(
                    "%s: tick \"Passed Metal Detector\" (held garments checked) or set the old needle to "
                    "complete when the piece was found.", record.name))
            record.state = 'cleared'
            record.activity_ids.action_done()
        return True

    def action_cancel(self):
        for record in self:
            if record.move_id:
                raise UserError(self.env._("%s: the needle was already issued from the store.", record.name))
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        self.filtered(lambda r: r.state == 'cancel').write({'state': 'draft'})
        return True


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'

    mx_needle_ids = fields.One2many('mx.needle', 'equipment_id', string='Needle Register')
    mx_needle_count = fields.Integer('Needle Changes', compute='_compute_mx_needles')
    mx_needle_missing = fields.Boolean('Needle Piece Missing', compute='_compute_mx_needles')
    mx_last_needle = fields.Datetime('Last Needle Change', compute='_compute_mx_needles')

    @api.depends('mx_needle_ids.state', 'mx_needle_ids.date')
    def _compute_mx_needles(self):
        for machine in self:
            needles = machine.mx_needle_ids.filtered(lambda n: n.state != 'cancel')
            machine.mx_needle_count = len(needles)
            machine.mx_needle_missing = any(n.state == 'missing' for n in needles)
            machine.mx_last_needle = max(needles.mapped('date')) if needles else False

    def action_mx_view_needles(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Needle Register"),
            'res_model': 'mx.needle',
            'view_mode': 'list,form',
            'domain': [('equipment_id', '=', self.id)],
            'context': {'default_equipment_id': self.id},
        }
