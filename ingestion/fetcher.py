import ipaddress
import socket
import time
from collections.abc import Callable

import httpx

from config import FETCH_TIMEOUT_S, FETCH_USER_AGENT, MAX_FETCH_BYTES, MAX_REDIRECTS
from ingestion.errors import IngestError


def system_resolve(host):
    return [info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]


def public_ip(address):
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.scope_id or ip.is_site_local:
            raise IngestError("BLOCKED_ADDRESS")
        ip = ip.ipv4_mapped or ip
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        raise IngestError("BLOCKED_ADDRESS")
    return str(ip)


def pinned_url(url, resolve):
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise IngestError("FETCH_FAILED")
    if "%" in url.host:
        raise IngestError("BLOCKED_ADDRESS")
    try:
        literal = ipaddress.ip_address(url.host)
    except ValueError:
        literal = None
    addresses = [str(literal)] if literal else resolve(url.host)
    try:
        checked = [public_ip(addr) for addr in addresses]
    except ValueError as error:
        raise IngestError("BLOCKED_ADDRESS") from error
    if not checked:
        raise IngestError("FETCH_FAILED")
    return url.copy_with(host=checked[0])


def fetch_url(
    url: str, *, resolve: Callable[[str], list[str]], transport: httpx.BaseTransport | None = None
) -> str:
    deadline = time.monotonic() + FETCH_TIMEOUT_S
    try:
        target = httpx.URL(url)
        for _ in range(MAX_REDIRECTS + 1):
            pinned = pinned_url(target, resolve)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise IngestError("FETCH_FAILED")
            with (
                httpx.Client(transport=transport, trust_env=False, timeout=remaining) as client,
                client.stream(
                    "GET",
                    pinned,
                    headers={
                        "Host": target.netloc.decode("ascii"),
                        "Accept-Encoding": "identity",
                        "User-Agent": FETCH_USER_AGENT,
                    },
                    extensions={"sni_hostname": target.raw_host.decode("ascii")},
                ) as response,
            ):
                if response.has_redirect_location:
                    target = target.join(response.headers["location"])
                    continue
                if response.status_code != 200:
                    raise IngestError("FETCH_FAILED")
                if int(response.headers.get("content-length", 0)) > MAX_FETCH_BYTES:
                    raise IngestError("TOO_LARGE")
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise IngestError("FETCH_FAILED")
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > MAX_FETCH_BYTES:
                        raise IngestError("TOO_LARGE")
                    if time.monotonic() > deadline:
                        raise IngestError("FETCH_FAILED")
                    body.extend(chunk)
                return body.decode(response.encoding or "utf-8", errors="replace")
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, LookupError) as error:
        raise IngestError("FETCH_FAILED") from error
    raise IngestError("FETCH_FAILED")
