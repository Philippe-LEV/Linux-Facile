#!/usr/bin/env python3
# Linux Facile 2.2 - Copyright (c) 2026 Philippe LEVEQUE - Licence MIT
# Créé avec l'aide de Claude AI
import json, os, re, shlex, shutil, subprocess, sys, tarfile, tempfile, threading, urllib.request
from pathlib import Path
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib

VERSION = "2.2"
RELEASES = "https://github.com/Philippe-LEV/Linux-Facile/releases/"
HOME = Path.home()
APPS, MENU, ICONS = HOME / "Applications", HOME / ".local/share/applications", HOME / ".local/share/icons"
HISTORY = HOME / ".local/share/linux-facile/installes.json"
SYSTEM = re.compile(r"(linux-|grub|shim|systemd|apt$|dpkg|sudo|snapd|gnome-shell|gnome-session|gnome-control|"
                    r"gnome-terminal|ptyxis|nautilus|gdm|network-?manager|nm-connection|nvidia|xorg|ubuntu-|python3|"
                    r"libc6|software-properties|update-manager|hwloc|hwctl|prompting-client|systemsettings)")
SYSTEM_SNAP = re.compile(r"(core|snapd|bare$|gnome-|gtk-|mesa-|kde|snap-store|firmware-updater|desktop-security|"
                         r"hwctl|prompting-client)")

NO_AUTO = HOME / ".config/linux-facile/sans-verification"

def set_auto_check(enabled):
    if enabled:
        NO_AUTO.unlink(missing_ok=True)
    else:
        NO_AUTO.parent.mkdir(parents=True, exist_ok=True)
        NO_AUTO.touch()

