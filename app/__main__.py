"""`python -m app` → serve on HOST:PORT (defaults 0.0.0.0:8000, see .env.example).

With the default HOST=0.0.0.0 we also listen on IPv6 (::) when available. On Windows,
"localhost" resolves to ::1 first, and an IPv4-only server makes every localhost request wait
~2 s for the IPv6 attempt to fail (or time out entirely with short client timeouts).
"""

from __future__ import annotations

import logging
import socket
import sys

import uvicorn

from app.config import get_settings

log = logging.getLogger("app")


def _bind(family: socket.AddressFamily, host: str, port: int) -> socket.socket:
    sock = socket.socket(family, socket.SOCK_STREAM)
    if sys.platform != "win32":  # on Windows SO_REUSEADDR would allow port hijacking
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if family == socket.AF_INET6:
        sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
    sock.bind((host, port))
    sock.set_inheritable(True)
    return sock


def main() -> None:
    settings = get_settings()
    config = uvicorn.Config(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )
    server = uvicorn.Server(config)

    if settings.host != "0.0.0.0":
        server.run()
        return

    sockets = [_bind(socket.AF_INET, "0.0.0.0", settings.port)]
    if socket.has_ipv6:
        try:
            sockets.append(_bind(socket.AF_INET6, "::", settings.port))
        except OSError:  # IPv6 disabled (e.g. some containers): IPv4 only is fine
            pass
    print(
        f"Serving on http://0.0.0.0:{settings.port}"
        + (f" and http://[::]:{settings.port}" if len(sockets) > 1 else ""),
        flush=True,
    )
    server.run(sockets=sockets)


if __name__ == "__main__":
    main()
