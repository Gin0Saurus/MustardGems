"""/setup: works out what's missing, shows you, and only then builds it."""
import asyncio

import discord
from discord import app_commands

import layout
import tickets
from common import (BOT_PERMISSIONS, STAFFISH, SafeView, deny, find_role, find_text,
                    fancy, in_server, linked, log, owner_only, plain, powers)
from roles import RolePanel, panel_embed

WHY = "Mustard SMP setup"
OG_YELLOW = next(r["colour"] for r in layout.ROLES if r["name"] == "OG Mustard")

def overwrites_for(guild, access):
    """Who can do what in a channel. The bot always lets itself in."""
    allow = discord.PermissionOverwrite
    result = {
        guild.me: allow(view_channel=True, send_messages=True, embed_links=True,
                        attach_files=True, read_message_history=True, add_reactions=True),
    }
    if access == "locked":  # Everyone can see it, nobody can join it.
        result[guild.me].update(connect=True)  # Discord needs this before I can rename it.
        result[guild.default_role] = allow(view_channel=True, connect=False)
    elif access in ("read", "vote"):
        result[guild.default_role] = allow(
            send_messages=False, create_public_threads=False,
            create_private_threads=False, send_messages_in_threads=False,
            add_reactions=access == "vote", use_application_commands=False)
        result[find_role(guild, "Admin")] = allow(send_messages=True, add_reactions=True,
                                                  use_application_commands=True)
    elif access == "staff":
        result[guild.default_role] = allow(view_channel=False)
        for name in layout.STAFF:
            result[find_role(guild, name)] = allow(view_channel=True, send_messages=True,
                                                   read_message_history=True)
    return result

# ---------- the plan ----------

def role_to_reuse(guild, spec, taken):
    names = {plain(spec["name"]), *spec["also"]}
    staff = spec["name"] in layout.STAFF or spec["name"] == "Owner"
    for role in sorted(guild.roles, reverse=True):
        if role.is_default() or role.managed or role.id in taken or plain(role.name) not in names:
            continue
        # Members can end up with these, so never reuse one that has staff powers.
        if not staff and powers(role, STAFFISH):
            continue
        # The bot has to be able to hand the role out.
        if not staff and role >= guild.me.top_role:
            continue
        return role
    return None

def channel_to_reuse(guild, key, kind, access, also, taken):
    if access == "locked":  # The bot renames this one, so it only uses its own.
        return None
    names = [key, *also]
    pool = guild.text_channels if kind == "text" else guild.voice_channels
    found = []
    for channel in pool:
        name = plain(channel.name)
        if channel.id in taken or name not in names:
            continue
        # A staff channel that members can see is not a staff channel. Make a new one.
        if access == "staff" and channel.permissions_for(guild.default_role).view_channel:
            continue
        found.append((names.index(name), channel.position, channel.id, channel))
    return min(found)[3] if found else None

def make_plan(guild):
    """What to reuse and what to add. Changes nothing."""
    plan = {"reuse_roles": {}, "new_roles": [], "reuse_channels": {}, "new_channels": []}
    have = linked(guild, "roles")
    taken = {i for i in have.values() if guild.get_role(i)}
    # Exact names first, so "Mustard" can't be taken by something that only looks similar.
    for spec in layout.ROLES:
        if find_role(guild, spec["name"]):
            continue
        role = role_to_reuse(guild, spec, taken)
        if role:
            plan["reuse_roles"][spec["name"]] = role
            taken.add(role.id)
        else:
            plan["new_roles"].append(spec["name"])
    taken = {i for i in linked(guild, "channels").values() if guild.get_channel(i)}
    for _, _, wanted in layout.CATEGORIES:
        for key, _, kind, access, _, also in wanted:
            if find_text(guild, key):
                continue
            channel = channel_to_reuse(guild, key, kind, access, also, taken)
            if channel:
                plan["reuse_channels"][key] = channel
                taken.add(channel.id)
            else:
                plan["new_channels"].append(key)
    return plan

