"""Offline coverage for the admin panel. No live account, database or posts."""
import base64
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from funtions import database, profiles, profile_images


def overwrite(target, *, deny=0, allow=0, member=False):
    return {"id": target, "type": int(member), "allow": str(allow), "deny": str(deny)}


class ServerPanel(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = SimpleNamespace(user=SimpleNamespace(id=42), get_guild=lambda gid: gid == 11)
        self.member = {"user": {"id": "42"}, "roles": ["31", "32"]}
        self.channel = {"id": "66", "name": "general", "type": 0, "guild_id": "11", "parent_id": "33"}
        self.category = {"id": "33", "name": "Group", "type": 4, "guild_id": "11"}
        self.guild = {"id": "11", "owner_id": "12", "name": "Snow",
                      "roles": [{"id": "11", "permissions": str(1024 + 2048 + 65536)},
                                {"id": "31", "permissions": "0"}, {"id": "32", "permissions": "0"}],
                      "channels": [self.category, self.channel]}
        self.messages = [{"id": "2", "channel_id": "66", "author": {"username": "A"},
                          "content": "hello", "attachments": [{"url": "private"}]},
                         {"id": "1", "channel_id": "66", "content": "older"}]
        self.calls = []
        self.enterContext(patch.object(profiles, "rest", side_effect=self.rest))
        self.enterContext(patch.object(database, "read_prefix", return_value="!"))

    async def rest(self, bot, method, path, payload=None, **kwargs):
        if path == "/guilds/11":
            return self.guild
        if path == "/guilds/11/members/@me":
            return self.member
        self.calls.append((method, path, payload))
        if method == "GET":
            return self.messages
        return {"id": "4", "channel_id": "66", "author": {"id": "42"}, "content": payload["content"]}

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
        self.assertEqual(self.calls, [("POST", "/channels/66/messages", {"content": text, "allowed_mentions": {}})])
        self.channel["permission_overwrites"] = [overwrite("11", deny=2048)]
        rows = (await self.request("messages"))["messages"]
        self.assertEqual([m["id"] for m in rows], ["1", "2"])
        self.assertIs(rows[1]["attachments"], True)
        self.assertNotIn("private", str(rows))
        self.messages[0]["channel_id"] = "77"
        with self.assertRaises(profiles.ProfileError):
            await self.request("messages")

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
