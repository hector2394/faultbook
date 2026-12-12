import hashlib
from dataclasses import replace
from typing import Literal

import pytest

from faultbook.ingest import records
from faultbook.ingest.jsonl.mapping import ADAPTER, confirm_mapping, load_mapping
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.jsonl.reader import preview_jsonl
from faultbook.ingest.jsonl.selection import SharingApproval, project

_ROW: dict[str, records.Json] = {"q": "q", "a": "a", "meta": {"review": {"rating": 1}, "n": 5}}
_OPTIONS: dict[str, records.Json] = {
    "input": "/q",
    "response": "/a",
    "response_confirmed": True,
    "metadata": ["/meta"],
    "verdicts": ["/meta/review"],
}
_RAW = b'{"q":"q","a":"a"}\n'
_BATCH = records.Batch("synthetic", ADAPTER, file_fingerprint=hashlib.sha256(_RAW).hexdigest())


@pytest.mark.parametrize("purpose", ["judge", "export"])
def test_saved_permissions_cannot_grant_access_to_a_protected_rating(
    purpose: Literal["judge", "export"],
) -> None:
    saved = confirm_mapping(_ROW, _OPTIONS).to_dict()
    changed = load_mapping({**saved, "verdicts": [], purpose: ["/meta/review/rating"]})
    with pytest.raises(Problem, match="unconfirmed_sharing"):
        project(_ROW, changed, purpose=purpose)
    trusted = records.Batch("synthetic", ADAPTER, saved).mapping_fingerprint
    approval = SharingApproval(trusted, purpose, ("/meta/review",), source="synthetic")
    with pytest.raises(Problem, match="unconfirmed_sharing"):
        project(_ROW, changed, purpose=purpose, source="synthetic", approval=approval)
    updated = records.Batch("synthetic", ADAPTER, changed.to_dict()).mapping_fingerprint
    with pytest.raises(Problem, match="private_field"):
        project(
            _ROW,
            changed,
            purpose=purpose,
            source="synthetic",
            approval=replace(approval, mapping_fingerprint=updated),
        )


def test_same_line_in_replaced_source_cannot_use_an_earlier_clearance() -> None:
    called: list[object] = []

    def expose(*args: object) -> bool:
        called.append(args)
        return True

    changed = [b'{"reserved-marker":"sensitive"}\n', b"bad"]
    preview = preview_jsonl(changed, _BATCH, sample_line=1, expose=expose)
    assert not called and "reserved-marker" not in repr(preview)
    assert "issues" not in preview and "fields" not in preview
    assert preview["errors"] == {"invalid_json": 1, "file_changed": 1}
    unknown = replace(_BATCH, file_fingerprint=None)
    assert "fields" not in preview_jsonl([_RAW], unknown, sample_line=1, expose=expose)
    assert not called


def test_callback_failure_is_not_a_row_error_and_is_not_retried() -> None:
    calls: list[tuple[object, ...]] = []

    def expose(*args: object) -> bool:
        calls.append(args)
        raise Problem("exposure_failed")

    with pytest.raises(Problem, match="exposure_failed"):
        preview_jsonl([_RAW], _BATCH, sample_line=1, expose=expose)
    assert calls == [(_BATCH, records.Location(1))]


def test_projection_rechecks_the_type_of_each_shared_leaf() -> None:
    mapping = confirm_mapping(_ROW, {**_OPTIONS, "judge": ["/meta/n"]})
    changed: dict[str, records.Json] = {**_ROW, "meta": {"n": "sensitive"}}
    trusted = records.Batch("synthetic", ADAPTER, mapping.to_dict()).mapping_fingerprint
    with pytest.raises(Problem, match="incompatible_type"):
        project(
            changed,
            mapping,
            purpose="judge",
            source="synthetic",
            approval=SharingApproval(trusted, "judge", (), source="synthetic"),
        )


def test_approval_is_specific_to_source_and_destination() -> None:
    mapping = confirm_mapping(_ROW, {**_OPTIONS, "judge": ["/meta/n"], "export": ["/meta/n"]})
    trusted = records.Batch("synthetic", ADAPTER, mapping.to_dict()).mapping_fingerprint
    approval = SharingApproval(trusted, "judge", (), source="synthetic")
    with pytest.raises(Problem, match="unconfirmed_sharing"):
        project(_ROW, mapping, purpose="judge", source="other", approval=approval)
    with pytest.raises(Problem, match="unconfirmed_sharing"):
        project(_ROW, mapping, purpose="export", source="synthetic", approval=approval)
    with pytest.raises(Problem, match="unconfirmed_sharing"):
        project(_ROW, mapping, purpose="judge", approval=approval)


def test_one_array_position_cannot_approve_another_positions_type() -> None:
    template: dict[str, records.Json] = {**_ROW, "meta": [{"n": 5}, {"n": "other"}]}
    with pytest.raises(Problem, match="private_field"):
        confirm_mapping(template, {**_OPTIONS, "judge": ["/meta/0/n"]})


