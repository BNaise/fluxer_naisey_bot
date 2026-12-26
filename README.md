# Naisey

A silly little Fluxer bot for silly little things. Hug your friends, pet their avatars, and ship people together :3

[Invite it from here](https://web.fluxer.app/oauth2/authorize?client_id=1548951710439833600&scope=bot&permissions=117760)

[Privacy policy](PRIVACY.md)

## What it can do

**Affection**
Hug, permahug, cuddle, nuzzle, kiss, cheekkiss and praise. Hug someone back and the bot notices!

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

## Deploying

This bot is hosted by Avatar locally on their server pc
and is controlled by a panel that only I and Avatar have access to (code that makes it work with the panel exists here, sowwy).
The database runs on [Neon](https://console.neon.tech), a permanent free Postgres host.

### 1. Fork/clone this repo

### 2. Create a Neon database
- Go to console.neon.tech and sign up
- Create a new project
- Copy the connection string it gives you — looks like:
  postgresql://user:password@ep-xxxx.region.aws.neon.tech/dbname?sslmode=require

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
| PANEL_URL | url for a potential panel |
| AGENT_TOKEN | Agent token for such panel |
| MANAGER_TOKEN | Manager token for such panel (both agent and manager token has to be same on panel side and bot side) |

3. Then:
   python bot.py
   (if you want to control it through a panel then: python manager.py)
