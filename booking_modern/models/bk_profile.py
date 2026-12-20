import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError

SLUG = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
RESERVED = {'slots', 'submit', 'my'}  # used by the routes of controllers/main.py


def to_slug(env, text, fallback):
    return re.sub(r'[^a-z0-9]+', '-', env['ir.http']._slugify(text or '').lower()).strip('-') or fallback


class BkProfile(models.Model):
    _name = 'bk.profile'
    _description = 'Booking page'
    _order = 'name, id'

    name = fields.Char('Shown name', required=True, default=lambda self: self.env.user.name)
    user_id = fields.Many2one('res.users', 'Host', required=True, index=True, ondelete='cascade',
                              default=lambda self: self.env.user)
    slug = fields.Char('Page address', required=True, copy=False,
                       compute='_compute_slug', store=True, readonly=False, precompute=True)
    headline = fields.Char(help="One line under your name, e.g. what people can book with you.")
    active = fields.Boolean('Online', default=True)
    accent = fields.Char('Accent colour', default='#0f766e')
    schedule_id = fields.Many2one('bk.schedule', 'Default availability', required=True, ondelete='restrict',
                                  domain="[('user_id', '=', user_id)]",
                                  default=lambda self: self._default_schedule_id())
    event_type_ids = fields.One2many('bk.event.type', 'profile_id', 'Meeting types')
    url = fields.Char('Public link', compute='_compute_url')
    # written by every booking: two guests taking the same time at once are serialized on this row
    booking_stamp = fields.Integer(copy=False)

    _slug_uniq = models.Constraint('unique(slug)', "This page address is already used.")
    _user_uniq = models.Constraint('unique(user_id)', "This user already has a booking page.")

    @api.model
    def _default_schedule_id(self):
        Schedule = self.env['bk.schedule']
        return Schedule.search([('user_id', '=', self.env.uid)], limit=1) or Schedule.create({})

    @api.depends('name')
    def _compute_slug(self):
        Page = self.env['bk.profile'].sudo().with_context(active_test=False)
        for page in self:
            if page.slug:
                continue
            base = to_slug(self.env, page.name, 'host')
            slug, n = base, 1
            while slug in RESERVED or Page.search_count([('slug', '=', slug)]):
                n += 1
                slug = f'{base}-{n}'
            page.slug = slug

    @api.depends('slug')
    def _compute_url(self):
        for page in self:
            page.url = f'{page.get_base_url()}/book/{page.slug}' if page.slug else False

    @api.constrains('slug')
    def _check_slug(self):
        for page in self:
            if not SLUG.match(page.slug) or page.slug in RESERVED:
                raise ValidationError(self.env._("Use small letters, numbers and dashes in the page address."))

    @api.constrains('accent')
    def _check_accent(self):
        for page in self:
            if page.accent and not re.fullmatch(r'#[0-9a-fA-F]{6}', page.accent):
                raise ValidationError(self.env._("The accent colour must look like #0f766e."))

    @api.constrains('schedule_id', 'user_id')
    def _check_schedule(self):
        for page in self:
            if page.schedule_id.user_id != page.user_id:
                raise ValidationError(self.env._("Choose an availability plan of the same host."))

    @api.model
    def action_open_mine(self):
        """My booking page, created with one meeting type the first time."""
        page = self.with_context(active_test=False).search([('user_id', '=', self.env.uid)], limit=1)
        if not page:
            page = self.create({})
            self.env['bk.event.type'].create({'profile_id': page.id, 'name': self.env._("30 minute meeting")})
        return {
            'type': 'ir.actions.act_window', 'name': self.env._("My Booking Page"),
            'res_model': 'bk.profile', 'res_id': page.id, 'views': [(False, 'form')],
        }

    def action_preview(self):
        return {'type': 'ir.actions.act_url', 'url': f'/book/{self.slug}', 'target': 'new'}
