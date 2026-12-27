"""Stops one person wrecking the server, and helps undo it if they've already tried."""
import asyncio
import re
import time
from collections import defaultdict, deque
from datetime import timedelta

import discord
from discord import app_commands

import layout
from common import (NO_PINGS, SafeView, deny, find_role, find_text, has, in_server, is_admin, log, owner_only, powers,
                    write_log)

A = discord.AuditLogAction
WATCHED = {
    A.ban: "bans and kicks",
    A.kick: "bans and kicks",
    A.channel_delete: "channels deleted",
    A.role_delete: "roles deleted",
    A.webhook_create: "webhooks made",
}


class Guard:
    def __init__(self, bot):
        self.bot = bot
        self.seen = defaultdict(deque)
        self.ban_lock = asyncio.Lock()

    # ---------- moderators' bans ----------

    def bans_left(self, member):
        """How many bans a moderator has left. None means no limit (admins and you)."""
        if is_admin(member):
            return None
        gid, uid, db = member.guild.id, member.id, self.bot.db
        since = time.time() - layout.MOD_BAN_HOURS * 3600
        allowed_again = db.one("SELECT MAX(at) FROM ban_passes WHERE guild=? AND user=?",
                               gid, uid)[0] or 0
        used = db.one("SELECT COUNT(*) FROM bans WHERE guild=? AND staff=? AND at>?",
                      gid, uid, max(since, allowed_again))[0]
        return max(0, layout.MOD_BAN_LIMIT - used)

    async def banned(self, member, target_id):
        """Write a ban down, and tell the admins if that was a moderator's last one."""
        before = self.bans_left(member)
        self.bot.db.run("INSERT INTO bans VALUES(?,?,?,?)", member.guild.id, target_id,
                        member.id, time.time())
        if before == 1:
            await self.tell_admins(member)

    async def tell_admins(self, member):
        guild = member.guild
        channel, admin = find_text(guild, "security"), find_role(guild, "Admin")
        recent = self.bot.db.all(
            "SELECT user,at FROM bans WHERE guild=? AND staff=? ORDER BY at DESC LIMIT ?",
            guild.id, member.id, layout.MOD_BAN_LIMIT)
        embed = discord.Embed(
            title=f"{member.display_name} has made {layout.MOD_BAN_LIMIT} bans", colour=0xE67E22,
            description=f"{member.mention} can't use `/ban` again until one of you lets them, or "
                        f"for up to {layout.MOD_BAN_HOURS} hours.\n\n**Who they banned**\n"
                        + "\n".join(f"<@{u}> <t:{int(at)}:R>" for u, at in recent))
        embed.set_footer(text=f"ID {member.id}")
        people = [discord.Object(guild.owner_id)]
        try:
            await channel.send(
                f"⚠️ {admin.mention if admin else ''} <@{guild.owner_id}>", embed=embed,
                view=ModBanAlert(), allowed_mentions=discord.AllowedMentions(
                    users=people, roles=[admin] if admin else False))
        except (discord.HTTPException, AttributeError) as e:
            log.error("Couldn't tell the admins about %s's bans: %s", member, e)

    def count(self, guild_id, user_id, what):
        """Add one, and say how many there have been in the last few minutes."""
        times, now = self.seen[guild_id, user_id, what], time.time()
        times.append(now)
        while times and times[0] < now - layout.GUARD_MINUTES * 60:
            times.popleft()
        return len(times)

    async def allow(self, interaction, what):
        """For the bot's own /ban and /kick. False means stop."""
        user, guild = interaction.user, interaction.guild
        if user.id == guild.owner_id:
            return True
        if self.count(guild.id, user.id, what) <= layout.GUARD[what]:
            return True
        await self.trip(guild, user.id, what)
        await deny(interaction, "That's too many in a short time, so I've stopped you and told "
                                "the owner.")
        return False

    async def trip(self, guild, user_id, what, limit=None):
        """Take away everything they could do damage with, then shout for the owner."""
        self.seen.pop((guild.id, user_id, what), None)
        member = guild.get_member(user_id)
        done = "They've already left the server."
        if member and member.bot:
            try:
                await member.kick(reason=f"Too many {what}")
                done = "It's a bot, so I kicked it."
            except discord.HTTPException:
                done = "It's a bot and I could NOT kick it. **Remove it yourself now.**"
        elif member:
            staff_ids = {r.id for k in layout.STAFF if (r := find_role(guild, k))}
            bad = [r for r in member.roles if powers(r) or r.id in staff_ids]
            can = [r for r in bad if r < guild.me.top_role and not r.managed]
            cannot = [r for r in bad if r not in can]
            try:
                if can:
                    await member.remove_roles(*can, reason=f"Too many {what}")
                done = "I took these roles off them: " + (", ".join(r.name for r in can) or "none")
            except discord.HTTPException:
                cannot = bad
                done = "I could NOT take their roles."
            if cannot:
                done += ("\n**They still have: " + ", ".join(r.name for r in cannot)
                         + ". Take those off yourself now.**")
        text = (f"<@{user_id}> went over the limit for **{what}** "
                f"({limit or f'{layout.GUARD[what]} in {layout.GUARD_MINUTES} minutes'}).\n{done}\n\n"
                f"To reverse their bans, use `/undobans` with ID `{user_id}`.")
        log.warning("GUARD: %s", text)
        channel = find_text(guild, "security")
        if channel:
            try:
                await channel.send(
                    f"🚨 <@{guild.owner_id}>", embed=discord.Embed(
                        title="Stopped someone", description=text, colour=0xE74C3C),
                    allowed_mentions=discord.AllowedMentions(users=[discord.Object(guild.owner_id)]))
            except discord.HTTPException:
                pass
        try:
            await guild.owner.send(f"🚨 **{guild.name}**\n{text}")
        except (discord.HTTPException, AttributeError):
            pass


