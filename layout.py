"""What the Mustard SMP Discord looks like. Change the words here, restart, then run /setup.

/setup shows you its plan first. It reuses channels and roles you already have,
only adds what's missing, and never deletes or renames anything.
"""
import discord

P = discord.Permissions
MUSTARD = "#FBC200"


def role(name, colour=0, hoist=False, also=(), **perms):
    """also = other names this role might already have in your Discord."""
    return {"name": name, "colour": colour, "hoist": hoist, "also": also, "permissions": P(**perms)}


PLAYSTYLES = ("Fighter", "Builder", "Explorer", "Trader", "Redstoner", "Farmer")
PLATFORMS = ("Java", "Bedrock")
REGIONS = ("Europe", "Americas", "Asia & Oceania", "Africa & Middle East")
PING_ROLES = ("Update Pings", "Event Pings", "Giveaway Pings")

# Earned by chatting: (level needed, role). People keep only their best one.
LEVEL_ROLES = [(5, "Sachet"), (10, "Squeezy Bottle"), (20, "Jar"), (35, "Vat")]

# Staff can't ban, kick or delete channels through Discord itself, on purpose.
# They use the bot's commands, which are logged and limited (see GUARD below).
ROLES = [
    role("Owner", 0x992D22, True),
    role("Admin", 0xE74C3C, True, ("admins", "administrator", "co-owner"),
         manage_messages=True, moderate_members=True),
    role("Moderator", 0x3498DB, True, ("mod", "mods", "moderators"),
         manage_messages=True, moderate_members=True),
    role("Helper", 0x1ABC9C, True, ("helpers", "trial-mod", "trainee"), moderate_members=True),
    role("Build Team", 0xE67E22, True, ("builders", "build-team")),
    role("Content Creator", 0x9B59B6, True, ("creator", "youtuber", "streamer", "media")),
    role("Supporter", 0xFF7AB6, True, ("donator", "donor", "vip")),
    role("OG Mustard", 0xFFD500, True, ("og", "ogs", "og-member")),
    *[role(name) for _, name in reversed(LEVEL_ROLES)],
    role("Member", 0, False, ("members", "player", "players")),
    *[role(n) for n in PLAYSTYLES + PLATFORMS + REGIONS + PING_ROLES],
]
STAFF = ("Admin", "Moderator", "Helper")
# What /role can hand out. Admin is missing on purpose: only you can give that, by hand.
GIVEABLE = ("Moderator", "Helper", "Build Team", "Content Creator", "Supporter", "OG Mustard")

# ---------- protection ----------
# How many of these one person can do in 10 minutes before the bot takes their staff roles.
# You (the owner) are never limited.
GUARD_MINUTES = 10
GUARD = {
    "bans and kicks": 5,
    "channels deleted": 2,
    "roles deleted": 2,
    "webhooks made": 4,
}
# Moderators get this many bans, then admins are pinged and they can't ban anyone else
# until an admin says so or the time runs out.
MOD_BAN_LIMIT = 5
MOD_BAN_HOURS = 24

# Bots you trust to go over those limits, by user ID. Example: {123456789012345678}
TRUSTED_BOTS = set()

# This many warnings inside this many days gives an automatic 1 hour timeout.
WARNINGS_BEFORE_TIMEOUT = 3
WARNING_DAYS = 30

# ---------- channels ----------
# access: "open"  = everyone can talk
#         "read"  = everyone can read, only Admins can post
#         "staff" = only staff can see it
# (key, emoji, kind, access, topic, other names it might already have)
# The lettering used in channel names, matched up with the normal letters.
# To go back to normal text, make FANCY the same as NORMAL.
NORMAL = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890"
FANCY = "𝐚𝐛𝐜𝐝𝐞𝐟𝐠𝐡𝐢𝐣𝐤𝐥𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐭𝐮𝐯𝐰𝐱𝐲𝐳𝐀𝐁𝐂𝐃𝐄𝐅𝐆𝐇𝐈𝐉𝐊𝐋𝐌𝐍𝐎𝐏𝐐𝐑𝐒𝐓𝐔𝐕𝐖𝐗𝐘𝐙𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗𝟎"

