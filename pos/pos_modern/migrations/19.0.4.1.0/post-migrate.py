"""19.0.4.1.0: "Normal bill" (a boolean) became the "Bill design" choice.

Shops that printed the A4 normal bill keep it: their design becomes "invoice" on A4.
"""


def migrate(cr, version):
    cr.execute("""
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 'pos_config' AND column_name = 'pm_normal_bill'
    """)
    if cr.fetchone():
        cr.execute("""
            UPDATE pos_config
               SET pm_receipt_design = 'invoice', pm_invoice_paper = 'a4'
             WHERE pm_normal_bill
        """)
