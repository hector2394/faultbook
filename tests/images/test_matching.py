from fractions import Fraction
from itertools import product
from random import Random

from faultbook.images.matching import match_boxes
from faultbook.images.models import Box


def box(key: int, x: float, y: float = 0, width: float = 10, height: float = 10) -> Box:
    return Box(id=key, category_id=1, name="boat", bbox=(x, y, width, height))


def test_a_local_best_choice_can_leave_a_matchable_object_unmatched() -> None:
    references = [box(1, 10), box(2, 14)]
    predictions = [box(3, 11), box(4, 9)]
    matches = match_boxes(references, predictions)
    assert {(pair.reference, pair.prediction) for pair in matches} == {(1, 4), (2, 3)}


def test_inclusive_threshold_and_subpixel_coordinates() -> None:
    # The second rectangle occupies exactly the right half of the first.
    for scale in [1, 0.1, 0.001]:
        reference = box(1, scale, width=2 * scale)
        prediction = box(2, 2 * scale, width=scale)
        (pair,) = match_boxes([reference], [prediction])
        assert pair.iou == 0.5
        assert not match_boxes([reference], [box(3, 2 * scale, width=0.99999 * scale)])


def test_ties_use_box_ids_even_when_rows_are_reordered() -> None:
    references = [box(2, 1), box(1, 1)]
    predictions = [box(4, 1), box(3, 1), box(5, 1)]
    for left, right in product([references, references[::-1]], [predictions, predictions[::-1]]):
        matches = match_boxes(left, right)
        assert [(pair.reference, pair.prediction) for pair in matches] == [(1, 3), (2, 4)]


def test_small_assignments_match_exhaustive_search() -> None:
    rng = Random(107)
    for _ in range(160):
        # Independent oracle for integer boxes of equal height and width.
        ref = [rng.randrange(8) for _ in range(rng.randrange(5))]
        pred = [rng.randrange(8) for _ in range(rng.randrange(5))]
        overlaps = {
            (i, j): Fraction(10 - abs(x - y), 10 + abs(x - y))
            for i, x in enumerate(ref)
            for j, y in enumerate(pred)
            if 3 * abs(x - y) <= 10
        }
        best = (0, Fraction(0))
        for choices in product(range(-1, len(pred)), repeat=len(ref)):
            used = [(i, j) for i, j in enumerate(choices) if j != -1]
            if len(set(j for _, j in used)) == len(used) and all(k in overlaps for k in used):
                best = max(best, (len(used), sum((overlaps[k] for k in used), Fraction(0))))
        matches = match_boxes(
            [box(i, x) for i, x in enumerate(ref)], [box(j, y) for j, y in enumerate(pred)]
        )
        assert (
            len({m.reference for m in matches})
            == len({m.prediction for m in matches})
            == len(matches)
        )
        actual = sum((overlaps[m.reference, m.prediction] for m in matches), Fraction(0))
        assert (len(matches), actual) == best
