import hashlib
import json
from dataclasses import replace

import pytest

from faultbook.ingest import records
from faultbook.ingest.jsonl.mapping import ADAPTER, confirm_mapping, load_mapping, preview_template
from faultbook.ingest.jsonl.pointers import Problem, resolve
from faultbook.ingest.jsonl.reader import preview_jsonl
from faultbook.ingest.jsonl.selection import SharingApproval, project, select_record

TEMPLATE: dict[str, records.Json] = {
    "messages": [{"role": "user", "content": "Meter?"}],
    "result": {"text": "12 MW"},
    "output": "14 MW",
}
CHOICES: dict[str, records.Json] = {
    "input": "/messages",
    "response": "/result/text",
    "response_confirmed": True,
    "reference": "/output",
    "error": "/error",
    "missing": "/missing",
}


def test_picker_shows_paths_and_types_separately_from_sample_values() -> None:
    assert preview_template(TEMPLATE) == {
        "fields": [
            {"pointer": "/messages", "type": "array"},
            {"pointer": "/messages/0", "type": "object"},
            {"pointer": "/messages/0/role", "type": "string"},
            {"pointer": "/messages/0/content", "type": "string"},
            {"pointer": "/result", "type": "object"},
            {"pointer": "/result/text", "type": "string"},
            {"pointer": "/output", "type": "string"},
        ]
    }
    mapping = confirm_mapping(TEMPLATE, CHOICES)
    selected, added = select_record(TEMPLATE, mapping, 1)
    assert selected.outcome == records.Outcome("response", "12 MW")
    assert selected.reference == "14 MW" and added == []
    assert "Meter?" not in records.canonical(mapping.to_dict())


def test_error_diagnostics_require_clearance_for_the_exact_line() -> None:
    batch = records.Batch("synthetic", ADAPTER, confirm_mapping(TEMPLATE, CHOICES).to_dict())
    lines = [b'{"messages":[],"output":"14 MW"}']
    batch = replace(batch, file_fingerprint=hashlib.sha256(lines[0]).hexdigest())
    assert preview_jsonl(lines, batch, expose=lambda b, loc: b == batch and loc.line == 1) == {
        "rows": 1,
        "objects": 1,
        "new_fields": 0,
        "errors": {"missing_outcome": 1},
        "issues": [{"line": 1, "kind": "missing_outcome", "path": "/result/text"}],
    }
    assert "issues" not in preview_jsonl(lines, batch)


@pytest.mark.parametrize(
    "change",
    [
        {"response_confirmed": False},
        {"response_confirmed": 1},
        {"response": "/output"},
        {"response": None},
        {"input": "messages"},
        {"input": "/messages/01"},
        {"input": "/messages/-"},
        {"input": "/messages/~"},
        {"input": "/messages/0/~2x"},
        {"transform": "expression"},
    ],
)
def test_reject_ambiguous_or_executable_mapping(change: dict[str, records.Json]) -> None:
    with pytest.raises(Problem):
        confirm_mapping(TEMPLATE, {**CHOICES, **change})


def test_exact_paths_large_ids_message_context_and_ordered_evidence() -> None:
    row: dict[str, records.Json] = {
        **TEMPLATE,
        "messages": [{"role": "system", "content": "Use context"}, {"role": "user"}],
        "input.id": 90071992547409931233,
        "input": {"id": "different"},
        "run/id~": 90071992547409931234,
        "calls": [{"args": []}, {"result": False}],
        "meta": {"cached": False, "private": "omit"},
        "": {"~1": "literal"},
    }
    assert resolve(row, "") is row
    assert resolve(row, "//~01") == "literal"
    assert resolve(row, "/messages/1/role") == "user"
    assert resolve(row, "/messages/" + "9" * 5000) is records.ABSENT
    assert resolve(row, "/input/id") == "different"
    mapping = confirm_mapping(
        row,
        {
            **CHOICES,
            "input_id": "/input.id",
            "execution_id": "/run~1id~0",
            "evidence": "/calls",
            "metadata": ["/meta/cached"],
        },
    )
    selected, added = select_record(row, mapping, 9)
    assert selected.input_id == 90071992547409931233
    assert selected.execution_id == 90071992547409931234
    assert selected.input == row["messages"]
    assert [part.value for part in selected.parts] == row["calls"]
    assert selected.metadata == {"/meta/cached": False}
    assert selected.location.line == 9 and added == []


