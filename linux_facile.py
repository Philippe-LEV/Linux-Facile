#!/usr/bin/env python3
# Linux Facile 1.5 - Copyright (c) 2026 Philippe LEVEQUE - Licence MIT
# Créé avec l'aide de Claude AI
"""Linux Facile : installer / désinstaller des applications sans retenir les commandes."""
import json, os, re, shlex, shutil, subprocess, sys, tarfile, tarfile, tempfile, threading, queue
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox, scrolledtext, simpledialog
from pathlib import Path

APPS = Path.home() / "Applications"
MENU = Path.home() / ".local/share/applications"
ICONS = Path.home() / ".local/share/icons"

# gestionnaire : (installer, désinstaller, simuler la désinstallation, actualiser, option "oui")
PM = {
    "apt-get": (["install"], ["remove"], ["-s", "remove"], ["update"], ["-y"]),
    "dnf":     (["install"], ["remove"], ["remove", "--assumeno"], ["makecache"], ["-y"]),
    "pacman":  (["-S", "--needed"], ["-Rs"], ["-Rs", "--print"], ["-Syu"], ["--noconfirm"]),
    "zypper":  (["install"], ["remove"], ["remove", "--dry-run"], ["refresh"], ["-y"]),
}

HISTORY = Path.home() / ".local/share/linux-facile/installes.json"
SYSTEM = re.compile(r"(linux-|grub|shim|systemd|apt$|dpkg|sudo|snapd|gnome-shell|gnome-session|gnome-control|"
                    r"gnome-terminal|ptyxis|nautilus|gdm|network-manager|nvidia|xorg|ubuntu-|python3|libc6|"
                    r"software-properties|update-manager)")
SYSTEM_SNAP = re.compile(r"(core|snapd|bare$|gnome-|gtk-|mesa-|kde|snap-store|firmware-updater|desktop-security)")

ARCHIVES = (".tar.gz", ".tar.xz", ".tgz")

HIDDEN = re.compile(r"(hwloc|hwctl|hwtlc|nmconnectioneditor|networkmanager|promptingclient|systemsettings?)")

def hidden(name):
    return bool(HIDDEN.match(re.sub(r"[ _-]", "", name.lower())))

def capture(*cmd):
    if not shutil.which(cmd[0]):
        return ""
    return subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "LC_ALL": "C.UTF-8"}).stdout

def distro():
    info = {}
    try:
        for line in open("/etc/os-release", encoding="utf-8"):
            key, _, val = line.strip().partition("=")
            info[key] = val.strip('"')
    except OSError:
        pass
    return info.get("PRETTY_NAME", "Linux inconnu")

