from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from faultbook.ingest.database import transaction
from faultbook.ingest.errors import ImportRejected
from faultbook.ingest.project import Project
from faultbook.ingest.records import Json, Record
from tests.api.test_ingest import client
from tests.ingest.test_input_protection import INPUT_PART, LOG, QUOTED_AGENT
from tests.ingest.test_storage import BATCH, ROW

URL = "/api/images"
PROMPT = "Draw exactly two red boats."
FORM = {"source": "illustrations", "run": "try-1", "group": "boats", "prompt": PROMPT}


def picture(color: str = "red", *, fmt: str = "PNG") -> bytes:
    output = BytesIO()
    Image.new("RGB", (56, 32), color).save(output, format=fmt)
    return output.getvalue()


def generated(ui: TestClient, raw: bytes, **fields: str) -> dict[str, Any]:
    response = ui.post(
        URL + "/generated", data={**FORM, **fields}, files={"images": ("boat.png", raw)}
    )
    return response.raise_for_status().json()


def decision(state: dict[str, Any], value: str, **fields: object) -> dict[str, Any]:
    return {
        "kind": "decide",
        "execution": state["items"][0]["id"],
        "version": state["version"],
        "revision": 1,
        "mode": 0,
        "rubric": 0,
        "value": value,
        "note": "",
        "call": None,
        **fields,
    }


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_original_and_label_history_survive_reopening(tmp_path: Path, fmt: str) -> None:
    raw = picture(fmt=fmt)
    with client(Project("trial", home=tmp_path)) as ui:
        state = generated(ui, raw)
        path = URL + "/" + state["batch"]["id"]
        assert state["prompt"] == PROMPT
        item = state["items"][0]
        assert (item["width"], item["height"]) == (56, 32)
        assert ui.post(path, json=decision(state, "Fail", note=" ")).status_code == 409
        failed = decision(state, "Fail", note="Only one boat.")
        saved = ui.post(path, json=failed).raise_for_status().json()
        assert ui.post(path, json=failed).status_code == 409
        assert ui.post(path, json=decision(saved, "Pass")).status_code == 409
        updated = ui.post(path, json=decision(saved, "Defer", reason="One is obscured.")).json()
        assert updated["history"][-1]["reason"] == "One is obscured."
        undo = {
            "kind": "undo",
            "version": updated["version"],
            "target": updated["history"][-1]["id"],
        }
        undone = ui.post(path, json=undo).raise_for_status().json()
        assert undone["history"][-1]["reversed"]
        assert generated(ui, raw) == undone
        assert len(ui.get(URL).json()) == 1
        assert ui.get("/api/items").json()["items"] == []
    with client(Project("trial", home=tmp_path)) as ui:
        assert ui.get(path).json() == undone
        assert undone["history"][0]["note"] == "Only one boat."
        asset = path + "/" + item["id"] + "/file"
        response = ui.get(asset)
        assert response.content == raw
        assert response.headers["content-type"] == "image/" + fmt.lower()
        assert response.headers["cache-control"] == "no-store"
        assert ui.get(asset, headers={"X-Faultbook-Access": ""}).status_code == 401
        assert ui.get(asset, headers={"X-Faultbook-Project": "other"}).status_code == 409
    with client(Project("another", home=tmp_path)) as ui:
        assert ui.get(asset).status_code == 404


