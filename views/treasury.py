"""UI компоненты для казны."""
import datetime
import traceback
import logging

import discord

from config import (
    FOOTER_TEXT,
    TREASURY_LOG_CHANNEL_ID,
    APPROVAL_CHANNEL_ID,
)
from database import db_exec
from utils import (
    truncate_text,
    now_iso,
    get_channel_safe,
    has_treasury_access,
    has_treasury_reset_access,
    add_chunked_embed_field,
)

logger = logging.getLogger("PawBot")


# === Функции работы с БД казны ===
async def get_treasury_balance() -> float:
    row = await db_exec("SELECT total_balance FROM treasury WHERE id = 1", fetchone=True)
    return float(row[0]) if row else 0.0


async def get_user_treasury_balance(user_id: int) -> float:
    row = await db_exec("SELECT balance FROM treasury_users WHERE user_id = ?", (user_id,), fetchone=True)
    return float(row[0]) if row else 0.0


async def get_family_treasury_balance() -> float:
    row = await db_exec("SELECT COALESCE(SUM(balance), 0.0) FROM treasury_users", fetchone=True)
    return float(row[0]) if row else 0.0


async def change_user_treasury_balance(user_id: int, username: str, delta: float) -> None:
    await db_exec(
        "INSERT INTO treasury_users (user_id, username, balance) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET balance = balance + excluded.balance, username = excluded.username",
        (user_id, username, delta),
        commit=True,
    )


async def update_treasury_db(
    amount: float, trans_type: str, user_id: int, username: str, description: str
) -> float:
    if amount <= 0:
        raise ValueError("Сумма должна быть больше нуля.")
    if trans_type == "income":
        await db_exec("UPDATE treasury SET total_balance = total_balance + ? WHERE id = 1", (amount,), commit=True)
    elif trans_type == "expense":
        if amount > await get_treasury_balance():
            raise ValueError("Недостаточно средств.")
        await db_exec("UPDATE treasury SET total_balance = total_balance - ? WHERE id = 1", (amount,), commit=True)
    else:
        raise ValueError("Неизвестный тип.")
    await db_exec(
        "INSERT INTO transactions (user_id, username, type, amount, description, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, username, trans_type, amount, description, now_iso()),
        commit=True,
    )
    return await get_treasury_balance()


async def update_family_balance(
    amount: float, trans_type: str, user_id: int, username: str
) -> tuple[float, float]:
    if amount <= 0:
        raise ValueError("Сумма должна быть больше нуля.")
    if trans_type == "income":
        await db_exec("UPDATE treasury SET total_balance = total_balance + ? WHERE id = 1", (amount,), commit=True)
        await change_user_treasury_balance(user_id, username, amount)
    elif trans_type == "expense":
        if amount > await get_user_treasury_balance(user_id):
            raise ValueError("Недостаточно средств на семейном балансе.")
        if amount > await get_treasury_balance():
            raise ValueError("Недостаточно средств в общей казне.")
        await db_exec("UPDATE treasury SET total_balance = total_balance - ? WHERE id = 1", (amount,), commit=True)
        await change_user_treasury_balance(user_id, username, -amount)
    else:
        raise ValueError("Неизвестный тип.")
    await db_exec(
        "INSERT INTO transactions (user_id, username, type, amount, description, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, username, "family_" + trans_type, amount, "Семейный баланс", now_iso()),
        commit=True,
    )
    return await get_family_treasury_balance(), await get_treasury_balance()


async def reset_treasury() -> None:
    await db_exec("UPDATE treasury SET total_balance = 0.0 WHERE id = 1", commit=True)
    await db_exec("DELETE FROM treasury_users", commit=True)
    await db_exec("DELETE FROM transactions", commit=True)


