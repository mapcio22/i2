import discord
from discord import app_commands
from db import *

if not CFG['discord_token']:
    raise SystemExit('DISCORD_TOKEN is missing from the environment.')

bot = discord.Client(intents=discord.Intents.default())
tree = app_commands.CommandTree(bot)

async def reply(i, rows, line, page=1):
    if i.user.id not in [int(x) for x in CFG['discord_admin_ids']]:
        return await i.response.send_message('Access denied.', ephemeral=True)
    chunk = rows[(page - 1) * 8:page * 8]
    if not chunk: return await i.response.send_message('Nothing found.', ephemeral=True)
    await i.response.send_message(f'Results: {len(rows)}, page {page}', ephemeral=True)
    for r in chunk:
        await i.followup.send(f'```\n{preset(r, line)}\n```', ephemeral=True)

@tree.command(description='Search by code')
async def code(i: discord.Interaction, value: str, one_line: bool = False):
    await reply(i, q('SELECT * FROM acc WHERE code=?', value.strip().upper()), one_line)

@tree.command(description='Search by ELO range')
@app_commands.choices(elo_range=[app_commands.Choice(name=e, value=e) for e in ELO])
async def elo(i: discord.Interaction, elo_range: app_commands.Choice[str], one_line: bool = False, page: app_commands.Range[int, 1] = 1):
    await reply(i, q('SELECT * FROM acc WHERE elo=? ORDER BY id DESC', elo_range.value), one_line, page)

@bot.event
async def on_ready():
    await tree.sync()
    print('Bot is running:', bot.user, flush=True)

bot.run(CFG['discord_token'])
