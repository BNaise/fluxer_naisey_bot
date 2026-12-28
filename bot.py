import asyncio
import os
import random
import re

import fluxer
from dotenv import load_dotenv

from funtions import calculator, database
from funtions.affection import affection, EMOJIS
from funtions.clips import play_clip
from funtions.laser import send_laser
from funtions.permissions import owner_only
from funtions.pets import send_pets
from funtions.prevent_ping_everyone import is_everyone_or_here, sanitize_mass_mentions
from funtions.profile_commands import edit_server_profile
from funtions.startup import install_startup

load_dotenv()
debug = os.getenv("DEBUG") == "True"
bot = fluxer.Bot(
        command_prefix=database.get_bot_prefix,
        intents=fluxer.Intents.all(),
        api_url=os.getenv("API_URL"),  # unset = official instance
    )
install_startup(bot)

# ---------------- Commands ----------------

# Sudo
@bot.command()
@owner_only
async def debugemojis(ctx):
    messages = ("{kralsei_hug}{kralsei_hug_blushing}{ralsei_happy}"
                "{ralsei_cute}{ralsei_laughing}{ralsei_cute_evil}"
                "{ralsei_shocked}{kris_wiggle}{driving_in_my_caaar}"
                "{errm}{mama_miba}{lancer}{dess_shocked}{ralsei_splat}"
                "{spamton_dance}{your_taking_too_long}{take_your_time}"
                "{vulkin_happy}{friend_inside_me}{the_final_starwalker}{the_original_starwalker}"
                "{tenna_dance}{tenna_dance_2}{jevil_dance}{gaster_dance}{boooom}{ralsei_heart}\nbleh").format_map(EMOJIS)

    await ctx.reply(messages)


@bot.command()
@owner_only
async def test(ctx):
    await ctx.reply("Bleh")


@bot.command()
@owner_only
async def stats(ctx):
    await ctx.reply(f'Servers: {len(bot.guilds)} | Members: {sum(g.member_count or 0 for g in bot.guilds)}')


@bot.command()
@owner_only
async def meow(ctx):
    await ctx.reply("Mrrroww ^w^")


@bot.command()
@owner_only
async def sudoprefixset(ctx, new_prefix: str = None):
    if ctx.guild is None:
        await ctx.reply("This only works in a server, not DMs.")
        return

    await update_prefix(ctx, new_prefix)


async def update_prefix(ctx, new_prefix):
    if not new_prefix:
        current_prefix = await asyncio.to_thread(database.get_prefix, ctx.guild.id)
        await ctx.reply(f"Current prefix is: `{current_prefix}`")
        return

    await asyncio.to_thread(database.set_prefix, ctx.guild.id, new_prefix)

    await ctx.reply(f"Prefix changed to: `{new_prefix}`")

