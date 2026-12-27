import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from faultbook.ingest.project import Project
from tests.api.test_ingest import client
from tests.images.test_review import URL, decision, picture

CONFIG = {"source": "boats", "run": "det-1", "category": "1", "confidence": "0.5"}
CATEGORIES = [{"id": 1, "name": "boat"}, {"id": 2, "name": "raft"}]


def scene(index: int) -> dict[str, Any]:
    return {"id": index, "file_name": f"{index}.png", "width": 56, "height": 32}


def box(index: int, **updates: object) -> dict[str, Any]:
    return {"id": index, "image_id": index, "bbox": [10, 5, 10, 10], "category_id": 1, **updates}


def record(index: int, status: str = "completed", run: str = "det-1") -> dict[str, Any]:
    return {"image_id": index, "status": status, "run_id": run}


def submit(
    ui: TestClient,
    images: list[dict[str, Any]],
    refs: list[dict[str, Any]],
    predictions: list[dict[str, Any]] | None,
    completion: list[dict[str, Any]] | None,
    *,
    config: dict[str, str] = CONFIG,
    colors: tuple[str, ...] = ("red",),
    categories: list[dict[str, Any]] = CATEGORIES,
) -> Response:
    truth = {"images": images, "annotations": refs, "categories": categories}
    files = [("references", ("references.json", json.dumps(truth).encode()))]
    if predictions is not None:
        files.append(("predictions", ("predictions.json", json.dumps(predictions).encode())))
    if completion is not None:
        files.append(("completion", ("completion.json", json.dumps(completion).encode())))
    files.extend(("images", (f"{i}.png", picture(color))) for i, color in enumerate(colors, 1))
    return ui.post(URL + "/detection", data=config, files=files)


def label(ui: TestClient, state: dict[str, Any], index: int, value: str) -> dict[str, Any]:
    path = URL + "/" + state["batch"]["id"]
    payload = decision(
        state,
        value,
        execution=state["items"][index]["id"],
        note="Missing boat." if value == "Fail" else "",
    )
    return ui.post(path, json=payload).raise_for_status().json()


def reveal(ui: TestClient, state: dict[str, Any]) -> Response:
    return ui.post(
        URL + "/" + state["batch"]["id"], json={"kind": "reveal", "version": state["version"]}
    )