class ModBanAlert(SafeView):
    def __init__(self):
        super().__init__(timeout=None)

    async def who(self, interaction):
        if not is_admin(interaction.user):
            await deny(interaction, "Only admins can decide this.")
            return None
        found = re.search(r"ID (\d+)", interaction.message.embeds[0].footer.text or "")
        return int(found[1]) if found else None

    async def settle(self, interaction, text):
        await interaction.response.edit_message(content=f"{text} Decided by "
                                                f"{interaction.user.mention}.", view=None,
                                                allowed_mentions=NO_PINGS)

    @discord.ui.button(label="Let them carry on", style=discord.ButtonStyle.success,
                       custom_id="modbans:allow")
    async def carry_on(self, interaction, _button):
        uid = await self.who(interaction)
        if uid:
            interaction.client.db.run("INSERT INTO ban_passes VALUES(?,?,?)",
                                      interaction.guild.id, uid, time.time())
            await self.settle(interaction, f"✅ <@{uid}> has {layout.MOD_BAN_LIMIT} more bans.")

    @discord.ui.button(label="Take their mod role", style=discord.ButtonStyle.danger,
                       custom_id="modbans:strip")
    async def strip(self, interaction, _button):
        uid = await self.who(interaction)
        if not uid:
            return
        guild = interaction.guild
        member, role = guild.get_member(uid), find_role(guild, "Moderator")
        if member and role in member.roles:
            await member.remove_roles(role, reason=f"Too many bans, decided by {interaction.user}")
        await self.settle(interaction, f"🔨 <@{uid}> isn't a moderator any more. To reverse their "
                                       f"bans, the owner can use `/undobans` with ID `{uid}`.")


async def bans_by(bot, guild, user_id):
    """People still banned whose latest ban was by this person. Discord keeps about 45 days."""
    latest, since = {}, discord.utils.utcnow() - timedelta(days=45)
    async for entry in guild.audit_logs(action=A.ban, limit=None):  # Newest first.
        if entry.created_at < since:
            break
        latest.setdefault(entry.target.id, (entry.user_id, entry.created_at.timestamp()))
    # Bans through /ban show up as the bot's, so use our own note of who asked.
    for target, staff, at in bot.db.all(
            "SELECT user,staff,at FROM bans WHERE guild=? ORDER BY at", guild.id):
        if target not in latest or latest[target][0] == guild.me.id or latest[target][1] < at - 60:
            latest[target] = (staff, at)
    return [ban.user async for ban in guild.bans(limit=None)
            if latest.get(ban.user.id, (0,))[0] == user_id and ban.user.id != user_id]


