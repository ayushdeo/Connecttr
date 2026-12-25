# app/core/safe_fetch.py
# Fetching web pages whose address came from a user, a search result or another page.
#
# Without checks such a request can be pointed at things only this server can reach:
# cloud metadata (169.254.169.254), the database, the engine's port (SSRF, OWASP A10).
# The check runs where the socket is opened: the name is resolved once, every address
# must be public, and the connection goes to that same address. So redirects and names
# that resolve differently the second time (DNS rebinding) are covered too.
import ipaddress
import socket
import time
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool, PoolManager
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.util.connection import create_connection

MAX_BYTES = 3 * 1024 * 1024
MAX_REDIRECTS = 5
ALLOWED_PORTS = {80, 443}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class BlockedAddress(requests.RequestException):
    """The address isn't a public website."""


def is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if addr.version == 6:
        # IPv4 addresses wrapped in IPv6 are judged by the address inside
        inner = addr.ipv4_mapped or addr.sixtofour
        if inner is None and addr in _NAT64:
            inner = ipaddress.ip_address(int(addr) & 0xFFFFFFFF)
        if inner is not None:
            return is_public(str(inner))
    return addr.is_global and not addr.is_multicast


def _public_addresses(host: str, port: int) -> list[str]:
    if port not in ALLOWED_PORTS:
        raise BlockedAddress("only the standard web ports are allowed")
    ips = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    if not ips or not all(is_public(ip) for ip in ips):
        raise BlockedAddress("not a public website")
    return ips


def _connect(conn):
    last = None
    for ip in _public_addresses(conn.host.strip("[]"), conn.port):
        try:
            return create_connection((ip, conn.port), conn.timeout, source_address=conn.source_address,
                                     socket_options=conn.socket_options)
        except OSError as e:
            last = e
    raise last or OSError("could not connect")


class _HTTP(HTTPConnection):
    def _new_conn(self):
        return _connect(self)


class _HTTPS(HTTPSConnection):  # the certificate is still checked against the host name
    def _new_conn(self):
        return _connect(self)


class _HTTPPool(HTTPConnectionPool):
    ConnectionCls = _HTTP


class _HTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _HTTPS


class _Adapter(HTTPAdapter):
    def init_poolmanager(self, connections, maxsize, block=False, **kw):
        self.poolmanager = PoolManager(num_pools=connections, maxsize=maxsize, block=block, **kw)
        self.poolmanager.pool_classes_by_scheme = {"http": _HTTPPool, "https": _HTTPSPool}


def check_url(url: str) -> None:
    """Raise BlockedAddress unless this is an http(s) address of a public site."""
    try:
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise BlockedAddress("not a web address")
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise BlockedAddress("not a web address")
    try:
        _public_addresses(parts.hostname, port)
    except (OSError, UnicodeError) as e:
        if isinstance(e, BlockedAddress):
            raise
        raise BlockedAddress("that address doesn't exist")


def safe_get(url: str, *, headers: dict | None = None, timeout: int = 15) -> requests.Response:
    """requests.get for untrusted addresses. Reads at most MAX_BYTES within `timeout`
    seconds overall and returns a normal Response with that body."""
    if urlsplit(url).scheme not in ("http", "https"):
        raise BlockedAddress("not a web address")
    with requests.Session() as s:
        s.trust_env = False  # a proxy would connect on our behalf and skip the check
        s.max_redirects = MAX_REDIRECTS
        s.adapters.clear()  # http and https only
        s.mount("http://", _Adapter())
        s.mount("https://", _Adapter())
        r = s.get(url, headers=headers, timeout=timeout, stream=True)
        body, deadline = bytearray(), time.monotonic() + timeout
        for chunk in r.iter_content(64 * 1024):
            body += chunk
            if len(body) >= MAX_BYTES or time.monotonic() > deadline:
                break
        r.close()
        r._content = bytes(body[:MAX_BYTES])
        r._content_consumed = True
        return r
