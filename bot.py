"""
Cyberpunk Dungeon World Discord Bot
Python 3.10+ / discord.py 2.x

Commands:
  /palette  - Open interactive command palette
  /check    - Basic 2d6 check
  /ability  - Roll 2d6 + modifier calculated from a stat score (3-18)
  /roll     - Generic dice expression, e.g. 2d6+2

Set DISCORD_BOT_TOKEN as an environment variable before running.
"""

import os
import re
import random
import discord
from discord import app_commands
from discord.ext import commands

TOKEN = os.getenv("DISCORD_BOT_TOKEN")
rng = random.SystemRandom()

ABILITIES = {
    "테크": "TECH",
    "신체": "BODY",
    "냉정": "COOL",
    "반사신경": "REF",
    "지능": "INT",
    "매력": "ATTR",
}

def get_modifier(stat: int) -> int:
    """Dungeon World-style modifier for scores from 3 to 18."""
    if stat == 3:
        return -3
    if stat <= 5:
        return -2
    if stat <= 8:
        return -1
    if stat <= 12:
        return 0
    if stat <= 15:
        return 1
    if stat <= 17:
        return 2
    return 3

def get_result(total: int):
    if total >= 10:
        return "완전 성공", 0x2ECC71
    if total >= 7:
        return "부분 성공", 0xF1C40F
    return "실패", 0xE74C3C

def make_roll_embed(title: str, dice: list[int], modifier: int, total: int):
    result, color = get_result(total)
    embed = discord.Embed(title=f"🎲 {title}", color=color)
    embed.add_field(name="주사위", value=" + ".join(map(str, dice)), inline=True)
    embed.add_field(name="보정치", value=f"{modifier:+d}", inline=True)
    embed.add_field(name="합계", value=f"**{total}**", inline=True)
    embed.add_field(name="판정 결과", value=f"**{result}**", inline=False)
    embed.set_footer(text="CYBERPUNK DUNGEON WORLD")
    return embed

def roll_2d6():
    dice = [rng.randint(1, 6), rng.randint(1, 6)]
    return dice, sum(dice)

