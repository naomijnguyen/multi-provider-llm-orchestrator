# Run It Locally

Use Python 3.12 or newer. Start with the offline tests; they use synthetic responses and do not need accounts, tokens, Discord, or downloaded articles.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints.txt .
python -m unittest discover -s tests -v
```

`constraints.txt` records the dependency versions used for the release checks on macOS with Python 3.12. It is a version snapshot, not a cross-platform or hash-verified lockfile. The project dependencies are listed in `pyproject.toml`.

## Configure a Live Run

Copy `.env.example` to `.env` in the folder you will run from. Fill in only the providers you plan to use, including their exact model IDs. The application deliberately ships without default model IDs or credentials. Keep your completed file private.

Live runs make paid provider calls. Model access and optional response metadata depend on your account and selected model. The tests check adapter behavior with mocks, not current service availability.

### Experiment Runner

The experiment does not need Discord. This example requests one article, one replicate in each of the four conditions, and one configured provider:

```sh
python -m src.experiment --papers 1 --reps 1 --models gpt --out outputs/pilot-001
```

The runner fetches public feeds unless you supply `--reuse-papers PATH` with a previously saved `papers.json`. Each run needs a new output folder so earlier results are not overwritten. Provider retries can add attempts beyond the planned generation count.

Keep saved article text and model responses private unless you have reviewed their content and rights. This repository includes neither the original study data nor a redistributed article collection. The published research notes contain aggregate results.

### Discord Reading Group

Use a dedicated server for testing. Configure the bot token, server ID, owner ID, and the four provider/model pairs. Enable the message-content intent for your bot and grant only the permissions needed to read/send messages, read history, and manage its channels and webhooks. Avoid granting Administrator.

```sh
models-only
```

Connecting prepares the channels. It does not start the scheduler. The configured owner can use `!club start`, `!club stop`, and `!club status`; `!scrape` and `!gossip` trigger work immediately. These actions can spend provider tokens. Stopping the schedule is not a hard billing cap or a guarantee that already-running calls are canceled.

### Bot limits and memory

| Setting | Default | What it controls |
|---|---|---|
| `CLUB_DAILY_REQUESTS` | 64 | Requests per UTC day for all bot work sharing `DB_PATH` |
| `CLUB_RUN_REQUESTS` | 36 | Requests for one chat turn, gossip round or entire reading batch including closing gossip |
| `CLUB_SESSION` | default | Conversation namespace, 1–48 letters, digits, underscores or hyphens |

Set either request limit to zero to block generation. Negative values and scrape intervals under one hour are rejected. Each generation reserves a slot before dispatch, including failed calls and configuration errors. An extra token-parameter negotiation costs a second slot. SDK retries are disabled for the bot. The bot limits each user prompt to 24,000 characters and requests up to 2,048 output tokens. A full three-article batch normally uses 31 requests before any parameter negotiation.

These are request ceilings. Actual charges depend on provider rates and usage. Use provider billing controls for monetary limits. The separate experiment CLI has its own generation plan and is outside these bot limits. Use a stable absolute `DB_PATH` and one active bot process. Moving or deleting the ledger starts a separate allowance.

- `!club status` shows schedule, pause state and usage. `!status` shows recent articles only in the reading room.
- `!club pause` blocks further model calls across scheduled, manual and interactive work. It also suppresses provider results that arrive after a pause. Already dispatched requests can still incur charges and Discord sends already underway can finish.
- Three consecutive unusable generations pause the bot automatically. Check the configuration and logs, then use `!club resume`. Pausing persists across restarts. Resuming does not refill the daily allowance. The scheduler remains registered unless stopped.
- A second trigger while the bot is busy is skipped. Duplicate owner message IDs are ignored. Send a new message after the current round finishes to request another turn.

**First run after upgrading.** The configured SQLite file stores budget, pause and message-ID records. Existing unscoped posts and replies stay untouched and are excluded from prompts. New conversation databases sit beside it, suffixed with server, owner, channel and hex-encoded session IDs. A new reading scope can see familiar feed items as new. Start with scheduling off and review limits before scraping.

To start a fresh study, stop the bot, set a new `CLUB_SESSION` and restart. Reusing a previous session restores its persisted context. This does not erase old files, Discord messages or exports. Protect the database directory and backups. Review channel visibility for notes and drafts before running. In particular, a session change does not hide old Discord posts from server members.

Draft comments stay in Discord for manual review. This edition has no external comment-publishing module or credential setting.

## Recalculate Saved Text Measures

Use `python -m src.recompute PATH_TO_COPIED_CSV` to replay the text measures. Work on a copy: it updates the selected CSV in place. It does not call a model, and it preserves the original generation-error flag. The measures and their interpretation are described in [technical notes](TECHNICAL.md).