async def log_treasury_action(
    guild: discord.Guild,
    title: str,
    user,
    amount: float,
    reason: str,
    color: discord.Color,
    bot: discord.Client,
) -> None:
    channel = await get_channel_safe(guild, TREASURY_LOG_CHANNEL_ID, bot)
    if not channel:
        return
    embed = discord.Embed(
        title=f"🏛️ Логирование Казны | {title}",
        color=color,
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    embed.add_field(name="Сотрудник / Участник", value=user.mention, inline=True)
    embed.add_field(name="Сумма", value=f"{amount:,.2f} $", inline=True)
    embed.add_field(name="Причина", value=truncate_text(reason, 1000), inline=False)
    embed.set_footer(text=FOOTER_TEXT)
    try:
        await channel.send(embed=embed)
    except discord.HTTPException:
        pass


async def build_treasury_embed(guild: discord.Guild) -> discord.Embed:
    balance = await get_treasury_balance()
    family_balance = await get_family_treasury_balance()
    goals = await db_exec("SELECT id, title, target_amount FROM savings_goals", fetchall=True) or []
    user_balances = await db_exec(
        "SELECT username, balance FROM treasury_users WHERE balance > 0 ORDER BY balance DESC LIMIT 15",
        fetchall=True,
    ) or []
    embed = discord.Embed(
        title="🏛️ ГОСУДАРСТВЕННАЯ КАЗНА И БАЛАНС",
        color=discord.Color.gold(),
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    embed.add_field(name="💵 Общая казна", value=f"```fix\n{balance:,.2f} $```", inline=False)
    embed.add_field(name="👪 Семейный баланс", value=f"```fix\n{family_balance:,.2f} $```", inline=False)
    if user_balances:
        lines = [f"• {uname}: **{float(bal):,.2f} $**" for uname, bal in user_balances]
        add_chunked_embed_field(embed, "👛 У кого сколько есть", lines)
    else:
        embed.add_field(name="👛 У кого сколько есть", value="*Вкладов пока нет*", inline=False)
    if goals:
        goals_text = ""
        for g_id, title, target in goals:
            target = float(target or 0.0)
            percent = (balance / target * 100.0) if target > 0 else 0.0
            filled = int(round((min(percent, 100.0) / 100.0) * 10))
            bar = "🟩" * filled + "⬛" * (10 - filled)
            status = " ✅ СОБРАНО" if target > 0 and balance >= target else ""
            line = f"**#{g_id} {truncate_text(title, 40)}**{status}\n{bar} `{percent:.1f}%` ({balance:,.0f} / {target:,.0f} $)\n\n"
            if len(goals_text) + len(line) > 950:
                break
            goals_text += line
        embed.add_field(name="🎯 Активные Цели", value=goals_text, inline=False)
    else:
        embed.add_field(name="🎯 Активные Цели", value="*Цели не заданы*", inline=False)
    embed.set_footer(text=FOOTER_TEXT)
    return embed


async def sync_treasury_channel(guild: discord.Guild, bot: discord.Client, target_channel=None) -> bool:
    from database import get_config, set_config
    ch_id = await get_config("treasury_channel_id")
    msg_id = await get_config("treasury_message_id")
    channel = target_channel if target_channel else (await get_channel_safe(guild, int(ch_id), bot) if ch_id else None)
    if not channel:
        return False
    embed = await build_treasury_embed(guild)
    if msg_id:
        try:
            msg = await channel.fetch_message(int(msg_id))
            await msg.edit(embed=embed, view=ControlPanelView(bot))
            return True
        except (ValueError, discord.HTTPException):
            pass
    try:
        new_msg = await channel.send(embed=embed, view=ControlPanelView(bot))
        await set_config("treasury_channel_id", str(channel.id))
        await set_config("treasury_message_id", str(new_msg.id))
        return True
    except discord.HTTPException:
        return False


# === Views ===
class ControlPanelView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Внести / Списать", style=discord.ButtonStyle.primary, emoji="💰", row=0, custom_id="btn_add_trans")
    async def add_transaction(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not has_treasury_access(interaction.user):
            return await interaction.response.send_message("❌ Доступ запрещен.", ephemeral=True)
        await interaction.response.send_modal(TransactionModal(self.bot))

    @discord.ui.button(label="Запросить Средства", style=discord.ButtonStyle.danger, emoji="📩", row=0, custom_id="btn_req_funds")
    async def request_funds(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(RequestFundsModal(self.bot))

    @discord.ui.button(label="Создать Цель", style=discord.ButtonStyle.success, emoji="🎯", row=1, custom_id="btn_create_goal")
    async def create_goal(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not has_treasury_access(interaction.user):
            return await interaction.response.send_message("❌ Доступ запрещен.", ephemeral=True)
        await interaction.response.send_modal(CreateGoalModal(self.bot))

    @discord.ui.button(label="История Казны", style=discord.ButtonStyle.secondary, emoji="📜", row=1, custom_id="btn_history")
    async def show_history(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not has_treasury_access(interaction.user):
            return await interaction.response.send_message("❌ Доступ запрещен.", ephemeral=True)
        rows = await db_exec(
            "SELECT username, type, amount, description, created_at FROM transactions ORDER BY id DESC LIMIT 10",
            fetchall=True,
        ) or []
        icons = {"income": "📈 Доход", "expense": "📉 Расход", "family_income": "👪 Семья: пополнение", "family_expense": "👪 Семья: снятие"}
        embed = discord.Embed(title="📜 Последние 10 операций Казны", color=discord.Color.purple())
        if not rows:
            embed.description = "История пуста."
        else:
            for name, t_type, amount, desc, created_at in rows:
                embed.add_field(
                    name=f"{icons.get(t_type, '❓')} | {amount:,.2f} $",
                    value=f"**Участник:** {name}\n**Причина:** {truncate_text(desc, 900)}\n**Дата:** `{created_at}`",
                    inline=False,
                )
        embed.set_footer(text=FOOTER_TEXT)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="Семейный Баланс", style=discord.ButtonStyle.success, emoji="👪", row=2, custom_id="btn_family_trans")
    async def family_transaction(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not has_treasury_access(interaction.user):
            return await interaction.response.send_message("❌ Доступ запрещен.", ephemeral=True)
        await interaction.response.send_modal(FamilyBalanceModal(self.bot))

    @discord.ui.button(label="Сброс Казны", style=discord.ButtonStyle.danger, emoji="🗑️", row=2, custom_id="btn_reset_treasury")
    async def reset_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not has_treasury_reset_access(interaction.user):
            return await interaction.response.send_message("❌ Доступ запрещен.", ephemeral=True)
        await interaction.response.send_modal(TreasuryResetModal(self.bot))


# === Modals ===
class TransactionModal(discord.ui.Modal, title="Регистрация Финансовой Операции"):
    amount = discord.ui.TextInput(label="Сумма", placeholder="Пример: 5000", required=True)
    trans_type = discord.ui.TextInput(label="Тип (доход / расход)", placeholder="доход или расход", required=True)
    description = discord.ui.TextInput(label="Описание / Причина", style=discord.TextStyle.paragraph, required=False)

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            val = float(self.amount.value)
        except ValueError:
            return await interaction.followup.send("❌ Неверное число.", ephemeral=True)
        is_income = "доход" in self.trans_type.value.lower()
        desc = self.description.value or "Без описания"
        try:
            new_balance = await update_treasury_db(
                val,
                "income" if is_income else "expense",
                interaction.user.id,
                interaction.user.display_name,
                desc,
            )
            if interaction.guild:
                await log_treasury_action(
                    interaction.guild,
                    "Внесение" if is_income else "Списание",
                    interaction.user,
                    val,
                    desc,
                    discord.Color.green() if is_income else discord.Color.red(),
                    self.bot,
                )
                await sync_treasury_channel(interaction.guild, self.bot)
            await interaction.followup.send(f"✅ Готово. Баланс: {new_balance:,.2f} $", ephemeral=True)
        except ValueError as e:
            await interaction.followup.send(f"❌ {e}", ephemeral=True)


class FamilyBalanceModal(discord.ui.Modal, title="Семейный Баланс"):
    amount = discord.ui.TextInput(label="Сумма", placeholder="Пример: 1000", required=True)
    trans_type = discord.ui.TextInput(label="Тип (пополнение / снятие)", placeholder="пополнение или снятие", required=True)
    comment = discord.ui.TextInput(label="Комментарий", style=discord.TextStyle.paragraph, required=False)

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            val = float(self.amount.value)
        except ValueError:
            return await interaction.followup.send("❌ Неверное число.", ephemeral=True)
        is_income = "пополн" in self.trans_type.value.lower()
        try:
            new_family, new_total = await update_family_balance(
                val,
                "income" if is_income else "expense",
                interaction.user.id,
                interaction.user.display_name,
            )
            if interaction.guild:
                await log_treasury_action(
                    interaction.guild,
                    "Пополнение" if is_income else "Снятие",
                    interaction.user,
                    val,
                    self.comment.value or "Без комментария",
                    discord.Color.green() if is_income else discord.Color.red(),
                    self.bot,
                )
                await sync_treasury_channel(interaction.guild, self.bot)
            await interaction.followup.send(
                f"✅ Готово.\n👪 Семейный: {new_family:,.2f} $\n💵 Общая: {new_total:,.2f} $",
                ephemeral=True,
            )
        except ValueError as e:
            await interaction.followup.send(f"❌ {e}", ephemeral=True)


class TreasuryResetModal(discord.ui.Modal, title="Сброс казны"):
    confirm = discord.ui.TextInput(label="Введите RESET", required=True)

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if self.confirm.value.strip().upper() != "RESET":
            return await interaction.followup.send("❌ Неверный код.", ephemeral=True)
        await reset_treasury()
        if interaction.guild:
            await log_treasury_action(
                interaction.guild, "СБРОС", interaction.user, 0.0, "Обнулено", discord.Color.dark_red(), self.bot
            )
            await sync_treasury_channel(interaction.guild, self.bot)
        await interaction.followup.send("✅ Сброшено.", ephemeral=True)


class CreateGoalModal(discord.ui.Modal, title="Новая Цель"):
    goal_title = discord.ui.TextInput(label="Название", placeholder="Автопарк")
    target_amount = discord.ui.TextInput(label="Сумма", placeholder="100000")

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            target = float(self.target_amount.value)
        except ValueError:
            return await interaction.followup.send("❌ Неверное число.", ephemeral=True)
        await db_exec(
            "INSERT INTO savings_goals (title, target_amount, created_by) VALUES (?, ?, ?)",
            (self.goal_title.value, target, interaction.user.id),
            commit=True,
        )
        if interaction.guild:
            await sync_treasury_channel(interaction.guild, self.bot)
        await interaction.followup.send(f"🎯 Цель **{self.goal_title.value}** создана!", ephemeral=True)


class RequestFundsModal(discord.ui.Modal, title="Запрос средств"):
    amount = discord.ui.TextInput(label="Сумма ($)", placeholder="15000", required=True)
    reason = discord.ui.TextInput(label="Причина", style=discord.TextStyle.paragraph, required=True)

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            val = float(self.amount.value)
        except ValueError:
            return await interaction.followup.send("❌ Неверное число.", ephemeral=True)
        if interaction.guild:
            approval_channel = await get_channel_safe(interaction.guild, APPROVAL_CHANNEL_ID, self.bot)
            if approval_channel:
                embed = discord.Embed(
                    title="📩 Заявка на средства",
                    color=discord.Color.orange(),
                    timestamp=datetime.datetime.now(datetime.timezone.utc),
                )
                embed.add_field(name="Заявитель", value=interaction.user.mention, inline=True)
                embed.add_field(name="Сумма", value=f"**{val:,.2f} $**", inline=True)
                embed.add_field(name="Причина", value=truncate_text(self.reason.value, 1000), inline=False)
                embed.set_footer(text=FOOTER_TEXT)
                try:
                    await approval_channel.send(embed=embed)
                except discord.HTTPException:
                    pass
            await log_treasury_action(
                interaction.guild, "Запрос", interaction.user, val, self.reason.value, discord.Color.gold(), self.bot
            )
        await interaction.followup.send("✅ Заявка отправлена!", ephemeral=True)