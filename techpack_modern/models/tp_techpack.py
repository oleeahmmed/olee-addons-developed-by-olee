import uuid

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from .constants import (
    ASSORTMENTS, DEPARTMENTS, FABRIC_KINDS, FITS, FOLDS, SPEC_UNITS, STATES, WASHES,
)

# sections of a complete tech pack: (key, label)
SECTION_LABELS = [
    ('style', 'Style info'),
    ('sketch', 'Sketch / photo'),
    ('spec', 'Spec sheet'),
    ('bom', 'Fabric & trims'),
    ('construction', 'Construction'),
    ('colorway', 'Colourways'),
    ('packing', 'Packing & labels'),
    ('costing', 'Costing'),
]
# notebook page of each section in the form
SECTION_PAGES = {
    'style': 'details', 'sketch': 'details', 'spec': 'spec', 'bom': 'bom', 'construction': 'construction',
    'colorway': 'colorways', 'packing': 'packing', 'costing': 'costing',
}


def new_key():
    return uuid.uuid4().hex[:10]


def sid(size):
    """Key of a size in the spec sheet values (its database id, also inside an onchange)."""
    return str(size._origin.id or size.id)


class TpTechpack(models.Model):
    """A garment tech pack: everything the factory needs to sample, cost and produce one
    style for one buyer: style details and sketches, the spec sheet (points of measure graded
    over the size range), fabric & trims (BOM with consumption per dozen), construction
    (operations, machines, SPI, SMV), colourways with lab dips, artwork and embellishment,
    labels and packing, the sample approvals and the FOB cost sheet (CM from SMV and CPM).

    Revisions: "New revision" copies the tech pack (Rev + 1) and marks the old one superseded.
    """
    _name = 'tp.techpack'
    _description = 'Tech Pack'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _rec_names_search = ['name', 'style_no', 'style_name']

    # ------------------------------------------------------------------ style
    name = fields.Char('Tech Pack No.', required=True, copy=False, readonly=True, default='New', index=True)
    style_no = fields.Char('Style No.', required=True, tracking=True, index=True)
    style_name = fields.Char('Style Name', tracking=True)
    revision = fields.Integer('Revision', default=0, copy=False, readonly=True, tracking=True)
    previous_id = fields.Many2one('tp.techpack', string='Previous Revision', copy=False, readonly=True)
    origin_id = fields.Many2one('tp.techpack', string='First Revision', copy=False, readonly=True, index=True)
    revision_note = fields.Text('What Changed', copy=False)
    state = fields.Selection(STATES, default='draft', required=True, tracking=True, copy=False, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)

    partner_id = fields.Many2one('res.partner', string='Buyer', required=True, tracking=True, index=True)
    brand = fields.Char(tracking=True)
    season_id = fields.Many2one('tp.season', string='Season', tracking=True)
    department = fields.Selection(DEPARTMENTS, tracking=True)
    garment_type_id = fields.Many2one('tp.garment.type', string='Garment Type', tracking=True)
    fabric_kind = fields.Selection(FABRIC_KINDS, string='Fabric Type', default='knit')
    fit = fields.Selection(FITS)
    wash = fields.Selection(WASHES, default='none', string='Wash')
    description = fields.Text('Style Description')
    composition = fields.Char('Main Composition', help='e.g. 100% Cotton, 60% Cotton 40% Polyester')
    care_instructions = fields.Text('Care Instructions')

    user_id = fields.Many2one('res.users', string='Merchandiser', default=lambda self: self.env.user,
                              tracking=True, domain="[('share', '=', False)]")
    technologist_id = fields.Many2one('res.users', string='Technologist', domain="[('share', '=', False)]")
    date = fields.Date('Created On', default=fields.Date.context_today, copy=False)
    sent_date = fields.Date('Sent to Buyer', copy=False, readonly=True)
    approved_date = fields.Date('Buyer Approved On', copy=False, readonly=True)
    ex_factory_date = fields.Date('Ex-Factory Date', tracking=True)
    order_qty = fields.Integer('Order Qty (pcs)', tracking=True)

    image_front = fields.Image('Front', max_width=1600, max_height=1600)
    image_back = fields.Image('Back', max_width=1600, max_height=1600)
    image_detail = fields.Image('Detail', max_width=1600, max_height=1600)
    image_128 = fields.Image(related='image_front', max_width=128, max_height=128, store=True, string='Thumbnail')

    product_tmpl_id = fields.Many2one('product.template', string='Style Product', copy=False, tracking=True)
    sale_order_ids = fields.Many2many('sale.order', 'tp_techpack_sale_order_rel', 'techpack_id', 'order_id',
                                      string='Sales Orders', copy=False)

    # ------------------------------------------------------------------ spec sheet
    size_range_id = fields.Many2one('tp.size.range', string='Size Range')
    size_ids = fields.Many2many('tp.size', string='Sizes', domain="[('range_id', '=', size_range_id)]")
    base_size_id = fields.Many2one('tp.size', string='Base Size', domain="[('id', 'in', size_ids)]")
    spec_unit = fields.Selection(SPEC_UNITS, default='cm', string='Unit', required=True)
    spec_sheet = fields.Json('Spec Sheet', default=lambda self: {'rows': []})
    spec_note = fields.Text('Measurement Notes')
    pom_count = fields.Integer('Points of Measure', compute='_compute_pom_count', store=True)

    # ------------------------------------------------------------------ lines
    bom_ids = fields.One2many('tp.bom.line', 'techpack_id', string='Fabric & Trims', copy=True)
    operation_ids = fields.One2many('tp.operation', 'techpack_id', string='Construction', copy=True)
    colorway_ids = fields.One2many('tp.colorway', 'techpack_id', string='Colourways', copy=True)
    artwork_ids = fields.One2many('tp.artwork', 'techpack_id', string='Artwork & Embellishment', copy=True)
    sample_ids = fields.One2many('tp.sample', 'techpack_id', string='Samples', copy=False)

    # ------------------------------------------------------------------ packing
    fold_method = fields.Selection(FOLDS, string='Folding')
    polybag = fields.Char('Polybag', help='e.g. Individual polybag with suffocation warning, 30 x 40 cm')
    pcs_per_polybag = fields.Integer('Pcs / Polybag', default=1)
    pcs_per_carton = fields.Integer('Pcs / Carton')
    carton_size = fields.Char('Carton Size (L×W×H)', help='e.g. 60 x 40 x 30 cm, 5 ply')
    assortment = fields.Selection(ASSORTMENTS, default='solid')
    carton_mark = fields.Text('Shipping Mark')
    label_note = fields.Text('Labels & Hangtags', help='Main label, size label, care label, hangtag, price ticket: position and attachment')
    packing_note = fields.Text('Packing Instructions')

    # ------------------------------------------------------------------ costing (per dozen)
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self._default_currency())
    target_fob = fields.Monetary('Buyer Target FOB / pc', currency_field='currency_id', tracking=True)
    total_smv = fields.Float('Total SMV', compute='_compute_total_smv', store=True, digits=(16, 2))
    cpm = fields.Float('CPM (Cost per Minute)', digits=(16, 4), default=0.07,
                       help='Factory cost of one production minute, in the costing currency')
    efficiency = fields.Float('Line Efficiency %', digits=(16, 1), default=60.0)
    fabric_cost = fields.Monetary('Fabric / dz', compute='_compute_costing', store=True)
    trims_cost = fields.Monetary('Trims & Packing / dz', compute='_compute_costing', store=True)
    emb_cost = fields.Monetary('Print & Embroidery / dz', compute='_compute_costing', store=True)
    cm_cost = fields.Monetary('CM / dz', compute='_compute_costing', store=True,
                              help='Cost of making = SMV × CPM × 12 ÷ efficiency')
    wash_cost = fields.Monetary('Wash / dz')
    test_cost = fields.Monetary('Testing & Inspection / dz')
    freight_cost = fields.Monetary('Freight & Courier / dz')
    other_cost = fields.Monetary('Other / dz')
    commercial_pct = fields.Float('Commercial Cost %', digits=(16, 2), default=3.0,
                                  help='L/C, bank, insurance, C&F and documentation')
    margin_pct = fields.Float('Profit Margin %', digits=(16, 2), default=8.0)
    total_cost = fields.Monetary('Total Cost / dz', compute='_compute_costing', store=True)
    commercial_cost = fields.Monetary('Commercial / dz', compute='_compute_costing', store=True)
    profit = fields.Monetary('Profit / dz', compute='_compute_costing', store=True)
    fob_dozen = fields.Monetary('FOB / dz', compute='_compute_costing', store=True)
    fob_pc = fields.Monetary('FOB / pc', compute='_compute_costing', store=True, tracking=True)
    fob_gap = fields.Monetary('vs Target / pc', compute='_compute_costing', store=True,
                              help='Target FOB minus our FOB: below zero, we are above the buyer\'s price')
    order_value = fields.Monetary('Order Value', compute='_compute_costing', store=True)

    # ------------------------------------------------------------------ status
    completeness = fields.Integer('Complete %', compute='_compute_completeness', store=True)
    missing_sections = fields.Char('Missing', compute='_compute_completeness', store=True)
    section_data = fields.Json('Sections', compute='_compute_section_data')
    sample_count = fields.Integer(compute='_compute_counts')
    revision_count = fields.Integer(compute='_compute_counts')
    order_count = fields.Integer(compute='_compute_counts')
    pending_approvals = fields.Integer('Approvals Pending', compute='_compute_pending', store=True)
    last_sample_state = fields.Char('Latest Sample', compute='_compute_last_sample')
    color = fields.Integer()

    _style_revision_uniq = models.Constraint(
        'unique(company_id, partner_id, style_no, revision)',
        'This buyer already has this style number at this revision.',
    )

    # ------------------------------------------------------------------ defaults

    @api.model
    def _default_currency(self):
        usd = self.env.ref('base.USD', raise_if_not_found=False)
        return usd if usd and usd.active else self.env.company.currency_id

    # ------------------------------------------------------------------ computes

    @api.depends('name', 'style_no', 'style_name', 'revision')
    def _compute_display_name(self):
        for tp in self:
            label = tp.style_no or tp.name or ''
            if tp.style_name:
                label = f'{label} · {tp.style_name}'
            if tp.revision:
                label = f'{label} (Rev {tp.revision})'
            tp.display_name = label

    @api.depends('spec_sheet')
    def _compute_pom_count(self):
        for tp in self:
            tp.pom_count = len((tp.spec_sheet or {}).get('rows') or [])

    @api.depends('operation_ids.smv')
    def _compute_total_smv(self):
        for tp in self:
            tp.total_smv = sum(tp.operation_ids.mapped('smv'))

    @api.depends('bom_ids.cost_dozen', 'bom_ids.category', 'artwork_ids.cost_pc', 'total_smv', 'cpm', 'efficiency',
                 'wash_cost', 'test_cost', 'freight_cost', 'other_cost', 'commercial_pct', 'margin_pct',
                 'target_fob', 'order_qty')
    def _compute_costing(self):
        for tp in self:
            fabric = sum(tp.bom_ids.filtered(lambda b: b.category == 'fabric').mapped('cost_dozen'))
            trims = sum(tp.bom_ids.filtered(lambda b: b.category != 'fabric').mapped('cost_dozen'))
            emb = sum(tp.artwork_ids.mapped('cost_pc')) * 12
            cm = (tp.total_smv * tp.cpm * 12 * 100 / tp.efficiency) if tp.efficiency else 0.0
            total = fabric + trims + emb + cm + tp.wash_cost + tp.test_cost + tp.freight_cost + tp.other_cost
            commercial = total * tp.commercial_pct / 100
            profit = (total + commercial) * tp.margin_pct / 100
            fob_dozen = total + commercial + profit
            fob_pc = fob_dozen / 12
            tp.update({
                'fabric_cost': fabric,
                'trims_cost': trims,
                'emb_cost': emb,
                'cm_cost': cm,
                'total_cost': total,
                'commercial_cost': commercial,
                'profit': profit,
                'fob_dozen': fob_dozen,
                'fob_pc': fob_pc,
                'fob_gap': (tp.target_fob - fob_pc) if tp.target_fob else 0.0,
                'order_value': tp.currency_id.round(fob_pc) * tp.order_qty,
            })

    def _section_done(self):
        """{section key: done?} of one tech pack."""
        self.ensure_one()
        rows = (self.spec_sheet or {}).get('rows') or []
        return {
            'style': bool(self.partner_id and self.style_no and self.garment_type_id and self.size_ids),
            'sketch': bool(self.image_front),
            'spec': bool(rows) and any(any(v not in (None, '', False) for v in (r.get('values') or {}).values()) for r in rows),
            'bom': any(line.category == 'fabric' for line in self.bom_ids),
            'construction': bool(self.operation_ids),
            'colorway': bool(self.colorway_ids),
            'packing': bool(self.fold_method and self.pcs_per_carton),
            'costing': self.fob_pc > 0,
        }

    @api.depends('partner_id', 'style_no', 'garment_type_id', 'size_ids', 'image_front', 'spec_sheet',
                 'bom_ids.category', 'operation_ids', 'colorway_ids', 'fold_method', 'pcs_per_carton', 'fob_pc')
    def _compute_completeness(self):
        labels = dict(SECTION_LABELS)
        for tp in self:
            done = tp._section_done()
            tp.completeness = round(sum(done.values()) * 100 / len(done))
            tp.missing_sections = ', '.join(self.env._(labels[key]) for key, ok in done.items() if not ok)

    @api.depends('partner_id', 'style_no', 'garment_type_id', 'size_ids', 'image_front', 'spec_sheet',
                 'bom_ids.category', 'operation_ids', 'colorway_ids', 'fold_method', 'pcs_per_carton', 'fob_pc')
    def _compute_section_data(self):
        """The sections of the tech pack for the form's header: done or not, and their tab."""
        labels = dict(SECTION_LABELS)
        for tp in self:
            done = tp._section_done()
            tp.section_data = [
                {'key': key, 'label': self.env._(labels[key]), 'done': ok, 'page': SECTION_PAGES[key]}
                for key, ok in done.items()
            ]

    @api.depends('colorway_ids.lab_dip_state', 'artwork_ids.approval_state', 'bom_ids.approval_state',
                 'sample_ids.state')
    def _compute_pending(self):
        waiting = ('pending', 'submitted')
        for tp in self:
            tp.pending_approvals = (
                len(tp.colorway_ids.filtered(lambda c: c.lab_dip_state in waiting))
                + len(tp.artwork_ids.filtered(lambda a: a.approval_state in waiting))
                + len(tp.bom_ids.filtered(lambda b: b.category != 'fabric' and b.approval_state == 'submitted'))
                + len(tp.sample_ids.filtered(lambda s: s.state == 'sent'))
            )

    def _compute_counts(self):
        for tp in self:
            tp.sample_count = len(tp.sample_ids)
            tp.order_count = len(tp.sale_order_ids)
            origin = tp.origin_id or tp
            # the first revision is its own origin
            tp.revision_count = self.search_count([('origin_id', '=', origin.id)]) if origin.id else 1

    @api.depends('sample_ids.state', 'sample_ids.sample_type')
    def _compute_last_sample(self):
        types = dict(self.env['tp.sample']._fields['sample_type']._description_selection(self.env))
        states = dict(self.env['tp.sample']._fields['state']._description_selection(self.env))
        for tp in self:
            sample = tp.sample_ids.sorted(lambda s: (s.request_date or fields.Date.today(), s.id))[-1:]
            tp.last_sample_state = f'{types.get(sample.sample_type)}: {states.get(sample.state)}' if sample else False

    # ------------------------------------------------------------------ spec sheet helpers

    def _ordered_sizes(self, sizes=None):
        sizes = self.size_ids if sizes is None else sizes
        return sizes.sorted(lambda s: (s.range_id.sequence, s.range_id.id, s.sequence, s.id))

    @api.model
    def _grade_rows(self, rows, sizes, base, only_missing=False):
        """Fill each row's sizes from its base size value and its grade (increment per size)."""
        sizes = [size._origin or size for size in sizes]
        if not sizes:
            return rows
        base = base._origin or base
        if base not in sizes:
            base = sizes[len(sizes) // 2]
        base_index = sizes.index(base)
        for row in rows:
            values = row.setdefault('values', {})
            base_value = values.get(sid(base))
            if base_value in (None, '', False):
                continue
            grade = row.get('grade') or 0.0
            for index, size in enumerate(sizes):
                key = sid(size)
                if only_missing and values.get(key) not in (None, '', False):
                    continue
                values[key] = round(float(base_value) + (index - base_index) * grade, 2)
        return rows

    def _template_rows(self, garment, sizes, base):
        rows = []
        for pom in garment.pom_ids:
            values = {}
            if base and pom.base_value:
                values[sid(base)] = pom.base_value
            rows.append({
                'key': new_key(), 'code': pom.code or '', 'name': pom.name, 'method': pom.method or '',
                'tol_minus': pom.tol_minus, 'tol_plus': pom.tol_plus, 'grade': pom.grade,
                'critical': pom.critical, 'values': values,
            })
        return self._grade_rows(rows, self._ordered_sizes(sizes), base)

    def _template_commands(self, garment):
        return {
            'operation_ids': [Command.create({
                'sequence': op.sequence, 'section': op.section, 'name': op.name, 'name_bn': op.name_bn,
                'machine_id': op.machine_id.id,
                'seam': op.seam, 'spi': op.spi, 'smv': op.smv,
            }) for op in garment.operation_ids],
            'bom_ids': [Command.create({
                'sequence': line.sequence, 'category': line.category, 'name': line.name, 'placement': line.placement,
                'composition': line.composition, 'construction': line.construction, 'gsm': line.gsm,
                'uom_id': line.uom_id.id, 'consumption': line.consumption, 'cons_basis': line.cons_basis,
                'wastage': line.wastage,
            }) for line in garment.bom_ids],
        }

    def _range_values(self, size_range):
        sizes = size_range.size_ids
        base = size_range.base_size_id or (sizes[len(sizes) // 2] if sizes else self.env['tp.size'])
        return {'size_ids': [Command.set(sizes.ids)], 'base_size_id': base.id}

    # ------------------------------------------------------------------ onchange / create

    @api.onchange('garment_type_id')
    def _onchange_garment_type_id(self):
        garment = self.garment_type_id
        if not garment:
            return
        self.fabric_kind = garment.fabric_kind or self.fabric_kind
        if garment.department and not self.department:
            self.department = garment.department
        if garment.size_range_id and not self.size_range_id:
            self.size_range_id = garment.size_range_id
            self.update(self._range_values(garment.size_range_id))
        if not (self.spec_sheet or {}).get('rows'):
            self.spec_sheet = {'rows': self._template_rows(garment, self.size_ids, self.base_size_id)}
        commands = self._template_commands(garment)
        if not self.operation_ids:
            self.operation_ids = commands['operation_ids']
        if not self.bom_ids:
            self.bom_ids = commands['bom_ids']

    @api.onchange('size_range_id')
    def _onchange_size_range_id(self):
        if self.size_range_id and self.size_ids.range_id != self.size_range_id:
            self.update(self._range_values(self.size_range_id))
            rows = (self.spec_sheet or {}).get('rows') or []
            if rows:
                # the base size changed: its values come from the template when there is one
                self.spec_sheet = {'rows': self._grade_rows(rows, self._ordered_sizes(), self.base_size_id, True)}

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('tp.techpack') or 'New'
            garment = self.env['tp.garment.type'].browse(vals.get('garment_type_id'))
            if garment:
                vals.setdefault('fabric_kind', garment.fabric_kind)
                if garment.size_range_id and not vals.get('size_range_id'):
                    vals['size_range_id'] = garment.size_range_id.id
            size_range = self.env['tp.size.range'].browse(vals.get('size_range_id'))
            if size_range and not vals.get('size_ids'):
                vals.update(self._range_values(size_range))
            if garment:
                sizes = self.env['tp.size'].browse(self._m2m_ids(vals.get('size_ids')))
                base = self.env['tp.size'].browse(vals.get('base_size_id'))
                if not (vals.get('spec_sheet') or {}).get('rows'):
                    vals['spec_sheet'] = {'rows': self._template_rows(garment, sizes, base)}
                commands = self._template_commands(garment)
                for name in ('operation_ids', 'bom_ids'):
                    if not vals.get(name):
                        vals[name] = commands[name]
        techpacks = super().create(vals_list)
        for tp in techpacks.filtered(lambda t: not t.origin_id):
            tp.origin_id = tp
        return techpacks

    @api.model
    def _m2m_ids(self, commands):
        ids = []
        for command in commands or []:
            if isinstance(command, (list, tuple)):
                if command[0] == Command.SET:
                    ids = list(command[2])
                elif command[0] == Command.LINK:
                    ids.append(command[1])
            elif isinstance(command, int):
                ids.append(command)
        return ids

    def write(self, vals):
        if 'spec_sheet' in vals:
            vals['spec_sheet'] = self._clean_spec(vals['spec_sheet'])
        return super().write(vals)

    @api.model
    def _clean_spec(self, spec):
        """Rows as the spec sheet widget sends them, checked: a key each, numbers as numbers."""
        rows = []
        for row in (spec or {}).get('rows') or []:
            if not (row.get('name') or row.get('code')):
                continue
            values = {}
            for size_id, value in (row.get('values') or {}).items():
                if value in (None, '', False):
                    continue
                try:
                    values[str(size_id)] = round(float(str(value).replace(',', '.')), 2)
                except (TypeError, ValueError):
                    continue
            rows.append({
                'key': row.get('key') or new_key(),
                'code': (row.get('code') or '').strip(),
                'name': (row.get('name') or '').strip(),
                'method': (row.get('method') or '').strip(),
                'tol_minus': self._number(row.get('tol_minus')),
                'tol_plus': self._number(row.get('tol_plus')),
                'grade': self._number(row.get('grade')),
                'critical': bool(row.get('critical')),
                'values': values,
            })
        return {'rows': rows}

    @api.model
    def _number(self, value):
        try:
            return round(float(str(value or 0).replace(',', '.')), 2)
        except (TypeError, ValueError):
            return 0.0

    # ------------------------------------------------------------------ spec sheet API (widget)

    def get_spec_template(self, garment_type_id, size_ids, base_size_id):
        """Rows of a garment type for the spec sheet widget ("Load from garment type")."""
        garment = self.env['tp.garment.type'].browse(garment_type_id)
        sizes = self.env['tp.size'].browse(size_ids)
        base = self.env['tp.size'].browse(base_size_id)
        return self._template_rows(garment, sizes, base)

    def spec_table(self):
        """The spec sheet as a table, for reports and other modules:
        {'sizes': [(id, name)], 'base': id, 'rows': [{..., 'cells': [value or '']}]}"""
        self.ensure_one()
        sizes = self._ordered_sizes()
        rows = []
        for row in (self.spec_sheet or {}).get('rows') or []:
            values = row.get('values') or {}
            rows.append(dict(row, cells=[values.get(sid(size), '') for size in sizes]))
        return {'sizes': [(size.id, size.name) for size in sizes], 'base': self.base_size_id.id, 'rows': rows}

    # ------------------------------------------------------------------ workflow

    def _check_not_superseded(self):
        if self.filtered(lambda t: t.state == 'superseded'):
            raise UserError(self.env._('A superseded revision cannot change. Open the latest revision.'))

    def action_review(self):
        self._check_not_superseded()
        self.write({'state': 'review'})

    def action_send_buyer(self):
        self._check_not_superseded()
        for tp in self:
            if not tp.size_ids or not (tp.spec_sheet or {}).get('rows'):
                raise UserError(self.env._('%s: add the sizes and the spec sheet before sending to the buyer.', tp.display_name))
        self.write({'state': 'sent', 'sent_date': fields.Date.context_today(self)})

    def action_approve(self):
        self._check_not_superseded()
        self.write({'state': 'approved', 'approved_date': fields.Date.context_today(self)})

    def action_production(self):
        self._check_not_superseded()
        for tp in self:
            if tp.state != 'approved':
                raise UserError(self.env._('%s: the buyer has to approve the tech pack before production.', tp.display_name))
        self.write({'state': 'production'})

    def action_cancel(self):
        self._check_not_superseded()
        self.write({'state': 'cancel'})

    def action_draft(self):
        self._check_not_superseded()
        self.write({'state': 'draft'})

    def action_new_revision(self):
        """Copy as the next revision (same tech pack number); this one becomes superseded."""
        self.ensure_one()
        if self.state == 'superseded':
            raise UserError(self.env._('Make the new revision from the latest one.'))
        latest = self.search([('origin_id', '=', (self.origin_id or self).id)], order='revision desc', limit=1)
        new = self.copy({
            'name': self.name,
            'revision': latest.revision + 1,
            'previous_id': self.id,
            'origin_id': (self.origin_id or self).id,
            'product_tmpl_id': self.product_tmpl_id.id,
            'sale_order_ids': [Command.set(self.sale_order_ids.ids)],
            'sent_date': False,
            'approved_date': False,
        })
        self.state = 'superseded'
        new.message_post(body=self.env._('Revision %(rev)s of %(old)s.', rev=new.revision, old=self.display_name))
        return self._open(new)

    def action_create_product(self):
        self.ensure_one()
        if not self.product_tmpl_id:
            self.product_tmpl_id = self.env['product.template'].create({
                'name': ' '.join(filter(None, [self.style_no, self.style_name])),
                'default_code': self.style_no,
                'sale_ok': True,
                'type': 'consu',
                'image_1920': self.image_front,
                'description_sale': self.description,
                'company_id': self.company_id.id,
            })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'product.template',
            'res_id': self.product_tmpl_id.id,
            'views': [[False, 'form']],
        }

    def action_print(self):
        return self.env.ref('techpack_modern.action_report_techpack').report_action(self)

    def action_print_costing(self):
        return self.env.ref('techpack_modern.action_report_cost_sheet').report_action(self)

    def _open(self, records):
        return {
            'type': 'ir.actions.act_window',
            'res_model': records._name,
            'res_id': records.id,
            'views': [[False, 'form']],
        }

    def action_view_samples(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Samples'),
            'res_model': 'tp.sample',
            'views': [[False, 'list'], [False, 'form']],
            'domain': [('techpack_id', '=', self.id)],
            'context': {'default_techpack_id': self.id},
        }

    def action_new_sample(self):
        self.ensure_one()
        done = set(self.sample_ids.filtered(lambda s: s.state in ('approved', 'approved_comments')).mapped('sample_type'))
        order = [key for key, _label in self.env['tp.sample']._fields['sample_type'].selection]
        next_type = next((key for key in order if key not in done), 'pp')
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('New Sample'),
            'res_model': 'tp.sample',
            'views': [[False, 'form']],
            'context': {
                'default_techpack_id': self.id,
                'default_sample_type': next_type,
                'default_size_id': self.base_size_id.id,
                'default_colorway_id': self.colorway_ids[:1].id,
            },
        }

    def action_view_revisions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Revisions'),
            'res_model': 'tp.techpack',
            'views': [[False, 'list'], [False, 'form']],
            'domain': [('origin_id', '=', (self.origin_id or self).id)],
            'context': {'active_test': False},
        }

    def action_view_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Sales Orders'),
            'res_model': 'sale.order',
            'views': [[False, 'list'], [False, 'form']],
            'domain': [('id', 'in', self.sale_order_ids.ids)],
            'context': {'default_partner_id': self.partner_id.id, 'default_techpack_ids': [Command.set([self.id])]},
        }

    @api.model
    def get_page_stats(self):
        """Counts for the sidebar badges."""
        return {
            'development': self.search_count([('state', 'in', ('draft', 'review'))]),
            'sent': self.search_count([('state', '=', 'sent')]),
        }
