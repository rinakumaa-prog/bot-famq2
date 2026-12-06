"""Cog для маркетплейса."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from views.marketplace import MarketplaceAPI, MarketplacePanelView
from utils import check_paw_admin
from config import TREASURY_ACCESS_ROLE_ID

logger = logging.getLogger("PawBot")


class MarketplaceCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.api = MarketplaceAPI()

    @app_commands.command(name="market", description="Открыть панель мониторинга маркетплейса")
    async def cmd_market(self, interaction: discord.Interaction):
        if not (
            check_paw_admin(interaction.user)
            or (isinstance(interaction.user, discord.Member) and any(role.id == TREASURY_ACCESS_ROLE_ID for role in interaction.user.roles))
        ):
            return await interaction.response.send_message("❌ Доступно только руководству и отделу Fin.", ephemeral=True)
        embed = discord.Embed(
            title="📈 МОНИТОРИНГ МАРКЕТПЛЕЙСА",
            description="Выберите категорию или используйте поиск.",
            color=discord.Color.blue(),
        )
        from config import FOOTER_TEXT
        embed.set_footer(text=FOOTER_TEXT)
        await interaction.response.send_message(embed=embed, view=MarketplacePanelView(self.api))


async def setup(bot: commands.Bot):
    await bot.add_cog(MarketplaceCog(bot))