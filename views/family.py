"""UI компоненты для семьи и заявок."""
import datetime
import re
import logging

import discord

from config import (
    FOOTER_TEXT,
    FAMILY_MOD_CHAT_ID,
    MOD_FARM_CHANNEL_ID,
    MOD_HR_CHANNEL_ID,
    HR_ROLE_ID,
    FARM_ROLE_ID,
    MAIN_FAMILY_ROLE_ID,
    NEWBIE_ROLE_ID,
    UNDERAGE_LOG_CHANNEL_ID,
    WELCOME_CHANNEL_ID,
    ACHIEVEMENT_GIF_URL,
    DEPT_PING_USER_ID,
    DEPT_PING_ROLE_ID,
)
from database import db_exec
from utils import (
    truncate_text,
    get_channel_safe,
    check_paw_admin,
    add_chunked_embed_field,
    get_member_rank_and_dept,
)

logger = logging.getLogger("PawBot")


# === Cooldown ===
async def is_on_cooldown(user_id: int) -> bool:
    from utils import parse_iso_datetime
    row = await db_exec("SELECT cooldown_until FROM application_cooldowns WHERE user_id = ?", (user_id,), fetchone=True)
    if row and datetime.datetime.now(datetime.timezone.utc) < parse_iso_datetime(row[0]):
        return True
    return False


async def set_cooldown(user_id: int, hours: int = 24) -> None:
    from utils import now_iso
    until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)
    await db_exec(
        "INSERT OR REPLACE INTO application_cooldowns (user_id, cooldown_until) VALUES (?, ?)",
        (user_id, until.isoformat()),
        commit=True,
    )


