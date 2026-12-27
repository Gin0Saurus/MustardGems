"""The main file. Builds the Discord and runs tickets, suggestions, polls,
announcements, welcomes and Minecraft status. The rest is in the other files."""
import asyncio
import logging
import os
import time
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv
from mcstatus import JavaServer

import giveaways
import layout
import levels
import moderation
import guard
import roles as role_tools
import common
import setup_server
import tickets
from common import (BOT_PERMISSIONS, HERE, NO_PINGS, Config, admin_only, deny, fancy,
                    find_role, find_text, in_server, is_admin, is_mod, is_owner, is_staff,
                    log, mod_only, parse_duration, staff_only, ticket_owner_id)
from db import Database
from setup_server import refresh_panels

# ---------- the bot ----------

class SMPBot(commands.Bot):
    def __init__(self, cfg=None, db_path=HERE / "data.db"):
        intents = discord.Intents.default()
        intents.members = True          # welcome messages
        intents.message_content = True  # ticket transcripts
        super().__init__(command_prefix=commands.when_mentioned, intents=intents,
                         help_command=None, allowed_mentions=NO_PINGS)
        self.cfg = cfg or Config()
        common.links = self.cfg["links"]
        self.db = Database(db_path)
        self.ticket_lock = asyncio.Lock()
        self.setup_lock = asyncio.Lock()
        self.guard = guard.Guard(self)
        self.synced = set()
        self.renamed = {}  # channel id -> when I last renamed it
        add_commands(self)
        for part in (setup_server, guard, role_tools, moderation, levels, giveaways):
            part.add(self)
        self.tree.on_error = self.on_command_error_reply

    async def setup_hook(self):
        # Keeps old buttons working after a restart.
        for view in (role_tools.RolePanel(), tickets.TicketPanel(), tickets.TicketControls(),
                     giveaways.EnterView(), guard.ModBanAlert()):
            self.add_view(view)
        self.show_players.start()
        self.show_members.start()
        self.giveaway_loop.start()

    async def on_ready(self):
        for guild in self.guilds:
            await self.sync_to(guild)
            await self.catch_up(guild)
        link = discord.utils.oauth_url(self.user.id, permissions=BOT_PERMISSIONS,
                                       scopes=("bot", "applications.commands"))
        log.info("Online as %s.", self.user)
        if not self.guilds:
            log.info("I'm not in a Discord yet. Add me with this link:\n%s", link)
        else:
            log.info("Type /setup in your Discord. Invite link if you need it:\n%s", link)

    async def on_guild_join(self, guild):
        await self.sync_to(guild)

    async def sync_to(self, guild):
        if guild.id in self.synced:  # on_ready also fires after reconnects
            return
        self.tree.copy_global_to(guild=guild)
        try:
            await self.tree.sync(guild=guild)
            self.synced.add(guild.id)
        except discord.HTTPException as e:
            log.error("Couldn't add commands to %s: %s", guild, e)

    async def on_message(self, message):
        """This bot only uses slash commands, so ignore typed ones."""

    async def close(self):
        await super().close()
        self.db.close()

    async def on_member_join(self, member):
        channel = find_text(member.guild, "general")
        if channel is None or member.bot:
            return
        welcome = find_text(member.guild, "welcome")
        where = f" Start in {welcome.mention}." if welcome else ""
        await channel.send(f"Welcome to the sauce, {member.mention}! 🌭{where}",
                           allowed_mentions=discord.AllowedMentions(users=[member]))

    @tasks.loop(minutes=2)
    async def show_players(self):
        if not self.cfg.has_address:
            text = "Opening soon"
        else:
            status = await ping_minecraft(self.cfg["server_address"])
            text = f"{status.players.online} playing" if status else "Server offline"
        await self.change_presence(activity=discord.CustomActivity(name=text))

    @tasks.loop(minutes=1)
    async def show_members(self):
        for guild in self.guilds:
            if not guild.unavailable:  # During a Discord outage the list can be empty.
                people = sum(not m.bot for m in guild.members)
                await self.rename_counter(guild, fancy(f"👥 Members: {people:,}"))

    async def rename_counter(self, guild, name):
        channel = find_text(guild, "member-count")
        if channel is None or channel.name == name:
            return
        # Discord only allows two renames per channel every 10 minutes.
        if time.monotonic() - self.renamed.get(channel.id, -999) < 310:
            return
        self.renamed[channel.id] = time.monotonic()
        try:
            await asyncio.wait_for(channel.edit(name=name, reason="Member count"), 20)
        except (discord.HTTPException, asyncio.TimeoutError) as e:
            log.warning("Couldn't update the member count in %s: %s", guild, e)

    @show_members.before_loop
    @show_players.before_loop
    async def _wait(self):
        await self.wait_until_ready()

    async def on_command_error_reply(self, interaction, error):
        if isinstance(error, app_commands.CommandOnCooldown):
            return await deny(interaction, f"Slow down, try again in {error.retry_after:.0f} seconds.")
        if isinstance(error, app_commands.CheckFailure):
            return await deny(interaction, "You don't have permission to do that.")
        original = getattr(error, "original", error)
        if isinstance(original, discord.Forbidden):
            return await deny(interaction,
                              "Discord won't let me do that. In Server Settings > Roles, drag my "
                              "role to the top, then try again.")
        log.error("Command failed", exc_info=original)
        await deny(interaction, "Something broke. The error is in the bot's window.")


