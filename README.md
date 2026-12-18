# Introspection 180°

Sometimes the attempted solution keeps the problem alive.

An agent reads the first 100 rows of a report. The last 20 are missing. It asks for 500 rows, gets the same 100 and prepares to ask for 1,000. The service caps every page at 100. A larger request can only repeat the omission.

**What should change before the next attempt?** Keep the goal of reading all 120 rows. Stop increasing the page size. Follow the cursor, then check the row identifiers for gaps and duplicates.

Introspection 180° gives an agent a repeatable way to make that change. After two failed interventions on the same objective, it stops the next intervention, reconstructs the feedback loop and turns the underlying strategy around. The agent must show what changed and how it checked the result.

| Attempt | What the agent tried | What it observed |
| --- | --- | --- |
| 1 | Request the whole report | Rows 1–100 of 120 |
| 2 | Increase the limit | The same 100 identifiers |
| 3 | Increase the limit again | Blocked before execution |
| Revised plan | Follow the cursor and reconcile identifiers | Accept only if all 120 identifiers occur exactly once |

The shared mechanism is **repetition**. Its operational opposite is **progression**. Each new read must advance beyond the last verified row. If the cursor stalls, the revised plan stops too.

## Try it in a minute

Use Python 3.10 or later. The runtime uses only the standard library. The demo needs no model, API key, network connection or running agent.

```sh
git clone https://github.com/karimkhemkapital/Agents-problem-solving-skills-.git
cd Agents-problem-solving-skills-
python -m introspection_180 demo
```

The demo divides seven units into two equal shares. Both rounding rules fail. The runtime blocks another submission, checks an exact fraction, closes the turn and reopens the temporary database in a second session.

```text
S5 | Third intervention blocked
What has happened more than three times that is disrupting my attempts to solve the problem?
S10 | Preserve the quotient as a rational number.
S11 | Verified 7/2. Lesson saved in disposable memory.
Recall verified in a new session.
```

The question asks about a recurring **phenomenon**. The trigger counts failed **attempts**. A phenomenon may occur many times inside one attempt. If only two occurrences were observed, record two. Never repeat a failed intervention just to reach the number in the question.

## Install the mode your host supports