# === Реестр ===
async def build_paw_embed(guild: discord.Guild) -> discord.Embed:
    from config import PAW_RANKS_MAP
    rows = await db_exec("SELECT user_id, points FROM paw_family", fetchall=True) or []
    points_data = dict(rows)
    rank_groups = {rank: [] for rank in PAW_RANKS_MAP.values()}
    rank_groups["Остальные"] = []
    total_count = 0
    for member in guild.members:
        if member.bot:
            continue
        rank, dept = get_member_rank_and_dept(member)
        if rank != "Участник" or dept != "Без отдела":
            total_count += 1
            entry = f"• {member.mention} | Баллы: **{points_data.get(member.id, 0)}**"
            (rank_groups[rank] if rank in rank_groups else rank_groups["Остальные"]).append(entry)
    embed = discord.Embed(
        title="🐾 РЕЕСТР СОСТАВА СЕМЬИ PAW",
        description=f"Всего участников: **{total_count}**",
        color=discord.Color.from_rgb(255, 182, 193),
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    for rank_name in PAW_RANKS_MAP.values():
        members_list = rank_groups[rank_name]
        if members_list:
            add_chunked_embed_field(embed, f"🎖️ {rank_name} ({len(members_list)})", members_list)
    if rank_groups["Остальные"]:
        add_chunked_embed_field(embed, f"👥 Остальные ({len(rank_groups['Остальные'])})", rank_groups["Остальные"])
    embed.set_footer(text=FOOTER_TEXT)
    return embed


async def update_registry_message(guild: discord.Guild, bot: discord.Client) -> None:
    from database import get_config, set_config
    ch_id = await get_config("registry_channel_id")
    msg_id = await get_config("registry_message_id")
    if not ch_id or not msg_id:
        return
    channel = await get_channel_safe(guild, int(ch_id), bot)
    if not channel:
        return
    try:
        msg = await channel.fetch_message(int(msg_id))
        await msg.edit(embed=await build_paw_embed(guild), view=PawPanelView(bot))
    except discord.NotFound:
        try:
            new_msg = await channel.send(embed=await build_paw_embed(guild), view=PawPanelView(bot))
            await set_config("registry_channel_id", str(channel.id))
            await set_config("registry_message_id", str(new_msg.id))
        except Exception:
            pass


# === Views ===
class PawPanelView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Изменить Баллы", style=discord.ButtonStyle.success, emoji="⭐", custom_id="paw_edit_points")
    async def edit_points(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not check_paw_admin(interaction.user):
            return await interaction.response.send_message("❌ Нет прав.", ephemeral=True)
        view = discord.ui.View(timeout=60)
        view.add_item(PawUserSelect(self.bot))
        await interaction.response.send_message("Выберите пользователя:", view=view, ephemeral=True)

    @discord.ui.button(label="Обновить Список", style=discord.ButtonStyle.secondary, emoji="🔄", custom_id="paw_refresh")
    async def refresh_list(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.guild:
            return await interaction.response.send_message("❌ Только на сервере.", ephemeral=True)
        try:
            await interaction.response.edit_message(embed=await build_paw_embed(interaction.guild), view=self)
        except Exception:
            await interaction.response.send_message("❌ Ошибка обновления.", ephemeral=True)


class PawUserSelect(discord.ui.UserSelect):
    def __init__(self, bot: discord.Client):
        super().__init__(placeholder="Участник...", min_values=1, max_values=1)
        self.bot = bot

    async def callback(self, interaction: discord.Interaction):
        if not check_paw_admin(interaction.user):
            return await interaction.response.send_message("❌ Нет прав.", ephemeral=True)
        await interaction.response.send_modal(PawEditPointsModal(self.values[0], self.bot))


class PawEditPointsModal(discord.ui.Modal, title="Изменение Баллов"):
    points = discord.ui.TextInput(label="Баллы", placeholder="50", required=True)

    def __init__(self, target_member: discord.Member, bot: discord.Client):
        super().__init__()
        self.target_member = target_member
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        if not check_paw_admin(interaction.user):
            return await interaction.response.send_message("❌ Нет прав.", ephemeral=True)
        try:
            pts = int(self.points.value)
        except ValueError:
            return await interaction.response.send_message("❌ Число!", ephemeral=True)
        rank, dept = get_member_rank_and_dept(self.target_member)
        await db_exec(
            "INSERT INTO paw_family (user_id, username, rank, dept, points) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET points = excluded.points, username = excluded.username, rank = excluded.rank, dept = excluded.dept",
            (self.target_member.id, self.target_member.display_name, rank, dept, pts),
            commit=True,
        )
        await interaction.response.send_message(
            f"✅ {self.target_member.mention} теперь имеет **{pts}** баллов!", ephemeral=True
        )
        if interaction.guild:
            await update_registry_message(interaction.guild, self.bot)


class ApplicationsPanelView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Подать в Семью Paw", style=discord.ButtonStyle.primary, emoji="🐾", custom_id="app_paw_fam")
    async def apply_family(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(PawFamilyAppModal(self.bot))


class DeptSelectionView(discord.ui.View):
    def __init__(self, bot: discord.Client):
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Отдел FARM", style=discord.ButtonStyle.success, emoji="🌾", custom_id="btn_open_farm")
    async def open_farm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(FarmAppModal(self.bot))

    @discord.ui.button(label="Отдел HR", style=discord.ButtonStyle.primary, emoji="👥", custom_id="btn_open_hr")
    async def open_hr(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(HRAppModal(self.bot))


# === Modals ===
class PawFamilyAppModal(discord.ui.Modal, title="Заявка в Семью Paw"):
    name_id = discord.ui.TextInput(label="Имя Фамилия | ID", placeholder="John Doe | 12345", required=True)
    ooc_name = discord.ui.TextInput(label="OOC Имя", placeholder="Иван Иванов", required=True)
    birth_date = discord.ui.TextInput(label="Дата рождения (ДД.ММ.ГГГГ)", placeholder="01.01.2000", required=True)
    age = discord.ui.TextInput(label="Возраст (OOC / IC)", placeholder="18 / 25", required=True)
    about = discord.ui.TextInput(label="О себе", style=discord.TextStyle.paragraph, required=True)

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        if await is_on_cooldown(user_id):
            return await interaction.response.send_message("❌ Кулдаун 24ч.", ephemeral=True)
        try:
            ooc_age = int(self.age.value.split("/")[0].strip())
        except ValueError:
            ooc_age = 18
        if ooc_age < 16:
            await set_cooldown(user_id, 24)
            return await interaction.response.send_message("❌ Возраст слишком мал.", ephemeral=True)
        guild = interaction.guild
        if not guild:
            return await interaction.response.send_message("❌ Только на сервере.", ephemeral=True)
        mod_channel = await get_channel_safe(guild, FAMILY_MOD_CHAT_ID, self.bot)
        if not mod_channel:
            return await interaction.response.send_message("❌ Канал не найден.", ephemeral=True)
        embed = discord.Embed(
            title="🐾 Новая Заявка в Семью Paw",
            color=discord.Color.purple(),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        embed.add_field(name="Кандидат", value=interaction.user.mention, inline=False)
        embed.add_field(name="Данные (IC)", value=truncate_text(self.name_id.value, 1000), inline=True)
        embed.add_field(name="Данные (OOC)", value=f"Имя: {self.ooc_name.value}\nДР: {self.birth_date.value}", inline=True)
        embed.add_field(name="Возраст", value=truncate_text(self.age.value, 100), inline=True)
        embed.add_field(name="Информация", value=truncate_text(self.about.value, 1000), inline=False)
        embed.set_footer(text=FOOTER_TEXT)
        view = discord.ui.View(timeout=None)
        view.add_item(
            discord.ui.Button(
                label="Одобрить ✅",
                style=discord.ButtonStyle.success,
                custom_id=f"fam_app_approve:{user_id}:{ooc_age}",
            )
        )
        view.add_item(
            discord.ui.Button(
                label="Отклонить ❌", style=discord.ButtonStyle.danger, custom_id=f"fam_app_reject:{user_id}"
            )
        )
        try:
            await mod_channel.send(embed=embed, view=view)
            await interaction.response.send_message("✅ Заявка отправлена!", ephemeral=True)
        except discord.HTTPException:
            await interaction.response.send_message("❌ Ошибка отправки.", ephemeral=True)


class FarmAppModal(discord.ui.Modal, title="Заявка в отдел FARM"):
    q1 = discord.ui.TextInput(label="1. Имя Фамилия | ID", placeholder="John Doe | 12345", required=True)
    q2 = discord.ui.TextInput(label="2. Что хотите получить?", style=discord.TextStyle.paragraph, required=True)
    q3 = discord.ui.TextInput(label="3. Почему вы?", style=discord.TextStyle.paragraph, required=True)

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await send_dept_application(interaction, "Farm", MOD_FARM_CHANNEL_ID, [self.q1.value, self.q2.value, self.q3.value], self.bot)


class HRAppModal(discord.ui.Modal, title="Заявка в отдел HR"):
    q1 = discord.ui.TextInput(label="1. Имя Фамилия | ID", placeholder="John Doe | 12345", required=True)
    q2 = discord.ui.TextInput(label="2. Что хотите получить?", style=discord.TextStyle.paragraph, required=True)
    q3 = discord.ui.TextInput(label="3. Почему вы?", style=discord.TextStyle.paragraph, required=True)
    q4 = discord.ui.TextInput(label="4. Возраст принятия?", placeholder="Укажите...", required=True)

    def __init__(self, bot: discord.Client):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await send_dept_application(
            interaction, "HR", MOD_HR_CHANNEL_ID, [self.q1.value, self.q2.value, self.q3.value, self.q4.value], self.bot
        )


async def send_dept_application(
    interaction: discord.Interaction, dept_type: str, channel_id: int, answers: list, bot: discord.Client
) -> None:
    guild = interaction.guild
    if not guild:
        return await interaction.response.send_message("❌ Только на сервере.", ephemeral=True)
    ch = await get_channel_safe(guild, channel_id, bot)
    if not ch:
        return await interaction.response.send_message(f"❌ Канал {dept_type} не найден.", ephemeral=True)
    titles = ["1. Имя Фамилия | ID", "2. Что хотите получить?", "3. Почему вы?", "4. Знание возраста"]
    embed = discord.Embed(
        title=f"{'🌾' if dept_type == 'Farm' else '👥'} Заявка в {dept_type}",
        color=discord.Color.gold() if dept_type == "Farm" else discord.Color.blue(),
        timestamp=datetime.datetime.now(datetime.timezone.utc),
    )
    embed.add_field(name="Кандидат", value=interaction.user.mention, inline=False)
    for i, answer in enumerate(answers):
        embed.add_field(name=titles[i], value=truncate_text(answer, 1000), inline=False)
    embed.set_footer(text=FOOTER_TEXT)
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(
            label="Принять ✅",
            style=discord.ButtonStyle.success,
            custom_id=f"dept_app_approve:{interaction.user.id}:{dept_type}",
        )
    )
    view.add_item(
        discord.ui.Button(
            label="Отклонить ❌",
            style=discord.ButtonStyle.danger,
            custom_id=f"dept_app_reject:{interaction.user.id}:{dept_type}",
        )
    )
    if dept_type == "HR":
        view.add_item(
            discord.ui.Button(
                label="Обзвон 📞",
                style=discord.ButtonStyle.primary,
                custom_id=f"dept_app_interview:{interaction.user.id}:HR",
            )
        )
    pings = f"<@{DEPT_PING_USER_ID}> <@&{DEPT_PING_ROLE_ID}>"
    try:
        await ch.send(content=f"Новая заявка! {pings}", embed=embed, view=view)
        await interaction.response.send_message(f"✅ Заявка в {dept_type} отправлена!", ephemeral=True)
    except discord.HTTPException:
        await interaction.response.send_message("❌ Ошибка отправки.", ephemeral=True)


class FamilyRejectReasonModal(discord.ui.Modal, title="Причина отклонения"):
    reason = discord.ui.TextInput(label="Причина", style=discord.TextStyle.paragraph, required=True)

    def __init__(self, applicant_id: int, bot: discord.Client):
        super().__init__()
        self.applicant_id = applicant_id
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        reason = truncate_text(self.reason.value, 1000)
        guild = interaction.guild
        if guild:
            member = guild.get_member(self.applicant_id)
            if member:
                try:
                    await member.send(f"❌ Заявка в Paw отклонена.\nПричина: {reason}")
                except discord.Forbidden:
                    pass
        if interaction.message and interaction.message.embeds:
            embed = interaction.message.embeds[0]
            embed.color = discord.Color.red()
            embed.title = f"❌ Отклонено | {embed.title}"
            embed.add_field(name="Проверил", value=interaction.user.mention, inline=True)
            embed.add_field(name="Причина", value=reason, inline=False)
            try:
                await interaction.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                pass
        await interaction.followup.send("❌ Отклонено.", ephemeral=True)


class DecisionReasonModal(discord.ui.Modal):
    reason = discord.ui.TextInput(label="Причина решения", style=discord.TextStyle.paragraph, required=True)

    def __init__(self, action: str, applicant_id: int, dept_type: str, bot: discord.Client):
        super().__init__(title=f"Причина: {action}")
        self.action = action
        self.applicant_id = applicant_id
        self.dept_type = dept_type
        self.bot = bot

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        member = guild.get_member(self.applicant_id) if guild else None
        reason = truncate_text(self.reason.value, 1000)
        if not interaction.message or not interaction.message.embeds:
            return await interaction.followup.send("❌ Ошибка.", ephemeral=True)
        embed = interaction.message.embeds[0]
        if self.action == "Принято":
            embed.color = discord.Color.green()
            embed.title = f"✅ Принято | {embed.title}"
            if guild and member:
                role = guild.get_role(HR_ROLE_ID if self.dept_type == "HR" else FARM_ROLE_ID)
                if role:
                    try:
                        await member.add_roles(role, reason=f"Принят в {self.dept_type}")
                    except discord.HTTPException:
                        pass
                await update_registry_message(guild, self.bot)
        else:
            embed.color = discord.Color.red()
            embed.title = f"❌ Отклонено | {embed.title}"
        embed.add_field(name="Проверил", value=interaction.user.mention, inline=True)
        embed.add_field(name="Причина", value=reason, inline=False)
        try:
            await interaction.message.edit(embed=embed, view=None)
        except discord.HTTPException:
            pass
        if member:
            try:
                await member.send(
                    f"Ваша заявка в **{self.dept_type}** была **{self.action.lower()}**.\nПричина: {reason}"
                )
            except discord.Forbidden:
                pass
        await interaction.followup.send("✅ Решение сохранено.", ephemeral=True)


# === Обработчик одобрения заявки в семью ===
async def handle_family_approval(interaction: discord.Interaction, applicant_id: int, ooc_age: int, bot: discord.Client) -> None:
    await interaction.response.defer(ephemeral=True)
    guild = interaction.guild
    if not guild:
        return await interaction.followup.send("❌ Только на сервере.", ephemeral=True)
    member = guild.get_member(applicant_id)
    embed = interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None
    ic_name_raw, ooc_name, bday_raw = "", "Неизвестно", ""
    if embed:
        for field in embed.fields:
            if field.name == "Данные (IC)":
                ic_name_raw = field.value
            if field.name == "Данные (OOC)":
                ooc_match = re.search(r"Имя: ([^\n]+)", field.value)
                if ooc_match:
                    ooc_name = ooc_match.group(1).strip()
                bday_match = re.search(r"ДР: (\d{2}\.\d{2})", field.value)
                if bday_match:
                    bday_raw = bday_match.group(1)
    if member:
        for role_id in (MAIN_FAMILY_ROLE_ID, NEWBIE_ROLE_ID):
            role = guild.get_role(role_id)
            if role:
                try:
                    await member.add_roles(role, reason="Одобрение в Paw")
                except discord.HTTPException:
                    pass
        rank_name, _ = get_member_rank_and_dept(member)
        clean_ic = ic_name_raw.split("|")[0].strip() if ic_name_raw else "Unknown"
        new_nick = f"{rank_name} | {clean_ic} | {ooc_name}"
        try:
            await member.edit(nick=new_nick)
        except Exception:
            pass
        if bday_raw:
            await db_exec(
                "INSERT OR REPLACE INTO birthdays (user_id, birth_date) VALUES (?, ?)",
                (member.id, bday_raw),
                commit=True,
            )
        try:
            await member.send("🎉 Ваша заявка в Paw одобрена! Добро пожаловать в семью!")
        except discord.Forbidden:
            pass
    welcome_ch = await get_channel_safe(guild, WELCOME_CHANNEL_ID, bot)
    if welcome_ch:
        w_embed = discord.Embed(
            title="✨ Новый участник семьи!",
            description=f"Рады приветствовать тебя, {member.mention if member else applicant_id}!",
            color=discord.Color.from_rgb(255, 182, 193),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        w_embed.add_field(name="Имя (IC)", value=clean_ic if member else "Неизвестно", inline=True)
        w_embed.add_field(name="Имя (OOC)", value=ooc_name, inline=True)
        w_embed.set_image(url=ACHIEVEMENT_GIF_URL)
        w_embed.set_footer(text=FOOTER_TEXT)
        await welcome_ch.send(embed=w_embed)
    if 16 <= ooc_age < 18:
        underage_ch = await get_channel_safe(guild, UNDERAGE_LOG_CHANNEL_ID, bot)
        if underage_ch:
            embed_u = discord.Embed(
                title="⚠️ Кандидат с ИС",
                color=discord.Color.orange(),
                timestamp=datetime.datetime.now(datetime.timezone.utc),
            )
            embed_u.add_field(name="Кандидат", value=member.mention if member else f"<@{applicant_id}>", inline=False)
            embed_u.add_field(name="Возраст", value=str(ooc_age), inline=True)
            embed_u.set_footer(text=FOOTER_TEXT)
            try:
                await underage_ch.send(embed=embed_u)
            except discord.HTTPException:
                pass
    if interaction.message and interaction.message.embeds:
        embed = interaction.message.embeds[0]
        embed.color = discord.Color.green()
        embed.title = f"✅ Одобрено | {embed.title}"
        embed.add_field(name="Проверил", value=interaction.user.mention, inline=False)
        try:
            await interaction.message.edit(embed=embed, view=None)
        except discord.HTTPException:
            pass
    await interaction.followup.send("✅ Одобрено и обработано!", ephemeral=True)
    await update_registry_message(guild, bot)