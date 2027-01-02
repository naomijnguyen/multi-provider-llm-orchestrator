"""End-to-end bot decisions with synthetic events, providers and disposable databases."""
import asyncio
import os
import socket
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import httpx
import openai

with patch.dict(os.environ, {}, clear=True), patch("dotenv.load_dotenv"):
    from src import bot, db, models
    from src.club_safety import Budget, Halt, memory_path
    from src.config import Config


def answer(text="complete", reason="stop"):
    return models.Generation(text, reason, len(text), False)


class ClubSafety(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("offline")))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.cfg = Config(db_path=str(Path(folder) / "club.db"), guild_id=1, owner_id=2)
        self.room = NS(id=10, name="reading-room", history=Mock(side_effect=AssertionError),
                       send=AsyncMock())
        self.chat = NS(id=11, name="gossip", send=AsyncMock())
        self.club = await self.new_bot(self.cfg)
        self.enterContext(patch("src.scraper.scrape_feed", return_value=[]))
        self.enterContext(patch("src.bot.asyncio.sleep", new=AsyncMock()))
        self.post = self.enterContext(patch("src.bot.post_as_model", new=AsyncMock(return_value=NS(id=3))))
        self.draft = self.enterContext(patch("src.bot.post_draft", new=AsyncMock(return_value=NS(id=4))))
        self.generate = self.enterContext(patch("src.bot.generate_detailed", new=AsyncMock(return_value=answer())))

    async def new_bot(self, config):
        club = bot.BookClubBot(config)
        self.addAsyncCleanup(club.close)
        await club.setup_hook()
        club.club_channels = {"reading-room": self.room, "gossip": self.chat, "drafts": NS(id=12)}
        return club

    def message(self, i, channel=None):
        return NS(id=i, author=NS(id=2, bot=False), guild=NS(id=1), webhook_id=None,
                  channel=channel or self.room, content=f"owner-{i}")

    def article(self, club):
        path = club.store(self.room)
        key = db.insert_post(path, lw_id="p", title="article-marker", url="https://example.org",
                             author=None, published_at=None, content="body")
        return path, key

    def inputs(self):
        return [call.args[3] for call in self.generate.await_args_list]

    async def test_peer_turns_notes_and_current_round_only_draft(self):
        path, key = self.article(self.club)
        db.insert_response(path, post_id=key, model_name="old", response_text="old-marker")
        for i, m in enumerate(self.cfg.models):
            self.club.club_channels[m.name + "-notes"] = NS(id=20+i)
        self.generate.side_effect = [answer(f"reply-{i}!") for i in range(13)]
        await self.club.process_new_posts()
        prompts = self.inputs()
        self.assertEqual(len(prompts), 13)
        for i in range(4, 9):
            self.assertNotIn("old-marker", prompts[i])
            self.assertEqual([j for j in range(8) if f"reply-{j}!" in prompts[i]], list(range(4, i)))
        for prompt in prompts[9:]:
            self.assertNotIn("article-marker", prompt)
            self.assertNotIn("reply-", prompt)
        self.draft.assert_awaited_once()
        self.assertEqual(db.get_post(path, key)["status"], "discussed")
        self.assertFalse(db.claim_post(path, key))

    async def test_scoped_gossip_survives_restart_but_excludes_legacy_and_other_scopes(self):
        db.init_db(self.cfg.db_path)
        db.insert_response(self.cfg.db_path, post_id=None, model_name="old",
                           response_type="gossip", response_text="legacy")
        self.generate.return_value = answer("original")
        await self.club._generate_gossip()
        self.assertTrue(all("legacy" not in p and "original" not in p for p in self.inputs()))
        self.generate.return_value = answer("new")
        for changed in ({"guild_id": 9}, {"owner_id": 7}, {"club_session": "other"}, {}):
            other = await self.new_bot(replace(self.cfg, **changed))
            if not changed:
                other.club_channels["gossip"] = NS(id=99)
            await other._generate_gossip()
            self.assertTrue(all("original" not in p for p in self.inputs()[-4:]))
        reopened = await self.new_bot(self.cfg)
        await reopened._generate_gossip()
        self.assertTrue(all(p.count("original") == 4 for p in self.inputs()[-4:]))

    async def test_only_owner_and_delivered_replies_enter_chat(self):
        for field, value in (("guild", NS(id=8)), ("author", NS(id=2, bot=True)),
                             ("author", NS(id=8, bot=False)), ("webhook_id", 88),
                             ("channel", NS(name="reading-room", id=50))):
            msg = self.message(9)
            setattr(msg, field, value)
            await self.club.on_message(msg)
        self.generate.assert_not_called()
        self.generate.return_value = answer("peer-marker")
        await self.club.on_message(self.message(10))
        await self.club.on_message(self.message(10))
        self.assertEqual(self.generate.await_count, 4)
        self.assertEqual(len(set(self.inputs())), 1)
        await self.club.on_message(self.message(11))
        self.assertIn("owner-10", self.inputs()[-1])
        self.assertIn("peer-marker", self.inputs()[-1])
        await self.club.on_message(self.message(12, self.chat))
        self.assertNotIn("peer-marker", self.inputs()[-1])
        self.assertNotIn("owner-10", self.inputs()[-1])
        self.room.history.assert_not_called()

    async def test_partial_discussion_filtered_before_peer_and_draft(self):
        path, key = self.article(self.club)
        self.generate.side_effect = [
            answer("failed marker", "error"), answer("valid marker"), answer(" ", "stop"),
            answer("incomplete marker", "length"), *[answer("chat") for _ in range(4)]
        ]
        await self.club.process_new_posts()
        self.assertIn("valid marker", self.inputs()[3])
        self.assertNotIn("failed marker", "".join(self.inputs()))
        self.assertEqual(db.get_post(path, key)["status"], "partial")
        self.assertEqual([r["response_text"] for r in db.get_responses_for_post(path, key)],
                         ["valid marker"])
        self.draft.assert_not_called()

    async def test_no_valid_speakers_no_draft_or_success(self):
        club = await self.new_bot(replace(self.cfg, models=self.cfg.models[:2]))
        path, key = self.article(club)
        self.generate.return_value = answer("error marker", "error")
        await club.process_new_posts()
        self.assertEqual(db.get_post(path, key)["status"], "failed")
        self.assertFalse(db.get_responses_for_post(path, key))
        self.draft.assert_not_called()
        self.post.assert_not_called()

    async def test_failed_draft_not_saved_or_sent(self):
        path, key = self.article(self.club)
        self.generate.side_effect = [answer()]*4 + [answer("bad", "error")] + [answer()]*4
        await self.club.process_new_posts()
        self.draft.assert_not_called()
        self.assertEqual(db.get_post(path, key)["status"], "draft_failed")
        self.assertFalse(db.get_responses_for_post(path, key, "draft"))

    async def test_circuit_breaker_blocks_after_restart_until_resumed(self):
        self.generate.return_value = answer("bad", "error")
        self.assertIn("Paused", await self.club._generate_gossip())
        restarted = await self.new_bot(self.cfg)
        await restarted.on_message(self.message(100))
        self.assertEqual(self.generate.await_count, 3)
        self.assertFalse(db.get_recent_gossip(self.club.store(self.chat)))
        restarted.budget.set_paused(False)
        self.generate.return_value = answer()
        await restarted._generate_gossip()
        self.assertEqual(self.generate.await_count, 7)

    async def test_busy_rejected_and_pause_discards_inflight(self):
        entered, release = asyncio.Event(), asyncio.Event()

        async def blocked(*args, **kwargs):
            entered.set()
            await release.wait()
            return answer()

        self.generate.side_effect = blocked
        first = asyncio.create_task(self.club._generate_gossip())
        await asyncio.wait_for(entered.wait(), 2)
        self.assertIn("busy", await self.club.process_new_posts())
        await self.club.on_message(self.message(40))
        self.club.budget.set_paused(True)
        self.club.budget.set_paused(False)
        release.set()
        self.assertIn("controls changed", await first)
        self.generate.assert_awaited_once()
        self.post.assert_not_called()

    async def test_run_cap_counts_failed_requests_and_protects_next_post(self):
        club = await self.new_bot(replace(self.cfg, club_run_limit=2))
        path, key = self.article(club)
        self.generate.side_effect = [answer("bad", "error"), answer()]
        self.assertIn("Per-run", await club.process_new_posts())
        self.assertEqual(self.generate.await_count, 2)
        self.assertEqual(db.get_post(path, key)["status"], "interrupted")
        self.assertFalse(db.claim_post(path, key))
        self.draft.assert_not_called()

    async def test_daily_shared_across_sessions_and_rollover(self):
        cfg = replace(self.cfg, club_daily_limit=4)
        club = await self.new_bot(cfg)
        await club.on_message(self.message(1))
        other = await self.new_bot(replace(cfg, club_session="next"))
        self.assertIn("Daily", await other._generate_gossip())
        self.assertEqual(self.generate.await_count, 4)
        with patch("src.club_safety.today", return_value="2080-02-02"):
            await other._generate_gossip()
        self.assertEqual(self.generate.await_count, 8)

    async def test_last_slot_atomic_across_connections(self):
        cfg = replace(self.cfg, club_daily_limit=1)
        budgets = [Budget(cfg) for _ in range(6)]
        for budget in budgets:
            budget.begin()

        def try_reserve(budget):
            try:
                budget.reserve()
                return 1
            except Halt:
                return 0

        results = await asyncio.gather(*(asyncio.to_thread(try_reserve, b) for b in budgets))
        self.assertEqual(sum(results), 1)

    async def test_fallback_requires_second_reservation_and_sdk_retries_disabled(self):
        cfg = replace(self.cfg, club_run_limit=1, openai_key="synthetic")
        model = replace(cfg.models[1], model_id="offline")
        budget = Budget(cfg)
        budget.begin()
        budget.reserve()
        response = httpx.Response(400, request=httpx.Request("POST", "https://example.invalid"))
        call = AsyncMock(side_effect=openai.BadRequestError("Use max_completion_tokens",
                                                           response=response, body=None))
        with (patch.dict(models._CLIENTS, {}, clear=True),
              patch.dict(models._TOKEN_PARAM, {}, clear=True),
              patch.object(models.openai, "AsyncOpenAI",
                           return_value=NS(chat=NS(completions=NS(create=call)))) as factory):
            with self.assertRaises(Halt):
                await models.generate_detailed(cfg, model, "system", "text", budget=budget)
            self.assertEqual(factory.call_args.kwargs["max_retries"], 0)
            call.assert_awaited_once()

    async def test_invalid_settings_and_zero_budget(self):
        with self.assertRaises(ValueError):
            memory_path(replace(self.cfg, club_session="../"), 5)
        with self.assertRaises(ValueError):
            Budget(replace(self.cfg, club_daily_limit=-1))
        club = await self.new_bot(replace(self.cfg, club_run_limit=0))
        path, key = self.article(club)
        await club.process_new_posts()
        self.assertEqual(db.get_post(path, key)["status"], "new")
        self.generate.assert_not_called()

    async def test_owner_controls_and_status(self):
        from src.main import build_bot

        club = build_bot(self.cfg)
        self.addAsyncCleanup(club.close)
        await club.setup_hook()
        ctx = NS(author=NS(id=2), guild=NS(id=1), send=AsyncMock())
        command = club.get_command("club")
        check, = command.checks
        self.assertTrue(check(ctx))
        self.assertFalse(check(NS(author=NS(id=4), guild=ctx.guild)))
        self.assertFalse(check(NS(author=ctx.author, guild=NS(id=9))))
        await command.callback(ctx, "pause")
        self.assertIn("paused", (await self.club._generate_gossip()).lower())
        await command.callback(ctx, "status")
        self.assertIn("0/64", ctx.send.await_args.args[0])
        await command.callback(ctx, "resume")
        await self.club._generate_gossip()
        self.assertEqual(self.generate.await_count, 4)
        self.assertEqual(club.allowed_mentions.to_dict()["parse"], [])

    async def test_failed_owner_input_not_retained(self):
        club = await self.new_bot(replace(self.cfg, models=self.cfg.models[:2]))
        self.generate.return_value = answer("problem", "error")
        await club.on_message(self.message(80))
        self.generate.return_value = answer()
        await club.on_message(self.message(81))
        self.assertNotIn("owner-80", self.inputs()[-1])
        self.assertNotIn("problem", self.inputs()[-1])

    async def test_real_adapter_with_synthetic_provider_failure(self):
        cfg = replace(self.cfg, models=[replace(self.cfg.models[0], model_id="offline")],
                      anthropic_key="synthetic")
        club = await self.new_bot(cfg)
        call = AsyncMock(side_effect=RuntimeError("private detail"))
        with (patch.object(bot, "generate_detailed", models.generate_detailed),
              patch.dict(models._CLIENTS, {}, clear=True),
              patch.object(models.anthropic, "AsyncAnthropic",
                           return_value=NS(messages=NS(create=call))) as factory,
              self.assertLogs(models.log, level="ERROR") as logs):
            await club._generate_gossip()
        self.assertNotIn("private detail", str(logs.output))
        self.assertEqual(factory.call_args.kwargs["max_retries"], 0)
        self.assertEqual(club.budget.used, 1)
        self.assertFalse(db.get_recent_gossip(club.store(self.chat)))
        self.post.assert_not_called()
