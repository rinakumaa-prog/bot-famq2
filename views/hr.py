"""UI компоненты для HR отчётов."""
import asyncio
import datetime
import io
import logging

import discord

from config import (
    FOOTER_TEXT,
    HR_REPORT_CHANNEL_ID,
    HR_MOD_CHANNEL_ID,
    CHECKER_USER_ID,
    CHECKER_ROLE_ID,
    ACHIEVEMENTS_HR_CHANNEL,
)
from database import db_exec
from utils import truncate_text, get_channel_safe

logger = logging.getLogger("PawBot")


# === Глобальные состояния (кэш загрузок) ===
hr_expected_uploads: dict = {}
hr_pending_uploads: dict = {}


async def notify_hr_achievement(guild: discord.Guild, user, ach_title: str, details: str, bot: discord.Client) -> None:
    ch_hr = await get_channel_safe(guild, ACHIEVEMENTS_HR_CHANNEL, bot)
    if not ch_hr:
        return
    embed = discord.Embed(
        title=f"📈 Активность HR: {ach_title}",
        color=discord.Color.blue(),
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    embed.add_field(name="Сотрудник", value=user.mention, inline=True)
    embed.add_field(name="Детали", value=truncate_text(details, 1000), inline=False)
    embed.set_footer(text=FOOTER_TEXT)
    try:
        thread = await ch_hr.create_thread(
            name=f"HR Достижение - {user.display_name}",
            type=discord.ChannelType.public_thread,
            auto_archive_duration=1440,
        )
        await thread.send(content=f"<@{CHECKER_USER_ID}> <@&{CHECKER_ROLE_ID}> Уведомление!", embed=embed)
    except Exception:
        pass


class HRActivitySelectView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Принятие участника", style=discord.ButtonStyle.success, emoji="👤", custom_id="hr_act_invite")
    async def act_invite(self, interaction: discord.Interaction, button: discord.ui.Button):
        view = discord.ui.View(timeout=60)
        view.add_item(HRNewbieSelect(self.bot))
        await interaction.response.send_message("Выберите участника:", view=view, ephemeral=True)

    @discord.ui.button(label="Объявление", style=discord.ButtonStyle.primary, emoji="📢", custom_id="hr_act_ad")
    async def act_ad(self, interaction: discord.Interaction, button: discord.ui.Button):
        hr_expected_uploads[interaction.user.id] = (
            "Объявление",
            interaction,
            datetime.datetime.now(datetime.timezone.utc),
        )
        await interaction.response.send_message("📸 Отправьте скриншот в этот чат.", ephemeral=True)

    @discord.ui.button(label="Маркетплейс", style=discord.ButtonStyle.secondary, emoji="🛒", custom_id="hr_act_market")
    async def act_market(self, interaction: discord.Interaction, button: discord.ui.Button):
        hr_expected_uploads[interaction.user.id] = (
            "Маркетплейс",
            interaction,
            datetime.datetime.now(datetime.timezone.utc),
        )
        await interaction.response.send_message("📸 Отправьте скриншот в этот чат.", ephemeral=True)


class HRNewbieSelect(discord.ui.UserSelect):
    def __init__(self, bot: discord.Client):
        super().__init__(placeholder="Участник...", min_values=1, max_values=1)
        self.bot = bot

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        selected = self.values[0]
        guild = interaction.guild
        if not guild:
            return await interaction.followup.send("❌ Только на сервере.", ephemeral=True)
        target_ch = await get_channel_safe(guild, HR_REPORT_CHANNEL_ID, self.bot)
        mod_ch = await get_channel_safe(guild, HR_MOD_CHANNEL_ID, self.bot)
        if not target_ch or not mod_ch:
            return await interaction.followup.send("❌ Каналы не найдены.", ephemeral=True)
        embed = discord.Embed(
            title="📊 Отчет HR | Инвайтинг",
            color=discord.Color.blue(),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        embed.add_field(name="Кто отправил", value=interaction.user.mention, inline=False)
        embed.add_field(name="Принятый", value=selected.mention, inline=False)
        embed.set_footer(text=FOOTER_TEXT)
        try:
            user_msg = await target_ch.send(embed=embed)
            view = discord.ui.View(timeout=None)
            view.add_item(
                discord.ui.Button(
                    label="Одобрить ✅",
                    style=discord.ButtonStyle.success,
                    custom_id=f"rep_app:{interaction.user.id}:{user_msg.id}:{HR_REPORT_CHANNEL_ID}:0",
                )
            )
            view.add_item(
                discord.ui.Button(
                    label="Отклонить ❌",
                    style=discord.ButtonStyle.danger,
                    custom_id=f"rep_rej:{interaction.user.id}:{user_msg.id}:{HR_REPORT_CHANNEL_ID}",
                )
            )
            await mod_ch.send(embed=embed, view=view)
            await notify_hr_achievement(guild, interaction.user, "Рекрутёр", f"Принят {selected.mention}", self.bot)
            await interaction.followup.send(f"✅ Отчет по {selected.mention} отправлен!", ephemeral=True)
        except discord.HTTPException:
            await interaction.followup.send("❌ Ошибка отправки.", ephemeral=True)


class HRAdDetailsModal(discord.ui.Modal, title="Форма: Объявление"):
    cost = discord.ui.TextInput(label="Стоимость ($)", placeholder="5000", required=True)

    def __init__(self, bot: discord.Client, source_message=None):
        super().__init__()
        self.bot = bot
        self.source_message = source_message

    async def on_submit(self, interaction: discord.Interaction):
        await process_hr_report(interaction, "Объявление", self.cost.value, 0, self.source_message, self.bot)


class HRMarketDetailsModal(discord.ui.Modal, title="Форма: Маркетплейс"):
    cost = discord.ui.TextInput(label="Стоимость ($)", placeholder="15000", required=True)
    duration = discord.ui.TextInput(label="Срок (ч)", placeholder="24", required=True)

    def __init__(self, bot: discord.Client, source_message=None):
        super().__init__()
        self.bot = bot
        self.source_message = source_message

    async def on_submit(self, interaction: discord.Interaction):
        try:
            hours = float(self.duration.value.replace(",", "."))
        except ValueError:
            return await interaction.response.send_message("❌ Число!", ephemeral=True)
        if hours <= 0 or hours > 8760:
            return await interaction.response.send_message("❌ Неверный срок.", ephemeral=True)
        await process_hr_report(interaction, "Маркетплейс", self.cost.value, hours, self.source_message, self.bot)


class ReportRejectModal(discord.ui.Modal, title="Причина отклонения отчета"):
    reason = discord.ui.TextInput(label="Причина", style=discord.TextStyle.paragraph, required=True)

    def __init__(self, author_id: int, original_msg_id: int, target_channel_id: int, bot: discord.Client):
        super().__init__()
        self.author_id = author_id
        self.original_msg_id = original_msg_id
        self.target_channel_id = target_channel_id
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        reason = truncate_text(self.reason.value, 1000)
        if interaction.message and interaction.message.embeds:
            embed = interaction.message.embeds[0]
            embed.color = discord.Color.red()
            embed.title = f"❌ Отклонено | {embed.title.replace('📊 ', '')}"
            embed.add_field(name="Проверил", value=interaction.user.mention, inline=True)
            embed.add_field(name="Причина", value=reason, inline=False)
            try:
                await interaction.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass
        orig_ch = await get_channel_safe(guild, self.target_channel_id, self.bot)
        if orig_ch:
            try:
                msg = await orig_ch.fetch_message(self.original_msg_id)
                await msg.edit(embed=embed)
            except discord.HTTPException:
                pass
        if guild:
            author = guild.get_member(self.author_id)
            if author:
                try:
                    await author.send(f"❌ Отчет отклонен: {interaction.user.mention}\nПричина: {reason}")
                except discord.Forbidden:
                    pass
        await interaction.followup.send("❌ Отклонено.", ephemeral=True)


async def process_hr_report(
    interaction: discord.Interaction,
    report_type: str,
    cost: str,
    duration: float = 0,
    source_message=None,
    bot: discord.Client = None,
) -> None:
    await interaction.response.defer(ephemeral=True)
    uid = interaction.user.id
    if uid not in hr_pending_uploads:
        return await interaction.followup.send("❌ Скриншот не найден.", ephemeral=True)
    file_bytes, filename, _ = hr_pending_uploads.pop(uid)
    target_ch = await get_channel_safe(interaction.guild, HR_REPORT_CHANNEL_ID, bot)
    mod_ch = await get_channel_safe(interaction.guild, HR_MOD_CHANNEL_ID, bot)
    if not target_ch or not mod_ch:
        return await interaction.followup.send("❌ Каналы не найдены.", ephemeral=True)
    try:
        temp_file = discord.File(fp=io.BytesIO(file_bytes), filename=filename)
        temp_msg = await target_ch.send(file=temp_file)
        image_url = temp_msg.attachments[0].url
        await asyncio.sleep(1)
        await temp_msg.delete()
    except Exception as e:
        logger.error(f"Error uploading image: {e}")
        return await interaction.followup.send("❌ Ошибка при обработке изображения.", ephemeral=True)
    embed = discord.Embed(
        title=f"📊 Отчет HR | {report_type}",
        color=discord.Color.blue() if report_type == "Маркетплейс" else discord.Color.green(),
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    embed.add_field(name="Кто отправил", value=interaction.user.mention, inline=False)
    embed.add_field(name="Проверка", value=f"<@{CHECKER_USER_ID}> <@&{CHECKER_ROLE_ID}>", inline=False)
    embed.add_field(name="Стоимость", value=f"**{truncate_text(cost, 900)} $**", inline=False)
    if report_type == "Маркетплейс" and duration > 0:
        embed.add_field(name="Срок", value=f"**{duration} ч.**", inline=False)
    embed.set_image(url=image_url)
    embed.set_footer(text=FOOTER_TEXT)
    try:
        user_msg = await target_ch.send(embed=embed)
        view = discord.ui.View(timeout=None)
        view.add_item(
            discord.ui.Button(
                label="Одобрить ✅",
                style=discord.ButtonStyle.success,
                custom_id=f"rep_app:{uid}:{user_msg.id}:{HR_REPORT_CHANNEL_ID}:{duration}",
            )
        )
        view.add_item(
            discord.ui.Button(
                label="Отклонить ❌",
                style=discord.ButtonStyle.danger,
                custom_id=f"rep_rej:{uid}:{user_msg.id}:{HR_REPORT_CHANNEL_ID}",
            )
        )
        await mod_ch.send(embed=embed, view=view)
        await notify_hr_achievement(
            target_ch.guild,
            interaction.user,
            "Рекламный агент",
            f"Реклама {duration} ч." if report_type == "Маркетплейс" else "Объявление",
            bot,
        )
        if source_message:
            try:
                await source_message.delete()
            except Exception:
                pass
        await interaction.followup.send(f"✅ Отчет {report_type} отправлен!", ephemeral=True)
    except discord.HTTPException:
        await interaction.followup.send("❌ Ошибка при отправке.", ephemeral=True)