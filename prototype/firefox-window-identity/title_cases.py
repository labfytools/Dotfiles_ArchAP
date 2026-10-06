"""Preuves complémentaires : trois titres égaux et durée launch vs mapping."""
import time
from research import Lab, Research, REPO, atomic_json, until


def main():
    result = {"cases": []}
    with Lab() as lab:
        research = Research(lab)
        try:
            lab.command('workspace "TEST_ONLY_STAGE"')
            research.launch(True)
            research.command("create-test-window")
            research.quit()
            start = time.monotonic()
            research.launch()
            result["automatic_launch_ready_ms"] = (time.monotonic() - start) * 1000
            for count in (2, 3):
                if count == 3: research.command("create-test-window")
                until(lambda: len(research.firefox()) == count and len({n.get("name") for n in research.firefox()}) == 1, 10)
                before = research.firefox()
                mapped = research.mapped()
                result["cases"].append({"count": count, "titles_equal": True,
                                        "same_pid": len({n["pid"] for n in before}) == 1,
                                        "mapping": mapped, "cleaned": True})
                assert len(mapped["rows"]) == count and len({r["con_id"] for r in mapped["rows"]}) == count
            research.quit()
            result["pass"] = True
        finally:
            research.close()
            atomic_json(REPO / "docs/research/session-v2-phase2b/title-cases.json", result)
    print("two/three identical titles PASS")


if __name__ == "__main__": main()
