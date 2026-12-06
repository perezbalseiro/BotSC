"""Rutas de la aplicación.

DATA_DIR: carpeta de los datos (.env, bot.sqlite3, bot.log, imagen del bot).
  - En BotSC.exe: la carpeta donde está el .exe.
  - Ejecutando desde el código: la carpeta padre de "codigo" (o BOTSC_DATA si se define).
RES_DIR: recursos empaquetados dentro del .exe (icono).
"""
import os
import sys

FROZEN = getattr(sys, "frozen", False)
_CODE_DIR = os.path.dirname(os.path.abspath(__file__))
if os.getenv("BOTSC_DATA"):
    DATA_DIR = os.path.abspath(os.environ["BOTSC_DATA"])
elif FROZEN:
    DATA_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    DATA_DIR = os.path.dirname(_CODE_DIR)
RES_DIR = getattr(sys, "_MEIPASS", _CODE_DIR)
ENV_PATH = os.path.join(DATA_DIR, ".env")
LOG_PATH = os.path.join(DATA_DIR, "bot.log")