# Info
@bot.command()
async def help(ctx):
    if ctx.guild is None:
        prefix = "!"
    else:
        prefix = await asyncio.to_thread(database.get_prefix, ctx.guild.id)

    commands_list = [
        (f"{prefix}help", "Sends this help message"),
        (f"{prefix}hug <user>", "Hug someone ^^"),
        (f"{prefix}permahug <user>", "Hug someone forever :3"),
        (f"{prefix}cuddle <user>", "Cuddle someone ^w^"),
        (f"{prefix}nuzzle <user>", "Nuzzle someone ~^w^~"),
        (f"{prefix}kiss <user>", "Kiss someone >w<"),
        (f"{prefix}cheekkiss <user>", "Kiss someone on the cheek >v<"),
        (f"{prefix}praise <user>", "Praise someone :D"),
        (f"{prefix}ship <user1> <user2>", "Mention two people to ship them ^^"),
        (f"{prefix}silly [user]", "Be silly, optionally at someone >:3"),
        (f"{prefix}murder <user>", "Murderrrr >:3"),
        (f"{prefix}revive <user>", "Revive the dead ^w^"),
        (f"{prefix}deltarot", "Says Deltarot"),
        (f"{prefix}gamble", "Let's go gambling!!"),
        (f"{prefix}coinflip", "Flip a coin"),
        (f"{prefix}bored", "Bored -_-"),
        (f"{prefix}yogurt", "Gurt"),
        (f"{prefix}starwalker", "Starwalker :)"),
        (f"{prefix}roll <max> [min=1]", "Random number between min and max"),
        (f"{prefix}calc <equation>", "Calculator — type `list` as the equation for functions"),
        (f"{prefix}avatar [user]", "Get a user's avatar (yours if no user given)"),
        (f"{prefix}nickname <name>", "Set my nickname here (owner or admin)"),
        (f"{prefix}bio <text>", "Set my bio here (owner or admin)"),
        (f"{prefix}avatar set", "Attach one image for my server avatar (owner or admin)"),
        (f"{prefix}banner set", "Attach one image for my server banner (owner or admin)"),
        (f"{prefix}laser [user]", "Laser a mentioned user or one attached image"),
        (f"{prefix}pet [user/image...] [speed=40]", "Pet up to 10 users/images — separate gifs. Lower speed number = faster pet"),
        (f"{prefix}petmix [user/image...] [speed=40]", "Same as pet, but one combined gif"),
        (f"{prefix}flowery [name/list/grep <text>]", "Flowery voice clips"),
        (f"{prefix}kawkaw [name/list/grep <text>]", "Kawkaw clips"),
        (f"{prefix}prefixset <prefix>", "Change the bot's prefix — admin only"),
        (f"{prefix}this one is a secret >:3", "Can ya find it? Ow<*"),
    ]

    lines = [f"`{cmd}` — {desc}" for cmd, desc in commands_list]
    lines.append(f"To restore one global default, use `reset` after the command, e.g. `{prefix}avatar reset`.")
    lines.append("[Privacy policy](https://github.com/BNaise/fluxer_naisey_bot/blob/master/PRIVACY.md)")

    embed = fluxer.Embed(
        title="Naisey's commands",
        description="\n".join(lines),
        color=0x52F0EF
    )
    embed.set_footer(text="(That's it for right now, other commands will be added in the future enjoy! :3)")

    await ctx.reply(embed=embed)

# Affection
@bot.command()
async def hug(ctx, *, who: str = None):
    variant = "messages"
    skip = (bot.user.mention, ctx.author.mention)

    if ctx.mentions and who and who not in skip and not is_everyone_or_here(who):
        scope_id = ctx.guild.id if ctx.guild else f"dm-{ctx.channel_id}"
        try:
            if await asyncio.to_thread(database.record_hug, scope_id, ctx.author.id, ctx.mentions[0].id):
                variant = "reciprocal"
        except Exception as e:
            print(f"Couldn't record hug: {e}")

    await affection(bot, ctx, who, "hug", variant)


@bot.command()
async def permahug(ctx, *, who: str = None):
    await affection(bot, ctx, who, "permahug")


@bot.command()
async def cuddle(ctx, *, who: str = None):
    variant = "group" if len(ctx.mentions) >= 2 else "messages"
    await affection(bot, ctx, who, "cuddle", variant)


@bot.command()
async def praise(ctx, *, who: str = None):
    many = len(ctx.mentions) >= 2
    await affection(
        bot, ctx, who, "praise",
        is_or_are="are" if many else "is",
        isnt="aren't" if many else "isn't",
        more=" guys " if many else " ",
    )


@bot.command()
async def nuzzle(ctx, *, who: str = None):
    await affection(bot, ctx, who, "nuzzle")


@bot.command()
async def kiss(ctx, *, who: str = None):
    await affection(bot, ctx, who, "kiss")


@bot.command()
async def cheekkiss(ctx, *, who: str = None):
    await affection(bot, ctx, who, "cheekkiss")


