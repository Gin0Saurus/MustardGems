"""Warnings, timeouts, kicks, bans, and the server log."""
import time
from datetime import timedelta

import discord
from discord import app_commands

import layout
from common import (admin_only, deny, in_server, is_admin, is_staff, mod_only, parse_duration, staff_only,
                    ticket_owner_id, write_log)

RED, ORANGE, GREEN, GREY = 0xE74C3C, 0xE67E22, 0x2ECC71, 0x95A5A6
Reason = app_commands.Range[str, 3, 400]


def why_not(interaction, member):
    """A reason this person can't be punished by this member of staff, or None."""
    actor, guild = interaction.user, interaction.guild
    if member.id == actor.id:
        return "You can't do that to yourself."
    if member.id == guild.me.id:
        return "Nice try."
    if member.id == guild.owner_id:
        return "You can't do that to the owner."
    if actor.id != guild.owner_id and member.top_role >= actor.top_role:
        return "Their role is the same as yours or higher."
    if is_staff(member) and not is_admin(actor):
        return "Only an admin can do that to staff."
    if member.top_role >= guild.me.top_role:
        return "Their role is above mine. Drag my role to the top in Server Settings > Roles."
    return None


async def tell(member, text):
    """Message someone privately. Lots of people have these off, and that's fine."""
    try:
        await member.send(text)
        return True
    except discord.HTTPException:
        return False


