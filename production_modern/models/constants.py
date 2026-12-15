"""Garment production floor: store, cutting, (later) sewing, finishing and packing."""

FLOORS = [
    ('fabric_store', 'Fabric Store'),
    ('trims_store', 'Trims Store'),
    ('cutting', 'Cutting'),
    ('sewing', 'Sewing'),
    ('finishing', 'Finishing'),
    ('finished', 'Finished Goods'),
]
# floors holding work in progress (not store stock): material sent there is issued
WIP_FLOORS = ('cutting', 'sewing', 'finishing')
SECTIONS = [
    ('cutting', 'Cutting'),
    ('sewing', 'Sewing'),
    ('finishing', 'Finishing'),
    ('packing', 'Packing'),
]
ROLL_RESULTS = [
    ('pending', 'Not Inspected'),
    ('pass', 'Accepted'),
    ('fail', 'Rejected'),
]
CUTTING_STATES = [
    ('draft', 'Plan'),
    ('laying', 'Laying'),
    ('cut', 'Cut'),
    ('bundled', 'Bundled'),
    ('done', 'Sent to Sewing'),
    ('cancel', 'Cancelled'),
]
BUNDLE_STATES = [
    ('cut', 'In Cutting'),
    ('sewing', 'In Sewing'),
    ('sewn', 'Sewn'),
    ('finishing', 'In Finishing'),
    ('done', 'Finished'),
    ('reject', 'Rejected'),
]
# yards of fabric kept at each end of a lay
LAY_END_ALLOWANCE = 0.05
DEFAULT_BUNDLE_SIZE = 20

# ---------------------------------------------------------------- sewing
OUTPUT_MODES = [
    ('both', 'Scan + manual'),
    ('scan', 'Bundle scan only'),
    ('manual', 'Manual hourly entry only'),
]
PLAN_STATES = [
    ('draft', 'Planned'),
    ('running', 'Running'),
    ('done', 'Done'),
    ('cancel', 'Cancelled'),
]
SCAN_KINDS = [('input', 'Line input'), ('output', 'Line output')]
DEFAULT_WORK_HOURS = 10
DEFAULT_START_HOUR = 8.0

# ---------------------------------------------------------------- finishing & packing
FINISH_PROCESSES = [
    ('receive', 'Received from sewing'),
    ('trim', 'Thread trimming'),
    ('iron', 'Ironing'),
    ('fold', 'Folding'),
    ('poly', 'Polybag'),
]
PACKING_STATES = [
    ('draft', 'Draft'),
    ('packing', 'Packing'),
    ('packed', 'Packed'),
    ('shipped', 'Shipped'),
    ('cancel', 'Cancelled'),
]
CARTON_STATES = [('planned', 'Planned'), ('packed', 'Packed')]
# subcontract (outside processing): what is sent out, the challan's life
SUBCONTRACT_PROCESSES = [
    ('print', 'Printing'),
    ('embroidery', 'Embroidery'),
    ('wash', 'Washing'),
    ('dyeing', 'Garment Dyeing'),
    ('smocking', 'Smocking'),
    ('sewing', 'Sewing'),
    ('finishing', 'Finishing'),
    ('other', 'Other'),
]
SUBCONTRACT_STATES = [
    ('draft', 'Draft'),
    ('sent', 'Sent Out'),
    ('partial', 'Partly Back'),
    ('done', 'Received'),
    ('cancel', 'Cancelled'),
]
