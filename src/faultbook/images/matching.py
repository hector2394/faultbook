from fractions import Fraction

from faultbook.images.models import Box, BoxMatch

MIN_IOU = Fraction(1, 2)
_ZERO = Fraction(0)
type Rectangle = tuple[Fraction, Fraction, Fraction, Fraction, Fraction]


def _rectangle(box: Box) -> Rectangle:
    # Preserve decimal edges, especially an overlap exactly on the cutoff.
    x, y, width, height = (Fraction(str(value)) for value in box.bbox)
    return x, y, x + width, y + height, width * height


def _overlap(a: Rectangle, b: Rectangle) -> Fraction:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return _ZERO
    intersection = width * height
    return intersection / (a[4] + b[4] - intersection)


def match_boxes(references: list[Box], predictions: list[Box]) -> list[BoxMatch]:
    if not references or not predictions:
        return []
    refs = sorted(references, key=lambda box: box.id)
    preds = sorted(predictions, key=lambda box: box.id)
    rectangles = [_rectangle(box) for box in preds]
    scores = [[_overlap(r, p) for p in rectangles] for r in map(_rectangle, refs)]
    # One more eligible match outweighs every possible improvement in total IoU.
    bonus = len(refs) + 1
    padding = [_ZERO] * max(0, len(refs) - len(preds))
    costs = [
        [-bonus - value if value >= MIN_IOU else _ZERO for value in row] + padding for row in scores
    ]
    return [
        BoxMatch(reference=refs[i].id, prediction=preds[j].id, iou=float(scores[i][j]))
        for i, j in enumerate(_assignment(costs))
        if j < len(preds) and scores[i][j] >= MIN_IOU
    ]


def _assignment(costs: list[list[Fraction]]) -> list[int]:
    """Rectangular Hungarian assignment. Visit boxes in ID order."""
    rows, columns = len(costs), len(costs[0])
    row_price = [_ZERO] * (rows + 1)
    column_price = [_ZERO] * (columns + 1)
    owner = [0] * (columns + 1)
    previous = [0] * (columns + 1)
    for row in range(1, rows + 1):
        # Column zero starts the alternating path at the new row.
        owner[0] = row
        column = 0
        used: set[int] = set()
        distance = [_ZERO] * (columns + 1)
        while owner[column]:
            used.add(column)
            i = owner[column]
            next_column = 0
            for j in range(1, columns + 1):
                if j in used:
                    continue
                reduced = costs[i - 1][j - 1] - row_price[i] - column_price[j]
                if not column or reduced < distance[j]:
                    distance[j] = reduced
                    previous[j] = column
                # Prefer a free column on ties to avoid revisiting identical boxes.
                if (
                    not next_column
                    or distance[j] < distance[next_column]
                    or (
                        owner[next_column] and not owner[j] and distance[j] == distance[next_column]
                    )
                ):
                    next_column = j
            delta = distance[next_column]
            for j in range(columns + 1):
                if j in used:
                    row_price[owner[j]] += delta
                    column_price[j] -= delta
                else:
                    distance[j] -= delta
            column = next_column
        while column:
            parent = previous[column]
            owner[column] = owner[parent]
            column = parent
    assigned = [0] * rows
    for j, i in enumerate(owner[1:]):
        if i:
            assigned[i - 1] = j
    return assigned
