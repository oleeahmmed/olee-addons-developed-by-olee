"""Choices of a garment tech pack, as Bangladesh export factories use them."""

STATES = [
    ('draft', 'Development'),
    ('review', 'Internal Review'),
    ('sent', 'Sent to Buyer'),
    ('approved', 'Buyer Approved'),
    ('production', 'In Production'),
    ('superseded', 'Superseded'),
    ('cancel', 'Cancelled'),
]
DEPARTMENTS = [
    ('men', 'Men'),
    ('women', 'Women'),
    ('boys', 'Boys'),
    ('girls', 'Girls'),
    ('kids', 'Kids'),
    ('infant', 'Infant / Baby'),
    ('unisex', 'Unisex'),
]
FABRIC_KINDS = [
    ('knit', 'Knit'),
    ('woven', 'Woven'),
    ('denim', 'Denim'),
    ('sweater', 'Sweater (Flat Knit)'),
]
FITS = [
    ('regular', 'Regular'),
    ('slim', 'Slim'),
    ('relaxed', 'Relaxed'),
    ('oversized', 'Oversized'),
    ('skinny', 'Skinny'),
    ('straight', 'Straight'),
]
WASHES = [
    ('none', 'No Wash'),
    ('normal', 'Normal / Rinse Wash'),
    ('enzyme', 'Enzyme Wash'),
    ('silicone', 'Silicone Wash'),
    ('enzyme_silicone', 'Enzyme + Silicone'),
    ('stone', 'Stone Wash'),
    ('acid', 'Acid Wash'),
    ('bleach', 'Bleach Wash'),
    ('pigment', 'Pigment Dye'),
    ('garment_dye', 'Garment Dye'),
]
SPEC_UNITS = [('cm', 'cm'), ('inch', 'inch')]
BOM_CATEGORIES = [
    ('fabric', 'Fabric'),
    ('trim', 'Sewing Trim'),
    ('thread', 'Thread'),
    ('label', 'Label'),
    ('packing', 'Packing'),
    ('other', 'Other'),
]
CONS_BASIS = [('dozen', 'Per Dozen'), ('pcs', 'Per Piece')]
APPROVAL_STATES = [
    ('pending', 'Pending'),
    ('submitted', 'Submitted'),
    ('approved', 'Approved'),
    ('rejected', 'Rejected'),
]
SECTIONS = [
    ('preparation', 'Preparation'),
    ('front', 'Front'),
    ('back', 'Back'),
    ('collar', 'Collar / Neck'),
    ('placket', 'Placket'),
    ('sleeve', 'Sleeve'),
    ('cuff', 'Cuff'),
    ('pocket', 'Pocket'),
    ('fly', 'Fly / Zipper'),
    ('waistband', 'Waistband'),
    ('hood', 'Hood'),
    ('assembly', 'Assembly'),
    ('hemming', 'Hemming'),
    ('finishing', 'Finishing'),
]
ARTWORK_KINDS = [
    ('print', 'Screen Print'),
    ('digital', 'Digital Print / DTG'),
    ('heat', 'Heat Transfer'),
    ('embroidery', 'Embroidery'),
    ('applique', 'Applique'),
    ('wash', 'Wash Effect'),
    ('label', 'Label'),
    ('hangtag', 'Hangtag'),
    ('other', 'Other'),
]
SAMPLE_TYPES = [
    ('proto', 'Proto Sample'),
    ('fit', 'Fit Sample'),
    ('size_set', 'Size Set Sample'),
    ('sms', 'Salesman Sample (SMS)'),
    ('photo', 'Photo Sample'),
    ('pp', 'Pre-Production (PP) Sample'),
    ('top', 'Top of Production (TOP)'),
    ('shipment', 'Shipment Sample'),
    ('test', 'Test Sample (GPT)'),
]
SAMPLE_STATES = [
    ('plan', 'Planned'),
    ('making', 'In Making'),
    ('sent', 'Sent to Buyer'),
    ('approved', 'Approved'),
    ('approved_comments', 'Approved with Comments'),
    ('rejected', 'Rejected'),
]
FOLDS = [
    ('standard', 'Standard Fold'),
    ('flat', 'Flat Pack'),
    ('hanger', 'On Hanger (GOH)'),
    ('roll', 'Roll Fold'),
    ('half', 'Half Fold'),
]
ASSORTMENTS = [
    ('solid', 'Solid Colour, Solid Size'),
    ('ratio', 'Solid Colour, Size Ratio'),
    ('mixed', 'Mixed Colour & Size'),
]
TNA_STATUS = [
    ('done', 'Done'),
    ('late', 'Late'),
    ('soon', 'Due Soon'),
    ('open', 'Planned'),
]
MEASURE_RESULTS = [('pass', 'In Tolerance'), ('fail', 'Out of Tolerance')]

