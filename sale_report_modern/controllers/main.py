import io
import json
import re

import xlsxwriter

from odoo import http
from odoo.http import content_disposition, request


class SaleReportModernController(http.Controller):

    @http.route('/sale_report_modern/xlsx', type='http', auth='user', methods=['POST'])
    def export_xlsx(self, data, **kwargs):
        params = json.loads(data)
        context = dict(request.env.context)
        if params.get('company_ids'):
            allowed = [cid for cid in params['company_ids'] if cid in request.env.user.company_ids.ids]
            if allowed:
                context['allowed_company_ids'] = allowed
        report_model = request.env['sale.report.modern'].with_context(context)
        if context.get('allowed_company_ids'):
            report_model = report_model.with_company(context['allowed_company_ids'][0])
        report = report_model.get_report(params.get('kind'), params.get('mode'), params.get('filters') or {})
        content = self._workbook(report)
        name = re.sub(r'[^\w\- ]+', '', report['title']).strip() or 'Sales Report'
        return request.make_response(content, headers=[
            ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
            ('Content-Disposition', content_disposition(f"{name} - {report['period']}.xlsx")),
        ])

    def _workbook(self, report):
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet_name = re.sub(r'[\\/*?:\[\]]', '', report['title']).strip()[:31] or 'Report'
        sheet = book.add_worksheet(sheet_name)
        digits = report['currency']['digits']
        money_fmt = '#,##0.' + '0' * digits if digits else '#,##0'
        title = book.add_format({'bold': True, 'font_size': 14})
        muted = book.add_format({'font_color': '#6b7280'})
        head = book.add_format({'bold': True, 'bg_color': '#f4f4f5', 'bottom': 1, 'border_color': '#d4d4d8'})
        head_num = book.add_format({'bold': True, 'bg_color': '#f4f4f5', 'bottom': 1, 'border_color': '#d4d4d8', 'align': 'right'})
        formats = {
            'money': book.add_format({'num_format': money_fmt}),
            'qty': book.add_format({'num_format': '#,##0.##'}),
            'count': book.add_format({'num_format': '0'}),
            'percent': book.add_format({'num_format': '0.00'}),
            'rate': book.add_format({'num_format': '0.0"%"'}),
            'share': book.add_format({'num_format': '0.0"%"'}),
        }
        total_formats = {
            key: book.add_format({'bold': True, 'top': 1, 'num_format': fmt.num_format})
            for key, fmt in formats.items()
        }
        total_text = book.add_format({'bold': True, 'top': 1})

        sheet.write(0, 0, report['title'], title)
        sheet.write(1, 0, f"{report['company']} · {report['period']} · {report['currency']['name']}", muted)
        columns = report['columns']
        numeric = {'money', 'qty', 'count', 'percent', 'rate', 'share'}
        for col, column in enumerate(columns):
            sheet.write(3, col, column['label'], head_num if column['type'] in numeric else head)
            width = max(len(column['label']), 10)
            if column['type'] in ('link', 'text') and column['key'] in ('product', 'partner', 'group', 'ref'):
                width = 32
            sheet.set_column(col, col, width + 2)
        row_no = 4
        for row in report['rows']:
            for col, column in enumerate(columns):
                value = row.get(column['key'])
                if column['type'] in formats:
                    sheet.write_number(row_no, col, value or 0, formats[column['type']])
                else:
                    sheet.write(row_no, col, value or '')
            row_no += 1
        totals = report['totals']
        sheet.write(row_no, 0, 'Total', total_text)
        for col, column in enumerate(columns[1:], start=1):
            if column['key'] in totals:
                sheet.write_number(row_no, col, totals[column['key']], total_formats.get(column['type'], total_text))
            else:
                sheet.write(row_no, col, '', total_text)
        sheet.freeze_panes(4, 0)
        sheet.autofilter(3, 0, max(row_no - 1, 3), len(columns) - 1)
        book.close()
        return output.getvalue()
