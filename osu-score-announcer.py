import os
import asyncio
import aiohttp
import discord

from discord.ext import commands, tasks


# =========================
# CONFIGURATION
# =========================

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "YOUR_DISCORD_BOT_TOKEN")

OSU_CLIENT_ID = os.getenv("OSU_CLIENT_ID", "YOUR_OSU_CLIENT_ID")
OSU_CLIENT_SECRET = os.getenv(
    "OSU_CLIENT_SECRET",
    "YOUR_OSU_CLIENT_SECRET"
)

# The Discord channel where scores will be announced.
CHANNEL_ID = 1579891767937859604

# The osu! players to monitor.
OSU_USERNAMES = ["Jore08", "Mtskuz", "d3yy", "Vihorrz", "Ensolenso"]

# How often the bot checks for scores.
POLL_INTERVAL = 30

# Game mode: osu, taiko, fruits, mania
OSU_MODE = "osu"


# =========================
# DISCORD BOT
# =========================

intents = discord.Intents.default()

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)


# =========================
# OSU API CLIENT
# =========================

class OsuAPI:

    def __init__(self):
        self.session = None
        self.access_token = None
        self.token_expires = 0

    async def start(self):
        self.session = aiohttp.ClientSession()

    async def close(self):
        if self.session:
            await self.session.close()

    async def get_token(self):
        """Get or refresh the osu! API access token."""

        import time

        if (
            self.access_token
            and time.time() < self.token_expires
        ):
            return self.access_token

        url = "https://osu.ppy.sh/oauth/token"

        payload = {
            "client_id": OSU_CLIENT_ID,
            "client_secret": OSU_CLIENT_SECRET,
            "grant_type": "client_credentials",
            "scope": "public"
        }

        async with self.session.post(
            url,
            json=payload
        ) as response:

            response.raise_for_status()
            data = await response.json()

        self.access_token = data["access_token"]

        # Refresh the token slightly before it expires.
        self.token_expires = (
            time.time() + data["expires_in"] - 60
        )

        return self.access_token


    async def get_recent_scores(self, username):
        """Fetch recent scores using an osu! username."""

        token = await self.get_token()

        headers = {
            "Authorization": f"Bearer {token}"
        }

        # Look up user directly using @username
        user_url = (
            f"https://osu.ppy.sh/api/v2/users/"
            f"@{username}/{OSU_MODE}"
        )

        async with self.session.get(
            user_url,
            headers=headers
        ) as response:

            if response.status != 200:
                error = await response.text()
                raise ValueError(
                    f"User lookup failed ({response.status}): {error}"
                )

            user = await response.json()

        user_id = user["id"]

        # Fetch recent scores
        scores_url = (
            f"https://osu.ppy.sh/api/v2/users/"
            f"{user_id}/scores/recent"
        )

        params = {
            "mode": OSU_MODE,
            "limit": 5
        }

        async with self.session.get(
            scores_url,
            headers=headers,
            params=params
        ) as response:

            if response.status != 200:
                error = await response.text()
                raise ValueError(
                    f"Score request failed ({response.status}): {error}"
                )

            return await response.json()

    async def get_username(self, user_id: int) -> str:
        """Return an osu! username from their user ID."""

        token = await self.get_token()

        headers = {
            "Authorization": f"Bearer {token}"
        }

        url = f"https://osu.ppy.sh/api/v2/users/{user_id}"

        async with self.session.get(
            url,
            headers=headers
        ) as response:

            if response.status == 404:
                raise ValueError(f"osu! user not found: {user_id}")

            response.raise_for_status()
            user = await response.json()

        return user["username"]

    async def get_beatmap_max_combo(self, beatmap_id: int) -> int:
        """Return the maximum possible combo of a beatmap."""

        token = await self.get_token()

        headers = {
            "Authorization": f"Bearer {token}"
        }

        url = f"https://osu.ppy.sh/api/v2/beatmaps/{beatmap_id}"

        async with self.session.get(
            url,
            headers=headers
        ) as response:

            response.raise_for_status()
            beatmap = await response.json()

        return beatmap["max_combo"]



osu_api = OsuAPI()


# =========================
# SCORE ANNOUNCEMENTS
# =========================

# Remember score IDs to prevent duplicate announcements.
seen_scores = set()

# Used to prevent old scores being announced on startup.
initialized = False