# Clé publique de Philippe LEVEQUE : seules les mises à jour signées avec sa clé privée sont installées
PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAjd8ih4b/b4l+4V5LmVFZ
VJvKJkbZo4AnVOwgk8oY/JRU865s1LZuqyBMKkIiwn+V1fMTwg2hRy+/fYdEmAKV
1u/M+UBE90nBgZAszK3HwyKpOw8NsFlrP5/UyI8dHtGpFyx1XJloEO/ETdnS9xv1
8+HObCORaDJ3CObBismtJRs3vKnnYx/gG/qsYMkoFlRPvk8EhtWw+wa6O4zOGPx7
k7D6yZNuNz7LP3LwDoWNiKYiHQ6/EX7to01fEydGlEW4ebx2txMq+U7FvQB530Mn
xt/t/II3QklSx5EHNXuw0M7eEpONJJQuhyb2dEcMKzchRyy8UZAz7XPisgzr1gGD
f8Pec+IamiF7ndAMeL/GmDkeNqi4pO4giDNZcURFAxdnCDJ8+bsjOPGey1fEdXYX
1RHyry8/ZbsjO1IRFVOG281KI974gQEGZd7tKKKRHPYfsl1fjfcUpTY5EKhgw8Pv
ENyYaZeWJfWWCoUTPZ1xLdVeTITGFshUYQSOmF8/O++bAgMBAAE=
-----END PUBLIC KEY-----
"""

def signed(path, signature):
    with tempfile.NamedTemporaryFile("w", suffix=".pem") as key:
        key.write(PUBLIC_KEY); key.flush()
        return subprocess.run(["openssl", "dgst", "-sha256", "-verify", key.name, "-signature", str(signature),
                               str(path)], capture_output=True).returncode == 0

def capture(*cmd):
    if not shutil.which(cmd[0]):
        return ""
    return subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "LC_ALL": "C.UTF-8"}).stdout

def history():
    try:
        return json.loads(HISTORY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []

def record(kind, ident, add=True):
    items = [x for x in history() if x != [kind, ident]] + ([[kind, ident]] if add else [])
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(items), encoding="utf-8")

def present(kind, ident):
    if kind == "apt":
        return "install ok installed" in capture("dpkg-query", "-W", "-f=${Status}", ident)
    cmd = ["snap", "list", ident] if kind == "snap" else ["flatpak", "info", ident]
    return bool(shutil.which(cmd[0])) and subprocess.run(cmd, capture_output=True).returncode == 0

def flatpaks():
    return set(capture("flatpak", "list", "--app", "--columns=application").split())

class Win(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Linux Facile")
        self.set_default_size(760, 600)
        self.set_icon_name("linux-facile")
        self.busy, self.password = False, ""
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=8); self.add(main)
        self.status = Gtk.Label(label="Prêt", xalign=0, wrap=True); main.add(self.status)
        self.bar = Gtk.ProgressBar(show_text=True, no_show_all=True); main.add(self.bar)
        self.tabs = Gtk.Notebook(tab_pos=Gtk.PositionType.LEFT); main.pack_start(self.tabs, True, True, 0)

        box = self.page("Installation locale")
        self.buttons(box, [("Depuis Téléchargements", self.downloads), ("Depuis une clé USB", self.usb),
                           ("Choisir un fichier (.deb, AppImage, archive…)", lambda: self.pick_file(HOME)),
                           ("Créer une icône manuellement", self.manual_icon)])

        box = self.page("Recherche")
        row = Gtk.Box(spacing=6); box.add(row)
        self.source = Gtk.ComboBoxText()
        for name in ["APT"] + [n for n in ("Snap", "Flatpak") if shutil.which(n.lower())]:
            self.source.append_text(name)
        self.source.set_active(0); row.add(self.source)
        self.name = Gtk.Entry(placeholder_text="Nom de l'application"); row.pack_start(self.name, True, True, 0)
        self.name.connect("activate", lambda *_: self.search())
        self.buttons(box, [("Rechercher", self.search), ("Installer", self.install),
                           ("Actualiser les listes", lambda: self.run(["apt-get", "update"], root=True)),
                           ("Activer Flatpak", self.enable_flatpak)], horizontal=True)
        self.results = self.table(box, ["Nom", "Description"])
        self.results.get_selection().connect("changed", self.selected)

        self.mine = self.page("Installés avec Linux Facile")

        box = self.page("Désinstallables")
        warn = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        warn.set_markup('<span foreground="#c01c28"><b>⚠ Ne désinstallez pas une application sans être sûr de ce que '
                        "vous faites.\nEn cas de doute, conservez-la.</b></span>")
        box.add(warn)
        self.all = self.table(box, ["Nom", "Source"])
        self.buttons(box, [("Désinstaller la sélection", self.remove_selected)])

        box = self.page("Ligne de commande")
        box.add(Gtk.Label(label="N'exécutez qu'une commande dont vous comprenez la provenance.", xalign=0, wrap=True))
        self.command = Gtk.Entry(placeholder_text="sudo apt install …"); box.add(self.command)
        self.buttons(box, [("Exécuter", self.execute), ("Ouvrir dans un terminal", self.terminal)])

        box = self.page("Maintenance")
        self.buttons(box, [("Mettre à jour les paquets", self.upgrade), ("Nettoyer les dépendances inutiles", self.clean),
                           ("Rechercher une nouvelle version", lambda: self.check_update(True)),
                           ("Désinstaller Linux Facile", self.uninstall_self), ("À propos", self.about)])
        auto = Gtk.CheckButton(label="Rechercher les mises à jour au lancement")
        auto.set_active(not NO_AUTO.exists())
        auto.connect("toggled", lambda w: set_auto_check(w.get_active()))
        box.add(auto)

        expander = Gtk.Expander(label="Console"); main.add(expander)
        scroll = Gtk.ScrolledWindow(min_content_height=140); expander.add(scroll)
        self.console = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        scroll.add(self.console)
        self.tabs.connect("switch-page", lambda t, p, n: GLib.idle_add(self.refresh, n))
        self.show_all()
        if not NO_AUTO.exists():
            GLib.timeout_add(1500, lambda: self.check_update() and False)

    # --- outils d'interface ---
    def page(self, title):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        scroll = Gtk.ScrolledWindow(); scroll.add(box)
        self.tabs.append_page(scroll, Gtk.Label(label=title, xalign=0, margin_top=4, margin_bottom=4))
        return box

    def buttons(self, box, items, horizontal=False):
        if horizontal:
            row = Gtk.Box(spacing=6); box.add(row); box = row
        for text, action in items:
            b = Gtk.Button(label=text); b.connect("clicked", lambda _, a=action: a()); box.add(b)

    def table(self, box, titles):
        view = Gtk.TreeView(model=Gtk.ListStore(str, str))
        for i, title in enumerate(titles):
            view.append_column(Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=i))
        scroll = Gtk.ScrolledWindow(min_content_height=220, shadow_type=Gtk.ShadowType.IN); scroll.add(view)
        box.pack_start(scroll, True, True, 0)
        return view

    def dialog(self, text, kind=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.OK):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=kind, buttons=buttons, text=text)
        answer = d.run(); d.destroy()
        return answer == Gtk.ResponseType.OK

    def confirm(self, text):
        return self.dialog(text, Gtk.MessageType.QUESTION, Gtk.ButtonsType.OK_CANCEL)

    def error(self, text):
        self.dialog(text, Gtk.MessageType.ERROR)

    def chooser(self, title, folder):
        d = Gtk.FileChooserDialog(title=title, transient_for=self, action=Gtk.FileChooserAction.OPEN)
        d.add_buttons("Annuler", Gtk.ResponseType.CANCEL, "Ouvrir", Gtk.ResponseType.OK)
        d.set_current_folder(str(folder))
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        return path

    def log(self, text):
        buf = self.console.get_buffer(); buf.insert(buf.get_end_iter(), text)
        self.console.scroll_to_iter(buf.get_end_iter(), 0, False, 0, 0)

    def ask_password(self, again=False):
        if self.password and not again:
            return True
        d = Gtk.Dialog(title="Mot de passe", transient_for=self, modal=True)
        d.add_buttons("Annuler", Gtk.ResponseType.CANCEL, "Valider", Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.OK)
        entry = Gtk.Entry(visibility=False, activates_default=True, margin=12)
        d.get_content_area().add(Gtk.Label(label="Entrez votre mot de passe sudo :", margin=12))
        d.get_content_area().add(entry); d.show_all()
        value = entry.get_text() if d.run() == Gtk.ResponseType.OK else ""
        d.destroy()
        if not value:
            return False
        if subprocess.run(["sudo", "-k", "-S", "-p", "", "true"], input=value + "\n", text=True,
                          capture_output=True).returncode:
            self.error("Mot de passe refusé.")
            return False
        self.password = value
        return True

    # --- exécution des commandes ---
    def run(self, cmd, done=None, root=False, quiet=False):
        if self.busy:
            return self.dialog("Une opération est déjà en cours.")
        if root and not self.ask_password():
            return
        words = " ".join(cmd).split()
        dry = any(w in words for w in ("-s", "--assumeno"))
        action = None if dry or quiet or "--unused" in words or "autoremove" in words else \
            "Désinstallation" if {"remove", "uninstall", "purge"} & set(words) else \
            "Installation" if "install" in words else None
        full = ["sudo", "-k", "-S", "-p", "", "env", "DEBIAN_FRONTEND=noninteractive", *cmd] if root else cmd
        self.busy = True
        self.status.set_text("Opération en cours…"); self.bar.set_text(""); self.bar.show()
        self.log(f"\n$ {'sudo ' if root else ''}{shlex.join(cmd)}\n")
        pulse = GLib.timeout_add(150, lambda: self.bar.pulse() or True)

        def finish(code, text):
            GLib.source_remove(pulse); self.bar.hide(); self.busy = False
            self.status.set_text("Échec (voir la console)" if code else "Terminé")
            if done:
                done(code, text)
            if action and not (code and "--classic" in text and "--classic" not in words):
                if code:
                    self.error(f"{action} : échec. Ouvrez la console pour voir pourquoi.")
                else:
                    self.dialog(f"{action} terminée.")

        def work():
            text, code = "", 1
            try:
                p = subprocess.Popen(full, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, errors="replace", env={**os.environ, "LC_ALL": "C.UTF-8"})
                p.stdin.write(self.password + "\n" if root else ""); p.stdin.close()
                for line in p.stdout:
                    text += line
                    if not quiet:
                        GLib.idle_add(self.log, line)
                code = p.wait()
            except OSError as e:
                GLib.idle_add(self.log, f"{e}\n")
            GLib.idle_add(finish, code, text)
        threading.Thread(target=work, daemon=True).start()

    def install_record(self, cmd, kind, ident):
        new = not present(kind, ident)
        def done(code, text):
            if new and present(kind, ident):
                record(kind, ident)
            elif kind == "snap" and "--classic" in text and "--classic" not in cmd:
                if self.confirm("Ce snap demande un accès complet au système. Continuer ?"):
                    self.install_record([*cmd, "--classic"], kind, ident)
        self.run(cmd, done, root=True)

    # --- recherche ---
    def package(self):
        n = self.name.get_text().strip()
        if re.fullmatch(r"[A-Za-z0-9][\w.+-]*", n):
            return n
        self.error("Entrez un seul nom d'application (ex. : vlc).")

    def search(self):
        if not (n := self.package()):
            return
        src = self.source.get_active_text()
        cmd = {"APT": ["apt-cache", "search", n], "Snap": ["snap", "find", n],
               "Flatpak": ["flatpak", "search", "--columns=application,name,description", n]}[src]
        def show(code, text):
            lines = text.splitlines()
            if src == "APT":
                rows = [(a, d) for a, s, d in (l.partition(" - ") for l in lines) if s]
            elif src == "Snap":
                rows = [(c[0], c[-1]) for l in lines[1:] if len(c := l.split(None, 4)) == 5]
            else:
                rows = [(c[0], " — ".join(c[1:])) for l in lines if len(c := l.split("\t")) > 1]
            rows.sort(key=lambda r: (r[0].lower() != n.lower(), n.lower() not in r[0].lower()))
            model = self.results.get_model(); model.clear()
            for r in rows[:200]:
                model.append(r)
            self.status.set_text(f"{len(rows)} résultat(s)")
        self.run(cmd, show, quiet=True)

    def selected(self, selection):
        model, it = selection.get_selected()
        if it:
            self.name.set_text(model[it][0])

    def install(self):
        if not (n := self.package()):
            return
        src = self.source.get_active_text()
        if src == "APT":
            self.install_record(["apt-get", "install", "-y", n], "apt", n)
        elif src == "Snap":
            self.install_record(["snap", "install", n], "snap", n)
        else:
            self.install_record(["flatpak", "install", "-y", "--noninteractive", "flathub", n], "flatpak", n)

    def enable_flatpak(self):
        def done(code, text):
            if not code and "Flatpak" not in [r[0] for r in self.source.get_model()]:
                self.source.append_text("Flatpak")
        self.run(["sh", "-c", "apt-get install -y flatpak && flatpak remote-add --if-not-exists flathub "
                  "https://flathub.org/repo/flathub.flatpakrepo"], done, root=True)

    # --- fichiers locaux ---
    def downloads(self):
        self.pick_file(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or HOME)

    def usb(self):
        user = GLib.get_user_name()
        drives = [d for r in (Path("/media") / user, Path("/run/media") / user) if r.is_dir()
                  for d in r.iterdir() if os.path.ismount(d)]
        if not drives:
            return self.dialog("Aucune clé USB détectée. Ouvrez-la une fois dans le gestionnaire de fichiers.")
        self.pick_file(drives[0] if len(drives) == 1 else drives[0].parent)

    def pick_file(self, folder):
        f = self.chooser("Choisir le fichier à installer", folder)
        if not f or not self.confirm(f"Installer ce fichier ?\n{f}\n\nUniquement si sa source est fiable."):
            return
        low = f.lower()
        if low.endswith(".deb"):
            self.install_record(["apt-get", "install", "-y", f], "apt", capture("dpkg-deb", "-f", f, "Package").strip())
        elif low.endswith(".appimage"):
            self.appimage(f)
        elif low.endswith((".tar.gz", ".tar.xz", ".tgz")):
            self.archive(f)
        elif low.endswith(".snap") and shutil.which("snap"):
            name = Path(f).name.split("_")[0].removesuffix(".snap")
            def done(code, text):
                if not code: record("snap", name)
            if self.confirm("Ce snap local ne sera pas vérifié. Continuer ?"):
                self.run(["snap", "install", "--dangerous", f], done, root=True)
        elif low.endswith((".flatpak", ".flatpakref")) and shutil.which("flatpak"):
            before = flatpaks()
            def done(code, text):
                for a in flatpaks() - before:
                    record("flatpak", a)
            self.run(["flatpak", "install", "-y", "--noninteractive", f], done, root=True)
        else:
            self.error("Type de fichier non pris en charge.")

    def desktop(self, name, exe, icon):
        MENU.mkdir(parents=True, exist_ok=True)
        quoted = re.sub(r'(["`$\\])', r"\\\1", str(exe)).replace("\\", "\\\\").replace("%", "%%")
        (MENU / f"facile-{name}.desktop").write_text(
            f'[Desktop Entry]\nType=Application\nName={name}\nExec="{quoted}"\nIcon={icon}\n'
            "Terminal=false\nCategories=Utility;\n", encoding="utf-8")

    def appimage(self, f):
        name = re.sub(r"[^A-Za-z0-9._-]", "-", Path(f).stem)
        APPS.mkdir(exist_ok=True); ICONS.mkdir(parents=True, exist_ok=True)
        dest, icon = APPS / f"{name}.AppImage", "application-x-executable"
        try:
            if Path(f).resolve() != dest.resolve():
                shutil.copy2(f, dest)
            dest.chmod(0o755)
            with tempfile.TemporaryDirectory() as tmp:
                subprocess.run([str(dest), "--appimage-extract"], cwd=tmp, capture_output=True, timeout=120)
                root = Path(tmp) / "squashfs-root"
                for src in [*root.glob("*.svg"), *root.glob("*.png"), root / ".DirIcon"]:
                    if src.is_file():
                        icon = ICONS / f"facile-{name}{src.suffix or '.png'}"
                        shutil.copy(src, icon)
                        break
        except (OSError, subprocess.SubprocessError) as e:
            self.log(f"{e}\n")
            if not dest.exists():
                return self.error("Installation impossible.")
        self.desktop(name, dest, icon); record("appimage", name)
        self.dialog(f"Installation de {name} terminée.")

    def archive(self, f):
        name = re.sub(r"\.(tar\.(gz|xz)|tgz)$", "", Path(f).name, flags=re.I)
        name = re.sub(r"[^A-Za-z0-9._-]", "-", name).strip(".-") or "application"
        dest = APPS / name
        if dest.exists() or not hasattr(tarfile, "data_filter"):
            return self.error("Déjà installée, ou Python trop ancien pour extraire sans risque.")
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
                    return self.error("Code source à compiler : archive non installée.")
                shutil.move(str(root), str(dest))
        except (OSError, tarfile.TarError) as e:
            return self.error(f"Extraction impossible : {e}")
        record("archive", name)
        if self.confirm("Créer une icône dans le menu des applications ?"):
            exe = self.chooser("Choisir le programme à lancer", dest)
            if exe:
                images = sorted([*dest.rglob("*.png"), *dest.rglob("*.svg")], key=lambda p: p.stat().st_size)
                self.desktop(name, exe, images[-1] if images else "application-x-executable")
        self.dialog(f"Installation de {name} terminée.")

    def manual_icon(self):
        exe = self.chooser("1. Choisir le programme", "/opt")
        if exe:
            icon = self.chooser("2. Choisir l'image (ou Annuler)", HOME)
            self.desktop(re.sub(r"[^A-Za-z0-9._-]", "-", Path(exe).stem), exe, icon or "application-x-executable")
            self.dialog("Icône créée.")

    # --- listes et désinstallation ---
    def refresh(self, page):
        if page == 2:
            for w in self.mine.get_children():
                w.destroy()
            items = sorted(history(), key=lambda x: x[1].lower())
            if not items:
                self.mine.add(Gtk.Label(label="Aucune installation mémorisée."))
            for kind, ident in items:
                row = Gtk.Box(spacing=8); self.mine.add(row)
                row.pack_start(Gtk.Label(label=f"{ident}  ({kind})", xalign=0, ellipsize=3), True, True, 0)
                self.buttons(row, [("Désinstaller", lambda k=kind, n=ident: self.uninstall(k, n))])
            self.mine.show_all()
        elif page == 3:
            keep = self.protected()
            files = [str(f) for f in Path("/usr/share/applications").glob("*.desktop")
                     if "NoDisplay=true" not in f.read_text(errors="ignore")]
            owners = {l.split(":")[0] for l in capture("dpkg", "-S", *files).splitlines()} if files else set()
            rows = [(p, "apt") for p in owners if p not in keep and not SYSTEM.match(p) and p != "linux-facile"]
            rows += [(l.split()[0], "snap") for l in capture("snap", "list").splitlines()[1:]
                     if not SYSTEM_SNAP.match(l.split()[0])]
            rows += [(a, "flatpak") for a in flatpaks()]
            rows += [(f.stem, "appimage") for f in APPS.glob("*.AppImage")]
            rows += [(n, k) for k, n in history() if k == "archive"]
            model = self.all.get_model(); model.clear()
            for r in sorted(rows, key=lambda r: r[0].lower()):
                model.append(r)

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

    def remove_selected(self):
        model, it = self.all.get_selection().get_selected()
        if it:
            self.uninstall(model[it][1], model[it][0])

    def uninstall(self, kind, ident):
        if self.busy or not self.ask_password(again=True):
            return
        def done(code=0, text=""):
            if not code:
                record(kind, ident, add=False); self.refresh(self.tabs.get_current_page())
        if kind in ("appimage", "archive"):
            if not self.confirm(f"Désinstaller {ident} ?") or ident in ("", ".", ".."):
                return
            if kind == "archive":
                shutil.rmtree(APPS / ident, ignore_errors=True)
            else:
                (APPS / f"{ident}.AppImage").unlink(missing_ok=True)
            for p in [MENU / f"facile-{ident}.desktop", *ICONS.glob(f"facile-{ident}.*")]:
                p.unlink(missing_ok=True)
            done(); self.dialog("Désinstallation terminée.")
        elif kind == "apt":
            self.apt_confirm(["remove", ident], done, protect=True)
        elif self.confirm(f"Désinstaller {ident} ?"):
            cmd = ["snap", "remove"] if kind == "snap" else ["flatpak", "uninstall", "-y", "--noninteractive"]
            self.run([*cmd, ident], done, root=True)

    def apt_confirm(self, args, done=None, protect=False):
        def simulated(code, text):
            if code:
                return self.error("Simulation impossible.")
            gone = [l.split()[1] for l in text.splitlines() if l.startswith("Remv ")]
            if not gone:
                return self.dialog("Rien à supprimer.")
            if protect:
                keep = self.protected()
                if risky := [p for p in gone if p in keep or SYSTEM.match(p)]:
                    return self.error("Bloqué, cela toucherait au système : " + ", ".join(risky[:15]))
            more = " … (liste complète dans la console)" if len(gone) > 30 else ""
            if self.confirm("Seront supprimés : " + ", ".join(gone[:30]) + more):
                self.run(["apt-get", *args, "-y"], done, root=True)
        self.run(["apt-get", "-s", *args], simulated, root=True)

    # --- ligne de commande ---
    def execute(self):
        text = self.command.get_text().strip()
        if not text or not self.confirm(f"Exécuter cette commande ?\n\n{text}"):
            return
        root = text.startswith("sudo ")
        rest = text[5:] if root else text
        w = rest.split()
        kind = {"apt": "apt", "apt-get": "apt", "snap": "snap", "flatpak": "flatpak"}.get(w[0]) if w else None
        names = [x for x in w[2:] if re.fullmatch(r"[A-Za-z0-9][\w.+-]*", x)]
        if kind == "flatpak":
            names = [x for x in names if x.count(".") >= 2]
        new = []
        if kind and len(w) > 2 and w[1] == "install" and not set(rest) & set(";&|<>$`()'\"\\"):
            new = [n for n in names if not present(kind, n)]
        def done(code, out):
            for n in new:
                if present(kind, n): record(kind, n)
        self.run(["sh", "-c", rest], done, root=root)

    def terminal(self):
        text = self.command.get_text().strip()
        if not text or not self.confirm(f"Exécuter dans un terminal ?\n\n{text}"):
            return
        cmd = ["bash", "-c", 'eval "$1"; read -rp "Entrée pour fermer"', "bash", text]
        for term, opt in [("ptyxis", "--"), ("gnome-terminal", "--"), ("konsole", "-e"), ("x-terminal-emulator", "-e")]:
            if shutil.which(term):
                return subprocess.Popen([term, opt, *cmd])
        self.error("Aucun terminal trouvé.")

    # --- maintenance ---
    def upgrade(self):
        def others():
            for tool, args in (("snap", ["refresh"]), ("flatpak", ["update", "-y", "--noninteractive"])):
                if shutil.which(tool):
                    yield [tool, *args]
        def chain(todo, code=0, text=""):
            if code:
                return self.error("Une mise à jour a échoué. Ouvrez la console.")
            if not todo:
                return self.dialog("Mises à jour terminées.")
            self.run(todo[0], lambda c, t: chain(todo[1:], c, t), root=True)
        def simulated(code, text):
            if code:
                return self.error("Vérification impossible.")
            pkgs = [l.split()[1] for l in text.splitlines() if l.startswith("Inst ")]
            names = ", ".join(pkgs[:30]) + (" …" if len(pkgs) > 30 else "")
            message = f"Installer {len(pkgs)} paquet(s) ?\n{names}" if pkgs else "Aucun paquet APT à mettre à jour."
            if self.confirm(message + "\n\nLes applications Snap et Flatpak seront aussi mises à jour."):
                first = [["sh", "-c", "apt-get upgrade --with-new-pkgs -y"]] if pkgs else []
                chain(first + list(others()))
        def refreshed(code, text):
            if code:
                return self.error("Actualisation impossible. Vérifiez la connexion.")
            self.run(["apt-get", "-s", "upgrade", "--with-new-pkgs"], simulated, root=True)
        self.run(["apt-get", "update"], refreshed, root=True)

    def clean(self):
        self.apt_confirm(["autoremove"])

    def uninstall_self(self):
        def done(code, text):
            if not code:
                GLib.timeout_add(3000, self.destroy)
        self.apt_confirm(["remove", "linux-facile"], done)

    def about(self):
        d = Gtk.AboutDialog(transient_for=self, modal=True, program_name="Linux Facile", version=VERSION,
                            logo_icon_name="linux-facile", copyright="© 2026 Philippe LEVEQUE",
                            license_type=Gtk.License.MIT_X11, website=RELEASES.removesuffix("releases/"),
                            website_label="Projet sur GitHub",
                            comments="Créé avec l'aide de Claude AI\nContact : freeman059@gmail.com")
        d.run(); d.destroy()

    # --- mise à jour depuis GitHub ---
    def check_update(self, manual=False):
        def number(v):
            return tuple(int(x) for x in v.lstrip("v").split("."))
        def offer(tag):
            if tag and number(tag) > number(VERSION):
                if self.confirm(f"La version {tag.lstrip('v')} est disponible. La télécharger et l'installer ?"):
                    self.self_update(tag)
            elif manual:
                self.dialog("Aucune nouvelle version trouvée." if tag else "Vérification impossible.")
        def work():
            try:
                with urllib.request.urlopen(RELEASES + "latest", timeout=10) as r:
                    tag = r.geturl().rstrip("/").split("/")[-1]
                tag = tag if re.fullmatch(r"v?\d+(\.\d+)+", tag) else None
            except OSError:
                tag = None
            GLib.idle_add(offer, tag)
        threading.Thread(target=work, daemon=True).start()

    def self_update(self, tag):
        if self.busy or not self.ask_password():
            return
        self.busy = True
        version = tag.lstrip("v")
        folder = tempfile.mkdtemp()
        path = Path(folder) / f"linux-facile_{version}_all.deb"
        self.status.set_text("Téléchargement…"); self.bar.set_fraction(0); self.bar.set_text(None); self.bar.show()
        def fail(message):
            self.busy = False; self.bar.hide(); self.status.set_text("Échec de la mise à jour")
            self.error(f"La mise à jour a échoué : {message}")
        def restart():
            self.password = ""
            os.execv(sys.executable, [sys.executable, "/usr/bin/linux-facile"])
        def work():
            try:
                def progress(blocks, size, total):
                    if total > 0:
                        GLib.idle_add(self.bar.set_fraction, min(blocks * size / total, 1))
                urllib.request.urlretrieve(f"{RELEASES}download/{tag}/{path.name}", path, progress)
                signature = path.with_name(path.name + ".sig")
                try:
                    urllib.request.urlretrieve(f"{RELEASES}download/{tag}/{signature.name}", signature)
                except OSError:
                    raise ValueError("signature absente de la release")
                if not signed(path, signature):
                    raise ValueError("signature invalide : paquet non installé")
                info = capture("dpkg-deb", "-f", str(path), "Package", "Version")
                if "Package: linux-facile\n" not in info or f"Version: {version}\n" not in info:
                    raise ValueError("fichier inattendu")
                GLib.idle_add(self.status.set_text, "Installation…")
                p = subprocess.Popen(["sudo", "-k", "-S", "-p", "", "apt-get", "install", "-y",
                                      "-o", "APT::Status-Fd=1", str(path)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
                p.stdin.write(self.password + "\n"); p.stdin.close()
                for line in p.stdout:
                    if line.startswith("pmstatus:"):
                        GLib.idle_add(self.bar.set_fraction, float(line.split(":")[2]) / 100)
                    else:
                        GLib.idle_add(self.log, line)
                if p.wait():
                    raise ValueError("installation refusée (voir la console)")
                GLib.idle_add(self.status.set_text, "Terminé. Redémarrage…")
                GLib.timeout_add(1500, restart)
            except (OSError, ValueError) as e:
                GLib.idle_add(fail, str(e))
        threading.Thread(target=work, daemon=True).start()

def activate(app):
    (app.get_active_window() or Win(app)).present()

if __name__ == "__main__":
    GLib.set_prgname("linux-facile")
    app = Gtk.Application(application_id="io.github.philippe_lev.LinuxFacile")
    app.connect("activate", activate)
    app.run()
