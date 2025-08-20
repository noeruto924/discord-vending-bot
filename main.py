# paypay_panel_manual_only_amountcheck_dm_nolink.py
# pip install discord.py python-dotenv

import os, json
from pathlib import Path
from datetime import datetime
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

# ========= 設定 =========
ONE_TIME = True  # True=一度だけ投稿可 / False=手動なら何度でも投稿可
ITEMS = [
    {"name": "Spotify継続購入", "price": 500},
    {"name": "テスト商品", "price": 1},
]
NOTICE = "このフォームの内容はBOTに送られます。パスワードやその他の個人情報は送らないでください。"
STATE_FILE = Path("panel_state.json")  # 1回投稿フラグ

# --- DMで送る内容（PayPayリンクは含めない） ---
INVITE_LINK = "https://www.spotify.com/jp/family/join/invite/6CxaBa9C8z82y0B/"
ADDRESS = "東京都葛飾区青戸3-27-14"
DM_MESSAGE = (
    "お支払いが正常に完了しました！\n"
    "Spotifyプレミアム ファミリープランの招待リンクと住所になります。\n"
    f"{INVITE_LINK}\n{ADDRESS}"
)

# ========= .env =========
load_dotenv(dotenv_path=Path(__file__).with_name(".env"), override=True)
TOKEN = os.getenv("TOKEN","").strip().strip('"').strip("'")
GUILD_IDS = [int(x) for x in os.getenv("GUILD_IDS","").split(",") if x.strip().isdigit()]
STAFF_CHANNEL_ID = int(os.getenv("STAFF_CHANNEL_ID","0"))

# ========= 状態 =========
def was_panel_sent() -> bool:
    try:
        return STATE_FILE.exists() and json.loads(STATE_FILE.read_text(encoding="utf-8")).get("sent", False)
    except Exception:
        return False

def mark_panel_sent():
    STATE_FILE.write_text(json.dumps({"sent": True}, ensure_ascii=False), encoding="utf-8")

# ========= Bot =========
intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

def make_embed() -> discord.Embed:
    emb = discord.Embed(title="下記ボタンから注文してください！", color=0x00BFFF)
    for it in ITEMS:
        emb.add_field(name=it["name"], value=f"価格: **{it['price']}円**", inline=False)
    emb.set_footer(text="どこでも自販機 | Created by @mliyta")
    return emb

# --- 購入モーダル（ユーザー入力を受け取る） ---
class PurchaseModal(discord.ui.Modal):
    def __init__(self, item_name: str, price: int, staff_channel_id: int):
        super().__init__(title=f"{item_name} 購入画面")
        self.item_name, self.price, self.staff_channel_id = item_name, price, staff_channel_id
        self.qty = discord.ui.TextInput(label="購入個数を入力してください。", default="1", required=True)
        self.paypay_url = discord.ui.TextInput(
            label="PayPayリンクを入力してください。", placeholder="https://pay.paypay.ne.jp/xxxxxxxxxxxx", required=True
        )
        self.paypass = discord.ui.TextInput(
            label="パスワード付きリンクの場合は入力してください。", placeholder="未設定なら空欄でOK", required=False
        )
        self.add_item(self.qty); self.add_item(self.paypay_url); self.add_item(self.paypass)

    async def on_submit(self, interaction: discord.Interaction):
        # 入力チェック
        try:
            q = max(1, int(str(self.qty.value).strip()))
        except Exception:
            await interaction.response.send_message("数量は1以上の整数で入力してください。", ephemeral=True); return
        link = str(self.paypay_url.value).strip()
        if not (link.startswith("https://pay.paypay.ne.jp/") or link.startswith("https://paypay.ne.jp/")):
            await interaction.response.send_message("PayPayリンクの形式が正しくありません。", ephemeral=True); return
        pw = str(self.paypass.value).strip()

        # ---- 金額バリデーション（厳格）----
        total = self.price * q
        required_total = self.price  # “ちょうど商品価格”のみ許可（例：500円商品は500円のみ）
        if total != required_total:
            await interaction.response.send_message(
                f"取引を拒否しました。合計は **{required_total}円** のみ受け付けます（現在: {total}円）。\n"
                f"数量を**1**にして再度お試しください。",
                ephemeral=True
            )
            return

        # ---- 受理：スタッフ通知（送金リンクはスタッフにのみ共有）----
        staff_ch = bot.get_channel(self.staff_channel_id) if self.staff_channel_id else None
        staff_embed = discord.Embed(title="🛒 新規注文（PayPayリンク）", color=0x2ecc71)
        staff_embed.add_field(name="商品", value=self.item_name, inline=True)
        staff_embed.add_field(name="数量", value=q, inline=True)
        staff_embed.add_field(name="単価", value=f"{self.price}円", inline=True)
        staff_embed.add_field(name="合計", value=f"{total}円", inline=True)
        staff_embed.add_field(name="送金リンク", value=link, inline=False)
        if pw: staff_embed.add_field(name="リンクパスワード", value=pw, inline=False)
        staff_embed.set_footer(text=f"User: {interaction.user} • {datetime.now():%Y-%m-%d %H:%M:%S}")
        try:
            if isinstance(staff_ch, discord.TextChannel): await staff_ch.send(embed=staff_embed)
        except Exception: pass

        # ---- DM送付（決済リンクは一切含めない）----
        dm_ok = True
        try:
            await interaction.user.send(DM_MESSAGE)  # ← PayPayリンクは入れていません
        except Exception:
            dm_ok = False

        # ユーザーへ最終案内（テキストのみ / リンク・ボタンなし）
        if dm_ok:
            await interaction.response.send_message(
                "受付完了！DMにご案内をお送りしました。\n"
                "※DMが見当たらない場合は、フレンド外からのDM許可設定を確認してください。",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "受付完了！ただしDM送信に失敗しました。DMを受け取れるよう設定を確認してください。",
                ephemeral=True,
            )

