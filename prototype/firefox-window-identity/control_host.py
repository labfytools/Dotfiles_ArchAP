#!/usr/bin/python3
"""Transport du pilote TEST_ONLY distinct du host read-only de corrélation.

Aucune exécution de commande : passage de JSON encadré au socket privé possédé
par le harness. Les opérations de test sont allowlistées dans l'extension.
"""
import select
import socket
import sys
from native_host import read_message, write_message


def main(path):
    if not path.startswith("/tmp/labfy-session-v2-TEST_ONLY-"):
        raise ValueError("NON_TEST_SOCKET_FORBIDDEN")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.connect(path)
        stream = connection.makefile("rwb", buffering=0)
        while True:
            ready, _, _ = select.select([sys.stdin.buffer.raw, stream], [], [], 30)
            if not ready: break
            for source in ready:
                try: value = read_message(source)
                except ValueError: return
                write_message(stream if source is sys.stdin.buffer.raw else sys.stdout.buffer, value)


if __name__ == "__main__": main(sys.argv[1])