def plan_embed(guild, plan, colour):
    embed = discord.Embed(
        title="Here's the plan", colour=colour,
        description="Nothing has changed yet. I won't delete anything, and I won't "
                    "touch the permissions on channels and roles you already have.")

    def add(title, items):
        if items:
            text = ""
            for i, item in enumerate(items):
                if len(text) + len(item) > 950:
                    text += f"\n...and {len(items) - i} more"
                    break
                text += ("\n" if text else "") + item
            embed.add_field(name=f"{title} ({len(items)})", value=text, inline=False)

    staff = [f"**{k}** = {r.mention}" for k, r in plan["reuse_roles"].items()
             if k in layout.STAFF]
    add("⚠️ These get the bot's staff commands. Check them!", staff)
    add("Roles I'll reuse", [f"**{k}** = {r.mention}" for k, r in plan["reuse_roles"].items()
                             if k not in layout.STAFF])
    add("Channels I'll reuse", [f"**{k}** = {c.mention}" for k, c in plan["reuse_channels"].items()])
    restyle = [c for c in (*plan["reuse_channels"].values(), *ours(guild)) if fancy(c.name) != c.name]
    add("Names I'll put in your lettering", [f"{c.name} → {fancy(c.name)}" for c in restyle])
    add("New roles", [", ".join(plan["new_roles"])] if plan["new_roles"] else [])
    add("New channels", [", ".join(plan["new_channels"])] if plan["new_channels"] else [])
    embed.set_footer(text="Picked the wrong one? Press Cancel, rename that role or channel, "
                          "and run /setup again.")
    return embed

# ---------- doing it ----------

async def build(bot, guild):
    """Carry out the plan. Safe to run as often as you like."""
    cfg, notes = bot.cfg, []
    plan = make_plan(guild)
    roles, channels = linked(guild, "roles"), linked(guild, "channels")
    categories = linked(guild, "categories")
    fresh = not plan["reuse_roles"] and not any(guild.get_role(i) for i in roles.values())

    roles.update({k: r.id for k, r in plan["reuse_roles"].items()})
    channels.update({k: c.id for k, c in plan["reuse_channels"].items()})
    cfg.save()

    for spec in layout.ROLES:  # Made top first, because Discord adds each new one underneath.
        if spec["name"] in plan["new_roles"]:
            role = await guild.create_role(
                name=spec["name"], colour=discord.Colour(spec["colour"]), hoist=spec["hoist"],
                permissions=spec["permissions"], reason=WHY)
            roles[spec["name"]] = role.id
            cfg.save()  # Saved as it goes, so stopping halfway can't make doubles.
    if plan["new_roles"]:
        notes.append(f"added {len(plan['new_roles'])} roles")
    if fresh:
        notes += await sort_roles(guild)

    owner, owner_role = guild.owner, find_role(guild, "Owner")
    if owner and owner_role not in owner.roles:
        try:
            await owner.add_roles(owner_role, reason=WHY)
            notes.append("gave you the Owner role")
        except discord.Forbidden:
            notes.append("could NOT give you the Owner role: drag my role to the top")

    og, yellow = find_role(guild, "OG Mustard"), discord.Colour(OG_YELLOW)
    if og.colour != yellow:
        try:
            await og.edit(colour=yellow, reason=WHY)
            notes.append("made OG Mustard yellow")
        except discord.Forbidden:
            notes.append("could NOT make OG Mustard yellow: drag my role to the top")

    everyone = guild.default_role
    risky = powers(everyone)
    if risky:
        perms = discord.Permissions(everyone.permissions.value)
        perms.update(**{p: False for p in risky})
        await everyone.edit(permissions=perms, reason="Nobody should have these by default")
        notes.append("took dangerous powers off @everyone: " + ", ".join(risky).replace("_", " "))

    for cat_key, cat_name, wanted in layout.CATEGORIES:
        needed = [w for w in wanted if w[0] in plan["new_channels"]]
        if not needed:
            continue
        category = guild.get_channel(categories.get(cat_key, 0))
        if category is None and cat_name:
            category = await guild.create_category(
                fancy(cat_name), reason=WHY,
                overwrites=overwrites_for(guild, "staff" if cat_key == "staff" else "open"))
            categories[cat_key] = category.id
            cfg.save()
        for key, emoji, kind, access, topic, _ in needed:
            if kind == "text":
                channel = await guild.create_text_channel(
                    fancy(f"{emoji}・{key}"), category=category, topic=topic, reason=WHY,
                    overwrites=overwrites_for(guild, access))
            else:
                channel = await guild.create_voice_channel(
                    fancy(f"{emoji} {key.replace('-', ' ').title()}"), category=category, reason=WHY,
                    **({"overwrites": overwrites_for(guild, access)} if access == "locked" else {}))
            channels[key] = channel.id
            cfg.save()
    if plan["new_channels"]:
        notes.append(f"added {len(plan['new_channels'])} channels")

    if guild.get_channel(categories.get("tickets", 0)) is None:
        category = await guild.create_category(
            fancy(layout.TICKET_CATEGORY), overwrites=overwrites_for(guild, "staff"), reason=WHY)
        categories["tickets"] = category.id
        cfg.save()
        notes.append("added the private tickets area")

    notes += await restyle_channels(guild)
    notes += await build_automod(guild)
    notes += await refresh_panels(guild, cfg)
    return notes

