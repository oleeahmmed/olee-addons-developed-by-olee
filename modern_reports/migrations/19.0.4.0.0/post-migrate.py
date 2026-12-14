"""New default look: modern business document (accent bar, soft party cards, hairline rows,
tinted table header, no page frame).

Applied once to existing companies; every option can still be changed in Settings > Invoicing > Modern Reports.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE res_company
           SET mr_table_style = 'rows',
               mr_table_header = 'tint',
               mr_title_style = 'plain',
               mr_frame = FALSE
        """
    )
