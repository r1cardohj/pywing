"""Default-deny origin policy for web documents and IPC.

Trusted documents may load as top-level pages and may call Python commands.
Everything else is refused unless its origin is listed in
``[security] remote_origins``.
"""

from __future__ import annotations

import logging
import os
import webbrowser
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from urllib.parse import urlparse

from pywing.protocol import PYWING_HOST, PYWING_ORIGIN, PYWING_SCHEME

logger = logging.getLogger("pywing.security")

ABOUT_BLANK = "about:blank"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_DEFAULT_PORTS = {"http": 80, "https": 443}


class UntrustedUrlError(ValueError):
    """Raised when an app or window URL is not allowed by the origin policy."""


def is_dev_session() -> bool:
    """True while ``pyw dev`` (or an equivalent) has marked this process."""
    return os.environ.get("PYWING_DEV") == "1" or bool(
        os.environ.get("PYWING_DEV_URL")
    )


def is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    return host.strip("[]").lower() in LOOPBACK_HOSTS


def _default_port(scheme: str, port: int | None) -> int | None:
    if port is not None:
        return port
    return _DEFAULT_PORTS.get(scheme)


def origin_of(url: str | None) -> str | None:
    """Return a canonical origin for ``url``, or ``None`` if it has none."""
    if url is None:
        return None
    raw = str(url).strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme == "about":
        path = (parsed.path or "").lower()
        if path in {"", "blank"} and not parsed.netloc:
            return ABOUT_BLANK
        return f"about:{path}" if path else "about:"
    if scheme == PYWING_SCHEME:
        host = (parsed.hostname or "").lower()
        if host == PYWING_HOST:
            return PYWING_ORIGIN
        return f"{PYWING_SCHEME}://{host}" if host else None
    if scheme in {"http", "https"}:
        host = (parsed.hostname or "").lower()
        if not host:
            return None
        port = _default_port(scheme, parsed.port)
        default = _DEFAULT_PORTS[scheme]
        if ":" in host:
            host_display = f"[{host}]"
        else:
            host_display = host
        if port is None or port == default:
            return f"{scheme}://{host_display}"
        return f"{scheme}://{host_display}:{port}"
    # urlparse("D:\\app\\index.html") reports scheme "d"; that is a drive
    # letter, not a document origin.
    if scheme and len(scheme) > 1:
        return f"{scheme}:"
    return None


def has_url_scheme(url: str | None) -> bool:
    """True when ``url`` uses a real URL scheme rather than a local path."""
    if url is None:
        return False
    scheme = (urlparse(str(url).strip()).scheme or "").lower()
    return bool(scheme) and len(scheme) > 1


def normalize_remote_origin(raw: str) -> str:
    """Validate and canonicalize one ``remote_origins`` entry."""
    text = str(raw).strip()
    if not text:
        raise ValueError("remote origin must be a non-empty string")
    parsed = urlparse(text)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise ValueError(
            f"remote origin must be an http(s) origin, got {raw!r}"
        )
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError(
            f"remote origin must not include a path, query, or fragment, got {raw!r}"
        )
    origin = origin_of(text)
    if origin is None:
        raise ValueError(f"remote origin is invalid: {raw!r}")
    return origin


def require_loopback_dev_url(url: str, *, what: str = "dev URL") -> str:
    """Reject a Vite / ``PYWING_DEV_URL`` value that is not loopback http(s)."""
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"} or not is_loopback_host(parsed.hostname):
        raise UntrustedUrlError(
            f"{what} must be a loopback http(s) URL "
            f"(127.0.0.1, localhost, or ::1), got {url!r}"
        )
    return url.strip().rstrip("/")


def is_http_url(url: str | None) -> bool:
    if not url:
        return False
    scheme = (urlparse(str(url).strip()).scheme or "").lower()
    return scheme in {"http", "https"}