| Host capability | Install | What you get |
| --- | --- | --- |
| Reads instructions or discovers `SKILL.md` | [Skill folder](skills/introspection-180/SKILL.md) | The complete method, examples and worksheets |
| Runs Hermes lifecycle hooks | [Standalone Hermes plugin](#hermes) | Automatic monitoring, intervention gate, tool and local memory |
| Can intercept actions in Python | [Python runtime](#python-agents) | Host-controlled checks and persistent cases |
| Can keep a child process open | [JSON Lines bridge](#other-languages) | The same runtime across language boundaries |

### Skill folder

From the cloned repository, replace the example directory with the folder your agent scans for skills.

```sh
python install.py --skills-dir "/path/to/your/agent/skills"
```

On Windows PowerShell, for a host that uses `$HOME\.agents\skills`, run

```powershell
python install.py --skills-dir "$HOME\.agents\skills"
```

The installer creates `introspection-180/SKILL.md` and its references. You can also copy [the complete directory](skills/introspection-180) manually. Reload the host and ask it to use `introspection-180`. For continuous instruction coverage, configure the host to include the skill at the start of each task and retain its state between iterations.

A text-only host can follow the worksheet. Automatic blocking requires a host that can intercept calls before execution. Persistent recall requires storage.

### Hermes

Use the actual Hermes profile directory. Start with a clean profile if another version is already installed. This command installs both the skill and plugin.

```sh
python install.py --hermes-home "/path/to/hermes/profile"
```

In that profile's `config.yaml`, add `introspection-180` once to the existing `plugins.enabled` list. Preserve other entries and make sure it is absent from `plugins.disabled`.

```yaml
plugins:
  enabled:
    - introspection-180
```

Reload Hermes in a new session. Ask it to call `introspection_180` with `{"action":"status"}` and then `{"action":"contract"}`. A fresh case starts in `S0`. The adapter requires lifecycle hooks, a system prompt section, tool registration and `llm_request` middleware. The installer does not edit configuration or start Hermes. It refuses to overwrite a different installation.

### Python agents

Run the example from this checkout or install the package in your own virtual environment with `python -m pip install .`. The package provides the runtime and demo. The skill installer runs from the checkout.

```python
from introspection_180 import Runtime

runtime = Runtime(".i180")
turn = dict(session_id="report-42", turn_id="turn-1", sender_id="local-user")
runtime.event("pre_llm_call", user_message="Read every row of the report", **turn)


def execute(call_id, name, args, authorized_dispatch):
    call = dict(**turn, tool_call_id=call_id, tool_name=name, args=args)
    decision = runtime.event("pre_tool_call", **call)
    if decision and decision.get("action") == "block":
        return decision
    try:
        result = authorized_dispatch(name, args)
    except Exception as exc:
        runtime.event(
            "post_tool_call", status="error", error_type=type(exc).__name__, result={}, **call
        )
        raise
    runtime.event("post_tool_call", status="ok", result=result, **call)
    return result
```

See [the working host example](examples/host.py) for iteration reminders, semantic failures, the gate and turn closure. Run it with `python -m examples.host`. Expose only the control tool described by `SCHEMA` to the model. The host owns identities, event order, tool permissions and results. Make the host honor every block. Keep existing authorization and execution controls in place.

### Other languages

```sh
python -m introspection_180 serve --state .i180
```

Keep the process alive across each turn. Write one JSON object per line and read one reply per line. Try these messages in order.

```jsonl
{"event":"pre_llm_call","session_id":"demo","turn_id":"1","user_message":"Read every report row"}
{"event":"control","session_id":"demo","action":"failure","data":{"strategy":"Request all rows","actual":"100 of 120","gap":"20 rows missing"}}
{"event":"control","session_id":"demo","action":"failure","data":{"strategy":"Increase limit","actual":"Same 100 rows","gap":"Still 20 missing"}}
{"event":"pre_tool_call","session_id":"demo","turn_id":"1","tool_call_id":"3","tool_name":"submit_report","args":{}}
{"event":"control","session_id":"demo","action":"status"}
```

The fifth request returns `result.action = "block"`. An `ok` response only tells you the bridge processed the event. On a block or protocol error, do not run the tool. This trusted bridge never executes tools itself. Keep it private to your host process.

## What happens after the alarm?

1. **Reconstruct the case.** Return to the user's objective, constraints, chronology, initial conditions, hypotheses, decisions, actual results and downstream effects.
2. **Map the problems.** Check perception, interpretation, logic, communication, strategy, execution and validation. Connect each finding to an observation. Trace reinforcing and mitigating feedback.
3. **Find one root word.** Challenge it with the least well explained failure. Choose its operational opposite and define what would disprove the change.
4. **Rebuild seven rules.** Change what the agent observes, assumes, researches, communicates, decides, executes and verifies.
5. **Restart from the original objective.** Test the original failure and a separate case. Preserve every constraint.
6. **Review the result at turn close.** Only measured, supported outcomes can become reusable lessons. New evidence can invalidate a lesson.

Read [the full skill](skills/introspection-180/SKILL.md), [all 12 control actions](skills/introspection-180/references/actions.md), [the complete example record](introspection_180/example.json) and [the original French guide](skills/introspection-180/references/protocole-fr.md). The README and primary skill are in English. The runtime retains some French diagnostics and field names for compatibility with the original protocol.

## Verification and limits

```sh
python -m unittest discover -s tests -v
```

The runtime records technical failures. The host or agent must report semantic failures, such as an incomplete result returned with a successful exit code. Permission denials and cancellations do not count as failed solutions. Repeated failures of the same read can trigger a pause. Different authorized observations can continue.

The default durable validation paths cover simple rational arithmetic and recognized verbose pytest output. Additional checks can inspect complete CSV or notebook observations, test assertions, scientific source excerpts and other supported inputs. Test names, static checks and source matches cannot prove general correctness. An unsupported claim should remain open. A measured success never certifies the entire causal diagnosis.

Keep state outside the repository. SQLite retains local case history and scoped reminders. Redaction is best effort. Pass short, sanitized observations and never send secrets, private reasoning, whole transcripts or proprietary code as diagnostic fields. Use separate state directories for separate trust boundaries. Review [the integration contract](INTEGRATION.md) before connecting production tools.

## Origins

The design draws on the Palo Alto systemic approach to attempted solutions and feedback. The two-failure trigger, single-word reversal and seven operating rules are conventions of this agent protocol. See [the original methodological notes](skills/introspection-180/references/approche-systemique.md).

[MIT license](LICENSE)