def test_finished_empty_is_a_miss_but_skipped_failed_unknown_and_missing_images_are_not(
    tmp_path: Path,
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        data = (
            submit(
                ui,
                [scene(i) for i in range(1, 6)],
                [box(i) for i in range(1, 6)],
                [],
                [record(1), record(2, "skipped"), record(3, "failed"), record(5)],
                colors=("red", "green", "blue", "white"),
            )
            .raise_for_status()
            .json()
        )
        assert data["report"] is None
        assert all(item["assessment"] is None for item in data["items"])
        assert reveal(ui, data).status_code == 409
        path = URL + "/" + data["batch"]["id"]
        for item in data["items"][1:]:
            bad = decision(data, "Pass", execution=item["id"])
            assert ui.post(path, json=bad).status_code == 409
        data = label(ui, data, 0, "Fail")
        locked = reveal(ui, data).raise_for_status().json()
        assert locked["report"]["missed_images"] == {"count": 1, "total": 1}
        assert locked["report"]["missing"] == 4
        assert locked["items"][0]["assessment"]["missed"] == [1]
        assert [item["detection"]["completion"] for item in locked["items"]] == [
            "completed",
            "skipped",
            "failed",
            "unknown",
            "completed",
        ]
        assert ui.post(path, json=decision(locked, "Pass", reason="saw verdict")).status_code == 409
    with client(Project("trial", home=tmp_path)) as ui:
        assert ui.get(path).json() == locked


def test_one_frozen_result_drives_boxes_and_human_comparison(tmp_path: Path) -> None:
    refs = [box(1), box(1, id=4, bbox=[14, 5, 10, 10]), box(2), box(3)]
    predictions = [
        box(1, id=10, score=0.9, bbox=[11, 5, 10, 10]),
        box(1, id=11, score=0.5, bbox=[9, 5, 10, 10]),
        box(1, id=13, score=0.6, bbox=[9, 5, 10, 10]),
        box(2, score=0.49),
        box(2, id=12, score=1, category_id=2),
    ]
    with client(Project("trial", home=tmp_path)) as ui:
        data = (
            submit(
                ui,
                [scene(i) for i in (1, 2, 3)],
                refs,
                predictions,
                [record(i) for i in (1, 2, 3)],
                colors=("red", "blue", "green"),
            )
            .raise_for_status()
            .json()
        )
        for index, value in enumerate(("Fail", "Pass", "Defer")):
            data = label(ui, data, index, value)
        assert data["report"] is None
        results = reveal(ui, data).raise_for_status().json()
        report = results["report"]
        assert report["missed_images"] == {"count": 1, "total": 2}
        assert report["deferred"] == 1
        assert report["misses"] == {"count": 1, "total": 1}
        assert report["false_alarms"] == {"count": 1, "total": 1}
        first, second, _ = [i["assessment"] for i in results["items"]]
        assert [(m["reference"], m["prediction"]) for m in first["matches"]] == [(1, 11), (4, 10)]
        assert first["extra"] == [13] and not first["missed"]
        assert second["missed"] == [2] and not second["matches"]


def test_unsupported_references_and_empty_truth_stay_out_of_the_rate(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        data = (
            submit(
                ui,
                [scene(i) for i in range(1, 5)],
                [box(1, iscrowd=1), box(2, disputed=True), box(3, category_id=89)],
                [box(4, score=0.9)],
                [record(i) for i in range(1, 5)],
                colors=("white", "blue", "green", "red"),
            )
            .raise_for_status()
            .json()
        )
        results = reveal(ui, data).raise_for_status().json()
        assert results["report"]["missed_images"] == {"count": 0, "total": 0}
        assert ui.get(URL).json()[0]["compared"] == 0
        assert results["report"]["no_reference"] == 1
        assert results["report"]["unsupported"] == 3
        assert results["items"][3]["assessment"]["extra"] == [4]


@pytest.mark.parametrize(
    "bad",
    [
        {"predictions": None},
        {"predictions": [box(1, score=1.1)]},
        {"predictions": [box(1, score=0.9, run_id="different")]},
        {"predictions": [box(1, score=0.9), box(1, score=0.2)]},
        {"predictions": [box(2, score=0.9)]},
        {"refs": [box(1, bbox=[True, 4, 8, 7])]},
        {"refs": [box(1, bbox=[-1, 4, 8, 7])]},
        {"refs": [box(1, bbox=[10, 4, 0, 7])]},
        {"refs": [box(1, bbox=[10, 4, 47, 7])]},
        {"refs": [box(1, bbox=[1, 25.1, 10, 7])]},
        {"refs": [box(1, bbox=[1, 4, 10, float("nan")])]},
        {"refs": [box(1), box(1)]},
        {"completion": [record(1), record(1, "failed")]},
        {"completion": [record(1, run="other")]},
        {"images": [dict(scene(1), width=100)]},
        {"images": [scene(1), scene(1)]},
        {"images": [dict(scene(1), file_name="../1.png")]},
        {"categories": [CATEGORIES[0], CATEGORIES[0]]},
        {"config": {**CONFIG, "category": "17"}},
        {"config": {**CONFIG, "confidence": "nan"}},
        {"completion": [record(1, "skipped")], "predictions": [box(1, score=0.8)]},
    ],
)
def test_invalid_detection_files_fail_atomically(tmp_path: Path, bad: dict[str, Any]) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        good: dict[str, Any] = dict(
            images=[scene(1)], refs=[box(1)], predictions=[], completion=[record(1)]
        )
        response = submit(ui, **{**good, **bad})
        assert response.status_code in (409, 422)
        assert not ui.get(URL).json()


def test_validation_needs_a_reviewed_rule_new_images_and_same_classes(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        dev = submit(ui, [scene(1)], [box(1)], [], [record(1)]).raise_for_status().json()
        config = {**CONFIG, "run": "verification", "frozen_from": dev["batch"]["id"]}

        def verify(
            options: dict[str, str] = config,
            *,
            color: str = "blue",
            categories: list[dict[str, Any]] = CATEGORIES,
            image: int = 2,
        ) -> Response:
            return submit(
                ui,
                [dict(scene(image), file_name="1.png")],
                [box(image)],
                [box(image, score=0.91)],
                [record(image, run="verification")],
                config=options,
                colors=(color,),
                categories=categories,
            )

        assert verify().status_code == 409
        dev = reveal(ui, label(ui, dev, 0, "Fail")).raise_for_status().json()
        assert verify({**config, "confidence": "0.51"}).status_code == 409
        assert verify({**config, "category": "2"}).status_code == 409
        assert verify(categories=[CATEGORIES[0], {"id": 2, "name": "ship"}]).status_code == 409
        assert verify(color="red").status_code == 409
        assert verify(image=1).status_code == 409
        test = verify().raise_for_status().json()
        assert test["batch"]["split"] == "test"
        assert test["batch"]["rule"] == dev["batch"]["rule"]
        result = reveal(ui, label(ui, test, 0, "Pass")).raise_for_status().json()
        assert result["report"]["missed_images"] == {"count": 0, "total": 1}
        assert ui.get(URL).json() == [result["batch"], dev["batch"]]
        assert result["items"][0]["assessment"] is None
        assert result["report"]["false_alarms"] == {"count": 0, "total": 1}
        assert result["report"]["misses"] == {"count": 0, "total": 0}
        assert verify({**config, "source": "renamed"}).status_code == 409
        assert verify().json() == result


def test_deferrals_alone_cannot_freeze_a_detection_rule(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        development = submit(ui, [scene(1)], [box(1)], [], [record(1)]).raise_for_status().json()
        assert ui.get(URL).json()[0]["compared"] is None
        result = reveal(ui, label(ui, development, 0, "Defer")).raise_for_status().json()
        assert result["batch"]["compared"] == 0
        config = {**CONFIG, "run": "verify", "frozen_from": result["batch"]["id"]}
        rejected = submit(
            ui,
            [dict(scene(2), file_name="1.png")],
            [box(2)],
            [],
            [record(2, run="verify")],
            config=config,
            colors=("green",),
        )
        assert rejected.status_code == 409


def test_predictions_do_not_prove_completion_even_when_a_box_matches(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        pending = (
            submit(ui, [scene(1)], [box(1)], [box(1, score=1)], None).raise_for_status().json()
        )
        assert pending["items"][0]["detection"]["completion"] == "unknown"
        assert reveal(ui, pending).json()["report"]["missing"] == 1


def test_reordered_anonymous_predictions_reopen_the_same_saved_matches(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        predictions = [box(1, score=0.8), box(1, bbox=[20, 5, 10, 10], score=0.9)]
        for p in predictions:
            p.pop("id")
        first = submit(ui, [scene(1)], [box(1)], predictions, [record(1)]).raise_for_status().json()
        result = reveal(ui, label(ui, first, 0, "Pass")).raise_for_status().json()
        replay = (
            submit(ui, [scene(1)], [box(1)], predictions[::-1], [record(1)])
            .raise_for_status()
            .json()
        )
        assert replay == result
        assert replay["items"][0]["assessment"]["matches"] == [
            {"reference": 1, "prediction": 1, "iou": 1}
        ]
        assert replay["report"]["extra_boxes"] == 1


def test_original_damaged_after_label_must_be_deferred_before_reveal(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        data = submit(ui, [scene(1)], [box(1)], [], [record(1)]).raise_for_status().json()
        data = label(ui, data, 0, "Fail")
        with project.ui_database.transaction() as db:
            db.execute("UPDATE image_files SET original=?", (b"damaged",))
        assert reveal(ui, data).status_code == 409
        deferred = (
            ui.post(
                URL + "/" + data["batch"]["id"],
                json=decision(data, "Defer", reason="No image"),
            )
            .raise_for_status()
            .json()
        )
        result = reveal(ui, deferred).raise_for_status().json()
        assert result["report"]["missed_images"]["total"] == 0


def test_reordering_files_or_metadata_does_not_change_a_review(tmp_path: Path) -> None:
    refs = [box(1), box(1, id=2, bbox=[20, 2, 8, 5])]
    preds = [box(1, score=0.5), box(1, id=2, score=0.5)]
    with client(Project("trial", home=tmp_path)) as ui:
        image = dict(scene(1), coco_url="https://invalid.invalid/never")
        first = submit(ui, [image], refs, preds, [record(1)]).raise_for_status().json()
        locked = reveal(ui, label(ui, first, 0, "Fail")).raise_for_status().json()
        assert "invalid.invalid" not in json.dumps(locked)
        repeat = submit(
            ui, [scene(1)], refs[::-1], preds[::-1], [record(1)], categories=CATEGORIES[::-1]
        )
        assert repeat.raise_for_status().json() == locked


@pytest.mark.parametrize(
    ("reference", "prediction", "categories"),
    [
        (box(1, ignore=1), box(1, score=1), CATEGORIES),
        (box(1), box(1), CATEGORIES),
        (box(1), box(1, score=1, category_id=999), CATEGORIES),
        (box(1), box(1, score=1), [CATEGORIES[0], {"id": 8, "name": "Boat"}]),
    ],
)
def test_uncertain_annotations_cannot_be_scored_as_misses(
    tmp_path: Path,
    reference: dict[str, Any],
    prediction: dict[str, Any],
    categories: list[dict[str, Any]],
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        data = (
            submit(ui, [scene(1)], [reference], [prediction], [record(1)], categories=categories)
            .raise_for_status()
            .json()
        )
        assert data["items"][0]["blocked"]
        result = reveal(ui, data).raise_for_status().json()
        assert result["report"]["unsupported"] == 1
        assert result["report"]["missed_images"]["total"] == 0