def add(bot):
    db, tree = bot.db, bot.tree

    def active(guild_id, user_id):
        since = time.time() - layout.WARNING_DAYS * 86400
        return db.one("SELECT COUNT(*) FROM warnings WHERE guild=? AND user=? AND at>?",
                      guild_id, user_id, since)[0]

    @tree.command(description="Warn someone (staff)")
    @in_server
    @staff_only
    @app_commands.default_permissions(moderate_members=True)
    async def warn(interaction: discord.Interaction, member: discord.Member, reason: Reason):
        if problem := why_not(interaction, member):
            return await deny(interaction, problem)
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        db.run("INSERT INTO warnings(guild,user,staff,reason,at) VALUES(?,?,?,?,?)",
               guild.id, member.id, interaction.user.id, reason, time.time())
        count = active(guild.id, member.id)
        told = await tell(member, f"You were warned in **{guild.name}**: {reason}")
        text = f"{member.mention} warned: {reason}\nWarnings in {layout.WARNING_DAYS} days: {count}"
        if count >= layout.WARNINGS_BEFORE_TIMEOUT:
            try:
                await member.timeout(timedelta(hours=1), reason=f"{count} warnings")
                text += "\nTimed out for 1 hour automatically."
            except discord.HTTPException:
                text += "\nI tried to time them out, but Discord wouldn't let me."
        await interaction.followup.send(
            text + ("" if told else "\nTheir DMs are off, so tell them yourself."), ephemeral=True)
        await write_log(guild, "mod-log", "Warning",
                        f"{text}\nBy {interaction.user.mention}", ORANGE)

    @tree.command(description="See someone's warnings (staff)")
    @in_server
    @staff_only
    @app_commands.default_permissions(moderate_members=True)
    async def warnings(interaction: discord.Interaction, user: discord.User):
        rows = db.all("SELECT id,staff,reason,at FROM warnings WHERE guild=? AND user=? "
                      "ORDER BY id DESC LIMIT 15", interaction.guild.id, user.id)
        if not rows:
            return await interaction.response.send_message(
                f"{user.mention} has no warnings.", ephemeral=True)
        lines = [f"**#{i}** <t:{int(at)}:d> by <@{staff}>: {reason[:180]}"
                 for i, staff, reason, at in rows]
        await interaction.response.send_message(embed=discord.Embed(
            title=f"Warnings for {user}", description="\n".join(lines), colour=ORANGE),
            ephemeral=True)

    @tree.command(description="Remove a warning by its number (staff)")
    @in_server
    @staff_only
    @app_commands.default_permissions(moderate_members=True)
    async def unwarn(interaction: discord.Interaction, number: app_commands.Range[int, 1]):
        row = db.one("SELECT user,reason FROM warnings WHERE guild=? AND id=?",
                     interaction.guild.id, number)
        if row is None:
            return await deny(interaction, "There's no warning with that number.")
        if row[0] == interaction.user.id:
            return await deny(interaction, "You can't remove your own warning.")
        db.run("DELETE FROM warnings WHERE guild=? AND id=?", interaction.guild.id, number)
        await interaction.response.send_message(f"Removed warning #{number}.", ephemeral=True)
        await write_log(interaction.guild, "mod-log", "Warning removed",
                        f"#{number} for <@{row[0]}>: {row[1]}\nBy {interaction.user.mention}", GREEN)

    @tree.command(description="Stop someone talking for a while (staff)")
    @in_server
    @staff_only
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(lasts="Like 10m, 2h or 1d (up to 28d)")
    async def timeout(interaction: discord.Interaction, member: discord.Member, lasts: str,
                      reason: Reason):
        if problem := why_not(interaction, member):
            return await deny(interaction, problem)
        length = parse_duration(lasts)
        if length is None or length > timedelta(days=28):
            return await deny(interaction, "Use a time like `10m`, `2h` or `1d`, up to `28d`.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        await member.timeout(length, reason=f"{interaction.user}: {reason}")
        await tell(member, f"You were timed out in **{interaction.guild.name}** for {lasts}: {reason}")
        text = f"{member.mention} timed out for {lasts}: {reason}"
        await interaction.followup.send(text, ephemeral=True)
        await write_log(interaction.guild, "mod-log", "Timeout",
                        f"{text}\nBy {interaction.user.mention}", ORANGE)

    @tree.command(description="End someone's timeout early (staff)")
    @in_server
    @staff_only
    @app_commands.default_permissions(moderate_members=True)
    async def untimeout(interaction: discord.Interaction, member: discord.Member):
        if problem := why_not(interaction, member):
            return await deny(interaction, problem)
        await member.timeout(None, reason=f"Ended by {interaction.user}")
        await interaction.response.send_message(f"{member.mention} can talk again.", ephemeral=True)
        await write_log(interaction.guild, "mod-log", "Timeout ended",
                        f"{member.mention}\nBy {interaction.user.mention}", GREEN)

    @tree.command(description="Kick someone, they can rejoin (moderators)")
    @in_server
    @mod_only
    @app_commands.default_permissions(moderate_members=True)
    async def kick(interaction: discord.Interaction, member: discord.Member, reason: Reason):
        if problem := why_not(interaction, member):
            return await deny(interaction, problem)
        await interaction.response.defer(ephemeral=True, thinking=True)
        if not await bot.guard.allow(interaction, "bans and kicks"):
            return
        # Has to be sent first: the bot can't message them once they've gone.
        await tell(member, f"You were kicked from **{interaction.guild.name}**: {reason}")
        await member.kick(reason=f"{interaction.user}: {reason}")
        text = f"{member.mention} ({member}) kicked: {reason}"
        await interaction.followup.send(text, ephemeral=True)
        await write_log(interaction.guild, "mod-log", "Kick",
                        f"{text}\nBy {interaction.user.mention}", RED)

    @tree.command(description="Ban someone (moderators, limited)")
    @in_server
    @mod_only
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(delete_days="Also delete their messages from this many days")
    async def ban(interaction: discord.Interaction, user: discord.User, reason: Reason,
                  delete_days: app_commands.Range[int, 0, 7] = 0):
        guild = interaction.guild
        member = guild.get_member(user.id)
        if member and (problem := why_not(interaction, member)):
            return await deny(interaction, problem)
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with bot.guard.ban_lock:  # One at a time, so nobody can race past the limit.
            if bot.guard.bans_left(interaction.user) == 0:
                return await deny(interaction, "You've used all your bans. An admin has been "
                                               "told and can let you carry on.")
            if not await bot.guard.allow(interaction, "bans and kicks"):
                return
            if member:
                await tell(member, f"You were banned from **{guild.name}**: {reason}")
            await guild.ban(user, reason=f"{interaction.user}: {reason}",
                            delete_message_seconds=delete_days * 86400)
            await bot.guard.banned(interaction.user, user.id)
        text = f"{user.mention} ({user}) banned: {reason}"
        left = bot.guard.bans_left(interaction.user)
        if left is not None:
            text += f"\nBans left: {left}"
        await interaction.followup.send(text, ephemeral=True)
        await write_log(guild, "mod-log", "Ban", f"{text}\nBy {interaction.user.mention}", RED)

    @tree.command(description="Unban someone by their user ID (admins)")
    @in_server
    @admin_only
    @app_commands.default_permissions(moderate_members=True)
    async def unban(interaction: discord.Interaction, user_id: str):
        if not user_id.strip().isdigit():
            return await deny(interaction, "That needs to be a user ID, which is a long number.")
        target = discord.Object(int(user_id))
        try:
            await interaction.guild.unban(target, reason=f"Unbanned by {interaction.user}")
        except discord.NotFound:
            return await deny(interaction, "That person isn't banned.")
        await interaction.response.send_message(f"<@{target.id}> unbanned.", ephemeral=True)
        await write_log(interaction.guild, "mod-log", "Unban",
                        f"<@{target.id}>\nBy {interaction.user.mention}", GREEN)

    # ---------- server log ----------

    def worth_logging(message):
        return (message.guild and not message.author.bot
                and ticket_owner_id(message.channel) is None)

    async def deleted(message):
        if worth_logging(message) and (message.content or message.attachments):
            files = "".join(f"\n[file] {a.filename}" for a in message.attachments)
            await write_log(message.guild, "server-log", "Message deleted",
                            f"{message.author.mention} in {message.channel.mention}\n"
                            f"{message.content[:3000]}{files}", RED)

    async def edited(before, after):
        if worth_logging(after) and before.content != after.content:
            await write_log(after.guild, "server-log", "Message edited",
                            f"{after.author.mention} in {after.channel.mention} "
                            f"([jump]({after.jump_url}))\n**Before:** {before.content[:1700]}\n"
                            f"**After:** {after.content[:1700]}")

    async def joined(member):
        await write_log(member.guild, "server-log", "Joined",
                        f"{member.mention} ({member})\nAccount made "
                        f"<t:{int(member.created_at.timestamp())}:R>", GREEN)

    async def left(member):
        await write_log(member.guild, "server-log", "Left", f"{member.mention} ({member})")

    bot.add_listener(deleted, "on_message_delete")
    bot.add_listener(edited, "on_message_edit")
    bot.add_listener(joined, "on_member_join")
    bot.add_listener(left, "on_member_remove")
