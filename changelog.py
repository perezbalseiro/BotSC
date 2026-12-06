"""Historial de cambios de BotSC.

Versión X.Y.Z:
- X (mayor): cambio grande en cómo se usa o se instala la aplicación.
- Y (menor): función nueva.
- Z (parche): corrección o mejora pequeña.

Añade cada cambio nuevo AL PRINCIPIO de la lista y sube VERSION.
"""

VERSION = "2.4.0"

CHANGELOG = [
    ("2.4.0", "06/12/2026", [
        "Código publicado en GitHub (perezbalseiro/BotSC).",
        "Al abrir, BotSC busca versiones nuevas en las Releases de GitHub y ofrece descargarlas e instalarlas.",
        "Nueva opción «Buscar actualizaciones» en el menú y casilla para desactivar la comprobación al abrir.",
        "BotSC.exe se compila automáticamente en GitHub al publicar una versión nueva.",
    ]),
    ("2.3.0", "06/12/2026", [
        "Nueva opción «Changelog» en el menú con el historial de versiones.",
        "Enlace en Configuración que abre la página del bot en el Discord Developer Portal.",
    ]),
    ("2.2.1", "06/12/2026", [
        "El nombre y la imagen del bot salen solo de la Configuración (se quitan los valores fijos de la primera versión).",
        "El nombre se aplica también como apodo del bot en el servidor, visible al momento.",
        "El nombre de usuario se intenta cambiar una sola vez por cada nombre nuevo (Discord limita estos cambios).",
    ]),
    ("2.2.0", "06/12/2026", [
        "Mensaje de bienvenida en el canal general cuando entra alguien al servidor.",
        "Canal y texto de bienvenida editables en Configuración ({usuario}, {nombre}, {servidor}, {miembros}).",
    ]),
    ("2.1.0", "06/12/2026", [
        "La revisión periódica quita el rol de miembro (y los de rango) a quien sale de la organización.",
        "Actualiza el rol por rango cuando cambia el rango en la organización.",
        "Cada cambio de roles queda en el registro.",
        "Protección: si de golpe más de la mitad de los miembros aparecen fuera, no se quita ningún rol (posible fallo de la web de RSI).",
    ]),
    ("2.0.1", "06/12/2026", [
        "Icono del ejecutable con el logo nuevo (fondo transparente).",
        "Script codigo\\compilar.py para regenerar BotSC.exe.",
    ]),
    ("2.0.0", "06/12/2026", [
        "La aplicación pasa a ser un único ejecutable: BotSC.exe (panel + bot).",
        "El código fuente se mueve a la carpeta «codigo» y se eliminan los archivos sobrantes.",
        "El nombre del ejecutable es independiente del nombre del bot en Discord.",
    ]),
    ("1.3.1", "06/12/2026", [
        "Panel sin pestañas: menú con «Configuración» y «Salir».",
        "Registro y lista de usuarios verificados en la pantalla principal.",
    ]),
    ("1.3.0", "06/12/2026", [
        "Panel gráfico: configuración, iniciar/parar, registro en tiempo real y lista de verificados con exportación a CSV.",
    ]),
    ("1.2.1", "06/12/2026", [
        "Los botones de verificación siguen funcionando tras reiniciar el bot.",
        "Registro más limpio (sin avisos de voz) y limpieza de códigos caducados.",
        "Instalación automática de librerías al arrancar.",
    ]),
    ("1.2.0", "06/12/2026", [
        "/verificar abre una ventana que pide el handle de RSI.",
        "Nuevo comando /panel-verificacion: botón fijo «Verificarme con Star Citizen» en un canal.",
    ]),
    ("1.1.0", "06/12/2026", [
        "El bot se pone su nombre e imagen en Discord al arrancar.",
    ]),
    ("1.0.1", "06/12/2026", [
        "Arranque con doble clic y registro en bot.log.",
        "Organización de pruebas ROBALEX configurada.",
    ]),
    ("1.0.0", "06/12/2026", [
        "Primera versión: verificación de la cuenta de RSI con un código en la bio.",
        "Roles de verificado, miembro de la organización, no miembro y por rango.",
        "Comandos /comprobar, /actualizar, /rsi-info y /desvincular.",
        "Revisión periódica de los usuarios verificados.",
    ]),
]


def as_text() -> str:
    lines = []
    for version, date, changes in CHANGELOG:
        lines.append(f"v{version} · {date}")
        lines.extend(f"  • {c}" for c in changes)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
