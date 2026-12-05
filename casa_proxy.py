"""Proxy verso le API Casa di DashboardGardaTech (stesso contratto del motore)."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

UA = "MiniPC-Dashboard/1.0 (casa-proxy)"


def _load_dotenv() -> None:
    for path in (
        Path(__file__).resolve().parent / ".env",
        Path("/home/fulvio/tuya-scan/.env"),
    ):
        if not path.is_file():
            continue
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip().strip("'").strip('"')
                if key and key not in os.environ:
                    os.environ[key] = val
        except OSError:
            continue


_load_dotenv()


class CasaProxy:
    def __init__(self) -> None:
        self.base = (
            os.getenv("CASA_API_BASE") or os.getenv("CASA_UPSTREAM") or "https://gardatech.uk"
        ).rstrip("/")
        self.username = (
            os.getenv("CASA_API_USER") or os.getenv("CASA_USER") or "home"
        ).strip()
        self.password = (
            os.getenv("CASA_API_PASSWORD") or os.getenv("CASA_PASSWORD") or ""
        ).strip()
        self.token: str | None = None

    def configured(self) -> bool:
        return bool(self.base and self.password)

    def login(self) -> str:
        if not self.password:
            raise RuntimeError("CASA_API_PASSWORD mancante")
        body = urllib.parse.urlencode(
            {"username": self.username, "password": self.password}
        ).encode()
        req = urllib.request.Request(
            f"{self.base}/api/login",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": UA,
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
        tok = data.get("access_token")
        if not tok:
            raise RuntimeError(f"login senza token: {data}")
        self.token = str(tok)
        return self.token

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        last_err: Exception | None = None
        for _ in range(2):
            if not self.token:
                self.login()
            headers = {
                "Authorization": f"Bearer {self.token}",
                "User-Agent": UA,
                "Accept": "application/json",
            }
            if payload is not None:
                headers["Content-Type"] = "application/json"
            req = urllib.request.Request(
                f"{self.base}{path}",
                data=data,
                method=method,
                headers=headers,
            )
            try:
                with urllib.request.urlopen(req, timeout=12) as resp:
                    raw = resp.read().decode()
                    return json.loads(raw) if raw.strip() else {}
            except urllib.error.HTTPError as e:
                body = e.read().decode(errors="replace")
                if e.code == 401:
                    self.token = None
                    last_err = RuntimeError(f"auth fallita: {body[:200]}")
                    continue
                raise RuntimeError(f"HTTP {e.code}: {body[:300]}") from e
            except Exception as e:
                last_err = e
                break
        raise RuntimeError(str(last_err) if last_err else "proxy fallito")


_proxy: CasaProxy | None = None


def get_proxy() -> CasaProxy:
    global _proxy
    if _proxy is None:
        _proxy = CasaProxy()
    return _proxy
