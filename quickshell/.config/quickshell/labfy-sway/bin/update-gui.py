#!/usr/bin/python3
"""Fenêtre GTK de mise à jour complète ; --simulate n'exécute ni sudo ni yay."""
import codecs
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from update_progress import Progress, Screen  # noqa: E402

APP_ID = "com.labfytools.UpdateCenter"
ASKPASS = Path(__file__).resolve().with_name("update-askpass")


def yay_command(ask):
    """argv fixe : aucun nom de paquet ni texte distant n'y entre."""
    command = ["yay", "-Syu", "--sudoflags=-A", "--sudoloop=false", "--cleanafter=false", "--useask=false",
               "--noanswerupgrade"]
    if ask:
        return command + ["--confirm", "--askremovemake", "--noanswerclean", "--noanswerdiff", "--noansweredit"]
    # Sans questions : un conflit répond « non » et arrête tout, rien n'est forcé.
    return command + ["--noconfirm", "--noremovemake", "--answerclean", "None", "--answerdiff", "None",
                      "--answeredit", "None"]


def check_password(password):
    result = subprocess.run(["sudo", "-S", "-k", "-p", "", "-v"], input=password + "\n", text=True,
                            capture_output=True, timeout=60, check=False)
    return result.returncode == 0


def descends_from(pid, ancestor):
    for _ in range(12):
        if pid == ancestor:
            return True
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
    return False


def counts():
    try:
        state = json.loads((Path(os.environ["XDG_RUNTIME_DIR"]) / "labfy-quickshell-updates.json").read_text())
        return int(state["repoUpdates"]), int(state["aurUpdates"])
    except (KeyError, OSError, ValueError, TypeError):
        return None


def fake_yay(ask):
    """Sortie factice, au format de pacman, pour voir la fenêtre sans rien installer."""
    def say(text, pause=0.25, end="\n"):
        print(text, end=end, flush=True)
        time.sleep(pause)

    say("SIMULATION : aucun paquet n'est touché.")
    say(":: Synchronizing package databases...", 0.6)
    say(":: Starting full system upgrade...")
    say("resolving dependencies...", 0.5)
    say(":: Retrieving packages...")
    for percent in range(0, 101, 10):
        say(f" Total (12/12)  240.0 MiB  18.0 MiB/s 00:05 [{'#' * (percent // 5):<20}] {percent:3}%", end="\r")
    say("")
    say("(12/12) checking keys in keyring")
    names = ["amd-ucode", "containerd", "dkms", "imagemagick", "inotify-tools", "libjpeg-turbo",
             "libvpl", "linux-firmware", "mesa", "sway", "tzdata", "yazi"]
    for index, name in enumerate(names, 1):
        say(f"({index:2}/12) upgrading {name}", 0.35)
    say(":: Running post-transaction hooks...")
    for index in range(1, 5):
        say(f"({index}/4) Arming ConditionNeedsUpdate...")
    say("==> Making package: exemple-aur 1.2-1", 1.0)
    if ask:
        input(":: Proceed with installation? [Y/n] ")
    say("(1/1) installing exemple-aur")
    return 0


def main():
    args = sys.argv[1:]
    if args[:1] == ["--fake-yay"]:
        return fake_yay("--ask" in args)
    if args not in ([], ["--simulate"]):
        return 2
    simulate = bool(args)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    return build(simulate)().run([])