# what finishes a TNA task by itself (task code → event)
TNA_SAMPLE_CODES = {'fit': 'fit_sample', 'size_set': 'size_set', 'pp': 'pp_sample', 'sms': 'sms_sample'}

# fabric consumption (knit): kg / dozen = length × width × 2 × GSM × 12 ÷ 10,000,000 (cm)
FABRIC_ALLOW_LENGTH = 6.0   # cm: hem, shoulder seam and shrinkage on body + sleeve length
FABRIC_ALLOW_WIDTH = 4.0    # cm: side seams on half chest

# ---------------------------------------------------------------- garment ERP layer
ITEM_TYPES = [
    ('finished', 'Finished Garment'),
    ('fabric', 'Fabric'),
    ('yarn', 'Yarn'),
    ('trims', 'Trims'),
    ('accessories', 'Accessories'),
    ('packing', 'Packing Material'),
    ('chemical', 'Dyes & Chemicals'),
    ('spare', 'Machine Spare'),
    ('service', 'Service (Knit / Dye / Print)'),
]
# tech pack BOM category → item type of its material product
BOM_ITEM_TYPE = {
    'fabric': 'fabric',
    'trim': 'trims',
    'thread': 'trims',
    'label': 'trims',
    'packing': 'packing',
    'other': 'accessories',
}
YARN_TYPES = [
    ('combed', 'Combed Cotton'),
    ('carded', 'Carded Cotton'),
    ('cvc', 'CVC'),
    ('pc', 'PC'),
    ('polyester', 'Polyester'),
    ('viscose', 'Viscose'),
    ('melange', 'Melange'),
    ('slub', 'Slub'),
    ('spandex', 'Spandex / Lycra'),
    ('other', 'Other'),
]
TRIM_TYPES = [
    ('button', 'Button'),
    ('zipper', 'Zipper'),
    ('label', 'Label'),
    ('hangtag', 'Hangtag'),
    ('thread', 'Sewing Thread'),
    ('elastic', 'Elastic'),
    ('drawcord', 'Drawcord'),
    ('interlining', 'Interlining'),
    ('rivet', 'Rivet / Snap'),
    ('tape', 'Tape'),
    ('polybag', 'Polybag'),
    ('carton', 'Carton'),
    ('sticker', 'Sticker / Barcode'),
    ('other', 'Other'),
]
PARTNER_ROLES = [
    ('buyer', 'Buyer'),
    ('buying_house', 'Buying House'),
    ('agent', 'Agent'),
    ('supplier', 'Supplier'),
    ('subcontractor', 'Subcontractor'),
    ('forwarder', 'Freight Forwarder'),
    ('cnf', 'C&F Agent'),
    ('bank', 'Bank'),
    ('other', 'Other'),
]
PAYMENT_MODES = [
    ('lc_sight', 'LC at Sight'),
    ('lc_usance', 'LC Usance'),
    ('tt_advance', 'TT in Advance'),
    ('tt', 'TT after Shipment'),
    ('da', 'DA (Documents against Acceptance)'),
    ('dp', 'DP (Documents against Payment)'),
    ('contract', 'Sales Contract'),
]
SUPPLY_CATEGORIES = [
    ('fabric', 'Fabric'),
    ('yarn', 'Yarn'),
    ('trims', 'Trims & Accessories'),
    ('packing', 'Packing'),
    ('chemical', 'Dyes & Chemicals'),
    ('knitting', 'Knitting'),
    ('dyeing', 'Dyeing & Finishing'),
    ('aop', 'All-over Print'),
    ('printing', 'Printing'),
    ('embroidery', 'Embroidery'),
    ('washing', 'Washing'),
    ('other', 'Other'),
]
SHIP_MODES = [
    ('sea', 'Sea'),
    ('air', 'Air'),
    ('sea_air', 'Sea-Air'),
    ('road', 'Road'),
]
BOOKING_TYPES = [
    ('fabric', 'Fabric'),
    ('trims', 'Trims & Accessories'),
    ('yarn', 'Yarn'),
    ('service', 'Service (Subcontract)'),
]
BOOKING_KINDS = [
    ('main', 'Main'),
    ('short', 'Short'),
    ('sample', 'Sample'),
]
SERVICE_KINDS = [
    ('knitting', 'Knitting'),
    ('dyeing', 'Dyeing & Finishing'),
    ('aop', 'All-over Print (AOP)'),
    ('printing', 'Printing'),
    ('embroidery', 'Embroidery'),
    ('washing', 'Washing'),
]
# yarn → fabric: knitting, dyeing and finishing lose about this much
DEFAULT_PROCESS_LOSS = 10.0
