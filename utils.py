"""Общие утилиты и вспомогательные функции."""
import datetime
import logging
from typing import Any, Optional

import discord

from config import FOOTER_TEXT, PAW_RANKS_MAP, PAW_DEPTS_MAP, PAW_ADMIN_ROLES

logger = logging.getLogger("PawBot")
MSK_TZ = datetime.timezone(datetime.timedelta(hours=3))


def truncate_text(value: Any, limit: int) -> str:
    value = str(value)
    return value if len(value) <= limit else value[: limit - 3] + "..."


def parse_iso_datetime(value: Optional[str]) -> datetime.datetime:
    if not value:
        return datetime.datetime.now(datetime.timezone.utc)
    try:
        dt = datetime.datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt
    except Exception:
        return datetime.datetime.now(datetime.timezone.utc)


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


async def get_channel_safe(guild: Optional[discord.Guild], channel_id: int, bot: discord.Client):
    if guild is None:
        return None
    channel = guild.get_channel(channel_id)
    if channel:
        return channel
    try:
        return await bot.fetch_channel(channel_id)
    except Exception:
        return None


def has_treasury_access(user) -> bool:
    from config import TREASURY_ACCESS_ROLE_ID
    return isinstance(user, discord.Member) and any(role.id == TREASURY_ACCESS_ROLE_ID for role in user.roles)


def has_treasury_reset_access(user) -> bool:
    from config import TREASURY_RESET_ROLE_ID
    return isinstance(user, discord.Member) and any(role.id == TREASURY_RESET_ROLE_ID for role in user.roles)


def check_paw_admin(user) -> bool:
    if not isinstance(user, discord.Member):
        return False
    user_roles = {role.id for role in user.roles}
    return bool(user_roles & PAW_ADMIN_ROLES) or user.guild_permissions.administrator


def add_chunked_embed_field(embed: discord.Embed, base_name: str, items: list) -> None:
    base_name = truncate_text(base_name, 256)
    if not items:
        if len(embed.fields) < 25:
            embed.add_field(name=base_name, value="*Пусто*", inline=False)
        return
    chunk, size, part = [], 0, 1
    for item in items:
        item_size = len(item) + 1
        if chunk and (size + item_size > 900 or len(chunk) >= 12):
            if len(embed.fields) >= 25:
                break
            name = base_name if part == 1 else f"{base_name} · стр. {part}"
            embed.add_field(name=truncate_text(name, 256), value="\n".join(chunk), inline=False)
            chunk, size, part = [], 0, part + 1
        if len(embed.fields) >= 25:
            break
        chunk.append(item)
        size += item_size
    if chunk and len(embed.fields) < 25:
        name = base_name if part == 1 else f"{base_name} · стр. {part}"
        embed.add_field(name=truncate_text(name, 256), value="\n".join(chunk), inline=False)


def get_member_rank_and_dept(member: discord.Member):
    user_role_ids = [role.id for role in member.roles]
    rank = next((r_name for role_id, r_name in PAW_RANKS_MAP.items() if role_id in user_role_ids), "Участник")
    dept = next((d_name for role_id, d_name in PAW_DEPTS_MAP.items() if role_id in user_role_ids), "Без отдела")
    return rank, dept


async def count_family_members(guild: discord.Guild) -> int:
    return sum(
        1
        for member in guild.members
        if not member.bot and get_member_rank_and_dept(member) != ("Участник", "Без отдела")
    )