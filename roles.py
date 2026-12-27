"""The pick-your-roles panel, Member, OG Mustard and /role."""
import discord
from discord import app_commands

import layout
from common import (STAFFISH, SafeView, admin_only, deny, find_role, in_server, log, owner_only,
                    powers, write_log)

GROUPS = {
    "playstyle": ("How do you play? (pick any)", layout.PLAYSTYLES, len(layout.PLAYSTYLES)),
    "platform": ("What do you play on?", layout.PLATFORMS, len(layout.PLATFORMS)),
    "region": ("Where are you?", layout.REGIONS, 1),
}


def panel_embed(colour):
    return discord.Embed(
        title="🎨 Pick your roles", colour=colour,
        description="Use the menus to show how you play. "
                    "Picking again replaces your last choice, "
                    "and picking nothing clears it.\n\n"
                    "The buttons turn pings on and off.")


class GroupSelect(discord.ui.Select):
    def __init__(self, key):
        text, names, most = GROUPS[key]
        super().__init__(custom_id=f"roles:{key}", placeholder=text, min_values=0, max_values=most,
                         options=[discord.SelectOption(label=n) for n in names])
        self.names = names

    async def callback(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        member = interaction.user
        group = {n: find_role(interaction.guild, n) for n in self.names}
        if None in group.values():
            return await deny(interaction, "Some roles are missing. Ask the owner to run `/setup`.")
        if any(powers(r, STAFFISH) for r in group.values()):
            return await deny(interaction, "One of these roles has staff powers, so I've blocked "
                                           "this menu. Tell the owner.")
        add = [r for n, r in group.items() if n in self.values and r not in member.roles]
        drop = [r for n, r in group.items() if n not in self.values and r in member.roles]
        if add:
            await member.add_roles(*add, reason="Picked roles")
        if drop:
            await member.remove_roles(*drop, reason="Picked roles")
        chosen = ", ".join(n for n in self.names if n in self.values)
        await interaction.followup.send(f"Set to: **{chosen}**" if chosen else "Cleared.",
                                        ephemeral=True)


class PingButton(discord.ui.Button):
    def __init__(self, role_name):
        super().__init__(label=role_name, style=discord.ButtonStyle.secondary,
                         custom_id=f"ping:{role_name}")
        self.role_name = role_name

    async def callback(self, interaction):
        role = find_role(interaction.guild, self.role_name)
        if role is None:
            return await deny(interaction, "That role is missing. Ask the owner to run `/setup`.")
        if powers(role, STAFFISH):
            return await deny(interaction, "That role has staff powers, so I won't hand it out.")
        if role in interaction.user.roles:
            await interaction.user.remove_roles(role, reason="Turned pings off")
            text = f"**{role.name}** turned off."
        else:
            await interaction.user.add_roles(role, reason="Turned pings on")
            text = f"**{role.name}** turned on."
        await interaction.response.send_message(text, ephemeral=True)


class RolePanel(SafeView):
    def __init__(self):
        super().__init__(timeout=None)
        for key in GROUPS:
            self.add_item(GroupSelect(key))
        for name in layout.PING_ROLES:
            self.add_item(PingButton(name))


def add(bot):
    async def give(member, *keys):
        """Give the roles they're missing. False if Discord wouldn't let me."""
        wanted = [find_role(member.guild, k) for k in keys]
        wanted = [x for x in wanted if x and x not in member.roles and not powers(x, STAFFISH)]
        try:
            if wanted:
                await member.add_roles(*wanted, reason="Automatic role")
            return True
        except discord.HTTPException as e:
            log.warning("Couldn't give roles to %s: %s", member, e)
            return False

    async def settle(member):
        """Member for everyone, and OG Mustard for anyone who was here before."""
        if member.bot or member.pending:  # Pending = still on Discord's rules screen.
            return
        gid, uid = member.guild.id, member.id
        og = bot.db.one("SELECT 1 FROM early WHERE guild=? AND user=?", gid, uid)
        new = bot.db.one("SELECT 1 FROM newcomers WHERE guild=? AND user=?", gid, uid)
        # Discord itself remembers that someone has left and come back.
        if og or (member.flags.did_rejoin and not new):
            bot.db.run("INSERT OR IGNORE INTO early VALUES(?,?)", gid, uid)
            return await give(member, "Member", "OG Mustard")
        if gid in bot.cfg["ogs_done"]:
            # Joined after the OG cut-off, so leaving and rejoining won't earn it.
            bot.db.run("INSERT OR IGNORE INTO newcomers VALUES(?,?)", gid, uid)
        await give(member, "Member")

    async def passed_rules(before, after):
        if before.pending and not after.pending:
            await settle(after)

    async def catch_up(guild):
        """Anyone who joined while the bot was off."""
        role = find_role(guild, "Member")
        if role is None:
            return
        for member in list(guild.members):
            if role not in member.roles:
                await settle(member)

    bot.catch_up = catch_up
    bot.add_listener(settle, "on_member_join")
    bot.add_listener(passed_rules, "on_member_update")

    @bot.tree.command(description="Give OG Mustard to everyone here now, and set the cut-off (owner)")
    @in_server
    @owner_only
    @app_commands.default_permissions(moderate_members=True)
    async def ogs(interaction: discord.Interaction):
        guild = interaction.guild
        role = find_role(guild, "OG Mustard")
        if role is None:
            return await deny(interaction, "Run `/setup` first.")
        if powers(role, STAFFISH):
            return await deny(interaction, "That role has staff powers, so I won't hand it out.")
        if guild.id in bot.cfg["ogs_done"]:
            return await deny(interaction, "You've already done this. People who were here before "
                                           "get it when they come back. Use `/role` for anyone else.")
        people = [m for m in guild.members if not m.bot]
        for m in people:  # Remember them all first, in case the bot stops halfway.
            bot.db.run("INSERT OR IGNORE INTO early VALUES(?,?)", guild.id, m.id)
        bot.cfg["ogs_done"].append(guild.id)
        bot.cfg.save()
        await interaction.response.send_message(
            f"Giving **{role.name}** to {len(people)} people. Big servers take a while. Anyone who "
            "left before today gets it when they rejoin.", ephemeral=True)
        failed = [m for m in people if not await give(m, "Member", "OG Mustard")]
        await write_log(guild, "mod-log", "OG Mustard",
                        f"Given to {len(people) - len(failed)} people."
                        + (f" {len(failed)} failed." if failed else ""))

    @bot.tree.command(description="Give or take a role (admins)")
    @in_server
    @admin_only
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.choices(
        action=[app_commands.Choice(name=n, value=n) for n in ("give", "take")],
        role=[app_commands.Choice(name=n, value=n) for n in layout.GIVEABLE])
    async def role(interaction: discord.Interaction, action: str, member: discord.Member, role: str):
        if role not in layout.GIVEABLE:
            return await deny(interaction, "I can't hand out that role.")
        target = find_role(interaction.guild, role)
        if target is None:
            return await deny(interaction, "That role is missing. Run `/setup` first.")
        if action == "give":
            await member.add_roles(target, reason=f"/role by {interaction.user}")
            text = f"Gave {member.mention} **{role}**."
        else:
            await member.remove_roles(target, reason=f"/role by {interaction.user}")
            text = f"Took **{role}** from {member.mention}."
        await interaction.response.send_message(text, ephemeral=True)
        await write_log(interaction.guild, "mod-log", "Role changed",
                        f"{text}\nBy {interaction.user.mention}")
