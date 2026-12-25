import os
import re
import random
import sqlite3
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

# ============================================================
# CYBERPUNK DUNGEON WORLD BOT
# Python 3.10+ / discord.py 2.x
# ============================================================

TOKEN = os.getenv("DISCORD_BOT_TOKEN")
DB_PATH = os.getenv("DB_PATH", "cyberpunk_dw.sqlite3")

# 기존 캐릭터 시트 DB를 그대로 사용하며, Render에서는 DB_PATH=/data/cyberpunk_dw.sqlite3 설정

ABILITIES = {
    "테크": "TECH",
    "신체": "BODY",
    "냉정": "COOL",
    "반사신경": "REF",
    "지능": "INT",
    "매력": "ATTR",
}

rng = random.SystemRandom()


def get_modifier(score: int) -> int:
    """던전월드 기본 능력치 보정치."""
    if score <= 3:
        return -3
    if score <= 5:
        return -2
    if score <= 8:
        return -1
    if score <= 12:
        return 0
    if score <= 15:
        return 1
    if score <= 17:
        return 2
    return 3


def get_result(total: int):
    if total >= 10:
        return "완전 성공", 0x2ECC71
    if total >= 7:
        return "부분 성공", 0xF1C40F
    return "실패", 0xE74C3C


def connect_db():
    parent = os.path.dirname(DB_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return sqlite3.connect(DB_PATH)


def save_roll(user_id: int, ability: str, dice: str, modifier: int, total: int):
    result, _ = get_result(total)
    with connect_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS roll_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                ability TEXT NOT NULL,
                dice_result TEXT NOT NULL,
                modifier INTEGER NOT NULL,
                total INTEGER NOT NULL,
                result TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            INSERT INTO roll_history
            (user_id, ability, dice_result, modifier, total, result)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, ability, dice, modifier, total, result))


def init_db():
    with connect_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS character_sheets (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                character_name TEXT NOT NULL,
                playbook TEXT NOT NULL,
                tech INTEGER NOT NULL,
                body INTEGER NOT NULL,
                cool INTEGER NOT NULL,
                ref INTEGER NOT NULL,
                intelligence INTEGER NOT NULL,
                attr INTEGER NOT NULL,
                hp INTEGER NOT NULL DEFAULT 20,
                armor INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (guild_id, user_id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS roll_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                ability TEXT NOT NULL,
                dice_result TEXT NOT NULL,
                modifier INTEGER NOT NULL,
                total INTEGER NOT NULL,
                result TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.commit()


def get_sheet(guild_id: int, user_id: int):
    with connect_db() as db:
        db.row_factory = sqlite3.Row
        row = db.execute(
            "SELECT * FROM character_sheets WHERE guild_id=? AND user_id=?",
            (guild_id, user_id),
        ).fetchone()
        return dict(row) if row else None


def make_roll_embed(title: str, dice: list[int], modifier: int, total: int):
    result, color = get_result(total)
    embed = discord.Embed(
        title=f"🎲 {title}",
        color=color,
        description=f"**{result}**",
    )
    embed.add_field(name="주사위", value=f"`{dice[0]} + {dice[1]}`", inline=True)
    embed.add_field(name="보정치", value=f"`{modifier:+d}`", inline=True)
    embed.add_field(name="최종 결과", value=f"`{total}`", inline=True)
    embed.set_footer(text="CYBERPUNK DUNGEON WORLD")
    return embed


def make_sheet_embed(sheet: dict, owner: Optional[discord.abc.User] = None):
    embed = discord.Embed(
        title=f"📄 {sheet['character_name']} — 캐릭터 시트",
        description=f"**플레이북 / 역할:** {sheet['playbook']}",
        color=0x5865F2,
    )

    stats = [
        ("테크", sheet["tech"]),
        ("신체", sheet["body"]),
        ("냉정", sheet["cool"]),
        ("반사신경", sheet["ref"]),
        ("지능", sheet["intelligence"]),
        ("매력", sheet["attr"]),
    ]
    stat_text = "\n".join(
        f"**{name}** `{score}` ({get_modifier(score):+d})"
        for name, score in stats
    )
    embed.add_field(name="능력치", value=stat_text, inline=True)
    embed.add_field(
        name="전투 정보",
        value=f"**HP:** {sheet['hp']}\n**방어도:** {sheet['armor']}",
        inline=True,
    )
    if sheet["notes"]:
        embed.add_field(name="메모", value=sheet["notes"][:1024], inline=False)
    if owner:
        embed.set_footer(text=f"플레이어: {owner.display_name} · CYBERPUNK DW")
    else:
        embed.set_footer(text="CYBERPUNK DUNGEON WORLD")
    return embed


class AbilitySelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(
                label=name,
                value=name,
                description=f"{code} 능력치로 2d6 판정",
            )
            for name, code in ABILITIES.items()
        ]
        super().__init__(
            placeholder="판정할 능력치를 선택하세요.",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "서버 안에서 사용해 주세요.", ephemeral=True
            )
            return

        sheet = get_sheet(interaction.guild_id, interaction.user.id)
        if not sheet:
            await interaction.response.send_message(
                "등록된 캐릭터 시트가 없습니다. 먼저 `/sheet_create`로 시트를 만들어 주세요.",
                ephemeral=True,
            )
            return

        stat_name = self.values[0]
        column = {
            "테크": "tech",
            "신체": "body",
            "냉정": "cool",
            "반사신경": "ref",
            "지능": "intelligence",
            "매력": "attr",
        }[stat_name]

        score = int(sheet[column])
        modifier = get_modifier(score)
        dice = [rng.randint(1, 6), rng.randint(1, 6)]
        total = sum(dice) + modifier

        embed = make_roll_embed(
            f"{sheet['character_name']} · {stat_name} 판정",
            dice,
            modifier,
            total,
        )
        embed.add_field(
            name="능력치",
            value=f"{score} ({modifier:+d})",
            inline=False,
        )
        save_roll(interaction.user.id, stat_name, f"{dice[0]}+{dice[1]}", modifier, total)
        await interaction.response.send_message(embed=embed, ephemeral=True)


class AbilitySelectView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=120)
        self.add_item(AbilitySelect())


