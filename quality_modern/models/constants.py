"""The garment quality flow, order to shipment.

Step 1 is the order's Quality Plan (the buyer's requirements and standard); steps 2-9 are the
inspections made against it, in the order the goods move through the factory.
"""

STAGES = [
    ('incoming', 'Incoming (Fabric & Trims)'),
    ('fabric', 'Fabric Inspection & Testing'),
    ('cutting', 'Cutting'),
    ('inline', 'Sewing Inline'),
    ('endline', 'End-line'),
    ('finishing', 'Finishing'),
    ('final', 'Final Inspection (AQL)'),
    ('packing', 'Packing & Shipment'),
]
STAGE_LABELS = dict(STAGES)
FLOW_STAGES_ORDER = [stage for stage, _label in STAGES]
# step number in the flow (1 is the Quality Plan itself)
STAGE_STEP = {stage: index + 2 for index, (stage, _label) in enumerate(STAGES)}
# reference prefix of each stage's inspections (sequence code: qm.inspection.<stage>)
STAGE_PREFIX = {
    'incoming': 'INC', 'fabric': 'FAB', 'cutting': 'CUT', 'inline': 'INL',
    'endline': 'ENL', 'finishing': 'FIN', 'final': 'AQL', 'packing': 'PKG',
}
# stages judged on an AQL sample (ISO 2859-1)
AQL_STAGES = ('incoming', 'final')
# stages judged on DHU (defects per hundred units) against a target
DHU_STAGES = ('inline', 'endline', 'finishing')
# stages on the production floor (sewing line / section, manufacturing order)
FLOOR_STAGES = ('cutting', 'inline', 'endline', 'finishing')
# stages whose goods come in on a receipt (supplier / mill)
RECEIPT_STAGES = ('incoming', 'fabric')
# stages that measure the garment against the plan's measurement chart
MEASURE_STAGES = ('cutting', 'finishing', 'final')

# the 9 steps as the factory says them (flow tracker, overview, reports)
FLOW_STEPS = [
    ('plan', 'Buyer Requirement & Quality Standard', 'Requirements', 'fa-file-text-o'),
    ('incoming', 'Fabric & Accessories Incoming Inspection', 'Incoming', 'fa-sign-in'),
    ('fabric', 'Fabric Inspection & Testing', 'Fabric', 'fa-th'),
    ('cutting', 'Cutting Quality Inspection', 'Cutting', 'fa-scissors'),
    ('inline', 'Sewing Inline Quality', 'Inline', 'fa-random'),
    ('endline', 'End-line Quality Inspection', 'End-line', 'fa-flag-checkered'),
    ('finishing', 'Finishing Quality Inspection', 'Finishing', 'fa-magic'),
    ('final', 'Final Inspection (AQL)', 'Final AQL', 'fa-search'),
    ('packing', 'Packing & Shipment Quality', 'Packing', 'fa-archive'),
]

SEVERITIES = [('critical', 'Critical'), ('major', 'Major'), ('minor', 'Minor')]
DEFECT_AREAS = [
    ('fabric', 'Fabric'),
    ('cutting', 'Cutting'),
    ('sewing', 'Sewing / Workmanship'),
    ('measurement', 'Measurement'),
    ('print', 'Print / Embroidery'),
    ('wash', 'Washing / Dyeing'),
    ('finishing', 'Finishing / Ironing'),
    ('accessories', 'Trims & Accessories'),
    ('packing', 'Packing & Labelling'),
    ('other', 'Other'),
]
RESULTS = [('pending', 'Pending'), ('pass', 'Passed'), ('fail', 'Failed')]
LEVELS = [('I', 'I'), ('II', 'II'), ('III', 'III')]

TLS_COLORS = [('green', 'Green'), ('yellow', 'Yellow'), ('red', 'Red')]
TLS_ACTIONS = [
    ('none', 'No action yet'),
    ('counsel', 'Counselled'),
    ('train', 'Retrained'),
    ('machine', 'Machine repaired / adjusted'),
    ('method', 'Method / attachment changed'),
    ('replace', 'Operator changed'),
]
HOURS = [(str(n), 'Hour %s' % n) for n in range(1, 13)] + [('ot%s' % n, 'OT %s' % n) for n in range(1, 5)]