async def ping_minecraft(address):
    try:
        server = await JavaServer.async_lookup(address, timeout=5)
        return await server.async_status()
    except Exception:  # Any failure at all just means "can't reach it".
        return None


def add_commands(bot):
    tree, cfg = bot.tree, bot.cfg
    @tree.command(description="Set the Minecraft server address (admins)")
    @in_server
    @admin_only
    @app_commands.default_permissions(moderate_members=True)
    async def address(interaction: discord.Interaction,
                      new_address: app_commands.Range[str, 3, 100]):
        await interaction.response.defer(ephemeral=True, thinking=True)
        cfg["server_address"] = new_address.strip().replace("`", "")
        cfg.save()
        await refresh_panels(interaction.guild, cfg)
        await interaction.followup.send(
            f"Address set to `{cfg['server_address']}`.", ephemeral=True)

    @tree.command(description="Post an announcement (admins)")
    @in_server
    @admin_only
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.choices(ping=[app_commands.Choice(name=n, value=n)
                                for n in ("No ping", *layout.PING_ROLES)])
    async def announce(interaction: discord.Interaction,
                       title: app_commands.Range[str, 1, 200],
                       message: app_commands.Range[str, 1, 3500],
                       ping: str = "No ping"):
        channel = find_text(interaction.guild, "announcements")
        if channel is None:
            return await deny(interaction, "There's no #announcements. Run `/setup` first.")
        role = find_role(interaction.guild, ping) if ping in layout.PING_ROLES else None
        # Slash commands are one line, so \n lets you start a new one.
        embed = discord.Embed(title=title, description=message.replace("\\n", "\n"),
                              colour=cfg.colour)
        await channel.send(role.mention if role else None, embed=embed,
                           allowed_mentions=discord.AllowedMentions(roles=[role] if role else False))
        await interaction.response.send_message(f"Posted in {channel.mention}.", ephemeral=True)

    @tree.command(description="Delete recent messages in this channel (moderators)")
    @in_server
    @mod_only
    @app_commands.default_permissions(moderate_members=True)
    async def clear(interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100]):
        if ticket_owner_id(interaction.channel):
            return await deny(interaction, "Not in tickets, or the saved copy would have gaps.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        gone = await interaction.channel.purge(limit=amount, reason=f"/clear by {interaction.user}")
        await interaction.followup.send(f"Deleted {len(gone)} messages.", ephemeral=True)

    @tree.command(description="Suggest something for the server")
    @in_server
    @app_commands.checks.cooldown(1, 60)
    async def suggest(interaction: discord.Interaction,
                      idea: app_commands.Range[str, 5, 1000]):
        channel = find_text(interaction.guild, "suggestions")
        if channel is None:
            return await deny(interaction, "Suggestions aren't set up yet.")
        embed = discord.Embed(description=idea, colour=cfg.colour)
        embed.set_author(name=interaction.user.display_name,
                         icon_url=interaction.user.display_avatar.url)
        message = await channel.send(embed=embed)
        await message.add_reaction("👍")
        await message.add_reaction("👎")
        await interaction.response.send_message(f"Posted: {message.jump_url}", ephemeral=True)

    @tree.command(description="Post a poll (staff)")
    @in_server
    @staff_only
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.describe(options="Separate them with | like: Yes | No | Maybe",
                           lasts="How long it runs, like 12h or 3d (up to 32d)",
                           several="Let people pick more than one")
    async def poll(interaction: discord.Interaction, question: app_commands.Range[str, 1, 300],
                   options: str, lasts: str = "1d", several: bool = False):
        answers = [o.strip() for o in options.split("|") if o.strip()]
        length = parse_duration(lasts)
        if not 2 <= len(answers) <= 10 or any(len(a) > 55 for a in answers):
            return await deny(interaction, "Give 2 to 10 options, split with `|`, "
                                           "each 55 letters or fewer.")
        if length is None or not 3600 <= length.total_seconds() <= 32 * 86400:
            return await deny(interaction, "Pick a time from 1h to 32d, like `12h` or `3d`.")
        hours = -(-int(length.total_seconds()) // 3600)  # Discord polls use whole hours.
        poll_ = discord.Poll(question=question, duration=timedelta(hours=hours), multiple=several)
        for answer in answers:
            poll_.add_answer(text=answer)
        await interaction.response.send_message(poll=poll_)

    @tree.command(name="help", description="What this bot can do")
    @in_server
    async def help_(interaction: discord.Interaction):
        embed = discord.Embed(title="Commands", colour=cfg.colour)
        embed.add_field(name="Everyone", inline=False, value=(
            "`/ip` `/status` server info\n`/suggest` share an idea\n"
            "`/rank` `/leaderboard` chat levels"))
        if is_staff(interaction.user):
            embed.add_field(name="Staff", inline=False, value=(
                "`/warn` `/warnings` `/unwarn`\n`/timeout` `/untimeout`\n`/poll`"))
        if is_mod(interaction.user):
            embed.add_field(name="Moderators", inline=False, value="`/ban` `/kick` `/clear`")
        if is_admin(interaction.user):
            embed.add_field(name="Admins", inline=False, value=(
                "`/address` `/announce`\n`/giveaway` `/reroll`\n`/role` `/unban`"))
        if is_owner(interaction.user):
            embed.add_field(name="You", inline=False, value=(
                "`/setup` build or repair\n`/security` who could wreck the server\n"
                "`/undobans` reverse one person's bans\n`/ogs` thank everyone who stuck around"))
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @tree.command(description="Get the Minecraft server address")
    @in_server
    async def ip(interaction: discord.Interaction):
        await interaction.response.send_message(f"**{cfg['server_name']}:** `{cfg['server_address']}`")

    @tree.command(description="See if the Minecraft server is up and who's on")
    @in_server
    async def status(interaction: discord.Interaction):
        if not cfg.has_address:
            return await deny(interaction, "The server isn't open yet.")
        await interaction.response.defer(thinking=True)
        result = await ping_minecraft(cfg["server_address"])
        if result is None:
            embed = discord.Embed(title="Offline", colour=discord.Colour.red(),
                                  description="I can't reach the server right now.")
        else:
            embed = discord.Embed(
                title="Online", colour=discord.Colour.green(),
                description=f"**{result.players.online}/{result.players.max}** playing\n"
                            f"Version: {result.version.name}\nAddress: `{cfg['server_address']}`")
            names = [discord.utils.escape_markdown(p.name) for p in result.players.sample or []]
            if names:
                embed.add_field(name="Some of who's on", value=", ".join(names[:12])[:1000])
        await interaction.followup.send(embed=embed)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    load_dotenv(HERE / ".env")
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token or token == "paste-your-token-here":
        raise SystemExit("No token found. Open the .env file and paste your bot token in it.")
    try:
        SMPBot().run(token, log_handler=None)
    except discord.LoginFailure:
        raise SystemExit("Discord rejected the token. Reset it in the Developer Portal and paste the new one.")
    except discord.PrivilegedIntentsRequired:
        raise SystemExit("Turn on 'Server Members Intent' and 'Message Content Intent' "
                         "in the Developer Portal, under Bot.")


if __name__ == "__main__":
    main()
