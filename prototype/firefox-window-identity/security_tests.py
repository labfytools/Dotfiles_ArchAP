"""Contrôles de protocole sur le vrai parseur/host, sans Firefox utilisateur."""
import json
from pathlib import Path
import socket
import struct
import subprocess
import sys
import threading
import uuid
from native_host import validate, no_duplicates, correlate


def run():
    results = []
    good = {"op": "map-window", "uuid": str(uuid.uuid4()), "runtime_token": uuid.uuid4().hex}
    def check(name, passed):
        results.append({"name": name, "pass": bool(passed)})
        assert passed, name
    check("valid_schema", validate(good) == good)
    invalid = [None, [], {}, {**good, "command": "echo forbidden"}, {**good, "op": "exec"},
               {**good, "uuid": "wrong"}, {**good, "uuid": 42}, {**good, "runtime_token": "x" * 10000},
               {**good, "runtime_token": []}, {**good, "uuid": "00000000-0000-1000-8000-000000000000"}]
    for index, message in enumerate(invalid):
        try: validate(message)
        except ValueError: check(f"invalid_schema_{index}", True)
        else: check(f"invalid_schema_{index}", False)
    try: no_duplicates([("op", "map-window"), ("op", "exec")])
    except ValueError: check("duplicate_json_keys", True)
    try: correlate(good, "/tmp/non-test-sway.sock")
    except ValueError: check("non_test_socket", True)
    root = Path(__file__).resolve().parent
    malformed = [struct.pack("=I", 0), struct.pack("=I", 4097), struct.pack("=I", 100) + b"{}",
                 struct.pack("=I", 1) + b"[", struct.pack("=I", 1) + b"\xff"]
    for index, payload in enumerate(malformed):
        process = subprocess.run([sys.executable, "-B", str(root / "native_host.py"), "/tmp/non-test-sway.sock"],
                                 input=payload, capture_output=True, timeout=8)
        size, = struct.unpack("=I", process.stdout[:4])
        value = json.loads(process.stdout[4:])
        check(f"wire_reject_{index}", process.returncode == 0 and size == len(process.stdout) - 4 and
              value == {"result": "INVALID_NATIVE_REQUEST"} and not process.stderr)
    # Faux serveur IPC local : prouve GET_TREE uniquement et unicité du marqueur.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="labfy-session-v2-TEST_ONLY-") as private:
        path = private + "/ipc.sock"
        marker = "[LABFY:" + good["runtime_token"] + "] "
        for count in (1, 2):
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(path)
                server.listen()
                observed = []
                def reply():
                    connection, _ = server.accept()
                    with connection:
                        observed.append(connection.recv(14))
                        tree = {"nodes": [{"id": i + 10, "app_id": "TEST_ONLY_FIREFOX", "name": marker + "synthetic"} for i in range(count)]}
                        encoded = json.dumps(tree).encode()
                        connection.sendall(struct.pack("<6sII", b"i3-ipc", len(encoded), 4) + encoded)
                thread = threading.Thread(target=reply)
                thread.start()
                answer = correlate(good, path)
                thread.join(timeout=3)
                check(f"readonly_ipc_{count}", observed == [struct.pack("<6sII", b"i3-ipc", 0, 4)])
                check(f"surface_cardinality_{count}", answer["result"] == ("OK" if count == 1 else "SURFACE_COLLISION"))
            Path(path).unlink()
    return results


if __name__ == "__main__":
    from research import REPO, atomic_json
    rows = run()
    atomic_json(REPO / "docs/research/session-v2-phase2b/security.json", {"checks": rows})
    print("security", len(rows), "PASS")
