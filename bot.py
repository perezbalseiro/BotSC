"""Bot de Discord: verificación de cuentas de Star Citizen (RSI) y roles por organización."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import secrets
import string
import sys
from logging.handlers import RotatingFileHandler

import aiohttp
import discord
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv

from changelog import VERSION
from db import DB
from rsi import ProfileNotFound, Profile, RSIClient, RSIError, valid_handle

from appdir import DATA_DIR as BASE_DIR, ENV_PATH, LOG_PATH

os.chdir(BASE_DIR)  # .env, bot.sqlite3, bot.log y la imagen están en la carpeta de datos
load_dotenv(ENV_PATH)
log = logging.getLogger("rsi-bot")
_handlers: list[logging.Handler] = [
    RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
]
if sys.stderr is not None:  # sin consola no hay stderr
    _handlers.append(logging.StreamHandler())
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=_handlers)


class _NoVoiceWarning(logging.Filter):
    """El bot no usa voz: oculta los avisos de PyNaCl/davey."""
    def filter(self, record: logging.LogRecord) -> bool:
        return "voice will NOT be supported" not in record.getMessage()


logging.getLogger("discord.client").addFilter(_NoVoiceWarning())


def env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "si", "sí", "yes")


TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
GUILD_ID = int(os.getenv("GUILD_ID", "0") or 0)
ORG_SID = os.getenv("ORG_SID", "").strip().upper()
ROLE_VERIFIED = os.getenv("ROLE_VERIFIED", "Verificado RSI")
ROLE_ORG_MEMBER = os.getenv("ROLE_ORG_MEMBER", "Miembro de la Org")
ROLE_NOT_ORG = os.getenv("ROLE_NOT_ORG", "").strip()  # opcional, p. ej. "Visitante"
# Opcional: rangos de la org -> rol de Discord. Formato "Rango1=Rol1;Rango2=Rol2"
RANK_ROLES = {
    k.strip().lower(): v.strip()
    for k, v in (p.split("=", 1) for p in os.getenv("RANK_ROLES", "").split(";") if "=" in p)
}
SET_NICKNAME = env_bool("SET_NICKNAME", True)
RECHECK_HOURS = float(os.getenv("RECHECK_HOURS", "24"))
CODE_TTL = int(os.getenv("CODE_TTL_MINUTES", "60")) * 60
DB_PATH = os.getenv("DB_PATH", "bot.sqlite3")
# Nombre e imagen del bot en Discord: salen siempre de la Configuración (.env).
BOT_NAME = os.getenv("BOT_NAME", "").strip()
BOT_AVATAR = os.getenv("BOT_AVATAR", "").strip()
IDENTITY_FILE = os.path.join(BASE_DIR, ".identidad.json")  # lo último que se aplicó en Discord
WELCOME_CHANNEL_ID = int(os.getenv("WELCOME_CHANNEL_ID", "0") or 0)
WELCOME_MESSAGE = os.getenv(
    "WELCOME_MESSAGE",
    "¡Bienvenido/a {usuario} a {servidor}! o7\\nPara acceder a todo, vincula tu cuenta de Star Citizen con /verificar.",
).replace("\\n", "\n")

db = DB(DB_PATH)
intents = discord.Intents.default()
intents.members = True  # necesario para la revisión periódica


def new_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "SCV-" + "".join(secrets.choice(alphabet) for _ in range(8))


def org_status(profile: Profile) -> tuple[bool, str]:
    """(está en la org, rango)."""
    for org in profile.orgs:
        if org.sid == ORG_SID:
            return True, org.rank
    return False, ""


async def org_status_full(profile: Profile) -> tuple[bool, str]:
    """Organización según el perfil; si no aparece, mira la lista pública de miembros."""
    in_org, rank = org_status(profile)
    if not in_org and ORG_SID:
        in_org, rank = await bot.rsi.find_in_org_member_list(ORG_SID, profile.handle)
    return in_org, rank


def find_role(guild: discord.Guild, name_or_id: str) -> discord.Role | None:
    if not name_or_id:
        return None
    if name_or_id.isdigit():
        return guild.get_role(int(name_or_id))
    return discord.utils.get(guild.roles, name=name_or_id)


async def apply_roles(member: discord.Member, handle: str, in_org: bool, rank: str) -> list[str]:
    """Pone y quita roles según el estado. Devuelve avisos para mostrar."""
    guild = member.guild
    warnings: list[str] = []
    add, remove = [], []

    def want(role_name: str, on: bool):
        if not role_name:
            return
        role = find_role(guild, role_name)
        if role is None:
            warnings.append(f"No encuentro el rol «{role_name}» en el servidor.")
            return
        (add if on else remove).append(role)

    want(ROLE_VERIFIED, True)
    want(ROLE_ORG_MEMBER, in_org)
    want(ROLE_NOT_ORG, not in_org)
    for rank_name, role_name in RANK_ROLES.items():
        want(role_name, in_org and rank.lower() == rank_name)

    try:
        to_add = [r for r in add if r not in member.roles]
        to_remove = [r for r in remove if r in member.roles]
        if to_add:
            await member.add_roles(*to_add, reason=f"Verificación RSI: {handle}")
        if to_remove:
            await member.remove_roles(*to_remove, reason=f"Verificación RSI: {handle}")
        if to_add or to_remove:
            log.info("Roles de %s (%s): %s", member, handle, ", ".join(
                [f"+{r.name}" for r in to_add] + [f"-{r.name}" for r in to_remove]))
    except discord.Forbidden:
        warnings.append("No tengo permiso para gestionar esos roles (mi rol debe estar por encima).")

    if SET_NICKNAME and member.display_name != handle and member != guild.owner:
        try:
            await member.edit(nick=handle[:32], reason="Verificación RSI")
        except discord.Forbidden:
            pass
    return warnings


async def remove_all_roles(member: discord.Member) -> None:
    names = [ROLE_VERIFIED, ROLE_ORG_MEMBER, ROLE_NOT_ORG, *RANK_ROLES.values()]
    roles = [r for r in (find_role(member.guild, n) for n in names) if r and r in member.roles]
    if roles:
        await member.remove_roles(*roles, reason="Desvinculado de RSI")


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.http_session: aiohttp.ClientSession | None = None
        self.rsi: RSIClient | None = None

    async def setup_hook(self):
        self.http_session = aiohttp.ClientSession()
        self.rsi = RSIClient(self.http_session)
        if GUILD_ID:
            guild = discord.Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        # Botones persistentes: siguen funcionando tras reiniciar el bot
        self.add_view(VerifyPanel())
        self.add_view(CheckView())
        db.purge_pending(CODE_TTL)
        if RECHECK_HOURS > 0:
            recheck_loop.change_interval(hours=RECHECK_HOURS)
            recheck_loop.start()

    async def close(self):
        if self.http_session:
            await self.http_session.close()
        await super().close()


bot = Bot()


async def run_check(interaction: discord.Interaction) -> None:
    """Comprueba el código pendiente del usuario y le asigna roles."""
    await interaction.response.defer(ephemeral=True, thinking=True)
    user = interaction.user
    pending = db.get_pending(user.id, CODE_TTL)
    if not pending:
        await interaction.followup.send(
            "No tienes una verificación en curso (o el código caducó). Usa `/verificar`.", ephemeral=True)
        return
    try:
        profile = await bot.rsi.fetch_profile(pending["handle"])
    except ProfileNotFound:
        await interaction.followup.send(
            f"No encuentro el perfil **{pending['handle']}** en RSI. Revisa el handle.", ephemeral=True)
        return
    except RSIError as e:
        log.warning("Error RSI: %s", e)
        await interaction.followup.send("No he podido consultar la web de RSI. Prueba en unos minutos.", ephemeral=True)
        return

    code = pending["code"]
    if code not in profile.bio and code not in profile.page_text:
        await interaction.followup.send(
            f"No veo el código `{code}` en la bio de **{profile.handle}**. "
            "Guarda el perfil en RSI, espera un minuto y vuelve a probar.", ephemeral=True)
        return

    owner = db.owner_of_handle(profile.handle)
    if owner and owner != user.id:
        await interaction.followup.send(
            "Esa cuenta de RSI ya está vinculada a otro usuario de Discord. Habla con un moderador.", ephemeral=True)
        return

    in_org, rank = await org_status_full(profile)
    db.save_verified(user.id, profile.handle, in_org, rank, str(user))
    log.info("Verificado: %s como %s (org %s: %s)", user, profile.handle, ORG_SID or "-", "sí" if in_org else "no")
    db.delete_pending(user.id)

    warnings = []
    if isinstance(user, discord.Member):
        warnings = await apply_roles(user, profile.handle, in_org, rank)

    msg = f"✅ Verificado como **{profile.handle}**."
    if ORG_SID:
        msg += f"\nOrganización {ORG_SID}: {'miembro' + (f' ({rank})' if rank else '') if in_org else 'no miembro'}."
    msg += "\nYa puedes quitar el código de tu bio."
    if warnings:
        msg += "\n⚠️ " + "\n⚠️ ".join(warnings)
    await interaction.followup.send(msg, ephemeral=True)


class CheckView(discord.ui.View):
    """Botón "comprobar". Es persistente: sigue funcionando aunque se reinicie el bot."""
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Ya lo he puesto, comprobar", style=discord.ButtonStyle.success,
                       custom_id="rsi-verify:check")
    async def check(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await run_check(interaction)


async def start_verification(interaction: discord.Interaction, handle: str) -> None:
    handle = handle.strip()
    if not valid_handle(handle):
        await interaction.response.send_message(
            "Ese handle no parece válido. Es el nombre que sale en la URL de tu perfil: "
            "robertsspaceindustries.com/citizens/**TuHandle**", ephemeral=True)
        return
    code = new_code()
    db.set_pending(interaction.user.id, handle, code)
    await interaction.response.send_message(
        f"1. Entra en https://robertsspaceindustries.com/account/profile\n"
        f"2. Pega este código en tu **Short Bio**: `{code}`\n"
        f"3. Guarda y pulsa el botón de abajo.\n"
        f"El código caduca en {CODE_TTL // 60} minutos.",
        view=CheckView(), ephemeral=True)


class HandleModal(discord.ui.Modal, title="Verificación de Star Citizen"):
    handle = discord.ui.TextInput(
        label="Tu Handle de RSI",
        placeholder="El que sale en robertsspaceindustries.com/citizens/...",
        min_length=3, max_length=60,
    )

    async def on_submit(self, interaction: discord.Interaction):
        await start_verification(interaction, str(self.handle.value))


class VerifyPanel(discord.ui.View):
    """Botón fijo para un canal de bienvenida/verificación. Sigue funcionando tras reiniciar el bot."""
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Verificarme con Star Citizen", style=discord.ButtonStyle.primary,
                       custom_id="rsi-verify:open")
    async def open(self, interaction: discord.Interaction, _button: discord.ui.Button):
        await interaction.response.send_modal(HandleModal())


@bot.tree.command(name="verificar", description="Vincula tu cuenta de Star Citizen (RSI)")
async def verificar(interaction: discord.Interaction):
    await interaction.response.send_modal(HandleModal())


@bot.tree.command(name="panel-verificacion", description="(Mods) Publica en este canal el botón de verificación")
@app_commands.default_permissions(manage_roles=True)
async def panel_verificacion(interaction: discord.Interaction):
    await interaction.channel.send(
        "**Verificación de Star Citizen**\n"
        "Pulsa el botón para vincular tu cuenta de RSI y recibir tus roles.",
        view=VerifyPanel())
    await interaction.response.send_message("Panel publicado.", ephemeral=True)


@bot.tree.command(name="comprobar", description="Comprueba el código en tu bio de RSI")
async def comprobar(interaction: discord.Interaction):
    await run_check(interaction)


@bot.tree.command(name="actualizar", description="Vuelve a comprobar tu organización en RSI")
async def actualizar(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    row = db.get_verified(interaction.user.id)
    if not row:
        await interaction.followup.send("Aún no estás verificado. Usa `/verificar`.", ephemeral=True)
        return
    try:
        in_org, rank = await refresh_member(interaction.user, row["handle"])
    except RSIError:
        await interaction.followup.send("No he podido consultar RSI ahora mismo.", ephemeral=True)
        return
    await interaction.followup.send(
        f"Actualizado: {'miembro de ' + ORG_SID if in_org else 'no miembro de ' + ORG_SID}"
        f"{f' ({rank})' if rank else ''}.", ephemeral=True)


@bot.tree.command(name="rsi-info", description="(Mods) Muestra la cuenta RSI de un usuario")
@app_commands.default_permissions(manage_roles=True)
async def rsi_info(interaction: discord.Interaction, usuario: discord.Member):
    row = db.get_verified(usuario.id)
    if not row:
        await interaction.response.send_message(f"{usuario.mention} no está verificado.", ephemeral=True)
        return
    await interaction.response.send_message(
        f"{usuario.mention} → https://robertsspaceindustries.com/citizens/{row['handle']}\n"
        f"En la org: {'sí' if row['in_org'] else 'no'} {row['org_rank']}", ephemeral=True)


@bot.tree.command(name="desvincular", description="(Mods) Quita la verificación RSI de un usuario")
@app_commands.default_permissions(manage_roles=True)
async def desvincular(interaction: discord.Interaction, usuario: discord.Member):
    db.delete_verified(usuario.id)
    db.delete_pending(usuario.id)
    await remove_all_roles(usuario)
    await interaction.response.send_message(f"{usuario.mention} desvinculado.", ephemeral=True)


async def refresh_member(member: discord.abc.User, handle: str) -> tuple[bool, str]:
    """Revisa a un usuario en RSI y actualiza sus roles (usado por /actualizar)."""
    profile = await bot.rsi.fetch_profile(handle)
    in_org, rank = await org_status_full(profile)
    db.save_verified(member.id, profile.handle, in_org, rank, str(member))
    if isinstance(member, discord.Member):
        await apply_roles(member, profile.handle, in_org, rank)
    return in_org, rank


def describe_change(was_in: bool, old_rank: str, now_in: bool, rank: str) -> str:
    if was_in and not now_in:
        return f"ha salido de {ORG_SID}"
    if now_in and not was_in:
        return f"ha entrado en {ORG_SID}" + (f" ({rank})" if rank else "")
    if now_in and (old_rank or "").lower() != (rank or "").lower():
        return f"cambia de rango: {old_rank or '?'} → {rank or '?'}"
    return ""


@tasks.loop(hours=24)
async def recheck_loop():
    """Revisa periódicamente a los verificados: quita el rol de miembro a quien
    haya salido de la org y actualiza los roles por rango."""
    await bot.wait_until_ready()
    rows = db.all_verified()
    if not rows:
        return
    log.info("Revisión periódica de %d usuarios verificados…", len(rows))
    results = []  # (member, handle, was_in, old_rank, now_in, rank)
    for row in rows:
        member = next((m for g in bot.guilds if (m := g.get_member(row["discord_id"]))), None)
        if member is None:
            continue
        try:
            profile = await bot.rsi.fetch_profile(row["handle"])
            now_in, rank = await org_status_full(profile)
            results.append((member, profile.handle, bool(row["in_org"]), row["org_rank"], now_in, rank))
        except ProfileNotFound:
            log.warning("El perfil de RSI %s ya no existe (usuario %s)", row["handle"], member)
        except RSIError as e:
            log.warning("No se pudo revisar %s: %s", row["handle"], e)
        await asyncio.sleep(3)  # no saturar la web de RSI

    # Protección: si de golpe "sale" más de la mitad de la org, lo más probable es que
    # RSI haya cambiado su web o falle; en ese caso no se quita el rol a nadie.
    was_members = sum(1 for r in results if r[2])
    leaving = sum(1 for r in results if r[2] and not r[4])
    suspicious = was_members >= 4 and leaving > was_members / 2
    if suspicious:
        log.warning("Revisión: %d de %d miembros aparecen fuera de %s a la vez. Parece un fallo de la web "
                    "de RSI, así que no se quita el rol de miembro a nadie en esta revisión.",
                    leaving, was_members, ORG_SID)

    changes = 0
    for member, handle, was_in, old_rank, now_in, rank in results:
        if suspicious and was_in and not now_in:
            now_in, rank = was_in, old_rank
        change = describe_change(was_in, old_rank, now_in, rank)
        if change:
            changes += 1
            log.info("%s (%s) %s", member, handle, change)
        db.save_verified(member.id, handle, now_in, rank, str(member))
        await apply_roles(member, handle, now_in, rank)
    log.info("Revisión terminada: %d revisados, %d cambios.", len(results), changes)


def _load_identity() -> dict:
    try:
        with open(IDENTITY_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    old = os.path.join(BASE_DIR, ".avatar_hash")  # versión anterior
    try:
        with open(old) as f:
            return {"avatar_hash": f.read().strip()}
    except OSError:
        return {}


def _save_identity(state: dict) -> None:
    with open(IDENTITY_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)
    try:
        os.remove(os.path.join(BASE_DIR, ".avatar_hash"))
    except OSError:
        pass


async def set_server_nick(guild: discord.Guild) -> None:
    """El nombre que se ve en el servidor: el apodo del bot. Se cambia al momento."""
    me = guild.me
    if not BOT_NAME or me is None or me.display_name == BOT_NAME:
        return
    try:
        await me.edit(nick=None if me.name == BOT_NAME else BOT_NAME[:32])
        log.info("Nombre del bot en %s: %s", guild.name, BOT_NAME)
    except discord.HTTPException as e:
        log.warning("No pude cambiar mi apodo en %s (necesito permiso 'Cambiar apodo'): %s", guild.name, e)


async def apply_identity() -> None:
    """Aplica en Discord el nombre y la imagen de la Configuración, solo si han cambiado."""
    state = _load_identity()
    changed = False

    if BOT_NAME:
        # 1) Apodo en cada servidor: es lo que ven los usuarios y no tiene límite estricto.
        for guild in bot.guilds:
            await set_server_nick(guild)
        # 2) Nombre de usuario del bot: Discord solo deja cambiarlo un par de veces por hora,
        #    así que se intenta una sola vez por cada nombre nuevo.
        if bot.user.name != BOT_NAME and state.get("name") != BOT_NAME:
            try:
                await bot.user.edit(username=BOT_NAME)
                log.info("Nombre de usuario del bot cambiado a %s", BOT_NAME)
                state["name"] = BOT_NAME
                changed = True
            except discord.HTTPException as e:
                log.warning("Discord no deja cambiar ahora el nombre de usuario (límite de cambios); "
                            "se reintentará en el próximo arranque. En el servidor ya se ve como %s. (%s)",
                            BOT_NAME, e)

    if BOT_AVATAR:
        path = BOT_AVATAR if os.path.isabs(BOT_AVATAR) else os.path.join(BASE_DIR, BOT_AVATAR)
        if not os.path.isfile(path):
            log.warning("No encuentro la imagen del bot: %s (cámbiala en Configuración)", path)
        else:
            with open(path, "rb") as f:
                data = f.read()
            digest = hashlib.sha256(data).hexdigest()
            if state.get("avatar_hash") != digest:
                try:
                    await bot.user.edit(avatar=data)
                    state["avatar_hash"] = digest
                    changed = True
                    log.info("Imagen del bot actualizada desde %s", BOT_AVATAR)
                except (discord.HTTPException, ValueError) as e:
                    log.warning("No se pudo cambiar la imagen (Discord limita los cambios, "
                                "se reintentará en el próximo arranque): %s", e)

    if changed or not os.path.exists(IDENTITY_FILE):
        _save_identity(state)


@bot.event
async def on_guild_join(guild: discord.Guild):
    await set_server_nick(guild)


def format_welcome(template: str, member: discord.Member) -> str:
    values = {
        "usuario": member.mention,
        "nombre": member.display_name,
        "servidor": member.guild.name,
        "miembros": str(member.guild.member_count or ""),
    }
    out = template
    for key, val in values.items():
        out = out.replace("{" + key + "}", val)
    return out


@bot.event
async def on_member_join(member: discord.Member):
    """Saluda a los nuevos miembros en el canal de bienvenida."""
    if not WELCOME_CHANNEL_ID or member.bot:
        return
    channel = member.guild.get_channel(WELCOME_CHANNEL_ID)
    if channel is None:
        log.warning("No encuentro el canal de bienvenida %s en %s", WELCOME_CHANNEL_ID, member.guild.name)
        return
    try:
        await channel.send(format_welcome(WELCOME_MESSAGE, member)[:2000],
                           allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False))
        log.info("Bienvenida enviada a %s en #%s", member, channel.name)
    except discord.HTTPException as e:
        log.warning("No pude enviar la bienvenida en #%s (¿tengo permiso para escribir?): %s", channel.name, e)


@bot.event
async def on_ready():
    log.info("Conectado como %s (BotSC v%s)", bot.user, VERSION)
    await apply_identity()
    if not ORG_SID:
        log.warning("ORG_SID vacío: no se comprobará la organización.")


def main() -> None:
    if not TOKEN:
        log.error("Falta el token del bot. Ponlo en Configuración.")
        sys.exit(1)
    try:
        bot.run(TOKEN, log_handler=None)  # usamos nuestro propio log (bot.log)
    except discord.LoginFailure:
        log.error("Discord rechaza el token. Revisa el token en Configuración.")
        sys.exit(1)


if __name__ == "__main__":
    main()
