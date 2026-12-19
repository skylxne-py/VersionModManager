# The launcher leaves accessToken blank these days, so most accounts
# loaded here can only play offline.

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

ACCOUNT_FILES = ("launcher_accounts_microsoft_store.json", "launcher_accounts.json")


@dataclass
class Account:
    name: str
    uuid: str
    token: str = field(default="", repr=False)  # don't log this
    expires: datetime | None = None

    @property
    def online(self) -> bool:
        if not self.token or self.expires is None:
            return False
        return self.expires > datetime.now(timezone.utc) + timedelta(minutes=2)


def _parse_time(text) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def load_accounts(minecraft_dir: Path) -> list[Account]:
    found: dict[str, Account] = {}
    active: list[str] = []
    for filename in ACCOUNT_FILES:
        try:
            data = json.loads((Path(minecraft_dir) / filename).read_text(encoding="utf-8"))
            for entry in (data.get("accounts") or {}).values():
                profile = entry.get("minecraftProfile") or {}
                name, uuid = profile.get("name"), profile.get("id")
                if not name or not uuid:
                    continue
                account = Account(name, uuid, entry.get("accessToken") or "",
                                  _parse_time(entry.get("accessTokenExpiresAt")))
                if uuid not in found or (account.online and not found[uuid].online):
                    found[uuid] = account
                if entry.get("localId") == data.get("activeAccountLocalId"):
                    active.append(uuid)
        except (OSError, ValueError, AttributeError):
            continue
    return sorted(found.values(),
                  key=lambda a: active.index(a.uuid) if a.uuid in active else len(active))


def pick(accounts: list[Account], uuid: str = "") -> Account | None:
    return next((a for a in accounts if a.uuid == uuid), accounts[0] if accounts else None)
