"""Panel de control de BotSC (bot de verificación RSI).

Desde aquí puedes:
- configurar el token y el resto de parámetros (se guardan en .env),
- iniciar y parar el bot,
- ver el registro en tiempo real,
- consultar los usuarios verificados.
"""
from __future__ import annotations

import csv
import datetime as dt
import os
import sqlite3
import threading
import subprocess
import sys
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

from changelog import VERSION, as_text as changelog_text
import updater
from appdir import DATA_DIR as BASE_DIR, ENV_PATH, FROZEN, LOG_PATH, RES_DIR

DEFAULT_WELCOME = ("¡Bienvenido/a {usuario} a {servidor}! o7\\n"
                   "Para acceder a todo, vincula tu cuenta de Star Citizen con /verificar.")

# (clave, etiqueta, tipo, valor por defecto, ayuda)
FIELDS = [
    ("DISCORD_TOKEN", "Token del bot", "secret", "", "Developer Portal de Discord → Bot → Reset Token"),
    ("BOT_NAME", "Nombre del bot en Discord", "text", "", "Vacío = no cambiarlo"),
    ("BOT_AVATAR", "Imagen del bot en Discord", "file", "", "Vacío = no cambiarla"),
    ("ORG_SID", "SID de la organización", "text", "", "Lo que sale en la URL /orgs/XXXX"),
    ("ROLE_VERIFIED", "Rol de verificado", "text", "Verificado RSI", "Nombre exacto o ID del rol"),
    ("ROLE_ORG_MEMBER", "Rol de miembro de la org", "text", "Miembro de la Org", ""),
    ("ROLE_NOT_ORG", "Rol de no miembro", "text", "Visitante", "Vacío = no dar ningún rol"),
    ("RANK_ROLES", "Roles por rango", "text", "", "Rango=Rol;Rango2=Rol2 (opcional)"),
    ("SET_NICKNAME", "Poner el handle de RSI como apodo", "bool", "true", ""),
    ("RECHECK_HOURS", "Revisar a todos cada (horas)", "text", "24", "0 = nunca"),
    ("CODE_TTL_MINUTES", "Caducidad del código (minutos)", "text", "60", ""),
    ("GUILD_ID", "ID del servidor", "text", "", "Opcional"),
    ("WELCOME_CHANNEL_ID", "Canal de bienvenida (ID)", "text", "", "Vacío = no saludar"),
    ("WELCOME_MESSAGE", "Mensaje de bienvenida", "multiline", DEFAULT_WELCOME,
     "{usuario} = mención, {nombre} = nombre,\n{servidor} = servidor, {miembros} = nº de miembros"),
    ("PANEL_AUTOSTART", "Iniciar el bot al abrir este panel", "bool", "false", ""),
    ("UPDATE_CHECK", "Buscar actualizaciones al abrir", "bool", "true", "En las Releases de GitHub"),
]


# ----------------------------------------------------------------- .env

def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                    quote, val = val[0], val[1:-1]
                    if quote == '"':
                        val = val.replace('\\"', '"')
                values[key.strip()] = val
    return values


def write_env(values: dict[str, str]) -> None:
    """Actualiza .env conservando comentarios y claves desconocidas."""
    lines: list[str] = []
    done: set[str] = set()
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            lines = f.read().splitlines()

    def fmt(key: str, val: str) -> str:
        if any(c in val for c in "#\"'") or val != val.strip():
            val = '"' + val.replace('"', '\\"') + '"'
        return f"{key}={val}"

    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if key in values:
            out.append(fmt(key, values[key]))
            done.add(key)
        else:
            out.append(line)
    for key, val in values.items():
        if key not in done:
            out.append(fmt(key, val))
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def developer_portal_url(token: str) -> str:
    """Página del bot en el Developer Portal. El ID de la aplicación va codificado
    en la primera parte del token; si no se puede leer, abre la lista de aplicaciones."""
    base = "https://discord.com/developers/applications"
    try:
        import base64
        part = token.strip().split(".")[0]
        app_id = base64.b64decode(part + "=" * (-len(part) % 4)).decode("ascii")
        if app_id.isdigit():
            return f"{base}/{app_id}/bot"
    except Exception:
        pass
    return base


