"""Giveaways that end by themselves, even if the bot restarted in between."""
import random
import time

import discord
from discord import app_commands
from discord.ext import tasks

from common import (SafeView, admin_only, deny, find_role, find_text, in_server, log,
                    parse_duration)

dice = random.SystemRandom()


def pick(users, how_many):
    return dice.sample(users, min(how_many, len(users)))


def embed_for(colour, prize, winners, ends, entries, result=None):
    lines = [f"**Winners:** {winners}", f"**Entries:** {entries}"]
    lines.insert(0, f"Ended <t:{int(ends)}:R>" if result else f"Ends <t:{int(ends)}:R>")
    if result:
        lines.append(f"\n{result}")
    return discord.Embed(title=prize, description="\n".join(lines), colour=colour)


class EnterView(SafeView):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Enter", style=discord.ButtonStyle.success, custom_id="giveaway:enter")
    async def enter(self, interaction, _button):
        db, mid = interaction.client.db, interaction.message.id
        row = db.one("SELECT prize,winners,ends,done FROM giveaways WHERE message=?", mid)
        if row is None or row[3] or row[2] <= time.time():
            return await deny(interaction, "This one's finished.")
        uid = interaction.user.id
        if db.one("SELECT 1 FROM entries WHERE message=? AND user=?", mid, uid):
            db.run("DELETE FROM entries WHERE message=? AND user=?", mid, uid)
            text = "You're out. Press again to get back in."
        else:
            db.run("INSERT INTO entries VALUES(?,?)", mid, uid)
            text = "You're in. Good luck!"
        count = db.one("SELECT COUNT(*) FROM entries WHERE message=?", mid)[0]
        await interaction.response.edit_message(
            embed=embed_for(interaction.client.cfg.colour, row[0], row[1], row[2], count))
        await interaction.followup.send(text, ephemeral=True)


async def finish(bot, message_id):
    db = bot.db
    gid, cid, prize, winners, ends = db.one(
        "SELECT guild,channel,prize,winners,ends FROM giveaways WHERE message=?", message_id)
    guild = bot.get_guild(gid)
    if guild is None:
        return
    channel = guild.get_channel(cid)
    if channel is None:  # Channel was deleted, so there's nowhere to announce it.
        db.run("UPDATE giveaways SET done=1 WHERE message=?", message_id)
        return
    entered = [r[0] for r in db.all("SELECT user FROM entries WHERE message=?", message_id)]
    here = [u for u in entered if guild.get_member(u)]  # People who left can't win.
    won = pick(here, winners)
    # Mark it done first, so a crash can't announce two sets of winners.
    db.run("UPDATE giveaways SET done=1 WHERE message=?", message_id)
    for u in won:  # So /reroll can't pick the same person again.
        db.run("DELETE FROM entries WHERE message=? AND user=?", message_id, u)
    names = ", ".join(f"<@{u}>" for u in won)
    result = f"**Won by** {names}" if won else "Nobody entered."
    try:
        await channel.get_partial_message(message_id).edit(
            embed=embed_for(bot.cfg.colour, prize, winners, ends, len(entered), result), view=None)
    except discord.NotFound:
        pass
    text = f"{names} won **{prize}**! Open a ticket to claim it." if won else (
        f"Nobody entered for **{prize}**.")
    await channel.send(text, allowed_mentions=discord.AllowedMentions(
        users=[discord.Object(u) for u in won]))


def add(bot):
    db = bot.db

    @tasks.loop(seconds=20)
    async def check():
        for (mid,) in db.all("SELECT message FROM giveaways WHERE done=0 AND ends<=?", time.time()):
            try:
                await finish(bot, mid)
            except discord.HTTPException as e:
                log.error("Giveaway %s: %s", mid, e)

    @check.before_loop
    async def ready():
        await bot.wait_until_ready()

    bot.giveaway_loop = check

    @bot.tree.command(description="Start a giveaway (admins)")
    @in_server
    @admin_only
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(lasts="Like 30m, 12h or 3d (up to 60d)")
    async def giveaway(interaction: discord.Interaction, prize: app_commands.Range[str, 1, 200],
                       lasts: str, winners: app_commands.Range[int, 1, 20] = 1):
        length = parse_duration(lasts)
        if length is None or length.days > 60:
            return await deny(interaction, "Use a time like `30m`, `12h` or `3d`, up to `60d`.")
        channel = find_text(interaction.guild, "giveaways")
        if channel is None:
            return await deny(interaction, "There's no #giveaways. Run `/setup` first.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        ends = time.time() + length.total_seconds()
        role = find_role(interaction.guild, "Giveaway Pings")
        message = await channel.send(
            role.mention if role else None, view=EnterView(),
            embed=embed_for(bot.cfg.colour, prize, winners, ends, 0),
            allowed_mentions=discord.AllowedMentions(roles=[role] if role else False))
        db.run("INSERT INTO giveaways VALUES(?,?,?,?,?,?,0)", message.id, interaction.guild.id,
               channel.id, prize, winners, ends)
        await interaction.followup.send(f"Started: {message.jump_url}", ephemeral=True)

    @bot.tree.command(description="Pick a new winner for the last giveaway (admins)")
    @in_server
    @admin_only
    @app_commands.default_permissions(moderate_members=True)
    async def reroll(interaction: discord.Interaction):
        row = db.one("SELECT message,prize,channel FROM giveaways WHERE guild=? AND done=1 "
                     "ORDER BY ends DESC LIMIT 1", interaction.guild.id)
        channel = row and interaction.guild.get_channel(row[2])
        if not channel:
            return await deny(interaction, "No giveaway has finished yet.")
        users = [u for (u,) in db.all("SELECT user FROM entries WHERE message=?", row[0])
                 if interaction.guild.get_member(u)]
        if not users:
            return await deny(interaction, "Nobody left to pick from.")
        winner = pick(users, 1)[0]
        db.run("DELETE FROM entries WHERE message=? AND user=?", row[0], winner)
        await channel.send(f"New winner: <@{winner}> gets **{row[1]}**!",
                           allowed_mentions=discord.AllowedMentions(users=[discord.Object(winner)]))
        await interaction.response.send_message("Done.", ephemeral=True)