# --- パネルのボタン（Persistent View） ---
class ShopPanelView(discord.ui.View):
    def __init__(self, staff_channel_id: int):
        super().__init__(timeout=None)  # 再起動後も有効
        self.staff_channel_id = staff_channel_id

    @discord.ui.button(label="💳 Spotifyを購入する！", style=discord.ButtonStyle.primary, custom_id="btn_buy_spotify")
    async def buy_spotify(self, interaction: discord.Interaction, _: discord.ui.Button):
        await interaction.response.send_modal(PurchaseModal("Spotify継続購入", 500, self.staff_channel_id))

    @discord.ui.button(label="🧪 テスト商品を購入する！", style=discord.ButtonStyle.success, custom_id="btn_buy_test")
    async def buy_test(self, interaction: discord.Interaction, _: discord.ui.Button):
        await interaction.response.send_modal(PurchaseModal("テスト商品", 1, self.staff_channel_id))

# ---- 手動投稿のみ（自動投稿なし）----
@bot.tree.command(description="パネルをこのチャンネルに投稿（手動のみ）")
async def post_shop_panel(interaction: discord.Interaction):
    if ONE_TIME and was_panel_sent():
        await interaction.response.send_message("このパネルは既に投稿済みです。", ephemeral=True); return
    await interaction.response.send_message(content="1", embed=make_embed(), view=ShopPanelView(STAFF_CHANNEL_ID))
    if ONE_TIME: mark_panel_sent()

# （任意）管理者: リセット
@bot.tree.command(description="(管理者) パネル送信状態をリセット")
@app_commands.checks.has_permissions(manage_guild=True)
async def reset_shop_panel(interaction: discord.Interaction):
    STATE_FILE.unlink(missing_ok=True)
    await interaction.response.send_message("送信状態をリセットしました。", ephemeral=True)

# ---- 起動：ビュー登録のみ。自動送信しない ----
@bot.event
async def on_ready():
    bot.add_view(ShopPanelView(STAFF_CHANNEL_ID))
    if GUILD_IDS:
        for gid in GUILD_IDS:
            guild = discord.Object(id=gid)
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
    else:
        await bot.tree.sync()
    print(f"Logged in as {bot.user} ({bot.user.id})")

if __name__ == "__main__":
    if not TOKEN or TOKEN.count(".") < 2:
        raise SystemExit("ERROR: TOKENが不正です。.env を確認してください。")
    bot.run(TOKEN)
