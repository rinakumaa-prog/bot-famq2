"""PAW FAMILY BOT - Точка входа."""
import asyncio
import datetime
import logging
import random
import traceback

import discord
from discord.ext import commands, tasks

from config import TOKEN, FOOTER_TEXT
from database import init_db, db_exec, get_config, set_config
from utils import parse_iso_datetime, MSK_TZ, count_family_members
from views.treasury import sync_treasury_channel
from views.family import update_registry_message, handle_family_approval
from views.family import DecisionReasonModal, FamilyRejectReasonModal
from views.hr import (
    hr_expected_uploads,
    hr_pending_uploads,
    HRAdDetailsModal,
    HRMarketDetailsModal,
    ReportRejectModal,
)

# === Логирование ===
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler("bot.log", encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("PawBot")


class PawBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        # Загрузка cogs
        for ext in [
            "cogs.treasury",
            "cogs.family",
            "cogs.hr",
            "cogs.achievements",
            "cogs.marketplace",
            "cogs.birthday",
            "cogs.giveaway",
            "cogs.admin",
        ]:
            try:
                await self.load_extension(ext)
                logger.info(f"Загружен cog: {ext}")
            except Exception as e:
                logger.error(f"Ошибка загрузки {ext}: {e}")

        # Persistent Views
        from views.treasury import ControlPanelView
        from views.family import PawPanelView, ApplicationsPanelView, DeptSelectionView
        from views.hr import HRActivitySelectView
        from views.achievements import FarmAchievementView

        self.add_view(ControlPanelView(self))
        self.add_view(PawPanelView(self))
        self.add_view(ApplicationsPanelView(self))
        self.add_view(DeptSelectionView(self))
        self.add_view(HRActivitySelectView(self))
        self.add_view(FarmAchievementView(self))

        minute_update_task.start()
        await self.tree.sync()
        logger.info("Бот готов! Slash команды синхронизированы.")


bot = PawBot()


# === Background tasks ===
_last_presence_count = -1


@tasks.loop(minutes=1.0)
async def minute_update_task():
    global _last_presence_count
    now_msk = datetime.datetime.now(MSK_TZ)
    today_date_msk = now_msk.strftime("%d.%m")
    for guild in bot.guilds:
        current_count = await count_family_members(guild)
        if current_count != _last_presence_count:
            try:
                await bot.change_presence(
                    activity=discord.Activity(
                        type=discord.ActivityType.watching,
                        name=f"У нас {current_count} Фембоев! <3",
                    )
                )
                _last_presence_count = current_count
            except discord.HTTPException:
                pass
        await update_registry_message(guild, bot)
        ch_id = await get_config("online_msg_channel_id")
        msg_id = await get_config("online_msg_id")
        if ch_id and msg_id:
            try:
                channel = guild.get_channel(int(ch_id))
                if channel:
                    msg = await channel.fetch_message(int(msg_id))
                    online_members = sum(1 for m in guild.members if m.status != discord.Member.Status.offline)
                    embed = discord.Embed(
                        title="🌐 Онлайн сервера",
                        description=f"Сейчас в сети: **{online_members}** человек",
                        color=discord.Color.green(),
                    )
                    await msg.edit(embed=embed)
            except Exception:
                pass
        last_check = await get_config("last_birthday_check")
        if last_check != today_date_msk:
            from cogs.birthday import perform_birthday_greetings
            await perform_birthday_greetings(guild, bot)
            await set_config("last_birthday_check", today_date_msk)

    # Уведомления о рекламе
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    rows = await db_exec(
        "SELECT id, user_id, notify_at, duration_hours FROM scheduled_notifications",
        fetchall=True,
    ) or []
    for r_id, user_id, notify_at, dur in rows:
        n_time = parse_iso_datetime(notify_at)
        if now_utc >= n_time:
            user = bot.get_user(user_id)
            if user:
                try:
                    await user.send(f"⚠️ Реклама ({dur} ч.) скоро заканчивается!")
                except discord.Forbidden:
                    pass
            await db_exec("DELETE FROM scheduled_notifications WHERE id = ?", (r_id,), commit=True)

    # Розыгрыши
    giveaways = await db_exec(
        "SELECT id, prize, end_time, message_id FROM giveaways WHERE end_time <= ?",
        (now_utc.isoformat(),),
        fetchall=True,
    ) or []
    for g_id, prize, end_time, msg_id in giveaways:
        try:
            msg = await bot.fetch_message(msg_id)
            users = [u async for u in msg.reactions[0].users() if not u.bot]
            if users:
                winner = random.choice(users)
                await msg.channel.send(f"🎉 Поздравляем {winner.mention}! Ты выиграл **{prize}**!")
            else:
                await msg.channel.send(f"❌ Никто не участвовал в розыгрыше **{prize}**.")
            await db_exec("DELETE FROM giveaways WHERE id = ?", (g_id,), commit=True)
        except Exception:
            pass


@minute_update_task.before_loop
async def before_minute_task():
    await bot.wait_until_ready()


# === Event listeners ===
@bot.listen("on_message")
async def hr_screenshot_listener(message: discord.Message):
    if message.author.bot or not message.attachments:
        return
    uid = message.author.id
    if uid in hr_expected_uploads:
        report_type, interaction, ts = hr_expected_uploads[uid]
        if message.channel.id != interaction.channel_id:
            return
        hr_expected_uploads.pop(uid)
        attachment = message.attachments[0]
        file_bytes = await attachment.read()
        hr_pending_uploads[uid] = (file_bytes, attachment.filename, datetime.datetime.now(datetime.timezone.utc))
        view = discord.ui.View(timeout=300)
        view.add_item(
            discord.ui.Button(
                label="Заполнить форму отчета",
                style=discord.ButtonStyle.primary,
                custom_id=f"fill_hr_report:{uid}:{report_type}",
            )
        )
        try:
            await message.delete()
            await message.channel.send(f"{message.author.mention}, 📸 Скриншот принят! Заполните форму.", view=view)
        except discord.HTTPException:
            pass


@bot.listen("on_interaction")
async def dynamic_buttons_listener(interaction: discord.Interaction):
    if interaction.type != discord.InteractionType.component or not interaction.data:
        return
    custom_id = interaction.data.get("custom_id", "")
    if not custom_id:
        return
    try:
        # Одобрение заявки в семью
        if custom_id.startswith("fam_app_approve:"):
            parts = custom_id.split(":")
            if len(parts) != 3:
                return
            applicant_id, ooc_age = int(parts[1]), int(parts[2])
            await handle_family_approval(interaction, applicant_id, ooc_age, bot)
        elif custom_id.startswith("fam_app_reject:"):
            parts = custom_id.split(":")
            if len(parts) != 2:
                return
            await interaction.response.send_modal(FamilyRejectReasonModal(int(parts[1]), bot))
        elif custom_id.startswith("dept_app_approve:"):
            parts = custom_id.split(":")
            if len(parts) != 3:
                return
            await interaction.response.send_modal(DecisionReasonModal("Принято", int(parts[1]), parts[2], bot))
        elif custom_id.startswith("dept_app_reject:"):
            parts = custom_id.split(":")
            if len(parts) != 3:
                return
            await interaction.response.send_modal(DecisionReasonModal("Отклонено", int(parts[1]), parts[2], bot))
        elif custom_id.startswith("dept_app_interview:"):
            parts = custom_id.split(":")
            if len(parts) != 3:
                return
            applicant_id = int(parts[1])
            await interaction.response.defer(ephemeral=True)
            guild = interaction.guild
            applicant = guild.get_member(applicant_id) if guild else None
            if not applicant:
                return await interaction.followup.send("❌ Не найден.", ephemeral=True)
            overwrites = {
                guild.default_role: discord.PermissionOverwrite(read_messages=False),
                applicant: discord.PermissionOverwrite(
                    read_messages=True, send_messages=True, connect=True, speak=True
                ),
            }
            from config import HR_ROLE_ID
            hr_role = guild.get_role(HR_ROLE_ID)
            if hr_role:
                overwrites[hr_role] = discord.PermissionOverwrite(
                    read_messages=True, send_messages=True, connect=True, speak=True
                )
            try:
                category = await guild.create_category(
                    name=f"Обзвон - {applicant.display_name}", overwrites=overwrites
                )
                text_ch = await guild.create_text_channel(name="чат-обзвона", category=category)
                await guild.create_voice_channel(name="Голосовой-обзвон", category=category)
                await text_ch.send(f"📞 {applicant.mention}, вызваны на обзвон {interaction.user.mention}.")
                await interaction.followup.send(f"✅ Создано: {text_ch.mention}", ephemeral=True)
            except discord.HTTPException as e:
                await interaction.followup.send(f"❌ Ошибка: {e}", ephemeral=True)
        elif custom_id.startswith("rep_app:"):
            parts = custom_id.split(":")
            if len(parts) != 5:
                return
            author_id, orig_msg_id, target_ch_id, duration_hours = int(parts[1]), int(parts[2]), int(parts[3]), float(parts[4])
            await interaction.response.defer(ephemeral=True)
            if interaction.message and interaction.message.embeds:
                embed = interaction.message.embeds[0]
                embed.color = discord.Color.green()
                embed.title = f"✅ Одобрено | {embed.title.replace('📊 ', '')}"
                embed.add_field(name="Проверил", value=interaction.user.mention, inline=False)
                try:
                    await interaction.message.edit(embed=embed, view=None)
                except discord.HTTPException:
                    pass
                from utils import get_channel_safe
                orig_ch = await get_channel_safe(interaction.guild, target_ch_id, bot)
                if orig_ch:
                    try:
                        msg = await orig_ch.fetch_message(orig_msg_id)
                        await msg.edit(embed=embed)
                    except discord.HTTPException:
                        pass
            if duration_hours > 3:
                notify_at = (
                    datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=duration_hours - 3)
                ).isoformat()
                await db_exec(
                    "INSERT INTO scheduled_notifications (user_id, notify_at, duration_hours) VALUES (?, ?, ?)",
                    (author_id, notify_at, duration_hours),
                    commit=True,
                )
            await interaction.followup.send("✅ Одобрено!", ephemeral=True)
        elif custom_id.startswith("rep_rej:"):
            parts = custom_id.split(":")
            if len(parts) != 4:
                return
            await interaction.response.send_modal(
                ReportRejectModal(int(parts[1]), int(parts[2]), int(parts[3]), bot)
            )
        elif custom_id.startswith("fill_hr_report:"):
            parts = custom_id.split(":", 2)
            if len(parts) != 3:
                return
            if interaction.user.id != int(parts[1]):
                return await interaction.response.send_message("❌ Не ваш отчет!", ephemeral=True)
            if parts[2] == "Объявление":
                await interaction.response.send_modal(HRAdDetailsModal(bot, source_message=interaction.message))
            else:
                await interaction.response.send_modal(HRMarketDetailsModal(bot, source_message=interaction.message))
    except Exception:
        logger.error(f"Error button {custom_id}: {traceback.format_exc()}")
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message("⚠️ Ошибка.", ephemeral=True)
            else:
                await interaction.followup.send("⚠️ Ошибка.", ephemeral=True)
        except Exception:
            pass


