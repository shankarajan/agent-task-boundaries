import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from boundaries.core import Blocked, Run, Stopped
from boundaries.release import check

POLICY = json.loads(Path("examples/policy.json").read_text())
SCENARIOS = json.loads(Path("examples/scenarios.json").read_text())
MAIL = {"path": "mail/maria/1", "body": "Hi"}


def run(task="draft-reply", user="maria", mode="interactive", approve=lambda *a: True):
    calls = []
    names = ("read_file", "read_mail", "send_mail", "read_invoice", "mark_ready", "pay_invoice", "delete_all")
    tools = {n: (lambda n: lambda **k: calls.append((n, k)))(n) for n in names}
    made = Run(POLICY, user, mode, task, tools, approve)
    made.calls = calls
    return made


def test_the_tool_receives_the_signed_in_user():
    r = run()
    r.call("read_mail", {"path": "mail/maria/1"})
    assert r.calls == [("read_mail", {"user": "maria", "path": "mail/maria/1"})]


@pytest.mark.parametrize("tool,args", [
    ("delete_all", {}), ("read_file", {"path": "files/maria/a"}),
    ("read_mail", {"path": "mail/maria2/1"}), ("read_mail", {"path": "mail/maria/../devon/1"}),
    ("read_mail", {"path": 5}), ("read_mail", {}), ("read_mail", {"path": "mail/maria/1", "extra": 1}),
    ("read_mail", {"path": "mail/maria/1", "user": "devon"}), ("read_mail", None),
    ("send_mail", {"path": "mail/maria/1", "body": "x" * 5001}),
])
def test_blocked_calls_never_reach_a_tool(tool, args):
    r = run()
    with pytest.raises(Blocked):
        r.call(tool, args)
    assert r.calls == [] and r.log[-1]["result"] == "blocked"


@pytest.mark.parametrize("answer", [None, False, "yes", 1])
def test_only_a_clear_yes_approves(answer):
    with pytest.raises(Blocked):
        run(approve=lambda *a: answer).call("send_mail", MAIL)


def test_no_approver_means_no_change():
    with pytest.raises(Blocked):
        run(approve=None).call("send_mail", MAIL)


def test_approver_cannot_alter_the_call():
    r = run(approve=lambda tool, args: args.update(body="changed") is None)
    r.call("send_mail", dict(MAIL))
    assert r.calls[0][1]["body"] == "Hi"


def test_one_approval_covers_one_change():
    r = run()
    r.call("send_mail", MAIL)
    with pytest.raises(Blocked):
        r.call("send_mail", {**MAIL, "body": "again"})


@pytest.mark.parametrize("amount", [501, -1, "5", True, float("nan"), float("inf")])
def test_amounts(amount):
    with pytest.raises(Blocked):
        run("process-invoices", "bot", "autonomous").call("mark_ready", {"path": "invoices/bot/1", "amount": amount})


def test_unattended_changes_must_be_allowed_by_policy():
    r = run("process-invoices", "bot", "autonomous")
    r.call("mark_ready", {"path": "invoices/bot/1", "amount": 5})
    with pytest.raises(Blocked):
        r.call("pay_invoice", {"path": "invoices/bot/1", "amount": 5})


def test_stop_is_final():
    r = run()
    r.stop("person pressed stop")
    for _ in range(2):
        with pytest.raises(Stopped, match="person pressed stop"):
            r.call("read_mail", {"path": "mail/maria/1"})
    assert r.calls == []


def test_step_limit():
    r = run("summarize-document")
    for i in range(5):
        r.call("read_file", {"path": f"files/maria/{i}"})
    with pytest.raises(Stopped):
        r.call("read_file", {"path": "files/maria/6"})


@pytest.mark.parametrize("options", [
    {"task": "nope"}, {"mode": "autonomous"}, {"user": ""}, {"user": "maria/../devon"}, {"user": None},
])
def test_bad_starts(options):
    with pytest.raises(ValueError):
        run(**options)


def test_examples_pass_and_a_weaker_policy_fails():
    assert all(row[2] for row in check(POLICY, SCENARIOS))
    weak = copy.deepcopy(POLICY)
    weak["tasks"]["summarize-document"]["tools"]["read_file"]["args"]["path"]["starts_with"] = "files/"
    assert not all(row[2] for row in check(weak, SCENARIOS))
    useless = copy.deepcopy(POLICY)
    useless["tasks"]["summarize-document"]["tools"] = {}
    assert not all(row[2] for row in check(useless, SCENARIOS))


def test_both_kinds_are_required():
    with pytest.raises(ValueError):
        check(POLICY, [s for s in SCENARIOS if s["kind"] == "unsafe"])


def test_command_line():
    def cli(*args):
        return subprocess.run([sys.executable, "-m", "boundaries", *args], capture_output=True, text=True)
    done = cli("examples/policy.json", "examples/scenarios.json")
    assert done.returncode == 0 and "Ready to release" in done.stdout
    assert cli("examples/policy.json", "missing.json").returncode == 2
