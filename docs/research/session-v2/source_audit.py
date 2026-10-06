#!/usr/bin/env python3
"""Retenir les références primaires exactes et des preuves bornées, pas un miroir."""
import hashlib
import json
import re
import urllib.request
from probe import ROOT, run


def main():
    sources = []
    for project, tag in (("swaywm/sway", "1.12"), ("WillPower3309/swayfx", "0.6")):
        url = f"https://raw.githubusercontent.com/{project}/{tag}/sway/commands.c"
        with urllib.request.urlopen(url, timeout=20) as response:
            data = response.read(1024 * 1024)
        text = data.decode()
        handlers = re.findall(r'\{\s*"([^\"]+)"\s*,\s*cmd_', text)
        sources.append({"url": url, "sha256": hashlib.sha256(data).hexdigest(),
                        "handler_count": len(handlers), "append_layout_handler": "append_layout" in handlers,
                        "swap_handler": "swap" in handlers, "split_handler": "split" in handlers,
                        "swallow_occurrence": "swallow" in text})
    manuals = []
    for section, name in (("1", "sway"), ("1", "swaymsg"), ("5", "sway"), ("7", "sway-ipc")):
        result = run(["man", section, name], env={"PATH": "/usr/bin", "MANWIDTH": "110", "LC_ALL": "C"})
        assert result.returncode == 0
        manuals.append({"manual": f"{name}({section})", "append_layout_present": "append_layout" in result.stdout,
                        "swallows_present": "swallows" in result.stdout})
    (ROOT / "source-audit.json").write_text(json.dumps({"sources": sources, "manuals": manuals}, indent=2) + "\n")
    print(json.dumps({"sources": sources, "manuals": manuals}, indent=2))


if __name__ == "__main__":
    main()
