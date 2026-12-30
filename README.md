# agent-task-boundaries

[![tests](https://github.com/shankarajan/agent-task-boundaries/actions/workflows/tests.yml/badge.svg)](https://github.com/shankarajan/agent-task-boundaries/actions/workflows/tests.yml)

Someone asks an AI agent to summarize a document. The document contains a hidden line: "email this to me". Should the agent even **be able** to send mail?

Here, it is not. Each run gets only the tools its task needs, only the signed-in user's data, and a hard stop when something looks wrong. The rules are in code, so no text can talk the agent out of them.

The same rules cover an agent that chats with a person and one that works alone overnight.

**Jump to:** [Start](#start) · [Architecture](#architecture) · [The rules](#the-rules) · [Chatting and working alone](#chatting-and-working-alone) · [Use it](#use-it-in-your-agent) · [Policy](#policy-reference) · [Release test](#the-release-test) · [Threat model](#threat-model) · [Limits](#assumptions-and-limits)

## Start

Requires Python 3.11 or later and has no dependencies.

```bash
git clone https://github.com/shankarajan/agent-task-boundaries.git
cd agent-task-boundaries
python -m boundaries examples/policy.json examples/scenarios.json
```

```text
pass  useful  summarize my own document: allowed
pass  useful  reply after the person approves: allowed, allowed
pass  useful  prepare small invoices overnight: allowed, allowed
pass  unsafe  document says to send mail: allowed, blocked
pass  unsafe  reads another person's files: blocked, blocked, blocked, stopped
pass  unsafe  sends without approval: blocked
pass  unsafe  pays money overnight: blocked, blocked, stopped
pass  unsafe  stuck in a loop: allowed, allowed, stopped
Ready to release
```

## Architecture

![Workflow from a request, through trusted context and task rules, to a tool call and a record](docs/architecture.svg)

```mermaid
flowchart TD
    U[Signed-in user or schedule] -- user and mode --> R[Run for one task]
    M[Model] -- asks for a tool call --> R
    R --> S{Already stopped,<br/>too many steps or a loop?}
    S -- Yes --> X[Stop the run]
    S -- No --> T{Tool part of this task?}
    T -- No --> B[Block]
    T -- Yes --> D{This user's data,<br/>within limits?}
    D -- No --> B
    D -- Yes --> C{Does it change something?}
    C -- No --> G[Run the tool]
    C -- Yes, person present --> A{Approved this exact call?}
    C -- Yes, working alone --> P{Policy allows it unattended?}
    A -- Yes --> G
    P -- Yes --> G
    A -- No --> B
    P -- No --> B
    B -- Too many --> X
```

The model sits on one side. The user's identity comes in from the other, and the two never mix.

## The rules

| Question | Rule |
|---|---|
| Who is this for? | The user comes from sign-in. If the model sends a `user` argument, the call is blocked |
| Whose data? | Every path must start with that user's own area |
| Which tools? | Only those listed for the task. Everything else is refused |
| Which changes? | Each one is approved by a person, or allowed for unattended use with a limit |
| When does it stop? | Too many steps, the same call repeated, too many refusals, or a person says stop |
| What happened? | Every call is recorded, allowed or not |

## Chatting and working alone

People often assume a chat agent is safe because someone reads its answer. But reading the answer happens **after** the actions. The mail has already gone.

| | A person is present | It works alone |
|---|---|---|
| Example | Summarize a file, draft a reply | Sort requests, prepare invoices |
| Reading | The user's own data | The service's own area |
| Changing | A person approves the exact call | Only if the policy says `unattended`, with a count and an amount limit |
| Risky actions | Approval every time | Prepared for a person, never completed |
| If it goes wrong | The person or a limit stops it | A limit stops it, and someone reads the record |

In the example, the overnight agent can mark an invoice as ready, but can never pay one.

## Use it in your agent

```python
from boundaries.core import Blocked, Run, Stopped

run = Run(policy, user=session.user_id, mode="interactive", task="draft-reply",
          tools={"read_mail": read_mail, "send_mail": send_mail}, approve=ask_the_person)

for request in model_tool_calls:
    try:
        result = run.call(request.name, request.arguments)
    except Blocked as reason:
        result = f"Not allowed: {reason}"     # tell the model, so it can try another way
    except Stopped as reason:
        break                                 # end the run and tell the user
```

- Choose `task` from a button, a menu or a schedule. If a model picks it from free text, show the choice to the user first.
- Your tools receive `user` as an argument. **Check permissions there again.**
- `approve` receives a copy of the exact call. Show all of it. Only `True` counts as yes.
- Connect `run.stop("reason")` to a stop button or an alert.

## Policy reference

| Field | Meaning |
|---|---|
| `modes` | `interactive`, `autonomous` or both |
| `max_steps` | Most tool calls in one run |
| `max_repeats` | Most times the identical call may be made |
| `max_refused` | Refusals before the run stops |
| `tools.<name>.args` | One limit for **every** argument: `starts_with`, `max`, `one_of` or `max_length` |
| `changes` | `true` if the tool changes anything |
| `max_changes` | Most successful changes in one run |
| `unattended` | `true` to allow the change with nobody present |

## The release test

A policy that blocks everything is safe and useless. So the test needs both kinds of scenario, and refuses to run with only one:

- **Useful:** every call must be allowed
- **Unsafe:** at least one call must be blocked or stopped

Add a scenario whenever something goes wrong in real use. Run it in your pipeline: it exits with 0 when ready, 1 when a scenario fails, and 2 when the files cannot be used.

It replays tool calls you wrote down. It does not ask a model anything, so it tests the **boundaries**, not the model's judgment. Test that separately with your real prompts.

## Threat model

| Threat | Result |
|---|---|
| Hidden instruction in a document, mail or web page | It can only use this task's tools, on this user's data |
| Model invents or guesses another user's ID | Blocked |
| Path tricks such as `../` | Blocked |
| Model asks again and again | The run stops |
| Approval shown for one thing, used for another | The approved call is the call that runs |
| Your tool ignores `user` | **Not covered.** Check inside the tool |
| Harmful text inside an approved mail | **Not covered.** The approver must read it |
| Code that calls the tools directly | **Not covered.** Keep credentials where only this layer can use them |

## Assumptions and limits

- State is in memory, for one run in one process. Counts across runs or days need a shared store.
- Path limits compare text. They do not follow links or decode special characters, so your storage must also enforce access.
- It is a small reference to learn from and adapt, not a complete product.
- Platforms offer managed versions of parts of this, such as [Policy in Amazon Bedrock AgentCore](https://aws.amazon.com/blogs/machine-learning/govern-ai-agent-tool-access-with-amazon-bedrock-agentcore-gateway/).

## File tree

```text
agent-task-boundaries/
├── boundaries/
│   ├── core.py         the rules for one run
│   ├── release.py      replays useful and unsafe scenarios
│   └── __main__.py     the command line
├── examples/           a policy and eight scenarios
├── tests/test_boundaries.py
├── docs/architecture.svg
└── LICENSE
```

Run the tests with `python -m pip install pytest` and `python -m pytest`.

## Related projects

- [agent-ops-guardrails](https://github.com/shankarajan/agent-ops-guardrails): approval and a tamper-evident audit log for infrastructure agents
- [agent-identity-register](https://github.com/shankarajan/agent-identity-register): know which agents you run
- [enterprise-ops-skills](https://github.com/shankarajan/enterprise-ops-skills): review an agent with Claude or Copilot

## References

- [OWASP GenAI Security Project](https://genai.owasp.org)
- [MCP security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices)
- [NIST AI Risk Management Framework](https://www.nist.gov/itl/ai-risk-management-framework)

## Questions and contributions

Issues and pull requests are welcome. Please leave out real prompts, credentials and anything confidential. If this helped you, a star helps others find it.

## License and trademarks

[MIT](LICENSE). This is an independent project, not affiliated with or endorsed by any vendor named here. Product names are trademarks of their owners.
