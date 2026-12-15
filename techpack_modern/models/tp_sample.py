from odoo import api, fields, models

from .constants import SAMPLE_STATES, SAMPLE_TYPES


class TpSample(models.Model):
    """A sample of the style sent to the buyer (proto, fit, size set, SMS, PP, TOP…): when it
    is due, when it went (courier, AWB), and the buyer's comments and decision."""
    _name = 'tp.sample'
    _description = 'Style Sample'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'due_date desc, id desc'

    name = fields.Char('Reference', required=True, copy=False, readonly=True, default='New')
    techpack_id = fields.Many2one('tp.techpack', string='Tech Pack', required=True, ondelete='cascade', index=True,
                                  tracking=True)
    partner_id = fields.Many2one(related='techpack_id.partner_id', store=True, string='Buyer')
    style_no = fields.Char(related='techpack_id.style_no', store=True)
    image_128 = fields.Image(related='techpack_id.image_128')
    company_id = fields.Many2one(related='techpack_id.company_id', store=True)
    sample_type = fields.Selection(SAMPLE_TYPES, required=True, default='proto', tracking=True, string='Sample')
    round_no = fields.Integer('Round', default=1, help='1st, 2nd… submission of this sample type')
    state = fields.Selection(SAMPLE_STATES, default='plan', required=True, tracking=True, index=True)
    size_ids = fields.Many2many(related='techpack_id.size_ids', string='Sizes of the Style')
    size_id = fields.Many2one('tp.size', string='Size')
    colorway_id = fields.Many2one('tp.colorway', string='Colour', domain="[('techpack_id', '=', techpack_id)]")
    qty = fields.Integer('Pieces', default=1)
    user_id = fields.Many2one('res.users', string='Responsible', default=lambda self: self.env.user,
                              domain="[('share', '=', False)]")
    request_date = fields.Date('Requested', default=fields.Date.context_today)
    due_date = fields.Date('Due', tracking=True)
    sent_date = fields.Date('Sent', tracking=True)
    courier = fields.Char(help='e.g. DHL, FedEx, hand carry')
    awb_no = fields.Char('AWB / Tracking No.')
    comment_date = fields.Date('Comments Received')
    buyer_comments = fields.Text('Buyer Comments')
    action_taken = fields.Text('Corrective Action')
    image = fields.Image('Photo', max_width=1600, max_height=1600)
    overdue = fields.Boolean(compute='_compute_overdue', search='_search_overdue')

    @api.depends('due_date', 'state')
    def _compute_overdue(self):
        today = fields.Date.context_today(self)
        for sample in self:
            sample.overdue = bool(sample.due_date and sample.due_date < today and sample.state in ('plan', 'making'))

    def _search_overdue(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            return NotImplemented
        domain = [('due_date', '<', fields.Date.context_today(self)), ('state', 'in', ('plan', 'making'))]
        return domain if (operator == '=') == value else ['!', *domain]

    @api.depends('sample_type', 'round_no', 'techpack_id.style_no')
    def _compute_display_name(self):
        types = dict(self._fields['sample_type']._description_selection(self.env))
        for sample in self:
            label = types.get(sample.sample_type, '')
            if sample.round_no > 1:
                label = f'{label} #{sample.round_no}'
            sample.display_name = ' · '.join(filter(None, [sample.style_no, label])) or sample.name

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('tp.sample') or 'New'
            if vals.get('techpack_id') and vals.get('sample_type') and 'round_no' not in vals:
                vals['round_no'] = self.search_count([
                    ('techpack_id', '=', vals['techpack_id']), ('sample_type', '=', vals['sample_type']),
                ]) + 1
        return super().create(vals_list)

    def action_making(self):
        self.write({'state': 'making'})

    def action_sent(self):
        for sample in self:
            sample.write({'state': 'sent', 'sent_date': sample.sent_date or fields.Date.context_today(self)})

    def _decide(self, state):
        for sample in self:
            sample.write({'state': state, 'comment_date': sample.comment_date or fields.Date.context_today(self)})

    def action_approve(self):
        self._decide('approved')

    def action_approve_comments(self):
        self._decide('approved_comments')

    def action_reject(self):
        self._decide('rejected')

    def action_resubmit(self):
        """A new round of the same sample after rejection or comments."""
        self.ensure_one()
        new = self.copy({
            'round_no': self.round_no + 1,
            'state': 'plan',
            'request_date': fields.Date.context_today(self),
            'due_date': False,
            'sent_date': False,
            'courier': False,
            'awb_no': False,
            'comment_date': False,
            'buyer_comments': False,
            'action_taken': self.buyer_comments and self.env._('To correct: %s', self.buyer_comments),
            'image': False,
        })
        return {'type': 'ir.actions.act_window', 'res_model': 'tp.sample', 'res_id': new.id, 'views': [[False, 'form']]}

    def action_open_techpack(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'tp.techpack', 'res_id': self.techpack_id.id,
                'views': [[False, 'form']]}
