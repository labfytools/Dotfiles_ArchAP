--- @since 26.9.1

-- Corbeille personnelle FreeDesktop. Aucun accès aux corbeilles des autres volumes.
local function trash_path()
    local data = os.getenv("XDG_DATA_HOME")
    if not data or data == "" or data:sub(1, 1) ~= "/" then
        data = os.getenv("HOME") .. "/.local/share"
    end
    return data:gsub("/+$", "") .. "/Trash/files"
end

local current_dir = ya.sync(function()
    return tostring(cx.active.current.cwd)
end)

local function notify(content, level)
    ya.notify { title = "Corbeille", content = content, level = level or "info", timeout = 5 }
end

-- Le nettoyage vérifie de nouveau le chemin et ne s'exécute qu'après confirmation.
local empty_code = [==[
import os
import pathlib
import stat
import subprocess
import sys

def main():
    home = pathlib.Path.home()
    data = os.environ.get("XDG_DATA_HOME") or str(home / ".local/share")
    if not os.path.isabs(data):
        data = str(home / ".local/share")
    root = pathlib.Path(data) / "Trash"
    files, info = root / "files", root / "info"
    if sys.argv[1] != str(files):
        raise RuntimeError("Hors de la corbeille personnelle.")
    for directory in (root, files, info):
        st = directory.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or directory.resolve() != directory:
            raise RuntimeError("Chemin de corbeille inattendu : opération annulée.")
    # find ne suit pas les liens et ne traverse pas les autres systèmes de fichiers.
    # Refus également si un point de montage (y compris un bind) se trouve dans la corbeille.
    def decode_mount(path):
        import re
        return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), path)
    for line in pathlib.Path("/proc/self/mountinfo").read_text().splitlines():
        mount = pathlib.Path(decode_mount(line.split()[4]))
        if mount == root or root in mount.parents:
            raise RuntimeError("Un volume est monté dans la corbeille : opération annulée.")
    subprocess.run(["find", "-P", str(files), "-xdev", "-depth", "-mindepth", "1", "-delete"], check=True)
    # Si le nettoyage a échoué, conserver les métadonnées restantes pour la restauration.
    if any(files.iterdir()):
        raise RuntimeError("Certains éléments n'ont pas pu être supprimés.")
    for item in info.iterdir():
        if item.name.endswith(".trashinfo") and (item.is_file() or item.is_symlink()):
            item.unlink(missing_ok=True)
    print("Corbeille personnelle vidée.")

try:
    main()
except Exception as error:
    print(str(error), file=sys.stderr)
    sys.exit(1)
]==]

local function entry(_, job)
    local target = trash_path()
    if job.args[1] == "open" then
        ya.emit("cd", { target })
        return
    end
    if job.args[1] ~= "empty" then
        return
    end

    if current_dir() ~= target then
        notify("Ouvre d’abord la corbeille avec F5.", "warn")
        return
    end

    local confirmed = ya.confirm {
        pos = { "center", w = 58, h = 9 },
        title = "Vider la corbeille ?",
        body = "Supprimer définitivement tous les éléments de ta corbeille personnelle ?\n\nCette opération est irréversible.\n\ny : confirmer    n / Échap : annuler"
    }
    if not confirmed then
        notify("Suppression annulée.")
        return
    end

    if current_dir() ~= target then
        notify("La corbeille n’est plus ouverte. Opération annulée.", "warn")
        return
    end

    local output, err = Command("python3"):arg { "-c", empty_code, target }:output()
    if not output then
        notify("Impossible de lancer le nettoyage : " .. tostring(err), "error")
    elseif not output.status.success then
        notify("Nettoyage incomplet : " .. output.stderr, "error")
    else
        notify("Corbeille personnelle vidée.")
    end
end

return { entry = entry }
