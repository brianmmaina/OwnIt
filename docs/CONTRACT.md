# Contract v1 (draft)

Fix these in sprint 0; bump `CONTRACT_VERSION` in `src/explain/__init__.py` on any breaking change.

## plan.md

```markdown
## #3 Add retry with backoff to the fetch client
- intent: transient 5xx should not fail the sync job
- touches: src/net/client.py, tests/net/test_client.py
- acceptance: retries 3x on 5xx, never on 4xx; test covers both
- depends-on: #1
- risk: public-api
```

## Ledger events

TODO: one JSON example per type in `explain.ledger.EVENT_TYPES`.

## MCP tools

TODO: request and reply for plan_next, commit_step, inbox, batch_get.

## CLI --json

TODO: output of status, verdict, ask; exit codes 0, 2, 3, 5, 6, 8.
