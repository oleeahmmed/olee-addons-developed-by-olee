"""Measurements of a sample against the spec sheet: for the sample's size, every point of
measure with its spec and tolerance; the sample room enters what it measured and sees at once
what is out of tolerance (the numbers the buyer's fit comments are about)."""
from odoo import api, fields, models
from odoo.exceptions import UserError

from .constants import MEASURE_RESULTS, TNA_SAMPLE_CODES


class TpSampleMeasure(models.Model):
    _name = 'tp.sample.measure'
    _description = 'Sample Measurement'
    _order = 'sample_id, sequence, id'

    sample_id = fields.Many2one('tp.sample', required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    code = fields.Char('Code')
    name = fields.Char('Point of Measure', required=True)
    critical = fields.Boolean('Key')
    spec = fields.Float('Spec', digits=(16, 2))
    tol_minus = fields.Float('Tol. −', digits=(16, 2))
    tol_plus = fields.Float('Tol. +', digits=(16, 2))
    actual = fields.Float('Measured', digits=(16, 2), help='Leave 0 when not measured yet')
    diff = fields.Float('Difference', compute='_compute_result', store=True, digits=(16, 2))
    result = fields.Selection(MEASURE_RESULTS, compute='_compute_result', store=True)

    @api.depends('spec', 'tol_minus', 'tol_plus', 'actual')
    def _compute_result(self):
        for line in self:
            if not line.actual:
                line.diff = 0.0
                line.result = False
                continue
            line.diff = round(line.actual - line.spec, 2)
            inside = -abs(line.tol_minus) - 1e-6 <= line.diff <= abs(line.tol_plus) + 1e-6
            line.result = 'pass' if inside else 'fail'


class TpSample(models.Model):
    _inherit = 'tp.sample'

    measure_ids = fields.One2many('tp.sample.measure', 'sample_id', string='Measurements', copy=False)
    measure_count = fields.Integer('Measured', compute='_compute_measure_counts', store=True)
    measure_fail_count = fields.Integer('Out of Tolerance', compute='_compute_measure_counts', store=True)

    @api.depends('measure_ids.result')
    def _compute_measure_counts(self):
        for sample in self:
            measured = sample.measure_ids.filtered('result')
            sample.measure_count = len(measured)
            sample.measure_fail_count = len(measured.filtered(lambda line: line.result == 'fail'))

    def _spec_measure_commands(self):
        """The spec sheet values of the sample's size as measurement lines."""
        self.ensure_one()
        table = self.techpack_id.spec_table()
        try:
            column = [size_id for size_id, _name in table['sizes']].index(self.size_id.id)
        except ValueError:
            return []
        commands = [fields.Command.clear()]
        for index, row in enumerate(table['rows']):
            spec = row['cells'][column]
            if spec == '':
                continue
            commands.append(fields.Command.create({
                'sequence': index + 1, 'code': row.get('code') or '', 'name': row.get('name') or '',
                'critical': bool(row.get('critical')), 'spec': spec,
                'tol_minus': row.get('tol_minus') or 0.0, 'tol_plus': row.get('tol_plus') or 0.0,
            }))
        return commands

    def action_load_measures(self):
        for sample in self:
            if not sample.size_id:
                raise UserError(self.env._('Choose the size of the sample first.'))
            commands = sample._spec_measure_commands()
            if len(commands) <= 1:
                raise UserError(self.env._('The spec sheet of %s has no measurements for size %s.',
                                           sample.techpack_id.display_name, sample.size_id.name))
            sample.measure_ids = commands
        return True

    @api.model_create_multi
    def create(self, vals_list):
        samples = super().create(vals_list)
        for sample in samples.filtered(lambda s: s.size_id and not s.measure_ids):
            commands = sample._spec_measure_commands()
            if len(commands) > 1:
                sample.measure_ids = commands
        return samples

    # ------------------------------------------------------------------ TNA

    def _tna_code(self):
        self.ensure_one()
        return TNA_SAMPLE_CODES.get(self.sample_type)

    def _decide(self, state):
        result = super()._decide(state)
        if state in ('approved', 'approved_comments'):
            for sample in self:
                sample.techpack_id._tna_done(sample._tna_code(), sample.comment_date)
        return result
