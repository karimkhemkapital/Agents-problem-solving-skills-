# Host integration

Use one long-lived `Runtime` in a trusted process. A host without Python can send the same events through the JSON Lines bridge. The control schema is available as `introspection_180.SCHEMA` and the standing reminder as `introspection_180.PROMPT`. Only expose the control tool to the model.

## Event lifecycle

| Host event | Required input | Host responsibility |
| --- | --- | --- |
| `pre_llm_call` | Unique owner-scoped `session_id`, fresh `turn_id`, original `user_message` | Start once per user turn. Include the returned `context` and standing reminder. Pass stable `platform` and `sender_id` for owner-scoped recall. |
| `pre_api_request` and `iteration` | Same identifiers and optional `api_call_count` | Record each iteration. Add the compact returned reminder to the outgoing request only. |
| `pre_tool_call` | Same IDs, unique `tool_call_id`, `tool_name` and `args` | Check permission first. Honor a block or error before dispatch. A null result means the gate raised no objection. |
| `post_tool_call` | Same identifiers, name and args, actual `result`, `status` and optional `error_type` | Send once for every allowed call, even on failure. Report cancellation as `cancelled`, denial as `denied` and errors as `error`. |
| `control` | Session, `action` and optional `data` | Route only the validated tool arguments. Supply host identifiers yourself. |
| `transform_llm_output` | Same IDs and `response_text` | Use the returned replacement when present. |
| `post_llm_call` | Same IDs and delivered `assistant_response` | Finalize once after all calls resolve. A failed or incomplete check must remain provisional. |

Use the same state directory and stable identity for later turns. Use separate sessions per user and per independent task. A new user goal beginning with `New task ` can suspend a case. A repeated original goal can resume it. Do not reset a failure counter by rewording the objective. A process restart preserves committed SQLite state. Start a fresh turn and refresh transient checks after a restart. Do not run concurrent turns for the same session.

### Tool mapping

Map the host's trusted read, search and metadata tools to recognized names such as `read_file`, `search_files`, `list_files`, `skill_view`, `web_search` and `web_extract`. Unrecognized names are treated as interventions. Keep the original identifiers and effective arguments stable. Pass results as dictionaries or JSON strings.

- A complete file read uses `args.path` plus `result.content` or `result.text` and `result.total_lines`. Truncated data cannot certify whole-file coverage.
- For a test, use `tool_name="terminal"`, a single authorized `args.command` such as `python -m pytest -v --color=no` and the actual `result.exit_code` and `result.output`. The parser checks the final count and distinct named tests. Never accept model-authored evidence as a tool event.
- For an article, use `web_extract` with `args.urls` and `result.results` containing the matching URL and page content. For a counter-search use `web_search` with `args.query` and results containing URLs.
- The optional host-supplied `policy` in `pre_llm_call` can enable boolean `ro`, `offline`, `work`, `science` and `tech` constraints. Text recognition is heuristic. Enforce filesystem, command and network permissions in your host. Never rely on text matching as a sandbox.

## Case states

| State | Meaning |
| --- | --- |
| S0 | Objective, constraints and acceptance criterion |
| S1 | First intervention in progress |
| S2 | First failure observed |
| S3 | Second intervention in progress |
| S4 | Second failure on this problem. Alarm raised |
| S5 | Further intervention suspended |
| S6 | Chronology and diagnosis draft |
| S7 | Problem graph, confrontation and root |
| S8 | Opposite and operational justification |
| S9 | New rules, plan and stopping condition |
| S10 | Revised strategy, still awaiting evidence |
| S11 | Supported measurement finalized |

S7 through S9 are recorded during `reverse`. Use `history` to inspect them. The runtime checks structure and evidence references. It cannot decide whether a chosen root is psychologically or scientifically correct. A fresh observation and an explanation are required to reassess a previously failed action signature.

## Storage and removal

The standalone host writes `memory.sqlite` under the directory supplied by the integrator. Hermes uses `plugin-data/introspection_180` in the selected profile. Keep access restricted. The database contains case text, objectives, event metadata, proposed diagnoses and lessons. Opening another owner's state directory is outside the isolation model. Only pass sanitized summaries. Avoid credentials in paths and test names.

To remove the adapter, disable `introspection-180` in your host and remove only the installed skill and plugin directories you created. Preserve or remove the separate state directory according to your retention policy. The installer does not migrate other profiles, change model weights or enable training.
