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
    if not chunk: return await i.response.send_message('Nic nie znaleziono.', ephemeral=True)
    await i.response.send_message(f'Results: {len(rows)}, page {page}', ephemeral=True)
    for r in chunk:
        await i.followup.send(f'```\n{preset(r, line)}\n```', ephemeral=True)

@tree.command(description='Szukaj po kodzie')
async def kod(i: discord.Interaction, kod: str, jedna_linia: bool = False):
    await reply(i, q('SELECT * FROM acc WHERE code=?', kod.strip().upper()), jedna_linia)

@tree.command(description='Szukaj po przedziale ELO')
@app_commands.choices(przedzial=[app_commands.Choice(name=e, value=e) for e in ELO])
async def elo(i: discord.Interaction, przedzial: app_commands.Choice[str], jedna_linia: bool = False, strona: app_commands.Range[int, 1] = 1):
    await reply(i, q('SELECT * FROM acc WHERE elo=? ORDER BY id DESC', przedzial.value), jedna_linia, strona)

@bot.event
async def on_ready():
    await tree.sync()
    print('Bot is running:', bot.user, flush=True)

bot.run(CFG['discord_token'])