def test_digest_alone_cannot_authorize_shifted_line_boundaries() -> None:
    raw = b' {"reserved-marker":"sensitive"}\n' + _RAW
    batch = replace(_BATCH, file_fingerprint=hashlib.sha256(raw).hexdigest())
    parts = [raw[:1], raw[1:].splitlines(keepends=True)[0], _RAW]
    assert b"".join(parts) == raw

    def expose(_: records.Batch, location: records.Location) -> bool:
        return location.line == 2

    preview = preview_jsonl(parts, batch, sample_line=2, expose=expose)
    assert "reserved-marker" not in repr(preview)
    assert preview["errors"] == {"blank_line": 1, "invalid_line_boundary": 1}


@pytest.mark.parametrize("purpose", ["judge", "export"])
def test_mixed_containers_cannot_turn_an_approved_key_into_an_index(
    purpose: Literal["judge", "export"],
) -> None:
    template: dict[str, records.Json] = {**_ROW, "meta": [{"0": "approved"}, ["other"]]}
    path = "/meta/0/0"
    with pytest.raises(Problem, match="private_field"):
        confirm_mapping(template, {**_OPTIONS, purpose: [path]})
    saved = confirm_mapping(template, _OPTIONS).to_dict()
    with pytest.raises(Problem, match="private_field"):
        load_mapping({**saved, purpose: [path]})

    # Even a previously approved mapping must pass today's structural checks.
    base = confirm_mapping(template, _OPTIONS)
    old = replace(base, judge=(path,)) if purpose == "judge" else replace(base, export=(path,))
    batch = records.Batch("synthetic", ADAPTER, old.to_dict())
    approval = SharingApproval(batch.mapping_fingerprint, purpose, (), source=batch.source)
    changed: dict[str, records.Json] = {**template, "meta": [["private"], []]}
    with pytest.raises(Problem, match="private_field"):
        project(changed, old, source=batch.source, purpose=purpose, approval=approval)


def test_an_unambiguous_numeric_object_key_can_be_shared_after_reload() -> None:
    row: dict[str, records.Json] = {**_ROW, "meta": [{"0": "approved"}, {"0": "other"}]}
    path = "/meta/0/0"
    saved = confirm_mapping(row, {**_OPTIONS, "export": [path]}).to_dict()
    mapping = load_mapping(saved)
    batch = records.Batch("synthetic", ADAPTER, saved)
    approval = SharingApproval(batch.mapping_fingerprint, "export", (), source=batch.source)
    assert project(row, mapping, source=batch.source, purpose="export", approval=approval) == {
        path: "approved"
    }
    changed: dict[str, records.Json] = {**row, "meta": [["private"], []]}
    with pytest.raises(Problem, match="incompatible_type"):
        project(changed, mapping, source=batch.source, purpose="export", approval=approval)


@pytest.mark.parametrize("cleared", [True, False])
def test_rejected_rows_contribute_drift_without_requesting_clearance_twice(cleared: bool) -> None:
    raw = b'{"a":"ok","meta":{"new":[{"secret-key":"private"}]}}\n'
    batch = replace(
        _BATCH,
        mapping=confirm_mapping(_ROW, _OPTIONS).to_dict(),
        file_fingerprint=hashlib.sha256(raw).hexdigest(),
    )
    calls: list[int] = []

    def expose(_: records.Batch, location: records.Location) -> bool:
        calls.append(location.line)
        return cleared

    report = preview_jsonl([raw], batch, sample_line=1, expose=expose)
    assert report["new_fields"] == 3 and report["errors"] == {"missing_input": 1}
    assert calls == [1]
    if cleared:
        assert report["changes"] == ["/meta/new", "/meta/new/0", "/meta/new/0/secret-key"]
        assert report["issues"] == [{"line": 1, "kind": "missing_input", "path": "/q"}]
        assert "private" not in repr(report)
    else:
        assert (
            "secret-key" not in repr(report) and "issues" not in report and "fields" not in report
        )


def test_pointer_checks_respect_the_end_of_each_key() -> None:
    template: dict[str, records.Json] = {
        **_ROW,
        "meta": {"review": "private", "reviewed": True},
        "metadata": {"n": 5},
    }
    with pytest.raises(Problem, match="unmapped_field"):
        confirm_mapping(template, {**_OPTIONS, "export": ["/metadata/n"]})
    path = "/meta/reviewed"
    mapping = confirm_mapping(template, {**_OPTIONS, "export": [path]})
    batch = records.Batch("synthetic", ADAPTER, mapping.to_dict())
    approval = SharingApproval(batch.mapping_fingerprint, "export", ("/meta/review",), batch.source)
    assert project(template, mapping, purpose="export", source=batch.source, approval=approval) == {
        path: True
    }