class CommandPalette(discord.ui.View):
    """서버 공개 팔레트. timeout=None과 고정 custom_id로 재시작 후에도 버튼 유지."""
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="기본 판정",
        emoji="🎲",
        style=discord.ButtonStyle.primary,
        custom_id="cyberdw:palette:basic",
    )
    async def basic_check(self, interaction: discord.Interaction, button: discord.ui.Button):
        dice = [rng.randint(1, 6), rng.randint(1, 6)]
        total = sum(dice)
        embed = make_roll_embed("기본 판정", dice, 0, total)
        save_roll(interaction.user.id, "기본 판정", f"{dice[0]}+{dice[1]}", 0, total)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(
        label="능력치 판정",
        emoji="⚙️",
        style=discord.ButtonStyle.primary,
        custom_id="cyberdw:palette:ability",
    )
    async def ability_check(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "판정할 능력치를 선택하세요.",
            view=AbilitySelectView(),
            ephemeral=True,
        )

    @discord.ui.button(
        label="내 시트 보기",
        emoji="📄",
        style=discord.ButtonStyle.secondary,
        custom_id="cyberdw:palette:sheet",
    )
    async def show_sheet(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "서버 안에서 사용해 주세요.", ephemeral=True
            )
            return
        sheet = get_sheet(interaction.guild_id, interaction.user.id)
        if not sheet:
            await interaction.response.send_message(
                "등록된 시트가 없습니다. `/sheet_create`로 먼저 생성해 주세요.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=make_sheet_embed(sheet, interaction.user),
            ephemeral=True,
        )

    @discord.ui.button(
        label="규칙 안내",
        emoji="📖",
        style=discord.ButtonStyle.secondary,
        custom_id="cyberdw:palette:rules",
    )
    async def rules(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(
            title="📡 판정 규칙",
            description=(
                "**2d6 + 능력치 보정치**\n\n"
                "10+ : 완전 성공\n"
                "7~9 : 부분 성공\n"
                "6- : 실패\n\n"
                "능력치 보정치는 던전월드 기본 범위를 사용합니다."
            ),
            color=0x5865F2,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


class CyberpunkBot(commands.Bot):
    async def setup_hook(self):
        init_db()
        self.add_view(CommandPalette())
        synced = await self.tree.sync()
        print(f"슬래시 명령어 {len(synced)}개 동기화 완료")


intents = discord.Intents.default()
bot = CyberpunkBot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    print(f"로그인 완료: {bot.user}")


@bot.tree.command(name="palette", description="명령어 팔레트를 엽니다.")
async def palette(interaction: discord.Interaction):
    embed = discord.Embed(
        title="📡 COMMAND PALETTE",
        description=(
            "사이버펑크 던전월드 시스템에 접속했습니다.\n"
            "아래 메뉴에서 원하는 기능을 선택하세요.\n"
            "팔레트는 서버 전체에 공개되며, 판정 결과와 개인 시트는 실행자에게만 표시됩니다."
        ),
        color=0x5865F2,
    )
    embed.set_footer(text="CYBERPUNK DUNGEON WORLD · SYSTEM ONLINE")
    await interaction.response.send_message(
        embed=embed, view=CommandPalette(), ephemeral=False
    )


@bot.tree.command(name="check", description="보정치 없이 2d6 기본 판정을 합니다.")
async def check(interaction: discord.Interaction):
    dice = [rng.randint(1, 6), rng.randint(1, 6)]
    total = sum(dice)
    save_roll(interaction.user.id, "기본 판정", f"{dice[0]}+{dice[1]}", 0, total)
    await interaction.response.send_message(
        embed=make_roll_embed("기본 판정", dice, 0, total), ephemeral=True
    )


@bot.tree.command(name="ability_check", description="내 캐릭터 시트의 능력치로 판정합니다.")
@app_commands.describe(ability="판정할 능력치")
@app_commands.choices(ability=[
    app_commands.Choice(name=name, value=name) for name in ABILITIES
])
async def ability_check(
    interaction: discord.Interaction,
    ability: app_commands.Choice[str],
):
    if interaction.guild_id is None:
        await interaction.response.send_message(
            "서버 안에서 사용해 주세요.", ephemeral=True
        )
        return

    sheet = get_sheet(interaction.guild_id, interaction.user.id)
    if not sheet:
        await interaction.response.send_message(
            "캐릭터 시트가 없습니다. `/sheet_create`로 먼저 생성해 주세요.",
            ephemeral=True,
        )
        return

    column = {
        "테크": "tech",
        "신체": "body",
        "냉정": "cool",
        "반사신경": "ref",
        "지능": "intelligence",
        "매력": "attr",
    }[ability.value]

    score = int(sheet[column])
    modifier = get_modifier(score)
    dice = [rng.randint(1, 6), rng.randint(1, 6)]
    total = sum(dice) + modifier

    embed = make_roll_embed(
        f"{sheet['character_name']} · {ability.value} 판정",
        dice,
        modifier,
        total,
    )
    embed.add_field(name="능력치", value=f"{score} ({modifier:+d})", inline=False)
    save_roll(interaction.user.id, ability.value, f"{dice[0]}+{dice[1]}", modifier, total)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="roll", description="자유 주사위를 굴립니다. 예: 2d6+2")
@app_commands.describe(expression="주사위 식 (예: 2d6+2, 1d20-1)")
async def roll(interaction: discord.Interaction, expression: str):
    match = re.fullmatch(
        r"(\d{1,2})d(\d{1,4})([+-]\d{1,4})?",
        expression.lower().strip(),
    )
    if not match:
        await interaction.response.send_message(
            "올바른 형식으로 입력해 주세요. 예: `2d6+2`",
            ephemeral=True,
        )
        return

    count = int(match.group(1))
    sides = int(match.group(2))
    modifier = int(match.group(3) or 0)

    if not (1 <= count <= 20 and 2 <= sides <= 1000):
        await interaction.response.send_message(
            "주사위 개수는 1~20개, 면 수는 2~1000으로 제한됩니다.",
            ephemeral=True,
        )
        return

    dice = [rng.randint(1, sides) for _ in range(count)]
    total = sum(dice) + modifier

    embed = discord.Embed(title="🎲 자유 주사위", color=0x3498DB)
    embed.add_field(name="주사위 식", value=f"`{expression}`", inline=False)
    embed.add_field(name="굴림 결과", value=f"`{', '.join(map(str, dice))}`", inline=False)
    embed.add_field(name="보정치", value=f"`{modifier:+d}`", inline=True)
    embed.add_field(name="최종 결과", value=f"**{total}**", inline=True)
    embed.set_footer(text="CYBERPUNK DUNGEON WORLD")
    save_roll(interaction.user.id, f"자유 굴림 {expression}", ",".join(map(str, dice)), modifier, total)
    await interaction.response.send_message(embed=embed, ephemeral=True)


@bot.tree.command(name="sheet_create", description="내 캐릭터 시트를 생성하거나 덮어씁니다.")
@app_commands.describe(
    character_name="캐릭터 이름",
    playbook="직업 또는 역할",
    tech="테크 능력치 (3~18)",
    body="신체 능력치 (3~18)",
    cool="냉정 능력치 (3~18)",
    ref="반사신경 능력치 (3~18)",
    intelligence="지능 능력치 (3~18)",
    attr="매력 능력치 (3~18)",
    hp="현재 HP",
    armor="방어도",
    notes="시트 메모",
)
async def sheet_create(
    interaction: discord.Interaction,
    character_name: str,
    playbook: str,
    tech: app_commands.Range[int, 3, 18],
    body: app_commands.Range[int, 3, 18],
    cool: app_commands.Range[int, 3, 18],
    ref: app_commands.Range[int, 3, 18],
    intelligence: app_commands.Range[int, 3, 18],
    attr: app_commands.Range[int, 3, 18],
    hp: app_commands.Range[int, 0, 999] = 20,
    armor: app_commands.Range[int, 0, 99] = 0,
    notes: str = "",
):
    if interaction.guild_id is None:
        await interaction.response.send_message(
            "서버 안에서 사용해 주세요.", ephemeral=True
        )
        return

    if len(character_name) > 40 or len(playbook) > 40:
        await interaction.response.send_message(
            "캐릭터 이름과 직업은 각각 40자 이내로 입력해 주세요.",
            ephemeral=True,
        )
        return

    with connect_db() as db:
        db.execute(
            """
            INSERT INTO character_sheets (
                guild_id, user_id, character_name, playbook,
                tech, body, cool, ref, intelligence, attr, hp, armor, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
                character_name=excluded.character_name,
                playbook=excluded.playbook,
                tech=excluded.tech,
                body=excluded.body,
                cool=excluded.cool,
                ref=excluded.ref,
                intelligence=excluded.intelligence,
                attr=excluded.attr,
                hp=excluded.hp,
                armor=excluded.armor,
                notes=excluded.notes
            """,
            (
                interaction.guild_id,
                interaction.user.id,
                character_name,
                playbook,
                tech,
                body,
                cool,
                ref,
                intelligence,
                attr,
                hp,
                armor,
                notes[:1000],
            ),
        )
        db.commit()

    sheet = get_sheet(interaction.guild_id, interaction.user.id)
    await interaction.response.send_message(
        content="✅ 캐릭터 시트를 저장했습니다.",
        embed=make_sheet_embed(sheet, interaction.user),
        ephemeral=True,
    )


@bot.tree.command(name="sheet_show", description="내 캐릭터 시트를 확인합니다.")
async def sheet_show(
    interaction: discord.Interaction,
    member: Optional[discord.Member] = None,
):
    if interaction.guild_id is None:
        await interaction.response.send_message(
            "서버 안에서 사용해 주세요.", ephemeral=True
        )
        return

    target = member or interaction.user
    sheet = get_sheet(interaction.guild_id, target.id)

    if not sheet:
        await interaction.response.send_message(
            "해당 플레이어의 캐릭터 시트를 찾을 수 없습니다.",
            ephemeral=True,
        )
        return

    await interaction.response.send_message(
        embed=make_sheet_embed(sheet, target),
        ephemeral=(member is None),
    )


@bot.tree.command(name="help", description="봇의 명령어와 사용법을 확인합니다.")
async def help_command(interaction: discord.Interaction):
    embed = discord.Embed(
        title="📡 CYBERPUNK DUNGEON WORLD",
        description="사이버펑크 던전월드 판정 및 시트 관리 봇",
        color=0x5865F2,
    )
    embed.add_field(name="/palette", value="버튼형 명령어 팔레트", inline=False)
    embed.add_field(name="/check", value="기본 2d6 판정", inline=False)
    embed.add_field(name="/ability_check", value="캐릭터 능력치 판정", inline=False)
    embed.add_field(name="/roll", value="자유 주사위 굴림", inline=False)
    embed.add_field(name="/sheet_create", value="캐릭터 시트 생성 및 저장", inline=False)
    embed.add_field(name="/sheet_show", value="캐릭터 시트 확인", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError(
            "DISCORD_BOT_TOKEN 환경변수를 설정한 뒤 실행해 주세요."
        )
    bot.run(TOKEN)