class App(tk.Tk):
    def __init__(self):
        super().__init__(className="linux-facile")
        try:
            self.icon = tk.PhotoImage(file="/usr/share/icons/hicolor/256x256/apps/linux-facile.png")
            self.iconphoto(True, self.icon)
        except tk.TclError:
            pass
        self.title("Linux Facile 1.5")
        self.geometry("850x560")
        self.pm = next((p for p in PM if shutil.which(p)), None)
        self.q, self.busy, self.buttons, self.page = queue.Queue(), False, [], 0

        top = ttk.Frame(self); top.pack(fill="x", padx=8, pady=5)
        ttk.Label(top, text=distro()).pack(side="left")
        self.pwd = ttk.Entry(top, show="•", width=22); self.pwd.pack(side="right")
        ttk.Label(top, text="Mot de passe sudo : ").pack(side="right")
        foot = ttk.Frame(self); foot.pack(side="bottom", pady=2)
        ttk.Label(foot, text="Linux Facile 1.5 — © 2026 Philippe LEVEQUE — Licence MIT — Avec l'aide de Claude AI").pack(side="left", padx=6)
        ttk.Button(foot, text="À propos", command=lambda: messagebox.showinfo(
            "À propos", "Linux Facile 1.5\n© 2026 Philippe LEVEQUE\n\nLogiciel libre sous licence MIT, "
            "fourni sans aucune garantie.\nCréé avec l'aide de Claude AI.")).pack(side="left")
        self.out = scrolledtext.ScrolledText(self, height=8)
        self.toggle = ttk.Button(self, text="Masquer / afficher la console", command=self.console)
        self.toggle.pack(side="bottom", pady=3)
        side = ttk.Frame(self); side.pack(side="left", fill="y", padx=8)
        body = ttk.Frame(self); body.pack(side="left", fill="both", expand=True, padx=8)
        body.rowconfigure(0, weight=1); body.columnconfigure(0, weight=1)
        self.pages = []
        for i, title in enumerate(["Installation d'un paquet local", "Recherche d'application",
                                   "Installés avec Linux Facile", "Logiciels désinstallables",
                                   "Ligne de commande", "Maintenance"]):
            ttk.Button(side, text=f"{i+1}. {title}", width=30, command=lambda i=i: self.show(i)).pack(pady=2)
            page = ttk.LabelFrame(body, text=title); page.grid(row=0, column=0, sticky="nsew")
            self.pages.append(page)
        local, find, mine, every, line, care = self.pages

        self.column(local, [("📥 Depuis Téléchargements", self.downloads), ("🔌 Depuis une clé USB", self.from_usb),
                            ("Installer un .deb / .rpm / .pkg", self.local), ("Installer une AppImage", self.appimage),
                            ("Installer une archive .tar.gz / .tar.xz", self.archive),
                            ("Créer une icône manuellement", self.make_icon)])

        bar = ttk.Frame(find); bar.pack(fill="x", padx=5, pady=5)
        sources = [x for x, exe in [("Ubuntu/système", self.pm), ("Snap", shutil.which("snap")),
                                    ("Flatpak", shutil.which("flatpak"))] if exe]
        self.source = ttk.Combobox(bar, values=sources, state="readonly", width=16)
        self.source.pack(side="left"); self.source.set(sources[0] if sources else "")
        self.name = ttk.Entry(bar); self.name.pack(side="left", fill="x", expand=True, padx=5)
        self.name.bind("<Return>", lambda e: self.search())
        self.row(find, [("Rechercher", self.search), ("Installer", self.install),
                        ("Actualiser", self.update_lists), ("Activer Flatpak", self.enable_flatpak)])
        self.results = self.table(find)
        self.results.bind("<<TreeviewSelect>>", self.pick)
        self.source.bind("<<ComboboxSelected>>", lambda e: self.results.delete(*self.results.get_children()))

        canvas = tk.Canvas(mine, highlightthickness=0, height=200)
        scroll = ttk.Scrollbar(mine, command=canvas.yview); canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y"); canvas.pack(fill="both", expand=True)
        self.list = ttk.Frame(canvas)
        win = canvas.create_window(0, 0, window=self.list, anchor="nw")
        self.list.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        for key, step in (("<Button-4>", -1), ("<Button-5>", 1)):
            self.bind_all(key, lambda e, s=step: self.page == 2 and canvas.yview_scroll(s, "units"))

        tk.Label(every, text="⚠ Attention : ne désinstallez pas une application sans être sûr de ce que vous faites.\n"
                             "En cas de doute, conservez-la.", fg="#b00020", font=("TkDefaultFont", 10, "bold"),
                 wraplength=520, justify="center").pack(padx=8, pady=6)
        self.row(every, [("Désinstaller la sélection", self.remove_selected)])
        self.all = self.table(every)

        ttk.Label(line, text="N'exécutez qu'une commande dont vous comprenez la provenance.").pack(pady=8)
        self.command = ttk.Entry(line); self.command.pack(fill="x", padx=8)
        self.row(line, [("Exécuter", self.execute), ("Ouvrir dans un terminal", self.in_terminal)])

        self.column(care, [("🔄 Mettre à jour les paquets", self.upgrade), ("⬆ Mettre à jour Linux Facile", self.update_self),
                           ("🧹 Nettoyer les dépendances inutiles", self.clean),
                           ("🗑 Désinstaller Linux Facile", self.uninstall_self)])
        self.show(0)
        self.after(100, self.poll)

    def row(self, parent, items, side="left"):
        f = ttk.Frame(parent); f.pack(padx=5, pady=5)
        for text, cmd in items:
            b = ttk.Button(f, text=text, command=cmd)
            b.pack(side=side, fill="x", padx=3, pady=3)
            self.buttons.append(b)

    def column(self, parent, items):
        self.row(parent, items, side="top")

    def table(self, parent):
        t = ttk.Treeview(parent, columns=("id", "desc"), show="headings", height=8)
        t.heading("id", text="Nom"); t.heading("desc", text="Description / source")
        t.column("id", width=220, stretch=False); t.column("desc", width=300)
        t.pack(fill="both", expand=True, padx=5, pady=5)
        return t

    def console(self):
        if self.out.winfo_ismapped():
            self.out.pack_forget()
        else:
            self.out.pack(side="bottom", fill="x", padx=8, after=self.toggle)

    def show(self, i):
        self.page = i
        self.pages[i].tkraise()
        if i == 2: self.show_history()
        if i == 3: self.show_all()

    def history(self):
        try:
            return json.loads(HISTORY.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def record(self, kind, ident, add=True):
        items = [x for x in self.history() if x != [kind, ident]] + ([[kind, ident]] if add else [])
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        HISTORY.write_text(json.dumps(items), encoding="utf-8")

    def present(self, kind, ident):
        cmd = {"apt": ["dpkg-query", "-W", "-f=${Status}", ident], "snap": ["snap", "list", ident],
               "flatpak": ["flatpak", "info", ident]}[kind]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return r.returncode == 0 and (kind != "apt" or "install ok installed" in r.stdout)

    def install_and_record(self, command, kind, names):
        new = [n for n in names if not self.present(kind, n)]
        def done(code, text):
            for n in new:
                if self.present(kind, n): self.record(kind, n)
            self.log("✘ Échec\n" if code else "✔ Terminé\n")
        self.run(command, done, root=True)

    def show_history(self):
        for w in self.list.winfo_children(): w.destroy()
        items = sorted(self.history(), key=lambda x: x[1].lower())
        if not items:
            ttk.Label(self.list, text="Aucune installation mémorisée.").pack(pady=20)
        for kind, ident in items:
            f = ttk.Frame(self.list); f.pack(fill="x", padx=8, pady=2)
            ttk.Label(f, text=f"{ident}  ({kind})").pack(side="left")
            ttk.Button(f, text="Désinstaller", command=lambda k=kind, n=ident: self.uninstall(k, n)).pack(side="right")

    def protected(self):
        names = set()
        for meta in ("ubuntu-minimal", "ubuntu-standard", "ubuntu-desktop-minimal", "ubuntu-desktop"):
            for l in capture("apt-cache", "depends", meta).splitlines():
                kind, _, pkg = l.strip().lstrip("|").partition(": ")
                if kind == "Depends" or (kind == "Recommends" and meta != "ubuntu-desktop"):
                    names.add(pkg)
        for l in capture("dpkg-query", "-W", "-f=${Package} ${Priority} ${Essential}\n").splitlines():
            p = l.split()
            if "required" in p or "important" in p or "yes" in p:
                names.add(p[0])
        return names

    def show_all(self):
        self.all.delete(*self.all.get_children())
        rows = []
        if self.pm == "apt-get":
            keep = self.protected()
            files = [str(f) for f in Path("/usr/share/applications").glob("*.desktop")
                     if "NoDisplay=true" not in f.read_text(errors="ignore")]
            owners = {l.split(":")[0] for l in capture("dpkg", "-S", *files).splitlines()} if files else set()
            rows += [(p, "apt") for p in owners if p not in keep and not SYSTEM.match(p)]
        for l in capture("snap", "list").splitlines()[1:]:
            if not SYSTEM_SNAP.match(l.split()[0]):
                rows.append((l.split()[0], "snap"))
        rows += [(a, "flatpak") for a in capture("flatpak", "list", "--app", "--columns=application").split()]
        rows += [(f.stem, "appimage") for f in APPS.glob("*.AppImage")]
        rows += [(n, k) for k, n in self.history() if k == "archive"]
        rows += [(n, k) for k, n in self.history() if k == "archive"]
        rows = [r for r in rows if not hidden(r[0])]
        for r in sorted(rows, key=lambda r: r[0].lower()):
            self.all.insert("", "end", values=r)

    def remove_selected(self):
        if sel := self.all.selection():
            ident, kind = self.all.item(sel[0], "values")
            self.uninstall(kind, ident)

    def uninstall(self, kind, ident):
        if self.busy:
            return
        password = simpledialog.askstring("Mot de passe", f"Mot de passe sudo pour désinstaller {ident} :", show="•")
        if not password:
            return
        check = subprocess.run(["sudo", "-k", "-S", "-p", "", "true"], input=password + "\n",
                               capture_output=True, text=True)
        if check.returncode:
            return messagebox.showerror("Erreur", "Mot de passe refusé.")
        self.pwd.delete(0, "end"); self.pwd.insert(0, password)
        def done(code=0, text=""):
            if code:
                return self.log("✘ Échec\n")
            self.record(kind, ident, add=False)
            self.log(f"✔ {ident} désinstallé\n"); self.show(self.page)
        if kind == "archive":
            folder = APPS / ident
            if folder.parent != APPS or ident in ("", ".", ".."):
                return
            if folder.exists():
                shutil.rmtree(folder)
            (MENU / f"facile-{ident}.desktop").unlink(missing_ok=True)
            return done()
        if kind == "appimage":
            for p in [APPS / f"{ident}.AppImage", MENU / f"facile-{ident}.desktop", *ICONS.glob(f"facile-{ident}.*")]:
                p.unlink(missing_ok=True)
            return done()
        if kind == "archive":
            if not messagebox.askyesno("Confirmer", f"Supprimer le dossier {APPS / ident} et tout son contenu ?"):
                return
            shutil.rmtree(APPS / ident, ignore_errors=True)
            (MENU / f"facile-{ident}.desktop").unlink(missing_ok=True)
            return done()
        if kind == "snap":
            return self.sudo(["remove", ident], done, "snap")
        if kind == "flatpak":
            return self.sudo(["uninstall", "-y", "--noninteractive", ident], done, "flatpak")
        if self.pm != "apt-get":
            return messagebox.showinfo("Information", "Désinstallation prévue pour Ubuntu/Debian.")
        def simulated(code, text):
            if code:
                return self.log("✘ Simulation impossible\n")
            gone = [l.split()[1] for l in text.splitlines() if l.startswith("Remv ")]
            keep = self.protected()
            risky = [p for p in gone if p in keep or SYSTEM.match(p) or hidden(p)]
            if risky:
                return messagebox.showwarning("Bloqué", "Cela toucherait au système : " + ", ".join(risky[:15]))
            if messagebox.askyesno("Confirmer", "Seront supprimés : " + ", ".join(gone[:30]) +
                                   (" … (voir la console)" if len(gone) > 30 else "")):
                self.sudo(["remove", "-y", ident], done)
        self.sudo(["-s", "remove", ident], simulated)

    def execute(self):
        text = self.command.get().strip()
        if not text or not messagebox.askyesno("Confirmer", f"Exécuter cette commande ?\n\n{text}"):
            return
        root = text.startswith("sudo ")
        rest = text[5:] if root else text
        words = rest.split()
        if not set(rest) & set(";&|<>$`()'\"\\") and len(words) > 2 and words[1] == "install":
            kind = {"apt": "apt", "apt-get": "apt", "snap": "snap", "flatpak": "flatpak"}.get(words[0])
            names = [w for w in words[2:] if re.fullmatch(r"[A-Za-z0-9][\w.+-]*", w)]
            if kind == "flatpak":
                names = [w for w in names if w.count(".") >= 2]
            if root and kind and names:
                return self.install_and_record(["sh", "-c", rest], kind, names)
        self.run(["sh", "-c", rest], root=root)

    def in_terminal(self):
        text = self.command.get().strip()
        if not text or not messagebox.askyesno("Confirmer", f"Exécuter dans un terminal ?\n\n{text}"):
            return
        cmd = ["bash", "-c", 'eval "$1"; read -rp "Entrée pour fermer"', "bash", text]
        for term, opt in [("gnome-terminal", "--"), ("ptyxis", "--"), ("konsole", "-e"),
                          ("x-terminal-emulator", "-e"), ("xterm", "-e")]:
            if shutil.which(term):
                return subprocess.Popen([term, opt, *cmd])
        messagebox.showerror("Erreur", "Aucun terminal trouvé.")



    def log(self, text):
        self.out.insert("end", text); self.out.see("end")

    def package(self):
        n = self.name.get().strip()
        if not self.pm:
            messagebox.showerror("Erreur", "Distribution non prise en charge.")
        elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", n):
            messagebox.showerror("Erreur", "Entrez un seul nom de paquet (ex. : vlc).")
        else:
            return n

    def sudo(self, args, done=None, tool=None):
        self.run([tool or self.pm, *args], done, root=True)

    def run(self, command, done=None, root=False, quiet=False):
        """Exécute une commande. Le mot de passe reste en mémoire uniquement."""
        if self.busy:
            return
        password = self.pwd.get()
        if root and not password:
            return messagebox.showwarning("Mot de passe", "Entrez votre mot de passe sudo.")
        cmd = ["sudo", "-k", "-S", "-p", "", "env", "DEBIAN_FRONTEND=noninteractive", *command] if root else command
        self.busy = True
        for b in self.buttons: b.state(["disabled"])
        self.log(f"\n$ {'sudo ' if root else ''}{shlex.join(command)}\n")

        def work():
            text, code = "", 1
            try:
                p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, errors="replace",
                                     env={**os.environ, "LC_ALL": "C.UTF-8"})
                p.stdin.write(password + "\n" if root else ""); p.stdin.close()
                for line in p.stdout:
                    text += line
                    if not quiet: self.q.put(("log", line))
                code = p.wait()
            except OSError as e:
                self.q.put(("log", f"{e}\n"))
            self.q.put(("end", (code, text, done)))
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        while not self.q.empty():
            kind, data = self.q.get()
            if kind == "log":
                self.log(data)
                continue
            code, text, done = data
            self.busy = False
            for b in self.buttons: b.state(["!disabled"])
            if done: done(code, text)
            else: self.log("✔ Terminé\n" if code == 0 else f"✘ Échec (code {code})\n")
        self.after(100, self.poll)

    def search(self):
        if not (n := self.package()):
            return
        src = self.source.get()
        cmd = {"Snap": ["snap", "find", n],
               "Flatpak": ["flatpak", "search", "--columns=application,name,description", n]}.get(src)
        if not cmd:
            cmd = {"apt-get": ["apt-cache", "search", n], "dnf": ["dnf", "search", n],
                   "pacman": ["pacman", "-Ss", n], "zypper": ["zypper", "search", n]}[self.pm]
        self.results.delete(*self.results.get_children())

        def show(code, text):
            lines, rows = text.splitlines(), []
            if src == "Snap":
                if lines and lines[0].startswith("Name"):
                    rows = [(c[0], c[-1]) for l in lines[1:] if len(c := l.split(None, 4)) == 5]
            elif src == "Flatpak":
                rows = [(c[0], " — ".join(c[1:])) for l in lines if len(c := l.split("\t")) > 1]
            elif self.pm == "apt-get":
                rows = [(a, d) for a, sep, d in (l.partition(" - ") for l in lines) if sep]
            else:  # autres distributions : résultats bruts dans la console
                return self.log(text)
            rows.sort(key=lambda r: (r[0].lower() != n.lower(), n.lower() not in r[0].lower()))
            for r in rows[:200]:
                self.results.insert("", "end", values=r)
            self.log(f"{len(rows)} résultat(s)\n" if rows else f"Aucun résultat.\n{text[:500]}")
        self.run(cmd, show, quiet=True)

    def pick(self, _):
        if sel := self.results.selection():
            self.name.delete(0, "end")
            self.name.insert(0, self.results.item(sel[0], "values")[0])

    def install(self, classic=False):
        if not (n := self.package()):
            return
        src = self.source.get()
        if src == "Snap":
            def check(code, text):
                if code and not classic and "--classic" in text:
                    if messagebox.askyesno("Snap classique", f"{n} demande un accès complet au système. Continuer ?"):
                        return self.install(classic=True)
                if new and not code: self.record("snap", n)
                self.log("✘ Échec\n" if code else "✔ Terminé\n")
            new = not self.present("snap", n)
            self.sudo(["install", n, *(["--classic"] if classic else [])], check, "snap")
        elif src == "Flatpak":
            self.install_and_record(["flatpak", "install", "-y", "--noninteractive", "flathub", n], "flatpak", [n])
        else:
            i, *_, yes = PM[self.pm]
            if self.pm == "apt-get":
                self.install_and_record([self.pm, *i, *yes, n], "apt", [n])
            else:
                self.sudo([*i, *yes, n])


    def enable_flatpak(self):
        if self.pm != "apt-get":
            return messagebox.showinfo("Flatpak", "Activation automatique prévue pour Ubuntu/Debian.")
        script = ("apt-get install -y flatpak && flatpak remote-add --if-not-exists flathub "
                  "https://flathub.org/repo/flathub.flatpakrepo")
        def done(code, text):
            if code:
                return self.log("✘ Échec\n")
            self.source["values"] = list(dict.fromkeys([*self.source["values"], "Flatpak"]))
            self.log("✔ Flatpak activé. Redémarrez la session pour voir les icônes dans le menu.\n")
        self.run(["sh", "-c", script], done, root=True)

    def update_lists(self):
        if self.pm:  # sur Arch, -Syu met tout le système à jour
            self.sudo([*PM[self.pm][3], *(PM[self.pm][4] if self.pm == "pacman" else [])])


    def apt_confirm(self, args, question, after=None):
        """Simule, demande confirmation, puis exécute."""
        if self.pm != "apt-get":
            return messagebox.showinfo("Information", "Fonction prévue pour Ubuntu/Debian.")
        def done(code, text):
            if code:
                self.log("✘ Échec\n")
            elif after:
                after()
            else:
                self.log("✔ Terminé\n")
        def confirm(code, text):
            if code:
                return self.log("✘ Simulation impossible\n")
            gone = [l.split()[1] for l in text.splitlines() if l.startswith("Remv ")]
            if not gone:
                self.log("Aucun paquet système à supprimer.\n")
                return after() if after else None
            names = ", ".join(gone[:30]) + (" … (liste complète dans la console)" if len(gone) > 30 else "")
            if messagebox.askyesno("Confirmer", f"{question}\n\n{len(gone)} paquet(s) : {names}"):
                self.sudo([*args, "-y"], done)
        self.sudo(["-s", *args], confirm)

    def clean(self):
        def flatpak():
            if shutil.which("flatpak") and messagebox.askyesno("Flatpak", "Supprimer aussi les composants Flatpak inutilisés ?"):
                self.sudo(["uninstall", "--unused", "-y", "--noninteractive"], tool="flatpak")
        self.apt_confirm(["autoremove"], "Supprimer les dépendances inutiles ?", flatpak)

    def uninstall_self(self):
        def close():
            messagebox.showinfo("Linux Facile", "Linux Facile est désinstallé.")
            self.destroy()
        self.apt_confirm(["remove", "--autoremove", "linux-facile"],
                         "Désinstaller Linux Facile et les dépendances inutiles ?", close)

    def upgrade(self):
        if self.pm != "apt-get":
            return messagebox.showinfo("Information", "Fonction prévue pour Ubuntu/Debian.")
        if not self.ask_password():
            return
        def others():
            tools = [t for t in ("snap", "flatpak") if shutil.which(t)]
            if not tools or not messagebox.askyesno("Autres applications", f"Mettre à jour aussi {' et '.join(tools)} ?"):
                return
            def step(code=0, text=""):
                if code:
                    self.log("✘ Échec\n")
                if not tools:
                    return self.log("Mises à jour terminées (voir les messages ci-dessus).\n")
                t = tools.pop(0)
                self.sudo(["refresh"] if t == "snap" else ["update", "-y", "--noninteractive"], step, t)
            step()
        def installed(code, text):
            if code:
                return self.log("✘ Échec de la mise à jour\n")
            self.log("✔ Paquets à jour\n"); others()
        def simulated(code, text):
            if code:
                return self.log("✘ Vérification impossible\n")
            pkgs = [l.split()[1] for l in text.splitlines() if l.startswith("Inst ")]
            if not pkgs:
                self.log("✔ Aucune mise à jour système à installer.\n")
                return others()
            names = ", ".join(pkgs[:30]) + (" …" if len(pkgs) > 30 else "")
            if messagebox.askyesno("Mises à jour", f"Installer {len(pkgs)} paquet(s) ?\n\n{names}"):
                self.sudo(["upgrade", "--with-new-pkgs", "-y"], installed)
        def refreshed(code, text):
            if code:
                return self.log("✘ Actualisation impossible (mot de passe ? connexion ?)\n")
            self.sudo(["-s", "upgrade", "--with-new-pkgs"], simulated)
        self.sudo(["update"], refreshed)

    def update_self(self):
        if self.pm != "apt-get":
            return messagebox.showinfo("Information", "Fonction prévue pour Ubuntu/Debian.")
        def out(*cmd):
            return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
        folder = Path(out("xdg-user-dir", "DOWNLOAD") if shutil.which("xdg-user-dir") else Path.home() / "Downloads")
        current = out("dpkg-query", "-W", "-f=${Version}", "linux-facile") or "0"
        best = filedialog.askopenfilename(title="Choisir la mise à jour de Linux Facile", initialdir=folder,
                                          filetypes=[("Linux Facile", "linux-facile*.deb")])
        if not best:
            return
        if out("dpkg-deb", "-f", best, "Package") != "linux-facile":
            return messagebox.showerror("Erreur", "Ce fichier n'est pas un paquet Linux Facile.")
        version = out("dpkg-deb", "-f", best, "Version")
        if not messagebox.askyesno("Mise à jour", f"Installer la version {version} ?\n{best}\n\n"
                                   "Uniquement si vous connaissez la provenance de ce fichier."):
            return
        def done(code, text):
            if code:
                return self.log("✘ Échec de la mise à jour\n")
            messagebox.showinfo("Linux Facile", "Mise à jour installée. L'application va redémarrer.")
            self.destroy()
            os.execv(sys.executable, [sys.executable, "/usr/bin/linux-facile"])
        self.sudo(["install", "-y", "--reinstall", "--allow-downgrades", str(best)], done)

    def from_usb(self):
        user = os.environ.get("USER", "")
        roots = [Path("/media") / user, Path("/run/media") / user]
        drives = [d for r in roots if user and r.is_dir() for d in r.iterdir() if os.path.ismount(d)]
        if not drives:
            return messagebox.showinfo("Clé USB", "Aucune clé détectée. Branchez-la, ouvrez-la une fois "
                                       "dans le gestionnaire de fichiers, puis réessayez.")
        self.downloads(drives[0] if len(drives) == 1 else drives[0].parent)

    def downloads(self, start=None):
        try:  # dossier réel, quelle que soit la langue du système
            folder = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True).stdout.strip()
        except OSError:
            folder = ""
        f = filedialog.askopenfilename(
            initialdir=start or folder or Path.home() / "Downloads",
            filetypes=[("Installateurs", "*.tar.gz *.tar.xz *.tgz *.deb *.AppImage *.appimage *.flatpak *.flatpakref *.snap *.rpm *.tar.gz *.tgz *.tar.xz *.tar.bz2"),
                       ("Tous les fichiers", "*")])
        if not f:
            return
        if re.search(r"\.(tar\.(gz|xz|bz2)|tgz)$", f, re.I):
            return self.archive(f)
        if f.lower().endswith(ARCHIVES):
            return self.archive(f)
        ext = Path(f).suffix.lower()
        if ext == ".appimage":
            return self.appimage(f)
        if ext in (".deb", ".rpm"):
            return self.local(f)
        if ext not in (".flatpak", ".flatpakref", ".snap"):
            return messagebox.showerror("Erreur", "Type de fichier non pris en charge.")
        tool = "snap" if ext == ".snap" else "flatpak"
        if not shutil.which(tool):
            return messagebox.showerror("Erreur", f"{tool} n'est pas installé.")
        if messagebox.askyesno("Confirmer", f"Installer {f} ?\nUniquement si la source est fiable."
                               + ("\nCe snap ne sera pas vérifié." if tool == "snap" else "")):
            args = ["install", "--dangerous", f] if tool == "snap" else ["install", "-y", "--noninteractive", f]
            before = set(capture("flatpak", "list", "--app", "--columns=application").split())
            def done(code, text):
                if not code:
                    if tool == "snap":
                        self.record("snap", Path(f).name.split("_")[0].removesuffix(".snap"))
                    else:
                        for a in set(capture("flatpak", "list", "--app", "--columns=application").split()) - before:
                            self.record("flatpak", a)
                self.log("✘ Échec\n" if code else "✔ Terminé\n")
            self.sudo(args, done, tool)

    def local(self, f=None):
        ext = {"apt-get": "*.deb", "dnf": "*.rpm", "zypper": "*.rpm", "pacman": "*.pkg.tar.*"}
        if not self.pm:
            return
        f = f or filedialog.askopenfilename(filetypes=[("Paquet", ext[self.pm])])
        if f and messagebox.askyesno("Confirmer", f"Installer {f} ?\nUniquement si la source est fiable."):
            action = ["-U"] if self.pm == "pacman" else ["install"]
            command = [self.pm, *action, *PM[self.pm][4], str(f)]
            if self.pm == "apt-get":
                self.install_and_record(command, "apt", [capture("dpkg-deb", "-f", str(f), "Package").strip()])
            else:
                self.run(command, root=True)

    def archive(self, f=None):
        f = f or filedialog.askopenfilename(filetypes=[("Archive", "*.tar.gz *.tar.xz *.tgz")])
        if not f or not messagebox.askyesno("Confirmer", "Cette archive vient-elle d'une source fiable ?"):
            return
        if not hasattr(tarfile, "data_filter"):
            return messagebox.showerror("Erreur", "Mettez Python à jour pour extraire cette archive sans risque.")
        name = re.sub(r"\.(tar\.(gz|xz)|tgz)$", "", Path(f).name, flags=re.I)
        name = re.sub(r"[^A-Za-z0-9._-]", "-", name).strip(".-") or "application"
        dest = APPS / name
        if dest.exists():
            return messagebox.showerror("Erreur", f"{dest} existe déjà. Désinstallez-le d'abord.")
        APPS.mkdir(exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=APPS) as tmp:
                out = Path(tmp) / "contenu"; out.mkdir()
                with tarfile.open(f) as tar:
                    tar.extractall(out, filter="data")
                content = list(out.iterdir())
                root = content[0] if len(content) == 1 and content[0].is_dir() else out
                if any((root / m).exists() for m in ("configure", "Makefile", "CMakeLists.txt", "meson.build",
                                                     "setup.py", "Cargo.toml", "autogen.sh")):
                    return messagebox.showwarning("Code source", "Cette archive doit être compilée : "
                                                  "elle n'est pas installée. Consultez son fichier README.")
                shutil.move(str(root), str(dest))
        except (OSError, tarfile.TarError) as e:
            return messagebox.showerror("Erreur", f"Extraction impossible : {e}")
        self.record("archive", name)
        self.log(f"✔ Décompressé dans {dest}\n")
        if not messagebox.askyesno("Icône", "Créer une icône dans le menu des applications ?"):
            return
        def runnable(p):
            if not (p.is_file() and os.access(p, os.X_OK)) or ".so" in p.name or "crash" in p.name or "sandbox" in p.name:
                return False
            with open(p, "rb") as h:
                return h.read(4).startswith((b"\x7fELF", b"#!"))
        found = [p for d in ("*", "*/*") for p in dest.glob(d) if runnable(p)]
        base = re.split(r"[-_.]", name)[0].lower()
        match = [p for p in found if p.stem.lower() == base]
        exe = match[0] if len(match) == 1 else found[0] if len(found) == 1 else None
        if not exe:
            exe = filedialog.askopenfilename(title="Choisir le programme à lancer", initialdir=dest)
        if not exe:
            return self.log("Aucune icône créée.\n")
        images = [p for p in [*dest.rglob("*.png"), *dest.rglob("*.svg")] if p.is_file()]
        images.sort(key=lambda p: (base in p.stem.lower() or "icon" in p.stem.lower(), p.stat().st_size), reverse=True)
        self.desktop(name, exe, images[0] if images else "application-x-executable")

    def appimage(self, f=None):
        f = f or filedialog.askopenfilename(filetypes=[("AppImage", "*.AppImage *.appimage")])
        if not f or not messagebox.askyesno("Confirmer", "Cette AppImage vient-elle d'une source fiable ?"):
            return
        name = re.sub(r"[^A-Za-z0-9._-]", "-", Path(f).stem)
        APPS.mkdir(exist_ok=True); ICONS.mkdir(parents=True, exist_ok=True)
        dest = APPS / f"{name}.AppImage"
        if Path(f).resolve() != dest.resolve():
            shutil.copy2(f, dest)
        dest.chmod(0o755)
        icon = "application-x-executable"
        with tempfile.TemporaryDirectory() as tmp:
            try:  # extraction pour récupérer l'icône
                subprocess.run([str(dest), "--appimage-extract"], cwd=tmp, capture_output=True, timeout=120)
                root = Path(tmp) / "squashfs-root"
                for src in [*root.glob("*.svg"), *root.glob("*.png"), root / ".DirIcon"]:
                    if src.is_file():
                        target = ICONS / f"facile-{name}{src.suffix or '.png'}"
                        shutil.copy(src, target); icon = target
                        break
            except (OSError, subprocess.SubprocessError) as e:
                self.log(f"Icône non récupérée : {e}\n")
        self.desktop(name, dest, icon)
        self.record("appimage", name)


    def make_icon(self):
        exe = filedialog.askopenfilename(title="1. Choisir le programme", initialdir="/opt")
        if not exe:
            return
        icon = filedialog.askopenfilename(title="2. Choisir l'image", filetypes=[("Image", "*.png *.svg *.xpm")])
        self.desktop(re.sub(r"[^A-Za-z0-9._-]", "-", Path(exe).stem), exe, icon or "application-x-executable")

