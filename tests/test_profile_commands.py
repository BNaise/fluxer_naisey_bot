"""Offline checks for server-scoped profile commands. Run with unittest discover -s tests."""
import base64
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from funtions import profile_commands as commands
from funtions import profiles


class ProfileCommands(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guild = SimpleNamespace(id=21, owner_id=999)
        self.bot = SimpleNamespace(
            user=SimpleNamespace(id=42), get_prefix=AsyncMock(return_value="!!"),
            get_guild=lambda gid: self.guild if gid == 21 else None,
        )
        self.ctx = SimpleNamespace(guild=self.guild, author=SimpleNamespace(id=7),
                                   attachments=[], reply=AsyncMock())
        self.owner = "7"
        self.roles = [{"id": "21", "permissions": "0"},
                      {"id": "54", "name": "Admin", "permissions": "32"},
                      {"id": "55", "name": "Team", "permissions": str((1 << 42) | 8)}]
        self.assigned = []
        self.member = {"nick": "Old", "profile_flags": 0}
        self.edits = []
        http = patch.object(profiles, "rest", side_effect=self.fluxer)
        self.rest = http.start()
        self.addCleanup(http.stop)

    async def fluxer(self, bot, method, path, payload=None):
        if method == "GET" and path == "/guilds/21":
            return {"id": "21", "owner_id": self.owner, "roles": self.roles}
        if method == "GET" and path == f"/guilds/21/members/{self.ctx.author.id}":
            return {"user": {"id": str(self.ctx.author.id)}, "roles": self.assigned}
        if method == "GET":
            self.assertEqual(path, "/users/42/profile?guild_id=21")
            return {"user": {"id": "42", "username": "naisey"}, "user_profile": {},
                    "guild_member": dict(self.member), "guild_member_profile": {"bio": self.member.get("bio")}}
        self.assertEqual((method, path), ("PATCH", "/guilds/21/members/@me"))
        self.edits.append(payload)
        self.member.update(payload)
        return self.member

    async def send(self, command, args=""):
        self.ctx.content = "!!" + command + (" " + args if args else "")
        await commands.edit_server_profile(self.bot, self.ctx, command)

    async def test_owner_custom_prefix_and_resets(self):
        await self.send("nickname", "Little Cat")
        await self.send("bio", "First line\nSecond line")
        for name in ("nickname", "bio", "avatar", "banner"):
            await self.send(name, "RESET")
        self.assertEqual(self.edits, [
            {"nick": "Little Cat"}, {"bio": "First line\nSecond line"},
            {"nick": None}, {"bio": None}, {"avatar": None}, {"banner": None},
        ])

    async def test_administrator_can_edit_and_reset_until_role_removed(self):
        self.ctx.author.id = 17
        self.assigned = ["54", 55]
        await self.send("nickname", "Another Cat")
        await self.send("bio", "Admin bio")
        await self.send("banner", "reset")
        self.assigned = ["54"]  # Role name alone does not grant access.
        await self.send("nickname", "Should not stick")
        self.assertEqual(self.edits, [
            {"nick": "Another Cat"}, {"bio": "Admin bio"}, {"banner": None},
        ])
        self.assertIn("administrators", self.ctx.reply.await_args.args[0])

    async def test_everyone_role_and_permission_changes(self):
        self.ctx.author.id = 17
        self.roles[0]["permissions"] = 8
        await self.send("avatar", "reset")
        self.roles[0]["permissions"] = 0
        await self.send("banner", "reset")
        self.assertEqual(self.edits, [{"avatar": None}])

    async def test_unverified_membership_cannot_edit(self):
        self.ctx.author.id = 17
        for member in ({"user": {"id": "7"}, "roles": ["55"]},
                       {"user": {"id": "17"}, "roles": "55"}, {}):
            self.rest.side_effect = [{"id": "21", "owner_id": "7", "roles": self.roles}, member]
            await self.send("bio", "Ignore me")
            self.assertIn("verify", self.ctx.reply.await_args.args[0])
        self.assertFalse(self.edits)

    async def test_verify_live_owner_before_downloading_or_editing(self):
        self.ctx.author.id = self.guild.owner_id  # stale cached owner
        self.ctx.attachments = [object()]
        with patch.object(commands, "_image") as download:
            await self.send("avatar", "set")
            download.assert_not_called()
        self.ctx.attachments = []
        await self.send("bio", "reset")
        self.owner = None
        await self.send("nickname", "Ignore me")
        self.assertFalse(self.edits)
        self.assertIn("verify", self.ctx.reply.await_args.args[0])

    async def test_dm_partial_match_and_ambiguous_input(self):
        self.ctx.guild = None
        await self.send("nickname", "Other")
        self.ctx.guild = self.guild
        self.ctx.content = "!!biology club"
        await commands.edit_server_profile(self.bot, self.ctx, "bio")
        await self.send("bio")
        await self.send("avatar", "set https://example.org/file.png")
        self.ctx.attachments = [object(), object()]
        await self.send("banner", "set")
        await self.send("avatar", "reset")
        self.rest.assert_not_called()

    async def test_upload_rejects_links_and_oversized_streams(self):
        image = SimpleNamespace(size=1, url="https://example.org/attachments/123")
        with patch.object(commands.aiohttp, "ClientSession") as client:
            with self.assertRaises(profiles.ProfileError):
                await commands._image(image)
            client.assert_not_called()
            image.url = "https://fluxerusercontent.com/attachments/1/2/test.png?hm=example"
            response = MagicMock(status=200, content_length=None, content_type="image/png")
            client.return_value.__aenter__.return_value = MagicMock()
            get = client.return_value.__aenter__.return_value.get
            get.return_value.__aenter__.return_value = response
            response.content.iter_chunked.return_value.__aiter__.return_value = [b"abc", b"de"]
            with patch.object(profiles, "MAX_FILE", 4), self.assertRaises(profiles.ProfileError):
                await commands._image(image)
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            self.assertEqual(await commands._image(image), "data:image/png;base64,YWJjZGU=")

    async def test_image_is_validated_and_only_its_flag_is_cleared(self):
        self.member["profile_flags"] = 3
        self.ctx.attachments = [object()]
        png = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
               "+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        invalid = base64.b64encode(b"broken").decode()
        with patch.object(commands, "_image", side_effect=[
                "data:image/png;base64," + invalid, "data:image/png;base64," + png]):
            await self.send("avatar", "set")
            self.assertFalse(self.edits)
            await self.send("avatar", "set")
        self.assertEqual(self.edits, [{"avatar": "data:image/png;base64," + png, "profile_flags": 2}])