@bot.command()
async def laser(ctx):
    status = await ctx.reply("uploading...")
    try:
        await send_laser(ctx)
    finally:
        await status.delete()


@bot.command()
async def petmix(ctx, *, args: str = None):
    await send_pets(ctx, args, mix=True)


@bot.command()
async def pet(ctx, *, args: str = None):
    await send_pets(ctx, args)


@bot.command()
async def ship(ctx, *, args: str = None):
    HARDCODED_SHIPS = {
        frozenset({1518272833992527872, 1471779547901222947}): ("Jaise", 999, "Made for each other 💘"),
        frozenset({1535833572982665216, 1543089610605727744}): ("coneXiAn", 34416769, "Made for each other 💘"),
    }
    if not args:
        await ctx.reply("Mention two people to ship :3")
        return

    raw_ids = re.findall(r'<@!?(\d+)>', ctx.content)

    if len(raw_ids) < 2:
        await ctx.reply("Mention two people to ship them together :3")
        return

    mention_lookup = {str(m.id): m for m in ctx.mentions}
    targets = [mention_lookup[i] for i in raw_ids[:2] if i in mention_lookup]

    if len(targets) < 2:
        await ctx.reply("Couldn't find both users mentioned :P")
        return

    a, b = targets[0], targets[1]

    name_a = a.display_name
    name_b = b.display_name

    half_a = name_a[:max(1, len(name_a) // 2)]
    half_b = name_b[len(name_b) // 2:]
    ship_name = half_a + half_b

    pair_key = frozenset({a.id, b.id})
    if pair_key in HARDCODED_SHIPS:
        ship_name, percent, verdict = HARDCODED_SHIPS[pair_key]
    else:
        percent = random.randint(0, 100)

        if percent >= 90:
            verdict = "Soulmates! 💕"
        elif percent >= 70:
            verdict = "Pretty cute together ^w^"
        elif percent >= 40:
            verdict = "Eh, could go either way"
        elif percent >= 15:
            verdict = "Yikes, rough start"
        else:
            verdict = "Absolutely not 💀"

    bar_filled = min(percent // 10, 10)
    bar = "█" * bar_filled + "░" * (10 - bar_filled)

    embed = fluxer.Embed(
        title=f"💘 {ship_name} 💘",
        description=f"{a.mention} x {b.mention}\n\n`{bar}` **{percent}%**\n{verdict}",
        color=0xFF69B4,
    )

    await ctx.reply(embed=embed)

# Funny
@bot.command()
async def silly(ctx, *, who: str = None):
    user = ctx.author.mention

    if is_everyone_or_here(who):
        audience = "everyone" if who.strip().lower() == "@everyone" else "everyone in here"
        return await ctx.reply(f"{user} does silly thing to {audience} >:3")
    if who and who == bot.user.mention:
        return await ctx.reply("Wawa? OwO")

    target = sanitize_mass_mentions(who)
    if not target:
        messages = [
            "Bleh", "Meow :3", "Mrewwww :3", "Nyaaaaa~", "Nyon!",
            "Ueueleuleuleue!", EMOJIS["kris_wiggle"],
        ]
    else:
        messages = [
            f"Ummmm {target}! {user} is purring at you ^w^",
            f"Hehe {target}! {user} is meowing at you :3 ",
            f"{user} is meowing at {target}! ~ ^w^ ~",
            f"{target} is getting nuzzled by {user} ^^",
            f"{user} is gently patting {target}'s head :3",
            f"{target}! {user} tackles you with a hug :3"
        ]

    await ctx.reply(random.choice(messages))


@bot.command()
async def deltarot(ctx):

    messages = \
        [
            "JARONA!",
            "Freedom’s just a penumbra phantasm for big shots with black knives about the world revolving around the hammer of justice sealed away with cutie mew mew magic at the pirate dojo in my castle town during the sunset of seven suns.",
            "FREEDOM",
            "FRIEND",
            "GASTER",
            "PENUMBRA PHANTASM",
            "Friend inside me!",
            "BIG SHOT",
            "Papyrus is the roaring knight trust",
            "Always bet on papyrus knight!",
            "DECEMBER",
            "Yeah... the WORLD is kinda REVOLVING...",
            "Mike...",
            "1997",
            "1225",
            "Rip Onion :'(",
            "HERE I COME SANFRANDISCOOOOOOOO!",
            "SUSTINGUS",
            "Hey guys, I think I found a glue!",
            "Mysterious wind",
            "Hey i think this kinda took a weird route.",
            "Human... I remember... You're genocides...",
            "Hey undyne!\nHow many human souls do we need to break the barrier?",
            "Hey there little guy!",
            "Heh its my jarona!",
            "He is in some king of snowgrave.",
            "*_Swoon_",
            "I'm the Roaring Knight! and am a fraud!",
            "*You looked behind the tree",
            "*Well there is a man here",
            "*And he is offering you a egg",
            "*Susie's idea",
            "WD.Gaster in deltarune build it all from a empty room.",
            "Its 12:25 outside.",
            "Well this stinks.",
            "I'm Old!",
            "I'm fOld!",
            "What do you do with a drunken gonner!\n What do you do with a drunken gonner!\nWhat do you do with a drunken gonner!\nEarly in the Roaring!",
            "PINK AND YELLOW?!?! 🩷=💛",
            "*Why wold Chara do this?!?!",## naise add chara doing What me??? pose to this line pls!!! :3 ty already!! :3 oh and i added the png lol it is Chara_What_Me.png in the files/images folder :3 ##
            "I am Frisk.",
            EMOJIS["gaster_dance"],
            EMOJIS["friend_inside_me"],
            f"CHAOS CHAOS! {EMOJIS['jevil_dance']}",
        ]

    choice = random.choice(messages)

    if choice == "Hey undyne!\nHow many human souls do we need to break the barrier?":
        file = fluxer.File("files/images/undyne-seven.webp")
        await ctx.reply(choice, file=file)
    elif choice == "*Why wold Chara do this?!?!":
        file = fluxer.File("files/images/Chara_What_Me.png")
        await ctx.reply(choice, file=file)
    else:
        await ctx.reply(choice)


@bot.command()
async def gamble(ctx):

    messages = ["Aww dang it!",
                "I can't stop winning!"]

    await ctx.reply(random.choice(messages))


@bot.command()
async def flowery(ctx, *, filename: str = None):
    await play_clip(ctx, filename, "flowery")


@bot.command()
async def kawkaw(ctx, *, filename: str = None):
    await play_clip(ctx, filename, "kawkaw")


@bot.command()
async def murder(ctx, *, who: str = None):
    await affection(bot, ctx, who, "murder")


@bot.command()
async def revive(ctx, *, who: str = None):
    await affection(bot, ctx, who, "revive")


@bot.command()
async def rake(ctx):
    rake = [
        "files/images/rake.png",
        "files/images/rake_heart.png"
    ]
    choice = random.choice(rake)
    status = await ctx.reply("uploading...")
    file = fluxer.File(choice)
    await ctx.reply(file=file)
    await status.delete()


@bot.command()
async def starwalker(ctx):

    messages = [
        "These birds are pissing me off\nI am the ORIGINAL\n\n\nStarwalker",
        "It was a long journey but now it is time\n`*Transforms*`\nThe Final\n\nStarwalker",
        "These tropical birds are tropissing me off\nI am the Tropical\n\n\nStarwalker"
    ]

    choice = random.choice(messages)

    if choice == "These birds are pissing me off\nI am the ORIGINAL\n\n\nStarwalker":
        file_choice = "files/images/starwalker.png"
    elif choice == "It was a long journey but now it is time\n`*Transforms*`\nThe Final\n\nStarwalker":
        file_choice = "files/images/starwalker_final.png"
    elif choice == "These tropical birds are tropissing me off\nI am the Tropical\n\n\nStarwalker":
        file_choice = "files/images/starwalker_tropical.png"

    status = await ctx.reply("uploading...")
    file = fluxer.File(file_choice)
    await ctx.reply(choice, file=file)
    await status.delete()


@bot.command()
async def bored(ctx):
    file = fluxer.File("files/images/gifs/bernii_bored.gif")
    status = await ctx.reply("uploading...")
    await ctx.reply(file=file)
    await status.delete()


@bot.command()
async def yogurt(ctx):
    gurt = "files/images/gurt.jpg"
    status = await ctx.reply("uploading...")
    file = fluxer.File(gurt)
    await ctx.reply(file=file)
    await status.delete()


@bot.command()
async def waf(ctx):
    waf = "files/images/waf.png"
    status = await ctx.reply("uploading...")
    file = fluxer.File(waf)
    await ctx.reply(file=file)
    await status.delete()

# Useful
@bot.command()
async def roll(ctx, finish: int = None, start: int = 1):

    if finish:
        if finish >= start:
            random_number = random.randint(start, finish)
            await ctx.reply(str(random_number))
        elif finish < start:
            await ctx.reply("Finishing number should be bigger then starting number.")
    else:
        await ctx.reply("Please enter a number")


@bot.command()
async def calc(ctx, *, equation: str):

    try:
        result = await asyncio.to_thread(calculator.calculate_safely, equation)
    except Exception as e:
        await ctx.reply(f"Error: {e}")
        return

    bruh = ""
    if result in ("67", "69", "(67+0j)", "(69+0j)"):
        bruh = " (Seriously bruh? -_-)"

    if equation in ("9+10", "9 + 10"):
        await ctx.reply(f"{equation} =\n21")
    else:
        await ctx.reply(f"{equation} =\n{result}{bruh}")


@bot.command()
async def nickname(ctx):
    await edit_server_profile(bot, ctx, "nickname")


@bot.command()
async def bio(ctx):
    await edit_server_profile(bot, ctx, "bio")


@bot.command()
async def banner(ctx):
    await edit_server_profile(bot, ctx, "banner")


@bot.command()
async def avatar(ctx, *, who: str = None):
    if who and who.split(maxsplit=1)[0].casefold() in {"set", "reset"}:
        return await edit_server_profile(bot, ctx, "avatar")

    if ctx.mentions:
        target = ctx.mentions[0]
    else:
        target = ctx.author

    status = await ctx.reply("Uploading...")

    embed = fluxer.Embed(
        title=f"{target.display_name}'s avatar",
        color=0xFFC0CB,
    )
    embed.set_image(url=target.avatar_url)
    await ctx.reply(embed=embed)
    await status.delete()


@bot.command()
async def prefixset(ctx, new_prefix: str = None):
    if ctx.guild is None:
        await ctx.reply("This only works in a server, not DMs.")
        return

    ADMINISTRATOR = 0x8

    member = await ctx.guild.fetch_member(ctx.author.id)
    roles = await ctx.guild.fetch_roles()

    guild = await bot.fetch_guild(str(ctx.guild.id))
    is_owner = str(guild.owner_id) == str(ctx.author.id)

    is_admin = any(
        (role.permissions & ADMINISTRATOR) == ADMINISTRATOR
        for role in roles
        if role.id in member.roles
    )

    if not (is_owner or is_admin):
        await ctx.reply("You need to be an admin to change the prefix.")
        return

    await update_prefix(ctx, new_prefix)


@bot.command()
async def coinflip(ctx):

    messages = ["Heads",
                "Tails"]

    choice = random.choice(messages)
    await ctx.reply("The coin has landed on: " + choice)

if __name__ == "__main__":
    database.init_db()
    bot.run(os.getenv("TOKEN2" if debug else "TOKEN"))