# --- Message à la fin d'une installation ---
def announce_command(method):
    def wrapper(self, command, done=None, root=False, quiet=False):
        words = " ".join(command).split()
        installing = (any(w in words for w in ("install", "-U", "-S"))
                      and not any(w in words for w in ("-s", "--print", "--assumeno", "--dry-run", "--reinstall")))
        removing = (any(w in words for w in ("remove", "uninstall", "purge"))
                    and not any(w in words for w in ("-s", "--print", "--assumeno", "--dry-run", "--unused", "linux-facile")))
        def finished(code, text):
            if done:
                done(code, text)
            else:
                self.log("✘ Échec\n" if code else "✔ Terminé\n")
            if removing:
                if code:
                    messagebox.showerror("Linux Facile", "La désinstallation a échoué. Ouvrez la console pour voir pourquoi.")
                else:
                    messagebox.showinfo("Linux Facile", "Désinstallation terminée.")
            elif not code:
                messagebox.showinfo("Linux Facile", "Installation terminée.")
            elif not ("--classic" in text and "--classic" not in words):
                messagebox.showerror("Linux Facile", "L'installation a échoué. Ouvrez la console pour voir pourquoi.")
        return method(self, command, finished if installing or removing else done, root, quiet)
    return wrapper

def announce_file(method):
    def wrapper(self, *args):
        self.recorded = None
        method(self, *args)
        if self.recorded:
            messagebox.showinfo("Linux Facile", f"Installation de {self.recorded} terminée.")
    return wrapper