# === Базовые команды ===
@bot.tree.command(name="ping", description="Задержка")
async def cmd_ping(interaction: discord.Interaction):
    await interaction.response.send_message(f"🏓 {round(bot.latency * 1000)} мс", ephemeral=True)


@bot.tree.command(name="info", description="Информация о боте")
async def cmd_info(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🐾 PAW Family Bot",
        description="Бот для управления семьёй Paw.",
        color=discord.Color.from_rgb(255, 182, 193),
    )
    embed.add_field(name="Серверов", value=str(len(bot.guilds)), inline=True)
    embed.add_field(name="Задержка", value=f"{round(bot.latency * 1000)} мс", inline=True)
    embed.set_footer(text=FOOTER_TEXT)
    await interaction.response.send_message(embed=embed, ephemeral=True)


# === Обработка ошибок ===
@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: Exception):
    logger.error(f"App command error: {error}")
    if isinstance(error, discord.app_commands.MissingPermissions):
        msg = "❌ У вас нет прав для этой команды."
    elif isinstance(error, discord.app_commands.CommandOnCooldown):
        msg = f"❌ Кулдаун: {error.retry_after:.1f}с"
    else:
        msg = "⚠️ Произошла ошибка при выполнении команды."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
    except Exception:
        pass


# === Запуск ===
if __name__ == "__main__":
    if not TOKEN:
        logger.critical("ОШИБКА: DISCORD_TOKEN не найден в .env!")
    else:
        init_db()
        try:
            logger.info("Запуск бота...")
            bot.run(TOKEN)
        except Exception as e:
            logger.critical(f"Ошибка запуска: {e}")