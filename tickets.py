"""Private tickets: a menu, a form, a channel, and a saved copy at the end."""
import io

import discord

import layout
from common import (NO_PINGS, SafeView, deny, fancy, find_role, find_text, is_staff, linked, plain,
                    ticket_owner_id)


class TicketMenu(discord.ui.Select):
    def __init__(self):
        super().__init__(custom_id="ticket:open", placeholder="What do you need help with?",
                         options=[discord.SelectOption(label=label, value=short)
                                  for label, short, _ in layout.TICKET_TYPES])

    async def callback(self, interaction):
        await interaction.response.send_modal(TicketForm(self.values[0]))


class TicketPanel(SafeView):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(TicketMenu())


class TicketForm(discord.ui.Modal):
    def __init__(self, kind="help"):
        self.label, self.kind, question = next(
            t for t in layout.TICKET_TYPES if t[1] == kind)
        super().__init__(title=self.label)
        self.details = discord.ui.TextInput(label=question[:45], max_length=1500,
                                            style=discord.TextStyle.paragraph)
        self.add_item(self.details)

    async def on_error(self, interaction, error):
        await interaction.client.on_command_error_reply(interaction, error)

    async def on_submit(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild, user = interaction.guild, interaction.user
        async with interaction.client.ticket_lock:  # Stops a double press making two.
            for channel in guild.text_channels:
                if ticket_owner_id(channel) == user.id:
                    return await interaction.followup.send(
                        f"You already have one open: {channel.mention}", ephemeral=True)
            roles = {n: find_role(guild, n) for n in layout.STAFF}
            category = guild.get_channel(linked(guild, "categories").get("tickets", 0))
            if category is None or None in roles.values():
                return await interaction.followup.send(
                    "Tickets aren't set up yet. Ask an admin to run `/setup`.", ephemeral=True)
            from setup_server import overwrites_for
            perms = overwrites_for(guild, "staff")
            perms[user] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                attach_files=True, embed_links=True)
            channel = await guild.create_text_channel(
                fancy(f"{self.kind}-{user.name}"[:90]), category=category, overwrites=perms,
                topic=f"ticket:{user.id}", reason=f"Ticket opened by {user}")
        embed = discord.Embed(title=self.label, description=self.details.value,
                              colour=interaction.client.cfg.colour)
        embed.set_footer(text=f"Opened by {user}")
        await channel.send(f"{user.mention} {roles['Moderator'].mention}", embed=embed,
                           view=TicketControls(),
                           allowed_mentions=discord.AllowedMentions(
                               users=[user], roles=[roles["Moderator"]]))
        await interaction.followup.send(f"Done: {channel.mention}", ephemeral=True)


class TicketControls(SafeView):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close ticket", style=discord.ButtonStyle.danger,
                       custom_id="ticket:close")
    async def close(self, interaction, _button):
        owner = ticket_owner_id(interaction.channel)
        if owner is None:
            return await deny(interaction, "This isn't a ticket.")
        if interaction.user.id != owner and not is_staff(interaction.user):
            return await deny(interaction, "Only staff or the person who opened it can close this.")
        await interaction.response.send_message(
            "Close this ticket? A copy is saved for staff, then the channel is deleted.",
            view=ConfirmClose(), ephemeral=True)


class ConfirmClose(SafeView):
    def __init__(self):
        super().__init__(timeout=60)

    @discord.ui.button(label="Yes, close it", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, _button):
        await interaction.response.edit_message(content="Closing...", view=None)
        channel = interaction.channel
        logs = find_text(interaction.guild, "ticket-logs")
        if logs is None:
            return await interaction.followup.send(
                "I can't find #ticket-logs, so I've left this open. Run `/setup` first.",
                ephemeral=True)
        text, count = await transcript(channel)
        # The copy has to be saved before the channel goes.
        await logs.send(
            f"**#{channel.name}** closed by {interaction.user.mention} "
            f"(opened by <@{ticket_owner_id(channel)}>, {count} messages)",
            file=discord.File(io.BytesIO(text.encode("utf-8")), f"{plain(channel.name)}.txt"),
            allowed_mentions=NO_PINGS)
        await channel.delete(reason=f"Ticket closed by {interaction.user}")


async def transcript(channel):
    lines = []
    async for m in channel.history(limit=None, oldest_first=True):
        body = m.clean_content
        for e in m.embeds:
            body += f"\n  [{e.title or ''}] {e.description or ''}"
        for a in m.attachments:
            body += f"\n  [file] {a.filename} {a.url}"
        lines.append(f"[{m.created_at:%Y-%m-%d %H:%M} UTC] {m.author}: {body.strip()}")
    return "\n".join(lines) or "(empty)", len(lines)