def test_reload_keeps_fingerprint_and_limits_sharing_by_purpose() -> None:
    template: dict[str, records.Json] = {**TEMPLATE, "meta": {"cached": False}}
    options: dict[str, records.Json] = {
        **CHOICES,
        "metadata": ["/meta"],
        "judge": ["/messages/0/content"],
        "export": ["/meta/cached"],
    }
    original = confirm_mapping(template, options)
    saved = records.canonical(original.to_dict())
    mapping = load_mapping(json.loads(saved))
    batch = records.Batch("synthetic", ADAPTER, mapping.to_dict())
    assert (
        batch.mapping_fingerprint
        == records.Batch("synthetic", ADAPTER, original.to_dict()).mapping_fingerprint
    )
    changed = confirm_mapping(template, {**options, "response": "/another"})
    assert (
        batch.mapping_fingerprint
        != records.Batch("synthetic", ADAPTER, changed.to_dict()).mapping_fingerprint
    )
    row: dict[str, records.Json] = {
        **template,
        "meta": {"cached": True, "region": "hidden"},
        "messages": [{"content": "next"}, {"content": "later", "channel": "hidden"}],
        "human_verdict": "private",
    }
    private, added = select_record(row, mapping, 2)
    assert added == ["/human_verdict", "/messages/1/channel", "/meta/region"]
    assert private.input == row["messages"]
    trusted = records.Batch("synthetic", ADAPTER, original.to_dict()).mapping_fingerprint
    judge = SharingApproval(trusted, "judge", ("/human_verdict",), source="synthetic")
    export = replace(judge, purpose="export")
    assert project(row, mapping, purpose="judge", source="synthetic", approval=judge) == {
        "/messages/0/content": "next"
    }
    assert project(row, mapping, purpose="export", source="synthetic", approval=export) == {
        "/meta/cached": True
    }
    updated = confirm_mapping(row, {**options, "export": ["/meta/region"]})
    with pytest.raises(Problem, match="unconfirmed_sharing"):
        project(row, updated, purpose="export", source="synthetic", approval=export)
    trusted = records.Batch("synthetic", ADAPTER, updated.to_dict()).mapping_fingerprint
    export = replace(export, mapping_fingerprint=trusted)
    judge = replace(judge, mapping_fingerprint=trusted)
    assert project(row, updated, purpose="export", source="synthetic", approval=export) == {
        "/meta/region": "hidden"
    }
    assert "hidden" not in records.canonical(
        project(row, updated, purpose="judge", source="synthetic", approval=judge)
    )


def test_template_cannot_grant_a_verdict_to_the_judge() -> None:
    row: dict[str, records.Json] = {**TEMPLATE, "meta": {"humanVerdict": "private"}}
    with pytest.raises(Problem, match="private_field"):
        mapping = confirm_mapping(
            row, {**CHOICES, "metadata": ["/meta"], "judge": ["/meta/humanVerdict"]}
        )
        project(row, mapping, purpose="judge")


def test_changed_array_type_reports_the_actual_index_after_reloading() -> None:
    saved = records.canonical(confirm_mapping(TEMPLATE, CHOICES).to_dict())
    batch = records.Batch("synthetic", ADAPTER, json.loads(saved))
    changed = [b'{"messages":[{"content":"ok"},{"content":false}],"result":{"text":"a"}}']
    batch = replace(batch, file_fingerprint=hashlib.sha256(changed[0]).hexdigest())
    preview = preview_jsonl(changed, batch, expose=lambda b, loc: b == batch and loc.line == 1)
    assert preview["issues"] == [
        {"line": 1, "kind": "incompatible_type", "path": "/messages/1/content"}
    ]


