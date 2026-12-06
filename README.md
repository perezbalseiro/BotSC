# BotSC: bot de verificación RSI (Star Citizen) para Discord

**Descarga:** baja `BotSC.exe` de la [última Release](https://github.com/perezbalseiro/BotSC/releases/latest), ponlo en una carpeta propia y ábrelo. La primera vez se abre la Configuración para que pongas el token de tu bot. BotSC avisa solo cuando hay una versión nueva y se actualiza con un clic.

Al arrancar, el bot se pone en Discord el nombre y la imagen que tengas en Configuración, solo si han cambiado. El nombre se aplica como apodo en tu servidor (se ve al momento) y también como nombre de usuario, que Discord solo deja cambiar un par de veces por hora (si falla, se reintenta en el siguiente arranque).

Vincula cada usuario de Discord con su cuenta de robertsspaceindustries.com y le da roles según:
- si ha demostrado que la cuenta es suya (código en la bio), y
- si pertenece a tu organización de RSI (y opcionalmente según su rango en ella).

## Cómo funciona para el usuario
1. Escribe `/verificar` (o pulsa el botón **Verificarme con Star Citizen** del canal de verificación). Se abre una ventanita donde pone su Handle de RSI y el bot le da un código tipo `SCV-AB12CD34` (solo lo ve él).
2. Lo pega en su **Short Bio** en https://robertsspaceindustries.com/account/profile y guarda.
3. Pulsa el botón "Ya lo he puesto" (o `/comprobar`). El bot lee su perfil público, ve el código y le asigna:
   - rol **Verificado RSI**,
   - rol **Miembro de la Org** si su perfil muestra tu organización (SID), o **Visitante** si no,
   - roles por rango si configuras `RANK_ROLES`,
   - y le cambia el apodo a su handle (desactivable).
4. Después puede borrar el código de la bio.

**Bienvenida:** cuando entra alguien al servidor, el bot le saluda en el canal de bienvenida configurado (Configuración → Canal de bienvenida y Mensaje de bienvenida). En el mensaje puedes usar {usuario} (mención), {nombre}, {servidor} y {miembros}. El bot necesita permiso para escribir en ese canal.

Para poner el botón fijo en un canal (p. ej. #verificación), un moderador escribe `/panel-verificacion` en ese canal.

Otros comandos: `/actualizar` (vuelve a mirar su org), `/rsi-info @usuario` y `/desvincular @usuario` (solo moderadores con "Gestionar roles").
Cada `RECHECK_HOURS` horas (y al arrancar) el bot revisa a todos los verificados: a quien haya salido de la org le quita el rol de miembro (y los de rango) y le da el de no miembro; a quien haya cambiado de rango le actualiza el rol de rango. Cada cambio queda en el registro. Si de golpe más de la mitad de los miembros aparecen fuera de la org, se considera un fallo de la web de RSI y no se quita ningún rol en esa revisión.

## Puesta en marcha
1. Crea la aplicación y el bot en https://discord.com/developers/applications
   - Pestaña *Bot*: copia el token y activa **Server Members Intent**.
   - *OAuth2 → URL Generator*: scopes `bot` y `applications.commands`; permisos **Manage Roles** y **Manage Nicknames**. Abre la URL e invítalo a tu servidor.
2. En tu servidor crea los roles (p. ej. "Verificado RSI", "Miembro de la Org", "Visitante") y **coloca el rol del bot por encima** de ellos.
3. Descarga y abre **BotSC.exe**. Desde el panel:
   - Menú **Configuración**: token, nombre e imagen del bot en Discord, organización, roles, etc. Se guarda en `.env`; los cambios se aplican al reiniciar el bot.
   - Menú **Changelog**: historial de versiones con fecha.
   - Menú **Buscar actualizaciones**: comprueba si hay una versión nueva en GitHub (también se hace sola al abrir).
   - Menú **Salir**: para el bot y cierra el panel.
   - Botones **Iniciar / Parar** el bot.
   - **Registro:** lo que hace el bot en tiempo real (también queda en `bot.log`).
   - **Usuarios verificados:** lista con buscador; doble clic abre su perfil de RSI y se puede exportar a CSV (Excel).
   Para que arranque solo al encender el PC: activa "Iniciar el bot al abrir este panel", pulsa Win+R, escribe `shell:startup` y pon ahí un acceso directo a `BotSC.exe`.

## Carpeta del bot
- `BotSC.exe` la aplicación (panel + bot en un solo archivo)
- `.env` tu configuración (contiene el token: no lo compartas)
- `bot.sqlite3` usuarios verificados (haz copia de seguridad)
- `bot.log` registro; `.identidad.json` recuerda el nombre e imagen ya aplicados en Discord

Ninguno de estos archivos se sube nunca al repositorio (ver `.gitignore`).

## Desarrollo
Con Python 3.10+:
- Probar sin compilar: `python botsc.py` (usa los datos de la carpeta de arriba, o la que indique la variable `BOTSC_DATA`).
- Generar el .exe: `python compilar.py` (genera el icono desde `logo.png` y deja `BotSC.exe` en la carpeta de arriba; `--dist CARPETA` para elegir otra).

## Publicar una versión nueva
1. Añade los cambios al principio de `changelog.py` y sube `VERSION` (mayor = cambio grande de uso o instalación, menor = función nueva, parche = corrección).
2. Sube los cambios a `main`.
3. En GitHub, pestaña **Actions → Release BotSC.exe → Run workflow** (o sube una etiqueta `vX.Y.Z`). GitHub compila `BotSC.exe` en Windows y crea la Release con las notas del changelog. Los BotSC instalados la detectan al abrirse.

## Archivos del código
- `botsc.py` punto de entrada (sin argumentos abre el panel; con `--bot` ejecuta el bot)
- `panel.py` panel de control (Tkinter)
- `bot.py` comandos, roles y revisión periódica
- `rsi.py` lectura de perfiles y organizaciones de RSI
- `db.py` almacenamiento (SQLite)
- `appdir.py` rutas de datos
- `changelog.py` versión actual e historial de cambios (añadir cada cambio arriba y subir VERSION)
- `updater.py` busca e instala versiones nuevas desde las Releases de GitHub
- `compilar.py` genera BotSC.exe
- `.github/workflows/release.yml` compila y publica la Release al crear una etiqueta vX.Y.Z
- `logo.png` logo del ejecutable; `BotSC.ico` se genera a partir de él

## Limitaciones a tener en cuenta
- RSI no tiene API pública oficial: el bot lee el HTML público del perfil. Si RSI cambia la web, hay que ajustar `rsi.py`.
- Si un usuario oculta su organización ("hidden"/"redacted") en RSI, el bot no puede verla. Como segundo intento busca su handle en la lista pública de miembros de la org, pero los miembros ocultos tampoco salen ahí.
- Un handle de RSI solo puede estar vinculado a una cuenta de Discord.
- La base de datos es un archivo SQLite (`bot.sqlite3`); haz copia de seguridad si lo alojas en un servidor.