@dataclass(frozen=True)
class SecurityPolicy:
    """Shared allowlist used by config loading, hosts, and IPC."""

    remote_origins: tuple[str, ...] = ()

    @classmethod
    def from_origins(cls, origins: Iterable[str] | None) -> SecurityPolicy:
        normalized = tuple(
            normalize_remote_origin(item) for item in (origins or ())
        )
        # Preserve order while dropping duplicates.
        unique: list[str] = []
        for origin in normalized:
            if origin not in unique:
                unique.append(origin)
        return cls(remote_origins=tuple(unique))

    def trusted_origins(self, *, dev: bool | None = None) -> frozenset[str]:
        trusted = {PYWING_ORIGIN, ABOUT_BLANK, *self.remote_origins}
        use_dev = is_dev_session() if dev is None else dev
        if use_dev:
            dev_url = os.environ.get("PYWING_DEV_URL")
            if dev_url:
                try:
                    require_loopback_dev_url(dev_url, what="PYWING_DEV_URL")
                except UntrustedUrlError:
                    pass
                else:
                    origin = origin_of(dev_url)
                    if origin:
                        trusted.add(origin)
        return frozenset(trusted)

    def is_trusted_url(self, url: str | None, *, dev: bool | None = None) -> bool:
        origin = origin_of(url)
        if origin is None:
            return False
        return origin in self.trusted_origins(dev=dev)

    def ipc_allowed(self, source_url: str | None, *, dev: bool | None = None) -> bool:
        """IPC is allowed only when the host reports a trusted source origin."""
        if source_url is None or not str(source_url).strip():
            return False
        return self.is_trusted_url(source_url, dev=dev)

    def allow_toplevel_navigation(
        self, url: str | None, *, dev: bool | None = None
    ) -> bool:
        return self.is_trusted_url(url, dev=dev)

    def require_trusted_url(
        self,
        url: str,
        *,
        what: str = "URL",
        dev: bool | None = None,
    ) -> str:
        if self.is_trusted_url(url, dev=dev):
            return url
        origin = origin_of(url) or url
        listed = (
            ", ".join(self.remote_origins) if self.remote_origins else "(none)"
        )
        raise UntrustedUrlError(
            f"{what} {url!r} is not trusted (origin {origin!r}). "
            "Default documents are pywing://localhost, about:blank, and the "
            "loopback Vite origin during pyw dev. To load a remote page, add "
            f"its origin to [security] remote_origins (currently {listed}). "
            "A listed origin can call every registered Python command."
        )


def default_policy() -> SecurityPolicy:
    return SecurityPolicy()


def policy_from_app(app: object | None) -> SecurityPolicy:
    policy = getattr(app, "security", None)
    if isinstance(policy, SecurityPolicy):
        return policy
    return default_policy()


def open_external_url(url: str) -> bool:
    """Open an http(s) URL in the OS browser. Other schemes are ignored."""
    if not is_http_url(url):
        return False
    try:
        return bool(webbrowser.open(url, new=2))
    except Exception:  # noqa: BLE001 — browser launch must not crash the host
        logger.exception("failed to open external URL")
        return False


def handle_new_window(url: str | None) -> None:
    """Cancel the in-app window and send http(s) links to the OS browser."""
    if url and is_http_url(url):
        open_external_url(url)


def resolve_trusted_url(
    url: str,
    base_dir,
    *,
    asset_root=None,
    policy: SecurityPolicy | None = None,
    what: str = "window URL",
) -> str:
    """Resolve an app URL and refuse it when the origin is not trusted."""
    from pathlib import Path

    from pywing.protocol import resolve_url

    resolved = resolve_url(url, Path(base_dir), asset_root=asset_root)
    (policy or default_policy()).require_trusted_url(resolved, what=what)
    return resolved


def drop_untrusted_ipc(source_url: str | None, policy: SecurityPolicy) -> bool:
    """Return True when the IPC message must be dropped."""
    if policy.ipc_allowed(source_url):
        return False
    origin = origin_of(source_url) if source_url else None
    logger.warning("dropped IPC from untrusted origin %s", origin or "(unknown)")
    return True


def parse_remote_origins(value: object, *, path_label: str = "security.remote_origins") -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise ValueError(f"{path_label} must be a list of origin strings")
    origins: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise ValueError(f"{path_label}[{index}] must be a string")
        origins.append(item)
    return SecurityPolicy.from_origins(origins).remote_origins


__all__ = [
    "ABOUT_BLANK",
    "LOOPBACK_HOSTS",
    "SecurityPolicy",
    "UntrustedUrlError",
    "default_policy",
    "drop_untrusted_ipc",
    "handle_new_window",
    "has_url_scheme",
    "is_dev_session",
    "is_http_url",
    "is_loopback_host",
    "open_external_url",
    "origin_of",
    "parse_remote_origins",
    "policy_from_app",
    "require_loopback_dev_url",
    "resolve_trusted_url",
]