def test_replayed_run_cannot_replace_the_labeled_file(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        first = generated(ui, picture())
        response = ui.post(
            URL + "/generated", data=FORM, files={"images": ("boat.png", picture("blue"))}
        )
        assert response.status_code == 409
        assert ui.get(URL + "/" + first["batch"]["id"]).json() == first
        rerun = generated(ui, picture("blue"), run="try-2", prompt="Draw two sailboats.")
        assert rerun["batch"]["id"] != first["batch"]["id"]
        assert rerun["history"] == []


@pytest.mark.parametrize(
    "raw", [b"<svg><script>alert()</script></svg>", b"", picture()[:28], picture()[:-12]]
)
def test_bad_files_abort_every_image_in_the_import(tmp_path: Path, raw: bytes) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        bad = ui.post(
            URL + "/generated",
            data=FORM,
            files=[("images", ("one.png", picture())), ("images", ("two.png", raw))],
        )
        assert bad.status_code == 409
        assert ui.get(URL).json() == []
        assert PROMPT not in bad.text


@pytest.mark.parametrize(
    ("color", "group", "prompt"),
    [
        ("blue", "boats", "An alternative prompt"),
        ("blue", "separate", "Draw   exactly TWO red boats."),
        ("red", "separate", "Another prompt"),
    ],
)
@pytest.mark.parametrize("first,second", [("development", "test"), ("test", "development")])
def test_prompt_family_text_and_identical_output_share_a_split(
    tmp_path: Path, color: str, group: str, prompt: str, first: str, second: str
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        generated(ui, picture(), split=first)
        reply = ui.post(
            URL + "/generated",
            data={**FORM, "run": "second", "split": second, "group": group, "prompt": prompt},
            files={"images": ("other.png", picture(color))},
        )
        assert reply.status_code == 409
        assert PROMPT not in reply.text
        assert len(ui.get(URL).json()) == 1


@pytest.mark.parametrize(("field", "value"), [("source", " "), ("group", "  "), ("prompt", "\t")])
def test_identity_cannot_be_blank(tmp_path: Path, field: str, value: str) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        reply = ui.post(
            URL + "/generated",
            data={**FORM, field: value},
            files={"images": ("one.png", picture())},
        )
        assert reply.status_code in (409, 422)
        assert not ui.get(URL).json()


def test_invalid_or_cross_batch_decision_cannot_label_an_image(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        first = generated(ui, picture())
        other = generated(ui, picture("green"), run="try-2")
        path = URL + "/" + first["batch"]["id"]
        for invalid in (
            decision(other, "Pass"),
            decision(first, "Absent"),
            decision(first, "Fail", note="Wrong count", call="foreign"),
            decision(first, "Pass", revision=2),
            decision(first, "Pass", mode=999),
        ):
            assert ui.post(path, json=invalid).status_code == 409
        assert ui.get(path).json()["history"] == []


def test_damaged_original_cannot_receive_a_quality_decision(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        state = generated(ui, picture())
        path = URL + "/" + state["batch"]["id"]
        with project.ui_database.transaction() as db:
            db.execute("UPDATE image_files SET original=?", (picture("blue"),))
        assert ui.get(path + "/" + state["items"][0]["id"] + "/file").status_code == 404
        assert ui.post(path, json=decision(state, "Pass")).status_code == 409
        assert ui.post(path, json=decision(state, "Defer")).is_success


def test_display_orientation_preserves_original_jpeg_bytes(tmp_path: Path) -> None:
    output = BytesIO()
    photo = Image.new("RGB", (56, 32), "white")
    exif = photo.getexif()
    exif[274] = 6
    photo.save(output, format="JPEG", exif=exif)
    with client(Project("trial", home=tmp_path)) as ui:
        state = generated(ui, output.getvalue())
        item = state["items"][0]
        assert (item["width"], item["height"]) == (32, 56)
        path = URL + "/" + state["batch"]["id"] + "/" + item["id"] + "/file"
        assert ui.get(path).content == output.getvalue()


@pytest.mark.parametrize("image_first", [False, True])
def test_a_test_prompt_cannot_also_be_a_development_trace(
    tmp_path: Path, image_first: bool
) -> None:
    project = Project("trial", home=tmp_path)
    source = tmp_path / "trace"
    source.write_bytes(b"synthetic trace")
    row = replace(ROW, input=[{"role": "user", "content": PROMPT}])
    with client(project) as ui:
        if image_first:
            generated(ui, picture(), split="test")
            with pytest.raises(ImportRejected):
                project.import_file(BATCH, source, lambda _: [row])
            assert not project.development_ids()
        else:
            project.import_file(BATCH, source, lambda _: [row])
            response = ui.post(
                URL + "/generated",
                data={**FORM, "split": "test"},
                files={"images": ("boat.png", picture())},
            )
            assert response.status_code == 409
            assert not ui.get(URL).json()


def test_a_conflict_found_on_opening_blocks_only_files_that_repeat_it(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    source = tmp_path / "trace"
    question: Json = {"role": "user", "content": PROMPT}
    part = replace(INPUT_PART, value=[question, QUOTED_AGENT])
    handoff = replace(LOG, parts=(part,), steps=())

    def add(name: str, row: Record) -> None:
        source.write_text(name)
        row = replace(row, execution_id=name)
        project.import_file(replace(BATCH, split="development"), source, lambda _: [row])

    add("saved", handoff)
    # An older release could save both because it did not link them.
    with transaction(project.directory / "faultbook.db") as db:
        db.executescript("DELETE FROM input_reservations; DELETE FROM linked_input_batches;")
    with client(project) as ui:
        generated(ui, picture(), split="test")

    project = Project("trial", home=tmp_path)
    add("unrelated", replace(ROW, input="Which meter?"))
    with pytest.raises(ImportRejected):
        add("repeated", handoff)
    assert len(project.development_ids()) == 2


@pytest.mark.parametrize("image_first", [False, True])
def test_an_image_prompt_seen_in_development_retires_a_later_trace_reservation(
    tmp_path: Path, image_first: bool
) -> None:
    project = Project("trial", home=tmp_path)
    source = tmp_path / "trace"
    source.write_bytes(b"synthetic trace")
    with client(project) as ui:
        if image_first:
            generated(ui, picture())
        project.import_file(BATCH, source, lambda _: [replace(ROW, input_id=FORM["group"])])
        if not image_first:
            generated(ui, picture())
        project.reserve(1, "test", "holdout")
        with project.ui_database.read_connection() as db:
            assert db.execute("SELECT exposed,retired FROM input_groups").fetchone() == (1, 1)


def test_a_reserved_trace_cannot_be_opened_in_images(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    source = tmp_path / "trace"
    source.write_bytes(b"synthetic trace")
    project.import_file(BATCH, source, lambda _: [replace(ROW, input=PROMPT)])
    project.reserve(1, "audit", "separate evaluation")
    with client(project) as ui:
        response = ui.post(URL + "/generated", data=FORM, files={"images": ("boat.png", picture())})
        assert response.status_code == 409
        assert PROMPT not in response.text
        assert ui.get(URL).json() == []
        with project.ui_database.read_connection() as db:
            assert db.execute("SELECT exposed,retired FROM input_groups").fetchone() == (0, 0)


def test_reject_duplicate_file_names_animation_and_too_many_images(tmp_path: Path) -> None:
    output = BytesIO()
    Image.new("RGB", (56, 32), "white").save(
        output, format="PNG", save_all=True, append_images=[Image.new("RGB", (56, 32), "black")]
    )
    with client(Project("trial", home=tmp_path)) as ui:
        for files in (
            [("a.png", picture()), ("a.png", picture("blue"))],
            [("animated.png", output.getvalue())],
            [(f"{i}.png", picture()) for i in range(101)],
        ):
            result = ui.post(
                URL + "/generated", data=FORM, files=[("images", file) for file in files]
            )
            assert result.status_code == 409
            assert not ui.get(URL).json()