class ConfirmUndo(SafeView):
    def __init__(self, targets, staff_id):
        super().__init__(timeout=300)
        self.targets, self.staff_id = targets, staff_id

    @discord.ui.button(label="Unban them all", style=discord.ButtonStyle.danger)
    async def go(self, interaction, _button):
        await interaction.response.edit_message(
            content=f"Unbanning {len(self.targets)}. I'll post in the mod log when it's done.",
            embed=None, view=None)
        guild, done, failed = interaction.guild, 0, []
        for user in self.targets:
            try:
                await guild.unban(user, reason=f"Undoing bans by {self.staff_id}")
                done += 1
            except discord.NotFound:
                done += 1  # Somebody else got there first.
            except discord.HTTPException:
                failed.append(str(user))
        text = f"Unbanned {done} people that <@{self.staff_id}> had banned."
        if failed:
            text += "\nThese failed: " + ", ".join(failed)
        await write_log(guild, "mod-log", "Bans reversed",
                        f"{text}\nBy {interaction.user.mention}", 0x2ECC71)


def add(bot):
    async def watch(entry):
        guild, uid = entry.guild, entry.user_id
        if uid is None or uid in (guild.owner_id, guild.me.id) or uid in layout.TRUSTED_BOTS:
            return
        if entry.action is A.bot_add:
            return await write_log(guild, "security", "A bot was added",
                                   f"<@{uid}> added <@{entry.target.id}>. If you don't know it, "
                                   "kick it.", 0xE67E22)
        what = WATCHED.get(entry.action)
        member = guild.get_member(uid)
        # A moderator using Discord's own ban button instead of /ban still has the same limit.
        if entry.action is A.ban and member and not member.bot and has(member, "Moderator") \
                and not is_admin(member):
            async with bot.guard.ban_lock:
                over = bot.guard.bans_left(member) == 0
                await bot.guard.banned(member, entry.target.id)
            if over:
                return await bot.guard.trip(
                    guild, uid, "bans and kicks",
                    f"{layout.MOD_BAN_LIMIT} bans in {layout.MOD_BAN_HOURS} hours")
        if what and bot.guard.count(guild.id, uid, what) > layout.GUARD[what]:
            await bot.guard.trip(guild, uid, what)

    bot.add_listener(watch, "on_audit_log_entry_create")

    @bot.tree.command(description="Who could wreck this server right now? (owner)")
    @in_server
    @owner_only
    @app_commands.default_permissions(moderate_members=True)
    async def security(interaction: discord.Interaction):
        guild = interaction.guild
        lines, above = [], []
        for role in sorted(guild.roles, reverse=True):
            bad = powers(role)
            if not bad or role == guild.me.top_role or role in guild.me.roles and role.managed:
                continue
            who = "everyone" if role.is_default() else f"{len(role.members)} people or bots"
            shown = "**full admin**" if "administrator" in bad else ", ".join(bad).replace("_", " ")
            lines.append(f"{role.mention} ({who}): {shown}")
            if role > guild.me.top_role:
                above.append(role.mention)
        embed = discord.Embed(title="🚨 Security check", colour=0xE67E22 if lines else 0x2ECC71)
        text = "\n".join(lines[:15]) or "No role has dangerous powers. Good."
        embed.add_field(name="Roles that could do damage", value=text[:1020], inline=False)
        if above:
            embed.add_field(name="I can't stop these", inline=False, value=(
                ", ".join(above)[:800] + "\nThey're above my role. In **Server Settings > Roles**, "
                "drag mine above them."))
        if guild.mfa_level is not discord.MFALevel.require_2fa:
            embed.add_field(name="Two-factor login isn't required for staff", inline=False, value=(
                "Turn it on in **Server Settings > Safety Setup**. It stops stolen accounts."))
        if lines:
            embed.set_footer(text="Staff can ban and kick with /ban and /kick instead, "
                                  "which are logged and limited.")
        await interaction.response.send_message(embed=embed, ephemeral=True,
                                                allowed_mentions=NO_PINGS)

    @bot.tree.command(description="Unban everyone one person banned (owner)")
    @in_server
    @owner_only
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(staff_id="User ID of whoever did the banning")
    async def undobans(interaction: discord.Interaction, staff_id: str):
        if not staff_id.strip().isdigit():
            return await deny(interaction, "That needs to be a user ID, which is a long number.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        sid = int(staff_id)
        targets = await bans_by(bot, interaction.guild, sid)
        if not targets:
            return await interaction.followup.send(
                "Nobody they banned is still banned. Discord only remembers about 45 days.",
                ephemeral=True)
        names = ", ".join(discord.utils.escape_markdown(str(u)) for u in targets)
        if len(names) > 3500:
            names = names[:3500] + "..."
        await interaction.followup.send(
            embed=discord.Embed(title=f"{len(targets)} people banned by {sid}", description=names,
                                colour=0xE67E22),
            view=ConfirmUndo(targets, sid), ephemeral=True)
