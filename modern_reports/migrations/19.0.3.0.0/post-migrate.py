"""New default look (ruled boxes, ink-blue accent, plain title, solid table header).

Applied once to existing companies; every option can still be changed in Settings > Invoicing > Modern Reports.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE res_company
           SET mr_color_source = 'custom',
               mr_accent_color = '#1F3A5F',
               mr_table_style = 'grid',
               mr_table_header = 'solid',
               mr_title_style = 'plain',
               mr_frame = TRUE
        """
    )