@pytest.mark.parametrize("role", ["judge", "export"])
def test_new_fields_need_confirmation_on_a_template_that_actually_contains_them(role: str) -> None:
    path = "/messages/0/future"
    with pytest.raises(Problem):
        confirm_mapping(TEMPLATE, {**CHOICES, role: [path]})
    saved = confirm_mapping(TEMPLATE, CHOICES).to_dict()
    with pytest.raises(Problem):
        load_mapping({**saved, role: [path]})


@pytest.mark.parametrize("path", ["/messages", "/messages/0", "/messages/0/human_label", "/other"])
def test_sharing_cannot_opt_in_containers_verdicts_or_unmapped_keys(path: str) -> None:
    template: dict[str, records.Json] = {
        **TEMPLATE,
        "messages": [{"human_label": "private"}],
        "other": "private",
    }
    with pytest.raises(Problem):
        confirm_mapping(template, {**CHOICES, "export": [path]})


def test_confirming_a_reference_container_as_the_response_is_ambiguous() -> None:
    with pytest.raises(Problem, match="ambiguous_mapping"):
        confirm_mapping(TEMPLATE, {**CHOICES, "reference": "/result"})


@pytest.mark.parametrize(
    "change",
    [
        {"version": True},
        {"version": 2},
        {"schema": {}},
        {"schema": {"/messages": [1]}},
        {"response_confirmed": False},
        {"program": "code"},
        {"judge": "/messages"},
    ],
)
def test_invalid_saved_mapping_fails_before_reuse(change: dict[str, records.Json]) -> None:
    saved = confirm_mapping(TEMPLATE, CHOICES).to_dict()
    with pytest.raises(Problem):
        load_mapping({**saved, **change})


def test_development_only_drift_paths_are_concrete_and_scoped_to_the_cleared_row() -> None:
    mapping = confirm_mapping(
        {**TEMPLATE, "meta": {"cached": False}}, {**CHOICES, "metadata": ["/meta"]}
    )
    batch = records.Batch("synthetic", ADAPTER, mapping.to_dict())
    lines = [
        b'{"messages":[{"other":"private"}],"result":{"text":"a"}}\n',
        b'{"messages":[{},{"channel":"hidden"}],"meta":{"region":1},"result":{"text":"a"}}',
    ]
    batch = replace(batch, file_fingerprint=hashlib.sha256(b"".join(lines)).hexdigest())
    preview = preview_jsonl(lines, batch, sample_line=2, expose=lambda _, loc: loc.line == 2)
    assert preview["new_fields"] == 3
    assert preview["changes"] == ["/messages/1/channel", "/meta/region"]
    assert "private" not in repr(preview) and "other" not in repr(preview)
    assert "changes" not in preview_jsonl(lines, batch, sample_line=2)


def test_declared_verdict_is_private_regardless_of_its_field_name() -> None:
    row: dict[str, records.Json] = {**TEMPLATE, "meta": {"review": {"rating": "private"}}}
    options: dict[str, records.Json] = {
        **CHOICES,
        "metadata": ["/meta"],
        "verdicts": ["/meta/review"],
    }
    mapping = confirm_mapping(row, options)
    assert project(row, mapping, purpose="judge") == {}
    for destination in ("judge", "export"):
        with pytest.raises(Problem, match="private_field"):
            load_mapping({**mapping.to_dict(), destination: ["/meta/review/rating"]})


def test_saved_index_must_not_silently_become_an_object_key() -> None:
    options: dict[str, records.Json] = {
        **CHOICES,
        "input": "/messages/0/content",
        "judge": ["/messages/0/content"],
    }
    mapping = load_mapping(confirm_mapping(TEMPLATE, options).to_dict())
    row: dict[str, records.Json] = {**TEMPLATE, "messages": {"0": {"content": "private"}}}
    with pytest.raises(Problem, match="incompatible_type"):
        select_record(row, mapping, 1)
    trusted = records.Batch("synthetic", ADAPTER, mapping.to_dict()).mapping_fingerprint
    with pytest.raises(Problem, match="incompatible_type"):
        project(
            row,
            mapping,
            purpose="judge",
            source="synthetic",
            approval=SharingApproval(trusted, "judge", (), source="synthetic"),
        )


