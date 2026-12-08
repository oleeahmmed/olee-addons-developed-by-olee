from odoo import api, models


class ReportFloorOrderTracking(models.AbstractModel):
    _name = 'report.mrp_modern.report_order_tracking'
    _description = 'Order Tracking (floor)'

    @api.model
    def _get_report_values(self, docids, data=None):
        orders = self.env['sale.order'].browse(docids)
        Production = self.env['mrp.production'].sudo()
        return {
            'doc_ids': docids,
            'doc_model': 'sale.order',
            'docs': orders,
            'reports': [Production._floor_order_tracking(order.sudo()) for order in orders],
            'fmt': Production._floor_fmt,
        }


class ReportFloorProductionTracking(models.AbstractModel):
    _name = 'report.mrp_modern.report_production_tracking'
    _description = 'Production Tracking (floor)'

    @api.model
    def _get_report_values(self, docids, data=None):
        productions = self.env['mrp.production'].browse(docids)
        return {
            'doc_ids': docids,
            'doc_model': 'mrp.production',
            'docs': productions,
            'reports': [production.sudo()._floor_production_tracking() for production in productions],
            'fmt': self.env['mrp.production']._floor_fmt,
        }
