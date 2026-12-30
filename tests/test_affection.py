"""Shared affection behaviour without a live database or Fluxer account."""
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from funtions import affection as actions


def user(uid):
    return SimpleNamespace(id=uid, mention=f"<@{uid}>")


class AffectionTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = SimpleNamespace(user=user(9))
        self.ctx = SimpleNamespace(
            author=user(1), mentions=[user(3), user(2), user(4), user(9), user(1)],
            guild=SimpleNamespace(id=10), channel_id=20, reply=AsyncMock(),
        )
        self.record = self.enterContext(patch.object(actions.database, "record_affection", return_value=set()))
        self.templates = {
            "messages": "{user} greets {target}",
            "group": "{count} friends: {target}",
            "reciprocal": "Hello back, {target}",
            "reciprocal_group": "Hello back to all {count}: {target}",
        }
        self.enterContext(patch.dict(actions.MESSAGES, greet=self.templates))

    async def send(self, who, name="greet"):
        await actions.affection(self.bot, self.ctx, who, name)
        return self.ctx.reply.await_args.args[0]

    async def test_group_order_duplicates_and_implicit_reply_mentions(self):
        text = await self.send("<@!2>, <@3> and <@4> <@2>")
        self.assertEqual(text, "3 friends: <@2>, <@3> and <@4>")
        self.record.assert_called_once_with(10, "greet", 1, ["2", "3", "4"])

    async def test_mixed_and_all_returned(self):
        self.record.return_value = {"3"}
        self.assertEqual(await self.send("<@2> <@3>"), "<@1> greets <@2>\nHello back, <@3>")
        self.record.return_value = {"2", "3"}
        self.assertEqual(await self.send("<@2> <@3>"), "Hello back to all 2: <@2> and <@3>")
        del self.templates["reciprocal_group"]
        self.assertEqual(await self.send("<@2> <@3>"), "Hello back, <@2> and <@3>")

    async def test_optional_templates_and_grammar(self):
        self.templates.clear()
        self.templates["messages"] = "{target} {is_or_are} nice"
        self.assertEqual(await self.send("<@2>"), "<@2> is nice")
        self.assertEqual(await self.send("<@2> <@3>"), "<@2> and <@3> are nice")
        self.record.assert_not_called()

    async def test_special_targets_and_names_do_not_record(self):
        for who in (None, "@here", "@everyone", "<@!1>", "<@9>", "a friend"):
            self.assertTrue(await self.send(who, "hug"))
        self.assertNotIn("@everyone", await self.send("a friend and @everyone"))
        self.record.assert_not_called()

    async def test_dm_and_database_outage(self):
        self.ctx.guild = None
        self.record.side_effect = RuntimeError("unavailable")
        with self.assertLogs(actions.log, level="WARNING"):
            self.assertEqual(await self.send("<@2>"), "<@1> greets <@2>")
        self.record.assert_called_once_with("dm-20", "greet", 1, ["2"])

    async def test_file_and_text_in_one_reply(self):
        self.templates["messages"] = {"text": "Hi {target}", "file": "hi.gif"}
        self.record.return_value = {"3"}
        self.assertEqual(await self.send("<@2> <@3>"), "Hi <@2>\nHello back, <@3>")
        self.assertEqual(self.ctx.reply.await_args.kwargs["file"].filename, "hi.gif")
        self.ctx.reply.return_value.delete.assert_awaited_once()
