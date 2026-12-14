"""ISO 2859-1 (ANSI/ASQ Z1.4) single sampling plans, normal inspection.

Garment inspections (inline, end-line, pre-final, final / pre-shipment) pick a sample size
from the lot size and the inspection level (Table 1: code letter, Table 2-A: sample size),
then accept or reject the lot with the Ac / Re numbers of each AQL (critical, major, minor).

Table 2-A is constant along its diagonals: one code letter down and one AQL step left keeps
the same Ac / Re. Along a diagonal the plans are 0/1, ↓, 1/2, 2/3, 3/4, 5/6, 7/8, 10/11,
14/15, 21/22, then ↑. Arrows are followed to the first plan below (↓) or above (↑), as in
the standard; that plan's Ac / Re apply.
"""

LETTERS = 'ABCDEFGHJKLMNPQR'
SAMPLE_SIZES = {
    'A': 2, 'B': 3, 'C': 5, 'D': 8, 'E': 13, 'F': 20, 'G': 32, 'H': 50,
    'J': 80, 'K': 125, 'L': 200, 'M': 315, 'N': 500, 'P': 800, 'Q': 1250, 'R': 2000,
}
# (upper lot size, letter for level I, II, III)
LOT_BANDS = [
    (8, 'A', 'A', 'B'), (15, 'A', 'B', 'C'), (25, 'B', 'C', 'D'), (50, 'C', 'D', 'E'),
    (90, 'C', 'E', 'F'), (150, 'D', 'F', 'G'), (280, 'E', 'G', 'H'), (500, 'F', 'H', 'J'),
    (1200, 'G', 'J', 'K'), (3200, 'H', 'K', 'L'), (10000, 'J', 'L', 'M'), (35000, 'K', 'M', 'N'),
    (150000, 'L', 'N', 'P'), (500000, 'M', 'P', 'Q'), (float('inf'), 'N', 'Q', 'R'),
]
LEVELS = {'I': 1, 'II': 2, 'III': 3}
# AQL values of Table 2-A (percent nonconforming), as selection keys
AQL_VALUES = ['0.010', '0.015', '0.025', '0.040', '0.065', '0.10', '0.15', '0.25', '0.40',
              '0.65', '1.0', '1.5', '2.5', '4.0', '6.5', '10']
AQL_SELECTION = [('0', 'Not allowed (0)')] + [(value, value) for value in AQL_VALUES]
# plans along a diagonal, starting at the 0/1 diagonal (letter index + AQL index == 15)
FIRST_PLAN_DIAGONAL = 15
DIAGONAL_PLANS = [(0, 1), None, (1, 2), (2, 3), (3, 4), (5, 6), (7, 8), (10, 11), (14, 15), (21, 22)]


def code_letter(lot_size, level='II'):
    lot_size = max(int(lot_size or 0), 2)
    column = LEVELS.get(level, 2)
    for band in LOT_BANDS:
        if lot_size <= band[0]:
            return band[column]
    return LOT_BANDS[-1][column]


def _cell(letter_index, aql_index):
    """Ac / Re of one cell, or 'down' / 'up' for an arrow."""
    step = letter_index + aql_index - FIRST_PLAN_DIAGONAL
    if step < 0 or step == 1:
        return 'down'
    if step >= len(DIAGONAL_PLANS):
        return 'up'
    return DIAGONAL_PLANS[step]


def plan(letter, aql):
    """(sample size, Ac, Re) of `aql` for code `letter`, following the arrows.

    AQL '0' (critical defects in most buyer manuals) accepts nothing: Ac 0, Re 1 on the
    code letter's own sample.
    """
    index = LETTERS.index(letter)
    if not aql or aql == '0':
        return SAMPLE_SIZES[letter], 0, 1
    aql_index = AQL_VALUES.index(aql)
    while True:
        cell = _cell(index, aql_index)
        if cell == 'down':
            if index == len(LETTERS) - 1:
                return SAMPLE_SIZES[LETTERS[index]], 0, 1
            index += 1
        elif cell == 'up':
            if index == 0:
                return SAMPLE_SIZES[LETTERS[index]], 0, 1
            index -= 1
        else:
            return SAMPLE_SIZES[LETTERS[index]], cell[0], cell[1]


def sampling(lot_size, level, aqls):
    """Sample size of the lot and {severity: (Ac, Re)}.

    One sample is drawn (the code letter's), as garment buyers and third-party inspectors do;
    each severity is judged with the Ac / Re of its own AQL. A sample larger than the lot means
    100 % inspection.
    """
    letter = code_letter(lot_size, level)
    sample = SAMPLE_SIZES[letter]
    if lot_size and sample > lot_size:
        sample = int(lot_size)
    limits = {}
    for severity, aql in aqls.items():
        _size, accept, reject = plan(letter, aql)
        limits[severity] = (accept, reject)
    return letter, sample, limits
