"""Shared bits used by every part of the bot."""
import json
import logging
import re
import unicodedata
from datetime import timedelta
from pathlib import Path

import discord
from discord import app_commands

import layout

HERE = Path(__file__).parent
CONFIG_FILE = HERE / "config.json"
DEFAULTS = {
    "server_name": "Mustard SMP",
    "server_address": "coming soon",
    "colour": layout.MUSTARD,
    "panels": {},
    "links": {},
    "ogs_done": [],
}
NO_PINGS = discord.AllowedMentions.none()
log = logging.getLogger("smpbot")

# Everything the bot needs, and nothing more. The invite link uses this.
BOT_PERMISSIONS = discord.Permissions(
    view_channel=True, send_messages=True, embed_links=True, attach_files=True,
    read_message_history=True, add_reactions=True, manage_messages=True,
    manage_channels=True, manage_roles=True, manage_guild=True,
    moderate_members=True, kick_members=True, ban_members=True,
    view_audit_log=True, create_instant_invite=True,
    mention_everyone=True, send_polls=True, use_application_commands=True, connect=True, speak=True,
    create_public_threads=True, create_private_threads=True,
    send_messages_in_threads=True,
)


class Config:
    def __init__(self, path=CONFIG_FILE):
        self.path = Path(path)
        self.data = json.loads(json.dumps(DEFAULTS))
        if self.path.exists():
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))

    def save(self):
        # Write to a second file first, so a crash can't leave half a config.
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value

    @property
    def colour(self):
        try:
            return discord.Colour.from_str(self["colour"])
        except ValueError:
            return discord.Colour.from_str(layout.MUSTARD)

    @property
    def has_address(self):
        return "." in self["server_address"] and " " not in self["server_address"]


# Which real channel or role is which. /setup fills this in, keyed by server.
# Nothing is ever guessed from a name after that, so renaming things is safe.
links = {}


def linked(guild, kind):
    return links.setdefault(str(guild.id), {}).setdefault(kind, {})


def fancy(name):
    """Put a channel name in the server's lettering."""
    return name.translate(str.maketrans(layout.NORMAL, layout.FANCY))


def plain(name):
    """'📢・Announcements' -> 'announcements', so decorated names still match."""
    name = unicodedata.normalize("NFKC", name)  # Turns fancy letters back into normal ones.
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("&", "")).strip("-")


def find_text(guild, key):
    return guild.get_channel(linked(guild, "channels").get(key, 0))


def find_role(guild, key):
    return guild.get_role(linked(guild, "roles").get(key, 0))


def has(member, *keys):
    ours = {r.id for r in member.roles}
    return any(linked(member.guild, "roles").get(k) in ours for k in keys)


def is_owner(member):
    return member.id == member.guild.owner_id


def is_admin(member):
    return is_owner(member) or member.guild_permissions.administrator or has(member, "Admin")


def is_mod(member):
    return is_admin(member) or has(member, "Moderator")


def is_staff(member):
    return is_mod(member) or has(member, "Helper")


# Anything here could be used to wreck the server.
DANGEROUS = ("administrator", "manage_guild", "manage_roles", "manage_channels", "manage_webhooks",
             "ban_members", "kick_members", "mention_everyone")
# Anything here means a role is for staff, so members must never be able to pick it.
STAFFISH = DANGEROUS + ("manage_messages", "moderate_members", "view_audit_log", "manage_nicknames")


def powers(role, wanted=DANGEROUS):
    return [p for p in wanted if getattr(role.permissions, p)]


async def deny(interaction, text):
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True)
    else:
        await interaction.response.send_message(text, ephemeral=True)


class SafeView(discord.ui.View):
    async def on_error(self, interaction, error, _item):
        await interaction.client.on_command_error_reply(interaction, error)


# ---------- shared checks and helpers ----------

owner_only = app_commands.check(lambda i: is_owner(i.user))
admin_only = app_commands.check(lambda i: is_admin(i.user))
mod_only = app_commands.check(lambda i: is_mod(i.user))
staff_only = app_commands.check(lambda i: is_staff(i.user))
in_server = app_commands.guild_only()

UNITS = {"m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_duration(text):
    """'30m', '2h', '1d12h' -> timedelta. None if it makes no sense."""
    text = text.lower().replace(" ", "")
    if not re.fullmatch(r"(\d{1,5}[mhdw])+", text):
        return None
    total = sum(int(n) * UNITS[u] for n, u in re.findall(r"(\d+)([mhdw])", text))
    return timedelta(seconds=total) if total else None


async def write_log(guild, channel_name, title, text, colour=0x95A5A6):
    channel = find_text(guild, channel_name)
    if channel is None:
        return
    embed = discord.Embed(title=title, description=text[:4000], colour=colour,
                          timestamp=discord.utils.utcnow())
    try:
        await channel.send(embed=embed, allowed_mentions=NO_PINGS)
    except discord.HTTPException as e:
        log.warning("Couldn't write to #%s: %s", channel_name, e)


def ticket_owner_id(channel):
    topic = getattr(channel, "topic", None) or ""
    if topic.startswith("ticket:"):
        value = topic.split(":", 1)[1].split()[0]
        return int(value) if value.isdigit() else None
    return None