def ours(guild):
    """The channels and categories the bot looks after."""
    ids = [*linked(guild, "categories").values(), *linked(guild, "channels").values()]
    return [c for c in map(guild.get_channel, ids) if c]

async def restyle_channels(guild):
    """Same names, new lettering. Channels the bot doesn't use are left alone."""
    done, failed = 0, 0
    for channel in ours(guild):
        name = fancy(channel.name)
        if name == channel.name:
            continue
        try:
            await asyncio.wait_for(channel.edit(name=name, reason=WHY), 20)
            done += 1
        except (discord.HTTPException, asyncio.TimeoutError) as e:
            log.warning("Couldn't restyle %s: %s", channel, e)
            failed += 1
    notes = [f"put {done} channel names in your lettering"] if done else []
    if failed:
        notes.append(f"could NOT restyle {failed} channels: run `/setup` again in 10 minutes")
    return notes

async def sort_roles(guild):
    ordered = [find_role(guild, r["name"]) for r in layout.ROLES]
    top = guild.me.top_role.position
    if all(a > b for a, b in zip(ordered, ordered[1:])):
        return []
    if top <= len(ordered):
        return ["could NOT sort the roles: drag my role to the top"]
    await guild.edit_role_positions(
        positions={role: top - 1 - i for i, role in enumerate(ordered)}, reason=WHY)
    return ["sorted the roles"]

async def build_automod(guild):
    """Discord's own AutoMod. It keeps working even when this bot is offline."""
    T = discord.AutoModRuleTriggerType
    existing = await guild.fetch_automod_rules()
    names = {r.name for r in existing}
    types = {r.trigger.type for r in existing}
    wanted = [
        ("Block slurs and sexual content", discord.AutoModTrigger(
            type=T.keyword_preset,
            presets=discord.AutoModPresets(slurs=True, sexual_content=True))),
        ("Block spam", discord.AutoModTrigger(type=T.spam)),
        ("Block mass pings", discord.AutoModTrigger(type=T.mention_spam, mention_limit=5)),
        ("Block invite links", discord.AutoModTrigger(
            type=T.keyword,
            keyword_filter=["*discord.gg/*", "*discord.com/invite/*", "*discordapp.com/invite/*"])),
    ]
    notes = []
    for name, trigger in wanted:
        # Discord only allows one rule of each type, apart from keyword rules.
        if name in names or (trigger.type is not T.keyword and trigger.type in types):
            continue
        try:
            await guild.create_automod_rule(
                name=name, event_type=discord.AutoModRuleEventType.message_send,
                trigger=trigger, enabled=True,
                actions=[
                    discord.AutoModRuleAction(),
                    discord.AutoModRuleAction(channel_id=find_text(guild, "mod-log").id),
                ],
                exempt_roles=[find_role(guild, n) for n in layout.STAFF], reason=WHY)
            notes.append(f"AutoMod: {name.lower()}")
        except discord.HTTPException as e:
            log.warning("Couldn't add AutoMod rule %s: %s", name, e)
            notes.append(f"could NOT add AutoMod rule '{name}', add it in Server Settings")
    return notes

