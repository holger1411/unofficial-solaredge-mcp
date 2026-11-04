# tests/test_token_store.py
import json
import logging
import os
import stat
import subprocess

import pytest

from solaredge_mcp.token_store import (
    FallbackTokenStore,
    FileTokenStore,
    KeyringTokenStore,
    MacSecurityCLIKeychain,
    build_token_store,
)

from .conftest import FakeKeyring, make_settings


def test_keyring_store_stores_bare_token_string():
    kr = FakeKeyring()
    store = KeyringTokenStore("SOLAREDGE_REFRESH_TOKEN", "agenticos", backend=kr)
    assert store.load() is None
    store.save("RT-1")
    assert kr.items[("SOLAREDGE_REFRESH_TOKEN", "agenticos")] == "RT-1"  # not JSON
    assert store.load() == "RT-1"


def test_keyring_store_reads_existing_item_and_strips_whitespace():
    kr = FakeKeyring()
    kr.items[("svc", "user")] = "EXISTING-RT\n"
    assert KeyringTokenStore("svc", "user", backend=kr).load() == "EXISTING-RT"


def test_file_store_roundtrip_with_0600_and_0700(tmp_path):
    path = tmp_path / "cfg" / "solaredge-mcp" / "token.json"
    store = FileTokenStore(path)
    assert store.load() is None
    store.save("RT-FILE")
    assert json.loads(path.read_text()) == {"refresh_token": "RT-FILE"}
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700
    store.save("RT-FILE-2")  # atomic overwrite keeps perms, leaves no temp files
    assert store.load() == "RT-FILE-2"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert sorted(p.name for p in path.parent.iterdir()) == ["token.json"]


def test_file_store_ignores_corrupt_file(tmp_path):
    path = tmp_path / "token.json"
    path.write_text("not json")
    assert FileTokenStore(path).load() is None


def test_fallback_uses_file_when_keyring_fails(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    file_store = FileTokenStore(tmp_path / "t.json")
    store = FallbackTokenStore(KeyringTokenStore("s", "u", backend=FakeKeyring(fail=True)), file_store)
    assert store.load() is None
    store.save("RT-SECRET-FALLBACK")
    assert file_store.load() == "RT-SECRET-FALLBACK"
    assert store.load() == "RT-SECRET-FALLBACK"
    assert "file" in store.describe()
    assert "RT-SECRET-FALLBACK" not in caplog.text


def test_fallback_prefers_keyring_when_available(tmp_path):
    kr = FakeKeyring()
    file_store = FileTokenStore(tmp_path / "t.json")
    store = FallbackTokenStore(KeyringTokenStore("s", "u", backend=kr), file_store)
    store.save("RT-K")
    assert kr.items[("s", "u")] == "RT-K"
    assert file_store.load() is None
    assert store.load() == "RT-K"


def test_build_token_store_respects_setting(tmp_path):
    file_only = build_token_store(make_settings(token_store="file", token_file=tmp_path / "x.json"))
    assert isinstance(file_only, FileTokenStore)
    combined = build_token_store(
        make_settings(token_store="keyring", keyring_service="SVC", keyring_username="USR",
                      token_file=tmp_path / "x.json")
    )
    assert isinstance(combined, FallbackTokenStore)
    assert (combined.primary.service, combined.primary.username) == ("SVC", "USR")


class _FakeRun:
    """Records `security` invocations; emulates a keychain item."""

    def __init__(self):
        self.value = None
        self.calls = []

    def __call__(self, args, input=None, **kwargs):
        self.calls.append((args, input))
        if args[1] == "find-generic-password":
            if self.value is None:
                return subprocess.CompletedProcess(args, 44, "", "not found")
            return subprocess.CompletedProcess(args, 0, self.value + "\n", "")
        if args[1] == "-i":
            # add-generic-password -a "u" -s "s" -U -w "VALUE"
            self.value = input.rsplit("-w ", 1)[1].strip().strip('"')
            return subprocess.CompletedProcess(args, 0, "", "")
        raise AssertionError(args)


def test_macos_security_backend_keeps_secret_out_of_argv(monkeypatch):
    fake = _FakeRun()
    monkeypatch.setattr(subprocess, "run", fake)
    backend = MacSecurityCLIKeychain()
    assert backend.get_password("SOLAREDGE_REFRESH_TOKEN", "agenticos") is None
    backend.set_password("SOLAREDGE_REFRESH_TOKEN", "agenticos", "RT-MAC")
    assert backend.get_password("SOLAREDGE_REFRESH_TOKEN", "agenticos") == "RT-MAC"
    for args, stdin in fake.calls:
        assert "RT-MAC" not in " ".join(args)
    write = [c for c in fake.calls if c[0][1] == "-i"][0]
    assert '-a "agenticos" -s "SOLAREDGE_REFRESH_TOKEN" -U -w "RT-MAC"' in write[1]


def test_macos_security_backend_verifies_write(monkeypatch):
    fake = _FakeRun()

    def broken(args, input=None, **kwargs):
        if args[1] == "-i":
            return subprocess.CompletedProcess(args, 0, "", "")  # silently ignored
        return fake(args, input, **kwargs)

    monkeypatch.setattr(subprocess, "run", broken)
    with pytest.raises(OSError, match="verified"):
        MacSecurityCLIKeychain().set_password("s", "u", "RT")


def test_macos_security_backend_rejects_newlines():
    with pytest.raises(ValueError):
        MacSecurityCLIKeychain().set_password("s", "u", "a\nb")
