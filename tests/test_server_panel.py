"""Offline coverage for the admin panel. No live account, database or posts."""
import base64
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from funtions import console_commands, database, profiles, profile_images


def overwrite(target, *, deny=0, allow=0, member=False):
    return {"id": target, "type": int(member), "allow": str(allow), "deny": str(deny)}


class ServerPanel(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = SimpleNamespace(user=SimpleNamespace(id=42), get_guild=lambda gid: gid == 11)
        self.application = {"id": "42", "owner": {"id": "12"}}
        self.pictures, self.lookups = {}, []
        self.member = {"user": {"id": "42"}, "roles": ["31", "32"]}
        self.channel = {"id": "66", "name": "general", "type": 0, "guild_id": "11", "parent_id": "33"}
        self.category = {"id": "33", "name": "Group", "type": 4, "guild_id": "11"}
        self.guild = {"id": "11", "owner_id": "12", "name": "Snow",
                      "roles": [{"id": "11", "permissions": str(1024 + 2048 + 65536)},
                                {"id": "31", "permissions": "0"}, {"id": "32", "permissions": "0"}],
                      "channels": [self.category, self.channel]}
        self.messages = [{"id": "2", "type": 0, "channel_id": "66", "author": {"username": "A"},
                          "content": "hello", "attachments": [{"url": "private"}]},
                         {"id": "1", "channel_id": "66", "content": "older"}]
        self.calls = []
        self.enterContext(patch.object(profiles, "rest", side_effect=self.rest))
        self.enterContext(patch.object(database, "read_prefix", return_value="!"))

    async def rest(self, bot, method, path, payload=None, **kwargs):
        if path == "/applications/@me":
            if self.application is None:
                raise profiles.ProfileError("unavailable")
            return self.application
        if path == "/channels/66":
            return self.channel
        if path == "/guilds/11":
            return self.guild
        if path == "/guilds/11/members/@me":
            return self.member
        if path.startswith("/guilds/11/members/"):
            uid = path.split("/")[-1]
            self.lookups.append(uid)
            return {"user": {"id": uid}, **self.pictures[uid]}
        self.calls.append((method, path, payload))
        if path == "/channels/66/messages/2":
            return self.messages[0]
        if method == "GET":
            return self.messages
        return {"id": "4", "channel_id": "66", "author": {"id": "42"}, "content": payload["content"],
                "type": 19 if "message_reference" in payload else 0,
                "message_reference": payload.get("message_reference")}

    async def request(self, action, **extra):
        data = {"action": action, "bot_id": "42", "scope": "11", "channel_id": "66", **extra}
        return await profiles.dispatch(self.bot, data)

    async def test_server_membership_and_channel_boundaries(self):
        for extra in ({"scope": "global"}, {"scope": "99"}, {"bot_id": "44"},
                      {"channel_id": "33"}, {"channel_id": "66/../1"}, {"channel_id": "78"}):
            with self.assertRaises(profiles.ProfileError):
                await self.request("send_message", content="test", **extra)
        for field, invalid in (("guild_id", "99"), ("type", 1), ("type", 3),
                               ("type", 15), ("nsfw", True), ("nsfw_override", True),
                               ("parent_id", "88")):
            with patch.dict(self.channel, {field: invalid}):
                for action in ("messages", "send_message"):
                    with self.assertRaises(profiles.ProfileError):
                        await self.request(action, content="test")
        self.category["nsfw"] = True
        self.assertEqual((await self.request("server"))["channels"], [])
        self.guild["nsfw_level"] = 3
        with self.assertRaises(profiles.ProfileError):
            await self.request("server")
        self.assertFalse(self.calls)

    async def test_fresh_permissions_and_role_precedence(self):
        self.channel["permission_overwrites"] = [overwrite("11", deny=2048),
                                                overwrite("31", allow=2048),
                                                overwrite("32", deny=2048)]
        channel, = (await self.request("server"))["channels"]
        self.assertEqual(channel["category"], "Group")
        self.assertTrue(channel["send"])
        self.channel["permission_overwrites"].append(overwrite("42", member=True, deny=2048))
        with self.assertRaises(profiles.ProfileError):
            await self.request("send_message", content="revoked", send=True)
        self.channel["permission_overwrites"] = [overwrite("42", member=True, deny=1024)]
        self.assertEqual((await self.request("server"))["channels"], [])
        with self.assertRaises(profiles.ProfileError):
            await self.request("messages")
        self.assertFalse(self.calls)
        self.guild["roles"][1]["permissions"] = "8"
        self.assertTrue((await self.request("server"))["channels"][0]["send"])
        self.member["communication_disabled_until"] = "2999-12-31T23:59:59Z"
        with self.assertRaises(profiles.ProfileError):
            await self.request("send_message", content="timeout")

    async def test_separate_read_send_and_limited_message_data(self):
        self.channel["permission_overwrites"] = [overwrite("11", deny=65536)]
        self.assertEqual((await self.request("messages"))["messages"], [])
        for bad in (None, "", " ", "a" * 2001, "nul\0"):
            with self.assertRaises(profiles.ProfileError):
                await self.request("send_message", content=bad)
        text = "Hello @everyone"
        result = await self.request("send_message", content=text, allowed_mentions={"parse": ["everyone"]})
        self.assertTrue(result["message"]["mine"])
        self.assertEqual(self.calls, [("POST", "/channels/66/messages", {"content": text})])
        self.channel["permission_overwrites"] = [overwrite("11", deny=2048)]
        rows = (await self.request("messages"))["messages"]
        self.assertEqual([m["id"] for m in rows], ["1", "2"])
        self.assertIs(rows[1]["attachments"], True)
        self.assertNotIn("private", str(rows))
        self.messages[0]["channel_id"] = "77"
        with self.assertRaises(profiles.ProfileError):
            await self.request("messages")

    async def test_server_and_application_owner_are_required_even_for_administrators(self):
        self.guild["roles"][1]["permissions"] = "8"
        self.assertEqual((await self.request("server"))["chat_access"], "owner")
        self.guild["owner_id"] = "13"  # Guild transferred while the panel is open.
        info = await self.request("server")
        self.assertEqual(info["chat_access"], "other")
        self.assertFalse(any(info["channels"][0][k] for k in ("chat", "read", "send")))
        self.assertEqual(info["channels"][0]["name"], "general")
        self.assertEqual(info["prefix"], "!")
        with patch.object(database, "set_prefix") as save:
            await self.request("prefix", prefix="!!")
            save.assert_called_once_with("11", "!!")
        for action in ("messages", "send_message"):
            with self.assertRaises(profiles.ProfileError):
                await self.request(action, content="no", owner_id="13", chat_access="owner")
        self.guild["owner_id"] = "12"
        for app in ({"id": "42", "owner": {"id": "13"}}, {"id": "43", "owner": {"id": "12"}},
                    {"id": "42"}, {"id": "42", "owner": {}}, None):
            self.application = app
            with self.assertRaises(profiles.ProfileError):
                await self.request("send_message", content="test", reply_to="2")
            with self.assertRaises(profiles.ProfileError):
                await self.request("messages")
        self.assertEqual((await self.request("server"))["chat_access"], "unverified")
        self.assertFalse(self.calls)

    async def test_console_obeys_same_restrictions(self):
        with patch.dict(self.guild, owner_id="13"), self.assertRaises(profiles.ProfileError):
            await console_commands.execute(self.bot, "send", "66 blocked", None)
        with patch.dict(self.channel, guild_id=None), self.assertRaises(ValueError):
            await console_commands.execute(self.bot, "send", "66 blocked", None)
        self.assertFalse(self.calls)
        await console_commands.execute(self.bot, "send", "66 hi", None)
        self.assertEqual(self.calls, [("POST", "/channels/66/messages", {"content": "hi"})])

    async def test_replies_validate_channel_and_type_and_leave_notifications_on(self):
        for bad in (None, "../77", "0", 2, {}, ""):
            with self.assertRaises(profiles.ProfileError):
                await self.request("send_message", content="no", reply_to=bad)
        with patch.dict(self.channel, permission_overwrites=[overwrite("11", deny=65536)]):
            with self.assertRaises(profiles.ProfileError):
                await self.request("send_message", content="no", reply_to="2")
        self.assertFalse(self.calls)
        for invalid in ({"channel_id": "77"}, {"guild_id": "33"}, {"type": 7}, {"id": "3"}):
            with patch.dict(self.messages[0], invalid), self.assertRaises(profiles.ProfileError):
                await self.request("send_message", content="no", reply_to="2")
        self.assertFalse(any(method == "POST" for method, *_ in self.calls))
        response = await self.request("send_message", content="<@17> hi", reply_to="2",
                                      message_reference={"channel_id": "99"}, allowed_mentions={})
        self.assertEqual(self.calls[-1], ("POST", "/channels/66/messages", {
            "content": "<@17> hi",
            "message_reference": {"channel_id": "66", "guild_id": "11", "message_id": "2"}}))
        self.assertEqual(response["message"]["reply"], {"id": "2", "author": "A", "content": "hello"})

    async def test_reply_previews_do_not_cross_channels(self):
        row = self.messages[0]
        row.update(type=19, message_reference={"message_id": "1", "channel_id": "66"},
                   referenced_message={"id": "1", "channel_id": "77", "content": "private"})
        result = await self.request("messages")
        self.assertNotIn("private", str(result))
        self.assertEqual(result["messages"][-1]["reply"], {"id": "1"})
        row["referenced_message"]["channel_id"] = "66"
        self.assertEqual((await self.request("messages"))["messages"][-1]["reply"]["content"], "private")
        row["referenced_message"] = None
        self.assertEqual((await self.request("messages"))["messages"][-1]["reply"], {"id": "1"})

    async def test_avatar_cache_is_scoped_and_respects_unset_flag(self):
        self.messages[0]["author"].update(id="17", avatar="global_avatar")
        self.messages[1].update(author={"id": "19", "avatar": "../bad/path"})
        self.pictures = {"17": {"avatar": "a_guild"}, "19": {"avatar": "../private"}}
        for _ in range(2):
            older, newer = (await self.request("messages"))["messages"]
            self.assertEqual(newer["avatar"], "global_avatar")
            self.assertEqual(newer["guild_avatar"], "a_guild")
            self.assertIsNone(older["avatar"])
            self.assertIsNone(older["guild_avatar"])
        self.assertEqual(self.lookups, ["17", "19"])
        self.bot._naisey_chat_avatars = {("99", "17"): (1e12, ("wrong_server", False))}
        self.pictures["17"] = {"profile_flags": 1}
        message = (await self.request("messages"))["messages"][-1]
        self.assertIsNone(message["avatar"])
        self.assertIsNone(message["guild_avatar"])

    async def test_prefix_is_scoped_and_validated(self):
        with patch.object(database, "set_prefix") as save:
            for bad in ("", "a b", "\t", "\u200b", "x" * 17, 12):
                with self.assertRaises(profiles.ProfileError):
                    await self.request("prefix", prefix=bad)
            self.member["user"]["id"] = "91"
            with self.assertRaises(profiles.ProfileError):
                await self.request("prefix", prefix="?")
            save.assert_not_called()
            self.member["user"]["id"] = "42"
            await self.request("prefix", prefix="..")
            save.assert_called_once_with("11", "..")
            await self.request("prefix", prefix=None)
            save.assert_called_with("11", database.DEFAULT_PREFIX)

    async def test_saved_image_uses_only_verified_cdn_path(self):
        profile = {"bot_id": "42", "values": {"avatar": "abracadabra"}}
        with patch.object(profiles, "read_profile", return_value=profile), patch("aiohttp.ClientSession.get") as get:
            for key in ["../private", "stale"]:
                with self.assertRaises(profiles.ProfileError):
                    await self.request("profile_image", field="avatar", hash=key)
            get.assert_not_called()
            raw = BytesIO()
            Image.new("RGB", (5, 6)).save(raw, "PNG")
            response = MagicMock(status=200)
            response.content.iter_chunked.return_value.__aiter__.return_value = [raw.getvalue()]
            get.return_value.__aenter__.return_value = response
            result = await self.request("profile_image", field="avatar", hash="abracadabra")
            self.assertTrue(result["image"].startswith("data:image/png;base64,"))
            get.assert_called_once_with("https://fluxerusercontent.com/guilds/11/users/42/avatars/abracadabra.png",
                                        allow_redirects=False)

    async def test_animation_survives_crop(self):
        data = BytesIO()
        first = Image.new("RGB", (12, 6), "red")
        second = Image.new("RGB", (12, 6), "blue")
        first.save(data, "GIF", save_all=True, append_images=[second], duration=[100, 200], loop=0)
        source = "data:image/gif;base64," + base64.b64encode(data.getvalue()).decode("ascii")
        result = await self.request("crop_animation", field="avatar", image=source, frame=[-1, 0, 2, 1])
        with Image.open(BytesIO(base64.b64decode(result["image"].split(",")[1]))) as image:
            self.assertEqual((image.size, image.n_frames), ((384, 384), 2))
            self.assertGreater(image.getpixel((5, 5))[0], 220)
            image.seek(1)
            self.assertGreater(image.getpixel((5, 5))[2], 220)
        with self.assertRaises(profiles.ProfileError):
            profile_images.crop_animation("banner", source, [0, 0, 0, 1])


if __name__ == "__main__":
    unittest.main()
