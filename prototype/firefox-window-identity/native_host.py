#!/usr/bin/python3
"""Native host de corrélation TEST_ONLY, protocole borné et IPC lecture seule.

WHY : aucun titre sémantique ne doit franchir la frontière du processus.
CONTRACT : chemins épinglés par le lanceur privé, jamais fournis par message.
INVARIANT : seules les réponses GET_TREE sont consultées ; aucun shell ni IPC
mutateur, aucune conservation/transmission du suffixe du titre.
"""
import json
import re
import select
import socket
import struct
import sys
import time

LIMIT = 4096
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")
TOKEN = re.compile(r"[0-9a-f]{32}\Z")


def exact_read(stream, size, timeout=5):
    result = bytearray()
    end = time.monotonic() + timeout
    while len(result) < size:
        delay = end - time.monotonic()
        if delay <= 0 or not select.select([stream], [], [], delay)[0]:
            raise ValueError("MESSAGE_TIMEOUT")
        part = stream.read(size - len(result))
        if not part: raise ValueError("MESSAGE_TRUNCATED")
        result.extend(part)
    return bytes(result)


def no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result: raise ValueError("DUPLICATE_FIELD")
        result[key] = value
    return result


def read_message(stream):
    size, = struct.unpack("=I", exact_read(stream, 4))
    if size == 0 or size > LIMIT: raise ValueError("MESSAGE_BOUNDS")
    return json.loads(exact_read(stream, size), object_pairs_hook=no_duplicates)


def write_message(stream, value):
    data = json.dumps(value, separators=(",", ":")).encode()
    if len(data) > LIMIT: raise ValueError("MESSAGE_BOUNDS")
    stream.write(struct.pack("=I", len(data)) + data)
    stream.flush()


def validate(message):
    if not isinstance(message, dict) or set(message) != {"op", "uuid", "runtime_token"}:
        raise ValueError("MESSAGE_SCHEMA")
    if message["op"] != "map-window": raise ValueError("OP_NOT_ALLOWED")
    if not isinstance(message["uuid"], str) or not UUID.fullmatch(message["uuid"]):
        raise ValueError("INVALID_UUID")
    if not isinstance(message["runtime_token"], str) or not TOKEN.fullmatch(message["runtime_token"]):
        raise ValueError("INVALID_TOKEN")
    return message


def get_tree(path):
    if not path.startswith("/tmp/labfy-session-v2-TEST_ONLY-"):
        raise ValueError("NON_TEST_SOCKET_FORBIDDEN")
    with socket.socket(socket.AF_UNIX) as connection:
        end = time.monotonic() + 2
        connection.settimeout(2)
        connection.connect(path)
        connection.sendall(struct.pack("<6sII", b"i3-ipc", 0, 4))
        def read(size):
            data = bytearray()
            while len(data) < size:
                remaining = end - time.monotonic()
                if remaining <= 0: raise ValueError("IPC_TIMEOUT")
                connection.settimeout(remaining)
                part = connection.recv(size - len(data))
                if not part: raise ValueError("IPC_CLOSED")
                data.extend(part)
            return data
        magic, size, kind = struct.unpack("<6sII", read(14))
        if magic != b"i3-ipc" or kind != 4 or size > 4 * 1024 * 1024:
            raise ValueError("IPC_BOUNDS")
        return json.loads(read(size))


def walk(node):
    yield node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        yield from walk(child)


def correlate(message, path):
    message = validate(message)
    prefix = "[LABFY:" + message["runtime_token"] + "] "
    end = time.monotonic() + 2
    while True:
        # Le titre est nécessaire à la comparaison de préfixe, mais son suffixe
        # n'est ni extrait, ni journalisé, ni retourné.
        ids = [n["id"] for n in walk(get_tree(path))
               if n.get("app_id") == "TEST_ONLY_FIREFOX" and (n.get("name") or "").startswith(prefix)]
        if len(ids) > 1: return {"result": "SURFACE_COLLISION"}
        if ids: return {"result": "OK", "uuid": message["uuid"], "con_id": ids[0]}
        if time.monotonic() >= end: return {"result": "CORRELATION_TIMEOUT"}
        time.sleep(.02)


def main(path):
    try:
        answer = correlate(read_message(sys.stdin.buffer.raw), path)
    except (ValueError, OSError, RecursionError):
        answer = {"result": "INVALID_NATIVE_REQUEST"}
    write_message(sys.stdout.buffer, answer)


if __name__ == "__main__":
    main(sys.argv[1])
