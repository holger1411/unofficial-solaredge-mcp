# src/solaredge_mcp/token_store.py
"""Persistent storage for the OAuth refresh token.

SolarEdge rotates the refresh token on every refresh and invalidates the old
one, so the store is the single source of truth and is re-read before each
refresh. Two backends:

- ``KeyringTokenStore``: the OS credential store via ``keyring``. The value is
  the bare refresh-token string (no JSON), so an existing item — e.g. a macOS
  keychain entry ``-s <service> -a <username>`` — can be used directly.
- ``FileTokenStore``: a JSON file written atomically with 0600 permissions in a
  0700 directory.

``build_token_store`` returns the keyring store with an automatic file fallback
when keyring is unavailable or fails (e.g. no backend on a headless Linux box).
Token values are never logged or included in exception messages.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Protocol

from .errors import AuthError

logger = logging.getLogger(__name__)

SECURITY_BINARY = "/usr/bin/security"


class TokenStore(Protocol):
    def load(self) -> str | None: ...

    def save(self, refresh_token: str) -> None: ...

    def describe(self) -> str: ...


class KeyringTokenStore:
    """Bare refresh token in the OS keyring (service/username)."""

    def __init__(self, service: str, username: str, backend: Any | None = None) -> None:
        self.service = service
        self.username = username
        self._backend = backend

    def _keyring(self) -> Any:
        if self._backend is None:
            self._backend = default_keyring_backend()
        return self._backend

    def load(self) -> str | None:
        value = self._keyring().get_password(self.service, self.username)
        return value.strip() if value else None

    def save(self, refresh_token: str) -> None:
        self._keyring().set_password(self.service, self.username, refresh_token)

    def describe(self) -> str:
        return f"keyring (service={self.service!r}, username={self.username!r})"


class MacSecurityCLIKeychain:
    """keyring-compatible backend that talks to the macOS keychain via ``/usr/bin/security``.

    Items created with ``security add-generic-password`` (e.g. by shell
    tooling) trust only the ``security`` binary; accessing them through the
    Security framework from Python triggers a GUI prompt, which blocks a
    headless MCP server. Going through the same CLI avoids that and keeps the
    item's access control list intact (``-U`` updates in place). The secret is
    passed on stdin to ``security -i`` — never as a command-line argument.
    """

    def __init__(self, binary: str = SECURITY_BINARY, timeout: float = 20.0) -> None:
        self.binary = binary
        self.timeout = timeout

    def get_password(self, service: str, username: str) -> str | None:
        result = subprocess.run(
            [self.binary, "find-generic-password", "-a", username, "-s", service, "-w"],
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )
        if result.returncode == 44:  # errSecItemNotFound
            return None
        if result.returncode != 0:
            raise OSError(f"security find-generic-password failed (exit {result.returncode}).")
        return result.stdout.rstrip("\n") or None

    def set_password(self, service: str, username: str, password: str) -> None:
        if any(ch in password for ch in "\r\n"):
            raise ValueError("Refusing to store a value containing a line break.")

        def quote(value: str) -> str:
            return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

        command = (
            f"add-generic-password -a {quote(username)} -s {quote(service)} "
            f"-U -w {quote(password)}\n"
        )
        subprocess.run(
            [self.binary, "-i"],
            input=command,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )
        # `security -i` does not report failures via its exit code: read back.
        if self.get_password(service, username) != password:
            raise OSError("Keychain write could not be verified.")


def default_keyring_backend() -> Any:
    """``security`` CLI on macOS, otherwise the ``keyring`` package."""
    if sys.platform == "darwin" and os.path.exists(SECURITY_BINARY):
        return MacSecurityCLIKeychain()
    import keyring

    return keyring


class FileTokenStore:
    """Refresh token in a JSON file (0600) inside a 0700 directory."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path).expanduser()

    def load(self) -> str | None:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            logger.warning("Token file %s is not valid JSON; ignoring it.", self.path)
            return None
        token = data.get("refresh_token") if isinstance(data, dict) else None
        return token or None

    def save(self, refresh_token: str) -> None:
        directory = self.path.parent
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=directory, prefix=".token-", suffix=".tmp")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"refresh_token": refresh_token}, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass
            raise
        os.chmod(self.path, 0o600)

    def describe(self) -> str:
        return f"file ({self.path})"


class FallbackTokenStore:
    """Keyring first; on any keyring failure use the file store instead."""

    def __init__(self, primary: KeyringTokenStore, fallback: FileTokenStore) -> None:
        self.primary = primary
        self.fallback = fallback
        self._lock = threading.Lock()
        self._use_fallback = False

    def _fail_over(self, action: str, exc: Exception) -> None:
        if not self._use_fallback:
            logger.warning(
                "Keyring %s failed (%s); falling back to token file %s.",
                action,
                type(exc).__name__,
                self.fallback.path,
            )
        self._use_fallback = True

    def load(self) -> str | None:
        with self._lock:
            if not self._use_fallback:
                try:
                    token = self.primary.load()
                except Exception as exc:  # noqa: BLE001 - any backend error means "unavailable"
                    self._fail_over("read", exc)
                else:
                    if token:
                        return token
            return self.fallback.load()

    def save(self, refresh_token: str) -> None:
        with self._lock:
            if not self._use_fallback:
                try:
                    self.primary.save(refresh_token)
                    return
                except Exception as exc:  # noqa: BLE001
                    self._fail_over("write", exc)
            try:
                self.fallback.save(refresh_token)
            except OSError as exc:
                raise AuthError(
                    "Could not persist the rotated refresh token "
                    f"({type(exc).__name__}). Run `solaredge-mcp auth` again.",
                ) from exc

    def describe(self) -> str:
        active = self.fallback if self._use_fallback else self.primary
        return active.describe()


def build_token_store(settings: Any) -> TokenStore:
    """Create the configured store (``keyring`` with file fallback, or ``file``)."""
    file_store = FileTokenStore(settings.token_file)
    if settings.token_store == "file":
        return file_store
    return FallbackTokenStore(
        KeyringTokenStore(settings.keyring_service, settings.keyring_username), file_store
    )
