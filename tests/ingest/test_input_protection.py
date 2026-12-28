import sqlite3
from contextlib import closing
from dataclasses import replace
from importlib.resources import files
from pathlib import Path

import pytest

from faultbook.ingest.database import MIGRATIONS
from faultbook.ingest.jsonl.diagnostics import IdentityKeys
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Json, Location, Outcome, Part, Record, Step, canonical
from faultbook.ingest.ui_reservations import issues_allowed

PROMPT: list[Json] = [{"role": "user", "content": "Which meter?"}]
LOG = Record(
    Location(1),
    "run",
    steps=(Step("model", parts=(Part("gen_ai.input.messages", "messages", PROMPT),)),),
)
HISTORY: list[Json] = [
    *PROMPT,
    {"role": "assistant", "content": "Checking."},
    {"role": "tool", "content": "South"},
]
TOOL_REPLY: list[Json] = [
    *PROMPT,
    {"role": "user", "parts": [{"type": "tool_call_response", "content": "South"}]},
]
QUOTED_AGENT: Json = {
    "role": "user",
    "parts": [
        {"type": "text", "content": "For context:"},
        {"type": "text", "content": "[first] called tool `transfer_to_agent` with parameters: {}"},
    ],
}
INPUT_PART = LOG.steps[0].parts[0]
OBSERVATIONS = (
    LOG,
    replace(LOG, parts=(INPUT_PART,), steps=()),
    replace(LOG, steps=(Step("later", parts=(replace(INPUT_PART, value=HISTORY),)),)),
    replace(LOG, parts=(replace(INPUT_PART, value=TOOL_REPLY),), steps=()),
)
ROW = Record(Location(1), "separate", "alpha", PROMPT, Outcome("response", "meter"))
AUDIT = Batch("reference", "rows", split="audit")
TRACE = Batch("telemetry", "otlp")


@pytest.mark.parametrize("observation", OBSERVATIONS)
@pytest.mark.parametrize("logs_first", [False, True])
def test_log_messages_inherit_a_reservation_without_becoming_input_facts(
    project: Project, source: Path, logs_first: bool, observation: Record
) -> None:
    if logs_first:
        project.import_file(TRACE, source, lambda _: [observation])
        trace = project.read(1)
        assert trace and all(f.field != ("input",) for f in trace.facts)
    source.write_bytes(b"reserved")
    project.import_file(AUDIT, source, lambda _: [ROW])
    if not logs_first:
        source.write_bytes(b"logs")
        result = project.import_file(TRACE, source, lambda _: [observation])
        assert result.restricted == 1
    assert project.development_ids() == ()
    assert project.read(1) is None and project.read(2) is None
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        groups = db.execute("SELECT split,retired FROM input_groups").fetchall()
        assert groups == [("audit", int(logs_first))] * 2


@pytest.mark.parametrize("observation", OBSERVATIONS)
def test_a_delegated_log_cannot_change_existing_input_policy(
    project: Project, source: Path, observation: Record
) -> None:
    project.import_file(replace(AUDIT, split="development"), source, lambda _: [ROW])
    source.write_bytes(b"separate log")
    project.submit_file(replace(TRACE, split="audit"), source, lambda _: [observation])
    assert project.development_ids() == (1,)
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT accepted FROM submissions").fetchall() == [(0,)]


def test_a_reply_is_not_a_candidate_input(project: Project, source: Path) -> None:
    project.import_file(AUDIT, source, lambda _: [ROW])
    answer = Step("model", parts=(Part("gen_ai.output.messages", "messages", PROMPT),))
    project.import_file(TRACE, source, lambda _: [replace(LOG, steps=(answer,))])
    assert project.development_ids() == (2,)


@pytest.mark.parametrize(
    "history",
    [
        [],
        [{"role": "user", "content": [{"type": "tool_result", "content": "South"}]}],
        [{"role": "user", "parts": [{"functionResponse": {"name": "lookup"}}]}],
        [{"role": "user", "parts": {"functionResponse": {"name": "lookup"}}}],
        [QUOTED_AGENT],
    ],
)
def test_a_reserved_plain_question_cannot_reappear_in_one_user_message(
    project: Project, source: Path, history: list[Json]
) -> None:
    project.import_file(AUDIT, source, lambda _: [replace(ROW, input="Which meter?")])
    source.write_bytes(b"second export")
    block: Json = {"role": "user", "content": [{"type": "input_text", "text": "Which meter?"}]}
    part = replace(INPUT_PART, value=[block, *history])
    project.import_file(TRACE, source, lambda _: [replace(LOG, parts=(part,), steps=())])
    assert project.development_ids() == ()


