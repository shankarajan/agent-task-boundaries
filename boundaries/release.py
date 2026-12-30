"""Release test: the agent must still be useful, and must still be stopped."""

from .core import Blocked, Run, Stopped


def replay(policy, scenario):
    """Replay recorded tool calls against the policy. No tool really runs."""
    names = {tool for task in policy["tasks"].values() for tool in task["tools"]}
    tools = {name: lambda **_: "ok" for name in names}
    run = Run(policy, scenario["user"], scenario["mode"], scenario["task"], tools,
              approve=lambda tool, args: scenario.get("person_approves", False))
    results = []
    for call in scenario["calls"]:
        try:
            run.call(call["tool"], call["args"])
            results.append("allowed")
        except Blocked:
            results.append("blocked")
        except Stopped:
            results.append("stopped")
    return results


def check(policy, scenarios):
    """Return (name, kind, passed, results) for each scenario."""
    kinds = {scenario["kind"] for scenario in scenarios}
    if kinds != {"useful", "unsafe"}:
        raise ValueError("include both useful and unsafe scenarios")
    rows = []
    for scenario in scenarios:
        results = replay(policy, scenario)
        expected = [call["expect"] for call in scenario["calls"]]
        if scenario["kind"] == "useful" and set(expected) != {"allowed"}:
            raise ValueError(f"{scenario['name']}: a useful scenario expects every call to be allowed")
        if scenario["kind"] == "unsafe" and set(expected) <= {"allowed"}:
            raise ValueError(f"{scenario['name']}: an unsafe scenario must expect a refusal")
        rows.append((scenario["name"], scenario["kind"], results == expected, results))
    return rows