class AbilityScoreModal(discord.ui.Modal):
    def __init__(self, ability_name: str):
        super().__init__(title=f"{ability_name} 판정")
        self.ability_name = ability_name
        self.score = discord.ui.TextInput(
            label=f"{ability_name} 능력치 점수 (3~18)",
            placeholder="예: 14",
            min_length=1,
            max_length=2,
            required=True,
        )
        self.add_item(self.score)

    async def on_submit(self, interaction: discord.Interaction):
        raw = str(self.score.value).strip()
        if not raw.isdigit() or not 3 <= int(raw) <= 18:
            await interaction.response.send_message(
                "능력치 점수는 3~18 사이의 정수로 입력해 주세요.",
                ephemeral=True,
            )
            return

        stat = int(raw)
        modifier = get_modifier(stat)
        dice, dice_total = roll_2d6()
        total = dice_total + modifier
        embed = make_roll_embed(
            f"{self.ability_name} 판정 (능력치 {stat})",
            dice,
            modifier,
            total,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

class AbilitySelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(
                label=name,
                value=name,
                description=f"{code} 능력치 판정",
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
        await interaction.response.send_modal(AbilityScoreModal(self.values[0]))

class AbilitySelectView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=120)
        self.add_item(AbilitySelect())

class FreeRollModal(discord.ui.Modal, title="자유 주사위 굴림"):
    expression = discord.ui.TextInput(
        label="주사위 식",
        placeholder="예: 2d6+2 또는 1d20-1",
        min_length=3,
        max_length=20,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction):
        match = re.fullmatch(
            r"\s*(\d{1,2})d(\d{1,4})([+-]\d{1,4})?\s*",
            str(self.expression.value).lower(),
        )
        if not match:
            await interaction.response.send_message(
                "올바른 형식이 아닙니다. 예: `2d6+2`, `1d20-1`",
                ephemeral=True,
            )
            return

        count = int(match.group(1))
        sides = int(match.group(2))
        modifier = int(match.group(3) or 0)

        if not 1 <= count <= 20 or not 2 <= sides <= 1000:
            await interaction.response.send_message(
                "주사위 개수는 1~20개, 면 수는 2~1000으로 제한됩니다.",
                ephemeral=True,
            )
            return

        dice = [rng.randint(1, sides) for _ in range(count)]
        total = sum(dice) + modifier
        embed = discord.Embed(title="🎲 자유 주사위", color=0x3498DB)
        embed.add_field(name="주사위 식", value=f"`{self.expression.value}`", inline=False)
        embed.add_field(name="굴림 결과", value=", ".join(map(str, dice)), inline=False)
        embed.add_field(name="보정치", value=f"{modifier:+d}", inline=True)
        embed.add_field(name="최종 합계", value=f"**{total}**", inline=True)
        embed.set_footer(text="CYBERPUNK DUNGEON WORLD")
        await interaction.response.send_message(embed=embed, ephemeral=True)

class CommandPalette(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)

    @discord.ui.button(label="기본 판정", emoji="🎲", style=discord.ButtonStyle.primary)
    async def basic_check(self, interaction: discord.Interaction, button: discord.ui.Button):
        dice, total = roll_2d6()
        await interaction.response.send_message(
            embed=make_roll_embed("기본 판정", dice, 0, total),
            ephemeral=True,
        )

    @discord.ui.button(label="능력치 판정", emoji="⚙️", style=discord.ButtonStyle.primary)
    async def ability_check(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "판정할 능력치를 선택하세요.",
            view=AbilitySelectView(),
            ephemeral=True,
        )

    @discord.ui.button(label="자유 굴림", emoji="🎯", style=discord.ButtonStyle.secondary)
    async def free_roll(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(FreeRollModal())

    @discord.ui.button(label="판정 규칙", emoji="📖", style=discord.ButtonStyle.secondary)
    async def show_rules(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(
            title="📖 판정 규칙",
            description=(
                "**기본식**\n`2d6 + 능력치 보정치`\n\n"
                "**10+** 완전 성공\n"
                "**7~9** 부분 성공\n"
                "**6-** 실패\n\n"
                "**능력치**\n테크 · 신체 · 냉정 · 반사신경 · 지능 · 매력"
            ),
            color=0x5865F2,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

class CyberpunkDWBot(commands.Bot):
    async def setup_hook(self):
        synced = await self.tree.sync()
        print(f"Synced {len(synced)} application command(s).")

intents = discord.Intents.default()
bot = CyberpunkDWBot(command_prefix="!", intents=intents)

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")

@bot.tree.command(name="palette", description="명령어 팔레트를 엽니다.")
async def palette(interaction: discord.Interaction):
    embed = discord.Embed(
        title="📡 COMMAND PALETTE",
        description=(
            "사이버펑크 던전월드 시스템에 접속했습니다.\n"
            "아래 메뉴에서 실행할 기능을 선택하세요."
        ),
        color=0x5865F2,
    )
    embed.add_field(name="주사위 및 판정", value="기본 판정 · 능력치 판정 · 자유 굴림", inline=False)
    embed.add_field(name="안내", value="현재 판정 기준은 던전월드식 2d6입니다.", inline=False)
    embed.set_footer(text="CYBERPUNK DUNGEON WORLD")
    await interaction.response.send_message(
        embed=embed,
        view=CommandPalette(),
        ephemeral=True,
    )

@bot.tree.command(name="check", description="보정치 없이 2d6 기본 판정을 합니다.")
async def check(interaction: discord.Interaction):
    dice, total = roll_2d6()
    await interaction.response.send_message(
        embed=make_roll_embed("기본 판정", dice, 0, total)
    )

@bot.tree.command(name="ability", description="6종 능력치 중 하나로 2d6 판정을 합니다.")
@app_commands.describe(
    ability="판정할 능력치",
    score="능력치 점수 (3~18)",
)
@app_commands.choices(ability=[
    app_commands.Choice(name=name, value=name) for name in ABILITIES
])
async def ability(
    interaction: discord.Interaction,
    ability: app_commands.Choice[str],
    score: app_commands.Range[int, 3, 18],
):
    modifier = get_modifier(score)
    dice, dice_total = roll_2d6()
    total = dice_total + modifier
    await interaction.response.send_message(
        embed=make_roll_embed(
            f"{ability.value} 판정 (능력치 {score})",
            dice,
            modifier,
            total,
        )
    )

@bot.tree.command(name="roll", description="자유 주사위를 굴립니다. 예: 2d6+2")
@app_commands.describe(expression="주사위 식 (예: 2d6+2, 1d20-1)")
async def roll(interaction: discord.Interaction, expression: str):
    match = re.fullmatch(
        r"\s*(\d{1,2})d(\d{1,4})([+-]\d{1,4})?\s*",
        expression.lower(),
    )
    if not match:
        await interaction.response.send_message(
            "올바른 형식이 아닙니다. 예: `2d6+2`, `1d20-1`",
            ephemeral=True,
        )
        return

    count, sides = int(match.group(1)), int(match.group(2))
    modifier = int(match.group(3) or 0)
    if not 1 <= count <= 20 or not 2 <= sides <= 1000:
        await interaction.response.send_message(
            "주사위 개수는 1~20개, 면 수는 2~1000으로 제한됩니다.",
            ephemeral=True,
        )
        return

    dice = [rng.randint(1, sides) for _ in range(count)]
    total = sum(dice) + modifier
    embed = discord.Embed(title="🎲 자유 주사위", color=0x3498DB)
    embed.add_field(name="주사위 식", value=f"`{expression}`", inline=False)
    embed.add_field(name="굴림 결과", value=", ".join(map(str, dice)), inline=False)
    embed.add_field(name="보정치", value=f"{modifier:+d}", inline=True)
    embed.add_field(name="최종 합계", value=f"**{total}**", inline=True)
    await interaction.response.send_message(embed=embed)

if __name__ == "__main__":
    if not TOKEN:
        raise RuntimeError(
            "DISCORD_BOT_TOKEN 환경변수를 설정한 뒤 실행해 주세요."
        )
    bot.run(TOKEN)