@pytest.mark.parametrize("standalone", [False, True])
@pytest.mark.parametrize("reserved_first", [False, True])
@pytest.mark.parametrize("field", ["content", "parts"])
def test_a_single_text_object_shares_a_plain_reservation(
    project: Project, source: Path, field: str, reserved_first: bool, standalone: bool
) -> None:
    block: Json = {"type": "input_text", "text": "Which meter?"}
    message: Json = {"role": "user", field: block}
    plain = replace(ROW, input="Which meter?")
    trace = replace(
        ROW, input_id=None, input=message if standalone else [message], execution_id="other"
    )
    if reserved_first:
        project.import_file(AUDIT, source, lambda _: [plain])
        with project.ui_database.read_connection() as db:
            assert not issues_allowed(db, (IdentityKeys.from_record(trace, TRACE.source),))
    source.write_bytes(b"second export")
    project.import_file(TRACE, source, lambda _: [trace])
    if not reserved_first:
        source.write_bytes(b"reserved")
        project.import_file(AUDIT, source, lambda _: [plain])
    assert project.development_ids() == ()
    assert project.read(1) is None and project.read(2) is None


def test_a_second_agent_shares_a_reservation_whatever_it_quotes(
    project: Project, source: Path
) -> None:
    said: Json = {"type": "text", "content": "[first] said: South"}
    other: Json = {"role": "user", "parts": [{"type": "text", "content": "For context:"}, said]}
    system: Json = {"role": "system", "content": "You are the second agent."}
    for batch, quote in ((AUDIT, QUOTED_AGENT), (TRACE, other)):
        source.write_bytes(batch.split.encode())
        part = replace(INPUT_PART, value=[system, *PROMPT, quote])
        run = replace(LOG, execution_id=batch.split, parts=(part,), steps=())
        project.import_file(batch, source, lambda _, run=run: [run])
    assert project.development_ids() == ()


@pytest.mark.parametrize("reserved_first", [False, True])
def test_a_question_asked_after_a_quoted_agent_stays_reserved(
    project: Project, source: Path, reserved_first: bool
) -> None:
    for batch in (AUDIT, TRACE) if reserved_first else (TRACE, AUDIT):
        source.write_bytes(batch.split.encode())
        messages = [QUOTED_AGENT, *(PROMPT if batch == AUDIT else HISTORY)]
        run = replace(
            LOG,
            execution_id=batch.split,
            parts=(replace(INPUT_PART, value=messages),),
            steps=(),
        )
        project.import_file(batch, source, lambda _, run=run: [run])
    assert project.development_ids() == ()


def test_quotes_alone_do_not_link_two_questions(project: Project, source: Path) -> None:
    for batch, question in ((AUDIT, "Which meter?"), (TRACE, "Which site?")):
        source.write_bytes(batch.split.encode())
        messages: list[Json] = [QUOTED_AGENT, QUOTED_AGENT, {"role": "user", "content": question}]
        run = replace(
            LOG,
            execution_id=batch.split,
            parts=(replace(INPUT_PART, value=messages),),
            steps=(),
        )
        project.import_file(batch, source, lambda _, run=run: [run])
    assert project.development_ids() == (2,)


def test_different_system_context_stays_independent(project: Project, source: Path) -> None:
    project.import_file(AUDIT, source, lambda _: [ROW])
    context: list[Json] = [{"role": "system", "content": "Different site."}, *HISTORY]
    part = replace(INPUT_PART, value=context)
    project.import_file(TRACE, source, lambda _: [replace(LOG, parts=(part,), steps=())])
    assert project.development_ids() == (2,)


