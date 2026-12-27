"""Chat levels. You get XP at most once a minute, so spamming does nothing."""
import random
import time

import discord

import layout
from common import find_role, find_text, in_server, log, ticket_owner_id

QUIET = ("bot-commands", "staff-chat")  # No XP here.


def xp_for(level):
    return 50 * level * (level + 1)


def level_at(xp):
    level = 0
    while xp >= xp_for(level + 1):
        level += 1
    return level


def role_name_for(level):
    earned = [name for need, name in layout.LEVEL_ROLES if level >= need]
    return earned[-1] if earned else None


async def fix_role(member, level):
    """Give the best role they've earned and take the older ones. True if they got a new one."""
    best = role_name_for(level)
    ours = [find_role(member.guild, n) for _, n in layout.LEVEL_ROLES]
    new = find_role(member.guild, best) if best else None
    old = [r for r in member.roles if r in ours and r != new]
    gained = new is not None and new not in member.roles
    try:
        if gained:
            await member.add_roles(new, reason=f"Reached level {level}")
        if old:
            await member.remove_roles(*old, reason="Moved up")
    except discord.HTTPException as e:
        log.warning("Couldn't update level role: %s", e)
        return False
    return gained


def add(bot):
    db = bot.db

    async def on_chat(message):
        if (message.guild is None or message.author.bot
                or not isinstance(message.author, discord.Member)
                or message.channel in [find_text(message.guild, k) for k in QUIET]
                or ticket_owner_id(message.channel) is not None):
            return
        gid, uid, now = message.guild.id, message.author.id, time.time()
        xp, last = db.one("SELECT xp,last FROM xp WHERE guild=? AND user=?", gid, uid) or (0, 0)
        if now - last < 60:
            return
        new = xp + random.randint(15, 25)
        db.run("INSERT INTO xp VALUES(?,?,?,?) ON CONFLICT(guild,user) "
               "DO UPDATE SET xp=excluded.xp, last=excluded.last", gid, uid, new, now)
        level = level_at(new)
        if level > level_at(xp) and await fix_role(message.author, level):
            channel = find_text(message.guild, "general") or message.channel
            await channel.send(f"{message.author.mention} just hit **{role_name_for(level)}** "
                               f"(level {level})!",
                               allowed_mentions=discord.AllowedMentions(users=[message.author]))

    async def came_back(member):
        row = db.one("SELECT xp FROM xp WHERE guild=? AND user=?", member.guild.id, member.id)
        if row:
            await fix_role(member, level_at(row[0]))

    bot.add_listener(on_chat, "on_message")
    bot.add_listener(came_back, "on_member_join")

    @bot.tree.command(description="See your chat level")
    @in_server
    async def rank(interaction: discord.Interaction, member: discord.Member = None):
        member = member or interaction.user
        gid = interaction.guild.id
        row = db.one("SELECT xp FROM xp WHERE guild=? AND user=?", gid, member.id)
        if row is None:
            return await interaction.response.send_message(
                f"{member.display_name} hasn't earned any XP yet.", ephemeral=True)
        xp, level = row[0], level_at(row[0])
        place = db.one("SELECT COUNT(*) FROM xp WHERE guild=? AND xp>?", gid, xp)[0] + 1
        base, goal = xp_for(level), xp_for(level + 1)
        filled = int(10 * (xp - base) / (goal - base))
        embed = discord.Embed(
            colour=bot.cfg.colour,
            description=f"**Level {level}**, place #{place}\n"
                        f"{'🟩' * filled}{'⬛' * (10 - filled)}\n{goal - xp} XP to level {level + 1}")
        embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(description="The most active people")
    @in_server
    async def leaderboard(interaction: discord.Interaction):
        rows = db.all("SELECT user,xp FROM xp WHERE guild=? ORDER BY xp DESC LIMIT 10",
                      interaction.guild.id)
        text = "\n".join(f"**{i}.** <@{u}>: level {level_at(x)}" for i, (u, x) in enumerate(rows, 1))
        await interaction.response.send_message(embed=discord.Embed(
            title="Most active", description=text or "Nobody yet. Get chatting!",
            colour=bot.cfg.colour))