def remember(method):
    def wrapper(self, kind, ident, add=True):
        method(self, kind, ident, add)
        if add:
            self.recorded = ident
        else:
            self.removed = ident
    return wrapper

def announce_removal(method):
    def wrapper(self, kind, ident):
        self.removed = None
        method(self, kind, ident)
        if kind in ("appimage", "archive") and self.removed:
            messagebox.showinfo("Linux Facile", f"Désinstallation de {ident} terminée.")
    return wrapper

App.uninstall = announce_removal(App.uninstall)
App.run = announce_command(App.run)
App.record = remember(App.record)
App.appimage = announce_file(App.appimage)
App.archive = announce_file(App.archive)

# --- Mise à l'échelle de l'affichage ---
SCALE_FILE = Path.home() / ".config/linux-facile/echelle"
SCALES = ["Automatique", "80 %", "90 %", "100 %", "110 %", "125 %", "150 %", "175 %", "200 %"]

def saved_scale():
    try:
        value = SCALE_FILE.read_text(encoding="utf-8").strip()
        return value if value in SCALES else SCALES[0]
    except OSError:
        return SCALES[0]

def scale_factor(win):
    choice = saved_scale()
    if choice != SCALES[0]:
        return int(choice.split()[0]) / 100
    dpi = 0
    if shutil.which("xrdb"):
        found = re.search(r"Xft\.dpi:\s*([\d.]+)", subprocess.run(["xrdb", "-query"], capture_output=True, text=True).stdout)
        dpi = float(found.group(1)) if found else 0
    by_dpi = (dpi or win.winfo_fpixels("1i")) / 96
    # la densité annoncée est parfois excessive : on la limite selon la taille de l'écran
    short, long = sorted((win.winfo_screenwidth(), win.winfo_screenheight()))
    if short < 650:  # très petit écran
        return 0.8
    # au-delà de 100 % uniquement si l'écran dépasse 1920 x 1080 en proportion
    return min(max(by_dpi, 1), max(1, min(long / 1920, short / 1080)), 3)