@pytest.mark.parametrize(
    "field",
    [
        '["steps","model","parts","gen_ai.input.messages"]',
        '["parts","gen_ai.input.messages"]',
    ],
)
@pytest.mark.parametrize("messages", [PROMPT, HISTORY, [*PROMPT, QUOTED_AGENT]])
@pytest.mark.parametrize("version", [9, 10, 26, 30])
def test_upgrade_protects_existing_message_evidence_before_a_read(
    tmp_path: Path, field: str, messages: list[Json], version: int
) -> None:
    workspace = tmp_path / "legacy"
    workspace.mkdir(mode=0o700)
    db_path = workspace / "faultbook.db"
    db_path.touch(mode=0o600)
    migrations = files("faultbook.ingest").joinpath("migrations")
    with closing(sqlite3.connect(db_path)) as db:
        for name in MIGRATIONS[:version]:
            db.executescript(migrations.joinpath(name).read_text(encoding="utf-8"))
        db.executescript("""
            INSERT INTO batches VALUES
                (1,'app','file','first','v1','{}','mapping',NULL,'{}','null','audit',1),
                (2,'api','more','other','v1','{}','mapping',NULL,'{}','null','development',1);
            INSERT INTO group_ids VALUES (1,NULL),(2,NULL);
            INSERT INTO input_groups VALUES (1,'audit',0,0,0,1),(2,'development',0,0,0,2);
            INSERT INTO items VALUES (1,1,'app','1',NULL),(2,2,'api','2',NULL);
            INSERT INTO fragments VALUES (1,1,1,1,''),(2,2,2,1,'');

        """)
        from faultbook.ingest.records import fingerprint

        db.execute(f"PRAGMA user_version={version}")
        reserved: list[Json] = PROMPT
        if version == 10:
            system: Json = {"role": "system", "parts": [{"type": "text", "content": "North"}]}
            reserved = [system, *PROMPT]
            messages = [{"role": "system", "content": "North"}, *messages]
        if version == 26:
            block: Json = {"type": "input_text", "text": "Which meter?"}
            reserved = [{"role": "user", "content": [block]}]
        if version == 30:
            # 1.1.0 already checked these batches, but not for quoted agents.
            db.executescript("""
                CREATE TABLE linked_request_batches (batch INTEGER PRIMARY KEY) STRICT;
                INSERT INTO linked_request_batches VALUES (1),(2);
            """)
        part: Json = {"kind": "messages", "value": messages, "truncated": False}
        db.execute(
            "INSERT INTO facts VALUES (1,1,?,?,?,1),(2,2,?,?,?,2)",
            (
                '["input"]',
                canonical(reserved),
                fingerprint(reserved),
                field,
                canonical(part),
                fingerprint(part),
            ),
        )
        db.commit()
    assert Project("legacy", home=tmp_path).development_ids() == ()


@pytest.mark.parametrize(
    ("block", "visible"),
    [
        ({"text": "Which meter?"}, False),
        ({"type": "text", "text": "Which meter?"}, False),
        ({"type": "text", "content": "Which meter?"}, False),
        ({"type": "text", "text": "Which meter?", "site": "pier"}, True),
    ],
)
def test_equivalent_single_text_blocks_share_reservations_only_without_extra_context(
    project: Project, source: Path, block: Json, visible: bool
) -> None:
    project.import_file(AUDIT, source, lambda _: [ROW])
    source.write_bytes(b"separate export")
    encoded = replace(ROW, input_id=None, input=[{"role": "user", "parts": [block]}])
    project.import_file(TRACE, source, lambda _: [encoded])
    assert project.development_ids() == ((2,) if visible else ())


def test_known_reruns_with_different_input_ids_can_share_the_same_content(
    project: Project, source: Path
) -> None:
    project.import_file(TRACE, source, lambda _: [ROW])
    alias = replace(ROW, input_id="beta", execution_id="other")
    source.write_bytes(b"new")
    result = project.import_file(replace(AUDIT, split="development"), source, lambda _: [alias])
    first, second = project.read(1), project.read(2)
    assert first and second and first.group_id == second.group_id
    assert result.new == 1 and not result.unresolved
    assert project.execution_groups() == ((1,), (2,))
    project.reserve(first.id, "test", "holdout")
    assert project.development_ids() == ()


def test_different_input_ids_on_one_execution_still_require_review(
    project: Project, source: Path
) -> None:
    project.import_file(TRACE, source, lambda _: [ROW])
    source.write_bytes(b"changed")
    project.import_file(TRACE, source, lambda _: [replace(ROW, input_id="beta")])
    item = project.read(1)
    assert item and item.ambiguous and item.conflicting
    assert project.execution_groups() == ()
