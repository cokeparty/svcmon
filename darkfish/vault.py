"""마스터 비밀번호 하나로 잠그는 자격 증명 금고 (scrypt + AES-256-GCM).

금고 파일은 다른 PC로 옮겨도 마스터 비밀번호만 있으면 열린다.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

N, R, P = 32768, 8, 1


class WrongPassword(Exception):
    pass


class VaultCorrupt(Exception):
    pass


@dataclass(frozen=True)
class Credential:
    user: str
    password: str | None = field(default=None, repr=False)
    key_text: str | None = field(default=None, repr=False)
    key_pass: str | None = field(default=None, repr=False)


def _derive(master: str, salt: bytes, n: int = N, r: int = R, p: int = P) -> bytes:
    return hashlib.scrypt(master.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _read_header(path: Path) -> dict:
    try:
        h = json.loads(Path(path).read_text(encoding="utf-8"))
        for k in ("v", "n", "r", "p", "salt", "nonce", "ct"):
            h[k]
        return h
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise VaultCorrupt(f"금고 파일을 읽을 수 없음: {e}") from e


class Vault:
    def __init__(self, path: Path, key: bytes, salt: bytes, entries: dict):
        self.path = Path(path)
        self.key = key
        self._salt = salt
        self._entries = entries

    # 생성·열기
    @classmethod
    def create(cls, path: Path, master: str) -> "Vault":
        if not master:
            raise ValueError("마스터 비밀번호가 비어 있음")
        salt = os.urandom(16)
        v = cls(path, _derive(master, salt), salt, {})
        v._save()
        return v

    @classmethod
    def open(cls, path: Path, master: str) -> "Vault":
        h = _read_header(path)
        salt = base64.b64decode(h["salt"])
        return cls._decrypt(path, h, _derive(master, salt, h["n"], h["r"], h["p"]))

    @classmethod
    def open_with_key(cls, path: Path, key: bytes) -> "Vault":
        return cls._decrypt(path, _read_header(path), key)

    @classmethod
    def _decrypt(cls, path: Path, h: dict, key: bytes) -> "Vault":
        try:
            plain = AESGCM(key).decrypt(base64.b64decode(h["nonce"]), base64.b64decode(h["ct"]), None)
        except InvalidTag as e:
            raise WrongPassword("마스터 비밀번호가 틀림") from e
        except (ValueError, TypeError) as e:
            raise VaultCorrupt(f"금고 파일 손상: {e}") from e
        try:
            entries = json.loads(plain.decode("utf-8"))["entries"]
        except (ValueError, KeyError) as e:
            raise VaultCorrupt(f"금고 내용 손상: {e}") from e
        return cls(path, key, base64.b64decode(h["salt"]), entries)

    def _save(self) -> None:
        nonce = os.urandom(12)
        ct = AESGCM(self.key).encrypt(nonce, json.dumps({"entries": self._entries}).encode("utf-8"), None)
        body = json.dumps({"v": 1, "n": N, "r": R, "p": P, "salt": _b64(self._salt), "nonce": _b64(nonce), "ct": _b64(ct)})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(body, encoding="utf-8")
        try:
            os.replace(tmp, self.path)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise

    # 조회·변경
    def names(self) -> list[str]:
        return sorted(self._entries)

    def info(self, name: str) -> dict:
        e = self._entries[name]
        return {"user": e.get("user", ""), "has_password": bool(e.get("password")),
                "has_key": bool(e.get("key_text")), "updated": e.get("updated")}

    def get(self, name: str) -> Credential | None:
        e = self._entries.get(name)
        if e is None:
            return None
        return Credential(e.get("user", ""), e.get("password"), e.get("key_text"), e.get("key_pass"))

    def set(self, name: str, cred: Credential) -> None:
        old = dict(self._entries)
        self._entries[name] = {"user": cred.user, "password": cred.password, "key_text": cred.key_text,
                               "key_pass": cred.key_pass, "updated": int(time.time())}
        try:
            self._save()
        except OSError:
            self._entries = old
            raise

    def _save_or_rollback(self) -> None:
        """저장에 실패하면 메모리 상태(키·salt·항목)를 저장 전으로 되돌린다. 파일은 os.replace라 원래대로 남는다."""
        try:
            self._save()
        except OSError:
            self.key, self._salt, self._entries = self._snapshot
            raise

    def delete(self, name: str) -> None:
        self._snapshot = (self.key, self._salt, dict(self._entries))
        self._entries.pop(name, None)
        self._save_or_rollback()

    def change_master(self, new_master: str) -> None:
        if not new_master:
            raise ValueError("마스터 비밀번호가 비어 있음")
        self._snapshot = (self.key, self._salt, dict(self._entries))
        self._salt = os.urandom(16)
        self.key = _derive(new_master, self._salt)
        self._save_or_rollback()

    def check_master(self, master: str) -> bool:
        h = _read_header(self.path)
        return hmac.compare_digest(_derive(master, base64.b64decode(h["salt"]), h["n"], h["r"], h["p"]), self.key)


def import_csv(vault: Vault, csv_path: Path) -> int:
    """name,user,password,key_file,key_pass 열의 CSV를 금고에 넣는다."""
    count = 0
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            name = (row.get("name") or "").strip()
            if not name:
                continue
            key_text = None
            if (row.get("key_file") or "").strip():
                key_text = Path(row["key_file"].strip()).read_text(encoding="utf-8")
            vault.set(name, Credential((row.get("user") or "").strip(), row.get("password") or None,
                                       key_text, row.get("key_pass") or None))
            count += 1
    return count