def bot_command() -> list[str]:
    """Orden para arrancar el bot en segundo plano."""
    if FROZEN:  # BotSC.exe se llama a sí mismo en modo bot
        return [sys.executable, "--bot"]
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        candidate = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(candidate):
            exe = candidate
    return [exe, os.path.join(os.path.dirname(os.path.abspath(__file__)), "botsc.py"), "--bot"]


# ----------------------------------------------------------------- app

class TextVar:
    """Cuadro de texto de varias líneas que se guarda en .env en una sola línea (\\n)."""
    def __init__(self, widget: tk.Text):
        self.widget = widget

    def get(self) -> str:
        return self.widget.get("1.0", "end-1c").strip().replace("\r", "").replace("\n", "\\n")

    def set(self, value: str) -> None:
        self.widget.delete("1.0", "end")
        self.widget.insert("1.0", value.replace("\\n", "\n"))


class Panel(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"BotSC v{VERSION} · Panel de control")
        try:
            self.iconbitmap(os.path.join(RES_DIR, "BotSC.ico"))
        except tk.TclError:
            pass
        self.geometry("1000x620")
        self.minsize(700, 450)
        self.proc: subprocess.Popen | None = None
        self.log_pos = 0
        self.log_buf = b""
        self.vars: dict[str, tk.Variable] = {}

        self.config_win: tk.Toplevel | None = None

        menubar = tk.Menu(self)
        menubar.add_command(label="Configuración", command=self.open_config)
        menubar.add_command(label="Changelog", command=self.open_changelog)
        menubar.add_command(label="Buscar actualizaciones", command=lambda: self.check_updates(manual=True))
        menubar.add_command(label="Salir", command=self.on_close)
        self.config(menu=menubar)

        self._build_toolbar()
        panes = ttk.PanedWindow(self, orient="vertical")
        panes.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.log_tab = ttk.LabelFrame(panes, text="Registro", padding=4)
        self.users_tab = ttk.LabelFrame(panes, text="Usuarios verificados", padding=4)
        panes.add(self.log_tab, weight=3)
        panes.add(self.users_tab, weight=2)
        self._build_log()
        self._build_users()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(200, self._poll)
        self.load_users()
        env = read_env()
        if not env.get("DISCORD_TOKEN"):
            self.after(300, self.open_config)
        elif env.get("PANEL_AUTOSTART", "").lower() in ("1", "true", "si", "sí", "yes"):
            self.start_bot()
        if FROZEN and env.get("UPDATE_CHECK", "true").lower() in ("1", "true", "si", "sí", "yes"):
            self.after(1500, self.check_updates)

    # --- barra superior
    def _build_toolbar(self):
        bar = ttk.Frame(self, padding=8)
        bar.pack(fill="x")
        self.btn_start = ttk.Button(bar, text="▶ Iniciar", command=self.start_bot)
        self.btn_stop = ttk.Button(bar, text="■ Parar", command=self.stop_bot, state="disabled")
        self.btn_start.pack(side="left")
        self.btn_stop.pack(side="left", padx=6)
        self.status = tk.StringVar(value="● Detenido")
        self.status_lbl = tk.Label(bar, textvariable=self.status, fg="#b00020", font=("Segoe UI", 10, "bold"))
        self.status_lbl.pack(side="left", padx=12)

    # --- registro
    def _build_log(self):
        frame = self.log_tab
        self.log = tk.Text(frame, wrap="word", state="disabled", bg="#1e1e1e", fg="#dcdcdc",
                           insertbackground="white", font=("Consolas", 10))
        sb = ttk.Scrollbar(frame, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.tag_configure("warn", foreground="#e5c07b")
        self.log.tag_configure("error", foreground="#ff6b6b")
        self.log.tag_configure("ok", foreground="#98c379")
        bottom = ttk.Frame(frame)
        bottom.pack(side="bottom", fill="x")
        ttk.Button(bottom, text="Limpiar", command=self.clear_log).pack(side="right", padx=4, pady=4)
        ttk.Button(bottom, text="Abrir bot.log", command=lambda: self._open(LOG_PATH)).pack(side="right", pady=4)
        sb.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)

    def append_log(self, line: str):
        tag = ""
        if " ERROR " in line or "Traceback" in line or "Error" in line[:20]:
            tag = "error"
        elif " WARNING " in line:
            tag = "warn"
        elif "Conectado como" in line or "Verificado" in line:
            tag = "ok"
        at_end = self.log.yview()[1] > 0.98
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n", tag)
        if int(self.log.index("end-1c").split(".")[0]) > 5000:
            self.log.delete("1.0", "1000.0")
        self.log.configure(state="disabled")
        if at_end:
            self.log.see("end")

    def clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    # --- usuarios
    def _build_users(self):
        frame = self.users_tab
        top = ttk.Frame(frame, padding=(0, 6))
        top.pack(fill="x")
        ttk.Label(top, text="Buscar:").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *_: self.load_users())
        ttk.Entry(top, textvariable=self.search, width=30).pack(side="left", padx=6)
        ttk.Button(top, text="Actualizar", command=self.load_users).pack(side="left")
        ttk.Button(top, text="Exportar CSV", command=self.export_csv).pack(side="right")
        ttk.Button(top, text="Abrir perfil RSI", command=self.open_profile).pack(side="right", padx=6)
        self.count = tk.StringVar()
        ttk.Label(top, textvariable=self.count).pack(side="left", padx=12)

        cols = ("discord", "handle", "org", "rango", "verificado", "revisado", "id")
        heads = ("Usuario Discord", "Handle RSI", "En la org", "Rango", "Verificado", "Última revisión", "ID Discord")
        widths = (170, 150, 70, 110, 130, 130, 150)
        self.tree = ttk.Treeview(frame, columns=cols, show="headings")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h, command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self.open_profile())
        ttk.Label(frame, text="Doble clic abre el perfil en RSI. Para quitar a alguien usa /desvincular en Discord.",
                  foreground="#666").pack(side="bottom", anchor="w", pady=4)
        self._sort = ("verificado", True)

    def _db_path(self) -> str:
        p = read_env().get("DB_PATH", "bot.sqlite3") or "bot.sqlite3"
        return p if os.path.isabs(p) else os.path.join(BASE_DIR, p)

    def load_users(self):
        self.tree.delete(*self.tree.get_children())
        path = self._db_path()
        rows = []
        if os.path.exists(path):
            try:
                con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
                con.row_factory = sqlite3.Row
                rows = con.execute("SELECT * FROM verified").fetchall()
                con.close()
            except sqlite3.Error as e:
                self.count.set(f"No se pudo leer la base de datos: {e}")
                return
        q = self.search.get().strip().lower()
        fmt = lambda ts: dt.datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M") if ts else ""
        data = []
        for r in rows:
            name = r["discord_name"] if "discord_name" in r.keys() else ""
            item = (name, r["handle"], "Sí" if r["in_org"] else "No", r["org_rank"],
                    fmt(r["verified_at"]), fmt(r["checked_at"]), str(r["discord_id"]))
            if q and not any(q in str(v).lower() for v in item):
                continue
            data.append((item, r["verified_at"], r["checked_at"]))
        col, desc = self._sort
        idx = {"discord": 0, "handle": 1, "org": 2, "rango": 3, "id": 6}
        if col == "verificado":
            data.sort(key=lambda d: d[1], reverse=desc)
        elif col == "revisado":
            data.sort(key=lambda d: d[2], reverse=desc)
        else:
            data.sort(key=lambda d: str(d[0][idx[col]]).lower(), reverse=desc)
        for item, *_ in data:
            self.tree.insert("", "end", values=item)
        in_org = sum(1 for item, *_ in data if item[2] == "Sí")
        self.count.set(f"{len(data)} verificados · {in_org} en la org")

    def sort_by(self, col):
        prev, desc = self._sort
        self._sort = (col, not desc if prev == col else False)
        self.load_users()

    def open_profile(self):
        sel = self.tree.selection()
        if sel:
            handle = self.tree.item(sel[0], "values")[1]
            webbrowser.open(f"https://robertsspaceindustries.com/citizens/{handle}")

    def export_csv(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="verificados.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([self.tree.heading(c)["text"] for c in self.tree["columns"]])
            for iid in self.tree.get_children():
                w.writerow(self.tree.item(iid, "values"))
        messagebox.showinfo("Exportado", f"Guardado en:\n{path}")

    # --- configuración
    # --- actualizaciones
    def check_updates(self, manual: bool = False):
        """Consulta GitHub en segundo plano para no bloquear la ventana."""
        if not FROZEN:
            if manual:
                messagebox.showinfo("Actualizaciones", "La actualización automática solo funciona en BotSC.exe.")
            return

        def work():
            try:
                info = updater.latest_release()
                err = None
            except updater.UpdateError as e:
                info, err = None, str(e)
            self.after(0, lambda: self._updates_result(info, err, manual))

        threading.Thread(target=work, daemon=True).start()

    def _updates_result(self, info, err, manual):
        if err:
            self.append_log(f"── No se pudo comprobar si hay actualizaciones: {err} ──")
            if manual:
                messagebox.showwarning("Actualizaciones", f"No se pudo comprobar:\n{err}")
            return
        if not info or not updater.is_newer(info["version"], VERSION):
            if manual:
                messagebox.showinfo("Actualizaciones", f"Ya tienes la última versión (v{VERSION}).")
            return
        notes = info["notes"][:1200] or "(sin notas)"
        if not messagebox.askyesno(
                "Nueva versión disponible",
                f"Hay una versión nueva: v{info['version']} (tienes v{VERSION}).\n\n{notes}\n\n"
                "¿Descargarla e instalarla ahora? El bot se parará y el panel se reiniciará solo."):
            return
        self.stop_bot()
        self.status.set("● Descargando actualización…")
        self.status_lbl.configure(fg="#0b62c4")
        new_exe = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "BotSC.new.exe")

        def progress(done, total):
            if total:
                self.after(0, lambda: self.status.set(f"● Descargando actualización… {done * 100 // total}%"))

        def work():
            try:
                updater.download(info["url"], new_exe, progress)
                self.after(0, lambda: self._install_update(new_exe))
            except updater.UpdateError as e:
                msg = str(e)
                self.after(0, lambda: (messagebox.showerror("Actualización", msg), self._set_running(False)))

        threading.Thread(target=work, daemon=True).start()

    def _install_update(self, new_exe: str):
        try:
            updater.install_and_restart(new_exe)
        except OSError as e:
            messagebox.showerror("Actualización", f"No se pudo instalar: {e}")
            self._set_running(False)
            return
        self.destroy()

    def open_changelog(self):
        """Historial de versiones."""
        win = tk.Toplevel(self)
        win.title(f"Changelog · BotSC v{VERSION}")
        win.transient(self)
        win.geometry("700x480")
        text = tk.Text(win, wrap="word", font=("Segoe UI", 10), padx=12, pady=10)
        sb = ttk.Scrollbar(win, command=text.yview)
        text.configure(yscrollcommand=sb.set)
        text.tag_configure("ver", font=("Segoe UI", 11, "bold"), spacing1=8)
        for line in changelog_text().splitlines():
            text.insert("end", line + "\n", "ver" if line.startswith("v") else "")
        text.configure(state="disabled")
        ttk.Button(win, text="Cerrar", command=win.destroy).pack(side="bottom", pady=6)
        sb.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        win.bind("<Escape>", lambda _e: win.destroy())

    def open_config(self):
        """Ventana de configuración (se guarda en .env)."""
        if self.config_win and self.config_win.winfo_exists():
            self.config_win.lift()
            return
        win = self.config_win = tk.Toplevel(self)
        win.title("Configuración")
        win.transient(self)
        win.resizable(True, False)
        self.vars = {}
        outer = ttk.Frame(win, padding=12)
        outer.pack(fill="both", expand=True)
        for row, (key, label, kind, default, help_) in enumerate(FIELDS):
            ttk.Label(outer, text=label).grid(row=row, column=0, sticky="w", pady=3, padx=(0, 8))
            if kind == "bool":
                var = tk.BooleanVar()
                ttk.Checkbutton(outer, variable=var).grid(row=row, column=1, sticky="w")
            elif kind == "multiline":
                text = tk.Text(outer, width=40, height=4, wrap="word", font=("Segoe UI", 9))
                text.grid(row=row, column=1, sticky="we", pady=3)
                var = TextVar(text)
            else:
                var = tk.StringVar()
                entry = ttk.Entry(outer, textvariable=var, width=40, show="•" if kind == "secret" else "")
                entry.grid(row=row, column=1, sticky="we", pady=3)
                if kind == "secret":
                    ttk.Button(outer, text="Mostrar", width=8,
                               command=lambda e=entry: e.configure(show="" if e.cget("show") else "•")
                               ).grid(row=row, column=2, padx=4)
                elif kind == "file":
                    ttk.Button(outer, text="Elegir…", width=8,
                               command=lambda v=var: self.pick_file(v)).grid(row=row, column=2, padx=4)
            self.vars[key] = var
            if help_:
                ttk.Label(outer, text=help_, foreground="#666").grid(row=row, column=3, sticky="w", padx=6)
        outer.columnconfigure(1, weight=1)
        link = tk.Label(outer, text="Abrir la configuración del bot en Discord Developer Portal",
                        fg="#0b62c4", cursor="hand2", font=("Segoe UI", 9, "underline"))
        link.grid(row=len(FIELDS), column=0, columnspan=4, sticky="w", pady=(10, 0))
        link.bind("<Button-1>", lambda _e: webbrowser.open(developer_portal_url(self.vars["DISCORD_TOKEN"].get())))
        btns = ttk.Frame(outer)
        btns.grid(row=len(FIELDS) + 1, column=0, columnspan=4, sticky="we", pady=(14, 0))
        ttk.Label(btns, text="Los cambios se aplican al reiniciar el bot.", foreground="#666").pack(side="left")
        ttk.Button(btns, text="Cancelar", command=win.destroy).pack(side="right")
        ttk.Button(btns, text="Guardar", command=self.save_config).pack(side="right", padx=6)
        win.bind("<Escape>", lambda _e: win.destroy())
        self.load_config()
        win.update_idletasks()  # centrar sobre la ventana principal
        x = self.winfo_rootx() + max(0, (self.winfo_width() - win.winfo_reqwidth()) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - win.winfo_reqheight()) // 3)
        win.geometry(f"+{x}+{y}")
        win.grab_set()

    def pick_file(self, var: tk.StringVar):
        path = filedialog.askopenfilename(initialdir=BASE_DIR,
                                          filetypes=[("Imágenes", "*.jpg *.jpeg *.png *.gif"), ("Todos", "*.*")])
        if path:
            try:
                rel = os.path.relpath(path, BASE_DIR)
                path = rel if not rel.startswith("..") else path
            except ValueError:  # otra unidad en Windows
                pass
            var.set(path)

    def load_config(self):
        env = read_env()
        for key, _label, kind, default, _h in FIELDS:
            val = env.get(key, default)
            if kind == "bool":
                self.vars[key].set(val.strip().lower() in ("1", "true", "si", "sí", "yes"))
            else:
                self.vars[key].set(val)

    def save_config(self):
        values = {}
        for key, _label, kind, _d, _h in FIELDS:
            v = self.vars[key].get()
            values[key] = ("true" if v else "false") if kind == "bool" else str(v).strip()
        for key in ("RECHECK_HOURS", "CODE_TTL_MINUTES"):
            try:
                float(values[key] or "0")
            except ValueError:
                messagebox.showerror("Valor no válido", f"«{values[key]}» no es un número.")
                return
        if values["GUILD_ID"] and not values["GUILD_ID"].isdigit():
            messagebox.showerror("Valor no válido", "El ID del servidor solo lleva números.")
            return
        if values["WELCOME_CHANNEL_ID"] and not values["WELCOME_CHANNEL_ID"].isdigit():
            messagebox.showerror("Valor no válido", "El ID del canal de bienvenida solo lleva números.")
            return
        values["ORG_SID"] = values["ORG_SID"].upper()
        write_env(values)
        if self.config_win:
            self.config_win.destroy()
        msg = "Configuración guardada."
        if self.proc:
            msg += "\n¿Reiniciar el bot ahora para aplicarla?"
            if messagebox.askyesno("Guardado", msg):
                self.stop_bot()
                self.after(1500, self.start_bot)
        else:
            messagebox.showinfo("Guardado", msg)

    # --- control del bot
    def start_bot(self):
        if self.proc:
            return
        if not read_env().get("DISCORD_TOKEN"):
            messagebox.showwarning("Falta el token", "Pon el token del bot en Configuración y guarda.")
            self.open_config()
            return
        # El bot escribe en bot.log; el panel va leyendo lo nuevo de ese archivo.
        self.log_pos = os.path.getsize(LOG_PATH) if os.path.exists(LOG_PATH) else 0
        self.log_buf = b""
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            self.proc = subprocess.Popen(
                bot_command(), cwd=BASE_DIR, creationflags=flags,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError as e:
            messagebox.showerror("No se pudo iniciar", str(e))
            self.proc = None
            return
        self.append_log("── Iniciando bot ──")
        self._set_running(True)

    def _read_log(self):
        """Muestra las líneas nuevas de bot.log."""
        try:
            size = os.path.getsize(LOG_PATH)
        except OSError:
            return
        if size < self.log_pos:  # el log ha rotado
            self.log_pos, self.log_buf = 0, b""
        if size == self.log_pos:
            return
        with open(LOG_PATH, "rb") as f:
            f.seek(self.log_pos)
            data = f.read()
        self.log_pos += len(data)
        *lines, self.log_buf = (self.log_buf + data).split(b"\n")
        refresh = False
        for raw in lines:
            line = raw.decode("utf-8", "replace").rstrip("\r")
            self.append_log(line)
            refresh |= "Verificado" in line
        if refresh:
            self.load_users()

    def stop_bot(self):
        if not self.proc:
            return
        self.append_log("── Parando bot ──")
        if os.name == "nt":  # BotSC.exe crea un subproceso: se para el árbol entero
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                           creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True)
        else:
            self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def _set_running(self, running: bool):
        self.btn_start.configure(state="disabled" if running else "normal")
        self.btn_stop.configure(state="normal" if running else "disabled")
        self.status.set("● En marcha" if running else "● Detenido")
        self.status_lbl.configure(fg="#1b7f3b" if running else "#b00020")

    def _poll(self):
        if self.proc:
            self._read_log()
            code = self.proc.poll()
            if code is not None:
                self._read_log()
                self.append_log(f"── Bot detenido (código {code}) ──")
                self.proc = None
                self._set_running(False)
                self.load_users()
        self.after(300, self._poll)

    @staticmethod
    def _open(path: str):
        if os.path.exists(path):
            os.startfile(path) if os.name == "nt" else webbrowser.open(path)

    def on_close(self):
        """Salir: para el bot y cierra la aplicación."""
        self.stop_bot()
        self.destroy()


def main() -> None:
    if os.name == "nt":  # que Windows muestre el icono propio en la barra de tareas
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BotSC.Panel")
        except Exception:
            pass
    Panel().mainloop()


if __name__ == "__main__":
    main()