def apply_scale(win):
    f = scale_factor(win)
    # les polices Tk sont en pixels sous Linux : il faut les agrandir une par une
    for name in tkfont.names(win):
        font = tkfont.nametofont(name, root=win)
        size = font.cget("size")
        pixels = -size if size < 0 else (size or 9) * 96 / 72
        font.configure(size=-round(pixels * f))
    ttk.Style(win).configure("Treeview", rowheight=tkfont.nametofont("TkDefaultFont", root=win).metrics("linespace") + round(6 * f))

    def widgets(w):
        for child in w.winfo_children():
            yield child
            yield from widgets(child)
    for w in widgets(win):
        if isinstance(w, ttk.Treeview):
            for col in w["columns"]:
                w.column(col, width=round(w.column(col, "width") * f))
        elif isinstance(w, tk.Label):
            if w.cget("wraplength"):
                w.configure(wraplength=round(int(str(w.cget("wraplength"))) * f))
            w.configure(font=("TkDefaultFont", -round(13 * f), "bold"))

    win.update_idletasks()
    width = max(round(850 * f), win.winfo_reqwidth())
    height = max(round(560 * f), win.winfo_reqheight())
    win.geometry(f"{min(width, win.winfo_screenwidth() - 40)}x{min(height, win.winfo_screenheight() - 80)}")

    # réglage manuel dans la section Maintenance
    box = ttk.Frame(win.pages[5]); box.pack(pady=8)
    ttk.Label(box, text="Échelle de l'affichage : ").pack(side="left")
    combo = ttk.Combobox(box, values=SCALES, state="readonly", width=14)
    combo.set(saved_scale()); combo.pack(side="left")

    def change(_):
        SCALE_FILE.parent.mkdir(parents=True, exist_ok=True)
        SCALE_FILE.write_text(combo.get(), encoding="utf-8")
        if win.busy:
            return messagebox.showinfo("Linux Facile", "Le réglage sera appliqué au prochain démarrage.")
        win.destroy()
        os.execv(sys.executable, [sys.executable, os.path.abspath(sys.argv[0])])
    combo.bind("<<ComboboxSelected>>", change)

def scaled(init):
    def wrapper(self, *args):
        init(self, *args)
        apply_scale(self)
    return wrapper

App.__init__ = scaled(App.__init__)

# --- Demande du mot de passe quand le champ est vide ---
def ask_password(self):
    if not self.pwd.get():
        password = simpledialog.askstring("Mot de passe", "Entrez votre mot de passe sudo :", show="•", parent=self)
        if password:
            self.pwd.insert(0, password)
    return bool(self.pwd.get())

def password_first(method):
    def wrapper(self, command, done=None, root=False, quiet=False):
        if root and not self.busy and not self.ask_password():
            return self.log("Opération annulée.\n")
        return method(self, command, done, root, quiet)
    return wrapper

def forget_wrong_password(method):
    def wrapper(self, text):
        method(self, text)
        if re.search(r"incorrect (password|authentication)|authentication failed|sorry, try again", text, re.I):
            self.pwd.delete(0, "end")
            messagebox.showerror("Linux Facile", "Mot de passe refusé.")
    return wrapper

App.ask_password = ask_password
App.run = password_first(App.run)
App.log = forget_wrong_password(App.log)

if __name__ == "__main__":
    App().mainloop()
