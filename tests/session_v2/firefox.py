"""Package candidat réel, profil privé, aucun host de contrôle du prototype."""
import json
import socket
import subprocess
import time
import zipfile
from common import *
from lab import Lab, until
from firefox_probe import Marionette
sys.path.insert(0, str(REPO / "prototype/firefox-window-identity"))
from research import Research
from session_v2.ipc import Sway, location
from session_v2.storage import private_dir, atomic
from session_v2.firefox_identity import FirefoxProvider
from session_v2.executor import Executor
from session_v2.snapshot import capture
from session_v2.errors import Failure
from session_v2 import schema


def main():
    result = {}
    with Lab() as lab:
        r = Research(lab)
        try:
            extension_dir = r.app / "browser/extensions"
            (extension_dir / "labfy-window-identity-test@labfy.invalid.xpi").unlink()
            native_dir = Path(r.env["HOME"]) / ".mozilla/native-messaging-hosts"
            for name in ("labfy_test_control.json", "labfy_test_identity.json"): (native_dir / name).unlink()
            with zipfile.ZipFile(extension_dir / "session-v2@labfy.org.xpi", "w") as archive:
                for p in (REPO / "firefox-extension/session-v2").glob("*"):
                    if p.suffix in (".json", ".js"): archive.write(p, p.name)
            launcher = r.private / "candidate-native-host"
            launcher.write_text("#!/usr/bin/python3\nimport sys\nsys.dont_write_bytecode=True\nsys.path.insert(0," + repr(str(BACKEND)) + ")\nfrom session_v2.native_host import main\nmain()\n")
            launcher.chmod(0o700)
            atomic(native_dir / "org.labfy.session_v2_identity.json", {"name": "org.labfy.session_v2_identity", "description": "TEST_ONLY candidate",
                   "path": str(launcher), "type": "stdio", "allowed_extensions": ["session-v2@labfy.org"]})
            argv = (str(r.app / "firefox"), "--no-remote", "--profile", str(r.profile), "--marionette", "--remote-allow-system-access", "--name", "firefox")
            pages = REPO / "prototype/firefox-window-identity/pages"
            lab.command('workspace "TEST_ONLY_SOURCE"')
            process = lab.spawn([*argv, "--new-window", (pages / "A.html").as_uri(), "--new-window", (pages / "B.html").as_uri()], env=r.env)
            client = Marionette(r.port)
            sway = Sway(lab.socket)
            runtime = private_dir(lab.directory / "labfy-sway")
            provider = FirefoxProvider(sway, runtime)
            def firefox(): return [n for n in sway.windows() if n.get("app_id") == "firefox"]
            until(lambda: len(firefox()) == 2, 15)
            initial = provider.capture(firefox())
            ordered = sorted(initial, key=initial.get)
            uuid_a, uuid_b = ordered
            result["initial"] = initial
            # La capture utilise exclusivement le provider candidat.
            cat = Catalog((Spec("firefox", "firefox.desktop", ("firefox",), "browser-self-restore", argv, schema.PROVIDER),
                           Spec("kitty", "kitty.desktop", ("TEST_ONLY_KITTY",), "terminal",
                                ("/usr/bin/kitty", "--config", "NONE", "--class", "TEST_ONLY_KITTY", "--title", "TEST_ONLY", "-o", "linux_display_server=wayland", "-o", "confirm_os_window_close=0", "/usr/bin/sleep", "120"))))
            source = capture(sway, cat, provider)
            result["capture_exact"] = all(s["identity_requirement"] == "exact" for s in source["window_slots"])
            sway.command(f'[con_id={initial[uuid_a]}] kill')
            until(lambda: len(firefox()) == 1)
            sway.command(f'[con_id={initial[uuid_b]}] focus')
            # Action chrome native fixe du navigateur TEST_ONLY, sans inspection
            # SessionStore ni page. Pas de commande du host candidat.
            client.call("Marionette:SetContext", {"value": "chrome"})
            client.call("WebDriver:ExecuteScript", {"script": "window.document.getElementById('History:UndoCloseWindow').doCommand(); return true;", "args": []})
            client.call("Marionette:SetContext", {"value": "content"})
            until(lambda: len(firefox()) == 2, 10)
            restored = provider.capture(firefox())
            assert set(restored) == {uuid_a, uuid_b}
            result["close_restore_uuid"] = True
            client.quit(); process.wait(timeout=20)
            until(lambda: not firefox())
            data = fixture({"splitv": ["A", {"splith": ["K", "B"]}]})
            data["applications"] = [
                {"application_id": "firefox", "desktop_entry": "firefox.desktop", "strategy": "browser-self-restore", "expected_windows": 2, "managed_by": None, "identity_provider": schema.PROVIDER},
                {"application_id": "kitty", "desktop_entry": "kitty.desktop", "strategy": "terminal", "expected_windows": 1, "managed_by": None, "identity_provider": None}]
            for s in data["window_slots"]:
                s["application_id"] = "kitty" if s["slot_id"] == "K" else "firefox"
                s["identity_evidence"] = {"type": "application-singleton", "id": "kitty"} if s["slot_id"] == "K" else {"type": schema.PROVIDER, "id": uuid_a if s["slot_id"] == "A" else uuid_b}
            helper = lab.spawn(["autotiling"])
            time.sleep(.15)
            before_swap = {}
            def progress(phase, count):
                if phase == "swap" and count == 1:
                    # IDs de création Sway sont réattribués au restart. Le mapping
                    # est fourni par UUID, jamais déduit de ces IDs.
                    current = provider.capture(firefox())
                    before_swap["runtime_uuid_order"] = sorted(current, key=current.get)
                    before_swap["same_pid"] = len({n["pid"] for n in firefox()}) == 1
                    until(lambda: len({n.get("name") for n in firefox()}) == 1, 5)
                    before_swap["duplicate_titles"] = True
            try:
                result["restore"] = Executor(sway, cat, provider, runtime, build(lab.directory), r.env, progress).apply(data, True)
                final = provider.capture(firefox())
                result["final_uuid_positions"] = {u: [location(sway.tree(), c)[0], list(location(sway.tree(), c)[1])] for u,c in final.items()}
                result["inverted"] = before_swap
                assert before_swap["runtime_uuid_order"] == [uuid_b, uuid_a], before_swap
                assert result["restore"]["helpers_suspended"] == result["restore"]["helpers_resumed"] == 1
                assert result["restore"]["final_tree_verified"] and result["restore"]["final_focus_verified"]
                result["anchors_remaining"] = sum(n.get("app_id", "").startswith("labfy-v2-anchor-") for n in sway.windows())
                assert result["anchors_remaining"] == 0
                # Absence du host réellement injectée : tuer uniquement son
                # processus candidat et masquer son manifest privé.
                manifest = native_dir / "org.labfy.session_v2_identity.json"
                hidden = r.private / "native-disabled.json"
                manifest.rename(hidden)
                from session_v2.storage import read
                records = [read(provider.directory / f"{c}.json") for c in final.values()]
                import signal
                for pid in {row["publisher_pid"] for row in records}:
                    fd = os.pidfd_open(pid)
                    signal.pidfd_send_signal(fd, signal.SIGTERM); os.close(fd)
                try: provider.capture(firefox(), timeout=2)
                except Failure as exc: result["missing_provider"] = exc.code
                finally: hidden.rename(manifest)
                assert result["missing_provider"] == "FIREFOX_IDENTITY_PROVIDER_UNAVAILABLE"
                recovered = provider.capture(firefox())
                assert set(recovered) == {uuid_a, uuid_b}
                result["host_restart"] = True
                client = Marionette(r.port); client.quit()
                until(lambda: not firefox(), 15)
                result["result"] = "PASS"
            finally:
                helper.terminate(); helper.wait(timeout=3)
        finally:
            r.close()
            atomic(private_dir(REPO / "docs/research/session-v2-phase3a") / "firefox.json", result)


if __name__ == "__main__": main()
