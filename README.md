# Naisey

A silly little Fluxer bot for silly little things. Hug your friends, pet their avatars, and ship people together :3

[Invite it from here](https://web.fluxer.app/oauth2/authorize?client_id=1548951710439833600&scope=bot&permissions=117760)

[Privacy policy](PRIVACY.md)

## What it can do

**Affection**
Hug, permahug, cuddle, nuzzle, kiss, cheekkiss and praise. Mention one person or several, like `!hug @Alex @Sam`. Use the same command back within 24 hours in the same server or DM and Naisey recognises the return.

**Petting**
Turn any avatar or image into a petting gif, up to 10 at once. Use `pet` for separate gifs or `petmix` for one combined gif. You can set the speed too.

**Ship**
Pick two people and see how well they match.

**Fun**
Coinflip, roll, gamble, a calculator, Deltarune quotes, and some voice clips.

**Customizable**
Server admins can change the prefix with `prefixset`.

Type `!help` to see every command and how to use it.

Also the server owner and members with the **Administrator** permission can customise Naisey in that server. Use the server’s configured prefix in place of `!`. Run commands in a channel where you’re comfortable sharing the text or file.

| Field | Set it | Restore the global default |
| --- | --- | --- |
| Nickname | `!nickname Garden Cat` (up to 32 characters) | `!nickname reset` |
| Bio | `!bio Welcome to the garden!` (up to 320 characters) | `!bio reset` |
| Profile picture | `!avatar set` with one image attached | `!avatar reset` |
| Banner | `!banner set` with one image attached | `!banner reset` |

Upload a PNG, JPEG, WebP or GIF up to 10 MiB with the command. Image links are not accepted. `!avatar` and `!avatar @user` still show someone’s avatar.

Naisey needs **Change Nickname** for nickname edits. Some profile features depend on [Fluxer’s server profile limits](https://docs.fluxer.com/http-api/guild-members/#modify-current-guild-member).

## Customising affection replies

Each handler calls `await affection(bot, ctx, who, "command_name")`. Edit its entry in `files/messages.json` and restart Naisey. Add or remove optional keys to change behaviour per command.

| Key | When Naisey uses it |
| --- | --- |
| `messages` | Normal reply, also the fallback for groups |
| `group` | Optional wording for two or more people |
| `reciprocal` | Enables return tracking. Omit it or set it to `[]` to disable tracking |
| `reciprocal_group` | Optional wording when returning the command to several people. Falls back to `reciprocal` |
| `no_target`, `to_self`, `to_bot`, `everyone` | Special replies for missing targets, yourself, Naisey, and everyone or here |

Use a string, a list of alternatives, or a message with `text` and `file`. For example, `"group": "{user} hugs {target}!"` formats the targets as “@Alex, @Sam and @Kai”. Templates can also use `{count}`, `{is_or_are}`, `{isnt}`, `{more}` and emoji names.

Only explicit user mentions in a target list count towards returns. Plain names still work without tracking. Naisey separates new and returned actions into two lines when a group contains both. The same settings work for `murder` and `revive`, which have return tracking off by default.

## Customising `!laser @user`

Replace either file below in the running bot's folder. Naisey reads the files on each command.

| File | What to draw |
| --- | --- |
| `files/images/laser_background.png` | The static scene behind both avatars |
| `files/images/gifs/laser_beam.gif` | The charge and beam on a transparent canvas, without avatars |

Use a **256 × 112** canvas for both layers. Other sizes stretch to fit. The avatars are 64 pixels across, centred at (47, 56) and (197, 56). The default beam starts at (83, 56).

The beam GIF plays once using its frame delays. For GIFs with three or more frames, the last two frames overlap the start of the separate `files/images/gifs/laser_explosion.gif`. Use 100 ms each for those two frames to match the original blast.

## Deploying

Naisey uses PostgreSQL for persistent settings. The management panel is optional.

### 1. Fork or clone this repo

### 2. Set up PostgreSQL

Use a local PostgreSQL instance, a Docker database or a hosted provider such as Neon.
Set `DATABASE_URL` to the connection string for your database.

### 3. To run it locally
1. pip install -r requirements.txt

2. Create a `.env` file:

| Variable | Value |
| --- | --- |
| TOKEN | your_bot_token |
| TOKEN2 | your_debug_bot_token (only if you're debugging) |
| DATABASE_URL | your_postgres_url (Put external link to debug locally) |
| DEBUG | let it to "True" and it'll use TOKEN2 for debugging purposes |
| OWNER_IDS | set it to your user_id from fluxer and owner only command will only work for you |
| API_URL | api url for running this bot on different intense then fluxer.com (not setting it will use fluxer.com) |

3. Run `python bot.py`. No panel settings, manager process or `funtions/panel/` folder are required.
   Saved global MOTD and presence are restored on Fluxer Ready, even in standalone mode.

### Optional panel

Leave the panel settings unset for standalone use. To disable an existing setup without
removing credentials, set `PANEL_ENABLED=false` and restart. This also makes
`python manager.py` launch the standalone bot directly.

- For the dashboard agent, set `PANEL_URL` to the agent WebSocket endpoint
  (for example `wss://panel.example.com/ws/agent`) and set `AGENT_TOKEN` to match the panel.
  Use `ws://` only on localhost. Run `python bot.py`.
- For start, stop and update controls, also set a separate random `MANAGER_TOKEN`
  of at least 32 characters on both sides. Run `python manager.py` instead.
  Without a manager token or panel URL this entry point runs the bot directly.
- Existing configured installations stay enabled unless explicitly disabled.
  The agent retries dropped connections in the background.