def build(simulate):
    """Construit l'application GTK ; les tests s'en servent avec de faux sudo et yay."""
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gio, GLib, Gtk

    class Window(Adw.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title="Mise à jour du système",
                             default_width=620, default_height=600)
            self.process = None
            self.password = ""
            self.running = False
            self.master = -1
            self.lock = None
            self.server = None
            self.socket_folder = None
            self.ask = False
            self.toasts = Adw.ToastOverlay()
            self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
            view = Adw.ToolbarView()
            view.add_top_bar(Adw.HeaderBar())
            view.set_content(self.stack)
            self.toasts.set_child(view)
            self.set_content(self.toasts)
            self.stack.add_named(self.password_page(), "password")
            self.stack.add_named(self.progress_page(), "progress")
            self.connect("close-request", self.on_close)
            self.entry.grab_focus()

        def password_page(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, valign=Gtk.Align.CENTER,
                          margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
            icon = Gtk.Image(icon_name="software-update-available-symbolic", pixel_size=64)
            icon.add_css_class("accent")
            box.append(icon)
            found = counts()
            title = "Mise à jour du système"
            detail = "Dépôts Arch et AUR"
            if found:
                total = sum(found)
                title = f"{total} mise à jour" if total == 1 else f"{total} mises à jour"
                detail = f"{found[0]} Arch · {found[1]} AUR"
            for text, css in ((title, "title-1"), ("Simulation, rien ne sera installé" if simulate else detail, "dim-label")):
                label = Gtk.Label(label=text, wrap=True)
                label.add_css_class(css)
                box.append(label)
            group = Adw.PreferencesGroup()
            self.entry = Adw.PasswordEntryRow(title="Mot de passe")
            self.entry.connect("entry-activated", lambda *_: self.submit())
            group.add(self.entry)
            self.questions = Adw.SwitchRow(title="Me poser les questions",
                                           subtitle="Pour relire les PKGBUILD AUR avant de les installer")
            group.add(self.questions)
            box.append(group)
            self.error = Gtk.Label(wrap=True, visible=False)
            self.error.add_css_class("error")
            box.append(self.error)
            self.go = Gtk.Button(label="Mettre à jour", halign=Gtk.Align.CENTER)
            self.go.add_css_class("suggested-action")
            self.go.add_css_class("pill")
            self.go.connect("clicked", lambda *_: self.submit())
            box.append(self.go)
            return Adw.Clamp(maximum_size=460, child=box)

        def progress_page(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                          margin_top=12, margin_bottom=16, margin_start=18, margin_end=18)
            self.headline = Gtk.Label(xalign=0, ellipsize=3)
            self.headline.add_css_class("title-3")
            box.append(self.headline)
            self.bar = Gtk.ProgressBar(show_text=True)
            box.append(self.bar)
            self.hint = Gtk.Label(label="Une question attend ta réponse ci-dessous.", xalign=0, visible=False)
            self.hint.add_css_class("warning")
            box.append(self.hint)
            self.view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                     wrap_mode=Gtk.WrapMode.CHAR, top_margin=8, bottom_margin=8,
                                     left_margin=10, right_margin=10)
            self.view.add_css_class("caption")
            self.scroll = Gtk.ScrolledWindow(child=self.view, vexpand=True, min_content_height=220,
                                             overflow=Gtk.Overflow.HIDDEN)
            self.scroll.add_css_class("card")
            box.append(self.scroll)
            self.reply = Gtk.Entry(placeholder_text="Répondre ici puis Entrée")
            self.reply.connect("activate", self.on_reply)
            box.append(self.reply)
            buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
            self.interrupt = Gtk.Button(label="Interrompre")
            self.interrupt.connect("clicked", lambda *_: self.send(b"\x03"))
            self.retry = Gtk.Button(label="Recommencer avec les questions", visible=False)
            self.retry.connect("clicked", self.on_retry)
            self.done = Gtk.Button(label="Fermer", visible=False)
            self.done.add_css_class("suggested-action")
            self.done.connect("clicked", lambda *_: self.close())
            for button in (self.interrupt, self.retry, self.done):
                buttons.append(button)
            box.append(buttons)
            return box

        def fail_password(self, message):
            self.error.set_label(message)
            self.error.set_visible(True)
            self.go.set_sensitive(True)
            self.entry.set_sensitive(True)
            self.entry.grab_focus()

        def submit(self):
            if self.running or not self.go.get_sensitive():
                return
            password = self.entry.get_text()
            if not password and not simulate:
                self.fail_password("Saisis ton mot de passe.")
                return
            self.go.set_sensitive(False)
            self.entry.set_sensitive(False)
            self.error.set_visible(False)

            def verify():
                try:
                    valid = simulate or check_password(password)
                except (OSError, subprocess.TimeoutExpired):
                    valid = False
                GLib.idle_add(self.verified, valid, password)

            threading.Thread(target=verify, daemon=True).start()

        def verified(self, valid, password):
            if not valid:
                self.entry.set_text("")
                self.fail_password("Mot de passe refusé. Après trois échecs, Arch bloque 10 minutes.")
                return False
            self.entry.set_text("")
            self.password = password
            self.ask = self.questions.get_active()
            try:
                self.start()
            except BlockingIOError:
                self.finish_resources()
                self.fail_password("Une vérification est en cours. Réessaie dans quelques secondes.")
            except OSError as error:
                self.finish_resources()
                self.fail_password(str(error))
            return False

        def start(self):
            runtime = Path(os.environ["XDG_RUNTIME_DIR"])
            if not simulate:
                if not shutil.which("yay"):
                    raise OSError("yay est introuvable.")
                self.lock = open(runtime / "labfy-updates.lock", "w")
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            env = dict(os.environ, TERM="xterm", PAGER="cat", GIT_PAGER="cat", LC_MESSAGES="C.UTF-8",
                       LANGUAGE="en")
            if simulate:
                argv = [sys.executable, "-u", str(Path(__file__).resolve()), "--fake-yay"]
                argv += ["--ask"] if self.ask else []
            else:
                self.socket_folder = tempfile.mkdtemp(prefix="labfy-askpass-", dir=runtime)
                path = os.path.join(self.socket_folder, "socket")
                self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.server.bind(path)
                self.server.listen(4)
                self.watch = GLib.io_add_watch(self.server.fileno(), GLib.PRIORITY_DEFAULT,
                                               GLib.IOCondition.IN, self.on_askpass)
                env.update(SUDO_ASKPASS=str(ASKPASS), LABFY_ASKPASS_SOCKET=path)
                argv = yay_command(self.ask)
            master, slave = os.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 88, 0, 0))
            try:
                self.process = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=slave, env=env,
                                                start_new_session=True,
                                                preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
            except OSError:
                os.close(master)
                raise
            finally:
                os.close(slave)
            os.set_blocking(master, False)
            self.master = master
            self.running = True
            self.screen = Screen()
            self.progress = Progress()
            self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
            self.headline.set_label(self.progress.label)
            self.bar.set_fraction(0)
            self.view.get_buffer().set_text("")
            for widget, shown in ((self.reply, True), (self.interrupt, True), (self.retry, False),
                                  (self.done, False), (self.hint, False)):
                widget.set_visible(shown)
            self.stack.set_visible_child_name("progress")
            GLib.timeout_add(100, self.tick)

        def on_askpass(self, *_):
            connection, _address = self.server.accept()
            with connection:
                peer = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]
                # Seul un sudo lancé par notre yay obtient le mot de passe.
                if self.process and descends_from(peer, self.process.pid):
                    connection.sendall(self.password.encode())
            return True

        def read(self):
            changed = False
            for _ in range(64):
                try:
                    data = os.read(self.master, 4096)
                except (BlockingIOError, OSError):
                    break
                if not data:
                    break
                for line in self.screen.feed(self.decoder.decode(data)):
                    self.progress.feed(line)
                changed = True
            return changed

        def tick(self):
            code = self.process.poll()
            if self.read():
                buffer = self.view.get_buffer()
                buffer.set_text(self.screen.text().rstrip())
                adjustment = self.scroll.get_vadjustment()
                GLib.idle_add(lambda: adjustment.set_value(adjustment.get_upper()) and False)
            question = code is None and self.screen.question()
            if question and not self.hint.get_visible():
                self.reply.grab_focus()
            self.hint.set_visible(question)
            self.headline.set_label(self.progress.label)
            self.interrupt.set_sensitive(not self.progress.installing and not self.progress.hooks)
            if self.progress.building:
                self.bar.set_text("Construction en cours")
                self.bar.pulse()
            else:
                self.bar.set_text("%d %%" % round(self.progress.fraction * 100))
                self.bar.set_fraction(self.progress.fraction)
            if code is None:
                return True
            self.finished(code)
            return False

        def finished(self, code):
            self.running = False
            self.finish_resources()
            for widget in (self.reply, self.interrupt, self.hint):
                widget.set_visible(False)
            self.done.set_visible(True)
            if code == 0:
                self.bar.set_fraction(1)
                self.bar.set_text("100 %")
                restart = not Path("/usr/lib/modules", os.uname().release).exists()
                self.headline.set_label("Mise à jour terminée. Redémarrage conseillé." if restart
                                        else "Mise à jour terminée")
            else:
                self.bar.set_text("Arrêtée")
                self.headline.set_label(f"La mise à jour s'est arrêtée (code {code})")
                self.retry.set_visible(not self.ask)
            if not simulate:
                subprocess.Popen(["systemctl", "--user", "start", "--no-block", "labfy-quickshell-updates.service"])

        def finish_resources(self):
            self.password = ""
            if self.server:
                GLib.source_remove(self.watch)
                self.server.close()
                self.server = None
            if self.socket_folder:
                shutil.rmtree(self.socket_folder, ignore_errors=True)
                self.socket_folder = None
            if self.master >= 0:
                os.close(self.master)
                self.master = -1
            if self.lock:
                self.lock.close()
                self.lock = None

        def send(self, data):
            if self.running and self.master >= 0:
                os.write(self.master, data)

        def on_reply(self, entry):
            self.send((entry.get_text() + "\n").encode())
            entry.set_text("")

        def on_retry(self, *_):
            self.questions.set_active(True)
            self.go.set_sensitive(True)
            self.entry.set_sensitive(True)
            self.stack.set_visible_child_name("password")
            self.entry.grab_focus()

        def on_close(self, *_):
            if not self.running:
                return False
            # Fermer le pty tuerait pacman en pleine transaction.
            self.toasts.add_toast(Adw.Toast(title="Mise à jour en cours : la fenêtre reste ouverte."))
            return True

    class Application(Adw.Application):
        def __init__(self):
            super().__init__(application_id=APP_ID + (".Simulation" if simulate else ""),
                             flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

        def do_activate(self):
            (self.get_active_window() or Window(self)).present()

    return Application


if __name__ == "__main__":
    raise SystemExit(main())