def format_score(score, username, max_combo):
    """Turn an osu! score into a Discord embed."""

    beatmap = score["beatmap"]
    beatmapset = score["beatmapset"]

    title = beatmapset["title"]
    artist = beatmapset["artist"]
    version = beatmap["version"]
    difficulty = beatmap["difficulty_rating"]

    user_id = score["user_id"]

    pp_value = score["pp"]

    accuracy = score["accuracy"] * 100

    rank = score["rank"]
    combo = score["max_combo"]

    beatmap_url = (
        f"https://osu.ppy.sh/b/{beatmap['id']}"
    )

    mods = score.get("mods", [])

    if mods:
        mods_text = "".join(
            mod if isinstance(mod, str) else mod["acronym"]
            for mod in mods
        )
    else:
        mods_text = "NM"

    embed = discord.Embed(
        title=f"{artist} - {title}",
        url=beatmap_url,
        description=f"**[{version}] {difficulty:.2f} ★**",
        color=discord.Color.purple()
    )

    embed.add_field(
        name="Rank",
        value=f"**{rank}**",
        inline=True
    )

    embed.add_field(
        name="PP",
        value=f"{pp_value:.0f}",
        inline=True
    )

    embed.add_field(
        name="Accuracy",
        value=f"{accuracy:.2f}%",
        inline=True
    )

    embed.add_field(
        name="Combo",
        value=f"{combo}/{max_combo}x",
        inline=True
    )

    embed.add_field(
        name="Mods",
        value=f"+{mods_text}",
        inline=True
    )

    embed.set_footer(
        text=f"Played by {username}"
    )

    return embed


async def announce_score(score):
    """Send a score announcement to Discord."""

    channel = bot.get_channel(CHANNEL_ID)

    if channel is None:
        channel = await bot.fetch_channel(CHANNEL_ID)

    username = await osu_api.get_username(score["user_id"])

    max_combo = await osu_api.get_beatmap_max_combo(score["beatmap"]["id"])

    embed = format_score(score, username, max_combo)

    await channel.send(
        content=f"**{username}** just completed a map!",
        embed=embed
    )


# =========================
# SCORE CHECKING LOOP
# =========================

@tasks.loop(seconds=POLL_INTERVAL)
async def check_scores():

    global initialized

    scores = []

    try:
        for username in OSU_USERNAMES:
            scores += await osu_api.get_recent_scores(username)

        # Validate API response
        if not isinstance(scores, list):
            print("Unexpected API response:", scores)
            return

        if not scores:
            return

        # Validate individual score objects
        for score in scores:
            if not isinstance(score, dict):
                print("Invalid score object:", score)
                continue

            if "id" not in score:
                print("Score missing ID:", score)
                continue

        # On first check, record existing scores
        if not initialized:

            for score in scores:
                if isinstance(score, dict) and "id" in score:
                    seen_scores.add(str(score["id"]))

            initialized = True

            print("Initial scores loaded.")
            return

        new_scores = []

        for score in scores:

            if not isinstance(score, dict):
                continue

            score_id = str(score["id"])

            if score_id not in seen_scores:
                seen_scores.add(score_id)
                new_scores.append(score)

        # Announce oldest first
        for score in reversed(new_scores):

            await announce_score(score)

            print(f"Announced score {score['id']}")

    except aiohttp.ClientResponseError as error:

        print(
            f"osu! API error: {error.status} "
            f"{error.message}"
        )

    except Exception as error:

        import traceback
        traceback.print_exc()


@check_scores.before_loop
async def before_check_scores():

    await bot.wait_until_ready()


# =========================
# BOT EVENTS
# =========================

@bot.event
async def on_ready():

    print(f"Logged in as {bot.user}")

    if not check_scores.is_running():
        check_scores.start()


@bot.event
async def setup_hook():

    await osu_api.start()


@bot.event
async def on_close():

    await osu_api.close()


# =========================
# RUN BOT
# =========================

if __name__ == "__main__":

    if (
        DISCORD_TOKEN == "YOUR_DISCORD_BOT_TOKEN"
        or OSU_CLIENT_ID == "YOUR_OSU_CLIENT_ID"
        or OSU_CLIENT_SECRET == "YOUR_OSU_CLIENT_SECRET"
    ):
        raise RuntimeError(
            "Set your Discord and osu! API credentials first."
        )

    bot.run(DISCORD_TOKEN)

