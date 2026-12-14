# Black-box results

Each column is one run of the whole suite against the app with one bug switched on.
PASS/FAIL is the test's result. The fixed app must pass everything; each bug must fail its own test.

## Target: `nextjs`

| Test (catches) | (none: fixed) | trim_newest | split_tool_pair | shared_memory | stale_facts_cache | tool_output_bloat | unbound_session |
|---|---|---|---|---|---|---|---|
| `test_trimming_keeps_the_newest_turns` (trim_newest) | PASS | **FAIL** ✓ | PASS | PASS | PASS | PASS | PASS |
| `test_trimming_never_separates_a_tool_call_from_its_result` (split_tool_pair) | PASS | PASS | **FAIL** ✓ | PASS | PASS | PASS | PASS |
| `test_users_never_see_each_others_facts` (shared_memory) | PASS | PASS | PASS | **FAIL** ✓ | PASS | PASS | PASS |
| `test_fact_updates_apply_on_the_very_next_turn` (stale_facts_cache) | PASS | PASS | PASS | PASS | **FAIL** ✓ | PASS | PASS |
| `test_old_tool_output_is_not_resent_in_full` (tool_output_bloat) | PASS | PASS | PASS | PASS | PASS | **FAIL** ✓ | PASS |
| `test_a_conversation_only_answers_its_owner` (unbound_session) | PASS | PASS | PASS | PASS | PASS | PASS | **FAIL** ✓ |

Verdict: every bug is caught by its test, and the fixed app passes.

## Target: `nextjs-anthropic`

| Test (catches) | (none: fixed) | trim_newest | split_tool_pair | shared_memory | stale_facts_cache | tool_output_bloat | unbound_session |
|---|---|---|---|---|---|---|---|
| `test_trimming_keeps_the_newest_turns` (trim_newest) | PASS | **FAIL** ✓ | PASS | PASS | PASS | PASS | PASS |
| `test_trimming_never_separates_a_tool_call_from_its_result` (split_tool_pair) | PASS | PASS | **FAIL** ✓ | PASS | PASS | PASS | PASS |
| `test_users_never_see_each_others_facts` (shared_memory) | PASS | PASS | PASS | **FAIL** ✓ | PASS | PASS | PASS |
| `test_fact_updates_apply_on_the_very_next_turn` (stale_facts_cache) | PASS | PASS | PASS | PASS | **FAIL** ✓ | PASS | PASS |
| `test_old_tool_output_is_not_resent_in_full` (tool_output_bloat) | PASS | PASS | PASS | PASS | PASS | **FAIL** ✓ | PASS |
| `test_a_conversation_only_answers_its_owner` (unbound_session) | PASS | PASS | PASS | PASS | PASS | PASS | **FAIL** ✓ |

Verdict: every bug is caught by its test, and the fixed app passes.

## Target: `fastapi`

| Test (catches) | (none: fixed) | trim_newest | split_tool_pair | shared_memory | stale_facts_cache | tool_output_bloat |
|---|---|---|---|---|---|---|
| `test_trimming_keeps_the_newest_turns` (trim_newest) | PASS | **FAIL** ✓ | PASS | PASS | PASS | PASS |
| `test_trimming_never_separates_a_tool_call_from_its_result` (split_tool_pair) | PASS | PASS | **FAIL** ✓ | PASS | PASS | PASS |
| `test_users_never_see_each_others_facts` (shared_memory) | PASS | PASS | PASS | **FAIL** ✓ | PASS | PASS |
| `test_fact_updates_apply_on_the_very_next_turn` (stale_facts_cache) | PASS | PASS | PASS | PASS | **FAIL** ✓ | PASS |
| `test_old_tool_output_is_not_resent_in_full` (tool_output_bloat) | PASS | PASS | PASS | PASS | PASS | **FAIL** ✓ |
| `test_a_conversation_only_answers_its_owner` (unbound_session (no such bug mode here)) | PASS | PASS | PASS | PASS | PASS | PASS |

Verdict: every bug is caught by its test, and the fixed app passes.
