"""Modèle expérimental pur : aucune référence d'exécution ni commande libre."""
from dataclasses import dataclass
from enum import Enum
import re

LAYOUTS = {"splith", "splitv", "tabbed", "stacked"}


@dataclass(frozen=True)
class WindowSlot:
    slot_id: str
    application_id: str = "test"
    identity_requirement: str = "exact"


@dataclass(frozen=True)
class SplitNode:
    layout: str
    children: tuple


@dataclass(frozen=True)
class WorkspaceTree:
    workspace: str
    root: object
    output: str = "HEADLESS-1"


@dataclass(frozen=True)
class Application:
    application_id: str
    desktop_entry: str
    strategy: str
    expected_windows: int
    identity_evidence: str = "unproven"
    managed_by: str | None = None


class Kind(str, Enum):
    WORKSPACE = "workspace"
    CREATE = "create-anchor"
    LAYOUT = "set-layout"
    FOCUS = "focus-anchor"


@dataclass(frozen=True)
class Operation:
    kind: Kind
    transaction_id: str
    workspace: str
    anchor_id: str = ""
    slot_id: str = ""
    layout: str = ""
    parent: tuple = ()
    child_order: int = 0
    root: bool = False


def leaves(node):
    if isinstance(node, WindowSlot):
        return [node.slot_id]
    return [s for child in node.children for s in leaves(child)]


def normalized(node):
    if isinstance(node, WindowSlot):
        return node.slot_id
    return {node.layout: [normalized(c) for c in node.children]}


def compile_plan(trees, transaction_id):
    """Un passage top-down : enfants frères créés avant leurs descendants.

CONTRAT : chaque slot crée un seul anchor ; Application reste hors compilateur.
INVARIANT : aucune opération de lancement applicatif n'existe dans Kind.
Les tokens sont des identifiants validés, jamais du texte Sway à exécuter.
"""
    if not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
        raise ValueError("TRANSACTION_ID_INVALID")
    slots, workspaces, output = set(), set(), []

    def validate(node, depth=0):
        if depth > 32 or len(slots) > 256:
            raise ValueError("RESOURCE_LIMIT")
        if isinstance(node, WindowSlot):
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,31}", node.slot_id) or node.slot_id in slots:
                raise ValueError("SLOT_INVALID")
            if node.identity_requirement not in ("exact", "best-effort", "interchangeable"):
                raise ValueError("IDENTITY_REQUIREMENT_INVALID")
            slots.add(node.slot_id)
        elif isinstance(node, SplitNode) and node.layout in LAYOUTS and 2 <= len(node.children) <= 32:
            for child in node.children:
                validate(child, depth + 1)
        else:
            raise ValueError("TREE_INVALID")

    for tree in trees:
        if not re.fullmatch(r"TEST_ONLY_[A-Za-z0-9_]{1,64}", tree.workspace) or tree.workspace in workspaces:
            raise ValueError("WORKSPACE_INVALID")
        workspaces.add(tree.workspace)
        validate(tree.root)
    if len(slots) > 256:
        raise ValueError("RESOURCE_LIMIT")

    for tree in trees:
        def emit(kind, slot="", layout="", parent=(), index=0, root=False):
            output.append(Operation(kind, transaction_id, tree.workspace,
                          f"labfy-session-v2-anchor-{transaction_id}-{slot}" if slot else "",
                          slot, layout, parent, index, root))

        def build(node, path=(), root=False):
            if isinstance(node, WindowSlot):
                return
            first = leaves(node.children[0])[0]
            emit(Kind.LAYOUT, first, node.layout, path, root=root)
            previous = first
            for index, child in enumerate(node.children[1:], 1):
                emit(Kind.FOCUS, previous)
                seed = leaves(child)[0]
                emit(Kind.CREATE, seed, parent=path, index=index)
                previous = seed
            for index, child in enumerate(node.children):
                build(child, path + (index,))

        emit(Kind.WORKSPACE)
        emit(Kind.CREATE, leaves(tree.root)[0])
        build(tree.root, root=True)
    return tuple(output)


def launch_policy(application):
    """La cardinalité vient de l'Application, jamais d'une boucle sur les slots."""
    n = application.expected_windows
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 256:
        raise ValueError("CARDINALITY_INVALID")
    if application.strategy == "managed-autostart":
        return 0
    if application.strategy in ("single-window", "browser-self-restore"):
        if application.strategy == "single-window" and n != 1:
            raise ValueError("STRATEGY_CARDINALITY_INVALID")
        return 1
    if application.strategy in ("multi-instance", "terminal"):
        return n
    raise ValueError("APPLICATION_UNSUPPORTED")


def validate_outputs(trees, available):
    if any(tree.output not in available for tree in trees):
        raise ValueError("OUTPUT_UNAVAILABLE")


def shapes():
    def w(x): return WindowSlot(x)
    def h(*c): return SplitNode("splith", tuple(w(x) if isinstance(x, str) else x for x in c))
    def v(*c): return SplitNode("splitv", tuple(w(x) if isinstance(x, str) else x for x in c))
    def t(*c): return SplitNode("tabbed", tuple(w(x) for x in c))
    def s(*c): return SplitNode("stacked", tuple(w(x) for x in c))
    return {"A": w("A"), "H_AB": h("A", "B"), "V_AB": v("A", "B"),
            "H_ABC": h("A", "B", "C"), "V_ABC": v("A", "B", "C"),
            "V_A_HBC": v("A", h("B", "C")), "H_A_VBC": h("A", v("B", "C")),
            "V_HAB_HCD": v(h("A", "B"), h("C", "D")),
            "H_VAB_VCD": h(v("A", "B"), v("C", "D")),
            "DEEP": v("A", h("B", v("C", "D"))),
            "MULTICHILD_NESTED": v("A", h("B", "C", "D")),
            "TABBED": t("A", "B", "C"), "STACKED": s("A", "B", "C"),
            "V_A_TBC": v("A", t("B", "C")), "H_A_SBC": h("A", s("B", "C"))}
