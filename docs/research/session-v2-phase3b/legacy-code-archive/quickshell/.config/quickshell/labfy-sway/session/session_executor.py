#!/usr/bin/env python3
"""Exécuter le sous-ensemble contrôlé STEP19B/STEP19C d'un plan V1 frais."""

from __future__ import annotations

import contextlib
import copy
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import signal
import stat
import subprocess
import time
from typing import Any, Callable, Iterator, Mapping, Sequence


REPORT_SCHEMA = "labfy.sway.restore-execution"
REPORT_VERSION = 1
RESTORE_LOCK_FILENAME = ".restore.lock"
LAUNCH_BACKEND = "uwsm-app-desktop-entry"
DEFAULT_WINDOW_TIMEOUT_SECONDS = 10.0
POLL_INTERVAL_SECONDS = 0.1
POSTCONDITION_TIMEOUT_SECONDS = 1.0
COHORT_QUIET_PERIOD_SECONDS = 0.75
BROWSER_STABILIZATION_TIMEOUT_SECONDS = 15.0
BROWSER_QUIET_PERIOD_SECONDS = 1.5
SUPPORTED_ACTIONS = {
    "reuse-window",
    "launch-application",
    "await-cohort-window",
    "skip-autostart-managed",
    "move-to-workspace",
    "restore-floating",
    "restore-fullscreen",
    "restore-tree-position",
    "restore-scratchpad-hidden",
    "restore-scratchpad-visible",
    "restore-focus",
}
UNSUPPORTED_ACTIONS = {
    "manual-required",
}
NUMERIC_WORKSPACE = re.compile(r"\A[1-9][0-9]*\Z")
DESKTOP_ENTRY_ID = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]*\.desktop\Z")


class RestoreExecutionError(RuntimeError):
    """Échec contrôlé portant un code stable et un motif auditables."""

    def __init__(self, code: str, reason: str):
        super().__init__(f"{code}: {reason}")
        self.code = code
        self.reason = reason


def _attempt_phase(attempt: Any | None, phase: str) -> None:
    """Observer sans donner au stockage diagnostic autorité sur le restore."""
    if attempt is None:
        return
    try:
        attempt.phase(phase)
    except Exception:
        # CONTRACT: une panne d'observabilité ne lance, ne déplace et ne bloque
        # aucune fenêtre ; le dernier document atomique peut rester running.
        pass


def _attempt_deferred_matches(attempt: Any | None, plan: Mapping[str, Any]) -> None:
    """Observer le différé initial sans donner au rapport autorité sur le plan."""
    if attempt is None:
        return
    try:
        attempt.deferred_matches(plan)
    except Exception:
        # INVARIANT: comme les phases, cette trace best-effort ne change jamais
        # un launch, un gate ou le statut métier de la restauration.
        pass


def _attempt_runtime_event(attempt: Any | None, event: Mapping[str, Any]) -> None:
    """Publier un événement runtime borné sans le rendre décisionnaire."""
    if attempt is None:
        return
    try:
        attempt.runtime_event(event)
    except Exception:
        # INVARIANT: une panne du miroir runtime ne peut ni fermer une fenêtre
        # ni autoriser la poursuite de la restauration.
        pass


def _attempt_tree_iteration(attempt: Any | None, trace: Mapping[str, Any]) -> None:
    """Miroiter une itération tree déjà exécutée, avec hashes seulement."""
    if attempt is None:
        return
    try:
        attempt.tree_iteration(trace)
    except Exception:
        pass


