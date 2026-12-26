"""Lecture de la sortie de yay/pacman pour la fenêtre de mise à jour (sans GTK)."""
import re

ESCAPE = re.compile(r"\x1b\[([0-9;?]*)([@-~])|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Z0-9]|\x1b[=>78]")
QUESTION = re.compile(r"(\[[YyOoNn]/[YyOoNn]\]|\(default=[^)]*\):|\[default=[^\]]*\]|^==> ?$|\? ?$)")
STEP = re.compile(r"^\(\s*(\d+)/(\d+)\)\s+(.*)$")
PERCENT = re.compile(r"(\d{1,3})%\s*$")
# pacman parle français ou anglais selon ce que sudo laisse passer de la locale.
INSTALL = (("upgrading", "Mise à jour de"), ("mise à jour de", "Mise à jour de"),
           ("installing", "Installation de"), ("installation de", "Installation de"),
           ("reinstalling", "Réinstallation de"), ("réinstallation de", "Réinstallation de"),
           ("downgrading", "Retour à une version antérieure de"),
           ("removing", "Suppression de"), ("suppression de", "Suppression de"))


class Screen:
    """Mini terminal : assez pour les barres de pacman, sans dépendre de VTE."""

    def __init__(self, limit=600):
        self.lines = [""]
        self.row = 0
        self.column = 0
        self.limit = limit
        self.pending = ""

    def _put(self, text):
        line = self.lines[self.row].ljust(self.column)
        self.lines[self.row] = line[:self.column] + text + line[self.column + len(text):]
        self.column += len(text)

    def _down(self, count):
        self.row += count
        while self.row >= len(self.lines):
            self.lines.append("")
        if len(self.lines) > self.limit:
            extra = len(self.lines) - self.limit
            del self.lines[:extra]
            self.row = max(0, self.row - extra)

    def feed(self, data):
        """Ajoute du texte brut et renvoie les lignes touchées, dans l'ordre."""
        data = self.pending + data
        self.pending = ""
        # Une séquence coupée entre deux lectures est gardée pour la suivante.
        cut = data.rfind("\x1b")
        if cut >= 0 and not ESCAPE.match(data, cut) and len(data) - cut < 32:
            data, self.pending = data[:cut], data[cut:]
        touched = []
        position = 0
        for token in re.finditer(ESCAPE.pattern + r"|[\r\n\b\t]|[^\x00-\x1f\x7f]+", data):
            value = token.group(0)
            if value[0] == "\x1b":
                code = token.group(2)
                raw = (token.group(1) or "").split(";")[0]
                number = int(raw) if raw.isdigit() else 0
                if code in ("A", "F"):
                    self.row = max(0, self.row - max(1, number))
                elif code in ("B", "E"):
                    self._down(max(1, number))
                elif code == "G":
                    self.column = max(1, number) - 1
                elif code == "C":
                    self.column += max(1, number)
                elif code == "D":
                    self.column = max(0, self.column - max(1, number))
                elif code == "K":
                    self.lines[self.row] = "" if number == 2 else self.lines[self.row][:self.column]
                elif code == "J" and number in (0, 2):
                    del self.lines[self.row + 1:]
                    self.lines[self.row] = self.lines[self.row][:self.column]
                if code in ("E", "F"):
                    self.column = 0
            elif value in ("\r", "\n"):
                if self.lines[self.row]:
                    touched.append(self.lines[self.row])
                self.column = 0
                if value == "\n":
                    self._down(1)
            elif value == "\b":
                self.column = max(0, self.column - 1)
            elif value == "\t":
                self.column += 8 - self.column % 8
            else:
                self._put(value)
            position = token.end()
        if position and self.lines[self.row]:
            touched.append(self.lines[self.row])
        return touched

    def text(self):
        return "\n".join(self.lines)

    def question(self):
        line = self.lines[self.row][:self.column].rstrip()
        return bool(line and QUESTION.search(line))


class Progress:
    """Avancement global. La fraction ne recule jamais."""

    def __init__(self):
        self.fraction = 0.0
        self.label = "Préparation…"
        self.building = False
        self.hooks = False
        # Vrai dès qu'interrompre pourrait laisser le système à moitié installé.
        self.installing = False

    def _advance(self, value):
        self.fraction = max(self.fraction, min(value, 0.99))

    def feed(self, line):
        text = line.strip()
        low = text.lower()
        if not text:
            return
        if "synchronizing package databases" in low or "synchronisation des bases" in low:
            self.label = "Synchronisation des dépôts"
            self._advance(0.02)
        elif "resolving dependencies" in low or "résolution des dépendances" in low:
            self.label = "Calcul des dépendances"
            self.installing = self.hooks = self.building = False
            self._advance(0.05)
        elif "retrieving packages" in low or "réception des paquets" in low:
            self.label = "Téléchargement des paquets"
            self._advance(0.08)
        elif low.startswith("total (") and PERCENT.search(text):
            percent = min(100, int(PERCENT.search(text).group(1)))
            self.label = "Téléchargement des paquets"
            self._advance(0.08 + 0.32 * percent / 100)
        elif "post-transaction hooks" in low or "crochets de post-transaction" in low:
            self.hooks = True
            self.building = False
            self.label = "Finalisation"
            self._advance(0.86)
        elif text.startswith("==> Making package:") or text.startswith("==> Création du paquet"):
            name = text.split(":", 1)[1].split() if ":" in text else []
            self.label = "Construction AUR : " + (name[0] if name else "paquet")
            self.building = True
            self.installing = self.hooks = False
        else:
            step = STEP.match(text)
            if not step:
                return
            done, total, what = int(step.group(1)), max(1, int(step.group(2))), step.group(3)
            share = min(1.0, done / total)
            if self.hooks:
                self.label = "Finalisation (%d/%d)" % (done, total)
                self._advance(0.86 + 0.13 * share)
                return
            for verb, french in INSTALL:
                if what.lower().startswith(verb + " "):
                    name = what[len(verb) + 1:].split()[0].rstrip(".")
                    self.installing = True
                    self.building = False
                    self.label = "%s %s (%d/%d)" % (french, name, done, total)
                    self._advance(0.46 + 0.40 * share)
                    return
            if what.lower().startswith(("checking", "loading", "vérification", "chargement")):
                self.label = "Vérifications avant installation"
                self._advance(0.40 + 0.05 * share)
