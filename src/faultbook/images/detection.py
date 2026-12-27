from collections import Counter

from faultbook.images.matching import match_boxes
from faultbook.images.models import BoxAssessment, Detection, DetectionReport, DetectionRule
from faultbook.review.models import Label
from faultbook.stats.scoring import Observation, Sample


def assess_image(detection: Detection, rule: DetectionRule, *, available: bool) -> BoxAssessment:
    if not available:
        return BoxAssessment(status="missing", reason="The original image is missing.")
    if detection.completion != "completed":
        return BoxAssessment(
            status="missing",
            reason={
                "skipped": "The detector skipped this image.",
                "failed": "The detector failed on this image.",
                "unknown": "No record confirms the detector finished this image.",
            }[detection.completion],
        )
    boxes = detection.references + detection.predictions
    if any(box.name is None for box in boxes):
        return BoxAssessment(status="unsupported", reason="The class mapping is unclear.")
    refs = [b for b in detection.references if b.category_id == rule.category]
    if any(b.crowd or b.disputed for b in refs):
        return BoxAssessment(
            status="unsupported", reason="A reference is disputed or marks a crowd."
        )
    candidates = [b for b in detection.predictions if b.category_id == rule.category]
    if any(b.score is None for b in candidates):
        return BoxAssessment(status="unsupported", reason="A prediction is missing its confidence.")
    preds = [b for b in candidates if b.score is not None and b.score >= rule.confidence]
    if not refs:
        return BoxAssessment(
            status="no_reference",
            reason="No reference objects of this class.",
            extra=[b.id for b in preds],
        )
    matches = match_boxes(refs, preds)
    missed = sorted({b.id for b in refs} - {m.reference for m in matches})
    extra = sorted({b.id for b in preds} - {m.prediction for m in matches})
    reason = "Every reference has a match."
    if missed:
        reason = (
            "The reference has no match."
            if len(refs) == 1
            else (f"{len(missed)} of {len(refs)} references unmatched.")
        )
    return BoxAssessment(
        status="fail" if missed else "pass",
        reason=reason,
        matches=matches,
        missed=missed,
        extra=extra,
    )


def compare_labels(checks: dict[str, BoxAssessment], labels: dict[str, Label]) -> DetectionReport:
    excluded: Counter[str] = Counter()
    pairs: list[Observation] = []
    for key, check in checks.items():
        if check.status not in ("pass", "fail"):
            excluded[check.status] += 1
        elif labels[key].value == "Defer":
            excluded["deferred"] += 1
        else:
            human = "fail" if labels[key].value == "Fail" else "pass"
            pairs.append(Observation(key, human, check.status))
    sample = Sample(tuple(pairs), selection="batch")
    calibration = sample.calibration
    return DetectionReport(
        missed_images=sample.raw,
        misses=calibration.sensitivity.complement(),
        false_alarms=calibration.specificity.complement(),
        deferred=excluded["deferred"],
        unsupported=excluded["unsupported"],
        no_reference=excluded["no_reference"],
        missing=excluded["missing"],
        extra_boxes=sum(len(check.extra) for check in checks.values()),
    )