def _attempt_finish(attempt: Any | None, report: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Ne jamais masquer le résultat métier par une panne de publication."""
    if attempt is None:
        return None
    try:
        value = attempt.finish(report)
    except Exception:
        return None
    return value if isinstance(value, Mapping) else None


def snapshot_digest(snapshot: Mapping[str, Any]) -> str:
    """Hasher le document chargé, indépendamment de son formatage JSON sur disque."""
    payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _default_runner(argv: Sequence[str], timeout: float) -> Any:
    """CONTRACT: exécuter un argv construit localement, sans interpréteur shell."""
    if argv and argv[0] == "uwsm":
        # WHY: uwsm app peut rester attaché pendant toute la vie de
        # l'application. Attendre son exit bloquerait avant même le polling
        # Sway ; son PID n'est en outre jamais l'identité de la future vue.
        # CONTRACT: l'enfant direct reçoit uniquement l'argv allowlisté, sans
        # shell et sans capture bornée à gérer. Le CLI STEP19B est éphémère.
        # INVARIANT: seul le matching d'une nouvelle fenêtre prouve le succès.
        return subprocess.Popen(  # type: ignore[return-value]
            list(argv),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    return subprocess.run(
        list(argv),
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _autotiling_pids() -> list[int]:
    """Trouver l'autotiling exact appartenant à la session Sway courante."""
    wanted_socket = os.environ.get("SWAYSOCK")
    if not wanted_socket:
        return []
    result: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or len(result) >= 16:
            continue
        try:
            if entry.stat().st_uid != os.getuid():
                continue
            argv = (entry / "cmdline").read_bytes().split(b"\0")
            if len(argv) < 2 or argv[1] != b"/usr/bin/autotiling":
                continue
            environment = (entry / "environ").read_bytes().split(b"\0")
            if f"SWAYSOCK={wanted_socket}".encode() not in environment:
                continue
            result.append(int(entry.name))
        except (FileNotFoundError, PermissionError, ProcessLookupError, OSError):
            continue
    return sorted(result)


def _process_is_stopped(pid: int) -> bool:
    try:
        for line in Path(f"/proc/{pid}/status").read_text(encoding="ascii").splitlines():
            if line.startswith("State:"):
                return line.split()[1] in {"T", "t"}
    except (FileNotFoundError, PermissionError, ProcessLookupError, OSError, IndexError):
        return False
    return False


@contextlib.contextmanager
def _suspend_autotiling_for_tree(enabled: bool) -> Iterator[None]:
    """Neutraliser temporairement l'acteur démontré concurrent du tree.

    WHY: autotiling 1.9.4 réagit aux événements WINDOW produits par les moves
    et peut réécrire splitv/splith entre deux fingerprints STEP19M.
    CONTRACT: seuls les processus exacts de la même session Sway sont stoppés,
    et seulement pendant compile→apply→vérification canonique.
    INVARIANT: un processus initialement stoppé n'est jamais repris par Labfy ;
    tout processus stoppé ici reçoit SIGCONT dans le ``finally``.
    """
    stopped_here: list[int] = []
    try:
        if enabled:
            for pid in _autotiling_pids():
                if _process_is_stopped(pid):
                    continue
                try:
                    os.kill(pid, signal.SIGSTOP)
                except ProcessLookupError:
                    continue
                stopped_here.append(pid)
            deadline = time.monotonic() + 1.0
            while any(not _process_is_stopped(pid) for pid in stopped_here):
                if time.monotonic() >= deadline:
                    raise RestoreExecutionError(
                        "RESTORE_AUTOTILING_SUSPEND_FAILED",
                        "autotiling n'est pas suspendu",
                    )
                time.sleep(0.01)
        yield
    finally:
        for pid in stopped_here:
            try:
                os.kill(pid, signal.SIGCONT)
            except ProcessLookupError:
                pass


def _direct_uwsm_command(desktop_entry: str) -> list[str]:
    """Reconstruire l'unique backend autorisé sans consulter launch.argv."""
    return ["uwsm", "app", "--", desktop_entry]


def _direct_sway_command(con_id: int, operation: str) -> list[str]:
    """Cibler une observation runtime validée ; operation est toujours une constante locale."""
    return ["swaymsg", "-r", f"[con_id={con_id}] {operation}"]


def _fingerprint_digest(value: Any) -> str:
    """Réduire un fingerprint physique à un hash SHA-256 sans arbre brut."""
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_tree_compiler() -> Any:
    """Charger le compilateur pur voisin sans lui donner d'effet externe."""
    path = Path(__file__).with_name("session_tree_restore.py")
    spec = importlib.util.spec_from_file_location("labfy_session_tree_restore", path)
    if spec is None or spec.loader is None:
        raise RestoreExecutionError("RESTORE_TREE_COMPILER_UNAVAILABLE", path.name)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (OSError, ImportError, SyntaxError) as exc:
        raise RestoreExecutionError("RESTORE_TREE_COMPILER_UNAVAILABLE", str(exc)) from exc
    return module


def _source_windows(source: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {
        str(window.get("window_id")): window
        for window in source.get("windows", [])
        if isinstance(window, Mapping)
    }


def _runtime_con_id(window: Mapping[str, Any]) -> int | None:
    runtime = window.get("runtime")
    runtime = runtime if isinstance(runtime, Mapping) else {}
    value = runtime.get("con_id")
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _find_con_id(live: Mapping[str, Any], con_id: int) -> Mapping[str, Any] | None:
    return next(
        (
            window
            for window in live.get("windows", [])
            if isinstance(window, Mapping) and _runtime_con_id(window) == con_id
        ),
        None,
    )


def _compatible_match(
    planner_module: Any,
    saved: Mapping[str, Any],
    candidate: Mapping[str, Any],
) -> bool:
    matches, unmatched = planner_module.match_windows([saved], [candidate])
    saved_id = str(saved.get("window_id"))
    evidence = matches.get(saved_id)
    return not unmatched and evidence is not None and evidence.get("confidence") != "ambiguous"


def _revalidate_runtime(
    source_window: Mapping[str, Any],
    con_id: int,
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    allow_scratchpad: bool = False,
) -> tuple[Mapping[str, Any], dict[str, Any]]:
    """Refuser disparition, recyclage d'id, identité divergente ou workspace inconnu."""
    live = collector()
    candidate = _find_con_id(live, con_id)
    if candidate is None:
        raise RestoreExecutionError("RESTORE_RUNTIME_DIVERGED", f"con_id disparu: {con_id}")
    if not _compatible_match(planner_module, source_window, candidate):
        raise RestoreExecutionError("RESTORE_RUNTIME_DIVERGED", f"identité modifiée pour con_id={con_id}")
    scratchpad = candidate.get("scratchpad")
    scratch_member = isinstance(scratchpad, Mapping) and scratchpad.get("member") is True
    if (
        (not isinstance(candidate.get("workspace"), str) or not candidate.get("workspace"))
        and not (allow_scratchpad and scratch_member)
    ):
        raise RestoreExecutionError("RESTORE_RUNTIME_DIVERGED", f"workspace inconnu pour con_id={con_id}")
    return candidate, live


def _validate_desktop_entry(
    saved: Mapping[str, Any],
    action: Mapping[str, Any],
    *,
    desktop_entries: Sequence[Mapping[str, Any]],
    resolve_desktop_entry: Callable[..., dict[str, Any]],
) -> str:
    """Recalculer l'identité exacte contre les sources XDG actuelles."""
    desktop_entry = action.get("desktop_entry")
    launch = action.get("launch")
    launch = launch if isinstance(launch, Mapping) else {}
    classification = saved.get("classification")
    classification = classification if isinstance(classification, Mapping) else {}
    identity = saved.get("restore_identity")
    identity = identity if isinstance(identity, Mapping) else {}
    if (
        not isinstance(desktop_entry, str)
        or DESKTOP_ENTRY_ID.fullmatch(desktop_entry) is None
        or launch.get("backend") != LAUNCH_BACKEND
        or classification.get("category") != "user-application"
        or identity.get("confidence") != "exact"
        or identity.get("desktop_entry") != desktop_entry
    ):
        raise RestoreExecutionError(
            "RESTORE_DESKTOP_ENTRY_REJECTED",
            f"identité de lancement non exacte: {action.get('source_window')}",
        )
    xwayland = saved.get("xwayland")
    xwayland = xwayland if isinstance(xwayland, Mapping) else {}
    current = resolve_desktop_entry(
        saved.get("app_id"),
        xwayland,
        saved.get("executable_basename"),
        desktop_entries,
    )
    if current.get("confidence") != "exact" or current.get("desktop_entry") != desktop_entry:
        raise RestoreExecutionError(
            "RESTORE_DESKTOP_ENTRY_REJECTED",
            f"DesktopEntry absente, ambiguë ou devenue incompatible: {desktop_entry}",
        )
    return desktop_entry


def _blocking_finding(
    action: Mapping[str, Any],
    *,
    allowed_match_resolutions: frozenset[str] = frozenset(),
) -> dict[str, Any] | None:
    action_type = action.get("action")
    action_id = action.get("action_id")
    if action_type not in SUPPORTED_ACTIONS:
        return {
            "action_id": action_id,
            "action": action_type,
            "source_window": action.get("source_window"),
            "snapshot_identity": action.get("snapshot_identity"),
            "reason": action.get("reason") or "unsupported-action-step19b",
            "capability": action.get("capability") or "unsupported",
        }
    if (
        action_type == "reuse-window"
        and action.get("confidence") == "ambiguous"
        and action.get("match_resolution") not in allowed_match_resolutions
    ):
        return {
            "action_id": action_id,
            "action": action_type,
            "source_window": action.get("source_window"),
            "snapshot_identity": action.get("snapshot_identity"),
            "reason": "ambiguous-runtime-match",
            "capability": "unsupported",
        }
    if action_type == "move-to-workspace":
        workspace = action.get("desired_workspace")
        if not isinstance(workspace, str) or NUMERIC_WORKSPACE.fullmatch(workspace) is None:
            return {
                "action_id": action_id,
                "action": action_type,
                "source_window": action.get("source_window"),
                "snapshot_identity": action.get("snapshot_identity"),
                "reason": "unsupported-non-numeric-workspace",
                "capability": "unsupported",
                "desired_workspace": workspace,
            }
    if action_type == "restore-fullscreen" and action.get("desired_fullscreen_mode") not in {0, 1}:
        return {
            "action_id": action_id,
            "action": action_type,
            "source_window": action.get("source_window"),
            "snapshot_identity": action.get("snapshot_identity"),
            "reason": "unsupported-fullscreen-mode",
            "capability": "unsupported",
            "desired_fullscreen_mode": action.get("desired_fullscreen_mode"),
        }
    if action_type in {"restore-scratchpad-hidden", "restore-scratchpad-visible"}:
        desired = action.get("desired")
        visibility = desired.get("visibility") if isinstance(desired, Mapping) else None
        expected = "hidden" if action_type.endswith("hidden") else "visible"
        if not isinstance(desired, Mapping) or desired.get("member") is not True or visibility != expected:
            return {
                "action_id": action_id,
                "action": action_type,
                "source_window": action.get("source_window"),
                "snapshot_identity": action.get("snapshot_identity"),
                "reason": "invalid-scratchpad-target",
                "capability": "unsupported",
            }
    return None


def capability_gate(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    live: Mapping[str, Any],
    *,
    planner_module: Any,
    tree_module: Any,
    desktop_entries: Sequence[Mapping[str, Any]],
    resolve_desktop_entry: Callable[..., dict[str, Any]],
    phase_observer: Callable[[str], None] | None = None,
    _allowed_match_resolutions: frozenset[str] = frozenset(),
) -> Mapping[str, Any]:
    """Examiner tout le plan avant la première mutation, sans exception partielle."""
    windows = _source_windows(source)
    findings: list[dict[str, Any]] = []
    for action in plan.get("actions", []):
        if not isinstance(action, Mapping):
            findings.append({
                "action_id": None, "action": None, "source_window": None,
                "reason": "invalid-action", "capability": "unsupported",
            })
            continue
        finding = _blocking_finding(
            action, allowed_match_resolutions=_allowed_match_resolutions
        )
        if finding is not None:
            findings.append(finding)
            continue
        saved = windows.get(str(action.get("source_window")))
        if saved is None:
            findings.append({
                "action_id": action.get("action_id"),
                "action": action.get("action"),
                "source_window": action.get("source_window"),
                "reason": "source-window-missing",
                "capability": "unsupported",
            })
            continue
        if action.get("action") == "launch-application":
            try:
                _validate_desktop_entry(
                    saved,
                    action,
                    desktop_entries=desktop_entries,
                    resolve_desktop_entry=resolve_desktop_entry,
                )
            except RestoreExecutionError as exc:
                findings.append({
                    "action_id": action.get("action_id"),
                    "action": action.get("action"),
                    "source_window": action.get("source_window"),
                    "reason": exc.reason,
                    "capability": "unsupported",
                })
        if action.get("action") == "reuse-window":
            live_window = action.get("live_window")
            if not isinstance(live_window, Mapping) or _runtime_con_id(live_window) is None:
                findings.append({
                    "action_id": action.get("action_id"),
                    "action": action.get("action"),
                    "source_window": action.get("source_window"),
                    "reason": "missing-runtime-con-id",
                    "capability": "unsupported",
                })
        if action.get("action") == "restore-scratchpad-visible":
            desired_workspace = saved.get("workspace")
            live_focus = live.get("focus")
            focused_workspace = live_focus.get("workspace") if isinstance(live_focus, Mapping) else None
            if (
                not isinstance(desired_workspace, str)
                or NUMERIC_WORKSPACE.fullmatch(desired_workspace) is None
                or focused_workspace != desired_workspace
            ):
                findings.append({
                    "action_id": action.get("action_id"),
                    "action": action.get("action"),
                    "source_window": action.get("source_window"),
                    "reason": "scratchpad-visible-requires-focused-target-workspace",
                    "capability": "unsupported",
                })
    try:
        planner_module.validate_restore_plan(plan)
    except Exception as exc:
        findings.append({
            "action_id": None, "action": None, "source_window": None,
            "reason": f"invalid-plan: {exc}", "capability": "unsupported",
        })
    # WHY: compiler contre le live avant les move-to-workspace utiliserait un
    # arbre déjà périmé. Le target seul est validé avant tout effet susceptible
    # de créer ou replacer une vue ; un plan composé uniquement de no-op de
    # réutilisation n'a aucune topologie à reconstruire.
    # CONTRACT: tout launch, move ou tree action déclenche ce gate, même si le
    # plan initial ne possède pas encore de tree diff pour une fenêtre absente.
    requires_target_tree = any(
        isinstance(action, Mapping)
        and action.get("action") in {
            "launch-application", "move-to-workspace", "restore-tree-position",
        }
        for action in plan.get("actions", [])
    )
    try:
        if phase_observer is not None:
            phase_observer("canonical-target-preflight")
        tree_compilation = (
            tree_module.canonical_target_preflight(source)
            if requires_target_tree
            else {"capability": "supported-subset", "workspaces": [], "operations": []}
        )
    except Exception as exc:
        findings.append({
            "action_id": None,
            "action": "restore-tree-position",
            "source_window": None,
            "reason": f"canonical-target-preflight: {exc}",
            "capability": "unsupported",
        })
        tree_compilation = {"capability": "unsupported", "workspaces": []}
    if phase_observer is not None:
        phase_observer("capability-gate")
    if findings:
        raise RestoreExecutionError(
            "RESTORE_BLOCKED_UNSUPPORTED_ACTION",
            json.dumps(findings, ensure_ascii=False, sort_keys=True),
        )
    return tree_compilation


@contextlib.contextmanager
def restore_lock(directory: Path) -> Iterator[None]:
    """Détenir un flock exclusif non bloquant sur un fichier privé persistant."""
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        directory_flags |= os.O_NOFOLLOW
    try:
        directory_fd = os.open(directory, directory_flags)
    except OSError as exc:
        raise RestoreExecutionError("RESTORE_LOCK_UNSAFE", f"répertoire sessions non sûr: {exc}") from exc
    if stat.S_IMODE(os.fstat(directory_fd).st_mode) != 0o700:
        os.close(directory_fd)
        raise RestoreExecutionError("RESTORE_LOCK_UNSAFE", "répertoire sessions non privé")
    flags = os.O_RDWR | os.O_CREAT | os.O_CLOEXEC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    lock_fd = -1
    try:
        try:
            lock_fd = os.open(RESTORE_LOCK_FILENAME, flags, 0o600, dir_fd=directory_fd)
        except OSError as exc:
            raise RestoreExecutionError("RESTORE_LOCK_UNSAFE", f"restore lock non sûr: {exc}") from exc
        info = os.fstat(lock_fd)
        if not stat.S_ISREG(info.st_mode):
            raise RestoreExecutionError("RESTORE_LOCK_UNSAFE", "restore lock non régulier")
        os.fchmod(lock_fd, 0o600)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RestoreExecutionError("RESTORE_ALREADY_RUNNING", "une restauration est déjà active") from exc
        yield
    finally:
        if lock_fd >= 0:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)
        os.close(directory_fd)


def _parse_sway_success(completed: Any) -> None:
    try:
        payload = json.loads(completed.stdout)
    except (AttributeError, TypeError, json.JSONDecodeError) as exc:
        raise RestoreExecutionError("RESTORE_SWAY_COMMAND_FAILED", "réponse swaymsg JSON invalide") from exc
    if not isinstance(payload, list) or not payload or not all(
        isinstance(item, Mapping) and item.get("success") is True for item in payload
    ):
        raise RestoreExecutionError("RESTORE_SWAY_COMMAND_FAILED", f"commande refusée: {payload!r}")


def _wait_for_launched_window(
    saved: Mapping[str, Any],
    before_ids: set[int],
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    timeout: float,
    monotonic: Callable[[], float],
    sleeper: Callable[[float], None],
) -> tuple[int, Mapping[str, Any]]:
    deadline = monotonic() + timeout
    while True:
        live = collector()
        candidates = [
            window
            for window in live.get("windows", [])
            if isinstance(window, Mapping)
            and _runtime_con_id(window) is not None
            and _runtime_con_id(window) not in before_ids
            and _compatible_match(planner_module, saved, window)
        ]
        if candidates:
            matches, _unmatched = planner_module.match_windows([saved], candidates)
            match = matches.get(str(saved.get("window_id")))
            if match is None:
                pass
            elif match.get("confidence") == "ambiguous":
                raise RestoreExecutionError(
                    "RESTORE_LAUNCH_AMBIGUOUS",
                    f"plusieurs nouvelles fenêtres indiscernables: {saved.get('window_id')}",
                )
            else:
                chosen = candidates[int(match["live_index"])]
                con_id = _runtime_con_id(chosen)
                if con_id is not None:
                    return con_id, chosen
        if monotonic() >= deadline:
            raise RestoreExecutionError(
                "RESTORE_LAUNCH_TIMEOUT",
                f"aucune nouvelle fenêtre compatible: {saved.get('window_id')}",
            )
        sleeper(POLL_INTERVAL_SECONDS)


def _action_status(action: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "action_id": action.get("action_id"),
        "action": action.get("action"),
        "source_window": action.get("source_window"),
        "status": "pending",
        "reason": None,
    }


def _wait_for_postcondition(
    saved: Mapping[str, Any],
    con_id: int,
    predicate: Callable[[Mapping[str, Any]], bool],
    failure_reason: str,
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    monotonic: Callable[[], float],
    sleeper: Callable[[float], None],
    allow_scratchpad: bool = False,
) -> Mapping[str, Any]:
    """Attendre brièvement la visibilité IPC d'une mutation déjà acceptée."""
    deadline = monotonic() + POSTCONDITION_TIMEOUT_SECONDS
    while True:
        candidate, _live = _revalidate_runtime(
            saved,
            con_id,
            collector=collector,
            planner_module=planner_module,
            allow_scratchpad=allow_scratchpad,
        )
        if predicate(candidate):
            return candidate
        if monotonic() >= deadline:
            raise RestoreExecutionError("RESTORE_POSTCONDITION_FAILED", failure_reason)
        sleeper(POLL_INTERVAL_SECONDS)


def _tree_argv(
    operation: Mapping[str, Any],
    runtime_by_source: Mapping[str, int],
    tree_module: Any,
    live: Mapping[str, Any] | None = None,
) -> list[str]:
    """Construire une commande fermée depuis une opération prévalidée."""
    tree_module.validate_operation(operation)
    source_id = str(operation["source_window"])
    con_id = runtime_by_source.get(source_id)
    if con_id is None:
        raise RestoreExecutionError("RESTORE_RUNTIME_DIVERGED", f"fenêtre arbre absente: {source_id}")
    kind = operation["operation"]
    if kind == "set-container-layout":
        command_layout = "stacking" if operation["layout"] == "stacked" else operation["layout"]
        if operation.get("scope") == "workspace":
            raise RestoreExecutionError(
                "RESTORE_TREE_OPERATION_INVALID",
                "layout workspace requiert une séquence IPC dédiée",
            )
        sway_operation = f"layout {command_layout}"
    elif kind == "set-split-orientation":
        sway_operation = "split horizontal" if operation["layout"] == "splith" else "split vertical"
    else:
        raise RestoreExecutionError("RESTORE_TREE_OPERATION_INVALID", "move-relative requiert un mark temporaire")
    return _direct_sway_command(con_id, sway_operation)


def _workspace_layout_argvs(
    operation: Mapping[str, Any],
    runtime_by_source: Mapping[str, int],
    live: Mapping[str, Any],
    tree_module: Any,
) -> list[list[str]]:
    """Construire la séquence bornée qui fixe le layout racine logique.

    WHY: dans Sway, ``layout`` appliqué avec une vue focalisée modifie son
    container parent et matérialise si besoin le porteur racine. Remonter le
    focus jusqu'au workspace fait au contraire cibler son parent et peut
    retourner ``success`` sans modifier la mosaïque.
    CONTRACT: l'ancre est revalidée dans le live frais, puis seules deux
    commandes IPC constantes sont émises : focus exact et layout fermé.
    """
    tree_module.validate_operation(operation)
    con_id = runtime_by_source.get(str(operation["source_window"]))
    if con_id is None:
        raise RestoreExecutionError("RESTORE_RUNTIME_DIVERGED", "ancre workspace absente")
    candidate = _find_con_id(live, con_id)
    if candidate is None:
        raise RestoreExecutionError("RESTORE_RUNTIME_DIVERGED", "ancre workspace absente")
    command_layout = "stacking" if operation["layout"] == "stacked" else operation["layout"]
    return [
        _direct_sway_command(con_id, "focus"),
        ["swaymsg", "-r", f"layout {command_layout}"],
    ]


def _all_live_marks(live: Mapping[str, Any]) -> set[str]:
    result: set[str] = set()
    for collection in (live.get("containers", []), live.get("windows", [])):
        for item in collection if isinstance(collection, list) else []:
            if isinstance(item, Mapping):
                result.update(mark for mark in item.get("marks", []) if isinstance(mark, str))
    return result


def _move_relative_with_mark(
    operation: Mapping[str, Any],
    runtime_by_source: Mapping[str, int],
    *,
    collector: Callable[[], dict[str, Any]],
    runner: Callable[[Sequence[str], float], Any],
    monotonic: Callable[[], float],
    sleeper: Callable[[float], None],
) -> int:
    """Insérer une vue après une référence exacte sans direction géométrique."""
    source_con = runtime_by_source.get(str(operation["source_window"]))
    reference_con = runtime_by_source.get(str(operation["reference_window"]))
    if source_con is None or reference_con is None or source_con == reference_con:
        raise RestoreExecutionError("RESTORE_RUNTIME_DIVERGED", "référence move-relative invalide")
    before = collector()
    existing = _all_live_marks(before)
    mark = ""
    for _attempt in range(8):
        candidate = f"__labfy_restore_{secrets.token_hex(8)}"
        if candidate not in existing:
            mark = candidate
            break
    if not mark:
        raise RestoreExecutionError("RESTORE_TEMPORARY_MARK_COLLISION", "aucun mark unique disponible")

    mark_created = False
    commands = 0
    try:
        completed = runner(_direct_sway_command(reference_con, f"mark --add {mark}"), 5.0)
        _parse_sway_success(completed)
        commands += 1
        mark_created = True
        marked = collector()
        reference = _find_con_id(marked, reference_con)
        if reference is None or mark not in reference.get("marks", []):
            raise RestoreExecutionError("RESTORE_POSTCONDITION_FAILED", "mark temporaire absent")
        completed = runner(_direct_sway_command(source_con, f"move container to mark {mark}"), 5.0)
        _parse_sway_success(completed)
        commands += 1
    finally:
        if mark_created:
            try:
                completed = runner(_direct_sway_command(reference_con, f"unmark {mark}"), 5.0)
                _parse_sway_success(completed)
                commands += 1
            except (OSError, subprocess.SubprocessError, RestoreExecutionError):
                # Le caller vérifiera l'absence du mark ; l'erreur originale
                # reste prioritaire si le move lui-même a échoué.
                pass
    deadline = monotonic() + POSTCONDITION_TIMEOUT_SECONDS
    while True:
        after = collector()
        if mark not in _all_live_marks(after):
            return commands
        if monotonic() >= deadline:
            raise RestoreExecutionError("RESTORE_TEMPORARY_MARK_LEAK", mark)
        sleeper(POLL_INTERVAL_SECONDS)


def _execute_tree_compilation(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    compilation: Mapping[str, Any],
    runtime_by_source: Mapping[str, int],
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    tree_module: Any,
    runner: Callable[[Sequence[str], float], Any],
    monotonic: Callable[[], float],
    sleeper: Callable[[float], None],
    phase_observer: Callable[[str], None] | None = None,
    tree_observer: Callable[[Mapping[str, Any]], None] | None = None,
) -> int:
    """Exécuter et recompiler le bytecode typé après chaque mutation."""
    source_windows = _source_windows(source)
    last_fingerprint: dict[str, Any] = {}
    commands = 0
    current_compilation = copy.deepcopy(compilation)
    initial_operation_count = len(current_compilation.get("operations", []))
    max_steps = max(16, initial_operation_count * 4 + 8)
    steps = 0
    while current_compilation.get("operations"):
        if phase_observer is not None:
            phase_observer("tree-apply")
        steps += 1
        if steps > max_steps:
            raise RestoreExecutionError(
                "RESTORE_POSTCONDITION_FAILED", "recompilation arbre non convergente"
            )
        operation = current_compilation["operations"][0]
        workspace = str(operation["workspace"])
        source_window = operation.get("source_window")
        reference_window = operation.get("reference_window")
        before = collector()
        for source_id, con_id in runtime_by_source.items():
            saved = source_windows.get(source_id)
            if saved is not None and saved.get("workspace") == workspace:
                candidate = _find_con_id(before, con_id)
                if candidate is None or not _compatible_match(planner_module, saved, candidate):
                    raise RestoreExecutionError(
                        "RESTORE_RUNTIME_DIVERGED",
                        f"inventaire arbre modifié: {source_id}",
                    )
        fingerprint = tree_module.tree_fingerprint(before, workspace, runtime_by_source)
        if workspace in last_fingerprint and fingerprint != last_fingerprint[workspace]:
            raise RestoreExecutionError(
                "RESTORE_TREE_DRIFTED",
                f"arbre modifié entre deux opérations: workspace {workspace}",
            )
        if operation["operation"] == "move-relative":
            commands += _move_relative_with_mark(
                operation,
                runtime_by_source,
                collector=collector,
                runner=runner,
                monotonic=monotonic,
                sleeper=sleeper,
            )
        elif operation["operation"] == "set-container-layout" and operation.get("scope") == "workspace":
            for argv in _workspace_layout_argvs(
                operation, runtime_by_source, before, tree_module
            ):
                completed = runner(argv, 5.0)
                _parse_sway_success(completed)
                commands += 1
        else:
            completed = runner(_tree_argv(operation, runtime_by_source, tree_module, before), 5.0)
            _parse_sway_success(completed)
            commands += 1
        deadline = monotonic() + POSTCONDITION_TIMEOUT_SECONDS
        while True:
            after = collector()
            changed = tree_module.tree_fingerprint(after, workspace, runtime_by_source)
            if changed != fingerprint:
                last_fingerprint[workspace] = changed
                break
            if monotonic() >= deadline:
                if tree_observer is not None:
                    tree_observer({
                        "tree_operation": operation["operation"],
                        "source_window": source_window,
                        "reference_window": reference_window,
                        "workspace": workspace,
                        "fingerprint_before": _fingerprint_digest(fingerprint),
                        "fingerprint_after": _fingerprint_digest(changed),
                        "recompile_result": "error",
                        "error_code": "RESTORE_POSTCONDITION_FAILED",
                    })
                raise RestoreExecutionError(
                    "RESTORE_POSTCONDITION_FAILED",
                    f"opération arbre sans effet observable: {operation['operation']}",
                )
            sleeper(POLL_INTERVAL_SECONDS)

        # WHY: une opération de layout peut rendre les opérations suivantes
        # obsolètes (notamment avec autotiling). Continuer une liste compilée
        # sur l'ancien arbre produirait un faux échec ou une mutation inutile.
        # CONTRACT: chaque étape repart du live relu et du même target source.
        try:
            if phase_observer is not None:
                phase_observer("tree-compile")
            current_compilation = tree_module.compile_tree_restore(source, after, plan)
            tree_module.validate_compilation(current_compilation)
        except Exception as exc:
            if tree_observer is not None:
                tree_observer({
                    "tree_operation": operation["operation"],
                    "source_window": source_window,
                    "reference_window": reference_window,
                    "workspace": workspace,
                    "fingerprint_before": _fingerprint_digest(fingerprint),
                    "fingerprint_after": _fingerprint_digest(changed),
                    "recompile_result": "error",
                    "error_code": "RESTORE_POSTCONDITION_FAILED",
                })
            raise RestoreExecutionError(
                "RESTORE_POSTCONDITION_FAILED",
                f"recompilation arbre intermédiaire impossible: {exc}",
            ) from exc
        if tree_observer is not None:
            tree_observer({
                "tree_operation": operation["operation"],
                "source_window": source_window,
                "reference_window": reference_window,
                "workspace": workspace,
                "fingerprint_before": _fingerprint_digest(fingerprint),
                "fingerprint_after": _fingerprint_digest(changed),
                "recompile_result": "success",
                "error_code": None,
            })

    final_live = collector()
    for workspace, expected_fingerprint in last_fingerprint.items():
        if tree_module.tree_fingerprint(
            final_live, workspace, runtime_by_source
        ) != expected_fingerprint:
            raise RestoreExecutionError(
                "RESTORE_TREE_DRIFTED",
                f"arbre modifié avant vérification finale: workspace {workspace}",
            )
    try:
        remaining = tree_module.compile_tree_restore(source, final_live, plan)
        tree_module.validate_compilation(remaining)
    except Exception as exc:
        raise RestoreExecutionError("RESTORE_POSTCONDITION_FAILED", f"arbre final invalide: {exc}") from exc
    if remaining.get("operations"):
        raise RestoreExecutionError("RESTORE_POSTCONDITION_FAILED", "arbre cible non atteint")
    for workspace in remaining.get("workspaces", []):
        if workspace.get("target_tree") != workspace.get("live_tree"):
            raise RestoreExecutionError("RESTORE_POSTCONDITION_FAILED", "topologie finale différente")
    return commands


def _execute_plan_actions(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    desktop_entries: Sequence[Mapping[str, Any]],
    resolve_desktop_entry: Callable[..., dict[str, Any]],
    runner: Callable[[Sequence[str], float], Any] = _default_runner,
    timeout: float = DEFAULT_WINDOW_TIMEOUT_SECONDS,
    monotonic: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
    tree_module: Any | None = None,
    phase_observer: Callable[[str], None] | None = None,
    launch_cohorts: Sequence[Mapping[str, Any]] = (),
    tree_observer: Callable[[Mapping[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Appliquer séquentiellement un plan déjà préflighté et arrêter au premier écart."""
    tree_module = _load_tree_compiler() if tree_module is None else tree_module
    preflight_live = collector()
    tree_compilation, plan = final_capability_gate(
        source,
        plan,
        preflight_live,
        launch_cohorts,
        planner_module=planner_module,
        tree_module=tree_module,
        desktop_entries=desktop_entries,
        resolve_desktop_entry=resolve_desktop_entry,
        phase_observer=phase_observer,
    )
    windows = _source_windows(source)
    statuses = [_action_status(action) for action in plan["actions"]]
    runtime_by_source: dict[str, int] = {}
    initial_ids = {
        con_id
        for window in plan.get("live", {}).get("windows", [])
        if isinstance(window, Mapping)
        for con_id in [_runtime_con_id(window)]
        if con_id is not None
    }
    applications_launched = 0
    mutating_commands = 0
    stopped_reason: str | None = None
    tree_executed = False
    operation_counts = {
        "windows_reused": 0,
        "workspace_moves": 0,
        "tree_operations": 0,
        "floating_operations": 0,
        "fullscreen_operations": 0,
        "scratchpad_operations": 0,
        "focus_operations": 0,
    }

    for action, status in zip(plan["actions"], statuses):
        action_type = action["action"]
        source_id = str(action["source_window"])
        saved = windows[source_id]
        try:
            if action_type == "reuse-window":
                if phase_observer is not None:
                    phase_observer("initial-global-match")
                con_id = _runtime_con_id(action["live_window"])
                assert con_id is not None
                saved_scratchpad = saved.get("scratchpad")
                _revalidate_runtime(
                    saved,
                    con_id,
                    collector=collector,
                    planner_module=planner_module,
                    allow_scratchpad=(
                        isinstance(saved_scratchpad, Mapping)
                        and saved_scratchpad.get("member") is True
                    ),
                )
                runtime_by_source[source_id] = con_id
                operation_counts["windows_reused"] += 1
                status.update(status="success", reason="fenêtre live réutilisée et revalidée")
            elif action_type == "skip-autostart-managed":
                status.update(status="skipped", reason="lancement possédé par sway-autostart")
            elif action_type == "await-cohort-window":
                status.update(status="skipped", reason="membre de cohorte résolu par rematching global")
            elif action_type == "launch-application":
                desktop_entry = _validate_desktop_entry(
                    saved,
                    action,
                    desktop_entries=desktop_entries,
                    resolve_desktop_entry=resolve_desktop_entry,
                )
                # CONTRACT: l'inventaire de référence est pris immédiatement
                # avant le lancement, et non réutilisé depuis le plan. Toute
                # apparition/disparition imprévue depuis le plan force l'arrêt.
                before_launch = collector()
                before_launch_ids = {
                    con_id
                    for window in before_launch.get("windows", [])
                    if isinstance(window, Mapping)
                    for con_id in [_runtime_con_id(window)]
                    if con_id is not None
                }
                expected_ids = initial_ids | set(runtime_by_source.values())
                if before_launch_ids != expected_ids:
                    raise RestoreExecutionError(
                        "RESTORE_RUNTIME_DIVERGED",
                        "inventaire con_id modifié avant lancement",
                    )
                completed = runner(_direct_uwsm_command(desktop_entry), timeout)
                if getattr(completed, "returncode", 0) not in {None, 0}:
                    raise RestoreExecutionError("RESTORE_LAUNCH_FAILED", f"uwsm a retourné {completed.returncode}")
                applications_launched += 1
                con_id, _window = _wait_for_launched_window(
                    saved,
                    before_launch_ids,
                    collector=collector,
                    planner_module=planner_module,
                    timeout=timeout,
                    monotonic=monotonic,
                    sleeper=sleeper,
                )
                runtime_by_source[source_id] = con_id
                status.update(status="success", reason=f"nouvelle fenêtre compatible con_id={con_id}")
            else:
                con_id = runtime_by_source.get(source_id)
                if con_id is None:
                    raise RestoreExecutionError(
                        "RESTORE_RUNTIME_DIVERGED",
                        f"aucun con_id validé pour {source_id}",
                    )
                saved_scratchpad = saved.get("scratchpad")
                _revalidate_runtime(
                    saved,
                    con_id,
                    collector=collector,
                    planner_module=planner_module,
                    allow_scratchpad=(
                        isinstance(saved_scratchpad, Mapping)
                        and saved_scratchpad.get("member") is True
                    ),
                )
                if action_type == "restore-tree-position":
                    if not tree_executed:
                        with _suspend_autotiling_for_tree(runner is _default_runner):
                            tree_live = collector()
                            try:
                                if phase_observer is not None:
                                    phase_observer("tree-compile")
                                tree_compilation = tree_module.compile_tree_restore(
                                    source, tree_live, plan
                                )
                                tree_module.validate_compilation(tree_compilation)
                            except Exception as exc:
                                raise RestoreExecutionError(
                                    "RESTORE_TREE_DRIFTED",
                                    f"compilation post-move impossible: {exc}",
                                ) from exc
                            tree_commands = _execute_tree_compilation(
                                source,
                                plan,
                                tree_compilation,
                                runtime_by_source,
                                collector=collector,
                                planner_module=planner_module,
                                tree_module=tree_module,
                                runner=runner,
                                monotonic=monotonic,
                                sleeper=sleeper,
                                phase_observer=phase_observer,
                                tree_observer=tree_observer,
                            )
                        mutating_commands += tree_commands
                        operation_counts["tree_operations"] += tree_commands
                        tree_executed = True
                    status.update(status="success", reason="topologie Sway cible confirmée")
                    continue
                if action_type == "move-to-workspace":
                    if phase_observer is not None:
                        phase_observer("workspace-moves")
                    workspace = str(int(action["desired_workspace"]))
                    operation = f"move container to workspace number {workspace}"
                elif action_type == "restore-floating":
                    if phase_observer is not None:
                        phase_observer("floating")
                    operation = "floating enable" if action["desired_floating"] else "floating disable"
                elif action_type == "restore-fullscreen":
                    if phase_observer is not None:
                        phase_observer("fullscreen")
                    operation = "fullscreen enable" if action["desired_fullscreen_mode"] == 1 else "fullscreen disable"
                elif action_type in {"restore-scratchpad-hidden", "restore-scratchpad-visible"}:
                    if phase_observer is not None:
                        phase_observer("scratchpad")
                    current = collector()
                    candidate = _find_con_id(current, con_id)
                    if candidate is None or not _compatible_match(planner_module, saved, candidate):
                        raise RestoreExecutionError("RESTORE_RUNTIME_DIVERGED", f"scratchpad cible absente: {con_id}")
                    scratch = candidate.get("scratchpad")
                    scratch = scratch if isinstance(scratch, Mapping) else {}
                    must_hide = (
                        action_type == "restore-scratchpad-hidden"
                        and scratch.get("visibility") != "hidden"
                    )
                    must_admit = (
                        action_type == "restore-scratchpad-visible"
                        and scratch.get("member") is not True
                    )
                    if must_hide or must_admit:
                        completed = runner(_direct_sway_command(con_id, "move scratchpad"), 5.0)
                        _parse_sway_success(completed)
                        mutating_commands += 1
                        operation_counts["scratchpad_operations"] += 1
                        _wait_for_postcondition(
                            saved,
                            con_id,
                            lambda item: isinstance(item.get("scratchpad"), Mapping)
                            and item["scratchpad"].get("member") is True
                            and item["scratchpad"].get("visibility") == "hidden",
                            "fenêtre non déplacée vers le scratchpad caché",
                            collector=collector,
                            planner_module=planner_module,
                            monotonic=monotonic,
                            sleeper=sleeper,
                            allow_scratchpad=True,
                        )
                        scratch = {"member": True, "visibility": "hidden"}
                    if (
                        action_type == "restore-scratchpad-visible"
                        and scratch.get("visibility") != "visible"
                    ):
                        completed = runner(_direct_sway_command(con_id, "scratchpad show"), 5.0)
                        _parse_sway_success(completed)
                        mutating_commands += 1
                        operation_counts["scratchpad_operations"] += 1
                        _wait_for_postcondition(
                            saved,
                            con_id,
                            lambda item: isinstance(item.get("scratchpad"), Mapping)
                            and item["scratchpad"].get("member") is True
                            and item["scratchpad"].get("visibility") == "visible",
                            "fenêtre scratchpad ciblée non visible",
                            collector=collector,
                            planner_module=planner_module,
                            monotonic=monotonic,
                            sleeper=sleeper,
                            allow_scratchpad=True,
                        )
                    status.update(status="success", reason="scratchpad ciblé confirmé")
                    continue
                else:
                    if phase_observer is not None:
                        phase_observer("focus")
                    operation = "focus"
                completed = runner(_direct_sway_command(con_id, operation), 5.0)
                _parse_sway_success(completed)
                mutating_commands += 1
                if action_type == "move-to-workspace":
                    operation_counts["workspace_moves"] += 1
                elif action_type == "restore-floating":
                    operation_counts["floating_operations"] += 1
                elif action_type == "restore-fullscreen":
                    operation_counts["fullscreen_operations"] += 1
                elif action_type == "restore-focus":
                    operation_counts["focus_operations"] += 1
                if action_type == "move-to-workspace":
                    predicate = lambda item: item.get("workspace") == workspace
                    failure_reason = "workspace cible non atteint"
                elif action_type == "restore-floating":
                    predicate = lambda item: bool(item.get("floating")) == bool(action["desired_floating"])
                    failure_reason = "état floating non atteint"
                elif action_type == "restore-fullscreen":
                    predicate = lambda item: int(item.get("fullscreen_mode") or 0) == action["desired_fullscreen_mode"]
                    failure_reason = "état fullscreen non atteint"
                else:
                    predicate = lambda item: bool(item.get("focused"))
                    failure_reason = "focus cible non atteint"
                _wait_for_postcondition(
                    saved,
                    con_id,
                    predicate,
                    failure_reason,
                    collector=collector,
                    planner_module=planner_module,
                    monotonic=monotonic,
                    sleeper=sleeper,
                )
                status.update(status="success", reason="postcondition Sway confirmée")
        except (OSError, subprocess.SubprocessError, RestoreExecutionError, AssertionError) as exc:
            if isinstance(exc, RestoreExecutionError):
                stopped_reason = str(exc)
            else:
                stopped_reason = f"RESTORE_EXTERNAL_COMMAND_FAILED: {exc}"
            status.update(status="failed", reason=stopped_reason)
            break

    final_tree_verification: Mapping[str, Any] | None = None
    declared_trees = any(
        isinstance(workspace, Mapping) and isinstance(workspace.get("roots"), Mapping)
        for workspace in source.get("workspaces", [])
    )
    if stopped_reason is None and phase_observer is not None:
        phase_observer("final-verification")
    if stopped_reason is None and declared_trees:
        try:
            # CONTRACT: un succès production prouve l'égalité canonique sur
            # tous les workspaces numériques matchés, même si aucun tree op
            # n'était nécessaire. Cette relecture reste après toutes les
            # mutations ; le focus demeure donc la dernière mutation.
            final_tree_verification = tree_module.compile_tree_restore(
                source,
                collector(),
                plan,
                include_all_matched=True,
            )
            tree_module.validate_compilation(final_tree_verification)
            if final_tree_verification.get("operations"):
                raise RestoreExecutionError(
                    "RESTORE_POSTCONDITION_FAILED", "arbre canonique final non atteint"
                )
            for workspace in final_tree_verification.get("workspaces", []):
                if workspace.get("target_tree") != workspace.get("live_tree"):
                    raise RestoreExecutionError(
                        "RESTORE_POSTCONDITION_FAILED", "topologie canonique finale différente"
                    )
        except Exception as exc:
            stopped_reason = str(exc) if isinstance(exc, RestoreExecutionError) else (
                f"RESTORE_POSTCONDITION_FAILED: vérification canonique finale impossible: {exc}"
            )

    return {
        "actions": statuses,
        "applications_launched": applications_launched,
        "mutating_commands_executed": mutating_commands,
        "status": "failed" if stopped_reason else "success",
        "reason": stopped_reason,
        "runtime_windows": dict(sorted(runtime_by_source.items())),
        "final_tree_verification": copy.deepcopy(final_tree_verification),
        "operation_counts": operation_counts,
    }


def _desktop_entry_record(
    desktop_entry: str,
    desktop_entries: Sequence[Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    return next(
        (
            item for item in desktop_entries
            if item.get("desktop_entry") == desktop_entry
        ),
        None,
    )


def effective_restore_adapter(
    saved: Mapping[str, Any],
    desktop_entries: Sequence[Mapping[str, Any]],
) -> str:
    """Résoudre la politique runtime sans réécrire le snapshot historique."""
    identity = saved.get("restore_identity")
    identity = identity if isinstance(identity, Mapping) else {}
    desktop_entry = identity.get("desktop_entry")
    entry = _desktop_entry_record(str(desktop_entry), desktop_entries) if desktop_entry else None
    categories = entry.get("categories", ()) if entry is not None else ()
    if isinstance(categories, str):
        categories = tuple(item for item in categories.split(";") if item)
    if isinstance(categories, Sequence) and "WebBrowser" in categories:
        return "browser"
    adapter = saved.get("restore_adapter")
    if adapter in {"terminal", "browser", "generic-desktop"}:
        return str(adapter)
    return "generic-desktop"


def _cohort_key(
    saved: Mapping[str, Any],
    desktop_entries: Sequence[Mapping[str, Any]],
) -> tuple[str, str, str, str | None]:
    identity = saved.get("restore_identity")
    identity = identity if isinstance(identity, Mapping) else {}
    desktop_entry = str(identity.get("desktop_entry") or "")
    app_id = identity.get("app_id") or saved.get("app_id")
    xwayland = saved.get("xwayland")
    xwayland = xwayland if isinstance(xwayland, Mapping) else {}
    class_name = identity.get("class") or xwayland.get("class")
    instance = identity.get("instance") or xwayland.get("instance")
    # CONTRACT: app_id et class sont les preuves fortes. L'instance n'affine
    # qu'une identité XWayland fondée sur class ; PID, con_id et titre sont exclus.
    if isinstance(app_id, str) and app_id:
        strong = f"app_id:{app_id.casefold()}"
        relevant_instance = None
    elif isinstance(class_name, str) and class_name:
        strong = f"class:{class_name.casefold()}"
        relevant_instance = instance.casefold() if isinstance(instance, str) and instance else None
    else:
        strong = "desktop-entry-only"
        relevant_instance = None
    return (
        desktop_entry.casefold(),
        strong,
        effective_restore_adapter(saved, desktop_entries),
        relevant_instance,
    )


def build_launch_cohorts(
    source: Mapping[str, Any],
    desktop_entries: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Construire des cohortes déterministes avec un unique launch owner."""
    grouped: dict[tuple[str, str, str, str | None], list[Mapping[str, Any]]] = {}
    for saved in source.get("windows", []):
        if not isinstance(saved, Mapping):
            continue
        classification = saved.get("classification")
        classification = classification if isinstance(classification, Mapping) else {}
        identity = saved.get("restore_identity")
        identity = identity if isinstance(identity, Mapping) else {}
        if (
            classification.get("category") != "user-application"
            or identity.get("confidence") != "exact"
            or not isinstance(identity.get("desktop_entry"), str)
        ):
            continue
        grouped.setdefault(_cohort_key(saved, desktop_entries), []).append(saved)
    cohorts: list[dict[str, Any]] = []
    for key in sorted(grouped):
        members = sorted(grouped[key], key=lambda item: str(item.get("window_id")))
        cohorts.append({
            "key": list(key),
            "desktop_entry": members[0]["restore_identity"]["desktop_entry"],
            "effective_restore_adapter": key[2],
            "target_window_count": len(members),
            "launch_owner": str(members[0].get("window_id")),
            "source_windows": [str(item.get("window_id")) for item in members],
        })
    return cohorts


def _global_matches(
    source: Mapping[str, Any],
    live: Mapping[str, Any],
    planner_module: Any,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    saved = [item for item in source.get("windows", []) if isinstance(item, Mapping)]
    current = [item for item in live.get("windows", []) if isinstance(item, Mapping)]
    return planner_module.match_windows(saved, current)


def _cohort_signature(
    cohort: Mapping[str, Any],
    source: Mapping[str, Any],
    live: Mapping[str, Any],
    planner_module: Any,
) -> tuple[int, ...]:
    windows = _source_windows(source)
    owner = windows[str(cohort["launch_owner"])]
    result: list[int] = []
    for candidate in live.get("windows", []):
        if not isinstance(candidate, Mapping) or not _compatible_match(planner_module, owner, candidate):
            continue
        con_id = _runtime_con_id(candidate)
        if con_id is not None:
            result.append(con_id)
    return tuple(sorted(result))


def _stabilize_cohort(
    cohort: Mapping[str, Any],
    source: Mapping[str, Any],
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    timeout: float,
    sleeper: Callable[[float], None],
) -> dict[str, Any]:
    """Attendre une signature compatible inchangée pendant la quiet period."""
    quiet_polls = max(1, int(COHORT_QUIET_PERIOD_SECONDS / POLL_INTERVAL_SECONDS + 0.999))
    max_polls = max(quiet_polls + 1, int(timeout / POLL_INTERVAL_SECONDS) + 1)
    previous: tuple[int, ...] | None = None
    unchanged = 0
    last_live: dict[str, Any] | None = None
    for _poll in range(max_polls):
        last_live = collector()
        signature = _cohort_signature(cohort, source, last_live, planner_module)
        if signature == previous:
            unchanged += 1
        else:
            previous = signature
            unchanged = 0
        if unchanged >= quiet_polls:
            return last_live
        sleeper(POLL_INTERVAL_SECONDS)
    raise RestoreExecutionError(
        "RESTORE_COHORT_STABILIZATION_TIMEOUT",
        f"cohorte instable: {cohort['desktop_entry']}",
    )


def _stabilize_browser_cohort(
    cohort: Mapping[str, Any],
    source: Mapping[str, Any],
    before_ids: set[int],
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    sleeper: Callable[[float], None],
) -> tuple[dict[str, Any], list[int]]:
    """Attendre la restauration native Firefox sans conclure sur son bootstrap.

    WHY: Firefox peut publier une première fenêtre, puis recréer ses fenêtres
    historiques plusieurs secondes plus tard. Une quiet period générique sur
    la première vue transformerait ce délai normal en faux résultat 1/N.
    CONTRACT: après l'unique launch, une cardinalité sous la cible consomme le
    timeout browser complet ; dès N vues, la signature doit rester inchangée
    pendant 1,5 s. La toute première signature non vide est la seule origine
    admissible de l'identité bootstrap de cette tentative.
    INVARIANT: aucun PID, titre, URL ou état interne Firefox n'est observé.
    """
    expected = int(cohort["target_window_count"])
    quiet_polls = max(
        1, int(BROWSER_QUIET_PERIOD_SECONDS / POLL_INTERVAL_SECONDS + 0.999)
    )
    max_polls = max(
        quiet_polls + 1,
        int(BROWSER_STABILIZATION_TIMEOUT_SECONDS / POLL_INTERVAL_SECONDS) + 1,
    )
    previous: tuple[int, ...] | None = None
    unchanged = 0
    first_new_signature: tuple[int, ...] | None = None
    last_live: dict[str, Any] | None = None
    for _poll in range(max_polls):
        last_live = collector()
        signature = _cohort_signature(cohort, source, last_live, planner_module)
        new_signature = tuple(item for item in signature if item not in before_ids)
        if first_new_signature is None and new_signature:
            first_new_signature = new_signature
        if signature == previous:
            unchanged += 1
        else:
            previous = signature
            unchanged = 0
        if len(signature) >= expected and unchanged >= quiet_polls:
            return last_live, list(first_new_signature or ())
        sleeper(POLL_INTERVAL_SECONDS)
    if last_live is None:
        last_live = collector()
    # Une cohorte stable mais incomplète est un résultat métier final, pas un
    # timeout de polling : l'appelant émet le code browser dédié sans retry.
    return last_live, list(first_new_signature or ())


def _cohort_match_count(
    cohort: Mapping[str, Any],
    matches: Mapping[str, Any],
) -> int:
    return sum(source_id in matches for source_id in cohort["source_windows"])


def _incomplete_error(cohort: Mapping[str, Any], observed: int) -> RestoreExecutionError:
    expected = int(cohort["target_window_count"])
    payload = {
        "desktop_entry": cohort["desktop_entry"],
        "adapter": cohort["effective_restore_adapter"],
        "expected": expected,
        "observed": observed,
        "missing": expected - observed,
    }
    return RestoreExecutionError(
        "RESTORE_APPLICATION_WINDOWS_INCOMPLETE",
        json.dumps(payload, ensure_ascii=False, sort_keys=True),
    )


def _browser_incomplete_error(
    cohort: Mapping[str, Any], observed: int, bootstrap_con_ids: Sequence[int]
) -> RestoreExecutionError:
    """Terminer un browser 1/N sans retry ni workflow utilisateur de reprise."""
    payload = {
        "desktop_entry": cohort["desktop_entry"],
        "adapter": "browser",
        "expected": int(cohort["target_window_count"]),
        "observed": observed,
        "bootstrap_windows": len(bootstrap_con_ids),
    }
    return RestoreExecutionError(
        "RESTORE_BROWSER_WINDOWS_INCOMPLETE",
        json.dumps(payload, ensure_ascii=False, sort_keys=True),
    )


def _browser_runtime_cohort(
    cohort: Mapping[str, Any], bootstrap_con_ids: Sequence[int], phase: str
) -> dict[str, Any]:
    """Construire l'unique état runtime browser autorisé, sans contenu."""
    return {
        "cohort_id": "|".join(str(item) for item in cohort["key"]),
        "desktop_entry": str(cohort["desktop_entry"]),
        "adapter": "browser",
        "expected": int(cohort["target_window_count"]),
        "observed": 0,
        "bootstrap_con_ids": sorted(set(int(item) for item in bootstrap_con_ids)),
        "phase": phase,
    }


def _browser_bootstrap_proof(
    cohort: Mapping[str, Any],
    source: Mapping[str, Any],
    live: Mapping[str, Any],
    bootstrap_con_ids: Sequence[int],
    planner_module: Any,
) -> dict[str, Any]:
    """Prouver un extra par exclusion du bootstrap et bijection globale fraîche.

    CONTRACT: le bootstrap doit être enregistré, compatible, exclu de tous les
    matches source, et les N autres vues doivent former une bijection complète.
    INVARIANT: un PID, un titre seul ou la cardinalité 3/2 n'autorisent rien.
    """
    source_by_id = _source_windows(source)
    saved = [source_by_id[item] for item in cohort["source_windows"]]
    owner = source_by_id[str(cohort["launch_owner"])]
    compatible = [
        item for item in live.get("windows", [])
        if isinstance(item, Mapping) and _compatible_match(planner_module, owner, item)
    ]
    bootstrap_ids = set(bootstrap_con_ids)
    bootstrap = [item for item in compatible if _runtime_con_id(item) in bootstrap_ids]
    expected = int(cohort["target_window_count"])
    if len(bootstrap) != 1 or len(compatible) != expected + 1:
        return {"proven": False, "reason": "browser-bootstrap-cardinality-ambiguous"}
    bootstrap_id = _runtime_con_id(bootstrap[0])
    others = [item for item in compatible if _runtime_con_id(item) != bootstrap_id]
    matches, unmatched = planner_module.match_windows(saved, others)
    if len(matches) != expected or unmatched:
        return {"proven": False, "reason": "browser-historical-matching-incomplete"}
    matched_indices = {int(item["live_index"]) for item in matches.values()}
    if matched_indices != set(range(len(others))):
        return {"proven": False, "reason": "browser-unmatched-live-ambiguous"}
    return {
        "proven": True,
        "bootstrap_con_id": bootstrap_id,
        "matched": expected,
        "matched_con_ids": sorted(
            int(_runtime_con_id(others[int(item["live_index"])])) for item in matches.values()
        ),
    }


def _cleanup_proven_browser_extra(
    cohort: Mapping[str, Any],
    source: Mapping[str, Any],
    live: Mapping[str, Any],
    bootstrap_con_ids: Sequence[int],
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    runner: Callable[[Sequence[str], float], Any],
    monotonic: Callable[[], float],
    sleeper: Callable[[float], None],
    event_observer: Callable[[Mapping[str, Any]], None] | None,
    browser_runtime: dict[str, Any],
) -> tuple[dict[str, Any], int]:
    """Fermer l'unique bootstrap prouvée dans la tentative courante.

    WHY: en mode natif Firefox peut conserver la première fenêtre créée par le
    launch en plus des N fenêtres historiques. Cette vue appartient à Labfy et
    n'a aucune place dans le snapshot cible.
    CONTRACT: la preuve STEP19M est recalculée immédiatement avant l'unique
    ``[con_id=…] kill``. Toute ambiguïté échoue sans fermer quoi que ce soit.
    INVARIANT: aucune confirmation, aucun PID et aucun second launch ne sont
    nécessaires ; seuls le con_id frais et la bijection globale font autorité.
    """
    proof = _browser_bootstrap_proof(
        cohort, source, live, bootstrap_con_ids, planner_module
    )
    if not proof.get("proven"):
        raise RestoreExecutionError(
            "RESTORE_LAUNCH_AMBIGUOUS",
            str(proof.get("reason", "browser-bootstrap-extra-non-prouve")),
        )
    extra_id = int(proof["bootstrap_con_id"])
    browser_runtime["phase"] = "browser-bootstrap-extra"
    if event_observer is not None:
        event_observer({
            "event": "browser-bootstrap-extra", "phase": "global-rematch",
            "cohort_id": browser_runtime["cohort_id"],
            "desktop_entry": browser_runtime["desktop_entry"],
            "adapter": "browser", "expected": browser_runtime["expected"],
            "observed": len(_cohort_signature(cohort, source, live, planner_module)),
            "bootstrap_con_ids": [extra_id],
        })

    fresh = collector()
    fresh_proof = _browser_bootstrap_proof(
        cohort, source, fresh, bootstrap_con_ids, planner_module
    )
    if not fresh_proof.get("proven") or fresh_proof.get("bootstrap_con_id") != extra_id:
        raise RestoreExecutionError(
            "RESTORE_RUNTIME_DIVERGED", "preuve bootstrap modifiée avant fermeture"
        )
    if event_observer is not None:
        event_observer({
            "event": "browser-bootstrap-cleanup-proven", "phase": "global-rematch",
            "cohort_id": browser_runtime["cohort_id"],
            "desktop_entry": browser_runtime["desktop_entry"],
            "adapter": "browser", "expected": browser_runtime["expected"],
            "observed": len(_cohort_signature(cohort, source, fresh, planner_module)),
            "bootstrap_con_ids": [extra_id],
        })
    completed = runner(_direct_sway_command(extra_id, "kill"), 5.0)
    _parse_sway_success(completed)
    deadline = monotonic() + POSTCONDITION_TIMEOUT_SECONDS
    while True:
        after = collector()
        if _find_con_id(after, extra_id) is None:
            break
        if monotonic() >= deadline:
            raise RestoreExecutionError(
                "RESTORE_POSTCONDITION_FAILED", "bootstrap ciblé toujours présent"
            )
        sleeper(POLL_INTERVAL_SECONDS)
    signature = _cohort_signature(cohort, source, after, planner_module)
    matches, _unmatched = _global_matches(source, after, planner_module)
    expected = int(cohort["target_window_count"])
    if len(signature) != expected or _cohort_match_count(cohort, matches) != expected:
        raise RestoreExecutionError(
            "RESTORE_POSTCONDITION_FAILED", "rematching browser incomplet après cleanup"
        )
    browser_runtime["observed"] = expected
    browser_runtime["phase"] = "browser-bootstrap-cleanup-complete"
    if event_observer is not None:
        event_observer({
            "event": "browser-bootstrap-cleanup-complete", "phase": "global-rematch",
            "cohort_id": browser_runtime["cohort_id"],
            "desktop_entry": browser_runtime["desktop_entry"],
            "adapter": "browser", "expected": expected, "observed": expected,
            "bootstrap_con_ids": [extra_id],
        })
    return after, 1


def _authorize_complete_cohort_matches(
    plan: Mapping[str, Any],
    cohorts: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Qualifier une bijection intra-cohorte complète sans augmenter sa confiance.

    Plusieurs fenêtres d'une même application n'ont souvent aucune identité
    persistante distincte. Une fois la cohorte complète, le matcher global
    one-to-one fournit néanmoins un bijection stable ; elle est utilisable pour
    la topologie sans promouvoir titre, PID ou con_id au rang d'identité.
    """
    result = copy.deepcopy(plan)
    actions_by_source = {
        str(action.get("source_window")): action
        for action in result.get("actions", [])
        if isinstance(action, dict) and action.get("action") == "reuse-window"
    }
    complete_ids = {
        source_id
        for cohort in cohorts
        if int(cohort["target_window_count"]) > 1
        and set(cohort["source_windows"]) <= set(actions_by_source)
        and all(
            actions_by_source[source_id].get("confidence") != "ambiguous"
            or actions_by_source[source_id].get("ambiguity_scope") == "intra-cohort"
            for source_id in cohort["source_windows"]
        )
        for source_id in cohort["source_windows"]
    }
    for action in result.get("actions", []):
        if (
            isinstance(action, dict)
            and action.get("action") == "reuse-window"
            and action.get("confidence") == "ambiguous"
            and action.get("source_window") in complete_ids
        ):
            # CONTRACT: ceci autorise un ordre intra-cohorte, pas un match
            # individuel exact/high. Le gate final reconnait uniquement cette
            # qualification calculée sur une cohorte 100 % présente.
            action["match_resolution"] = "complete-cohort-stable-order"
            action["matched_by"] = [*action.get("matched_by", []), "complete-cohort-stable-order"]
    return result


def _validated_deferred_prelaunch_plan(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    live: Mapping[str, Any],
    cohorts: Sequence[Mapping[str, Any]],
    planner_module: Any,
) -> dict[str, Any]:
    """Reporter uniquement les différés recalculés depuis le live actuel.

    WHY: le plan reçu reste une donnée non autoritaire et peut avoir été
    modifié. Le marqueur de différé doit provenir d'un second calcul pur du
    planner sur la même source et le même inventaire live.
    CONTRACT: la cohorte doit être incomplète, posséder un launch owner valide
    et l'ambiguïté doit être exclusivement intra-cohorte.
    INVARIANT: l'action demeure ``reuse-window/confidence=ambiguous``.
    """
    authoritative = planner_module.build_restore_plan(source, live)
    eligible = {
        str(action.get("source_window")): action
        for action in authoritative.get("actions", [])
        if isinstance(action, Mapping)
        and action.get("action") == "reuse-window"
        and action.get("confidence") == "ambiguous"
        and action.get("ambiguity_scope") == "intra-cohort"
        and action.get("match_resolution") == "deferred-cohort-match"
    }
    result = copy.deepcopy(plan)
    for action in result.get("actions", []):
        if not isinstance(action, dict) or action.get("confidence") != "ambiguous":
            continue
        action.pop("match_resolution", None)
        action.pop("ambiguity_scope", None)
        action.pop("cohort_id", None)
        expected = eligible.get(str(action.get("source_window")))
        if expected is None:
            continue
        source_id = str(action.get("source_window"))
        cohort = next((
            item for item in cohorts
            if isinstance(item.get("launch_owner"), str)
            and source_id in item.get("source_windows", [])
        ), None)
        if cohort is None:
            continue
        observed = sum(
            1
            for item in authoritative.get("actions", [])
            if isinstance(item, Mapping)
            and item.get("action") == "reuse-window"
            and item.get("source_window") in cohort["source_windows"]
        )
        if observed >= int(cohort["target_window_count"]):
            continue
        if _runtime_con_id(action.get("live_window", {})) != _runtime_con_id(
            expected.get("live_window", {})
        ):
            continue
        action["ambiguity_scope"] = "intra-cohort"
        action["cohort_id"] = expected.get("cohort_id")
        action["match_resolution"] = "deferred-cohort-match"
    return result


def _validated_complete_cohort_plan(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    live: Mapping[str, Any],
    cohorts: Sequence[Mapping[str, Any]],
    planner_module: Any,
) -> dict[str, Any]:
    """Recalculer toute autorisation finale contre le live frais."""
    authoritative = _authorize_complete_cohort_matches(
        planner_module.build_restore_plan(source, live), cohorts
    )
    eligible = {
        str(action.get("source_window")): action
        for action in authoritative.get("actions", [])
        if isinstance(action, Mapping)
        and action.get("action") == "reuse-window"
        and action.get("confidence") == "ambiguous"
        and action.get("match_resolution") == "complete-cohort-stable-order"
    }
    result = copy.deepcopy(plan)
    for action in result.get("actions", []):
        if not isinstance(action, dict) or action.get("confidence") != "ambiguous":
            continue
        action.pop("match_resolution", None)
        expected = eligible.get(str(action.get("source_window")))
        if expected is None or _runtime_con_id(action.get("live_window", {})) != _runtime_con_id(
            expected.get("live_window", {})
        ):
            continue
        action["ambiguity_scope"] = "intra-cohort"
        action["cohort_id"] = expected.get("cohort_id")
        action["match_resolution"] = "complete-cohort-stable-order"
        matched_by = list(action.get("matched_by", []))
        if "complete-cohort-stable-order" not in matched_by:
            matched_by.append("complete-cohort-stable-order")
        action["matched_by"] = matched_by
    return result


def prelaunch_capability_gate(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    live: Mapping[str, Any],
    cohorts: Sequence[Mapping[str, Any]],
    *,
    planner_module: Any,
    tree_module: Any,
    desktop_entries: Sequence[Mapping[str, Any]],
    resolve_desktop_entry: Callable[..., dict[str, Any]],
    phase_observer: Callable[[str], None] | None = None,
) -> tuple[Mapping[str, Any], dict[str, Any]]:
    """Preflight initial : strict sur le statique, différable sur une cohorte sûre."""
    prepared = _validated_deferred_prelaunch_plan(
        source, plan, live, cohorts, planner_module
    )
    compilation = capability_gate(
        source, prepared, live,
        planner_module=planner_module,
        tree_module=tree_module,
        desktop_entries=desktop_entries,
        resolve_desktop_entry=resolve_desktop_entry,
        phase_observer=phase_observer,
        _allowed_match_resolutions=frozenset({"deferred-cohort-match"}),
    )
    return compilation, prepared


def final_capability_gate(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    live: Mapping[str, Any],
    cohorts: Sequence[Mapping[str, Any]],
    *,
    planner_module: Any,
    tree_module: Any,
    desktop_entries: Sequence[Mapping[str, Any]],
    resolve_desktop_entry: Callable[..., dict[str, Any]],
    phase_observer: Callable[[str], None] | None = None,
) -> tuple[Mapping[str, Any], dict[str, Any]]:
    """Preflight final : seul l'ordre d'une cohorte complète est admissible."""
    prepared = _validated_complete_cohort_plan(
        source, plan, live, cohorts, planner_module
    )
    compilation = capability_gate(
        source, prepared, live,
        planner_module=planner_module,
        tree_module=tree_module,
        desktop_entries=desktop_entries,
        resolve_desktop_entry=resolve_desktop_entry,
        phase_observer=phase_observer,
        _allowed_match_resolutions=frozenset({"complete-cohort-stable-order"}),
    )
    return compilation, prepared


def execute_fresh_plan(
    source: Mapping[str, Any],
    plan: Mapping[str, Any],
    *,
    collector: Callable[[], dict[str, Any]],
    planner_module: Any,
    desktop_entries: Sequence[Mapping[str, Any]],
    resolve_desktop_entry: Callable[..., dict[str, Any]],
    runner: Callable[[Sequence[str], float], Any] = _default_runner,
    timeout: float = DEFAULT_WINDOW_TIMEOUT_SECONDS,
    monotonic: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
    tree_module: Any | None = None,
    phase_observer: Callable[[str], None] | None = None,
    event_observer: Callable[[Mapping[str, Any]], None] | None = None,
    tree_observer: Callable[[Mapping[str, Any]], None] | None = None,
    recovery_state: Mapping[str, Any] | None = None,
    browser_cleanup_confirmed: bool = False,
) -> dict[str, Any]:
    """Exécuter STEP19G : cohortes, stabilisation, replan global puis effets."""
    tree_module = _load_tree_compiler() if tree_module is None else tree_module
    if phase_observer is not None:
        phase_observer("initial-collect")
    initial_live = collector()
    if phase_observer is not None:
        phase_observer("cohort-build")
    cohorts = build_launch_cohorts(source, desktop_entries)
    browser_runtime: dict[str, Any] | None = (
        copy.deepcopy(dict(recovery_state))
        if isinstance(recovery_state, Mapping) and recovery_state.get("adapter") == "browser"
        else None
    )
    browser_cleanup_commands = 0
    resumed_cohort = next((
        cohort for cohort in cohorts
        if browser_runtime is not None
        and cohort.get("desktop_entry") == browser_runtime.get("desktop_entry")
        and int(cohort.get("target_window_count", 0)) == browser_runtime.get("expected")
    ), None)
    if browser_runtime is not None and resumed_cohort is None:
        return {
            "actions": [], "applications_launched": 0,
            "mutating_commands_executed": 0, "status": "failed",
            "reason": "RESTORE_RUNTIME_DIVERGED: cohorte browser de reprise invalide",
            "runtime_windows": {}, "initial_plan": copy.deepcopy(plan),
            "final_plan": None, "launch_cohorts": copy.deepcopy(cohorts),
            "operation_counts": {}, "runtime_state": browser_runtime,
        }
    if resumed_cohort is not None:
        # WHY: une reprise observe l'état Firefox frais ; relancer le DesktopEntry
        # créerait précisément le doublon que ce protocole cherche à contrôler.
        # CONTRACT: tant que la preuve d'extra n'est pas complète, aucune fenêtre
        # n'est fermée et aucun plan de layout n'est exécuté.
        bootstrap_ids = browser_runtime.get("bootstrap_con_ids", [])
        proof = _browser_bootstrap_proof(
            resumed_cohort, source, initial_live, bootstrap_ids, planner_module
        )
        owner = _source_windows(source)[str(resumed_cohort["launch_owner"])]
        compatible = [
            item for item in initial_live.get("windows", [])
            if isinstance(item, Mapping) and _compatible_match(planner_module, owner, item)
        ]
        non_bootstrap = [
            item for item in compatible if _runtime_con_id(item) not in set(bootstrap_ids)
        ]
        browser_runtime["observed"] = len(compatible)
        if not proof.get("proven"):
            bootstrap_present = any(
                _runtime_con_id(item) in set(bootstrap_ids) for item in compatible
            )
            if not bootstrap_present:
                code = "RESTORE_RUNTIME_DIVERGED"
                reason = "bootstrap browser disparu avant confirmation"
            elif len(compatible) > int(resumed_cohort["target_window_count"]):
                code = "RESTORE_LAUNCH_AMBIGUOUS"
                reason = str(proof.get("reason", "browser-bootstrap-extra-non-prouve"))
            elif len(non_bootstrap) < int(resumed_cohort["target_window_count"]):
                code = "RESTORE_BROWSER_INTERNAL_RECOVERY_REQUIRED"
                reason = json.dumps({
                    "desktop_entry": resumed_cohort["desktop_entry"],
                    "adapter": "browser",
                    "expected": int(resumed_cohort["target_window_count"]),
                    "observed": len(non_bootstrap),
                    "bootstrap_windows": len(bootstrap_ids),
                }, ensure_ascii=False, sort_keys=True)
            else:
                code = "RESTORE_LAUNCH_AMBIGUOUS"
                reason = str(proof.get("reason", "browser-bootstrap-extra-non-prouve"))
            browser_runtime["phase"] = "browser-internal-recovery-required"
            return {
                "actions": [], "applications_launched": 0,
                "mutating_commands_executed": 0, "status": "failed",
                "reason": f"{code}: {reason}", "runtime_windows": {},
                "initial_plan": copy.deepcopy(plan), "final_plan": None,
                "launch_cohorts": copy.deepcopy(cohorts), "operation_counts": {},
                "runtime_state": browser_runtime,
            }
        extra_id = int(proof["bootstrap_con_id"])
        browser_runtime["phase"] = "browser-bootstrap-extra"
        if event_observer is not None:
            event_observer({
                "event": "browser-bootstrap-extra", "phase": "global-rematch",
                "cohort_id": browser_runtime["cohort_id"],
                "desktop_entry": browser_runtime["desktop_entry"],
                "adapter": "browser", "expected": browser_runtime["expected"],
                "observed": len(compatible), "bootstrap_con_ids": [extra_id],
            })
        if not browser_cleanup_confirmed:
            payload = {
                "expected": int(resumed_cohort["target_window_count"]),
                "observed": len(compatible), "matched": int(proof["matched"]),
                "bootstrap_extra": 1,
            }
            return {
                "actions": [], "applications_launched": 0,
                "mutating_commands_executed": 0, "status": "failed",
                "reason": "RESTORE_BROWSER_BOOTSTRAP_EXTRA: "
                    + json.dumps(payload, ensure_ascii=False, sort_keys=True),
                "runtime_windows": {}, "initial_plan": copy.deepcopy(plan),
                "final_plan": None, "launch_cohorts": copy.deepcopy(cohorts),
                "operation_counts": {}, "runtime_state": browser_runtime,
            }
        # Revalidation immédiate et identique avant l'unique kill ciblé.
        fresh = collector()
        fresh_proof = _browser_bootstrap_proof(
            resumed_cohort, source, fresh, bootstrap_ids, planner_module
        )
        if not fresh_proof.get("proven") or fresh_proof.get("bootstrap_con_id") != extra_id:
            return {
                "actions": [], "applications_launched": 0,
                "mutating_commands_executed": 0, "status": "failed",
                "reason": "RESTORE_RUNTIME_DIVERGED: preuve bootstrap modifiée avant confirmation",
                "runtime_windows": {}, "initial_plan": copy.deepcopy(plan),
                "final_plan": None, "launch_cohorts": copy.deepcopy(cohorts),
                "operation_counts": {}, "runtime_state": browser_runtime,
            }
        if event_observer is not None:
            event_observer({
                "event": "browser-bootstrap-cleanup-confirmed", "phase": "global-rematch",
                "cohort_id": browser_runtime["cohort_id"],
                "desktop_entry": browser_runtime["desktop_entry"], "adapter": "browser",
                "expected": browser_runtime["expected"], "observed": len(compatible),
                "bootstrap_con_ids": [extra_id],
            })
        completed = runner(_direct_sway_command(extra_id, "kill"), 5.0)
        _parse_sway_success(completed)
        browser_cleanup_commands = 1
        deadline = monotonic() + POSTCONDITION_TIMEOUT_SECONDS
        while True:
            initial_live = collector()
            if _find_con_id(initial_live, extra_id) is None:
                break
            if monotonic() >= deadline:
                return {
                    "actions": [], "applications_launched": 0,
                    "mutating_commands_executed": 1, "status": "failed",
                    "reason": "RESTORE_POSTCONDITION_FAILED: bootstrap ciblé toujours présent",
                    "runtime_windows": {}, "initial_plan": copy.deepcopy(plan),
                    "final_plan": None, "launch_cohorts": copy.deepcopy(cohorts),
                    "operation_counts": {}, "runtime_state": browser_runtime,
                }
            sleeper(POLL_INTERVAL_SECONDS)
        matches, _unmatched = _global_matches(source, initial_live, planner_module)
        if _cohort_match_count(resumed_cohort, matches) != int(resumed_cohort["target_window_count"]):
            return {
                "actions": [], "applications_launched": 0,
                "mutating_commands_executed": 1, "status": "failed",
                "reason": "RESTORE_POSTCONDITION_FAILED: rematching browser incomplet après cleanup",
                "runtime_windows": {}, "initial_plan": copy.deepcopy(plan),
                "final_plan": None, "launch_cohorts": copy.deepcopy(cohorts),
                "operation_counts": {}, "runtime_state": browser_runtime,
            }
        browser_runtime["observed"] = int(resumed_cohort["target_window_count"])
        browser_runtime["phase"] = "browser-bootstrap-cleanup-complete"
        if event_observer is not None:
            event_observer({
                "event": "browser-bootstrap-cleanup-complete", "phase": "global-rematch",
                "cohort_id": browser_runtime["cohort_id"],
                "desktop_entry": browser_runtime["desktop_entry"], "adapter": "browser",
                "expected": browser_runtime["expected"],
                "observed": browser_runtime["observed"], "bootstrap_con_ids": [extra_id],
            })
        # Le plan d'entrée est volontairement abandonné après la mutation : le
        # prochain gate ne reçoit que le plan frais post-cleanup.
        plan = planner_module.build_restore_plan(source, initial_live)
    if phase_observer is not None:
        phase_observer("initial-global-match")
    has_initial_launches = resumed_cohort is None and any(
        isinstance(action, Mapping) and action.get("action") == "launch-application"
        for action in plan.get("actions", [])
    )
    if not has_initial_launches:
        # WHY: après une tentative partielle, toutes les fenêtres peuvent déjà
        # être présentes alors que leur bijection intra-cohorte reste ambiguë.
        # Le preflight pré-launch n'autorise volontairement que le différé N-1/N
        # et bloquerait donc avant d'atteindre la résolution finale N/N.
        # CONTRACT: sans launch restant, aucun effet n'a lieu avant un nouveau
        # calcul global d'autorisation et le final_capability_gate strict de
        # _execute_plan_actions. Les actions reçues restent présentes afin que
        # le gate détecte toute corruption au lieu de la masquer par un rebuild.
        # INVARIANT: seule la résolution bornée des ambiguïtés N/N est ajoutée ;
        # aucun autre champ du plan n'est remplacé ni assoupli.
        if phase_observer is not None:
            phase_observer("fresh-plan")
        final_plan = _validated_complete_cohort_plan(
            source, plan, initial_live, cohorts, planner_module
        )
        result = _execute_plan_actions(
            source,
            final_plan,
            collector=collector,
            planner_module=planner_module,
            desktop_entries=desktop_entries,
            resolve_desktop_entry=resolve_desktop_entry,
            runner=runner,
            timeout=timeout,
            sleeper=sleeper,
            tree_module=tree_module,
            phase_observer=phase_observer,
            launch_cohorts=cohorts,
            tree_observer=tree_observer,
        )
        result["initial_plan"] = copy.deepcopy(plan)
        result["final_plan"] = copy.deepcopy(final_plan)
        result["launch_cohorts"] = copy.deepcopy(cohorts)
        result["mutating_commands_executed"] = (
            int(result.get("mutating_commands_executed", 0)) + browser_cleanup_commands
        )
        if browser_runtime is not None:
            result["runtime_state"] = browser_runtime
        return result
    # CONTRACT: le preflight initial valide tout le statique mais ne transforme
    # pas une vue partielle de cohorte en identité individuelle. Le tree live
    # n'est compilé qu'après les moves.
    _tree_preflight, preflight_plan = prelaunch_capability_gate(
        source,
        plan,
        initial_live,
        cohorts,
        planner_module=planner_module,
        tree_module=tree_module,
        desktop_entries=desktop_entries,
        resolve_desktop_entry=resolve_desktop_entry,
        phase_observer=phase_observer,
    )
    planned_ids = {
        con_id
        for window in plan.get("live", {}).get("windows", [])
        if isinstance(window, Mapping)
        for con_id in [_runtime_con_id(window)]
        if con_id is not None
    }
    current_ids = {
        con_id
        for window in initial_live.get("windows", [])
        if isinstance(window, Mapping)
        for con_id in [_runtime_con_id(window)]
        if con_id is not None
    }
    if current_ids != planned_ids:
        return {
            "actions": [],
            "applications_launched": 0,
            "mutating_commands_executed": 0,
            "status": "failed",
            "reason": "RESTORE_RUNTIME_DIVERGED: inventaire con_id modifié avant lancement",
            "runtime_windows": {},
            "initial_plan": copy.deepcopy(plan),
            "final_plan": None,
            "launch_cohorts": copy.deepcopy(cohorts),
            "operation_counts": {},
        }

    source_windows = _source_windows(source)
    initial_actions = {
        str(action.get("source_window")): action
        for action in plan.get("actions", [])
        if isinstance(action, Mapping) and action.get("action") == "launch-application"
    }
    applications_launched = 0
    # WHY: le fresh plan remplace les actions initiales après stabilisation ;
    # sans cette projection, un launch réellement exécuté disparaîtrait du
    # rapport d'observabilité. Elle est purement descriptive et ne participe
    # ni au matching, ni au budget de lancement, ni aux décisions du planner.
    cohort_action_results: list[dict[str, Any]] = []
    active_launch_status: dict[str, Any] | None = None
    live = initial_live
    try:
        for cohort in cohorts:
            if phase_observer is not None:
                phase_observer("initial-global-match")
            matches, _unmatched = _global_matches(source, live, planner_module)
            observed = _cohort_match_count(cohort, matches)
            expected = int(cohort["target_window_count"])
            if observed >= expected:
                continue
            adapter = cohort["effective_restore_adapter"]
            initial_missing = expected - observed
            # CONTRACT: un navigateur incomplet reçoit exactement un launch
            # owner initial, y compris lorsqu'une vue 1/N préexistante rend le
            # matching individuel ambigu. Il n'existe aucun retry navigateur.
            launch_budget = initial_missing if adapter == "terminal" else 1
            for _attempt in range(launch_budget):
                matches, _unmatched = _global_matches(source, live, planner_module)
                missing_ids = [item for item in cohort["source_windows"] if item not in matches]
                if not missing_ids:
                    break
                source_id = missing_ids[0]
                owner_id = str(cohort["launch_owner"])
                launch_source_id = source_id if adapter == "terminal" else owner_id
                action = initial_actions.get(launch_source_id)
                if action is None:
                    # Un membre partiellement présent n'a pas d'action initiale ;
                    # reconstruire uniquement le payload validé du propriétaire
                    # pour browser/generic, ou du membre terminal manquant.
                    saved = source_windows[launch_source_id]
                    desktop_entry = saved["restore_identity"]["desktop_entry"]
                    action = {
                        "action": "launch-application",
                        "source_window": launch_source_id,
                        "desktop_entry": desktop_entry,
                        "launch": {"backend": LAUNCH_BACKEND},
                    }
                active_launch_status = _action_status(action)
                cohort_action_results.append(active_launch_status)
                saved = source_windows[launch_source_id]
                desktop_entry = _validate_desktop_entry(
                    saved,
                    action,
                    desktop_entries=desktop_entries,
                    resolve_desktop_entry=resolve_desktop_entry,
                )
                if phase_observer is not None:
                    phase_observer("cohort-launch")
                launch_before_ids = {
                    con_id for item in live.get("windows", [])
                    if isinstance(item, Mapping)
                    for con_id in [_runtime_con_id(item)] if con_id is not None
                }
                completed = runner(_direct_uwsm_command(desktop_entry), timeout)
                if getattr(completed, "returncode", 0) not in {None, 0}:
                    raise RestoreExecutionError(
                        "RESTORE_LAUNCH_FAILED",
                        f"uwsm a retourné {completed.returncode}",
                    )
                applications_launched += 1
                active_launch_status.update(status="success", reason=None)
                active_launch_status = None
                if phase_observer is not None:
                    phase_observer("cohort-stabilization")
                if adapter == "browser":
                    live, bootstrap_ids = _stabilize_browser_cohort(
                        cohort,
                        source,
                        launch_before_ids,
                        collector=collector,
                        planner_module=planner_module,
                        sleeper=sleeper,
                    )
                    browser_runtime = _browser_runtime_cohort(
                        cohort, bootstrap_ids, "browser-bootstrap-created"
                    )
                    browser_runtime["observed"] = len(
                        _cohort_signature(cohort, source, live, planner_module)
                    )
                    if event_observer is not None:
                        event_observer({
                            "event": "browser-bootstrap-created", "phase": "cohort-stabilization",
                            "cohort_id": browser_runtime["cohort_id"],
                            "desktop_entry": browser_runtime["desktop_entry"],
                            "adapter": "browser", "expected": browser_runtime["expected"],
                            "observed": browser_runtime["observed"],
                            "bootstrap_con_ids": browser_runtime["bootstrap_con_ids"],
                        })
                else:
                    live = _stabilize_cohort(
                        cohort,
                        source,
                        collector=collector,
                        planner_module=planner_module,
                        timeout=timeout,
                        sleeper=sleeper,
                    )
                compatible_count = len(_cohort_signature(cohort, source, live, planner_module))
                if compatible_count > expected:
                    if adapter != "browser" or browser_runtime is None:
                        raise RestoreExecutionError(
                            "RESTORE_LAUNCH_AMBIGUOUS",
                            f"fenêtres compatibles en excès: {cohort['desktop_entry']}",
                        )
                    live, cleanup_commands = _cleanup_proven_browser_extra(
                        cohort,
                        source,
                        live,
                        browser_runtime["bootstrap_con_ids"],
                        collector=collector,
                        planner_module=planner_module,
                        runner=runner,
                        monotonic=monotonic,
                        sleeper=sleeper,
                        event_observer=event_observer,
                        browser_runtime=browser_runtime,
                    )
                    browser_cleanup_commands += cleanup_commands
                matches, _unmatched = _global_matches(source, live, planner_module)
                if phase_observer is not None:
                    phase_observer("global-rematch")
                observed = _cohort_match_count(cohort, matches)
                if observed >= expected:
                    break
            matches, _unmatched = _global_matches(source, live, planner_module)
            if phase_observer is not None:
                phase_observer("global-rematch")
            observed = _cohort_match_count(cohort, matches)
            if observed < expected:
                if cohort["effective_restore_adapter"] == "browser" and browser_runtime is not None:
                    browser_runtime["phase"] = "browser-windows-incomplete"
                    if event_observer is not None:
                        event_observer({
                            "event": "browser-windows-incomplete",
                            "phase": "global-rematch", "cohort_id": browser_runtime["cohort_id"],
                            "desktop_entry": browser_runtime["desktop_entry"],
                            "adapter": "browser", "expected": expected, "observed": observed,
                            "bootstrap_con_ids": browser_runtime["bootstrap_con_ids"],
                        })
                    raise _browser_incomplete_error(
                        cohort, observed, browser_runtime["bootstrap_con_ids"]
                    )
                raise _incomplete_error(cohort, observed)

        # CONTRACT: ce second appel réel au planner est l'unique autorité pour
        # les moves, le tree et les états post-launch.
        final_live = collector()
        if phase_observer is not None:
            phase_observer("fresh-plan")
        final_plan = planner_module.build_restore_plan(source, final_live)
        final_plan = _authorize_complete_cohort_matches(final_plan, cohorts)
        remaining_launches = [
            action for action in final_plan.get("actions", [])
            if isinstance(action, Mapping) and action.get("action") == "launch-application"
        ]
        if remaining_launches:
            source_id = str(remaining_launches[0].get("source_window"))
            cohort = next(item for item in cohorts if source_id in item["source_windows"])
            matches, _unmatched = _global_matches(source, final_live, planner_module)
            raise _incomplete_error(cohort, _cohort_match_count(cohort, matches))
        result = _execute_plan_actions(
            source,
            final_plan,
            collector=collector,
            planner_module=planner_module,
            desktop_entries=desktop_entries,
            resolve_desktop_entry=resolve_desktop_entry,
            runner=runner,
            timeout=timeout,
            sleeper=sleeper,
            tree_module=tree_module,
            phase_observer=phase_observer,
            launch_cohorts=cohorts,
            tree_observer=tree_observer,
        )
        result["actions"] = cohort_action_results + list(result.get("actions", []))
        result["applications_launched"] = applications_launched
        result["mutating_commands_executed"] = (
            int(result.get("mutating_commands_executed", 0)) + browser_cleanup_commands
        )
        result["initial_plan"] = copy.deepcopy(plan)
        result["final_plan"] = copy.deepcopy(final_plan)
        result["launch_cohorts"] = copy.deepcopy(cohorts)
        if browser_runtime is not None:
            result["runtime_state"] = browser_runtime
        return result
    except RestoreExecutionError as exc:
        if active_launch_status is not None and active_launch_status.get("status") == "pending":
            active_launch_status.update(status="failed", reason=str(exc))
        return {
            "actions": cohort_action_results,
            "applications_launched": applications_launched,
            "mutating_commands_executed": 0,
            "status": "failed",
            "reason": str(exc),
            "runtime_windows": {},
            "initial_plan": copy.deepcopy(plan),
            "final_plan": None,
            "launch_cohorts": copy.deepcopy(cohorts),
            "operation_counts": {},
            "runtime_state": copy.deepcopy(browser_runtime),
        }


def apply_session(
    name: str,
    autostart_path: Path | None,
    *,
    sessions_path: Path,
    snapshot_loader: Callable[[str], dict[str, Any]],
    live_collector: Callable[[Path | None], dict[str, Any]],
    planner_module: Any,
    desktop_loader: Callable[[], Sequence[Mapping[str, Any]]],
    resolve_desktop_entry: Callable[..., dict[str, Any]],
    runner: Callable[[Sequence[str], float], Any] = _default_runner,
    timeout: float = DEFAULT_WINDOW_TIMEOUT_SECONDS,
    monotonic: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
    attempt_factory: Callable[[Mapping[str, Any], str], Any] | None = None,
    recovery_state: Mapping[str, Any] | None = None,
    browser_cleanup_confirmed: bool = False,
) -> dict[str, Any]:
    """Lock, snapshot frais, live frais, plan frais, gate puis exécution contrôlée."""
    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "version": REPORT_VERSION,
        "source_session": name,
        "status": "blocked",
        "reason": None,
        "snapshot_hash_before": None,
        "snapshot_hash_after": None,
        "snapshot_unchanged": False,
        "plan": None,
        "actions": [],
        "applications_launched": 0,
        "mutating_commands_executed": 0,
        "rollback": "not-transactional-stop-on-first-critical-divergence",
    }
    attempt: Any | None = None
    with restore_lock(sessions_path):
        try:
            source = snapshot_loader(name)
            if attempt_factory is not None:
                # CONTRACT: la source a déjà traversé son validateur persistant ;
                # le premier rapport running est donc publié sous le restore lock,
                # avant toute collecte ou mutation live.
                try:
                    attempt = attempt_factory(source, name)
                except Exception:
                    attempt = None
                _attempt_phase(attempt, "source-validation")
            report["snapshot_hash_before"] = snapshot_digest(source)
            _attempt_phase(attempt, "initial-collect")
            live = live_collector(autostart_path)
            _attempt_phase(attempt, "initial-global-match")
            plan = planner_module.build_restore_plan(source, live)
            _attempt_deferred_matches(attempt, plan)
            report["plan"] = copy.deepcopy(plan)
            result = execute_fresh_plan(
                source,
                plan,
                collector=lambda: live_collector(autostart_path),
                planner_module=planner_module,
                desktop_entries=desktop_loader(),
                resolve_desktop_entry=resolve_desktop_entry,
                runner=runner,
                timeout=timeout,
                monotonic=monotonic,
                sleeper=sleeper,
                phase_observer=(lambda phase: _attempt_phase(attempt, phase)),
                event_observer=(lambda event: _attempt_runtime_event(attempt, event)),
                tree_observer=(lambda trace: _attempt_tree_iteration(attempt, trace)),
                recovery_state=recovery_state,
                browser_cleanup_confirmed=browser_cleanup_confirmed,
            )
            report.update(result)
            after = snapshot_loader(name)
            report["snapshot_hash_after"] = snapshot_digest(after)
            report["snapshot_unchanged"] = report["snapshot_hash_after"] == report["snapshot_hash_before"]
            if not report["snapshot_unchanged"]:
                report["status"] = "failed"
                report["reason"] = "RESTORE_SNAPSHOT_CHANGED: snapshot source modifié pendant apply"
            attempt_report = _attempt_finish(attempt, report)
            if attempt_report is not None:
                report["attempt"] = attempt_report
        except RestoreExecutionError as exc:
            report["status"] = "blocked"
            report["reason"] = str(exc)
            if isinstance(report.get("plan"), Mapping):
                blocking_by_action: dict[str, Mapping[str, Any]] = {}
                if exc.code == "RESTORE_BLOCKED_UNSUPPORTED_ACTION":
                    try:
                        parsed_findings = json.loads(exc.reason)
                    except json.JSONDecodeError:
                        parsed_findings = []
                    blocking_by_action = {
                        str(item.get("action_id")): item
                        for item in parsed_findings
                        if isinstance(item, Mapping) and item.get("action_id") is not None
                    }
                report["actions"] = []
                for action in report["plan"].get("actions", []):
                    status = _action_status(action)
                    # WHY: le plan initial peut contenir une ambiguïté différée
                    # légitime en même temps qu'un blocker statique distinct.
                    # Seule la liste effectivement émise par le gate fait foi.
                    finding = blocking_by_action.get(str(action.get("action_id")))
                    if finding is not None:
                        status.update(status="blocked", reason=finding["reason"])
                    report["actions"].append(status)
            if report["snapshot_hash_before"] is not None:
                after = snapshot_loader(name)
                report["snapshot_hash_after"] = snapshot_digest(after)
                report["snapshot_unchanged"] = report["snapshot_hash_after"] == report["snapshot_hash_before"]
            attempt_report = _attempt_finish(attempt, report)
            if attempt_report is not None:
                report["attempt"] = attempt_report
        except Exception as exc:
            # Une interruption non gérée de type BaseException conserve running.
            # Les exceptions contrôlées ordinaires sont persistées sous le lock
            # avant d'être remontées sans changer type ni message.
            if attempt is not None:
                try:
                    attempt.finish_exception(exc)
                except Exception:
                    pass
            raise
    return report
