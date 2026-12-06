"""UI компоненты для достижений."""
import datetime
import logging

import discord

from config import (
    FOOTER_TEXT,
    MAIN_FAMILY_ROLE_ID,
    HR_ROLE_ID,
    FARM_ROLE_ID,
    ACHIEVEMENTS_MAIN_CHANNEL,
    ACHIEVEMENTS_FARM_CHANNEL,
    ACHIEVEMENTS_HR_CHANNEL,
    ACHIEVEMENTS_LOG_THREAD_ID,
    CHECKER_USER_ID,
    CHECKER_ROLE_ID,
    ACHIEVEMENT_GIF_URL,
)
from utils import truncate_text, get_channel_safe

logger = logging.getLogger("PawBot")


class FarmAchievementView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Выполнить достижение (FARM)", style=discord.ButtonStyle.success, emoji="🏆", custom_id="btn_claim_farm_achieve")
    async def claim_farm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(FarmAchievementClaimModal(self.bot))


class FarmAchievementClaimModal(discord.ui.Modal, title="Заявка на достижение"):
    ach_name = discord.ui.TextInput(label="Название достижения", placeholder="ЯЯЯЯЯЗЬ / КАМЕНЩИК", required=True)
    proof = discord.ui.TextInput(label="Доказательства", style=discord.TextStyle.paragraph, required=True)

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        log_thread = await get_channel_safe(interaction.guild, ACHIEVEMENTS_LOG_THREAD_ID, self.bot)
        if not log_thread:
            return await interaction.followup.send("❌ Ветка достижений не найдена.", ephemeral=True)
        embed = discord.Embed(
            title="🏆 Заявка на выполнение достижения FARM",
            color=discord.Color.gold(),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        embed.add_field(name="Участник", value=interaction.user.mention, inline=True)
        embed.add_field(name="Достижение", value=truncate_text(self.ach_name.value, 200), inline=True)
        embed.add_field(name="Доказательства", value=truncate_text(self.proof.value, 1000), inline=False)
        embed.set_footer(text=FOOTER_TEXT)
        try:
            await log_thread.send(content=f"<@{CHECKER_USER_ID}> <@&{CHECKER_ROLE_ID}> Новая заявка!", embed=embed)
            await interaction.followup.send(f"✅ Заявка отправлена! {log_thread.mention}", ephemeral=True)
        except discord.HTTPException:
            await interaction.followup.send("❌ Ошибка при отправке.", ephemeral=True)


async def publish_achievements(guild: discord.Guild, bot: discord.Client) -> None:
    main_embed = discord.Embed(
        title="🏆 Достижения с выплатами",
        description="Выполняйте задания и отправляйте доказательства!",
        color=discord.Color.purple(),
    )
    main_embed.add_field(
        name="Основной состав",
        value=f"<@&{MAIN_FAMILY_ROLE_ID}>\n• Почтальон\n• Тюнинг\n• 2 Warn\n• Старший состав гос.",
        inline=False,
    )
    main_embed.set_image(url=ACHIEVEMENT_GIF_URL)
    main_embed.set_footer(text=FOOTER_TEXT)
    hr_embed = discord.Embed(title="👥 Достижения для HR", color=discord.Color.blue())
    hr_embed.add_field(
        name="Задачи",
        value=f"<@&{HR_ROLE_ID}>\n• **Рекрутёр** (5/10/15/20)\n• **Рекламный агент**",
        inline=False,
    )
    hr_embed.set_footer(text=FOOTER_TEXT)
    farm_embed = discord.Embed(title="🌾 Достижения для Farm", color=discord.Color.gold())
    farm_embed.add_field(
        name="Задачи",
        value=f"<@&{FARM_ROLE_ID}>\n• **ЯЯЯЯЯЗЬ**\n• **КАМЕНЩИК**\n• **Дальнобойщик**",
        inline=False,
    )
    farm_embed.set_footer(text=FOOTER_TEXT)
    for channel_id, embed, view in [
        (ACHIEVEMENTS_MAIN_CHANNEL, main_embed, None),
        (ACHIEVEMENTS_FARM_CHANNEL, farm_embed, FarmAchievementView(bot)),
        (ACHIEVEMENTS_HR_CHANNEL, hr_embed, None),
    ]:
        channel = await get_channel_safe(guild, channel_id, bot)
        if channel:
            try:
                await channel.send(embed=embed, view=view)
            except discord.HTTPException:
                pass