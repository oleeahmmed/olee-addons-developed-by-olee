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
