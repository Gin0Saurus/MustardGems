# Mustard SMP Discord bot

One bot that rebuilds the Mustard SMP Discord, runs it, and stops staff wrecking it.

## Before you start

It's made for the Discord you already have. It never deletes anything, and it doesn't touch permissions on channels and roles you already have. It also puts the names of the channels it uses in your bold lettering. The words stay the same, and other channels are left alone. Two more things change: @everyone loses dangerous powers like pinging everyone or making webhooks, and your OG role turns yellow if you already have one.

Try it on a spare Discord first if you can.

## Set it up

1. Install Python 3.10 or newer from python.org.
2. Go to https://discord.com/developers/applications. Pick the bot you already have, or press **New Application**.
3. Open **Bot**. Turn on **Server Members Intent** and **Message Content Intent**, and save.
4. Copy the token. If you can't see it, press **Reset Token**. That stops the old token working anywhere else you use it, such as the unban tool on GitHub, so update it there too.
5. Run `start.bat` on Windows, or `./start.sh` on Mac or Linux. The first time, it makes a file called `.env`. Paste the token there after `DISCORD_TOKEN=`, save, and run it again.
6. The bot's window shows an invite link. Open it and add the bot to your server, even if it's already in there, so it gets the right permissions.
7. In **Server Settings > Roles**, drag the bot's role above every staff role. It can't stop anyone who is above it.
8. Type `/setup`. It shows a plan. **Check the staff roles it picked**, then press **Build it**.
9. Type `/security` and fix what it lists.
10. Type `/ogs` to give everyone here the yellow OG Mustard role. You can only do this once, because it also sets the cut-off.
11. Type `/address` and enter your Minecraft address.

**Keep the token secret.** Anyone who has it controls your bot. Don't post it in a chat, a screenshot or GitHub. If it leaks, press **Reset Token**.

## Stopping another mass ban

- If one person bans or kicks more than 5 people in 10 minutes, the bot takes their staff roles and pings you. It does the same for deleting more than 2 channels or roles.
- Moderators get 5 bans in 24 hours. On the fifth, admins are pinged in #security with two buttons: **Let them carry on** or **Take their mod role**. Until someone decides, the moderator can't use `/ban`.
- If a moderator goes past 5 with Discord's own ban button, they lose the role.
- None of this limits someone with **Administrator**, because the bot treats them as an admin. Take it off your moderators.
- It counts bans made through Discord and through `/ban`. You're never limited.
- It can't undo the first few, or stop anyone whose role is above the bot's.
- `/undobans` reverses every ban one person made, going back about 45 days.
- Staff don't need Discord's own ban power any more. Take **Administrator**, **Ban Members**, **Kick Members** and **Manage Channels** off your old staff roles, and they can use `/ban` and `/kick` instead.
- It only protects you while it's running.

## Roles

| Role | How people get it | What it can do |
| --- | --- | --- |
| Owner | You, from `/setup` | A label. You already have full control |
| Admin | You, by hand | Everything below, plus unbans, announcements and giveaways |
| Moderator | `/role` | Warn, time out, kick, ban (limited), clear messages, tickets |
| Helper | `/role` | Warn, time out, tickets |
| Build Team, Content Creator, Supporter | `/role` | Colour only |
| OG Mustard | Everyone here when you run `/ogs`, and anyone who left before then and comes back | Yellow name |
| Member | Automatic for everyone who joins | Nothing extra |
| Sachet, Squeezy Bottle, Jar, Vat | Automatic at chat levels 5, 10, 20 and 35 | A badge |
| Playstyle, platform, region, pings | Picked by members | A badge or pings |

A member's name colour comes from their highest role with a colour. If the OG yellow doesn't show, drag OG Mustard above your older coloured roles, but keep it below staff.

## Commands

| Who | Commands |
| --- | --- |
| Everyone | `/ip` `/status` `/suggest` `/rank` `/leaderboard` `/help` |
| Staff | `/warn` `/warnings` `/unwarn` `/timeout` `/untimeout` `/poll` |
| Moderators | `/ban` `/kick` `/clear` |
| Admins | `/address` `/announce` `/giveaway` `/reroll` `/role` `/unban` |
| You | `/setup` `/security` `/undobans` `/ogs` |

- Three warnings in 30 days gives an automatic 1 hour timeout.
- Times look like `30m`, `12h` or `3d`.
- In `/announce`, type `\n` for a new line.

## Change things

Channels, roles, rules, limits and the welcome message are in `layout.py`. Edit it, restart the bot and run `/setup`. You can rename channels and roles in Discord whenever you like, because the bot remembers which is which.

## Good to know

- The bold lettering is set by `FANCY` in `layout.py`. Discord can't match it to normal letters, so typing `#general` won't find the channel. Tap it in the list instead.
- The channel at the top shows how many people are in the Discord, not counting bots. It updates about every 5 minutes, because Discord limits how often a channel can be renamed.
- To move the member count, just drag it. The bot keeps updating it.
- If you ran an older version of `/setup`, the sauce roles it made are still there. Delete them by hand in Server Settings.
- If another bot already does welcomes, levels or tickets, turn that part off in one of them.
- If your PC is off, commands, tickets and the mass-ban protection stop. AutoMod keeps working. For 24/7, run it on a host.
- Warnings, levels, giveaways and OGs are in `data.db`, and settings are in `config.json`. Copy both if you move the bot.
- Test it with `python tests/test_bot.py`.
