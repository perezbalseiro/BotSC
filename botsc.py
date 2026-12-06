"""BotSC: punto de entrada único.

- Sin argumentos: abre el panel de control.
- Con --bot: ejecuta el bot (lo usa el panel para arrancarlo en segundo plano).
"""
import sys


def main() -> None:
    if "--bot" in sys.argv:
        import logging
        try:
            import bot
            bot.main()
        except Exception:
            logging.getLogger("rsi-bot").exception("El bot se ha detenido por un error")
            sys.exit(1)
    else:
        import panel
        panel.main()


if __name__ == "__main__":
    main()
