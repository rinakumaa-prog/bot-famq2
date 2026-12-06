"""UI компоненты для маркетплейса."""
import datetime
import logging

import aiohttp
import discord

from config import (
    FOOTER_TEXT,
    MAJESTIC_API_KEY,
    MAJESTIC_API_URL,
    SERVER_ID,
    TREASURY_ACCESS_ROLE_ID,
)
from utils import truncate_text, check_paw_admin, add_chunked_embed_field

logger = logging.getLogger("PawBot")


class MarketplaceAPI:
    def __init__(self):
        self.base_url = MAJESTIC_API_URL
        self.api_key = MAJESTIC_API_KEY
        self.server_id = SERVER_ID

    async def fetch_market_data(self, endpoint: str):
        if not self.api_key or not self.base_url:
            return None
        url = f"{self.base_url}{endpoint}/{self.server_id}"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, timeout=10) as response:
                    if response.status == 200:
                        return await response.json()
                    return None
        except Exception as e:
            logger.error(f"API Request Error: {e}")
            return None


class MarketSearchModal(discord.ui.Modal, title="Поиск товара на Маркетплейсе"):
    query = discord.ui.TextInput(label="Название товара", placeholder="Например: BMW M5", required=True)
    category = discord.ui.TextInput(label="Категория", placeholder="Транспорт / Предметы / Дома / Одежда", required=True)

    def __init__(self, api: MarketplaceAPI):
        super().__init__()
        self.api = api

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        cat_map = {
            "транспорт": "/v1/ext/marketplace/vehicles",
            "предметы": "/v1/ext/marketplace/items",
            "дома": "/v1/ext/marketplace/houses",
            "одежда": "/v1/ext/marketplace/clothes",
        }
        endpoint = cat_map.get(self.category.value.lower())
        if not endpoint:
            return await interaction.followup.send("❌ Неверная категория.", ephemeral=True)
        data = await self.api.fetch_market_data(endpoint)
        if not data:
            return await interaction.followup.send("❌ Не удалось получить данные.", ephemeral=True)
        items_list = data if isinstance(data, list) else data.get("data", [])
        search_q = self.query.value.lower()
        filtered = [i for i in items_list if search_q in i.get("name", "").lower()]
        if not filtered:
            return await interaction.followup.send("🔍 Ничего не найдено.", ephemeral=True)
        embed = discord.Embed(
            title=f"🔍 Результаты поиска: {self.query.value}",
            color=discord.Color.gold(),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        results = [f"• {i.get('name')}: **{i.get('price')} $**" for i in filtered[:15]]
        add_chunked_embed_field(embed, "Найденные товары", results)
        embed.set_footer(text=FOOTER_TEXT)
        await interaction.followup.send(embed=embed, ephemeral=True)


class MarketplacePanelView(discord.ui.View):
    def __init__(self, api: MarketplaceAPI):
        super().__init__(timeout=None)
        self.api = api

    async def process_market_request(self, interaction: discord.Interaction, endpoint: str, title: str) -> None:
        if not (
            check_paw_admin(interaction.user)
            or (isinstance(interaction.user, discord.Member) and any(role.id == TREASURY_ACCESS_ROLE_ID for role in interaction.user.roles))
        ):
            return await interaction.response.send_message("❌ Доступно только руководству и отделу Fin.", ephemeral=True)
        await interaction.response.defer(ephemeral=False)
        data = await self.api.fetch_market_data(endpoint)
        if not data:
            return await interaction.followup.send("❌ Ошибка API.", ephemeral=True)
        embed = discord.Embed(
            title=f"📈 Маркетплейс: {title}",
            color=discord.Color.blue(),
            timestamp=datetime.datetime.now(datetime.timezone.utc),
        )
        items = []
        if isinstance(data, list):
            for item in data:
                items.append(f"• {item.get('name', 'Неизвестно')}: **{item.get('price', '0')} $**")
        elif isinstance(data, dict) and "data" in data:
            for item in data["data"]:
                items.append(f"• {item.get('name', 'Неизвестно')}: **{item.get('price', '0')} $**")
        if not items:
            embed.description = "На маркетплейсе сейчас пусто."
        else:
            add_chunked_embed_field(embed, "Текущие предложения", items)
        embed.set_footer(text=FOOTER_TEXT)
        await interaction.followup.send(embed=embed)

    @discord.ui.button(label="Автомобили", style=discord.ButtonStyle.primary, emoji="🚗", custom_id="market_btn_cars")
    async def cars_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_market_request(interaction, "/v1/ext/marketplace/vehicles", "Транспорт")

    @discord.ui.button(label="Предметы", style=discord.ButtonStyle.secondary, emoji="📦", custom_id="market_btn_items")
    async def items_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_market_request(interaction, "/v1/ext/marketplace/items", "Предметы")

    @discord.ui.button(label="Дома", style=discord.ButtonStyle.success, emoji="🏠", custom_id="market_btn_houses")
    async def houses_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_market_request(interaction, "/v1/ext/marketplace/houses", "Дома")

    @discord.ui.button(label="Одежда", style=discord.ButtonStyle.danger, emoji="👕", custom_id="market_btn_clothes")
    async def clothes_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.process_market_request(interaction, "/v1/ext/marketplace/clothes", "Одежда")

    @discord.ui.button(label="Поиск", style=discord.ButtonStyle.gray, emoji="🔍", custom_id="market_btn_search")
    async def search_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(MarketSearchModal(self.api))