CATEGORIES = [
    ("top", None, [  # No category, so Discord keeps it at the very top.
        ("member-count", "👥", "voice", "locked", None, ()),
    ]),
    ("start", "🌭 START HERE", [
        ("welcome", "👋", "text", "read", "What Mustard SMP is and how to join", ("start-here",)),
        ("rules", "📜", "text", "read", "Short list, please read it", ("server-rules", "discord-rules")),
        ("announcements", "📢", "text", "read", "News and updates", ("announcement", "news", "updates")),
        ("pick-your-roles", "🎨", "text", "read", "Say how you play and pick your pings",
         ("roles", "self-roles", "reaction-roles", "get-roles")),
        ("giveaways", "🎁", "text", "read", "Free stuff", ("giveaway",)),
    ]),
    ("community", "💛 COMMUNITY", [
        ("general", "💬", "text", "open", "Talk about anything", ("general-chat", "chat", "main-chat")),
        ("clips", "🎬", "text", "open", "Your best clips and screenshots", ("media", "screenshots")),
        ("find-a-team", "🤝", "text", "open", "Looking for people to play with?", ("lfg", "teams", "looking-for-team")),
        ("bot-commands", "🤖", "text", "open", "Use /ip, /status and /rank here", ("bots", "bot-spam", "commands")),
        ("suggestions", "💡", "text", "vote", "Post with /suggest, vote with the reactions", ("suggestion", "ideas")),
    ]),
    ("help", "🎫 HELP", [
        ("open-a-ticket", "🎫", "text", "read", "Reports, ban appeals, purchases and anything private",
         ("tickets", "ticket", "support", "create-ticket")),
    ]),
    ("voice", "🔊 VOICE", [
        ("lobby", "🔊", "voice", "open", None, ("general", "voice", "general-vc")),
        ("squad-1", "🔊", "voice", "open", None, ("team-1", "vc-1", "duo")),
        ("squad-2", "🔊", "voice", "open", None, ("team-2", "vc-2")),
    ]),
    ("staff", "🔒 STAFF", [
        ("staff-chat", "🔒", "text", "staff", "Staff only", ("staff", "mod-chat", "admin-chat")),
        ("mod-log", "🔨", "text", "staff", "Warnings, timeouts, bans and AutoMod", ("mod-logs", "modlogs")),
        ("server-log", "📋", "text", "staff", "Joins, leaves, edited and deleted messages",
         ("logs", "log", "message-logs")),
        ("ticket-logs", "🗂️", "text", "staff", "Saved copies of closed tickets", ("transcripts",)),
        ("security", "🚨", "text", "staff", "Alerts when someone does something dangerous", ("security-log",)),
    ]),
]
TICKET_CATEGORY = "🎟️ TICKETS"
# (shown to players, short name used for the channel, question they're asked)
TICKET_TYPES = [
    ("Report a player", "report", "Who, what happened, and any proof?"),
    ("Appeal a ban", "appeal", "Your Minecraft name, and why should we lift it?"),
    ("Purchase help", "purchase", "What did you buy, and what went wrong?"),
    ("Something else", "help", "What do you need?"),
]

WELCOME = (
    "## Welcome to {name}! 🌭\n"
    "Survival with sauce.\n\n"
    "**Server address:** `{address}`\n\n"
    "**1.** Read the rules in {rules}\n"
    "**2.** Pick your roles in {roles}\n"
    "**3.** Say hi in {general}\n\n"
    "Need help, or want to appeal a ban? Open a ticket in {tickets}."
)

# Discord rules only. Put game rules here too if you want them in the same place.
RULES = [
    "Banter is fine, harassment isn't. If someone says stop, stop.",
    "No hate speech, slurs, threats or sexual content.",
    "Never share anyone's personal information.",
    "No spam, and no advertising other servers.",
    "No sharing hacks, cheats or exploits. Report them in a ticket.",
    "Listen to staff. If you think they got it wrong, open a ticket. Every staff action is logged.",
    "You must be old enough to use Discord in your country.",
]
