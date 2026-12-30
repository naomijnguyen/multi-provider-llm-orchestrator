# Changelog

This file records notable changes to Multi-Provider LLM Orchestrator.

## Unreleased

### Added

- `.env.example` now lists the optional `DISCORD_CATEGORY` and `EXPORT_PATH` settings.
- Added comments that mark code shared with a sibling project and note where the two versions differ.

### Changed

- The response measures, recalculation, response record, database connection and message splitting now come from one shared source, copied into `src/_shared`. Behavior is unchanged.

## v0.1.0 - 2026-09-12

The first public source-inspection release. See the [release notes](docs/RELEASE.md) for the checks behind it.

### Added

- Discord workflows for reading articles, discussing them and reviewing draft comments.
- One shared interface for Anthropic and OpenAI-compatible providers.
- An experiment runner that compares four prompt versions, plus a tool that recalculates text measures from saved results.
- Twenty offline tests that use made-up provider responses, so they need no accounts or API credits.
- A setup guide, an empty configuration template, tested dependency versions, and architecture, technical and research notes.

### Changed

- Scheduled work waits for the owner's `!club start` command, so connecting the bot does not start it.
- Generated messages cannot trigger Discord mentions.
- New experiment runs refuse to use an existing output folder, which protects earlier results.
- Provider connections are reused only for the same provider, address and credentials, and empty replies are reported as errors.

### Removed

- Removed publishing to outside sites and its credential settings. Draft comments stay in Discord for manual review.
