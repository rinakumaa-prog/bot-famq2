"""Cog для розыгрышей."""
import datetime
import logging
import random

import discord
from discord import app_commands
from discord.ext import commands

from config import FOOTER_TEXT
from database import db_exec

logger = logging.getLogger("PawBot")


class GiveawayCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="giveaway", description="Система розыгрышей")
    async def cmd_giveaway(self, interaction: discord.Interaction, action: str, prize: str = None, minutes: int = None):
        if action.lower() == "start":
            if not prize or not minutes:
                return await interaction.response.send_message("❌ Используйте: `/giveaway start <приз> <минуты>`", ephemeral=True)
            end_time = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=minutes)
            embed = discord.Embed(
                title="🎉 РОЗЫГРЫШ! 🎉",
                description=f"Приз: **{prize}**\n\nНажмите 🎉\nЗавершится: <t:{int(end_time.timestamp())}:R>",
                color=discord.Color.random(),
            )
            embed.set_footer(text=FOOTER_TEXT)
            msg = await interaction.channel.send(embed=embed)
            await msg.add_reaction("🎉")
            await db_exec(
                "INSERT INTO giveaways (prize, end_time, created_by, message_id) VALUES (?, ?, ?, ?)",
                (prize, end_time.isoformat(), interaction.user.id, msg.id),
                commit=True,
            )
            await interaction.response.send_message("✅ Розыгрыш запущен!", ephemeral=True)
        else:
            await interaction.response.send_message("❌ Неизвестное действие. Используйте `start`.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(GiveawayCog(bot))