# ---------- the fixed messages ----------

def panels(guild, cfg):
    colour = cfg.colour

    def link(key):
        channel = find_text(guild, key)
        return channel.mention if channel else f"#{key}"

    welcome = layout.WELCOME.format(
        name=cfg["server_name"], address=cfg["server_address"], rules=link("rules"),
        roles=link("pick-your-roles"), general=link("general"), tickets=link("open-a-ticket"))
    rules = "\n\n".join(f"**{i}.** {r}" for i, r in enumerate(layout.RULES, 1))
    return {
        "welcome": (discord.Embed(description=welcome, colour=colour), None),
        "rules": (discord.Embed(title="📜 Rules", description=rules, colour=colour), None),
        "pick-your-roles": (panel_embed(colour), RolePanel()),
        "open-a-ticket": (discord.Embed(
            title="🎫 Need a hand?", colour=colour,
            description="Pick what it's about below. Only you and staff can see your ticket."),
            tickets.TicketPanel()),
    }

async def refresh_panels(guild, cfg):
    """Post each fixed message once, then edit that same message from then on."""
    notes = []
    for key, (embed, view) in panels(guild, cfg).items():
        channel = find_text(guild, key)
        if channel is None:
            continue
        slot = f"{guild.id}:{key}"
        # [channel id, message id], so moving to a different channel posts a new one.
        saved = cfg["panels"].get(slot)
        old_channel, message_id = saved if isinstance(saved, list) else (0, 0)
        try:
            if message_id and old_channel == channel.id:
                try:
                    await channel.get_partial_message(message_id).edit(embed=embed, view=view)
                    continue
                except discord.NotFound:
                    pass  # Someone deleted it, so post a new one.
            message = await channel.send(embed=embed, **({"view": view} if view else {}))
        except discord.Forbidden:
            notes.append(f"could NOT post in #{channel.name}: let me see it and send messages there")
            continue
        cfg["panels"][slot] = [channel.id, message.id]
        cfg.save()
    return notes

class ConfirmSetup(SafeView):
    def __init__(self, bot):
        super().__init__(timeout=300)
        self.bot = bot

    @discord.ui.button(label="Build it", style=discord.ButtonStyle.success)
    async def go(self, interaction, _button):
        await interaction.response.edit_message(
            content="Building. This takes a minute or two...", embed=None, view=None)
        async with self.bot.setup_lock:
            notes = await build(self.bot, interaction.guild)
        text = "**All set.**\n- " + "\n- ".join(notes) if notes else (
            "Everything was already there. I've refreshed the messages.")
        await interaction.edit_original_response(
            content=(text + "\n\nGiving everyone the Member role now. "
                            "Next: run `/security`, then `/ogs`.")[:1990])
        await self.bot.show_members()
        await self.bot.catch_up(interaction.guild)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def stop_it(self, interaction, _button):
        await interaction.response.edit_message(content="Cancelled, nothing changed.",
                                                embed=None, view=None)

def add(bot):
    @bot.tree.command(description="Build or repair the Discord. Shows a plan first (owner)")
    @in_server
    @owner_only
    @app_commands.default_permissions(moderate_members=True)
    async def setup(interaction: discord.Interaction):
        me = interaction.guild.me
        missing = [n for n, on in BOT_PERMISSIONS if on and not getattr(me.guild_permissions, n)]
        if missing:
            return await deny(
                interaction, "I'm missing these permissions: " + ", ".join(missing).replace("_", " ")
                + ". Invite me again with the link in the bot's window.")
        plan = make_plan(interaction.guild)
        await interaction.response.send_message(
            embed=plan_embed(interaction.guild, plan, bot.cfg.colour),
            view=ConfirmSetup(bot), ephemeral=True)