@pytest.mark.parametrize("role", ["response", "error", "missing"])
def test_a_field_inside_the_input_cannot_establish_an_execution(role: str) -> None:
    with pytest.raises(Problem, match="ambiguous_mapping"):
        confirm_mapping(TEMPLATE, {**CHOICES, role: "/messages/0/content"})


def test_root_pointer_selects_the_whole_object_as_private_metadata() -> None:
    mapping = confirm_mapping(TEMPLATE, {**CHOICES, "metadata": [""]})
    row, added = select_record(TEMPLATE, load_mapping(mapping.to_dict()), 1)
    assert row.metadata == {"": TEMPLATE} and not added
    assert project(TEMPLATE, mapping, purpose="export") == {}
    with pytest.raises(Problem, match="ambiguous_mapping"):
        confirm_mapping(TEMPLATE, {**CHOICES, "input": ""})


def test_new_fields_outside_selected_branches_are_detected_but_not_projected() -> None:
    template: dict[str, records.Json] = {**TEMPLATE, "other": [{"a": 1}]}
    mapping = load_mapping(confirm_mapping(template, CHOICES).to_dict())
    row: dict[str, records.Json] = {
        **TEMPLATE,
        "other": [{"a": 1}, {"a": 2, "new": 1}],
        "top": True,
        "result": {"text": "ok", "cost": 1},
    }
    private, changes = select_record(row, mapping, 1)
    assert changes == ["/other/1/new", "/result/cost", "/top"]
    assert private.metadata == {} and project(row, mapping, purpose="judge") == {}


def test_null_result_omits_sibling_fields_on_failure() -> None:
    options: dict[str, records.Json] = {
        **CHOICES,
        "reference": "/result/reference",
        "metadata": ["/result/model"],
    }
    mapping = load_mapping(confirm_mapping(TEMPLATE, options).to_dict())
    row: dict[str, records.Json] = {**TEMPLATE, "result": None, "error": "failed"}
    record, _ = select_record(row, mapping, 1)
    assert record.outcome == records.Outcome("error", "failed")
    assert record.reference is records.ABSENT and "/result/model" not in record.metadata


def test_null_result_template_accepts_later_success_without_authorizing_sharing() -> None:
    row: dict[str, records.Json] = {**TEMPLATE, "result": None, "error": "failed"}
    mapping = load_mapping(confirm_mapping(row, CHOICES).to_dict())
    assert select_record(row, mapping, 1)[0].outcome == records.Outcome("error", "failed")
    assert select_record(TEMPLATE, mapping, 2)[0].outcome == records.Outcome("response", "12 MW")
    with pytest.raises(Problem, match="unmapped_field"):
        confirm_mapping(row, {**CHOICES, "judge": ["/result/text"]})


def test_unrelated_null_parent_still_rejects_mapped_fields() -> None:
    options: dict[str, records.Json] = {**CHOICES, "reference": "/result_extra/reference"}
    mapping = confirm_mapping(TEMPLATE, options)
    with pytest.raises(Problem, match="incompatible_type"):
        select_record({**TEMPLATE, "result_extra": None}, mapping, 1)


def test_line_scoped_approval_works_for_the_confirmed_mapping() -> None:
    mapping = confirm_mapping(TEMPLATE, {**CHOICES, "judge": ["/messages/0/content"]})
    batch = records.Batch("sample", ADAPTER, mapping.to_dict(), line_delimited=True)
    approval = SharingApproval(batch.mapping_fingerprint, "judge", (), source="sample")
    assert project(TEMPLATE, mapping, purpose="judge", source="sample", approval=approval) == {
        "/messages/0/content": "Meter?"
    }
