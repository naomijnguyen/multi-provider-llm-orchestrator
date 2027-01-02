# Test log

> Protects the provider layer and the safety rules, using made-up provider replies.

## Conversation safety update

The local offline suite passed 36 tests, including 16 bot safety tests in `tests/test_club_safety.py`. The checks use temporary SQLite databases, synthetic Discord events and mocked provider responses. They exercise sequential peer replies, scoped history, incomplete generations, draft gating, a concurrent budget race, daily rollover, failure pause and owner controls. No live delivery, provider billing or server permissions were tested.

Run `python -m unittest discover -s tests -v` to repeat the suite.

## Earlier baseline

**Earlier baseline: Passed** · December 30, 2026 · version `51ef594`

| Suite | What it checks | Result | Passed | Failed | Skipped | Time |
|---|---|---|---|---|---|---|
| Offline tests | Provider replies, errors, limits and who may run commands. | Passed | 20 | 0 | 0 | 4.3s |
| Python names | Files only use functions and settings that their neighbors still define. | Passed | 25 | 0 | 0 | 0.2s |

## Not covered yet

- No test connects to Discord or a real AI provider.

## Every test

<details><summary>Offline tests (20)</summary>

`python -m unittest discover -s tests -v`

- Passed: test_anthropic_empty_text_is_error (AdapterTests)
- Passed: test_anthropic_mixed_blocks_preserve_text_order_and_metadata (AdapterTests)
- Passed: test_anthropic_no_thinking_is_zero_not_unknown (AdapterTests)
- Passed: test_anthropic_signature_only_thinking_has_unknown_length (AdapterTests)
- Passed: test_both_token_parameters_rejected_returns_error (AdapterTests)
- Passed: test_compat_empty_text_is_error_preserving_metadata (AdapterTests)
- Passed: test_compat_metadata_and_provider_token_cap (AdapterTests)
- Passed: test_compat_missing_metadata_remains_unknown (AdapterTests)
- Passed: test_compat_zero_tokens_and_extra_reasoning_fields (AdapterTests)
- Passed: test_default_limit_and_text_only_wrapper (AdapterTests)
- Passed: test_max_len_clips_only_when_needed_and_none_preserves_all (AdapterTests)
- Passed: test_missing_configuration_never_constructs_client (AdapterTests)
- Passed: test_provider_configuration_and_client_reuse (AdapterTests)
- Passed: test_sdk_exceptions_return_error_without_exception_detail (AdapterTests)
- Passed: test_unrelated_bad_request_does_not_retry (AdapterTests)
- Passed: test_reaction_never_publishes_or_reads_database (RuntimeSafetyTests)

</details>

<details><summary>Python names (25)</summary>

Shared check `python-names`

25 files checked.

</details>

## History

| Date | Version | Result | Passed | Failed | Skipped |
|---|---|---|---|---|---|
| 2026-12-30 10:30 | `51ef594` | Passed | 45 | 0 | 0 |
