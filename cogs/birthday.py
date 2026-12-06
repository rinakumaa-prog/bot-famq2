"""Cog для дней рождения."""
import datetime
import logging

import discord
from discord import app_commands
from discord.ext import commands

from config import (
    FOOTER_TEXT,
    BDAY_NOTIFY_CHANNEL_ID,
    BDAY_LOG_CHANNEL_ID,
    BDAY_ROLE_ID,
)
from database import db_exec
from utils import MSK_TZ, get_channel_safe

logger = logging.getLogger("PawBot")


async def perform_birthday_greetings(guild: discord.Guild, bot: discord.Client) -> int:
    now_msk = datetime.datetime.now(MSK_TZ)
    today_date = now_msk.strftime("%d.%m")
    bdays = await db_exec("SELECT user_id FROM birthdays WHERE birth_date = ?", (today_date,), fetchall=True)
    if not bdays:
        return 0
    notify_ch = await get_channel_safe(guild, BDAY_NOTIFY_CHANNEL_ID, bot)
    count = 0
    for (uid,) in bdays:
        member = guild.get_member(uid)
        if member:
            if notify_ch:
                embed_bd = discord.Embed(
                    title="🎂 С ДНЕМ РОЖДЕНИЯ!",
                    description=f"{member.mention}, поздравляем тебя с твоим праздником! 🎉🎁",
                    color=discord.Color.magenta(),
                )
                embed_bd.set_footer(text=FOOTER_TEXT)
                try:
                    await notify_ch.send(content=f"{member.mention} <@&{BDAY_ROLE_ID}>", embed=embed_bd)
                except discord.HTTPException:
                    pass
            try:
                dm_embed = discord.Embed(
                    title="🎉 Поздравление от семьи Paw!",
                    description=f"Привет, {member.display_name}! Сегодня твой день рождения! 🎂🎁",
                    color=discord.Color.magenta(),
                )
                dm_embed.set_footer(text=FOOTER_TEXT)
                await member.send(embed=dm_embed)
            except discord.Forbidden:
                pass
            count += 1
    return count


class BirthdayCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="set_birthday", description="Установить дату своего дня рождения")
    async def set_birthday(self, interaction: discord.Interaction, date: str):
        date = date.strip()
        if len(date) != 5 or date[2] != ".":
            return await interaction.response.send_message("❌ Неверный формат! Используйте ДД.ММ", ephemeral=True)
        await db_exec(
            "INSERT OR REPLACE INTO birthdays (user_id, birth_date) VALUES (?, ?)",
            (interaction.user.id, date),
            commit=True,
        )
        log_ch = await get_channel_safe(interaction.guild, BDAY_LOG_CHANNEL_ID, self.bot)
        if log_ch:
            await log_ch.send(f"📅 {interaction.user.mention} установил дату рождения: `{date}`")
        await interaction.response.send_message(f"✅ Дата рождения `{date}` сохранена!", ephemeral=True)

    @app_commands.command(name="set_birthday_admin", description="Установить дату рождения другому (Админ)")
    @app_commands.default_permissions(administrator=True)
    async def set_birthday_admin(self, interaction: discord.Interaction, member: discord.Member, date: str):
        date = date.strip()
        if len(date) != 5 or date[2] != ".":
            return await interaction.response.send_message("❌ Неверный формат!", ephemeral=True)
        await db_exec(
            "INSERT OR REPLACE INTO birthdays (user_id, birth_date) VALUES (?, ?)",
            (member.id, date),
            commit=True,
        )
        log_ch = await get_channel_safe(interaction.guild, BDAY_LOG_CHANNEL_ID, self.bot)
        if log_ch:
            await log_ch.send(f"📅 Админ {interaction.user.mention} установил ДР для {member.mention}: `{date}`")
        await interaction.response.send_message(f"✅ Дата для {member.mention} установлена: `{date}`", ephemeral=True)

    @app_commands.command(name="force_birthday", description="Принудительно поздравить именинников")
    @app_commands.default_permissions(administrator=True)
    async def force_birthday(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        today_date = datetime.datetime.now(MSK_TZ).strftime("%d.%m")
        count = await perform_birthday_greetings(interaction.guild, self.bot)
        if count > 0:
            await interaction.followup.send(f"✅ Поздравлено: {count} (дата {today_date})", ephemeral=True)
        else:
            await interaction.followup.send(f"❌ Именинников на {today_date} не найдено.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(BirthdayCog(bot))