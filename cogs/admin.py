"""Cog для админ-команд."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from config import PAW_RANKS_MAP, RANK_ORDER
from utils import check_paw_admin

logger = logging.getLogger("PawBot")


class AdminCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="promote", description="Повысить участника в ранге")
    @app_commands.default_permissions(administrator=True)
    async def promote(self, interaction: discord.Interaction, member: discord.Member):
        if not check_paw_admin(interaction.user):
            return await interaction.response.send_message("❌ Нет прав.", ephemeral=True)
        current_role_id = None
        for role in member.roles:
            if role.id in RANK_ORDER:
                current_role_id = role.id
                break
        if current_role_id is None:
            return await interaction.response.send_message("❌ Пользователь не в иерархии.", ephemeral=True)
        current_index = RANK_ORDER.index(current_role_id)
        if current_index >= len(RANK_ORDER) - 1:
            return await interaction.response.send_message("❌ Уже максимальный ранг!", ephemeral=True)
        new_role_id = RANK_ORDER[current_index + 1]
        new_role = interaction.guild.get_role(new_role_id)
        old_role = interaction.guild.get_role(current_role_id)
        if new_role:
            await member.remove_roles(old_role)
            await member.add_roles(new_role)
            current_nick = member.display_name
            new_nick_base = current_nick.split("|", 1)[-1] if "|" in current_nick else current_nick
            final_nick = f"{PAW_RANKS_MAP.get(new_role_id, 'Ранг')} | {new_nick_base.strip()}"
            try:
                await member.edit(nick=final_nick)
            except Exception:
                pass
            await interaction.response.send_message(f"✅ {member.mention} повышен до **{PAW_RANKS_MAP.get(new_role_id)}**!")
        else:
            await interaction.response.send_message("❌ Роль не найдена.", ephemeral=True)

    @app_commands.command(name="demote", description="Понизить участника в ранге")
    @app_commands.default_permissions(administrator=True)
    async def demote(self, interaction: discord.Interaction, member: discord.Member):
        if not check_paw_admin(interaction.user):
            return await interaction.response.send_message("❌ Нет прав.", ephemeral=True)
        current_role_id = None
        for role in member.roles:
            if role.id in RANK_ORDER:
                current_role_id = role.id
                break
        if current_role_id is None:
            return await interaction.response.send_message("❌ Пользователь не в иерархии.", ephemeral=True)
        current_index = RANK_ORDER.index(current_role_id)
        if current_index <= 0:
            return await interaction.response.send_message("❌ Уже минимальный ранг!", ephemeral=True)
        new_role_id = RANK_ORDER[current_index - 1]
        new_role = interaction.guild.get_role(new_role_id)
        old_role = interaction.guild.get_role(current_role_id)
        if new_role:
            await member.remove_roles(old_role)
            await member.add_roles(new_role)
            current_nick = member.display_name
            new_nick_base = current_nick.split("|", 1)[-1] if "|" in current_nick else current_nick
            final_nick = f"{PAW_RANKS_MAP.get(new_role_id, 'Ранг')} | {new_nick_base.strip()}"
            try:
                await member.edit(nick=final_nick)
            except Exception:
                pass
            await interaction.response.send_message(f"✅ {member.mention} понижен до **{PAW_RANKS_MAP.get(new_role_id)}**!")
        else:
            await interaction.response.send_message("❌ Роль не найдена.", ephemeral=True)

    @app_commands.command(name="force_refresh_panels", description="Обновить все панели")
    @app_commands.default_permissions(administrator=True)
    async def force_refresh(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        from views.treasury import sync_treasury_channel
        from views.family import update_registry_message
        await sync_treasury_channel(guild, self.bot)
        await update_registry_message(guild, self.bot)
        await interaction.followup.send("✅ Все панели обновлены!", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(AdminCog(bot))