from __future__ import annotations

import base64
import json
import os
import platform
import random
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import time
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from urllib import error, parse, request


def _load_secrets() -> dict[str, str]:
    """按优先级加载凭据：config/secrets.json > 内置默认值。

    内置默认凭据为各平台公开 OAuth App 的 Client ID/Secret，开箱即用。
    如需使用自己的 OAuth App，在项目根目录创建 config/secrets.json 覆盖对应字段。
    参见 config/secrets.json.example 和 README 中的『自定义凭据』章节。
    """
    # ── 内置默认凭据（各平台公开 OAuth App）────────────────────────────────
    _defaults: dict[str, str] = {
        "archive_dir_name": "wyl-lnp",
        "codex_auth_client_id": "app_EMoamEEZ73f0CkXaXp7hrann",
        "antigravity_client_id": "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com",
        "antigravity_client_secret": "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",
        "antigravity_fallback_project_id": "bamboo-precept-lgxtn",
        "claude_client_id": "9d1c250a-e61b-44d9-88ed-5944d1962f5e",
    }
    # ── 用户自定义覆盖（可选）────────────────────────────────────────────────
    _root = Path(__file__).resolve().parent.parent
    _secrets_file = _root / "config" / "secrets.json"
    _file_secrets: dict[str, str] = {}
    if _secrets_file.exists():
        try:
            _file_secrets = json.loads(_secrets_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    def _get(key: str) -> str:
        # 环境变量 > secrets.json > 内置默认值
        env_val = os.environ.get(key.upper(), "").strip()
        if env_val:
            return env_val
        file_val = str(_file_secrets.get(key, "")).strip()
        if file_val:
            return file_val
        return _defaults.get(key, "")

    return {k: _get(k) for k in _defaults}


_SECRETS = _load_secrets()


class CodexService:
    # 凭据优先级：环境变量 > config/secrets.json > 内置默认值（开箱即用）
    # 如需自定义凭据，参见 config/secrets.json.example 和 README。
    ARCHIVE_DIR_NAME = _SECRETS["archive_dir_name"]
    AUTH_CLIENT_ID = _SECRETS["codex_auth_client_id"]
    AUTH_TOKEN_URL = "https://auth.openai.com/oauth/token"
    USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"

    # Antigravity (Google) 配置
    ANTIGRAVITY_CLIENT_ID = _SECRETS["antigravity_client_id"]
    ANTIGRAVITY_CLIENT_SECRET = _SECRETS["antigravity_client_secret"]
    ANTIGRAVITY_TOKEN_URL = "https://oauth2.googleapis.com/token"
    ANTIGRAVITY_BASE_URL = "https://daily-cloudcode-pa.googleapis.com"
    ANTIGRAVITY_FETCH_MODELS_URL = f"{ANTIGRAVITY_BASE_URL}/v1internal:fetchAvailableModels"
    ANTIGRAVITY_LOAD_CODE_ASSIST_URL = f"{ANTIGRAVITY_BASE_URL}/v1internal:loadCodeAssist"
    ANTIGRAVITY_USER_AGENT = "antigravity/windows/amd64"
    ANTIGRAVITY_FALLBACK_PROJECT_ID = _SECRETS["antigravity_fallback_project_id"]

    # Claude 配置
    CLAUDE_CLIENT_ID = _SECRETS["claude_client_id"]
    CLAUDE_TOKEN_URL = "https://platform.claude.com/v1/oauth/token"

    
    STARTUP_REFRESH_WINDOW_MINUTES = 0
    STARTUP_REFRESH_THROTTLE_SECONDS = 1.0
    STARTUP_REFRESH_RETRY_SECONDS = (60.0, 120.0)
    BULK_REFRESH_THROTTLE_SECONDS = 1.0
    TOKEN_KEEPALIVE_BASE_HOURS = 24
    TOKEN_KEEPALIVE_JITTER_MINUTES = (120, 720)
    TOKEN_KEEPALIVE_INITIAL_DELAY_MINUTES = (20, 90)
    TOKEN_KEEPALIVE_POLL_SECONDS = 60.0
    TOKEN_KEEPALIVE_ERROR_BACKOFF_MINUTES = 720
    TOKEN_KEEPALIVE_MAX_ACCOUNTS_PER_CYCLE = 1
    _startup_refresh_started = False
    _startup_refresh_guard = threading.Lock()
    _token_keepalive_started = False
    _token_keepalive_guard = threading.Lock()
    _bulk_refresh_lock = threading.RLock()

    def __init__(self, accounts_path: str = "config/accounts.json"):
        self.root = Path(__file__).resolve().parent.parent
        self.accounts_path = self.root / accounts_path
        self.settings_path = self.root / "config" / "settings.json"
        self.accounts_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.accounts_path.exists():
            self.accounts_path.write_text("{}", encoding="utf-8")
        if not self.settings_path.exists():
            self.settings_path.write_text(json.dumps(self.default_settings(), ensure_ascii=False, indent=2), encoding="utf-8")
        self.archive_dir = self.codex_dir / self.ARCHIVE_DIR_NAME
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self._state_lock = threading.RLock()
        self._kickoff_startup_refresh()
        if self.is_token_keepalive_enabled():
            self._kickoff_token_keepalive_loop()

    @property
    def codex_dir(self) -> Path:
        custom = str(os.environ.get("CODEX_HOME") or "").strip()
        return Path(custom).expanduser() if custom else Path.home() / ".codex"

    @property
    def antigravity_config_dir(self) -> Path:
        """Antigravity (OpenCode) 配置目录"""
        custom = str(os.environ.get("OPENCODE_CONFIG_DIR") or "").strip()
        if custom:
            return Path(custom).expanduser()
        return Path.home() / ".config" / "opencode"

    @property
    def antigravity_accounts_file(self) -> Path:
        """Antigravity 账号配置文件"""
        return self.antigravity_config_dir / "antigravity-accounts.json"

    @property
    def antigravity_app_support_dir(self) -> Path:
        return Path.home() / "Library" / "Application Support" / "Antigravity"

    @property
    def antigravity_state_db(self) -> Path:
        return self.antigravity_app_support_dir / "User" / "globalStorage" / "state.vscdb"

    @property
    def auth_file(self) -> Path:
        return self.codex_dir / "auth.json"

    @property
    def config_file(self) -> Path:
        return self.codex_dir / "config.toml"

    def get_accounts(self) -> dict[str, dict[str, Any]]:
        with self._state_lock:
            try:
                return json.loads(self.accounts_path.read_text(encoding="utf-8"))
            except Exception:
                return {}

    def save_accounts(self, accounts: dict[str, dict[str, Any]]) -> None:
        with self._state_lock:
            self.accounts_path.write_text(
                json.dumps(accounts, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def _load_accounts_locked(self) -> dict[str, dict[str, Any]]:
        try:
            return json.loads(self.accounts_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    @staticmethod
    def default_settings() -> dict[str, Any]:
        return {
            "token_keepalive_enabled": False,
            "antigravity_enabled": True,
            "default_account_alias": None,
        }

    def get_settings(self) -> dict[str, Any]:
        with self._state_lock:
            try:
                raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
            merged = self.default_settings()
            merged.update(raw if isinstance(raw, dict) else {})
            return merged

    def save_settings(self, settings: dict[str, Any]) -> None:
        with self._state_lock:
            merged = self.default_settings()
            merged.update(settings if isinstance(settings, dict) else {})
            self.settings_path.write_text(
                json.dumps(merged, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def is_token_keepalive_enabled(self) -> bool:
        return bool(self.get_settings().get("token_keepalive_enabled"))

    def set_token_keepalive_enabled(self, enabled: bool) -> dict[str, Any]:
        settings = self.get_settings()
        settings["token_keepalive_enabled"] = bool(enabled)
        self.save_settings(settings)
        if enabled:
            self._kickoff_token_keepalive_loop()
        return settings

    def get_default_account_alias(self) -> str | None:
        alias = self.get_settings().get("default_account_alias")
        alias = str(alias).strip() if alias is not None else ""
        return alias or None

    def set_default_account(self, alias: str) -> dict[str, Any]:
        with self._state_lock:
            accounts = self._load_accounts_locked()
            if alias not in accounts:
                raise ValueError(f"Account '{alias}' not found.")
            settings = self.get_settings()
            settings["default_account_alias"] = alias
            self.save_settings(settings)
            return settings

    @staticmethod
    def _identity_sort_value(value: Any) -> str:
        text = str(value or "").strip().lower()
        return text or "~"

    @staticmethod
    def _is_member_plan(plan: str | None) -> bool:
        return str(plan or "").strip().lower() not in {"", "n/a", "unknown", "free"}

    @staticmethod
    def _has_five_hour_limit(limits: list[dict[str, Any]] | None) -> bool:
        return any(str(limit.get("label") or "").strip().lower() == "5h" for limit in limits or [])

    @classmethod
    def _get_current_auth_identity(cls, auth_payload: dict[str, Any] | None) -> tuple[str | None, str | None, str | None]:
        if not auth_payload:
            return None, None, None
        tokens = auth_payload.get("tokens", {})
        id_token = tokens.get("id_token", "")
        access_token = tokens.get("access_token", "")
        email = cls.parse_jwt_email(id_token) if id_token else None
        plan = cls.parse_jwt_plan(id_token) if id_token else None
        account_id = tokens.get("account_id") or cls.extract_chatgpt_account_id(access_token)
        account_id = str(account_id) if account_id else None
        return (email or None, plan or None, account_id)

    def _current_auth_identity(self) -> tuple[str | None, str | None, str | None]:
        if not self.auth_file.exists():
            return None, None, None
        try:
            payload = json.loads(self.auth_file.read_text(encoding="utf-8"))
        except Exception:
            return None, None, None
        return self._get_current_auth_identity(payload)

    def _current_antigravity_identity(self) -> tuple[str | None, str | None]:
        current = self.get_current_antigravity_session()
        if not current:
            return None, None
        email = str(current.get("email") or "").strip() or None
        project_id = str(
            current.get("managedProjectId") or current.get("projectId") or ""
        ).strip() or None
        return email, project_id

    def _current_session_identity(self) -> dict[str, Any]:
        email, plan, account_id = self._current_auth_identity()
        if email or account_id:
            return {
                "account_type": "chatgpt",
                "email": email,
                "plan": plan,
                "account_id": account_id,
            }
        ag_email, project_id = self._current_antigravity_identity()
        if ag_email:
            # 从 accounts.json 中寻找匹配的 plan，避免硬编码 google
            accounts = self.get_accounts()
            matched_alias = self._resolve_account_alias(accounts, email=ag_email, account_id=ag_email)
            plan = accounts[matched_alias].get("plan") if matched_alias else "google"
            
            return {
                "account_type": "antigravity",
                "email": ag_email,
                "plan": plan or "google",
                "account_id": ag_email,
                "project_id": project_id,
            }
            
        claude_email, _ = self._current_claude_identity()
        if claude_email:
            accounts = self.get_accounts()
            matched_alias = self._resolve_account_alias(accounts, email=claude_email, account_id=claude_email)
            plan = accounts[matched_alias].get("plan") if matched_alias else "claude"
            return {
                "account_type": "claude",
                "email": claude_email,
                "plan": plan,
                "account_id": claude_email,
            }
            
        return {
            "account_type": None,
            "email": None,
            "plan": None,
            "account_id": None,
        }

    @staticmethod
    def _coerce_float(value: Any, default: float = 0.0) -> float:
        try:
            return float(value)
        except Exception:
            return default

    @staticmethod
    def _parse_datetime_value(value: Any) -> datetime | None:
        if value in (None, "", "N/A", "n/a", "unknown", "Unknown"):
            return None
        if isinstance(value, datetime):
            return value.replace(tzinfo=None) if value.tzinfo else value
        if isinstance(value, (int, float)):
            try:
                return datetime.fromtimestamp(float(value))
            except Exception:
                return None
        text = str(value).strip()
        if not text:
            return None
            
        lower_text = text.lower()
        if "in " in lower_text or "refresh" in lower_text or "reset" in lower_text:
            if re.search(r'\d+\s*(day|hour|minute|second)', lower_text):
                try:
                    m_days = re.search(r'(\d+)\s*day', lower_text)
                    m_hours = re.search(r'(\d+)\s*hour', lower_text)
                    m_mins = re.search(r'(\d+)\s*minute', lower_text)
                    m_secs = re.search(r'(\d+)\s*second', lower_text)
                    
                    days = int(m_days.group(1)) if m_days else 0
                    hours = int(m_hours.group(1)) if m_hours else 0
                    minutes = int(m_mins.group(1)) if m_mins else 0
                    seconds = int(m_secs.group(1)) if m_secs else 0
                    
                    if days or hours or minutes or seconds:
                        return datetime.now() + timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
                except Exception:
                    pass

        candidates = [text, text.replace("Z", "+00:00")]
        for candidate in candidates:
            try:
                parsed = datetime.fromisoformat(candidate)
                if parsed.tzinfo is not None:
                    return parsed.astimezone().replace(tzinfo=None)
                return parsed
            except Exception:
                pass
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y/%m/%d %H:%M:%S"):
            try:
                return datetime.strptime(text, fmt)
            except Exception:
                continue
        return None

    @staticmethod
    def _parse_summary_pairs(text: Any) -> dict[str, str]:
        pairs: dict[str, str] = {}
        for part in str(text or "").split(" / "):
            if ":" not in part:
                continue
            label, value = part.split(":", 1)
            pairs[label.strip()] = value.strip()
        return pairs

    def _extract_limits_from_payload(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        raw_limits = payload.get("usage_limits") or []
        limits: list[dict[str, Any]] = []
        if raw_limits:
            for raw in raw_limits:
                if not raw:
                    continue
                limits.append(
                    {
                        "label": str(raw.get("label") or "Unknown"),
                        "left_percent": self._coerce_float(raw.get("left_percent"), 0.0),
                        "reset_at_text": str(raw.get("reset_at") or "N/A"),
                        "reset_at_dt": self._parse_datetime_value(raw.get("reset_at")),
                    }
                )
            return limits

        left_map = self._parse_summary_pairs(payload.get("usage_left"))
        reset_map = self._parse_summary_pairs(payload.get("reset_at"))
        for label, left_text in left_map.items():
            try:
                left_percent = float(left_text.replace("%", "").strip())
            except Exception:
                left_percent = 0.0
            limits.append(
                {
                    "label": label,
                    "left_percent": left_percent,
                    "reset_at_text": reset_map.get(label, "N/A"),
                    "reset_at_dt": self._parse_datetime_value(reset_map.get(label)),
                }
            )
        return limits

    def _account_refresh_profile(
        self,
        alias: str,
        payload: dict[str, Any],
        current_account_type: str | None = None,
        current_email: str | None = None,
        current_account_id: str | None = None,
        now: datetime | None = None,
        refresh_window_minutes: int | None = None,
    ) -> dict[str, Any]:
        limits = self._extract_limits_from_payload(payload)
        now = now or datetime.now()
        refresh_window_minutes = (
            self.STARTUP_REFRESH_WINDOW_MINUTES if refresh_window_minutes is None else refresh_window_minutes
        )
        reset_candidates = [limit for limit in limits if limit.get("reset_at_dt") is not None]
        next_reset = min(reset_candidates, key=lambda item: item["reset_at_dt"]) if reset_candidates else None
        next_reset_dt = next_reset.get("reset_at_dt") if next_reset else None
        next_reset_text = next_reset.get("reset_at_text") if next_reset else "N/A"
        next_reset_minutes = None
        if next_reset_dt is not None:
            next_reset_minutes = int(round((next_reset_dt - now).total_seconds() / 60.0))

        quota_candidates = [limit.get("left_percent", 0.0) for limit in limits if isinstance(limit.get("left_percent"), (int, float))]
        has_quota = any(percent > 0 for percent in quota_candidates)
        is_member = self._is_member_plan(payload.get("plan")) or self._has_five_hour_limit(limits)
        preferred_label = "5h" if is_member else "Weekly"
        preferred_limit = next(
            (limit for limit in limits if str(limit.get("label") or "").strip().lower() == preferred_label.lower()),
            None,
        )
        if preferred_limit is None and limits:
            preferred_limit = limits[0]
        quota_percent = self._coerce_float(preferred_limit.get("left_percent") if preferred_limit else 0.0, 0.0)
        account_id = str(payload.get("account_id") or "").strip() or None
        if not account_id and payload.get("tokens"):
            try:
                token_payload = payload.get("tokens", {})
                account_id = str(token_payload.get("account_id") or "").strip() or None
            except Exception:
                account_id = None
        current_match = False
        payload_type = str(payload.get("account_type") or "chatgpt").strip().lower()
        if current_account_type and payload_type == current_account_type.lower():
            if current_account_id and account_id and current_account_id.lower() == account_id.lower():
                current_match = True
            elif current_email and str(payload.get("email") or "").lower() == current_email.lower():
                current_match = True

        refresh_due = False
        if next_reset_dt is not None:
            refresh_due = next_reset_dt < now + timedelta(minutes=refresh_window_minutes)

        # JSON does not support Infinity, so use a large finite timestamp for "no reset time".
        next_reset_sort = next_reset_dt.timestamp() if next_reset_dt is not None else 253402300799.0
        alias_key = self._identity_sort_value(alias)
        account_key = self._identity_sort_value(account_id or payload.get("email"))
        member_with_quota = is_member and has_quota
        sort_bucket = (
            0 if current_match else 1,
            0 if member_with_quota else 1,
            0 if is_member else 1,
            0 if has_quota else 1,
            -quota_percent,
            next_reset_sort,
            alias_key,
            account_key,
        )

        return {
            "alias": alias,
            "account_id": account_id,
            "is_current": current_match,
            "is_member": is_member,
            "has_quota": has_quota,
            "quota_percent": quota_percent,
            "refresh_due": refresh_due,
            "next_reset_at": next_reset_text,
            "next_reset_minutes": next_reset_minutes,
            "next_reset_ts": next_reset_sort,
            "sort_current_rank": 0 if current_match else 1,
            "sort_member_quota_rank": 0 if member_with_quota else 1,
            "sort_membership_rank": 0 if is_member else 1,
            "sort_quota_rank": 0 if has_quota else 1,
            "sort_quota_percent_rank": -quota_percent,
            "sort_reset_rank": next_reset_sort,
            "sort_bucket": sort_bucket,
            "sort_rank": sort_bucket[:6],
            "usage_limits": limits,
        }

    def get_account_sort_profile(
        self,
        alias: str,
        payload: dict[str, Any],
        current_account_type: str | None = None,
        current_email: str | None = None,
        current_account_id: str | None = None,
        now: datetime | None = None,
        refresh_window_minutes: int | None = None,
    ) -> dict[str, Any]:
        return self._account_refresh_profile(
            alias,
            payload,
            current_account_type=current_account_type,
            current_email=current_email,
            current_account_id=current_account_id,
            now=now,
            refresh_window_minutes=refresh_window_minutes,
        )

    def _account_sort_key(
        self,
        alias: str,
        payload: dict[str, Any],
        current_account_type: str | None = None,
        current_email: str | None = None,
        current_account_id: str | None = None,
        now: datetime | None = None,
        refresh_window_minutes: int | None = None,
    ) -> tuple[Any, ...]:
        profile = self._account_refresh_profile(
            alias,
            payload,
            current_account_type,
            current_email,
            current_account_id,
            now,
            refresh_window_minutes=refresh_window_minutes,
        )
        return tuple(profile["sort_bucket"])

    @staticmethod
    def _public_usage_limits(limits: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        public_limits: list[dict[str, Any]] = []
        for limit in limits or []:
            if not limit:
                continue
            public_limits.append(
                {
                    "label": str(limit.get("label") or "Unknown"),
                    "left_percent": float(limit.get("left_percent") or 0.0),
                    "reset_at": str(limit.get("reset_at") or limit.get("reset_at_text") or "N/A"),
                }
            )
        return public_limits

    def _resolve_account_alias(
        self,
        accounts: dict[str, dict[str, Any]],
        alias: str | None = None,
        email: str | None = None,
        account_id: str | None = None,
    ) -> str | None:
        if alias and alias in accounts:
            return alias
        if account_id:
            lowered = account_id.lower()
            for candidate, data in accounts.items():
                stored = str(data.get("account_id") or "").strip().lower()
                if stored and stored == lowered:
                    return candidate
        if email:
            lowered_email = email.lower()
            for candidate, data in accounts.items():
                if str(data.get("email") or "").lower() == lowered_email:
                    return candidate
        return None

    def _build_account_row(
        self,
        alias: str,
        payload: dict[str, Any],
        current_account_type: str | None = None,
        current_email: str | None = None,
        current_account_id: str | None = None,
        now: datetime | None = None,
        refresh_window_minutes: int | None = None,
    ) -> dict[str, Any]:
        profile = self._account_refresh_profile(
            alias,
            payload,
            current_account_type,
            current_email,
            current_account_id,
            now,
            refresh_window_minutes=refresh_window_minutes,
        )
        row = dict(payload)
        row.update(profile)
        row["alias"] = alias
        if row.get("is_member") and not self._is_member_plan(row.get("plan")):
            row["plan"] = "plus"
        if row.get("is_member"):
            row["subscription_until_text"] = (
                self._format_subscription_until(row.get("subscription_until"))
                if row.get("subscription_until")
                else "未记录（精准刷新后更新）"
            )
        else:
            row["subscription_until_text"] = "N/A"
        row["sort_key"] = list(profile["sort_bucket"])
        row["usage_limits"] = self._public_usage_limits(profile.get("usage_limits"))
        row.update(self._read_token_keepalive_summary(alias, now=now))
        return row

    def build_dashboard_snapshot(
        self,
        include_live_current_snapshot: bool = True,
        refresh_window_minutes: int | None = None,
    ) -> dict[str, Any]:
        current_identity = self._current_session_identity()
        current_account_type = current_identity.get("account_type")
        current_email = current_identity.get("email")
        current_plan = current_identity.get("plan")
        current_account_id = current_identity.get("account_id")
        current = self.get_current_account_info()
        live = (
            self.sync_current_account_usage_snapshot()
            if include_live_current_snapshot and current_account_type == "chatgpt"
            else None
        )
        now = datetime.now()
        rows = []
        accounts = self.get_accounts()
        matched_alias = self._resolve_account_alias(accounts, email=current_email, account_id=current_account_id)
        antigravity_email, _antigravity_project_id = self._current_antigravity_identity()
        active_antigravity_alias = self._resolve_account_alias(
            accounts,
            email=antigravity_email,
            account_id=antigravity_email,
        )
        current_display_plan = current_plan or current.get("plan")
        default_alias = self.get_default_account_alias()
        for alias, payload in accounts.items():
            effective_payload = self._normalize_account_snapshot_fields(payload)
            if matched_alias and alias == matched_alias and current_plan:
                effective_payload["plan"] = current_plan
            item = self._build_account_row(
                alias,
                effective_payload,
                current_account_type,
                current_email,
                current_account_id,
                now,
                refresh_window_minutes=refresh_window_minutes,
            )
            item["is_default"] = bool(default_alias and alias == default_alias)
            item["is_active_provider"] = bool(
                item.get("account_type") == "antigravity" and active_antigravity_alias and alias == active_antigravity_alias
            )
            if live and matched_alias and alias == matched_alias:
                item["usage_left"] = live.get("summary_left", item.get("usage_left", "N/A"))
                item["reset_at"] = live.get("summary_reset", item.get("reset_at", "N/A"))
                item["usage_limits"] = live.get("limits", item.get("usage_limits", []))
            if matched_alias and alias == matched_alias and item.get("is_member") and not self._is_member_plan(current_display_plan):
                current_display_plan = item.get("plan") or "plus"
            rows.append(item)
        rows.sort(key=lambda item: tuple(item.get("sort_key") or ()))
        current["plan"] = current_display_plan
        return {
            "current": current,
            "accounts": rows,
            "settings": self.get_settings(),
            "integrations": {
                "antigravity": self.get_antigravity_status(),
            },
        }

    def iter_accounts_for_display(self) -> list[dict[str, Any]]:
        return self.build_dashboard_snapshot(include_live_current_snapshot=False)["accounts"]

    def get_sorted_accounts_snapshot(self, include_live_current_snapshot: bool = False) -> list[dict[str, Any]]:
        return self.build_dashboard_snapshot(include_live_current_snapshot=include_live_current_snapshot)["accounts"]

    def _startup_refresh_worker(self) -> None:
        try:
            self.refresh_due_accounts_precise(background=True)
        except Exception:
            pass

    def _kickoff_startup_refresh(self) -> None:
        cls = self.__class__
        with cls._startup_refresh_guard:
            if cls._startup_refresh_started:
                return
            cls._startup_refresh_started = True
        thread = threading.Thread(target=self._startup_refresh_worker, name="codex-startup-refresh", daemon=True)
        thread.start()

    def _next_token_keepalive_time(self, now: datetime | None = None) -> datetime:
        now = now or datetime.now()
        low, high = self.TOKEN_KEEPALIVE_JITTER_MINUTES
        jitter_minutes = random.randint(int(low), int(high))
        return now + timedelta(hours=self.TOKEN_KEEPALIVE_BASE_HOURS, minutes=jitter_minutes)

    def _initial_token_keepalive_time(self, now: datetime | None = None) -> datetime:
        now = now or datetime.now()
        low, high = self.TOKEN_KEEPALIVE_INITIAL_DELAY_MINUTES
        delay_minutes = random.randint(int(low), int(high))
        return now + timedelta(minutes=delay_minutes)

    def _save_keepalive_schedule(
        self,
        auth_payload: dict[str, Any],
        auth_path: Path,
        next_refresh_at: datetime | None = None,
        error_message: str | None = None,
    ) -> None:
        if next_refresh_at is not None:
            auth_payload["next_token_refresh_at"] = next_refresh_at.isoformat()
        if error_message:
            auth_payload["token_keepalive_error"] = str(error_message)
        else:
            auth_payload.pop("token_keepalive_error", None)
        self._save_auth_payload(auth_path, auth_payload)

    def _ensure_token_keepalive_schedule(
        self,
        alias: str,
        auth_payload: dict[str, Any],
        auth_path: Path,
        now: datetime | None = None,
    ) -> tuple[datetime, str | None]:
        del alias
        now = now or datetime.now()
        next_refresh_dt = self._parse_datetime_value(auth_payload.get("next_token_refresh_at"))
        error_message = str(auth_payload.get("token_keepalive_error") or "").strip() or None
        if next_refresh_dt is not None:
            return next_refresh_dt, error_message

        last_refresh_dt = self._parse_datetime_value(auth_payload.get("last_refresh"))
        if last_refresh_dt is not None:
            due_base = last_refresh_dt + timedelta(hours=self.TOKEN_KEEPALIVE_BASE_HOURS)
            if due_base > now:
                next_refresh_dt = self._next_token_keepalive_time(last_refresh_dt)
            else:
                next_refresh_dt = self._initial_token_keepalive_time(now)
        else:
            try:
                auth_mtime_dt = datetime.fromtimestamp(auth_path.stat().st_mtime)
            except Exception:
                auth_mtime_dt = None
            if auth_mtime_dt is not None and auth_mtime_dt + timedelta(hours=self.TOKEN_KEEPALIVE_BASE_HOURS) > now:
                next_refresh_dt = self._next_token_keepalive_time(auth_mtime_dt)
            else:
                next_refresh_dt = self._initial_token_keepalive_time(now)
        self._save_keepalive_schedule(auth_payload, auth_path, next_refresh_dt, error_message=error_message)
        return next_refresh_dt, error_message

    def _read_token_keepalive_summary(self, alias: str, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now()
        try:
            auth_payload, auth_path = self._load_account_auth(alias)
        except Exception:
            return {
                "last_token_refresh_at": None,
                "next_token_refresh_at": None,
                "token_refresh_due": False,
                "token_keepalive_error": None,
            }
        next_refresh_dt, error_message = self._ensure_token_keepalive_schedule(alias, auth_payload, auth_path, now=now)
        last_refresh_dt = self._parse_datetime_value(auth_payload.get("last_refresh"))
        return {
            "last_token_refresh_at": last_refresh_dt.isoformat() if last_refresh_dt else None,
            "next_token_refresh_at": next_refresh_dt.isoformat() if next_refresh_dt else None,
            "token_refresh_due": next_refresh_dt <= now,
            "token_keepalive_error": error_message,
        }

    def _token_keepalive_targets(self, now: datetime | None = None) -> list[str]:
        now = now or datetime.now()
        targets: list[tuple[float, str]] = []
        for alias in self.get_accounts().keys():
            try:
                auth_payload, auth_path = self._load_account_auth(alias)
            except Exception:
                continue
            next_refresh_dt, _error_message = self._ensure_token_keepalive_schedule(alias, auth_payload, auth_path, now=now)
            if next_refresh_dt <= now:
                targets.append((next_refresh_dt.timestamp(), alias))
        targets.sort(key=lambda item: (item[0], item[1].lower()))
        return [alias for _ts, alias in targets]

    def refresh_access_token_for_alias(self, alias: str) -> dict[str, Any]:
        with self._bulk_refresh_lock:
            with self._state_lock:
                auth_payload, auth_path = self._load_account_auth(alias)
                tokens = auth_payload.get("tokens", {})
                refresh_token = str(tokens.get("refresh_token") or "").strip()
                if not refresh_token:
                    raise ValueError("缺少 refresh_token，无法自动刷新登录凭据。")
                tokens.update(self.refresh_access_token_payload(refresh_token))
                tokens = self._persist_refreshed_tokens(alias, auth_payload, auth_path, tokens)
                next_refresh_dt = self._next_token_keepalive_time()
                self._save_keepalive_schedule(auth_payload, auth_path, next_refresh_dt, error_message=None)
                return {
                    "alias": alias,
                    "ok": True,
                    "last_refresh": auth_payload.get("last_refresh"),
                    "next_token_refresh_at": next_refresh_dt.isoformat(),
                    "account_id": tokens.get("account_id"),
                }

    def _record_token_keepalive_failure(self, alias: str, message: str, now: datetime | None = None) -> None:
        now = now or datetime.now()
        try:
            auth_payload, auth_path = self._load_account_auth(alias)
        except Exception:
            return
        next_refresh_dt = now + timedelta(minutes=self.TOKEN_KEEPALIVE_ERROR_BACKOFF_MINUTES)
        self._save_keepalive_schedule(auth_payload, auth_path, next_refresh_dt, error_message=message)

    def _token_keepalive_worker(self) -> None:
        while True:
            try:
                if not self.is_token_keepalive_enabled():
                    time.sleep(self.TOKEN_KEEPALIVE_POLL_SECONDS)
                    continue
                due_aliases = self._token_keepalive_targets()[: self.TOKEN_KEEPALIVE_MAX_ACCOUNTS_PER_CYCLE]
                for alias in due_aliases:
                    try:
                        self.refresh_access_token_for_alias(alias)
                    except Exception as exc:
                        self._record_token_keepalive_failure(alias, str(exc))
                    time.sleep(self.BULK_REFRESH_THROTTLE_SECONDS)
            except Exception:
                pass
            time.sleep(self.TOKEN_KEEPALIVE_POLL_SECONDS)

    def _kickoff_token_keepalive_loop(self) -> None:
        cls = self.__class__
        with cls._token_keepalive_guard:
            if cls._token_keepalive_started:
                return
            cls._token_keepalive_started = True
        thread = threading.Thread(target=self._token_keepalive_worker, name="codex-token-keepalive", daemon=True)
        thread.start()

    @staticmethod
    def plan_supports_five_hour(plan: str | None) -> bool:
        return str(plan or "").strip().lower() not in {"", "n/a", "unknown", "free"}

    @staticmethod
    def _decode_jwt_payload(token: str) -> dict[str, Any]:
        try:
            parts = token.split(".")
            if len(parts) != 3:
                return {}
            payload = parts[1] + "=" * (-len(parts[1]) % 4)
            return json.loads(base64.urlsafe_b64decode(payload))
        except Exception:
            return {}

    @classmethod
    def parse_jwt_email(cls, token: str) -> str:
        return str(cls._decode_jwt_payload(token).get("email") or "")

    @classmethod
    def parse_jwt_plan(cls, token: str) -> str:
        auth = cls._decode_jwt_payload(token).get("https://api.openai.com/auth", {})
        return str(auth.get("chatgpt_plan_type") or "unknown")

    @classmethod
    def parse_jwt_subscription_until(cls, token: str) -> str | None:
        auth = cls._decode_jwt_payload(token).get("https://api.openai.com/auth", {})
        value = auth.get("chatgpt_subscription_active_until")
        return str(value) if value else None

    @classmethod
    def extract_chatgpt_account_id(cls, token: str) -> str:
        auth = cls._decode_jwt_payload(token).get("https://api.openai.com/auth", {})
        return str(auth.get("chatgpt_account_id") or "")

    @classmethod
    def is_token_expired(cls, access_token: str) -> bool:
        exp = cls._decode_jwt_payload(access_token).get("exp")
        return not isinstance(exp, (int, float)) or float(exp) < time.time() + 60

    @staticmethod
    def _utc_now_iso() -> str:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    @staticmethod
    def _request_json(
        url: str,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        data: dict[str, Any] | None = None,
        timeout: int = 20,
    ) -> tuple[dict[str, Any], str]:
        encoded = parse.urlencode(data).encode("utf-8") if data is not None else None
        req = request.Request(url, method=method, data=encoded)
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        with request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
        return json.loads(body), body

    def refresh_access_token_payload(self, refresh_token: str) -> dict[str, str]:
        payload = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.AUTH_CLIENT_ID,
        }
        try:
            data, _ = self._request_json(self.AUTH_TOKEN_URL, method="POST", data=payload)
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")
            detail = ""
            try:
                error_payload = json.loads(body)
                detail = str((error_payload.get("error") or {}).get("message") or "").strip()
            except Exception:
                detail = body[:200].strip()
            detail_lower = detail.lower()
            if "refresh token has already been used" in detail_lower or "signing in again" in detail_lower:
                detail = "登录凭据已过期或已被轮换，请切换到该账号重新登录后再保存。"
            elif exc.code == 401:
                detail = "登录凭据已失效，请切换到该账号重新登录后再保存。"
            suffix = f"：{detail}" if detail else ""
            raise ValueError(
                f"自动刷新登录凭据失败（{exc.code} {exc.reason}）{suffix}"
            ) from exc
        except error.URLError as exc:
            raise ValueError(f"自动刷新登录凭据请求失败：{exc}") from exc
        return {
            "access_token": data.get("access_token", ""),
            "id_token": data.get("id_token", ""),
            "refresh_token": data.get("refresh_token") or refresh_token,
        }

    @staticmethod
    def should_force_refresh_token(message: str) -> bool:
        lowered = message.lower()
        markers = (
            "token_invalidated",
            "authentication token has been invalidated",
            "401 unauthorized",
            "usage api failed: 401",
        )
        return any(marker in lowered for marker in markers)

    def _account_auth_path(self, alias: str) -> Path:
        return self.archive_dir / alias / "auth.json"

    def _load_account_auth(self, alias: str) -> tuple[dict[str, Any], Path]:
        auth_path = self._account_auth_path(alias)
        if not auth_path.exists():
            raise FileNotFoundError(f"auth.json not found for {alias}")
        return json.loads(auth_path.read_text(encoding="utf-8")), auth_path

    @staticmethod
    def _save_auth_payload(path: Path, payload: dict[str, Any]) -> None:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _snapshot_for_storage(snapshot: dict[str, Any] | None) -> dict[str, Any] | None:
        if not snapshot:
            return None
        limits = snapshot.get("limits", [])
        normalized_limits = [
            {
                "label": limit.get("label", "Unknown"),
                "left_percent": float(limit.get("left_percent", 0.0)),
                "left_text": limit.get("left_text", ""),
                "reset_at": limit.get("reset_at", "unknown"),
            }
            for limit in limits
        ]
        summary_left = " / ".join(limit.get("left_text", "") for limit in normalized_limits) or "N/A"
        summary_reset = " / ".join(
            f"{limit.get('label', 'Unknown')}: {limit.get('reset_at', 'unknown')}" for limit in normalized_limits
        ) or "N/A"
        
        result = {
            "limits": normalized_limits,
            "summary_left": summary_left,
            "summary_reset": summary_reset,
            "usage_limits": normalized_limits,
            "usage_left": summary_left,
            "reset_at": summary_reset,
        }
        
        # 保存套餐信息
        if snapshot.get("plan"):
            result["plan"] = snapshot["plan"]
            
        return result

    @staticmethod
    def _normalize_account_snapshot_fields(payload: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(payload)
        if not normalized.get("usage_limits") and isinstance(normalized.get("limits"), list):
            normalized["usage_limits"] = normalized.get("limits")
        if not normalized.get("usage_left") and normalized.get("summary_left"):
            normalized["usage_left"] = normalized.get("summary_left")
        if not normalized.get("reset_at") and normalized.get("summary_reset"):
            normalized["reset_at"] = normalized.get("summary_reset")
        return normalized

    @staticmethod
    def _label_for_window(minutes: int | None) -> str:
        if minutes is None:
            return "Unknown"
        if minutes >= 10080:
            return "Weekly"
        if 240 <= minutes <= 360:
            return "5h"
        return f"{minutes}m"

    @classmethod
    def _label_for_usage_window(cls, window: dict[str, Any] | None) -> str:
        if not window:
            return "Unknown"
        seconds = window.get("limit_window_seconds")
        minutes = int(round(seconds / 60)) if isinstance(seconds, (int, float)) and seconds > 0 else None
        minutes = minutes if minutes is not None else window.get("window_minutes")
        return cls._label_for_window(minutes)

    @staticmethod
    def _format_reset_time(timestamp: Any) -> str:
        if isinstance(timestamp, (int, float)):
            try:
                return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")
            except Exception:
                return "unknown"
        return "unknown"

    @classmethod
    def _format_subscription_until(cls, value: Any) -> str:
        parsed = cls._parse_datetime_value(value)
        if parsed is not None:
            return parsed.strftime("%Y-%m-%d %H:%M")
        text = str(value or "").strip()
        if not text:
            return "N/A"
        try:
            return datetime.fromtimestamp(float(text)).strftime("%Y-%m-%d %H:%M")
        except Exception:
            return text

    def _update_account_plan_from_auth(self, alias: str, tokens: dict[str, Any]) -> None:
        with self._state_lock:
            accounts = self._load_accounts_locked()
            if alias not in accounts:
                return
            plan = self.parse_jwt_plan(tokens.get("id_token", ""))
            email = self.parse_jwt_email(tokens.get("id_token", ""))
            subscription_until = self.parse_jwt_subscription_until(tokens.get("id_token", ""))
            account_id = str(tokens.get("account_id") or self.extract_chatgpt_account_id(tokens.get("access_token", "")) or "").strip() or None
            payload = accounts[alias]
            changed = False
            if plan and payload.get("plan") != plan:
                payload["plan"] = plan
                changed = True
            if email and payload.get("email") != email:
                payload["email"] = email
                changed = True
            if subscription_until and payload.get("subscription_until") != subscription_until:
                payload["subscription_until"] = subscription_until
                changed = True
            if account_id and payload.get("account_id") != account_id:
                payload["account_id"] = account_id
                changed = True
            if changed:
                self.save_accounts(accounts)

    def _mirror_current_auth_if_same_account(self, alias: str, auth_payload: dict[str, Any]) -> None:
        if not self.auth_file.exists():
            return
        try:
            current = json.loads(self.auth_file.read_text(encoding="utf-8"))
        except Exception:
            return
        current_tokens = current.get("tokens", {})
        alias_tokens = auth_payload.get("tokens", {})
        current_account_id = current_tokens.get("account_id") or self.extract_chatgpt_account_id(
            current_tokens.get("access_token", "")
        )
        alias_account_id = alias_tokens.get("account_id") or self.extract_chatgpt_account_id(
            alias_tokens.get("access_token", "")
        )
        if current_account_id and alias_account_id and current_account_id == alias_account_id:
            self._save_auth_payload(self.auth_file, auth_payload)

    def _persist_refreshed_tokens(
        self,
        alias: str,
        auth_payload: dict[str, Any],
        auth_path: Path,
        tokens: dict[str, Any],
    ) -> dict[str, Any]:
        tokens["account_id"] = tokens.get("account_id") or self.extract_chatgpt_account_id(
            tokens.get("access_token", "")
        )
        auth_payload["tokens"] = tokens
        auth_payload["last_refresh"] = self._utc_now_iso()
        self._save_auth_payload(auth_path, auth_payload)
        self._mirror_current_auth_if_same_account(alias, auth_payload)
        self._update_account_plan_from_auth(alias, tokens)
        return tokens

    def _save_usage_snapshot_for_identity(
        self,
        snapshot: dict[str, Any],
        alias: str | None = None,
        email: str | None = None,
        account_id: str | None = None,
    ) -> bool:
        if not snapshot:
            return False
        stored = self._snapshot_for_storage(snapshot)
        if not stored:
            return False
        with self._state_lock:
            accounts = self._load_accounts_locked()
            target_alias = self._resolve_account_alias(accounts, alias=alias, email=email, account_id=account_id)
            if not target_alias or target_alias not in accounts:
                return False
            changed = False
            for source, target in (
                ("summary_left", "usage_left"),
                ("summary_reset", "reset_at"),
                ("limits", "usage_limits"),
                ("plan", "plan"),
            ):
                if source in stored and accounts[target_alias].get(target) != stored[source]:
                    accounts[target_alias][target] = stored[source]
                    changed = True
            if changed:
                self.save_accounts(accounts)
            return changed

    def _build_precise_snapshot(self, usage: dict[str, Any]) -> dict[str, Any] | None:
        windows = [
            (usage.get("rate_limit") or {}).get("primary_window"),
            (usage.get("rate_limit") or {}).get("secondary_window"),
        ]
        limits = []
        seen_labels: set[str] = set()
        for window in windows:
            if not window:
                continue
            label = self._label_for_usage_window(window)
            if label in seen_labels:
                continue
            seen_labels.add(label)
            try:
                used_percent = float(window.get("used_percent") or 0)
            except Exception:
                used_percent = 0.0
            reset_at = window.get("reset_at")
            if reset_at is None:
                after = window.get("reset_after_seconds")
                if isinstance(after, (int, float)) and after >= 0:
                    reset_at = int(time.time() + after)
            left_percent = round(max(0.0, 100.0 - used_percent), 1)
            limits.append(
                {
                    "label": label,
                    "left_percent": left_percent,
                    "left_text": f"{label}: {left_percent}%",
                    "reset_at": self._format_reset_time(reset_at),
                }
            )
        if not limits:
            return None
        return {
            "limits": limits,
            "summary_left": " / ".join(limit["left_text"] for limit in limits),
            "summary_reset": " / ".join(f"{limit['label']}: {limit['reset_at']}" for limit in limits),
        }

    def refresh_precise_usage_for_alias(self, alias: str) -> dict[str, Any]:
        with self._bulk_refresh_lock:
            with self._state_lock:
                auth_payload, auth_path = self._load_account_auth(alias)
                tokens = auth_payload.get("tokens", {})
                access_token = tokens.get("access_token") or ""
                refresh_token = tokens.get("refresh_token")
                account_id = tokens.get("account_id") or self.extract_chatgpt_account_id(access_token)

                if not access_token:
                    raise ValueError("Missing access_token")
                if not account_id:
                    raise ValueError("Missing ChatGPT account id")

                if self.is_token_expired(access_token):
                    if not refresh_token:
                        raise ValueError("Token expired and refresh_token is missing")
                    tokens.update(self.refresh_access_token_payload(refresh_token))
                    tokens = self._persist_refreshed_tokens(alias, auth_payload, auth_path, tokens)
                    access_token = tokens.get("access_token") or ""
                    account_id = tokens.get("account_id") or self.extract_chatgpt_account_id(access_token)

                def fetch_once(token_value: str, account_value: str) -> dict[str, Any]:
                    headers = {
                        "Authorization": f"Bearer {token_value}",
                        "Accept": "application/json",
                        "ChatGPT-Account-Id": account_value,
                    }
                    try:
                        usage_data, _ = self._request_json(self.USAGE_URL, headers=headers)
                        return usage_data
                    except error.HTTPError as exc:
                        body = exc.read().decode("utf-8", "ignore")
                        raise ValueError(f"Usage API failed: {exc.code} {body[:200]}")
                    except error.URLError as exc:
                        raise ValueError(f"Usage API request failed: {exc}")

                try:
                    usage = fetch_once(access_token, account_id)
                except ValueError as exc:
                    if not refresh_token or not self.should_force_refresh_token(str(exc)):
                        raise
                    tokens.update(self.refresh_access_token_payload(refresh_token))
                    tokens = self._persist_refreshed_tokens(alias, auth_payload, auth_path, tokens)
                    access_token = tokens.get("access_token") or ""
                    account_id = tokens.get("account_id") or self.extract_chatgpt_account_id(access_token)
                    usage = fetch_once(access_token, account_id)

                snapshot = self._build_precise_snapshot(usage)
                if not snapshot:
                    raise ValueError("Usage API returned no quota windows")

                self._save_usage_snapshot_for_alias(alias, snapshot)
                self._update_account_plan_from_auth(alias, tokens)
                return snapshot

    def get_current_email_and_plan(self) -> tuple[str | None, str | None]:
        email, plan, _account_id = self._current_auth_identity()
        return email, plan

    def get_current_account_info(self) -> dict[str, str]:
        identity = self._current_session_identity()
        account_type = identity.get("account_type")
        email = identity.get("email")
        plan = identity.get("plan")
        account_id = identity.get("account_id")
        if not email:
            return {"alias": "No active login", "email": "N/A", "plan": "N/A", "account_type": "unknown"}
        accounts = self.get_accounts()
        matched_alias = self._resolve_account_alias(accounts, email=email, account_id=account_id)
        if matched_alias:
            payload = accounts[matched_alias]
            return {
                "alias": matched_alias,
                "email": email,
                "plan": plan or payload.get("plan", "Unknown"),
                "account_id": account_id or payload.get("account_id", ""),
                "account_type": account_type or payload.get("account_type", "chatgpt"),
            }
        return {
            "alias": f"Detached:{email.split('@')[0]}",
            "email": email,
            "plan": plan or "Unknown",
            "account_id": account_id or "",
            "account_type": account_type or "unknown",
        }

    @staticmethod
    def _remove_readonly(func, path, _excinfo) -> None:
        os.chmod(path, stat.S_IWRITE)
        func(path)

    def add_account(self, alias: str) -> bool:
        with self._state_lock:
            # Check for active Antigravity session first
            anti_session = self.get_current_antigravity_session()
            if anti_session and anti_session.get("source") == "app_state":
                email = anti_session.get("email")
                refresh_token = anti_session.get("refreshToken")
                oauth_val = anti_session.get("oauthStateValue")
                status_val = anti_session.get("userStatusValue")
                if email and refresh_token:
                    self.add_antigravity_account(
                        alias, email, refresh_token,
                        oauth_state_value=oauth_val,
                        user_status_value=status_val
                    )
                    print(f"Saved Antigravity account {alias} ({email}).")
                    return True

            if not self.auth_file.exists():
                print("No auth.json found (Codex) and no Antigravity session found. Please sign in first.")
                return False
            accounts = self._load_accounts_locked()
            auth_payload = json.loads(self.auth_file.read_text(encoding="utf-8"))
            id_token = auth_payload.get("tokens", {}).get("id_token", "")
            email = self.parse_jwt_email(id_token)
            plan = self.parse_jwt_plan(id_token)
            subscription_until = self.parse_jwt_subscription_until(id_token)
            account_id = auth_payload.get("tokens", {}).get("account_id") or self.extract_chatgpt_account_id(
                auth_payload.get("tokens", {}).get("access_token", "")
            )
            if not email:
                print("Unable to read email from auth.json.")
                return False

            target_dir = self.archive_dir / alias
            if target_dir.exists():
                shutil.rmtree(target_dir, onerror=self._remove_readonly)
            target_dir.mkdir(parents=True)
            shutil.copy2(self.auth_file, target_dir / "auth.json")

            accounts[alias] = {
                "alias": alias,
                "email": email,
                "plan": plan,
                "subscription_until": subscription_until,
                "account_id": str(account_id) if account_id else None,
            }
            snapshot = self.get_usage_snapshot()
            if snapshot:
                accounts[alias].update(self._snapshot_for_storage(snapshot) or {})
            self.save_accounts(accounts)
            print(f"Saved {alias} ({email}).")
            return True

    def remove_account(self, alias: str) -> bool:
        with self._state_lock:
            accounts = self._load_accounts_locked()
            if alias not in accounts:
                print(f"Account '{alias}' not found.")
                return False
            target_dir = self.archive_dir / alias
            if target_dir.exists():
                shutil.rmtree(target_dir, onerror=self._remove_readonly)
            del accounts[alias]
            self.save_accounts(accounts)
            settings = self.get_settings()
            if settings.get("default_account_alias") == alias:
                settings["default_account_alias"] = None
                self.save_settings(settings)
            print(f"Removed {alias}.")
            return True

    def get_usage_stats(self) -> str:
        snapshot = self.get_usage_snapshot()
        if not snapshot:
            return "N/A"
        _, plan = self.get_current_email_and_plan()
        target_label = "5h" if self.plan_supports_five_hour(plan) else "Weekly"
        selected = next((item for item in snapshot.get("limits", []) if item.get("label") == target_label), None)
        if selected is None and snapshot.get("limits"):
            selected = snapshot["limits"][0]
        if not selected:
            return "N/A"
        return f"{selected['label']}: {selected['left_percent']}% left (reset {selected['reset_at']})"

    def get_usage_snapshot(self) -> dict[str, Any] | None:
        session_dir = self.codex_dir / "sessions"
        log_files: list[str] = []
        for root, _dirs, files in os.walk(session_dir):
            for file_name in files:
                if file_name.startswith("rollout-") and file_name.endswith(".jsonl"):
                    log_files.append(os.path.join(root, file_name))
        if not log_files:
            return None

        log_files.sort(key=os.path.getmtime, reverse=True)
        latest_log = log_files[0]
        try:
            lines = Path(latest_log).read_text(encoding="utf-8").splitlines()
        except Exception:
            return None

        for line in reversed(lines):
            try:
                payload = json.loads(line)
            except Exception:
                continue
            if payload.get("type") != "event_msg":
                continue
            token_payload = payload.get("payload", {})
            if token_payload.get("type") != "token_count":
                continue
            rate_limits = token_payload.get("rate_limits", {})
            limits = []
            for raw in (rate_limits.get("primary"), rate_limits.get("secondary")):
                if not raw:
                    continue
                try:
                    used = float(raw.get("used_percent") or 0)
                except Exception:
                    used = 0.0
                left_percent = round(max(0.0, 100.0 - used), 1)
                label = self._label_for_window(raw.get("window_minutes"))
                limits.append(
                    {
                        "label": label,
                        "left_percent": left_percent,
                        "left_text": f"{label}: {left_percent}%",
                        "reset_at": self._format_reset_time(raw.get("resets_at")),
                    }
                )
            if not limits:
                return None
            return {
                "limits": limits,
                "summary_left": " / ".join(limit["left_text"] for limit in limits),
                "summary_reset": " / ".join(f"{limit['label']}: {limit['reset_at']}" for limit in limits),
                "log_mtime": os.path.getmtime(latest_log),
            }
        return None

    def _save_usage_snapshot_for_email(self, email: str, snapshot: dict[str, Any]) -> bool:
        return self._save_usage_snapshot_for_identity(snapshot, email=email)

    def _save_usage_snapshot_for_alias(self, alias: str, snapshot: dict[str, Any]) -> bool:
        return self._save_usage_snapshot_for_identity(snapshot, alias=alias)

    def refresh_account_usage_for_alias(self, alias: str) -> dict[str, Any]:
        return (
            self.refresh_antigravity_account_usage(alias)
            if self.get_account_type(alias) == "antigravity"
            else self.refresh_precise_usage_for_alias(alias)
        )

    def sync_current_account_usage_snapshot(self) -> dict[str, Any] | None:
        email, _plan, account_id = self._current_auth_identity()
        if not email and not account_id:
            return None
        snapshot = self.get_usage_snapshot()
        if not snapshot:
            return None
        try:
            auth_mtime = self.auth_file.stat().st_mtime
        except Exception:
            auth_mtime = None
        if auth_mtime is not None and snapshot.get("log_mtime", 0) + 1 < auth_mtime:
            return None
        if account_id:
            saved = self._save_usage_snapshot_for_identity(snapshot, account_id=account_id, email=email)
            if not saved and email:
                self._save_usage_snapshot_for_identity(snapshot, email=email)
        else:
            self._save_usage_snapshot_for_identity(snapshot, email=email)
        return snapshot

    def refresh_current_account_usage_snapshot(self, wait_seconds: float = 3.0, retries: int = 3) -> dict[str, Any] | None:
        for _ in range(max(1, retries)):
            with self._state_lock:
                snapshot = self.sync_current_account_usage_snapshot()
            if snapshot:
                return snapshot
            time.sleep(wait_seconds)
        return None

    def refresh_all_accounts_usage_snapshot(self, wait_seconds: float = 1.0, retries: int = 1) -> dict[str, Any]:
        dashboard = self.build_dashboard_snapshot(include_live_current_snapshot=False)
        targets = dashboard["accounts"]
        current_alias = next((item.get("alias") for item in targets if item.get("is_current")), None)
        results: list[dict[str, Any]] = []
        with self._bulk_refresh_lock:
            current_snapshot = self.refresh_current_account_usage_snapshot(wait_seconds=wait_seconds, retries=retries)
            for target in targets:
                alias = str(target.get("alias") or "")
                if current_alias and alias == current_alias and current_snapshot:
                    results.append(
                        {
                            "alias": alias,
                            "account_id": target.get("account_id"),
                            "email": target.get("email"),
                            "plan": target.get("plan"),
                            "ok": True,
                            "mode": "local_current",
                            "snapshot": current_snapshot,
                        }
                    )
                    continue
                try:
                    snapshot = self.refresh_account_usage_for_alias(alias)
                    results.append(
                        {
                            "alias": alias,
                            "account_id": target.get("account_id"),
                            "email": target.get("email"),
                            "plan": target.get("plan"),
                            "ok": True,
                            "mode": "remote",
                            "snapshot": snapshot,
                        }
                    )
                except Exception as exc:
                    results.append(
                        {
                            "alias": alias,
                            "account_id": target.get("account_id"),
                            "email": target.get("email"),
                            "plan": target.get("plan"),
                            "ok": False,
                            "mode": "remote",
                            "error": str(exc),
                        }
                    )
        return {
            "ok": True,
            "mode": "local",
            "total": len(targets),
            "refreshed": sum(1 for item in results if item.get("ok")),
            "failed": sum(1 for item in results if not item.get("ok")),
            "accounts": results,
            "snapshot": self.build_dashboard_snapshot(include_live_current_snapshot=False),
            "warning": "刷新额度会覆盖全部账户，当前账户优先走本地会话，其余账户逐个补齐。请勿频繁操作，以免触发官网限制。",
        }

    def refresh_all_accounts_local_snapshot(self, wait_seconds: float = 1.0, retries: int = 1) -> dict[str, Any]:
        return self.refresh_all_accounts_usage_snapshot(wait_seconds=wait_seconds, retries=retries)

    def _snapshot_has_quota(self, snapshot: dict[str, Any] | None, plan: str | None = None) -> bool:
        if not snapshot:
            return False
        limits = snapshot.get("limits") or snapshot.get("usage_limits") or []
        if not limits:
            return False
        preferred_label = "5h" if self._is_member_plan(plan) or self._has_five_hour_limit(limits) else "Weekly"
        preferred = next(
            (limit for limit in limits if str(limit.get("label") or "").strip().lower() == preferred_label.lower()),
            None,
        )
        candidates = [preferred] if preferred else limits
        return any(self._coerce_float(limit.get("left_percent"), 0.0) > 0 for limit in candidates if limit)

    def _refresh_precise_with_startup_retries(
        self,
        alias: str,
        target: dict[str, Any],
        retry_seconds: tuple[float, ...] | None = None,
    ) -> dict[str, Any]:
        retry_seconds = self.STARTUP_REFRESH_RETRY_SECONDS if retry_seconds is None else retry_seconds
        attempts = 0
        last_error: str | None = None
        snapshot: dict[str, Any] | None = None
        for delay_index, delay in enumerate((0.0, *retry_seconds)):
            if delay > 0:
                time.sleep(delay)
            attempts += 1
            try:
                snapshot = self.refresh_account_usage_for_alias(alias)
            except Exception as exc:
                last_error = str(exc)
                snapshot = None
            else:
                if self._snapshot_has_quota(snapshot, target.get("plan")):
                    return {
                        "alias": alias,
                        "account_id": target.get("account_id"),
                        "email": target.get("email"),
                        "plan": target.get("plan"),
                        "ok": True,
                        "attempts": attempts,
                        "snapshot": snapshot,
                    }
                last_error = "刷新成功但仍未恢复额度"

            if delay_index >= len(retry_seconds):
                break

        return {
            "alias": alias,
            "account_id": target.get("account_id"),
            "email": target.get("email"),
            "plan": target.get("plan"),
            "ok": False,
            "attempts": attempts,
            "snapshot": snapshot,
            "error": last_error or "自动刷新未恢复额度",
        }

    def _accounts_due_for_refresh(
        self,
        threshold_minutes: int | None = None,
        now: datetime | None = None,
    ) -> list[str]:
        threshold_minutes = self.STARTUP_REFRESH_WINDOW_MINUTES if threshold_minutes is None else threshold_minutes
        now = now or datetime.now()
        accounts = self.get_accounts()
        candidates: list[tuple[float, str]] = []
        for alias, payload in accounts.items():
            profile = self._account_refresh_profile(alias, payload, now=now, refresh_window_minutes=threshold_minutes)
            if not profile["refresh_due"]:
                continue
            sort_value = profile["sort_reset_rank"]
            candidates.append((sort_value if isinstance(sort_value, (int, float)) else float("inf"), alias))
        candidates.sort(key=lambda item: (item[0], item[1].lower()))
        return [alias for _sort_value, alias in candidates]

    def refresh_due_accounts_precise(
        self,
        threshold_minutes: int | None = None,
        throttle_seconds: float | None = None,
        background: bool = False,
    ) -> dict[str, Any]:
        threshold_minutes = self.STARTUP_REFRESH_WINDOW_MINUTES if threshold_minutes is None else threshold_minutes
        if throttle_seconds is None:
            throttle_seconds = self.STARTUP_REFRESH_THROTTLE_SECONDS if background else self.BULK_REFRESH_THROTTLE_SECONDS
        dashboard = self.build_dashboard_snapshot(
            include_live_current_snapshot=False,
            refresh_window_minutes=threshold_minutes,
        )
        targets = [item for item in dashboard["accounts"] if item.get("refresh_due")]
        results: list[dict[str, Any]] = []
        if not targets:
            return {
                "ok": True,
                "mode": "due",
                "background": background,
                "threshold_minutes": threshold_minutes,
                "total": 0,
                "refreshed": 0,
                "failed": 0,
                "accounts": [],
                "snapshot": self.build_dashboard_snapshot(
                    include_live_current_snapshot=False,
                    refresh_window_minutes=threshold_minutes,
                ),
            }

        for index, target in enumerate(targets):
            alias = str(target.get("alias") or "")
            if background:
                results.append(self._refresh_precise_with_startup_retries(alias, target))
            else:
                try:
                    snapshot = self.refresh_account_usage_for_alias(alias)
                    results.append(
                        {
                            "alias": alias,
                            "account_id": target.get("account_id"),
                            "email": target.get("email"),
                            "plan": target.get("plan"),
                            "ok": True,
                            "attempts": 1,
                            "snapshot": snapshot,
                        }
                    )
                except Exception as exc:
                    results.append(
                        {
                            "alias": alias,
                            "account_id": target.get("account_id"),
                            "email": target.get("email"),
                            "plan": target.get("plan"),
                            "ok": False,
                            "attempts": 1,
                            "error": str(exc),
                        }
                    )
            if throttle_seconds > 0 and index < len(targets) - 1:
                time.sleep(throttle_seconds)

        return {
            "ok": True,
            "mode": "due",
            "background": background,
            "threshold_minutes": threshold_minutes,
            "total": len(targets),
            "refreshed": sum(1 for item in results if item.get("ok")),
            "failed": sum(1 for item in results if not item.get("ok")),
            "accounts": results,
            "snapshot": self.build_dashboard_snapshot(
                include_live_current_snapshot=False,
                refresh_window_minutes=threshold_minutes,
            ),
            "warning": "精准刷新会逐个请求官网接口，请避免高频触发。",
        }

    def refresh_all_accounts_precise_usage(
        self,
        throttle_seconds: float | None = None,
        include_due_only: bool = False,
        threshold_minutes: int | None = None,
    ) -> dict[str, Any]:
        throttle_seconds = self.BULK_REFRESH_THROTTLE_SECONDS if throttle_seconds is None else throttle_seconds
        if include_due_only:
            return self.refresh_due_accounts_precise(
                threshold_minutes=threshold_minutes,
                throttle_seconds=throttle_seconds,
                background=False,
            )

        dashboard = self.build_dashboard_snapshot(include_live_current_snapshot=False)
        targets = dashboard["accounts"]
        results: list[dict[str, Any]] = []
        with self._bulk_refresh_lock:
            for index, target in enumerate(targets):
                alias = str(target.get("alias") or "")
                try:
                    snapshot = self.refresh_account_usage_for_alias(alias)
                    results.append(
                        {
                            "alias": alias,
                            "account_id": target.get("account_id"),
                            "email": target.get("email"),
                            "plan": target.get("plan"),
                            "ok": True,
                            "snapshot": snapshot,
                        }
                    )
                except Exception as exc:
                    results.append(
                        {
                            "alias": alias,
                            "account_id": target.get("account_id"),
                            "email": target.get("email"),
                            "plan": target.get("plan"),
                            "ok": False,
                            "error": str(exc),
                        }
                    )
                if throttle_seconds > 0 and index < len(targets) - 1:
                    time.sleep(throttle_seconds)

        return {
            "ok": True,
            "mode": "all",
            "total": len(targets),
            "refreshed": sum(1 for item in results if item.get("ok")),
            "failed": sum(1 for item in results if not item.get("ok")),
            "accounts": results,
            "snapshot": self.build_dashboard_snapshot(include_live_current_snapshot=False),
            "warning": "本次为逐账号精准刷新，已按当前使用、会员、额度、到期时间顺序执行。",
        }

    def refresh_all_accounts_precise(
        self,
        throttle_seconds: float | None = None,
        include_due_only: bool = False,
        threshold_minutes: int | None = None,
    ) -> dict[str, Any]:
        return self.refresh_all_accounts_precise_usage(
            throttle_seconds=throttle_seconds,
            include_due_only=include_due_only,
            threshold_minutes=threshold_minutes,
        )

    def switch_saved_account(self, alias: str) -> bool:
        account_type = self.get_account_type(alias)
        if account_type == "antigravity":
            return self.switch_antigravity_account(alias)
        if account_type == "claude":
            return self.switch_claude_account(alias)
        return self.switch_account(alias)

    def switch_to_default_account(self) -> bool:
        alias = self.get_default_account_alias()
        if not alias:
            raise ValueError("未设置默认账号")
        return self.switch_saved_account(alias)

    def switch_account(self, alias_or_fragment: str) -> bool:
        self.sync_current_account_usage_snapshot()
        accounts = self.get_accounts()
        needle = alias_or_fragment.lower()
        matched_alias = next((alias for alias in accounts if alias.lower() == needle), None)
        if not matched_alias:
            matched_alias = next((alias for alias in accounts if needle in alias.lower()), None)
        if not matched_alias:
            print(f"No account matched '{alias_or_fragment}'.")
            return False

        source = self._account_auth_path(matched_alias)
        if not source.exists():
            print(f"Archive missing for '{matched_alias}'.")
            return False

        self.auth_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, self.auth_file)
        try:
            os.utime(self.auth_file, None)
        except Exception:
            pass

        target_email = accounts[matched_alias].get("email", "")
        print(f"Activated {matched_alias}.")
        self._refresh_with_auth_lock(self.auth_file)
        self._verify_auth_persisted(target_email)
        self.refresh_current_account_usage_snapshot(wait_seconds=1.0, retries=1)
        return True

    def switch_to_default_codex(self) -> bool:
        self.sync_current_account_usage_snapshot()
        codex_restarted = False
        if self.auth_file.exists():
            self.auth_file.unlink()
            codex_restarted = self.refresh_codex_app()
        return codex_restarted

    def switch_to_default_antigravity(self) -> bool:
        self.sync_current_account_usage_snapshot()
        antigravity_restarted = False
        if self.antigravity_state_db.exists():
            self._write_antigravity_state_value("antigravityUnifiedStateSync.oauthToken", "")
            self._write_antigravity_state_value("antigravityUnifiedStateSync.userStatus", "")
            antigravity_restarted = self.refresh_antigravity_app()
        return antigravity_restarted

    def switch_to_default_claude(self) -> bool:
        self.sync_current_account_usage_snapshot()
        claude_cleared = False
        claude_auth_file = Path.home() / ".claude" / "auth.json"
        if claude_auth_file.exists():
            try:
                claude_auth_file.unlink()
                claude_cleared = True
            except Exception:
                pass
        return claude_cleared

    def _proxy_script(self) -> Path:
        return self.root / "scripts" / "mcp_stdio_proxy.py"

    def _ensure_pencil_mcp_proxy(self) -> bool:
        if os.name != "nt" or not self.config_file.exists():
            return False
        try:
            text = self.config_file.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return False
        if "[mcp_servers.pencil]" not in text:
            return False

        lines = text.splitlines(keepends=True)
        section_re = re.compile(r"^\s*\[([^\]]+)\]\s*$")
        cmd_re = re.compile(r'^\s*command\s*=\s*"(.*)"\s*$')
        args_re = re.compile(r'^\s*args\s*=\s*\[(.*)\]\s*$')

        start = None
        end = None
        for index, line in enumerate(lines):
            section = section_re.match(line)
            if section and section.group(1).strip() == "mcp_servers.pencil":
                start = index
                continue
            if start is not None and section:
                end = index
                break
        if start is None:
            return False
        if end is None:
            end = len(lines)

        cmd_idx = None
        args_idx = None
        cmd_value = None
        args_value: list[str] = []
        for index in range(start + 1, end):
            line = lines[index]
            cmd_match = cmd_re.match(line)
            if cmd_match:
                cmd_idx = index
                cmd_value = cmd_match.group(1)
                continue
            args_match = args_re.match(line)
            if args_match:
                args_idx = index
                args_value = re.findall(r'"([^"]*)"', args_match.group(1))

        if not cmd_value or cmd_idx is None or args_idx is None:
            return False
        if cmd_value.endswith("mcp_stdio_proxy.py") or any("mcp_stdio_proxy.py" in item for item in args_value):
            return True

        new_args = ["-3", str(self._proxy_script()), "--", cmd_value, *args_value]
        lines[cmd_idx] = 'command = "py"\n'
        escaped = ", ".join(json.dumps(item) for item in new_args)
        lines[args_idx] = f"args = [ {escaped} ]\n"
        try:
            self.config_file.write_text("".join(lines), encoding="utf-8")
            return True
        except Exception:
            return False

    def refresh_codex_app(self) -> bool:
        try:
            if os.name == "nt":
                self._ensure_shell_snapshot_disabled()
                self._ensure_pencil_mcp_proxy()
                if self._restart_windows_desktop():
                    print("Requested Codex desktop refresh.")
                    return True
                return self._stop_windows_backends()

            if platform.system() == "Darwin" and self._restart_macos_desktop():
                print("Requested Codex desktop refresh.")
                return True

            return self._stop_unix_backends()
        except Exception:
            print("Auto refresh failed. Please restart Codex manually.")
            return False

    def refresh_antigravity_app(self) -> bool:
        """关闭 Antigravity 应用，等待完全退出后重新启动"""
        try:
            if platform.system() == "Darwin":
                # 先 quit，再 kill，确保完全退出
                subprocess.run(
                    ["osascript", "-e", 'quit app "Antigravity"'],
                    check=False, capture_output=True, text=True,
                )
                time.sleep(1.0)
                # 检查进程是否还在，如果还在则强制杀掉
                for _ in range(10):
                    result = subprocess.run(
                        ["pgrep", "-f", "Antigravity"],
                        capture_output=True, text=True,
                    )
                    if result.returncode != 0:
                        break
                    time.sleep(0.5)
                else:
                    # 10 次仍未退出，强制 kill
                    subprocess.run(
                        ["pkill", "-f", "Antigravity"],
                        check=False, capture_output=True, text=True,
                    )
                    time.sleep(1.0)
                # 启动
                subprocess.run(
                    ["open", "-a", "Antigravity"],
                    check=False, capture_output=True, text=True,
                )
                time.sleep(1.0)
                return True
        except Exception:
            pass
        return False

    def _close_antigravity_app(self) -> None:
        """关闭 Antigravity 应用并等待进程完全退出（不重启）"""
        try:
            if platform.system() == "Darwin":
                subprocess.run(
                    ["osascript", "-e", 'quit app "Antigravity"'],
                    check=False, capture_output=True, text=True,
                )
                time.sleep(1.0)
                for _ in range(20):
                    result = subprocess.run(
                        ["pgrep", "-f", "Antigravity"],
                        capture_output=True, text=True,
                    )
                    if result.returncode != 0:
                        return
                    time.sleep(0.5)
                subprocess.run(
                    ["pkill", "-f", "Antigravity"],
                    check=False, capture_output=True, text=True,
                )
                time.sleep(1.0)
        except Exception:
            pass

    def _stop_windows_backends(self) -> bool:
        pids = self._find_windows_codex_backend_pids()
        if not pids:
            print("No Codex backend process detected.")
            return False
        for pid in pids:
            for command in (
                f"Stop-Process -Id {pid}",
                f"Stop-Process -Id {pid} -Force",
            ):
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", command],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                time.sleep(0.6)
        print("Requested backend restart.")
        return True

    def _stop_unix_backends(self) -> bool:
        pids = self._find_unix_codex_backend_pids()
        if not pids:
            print("No Codex backend process detected.")
            return False
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                continue
        print("Requested backend restart.")
        return True

    @staticmethod
    def _restart_windows_desktop() -> bool:
        cmd = (
            "$pkg = Get-AppxPackage -Name OpenAI.Codex -ErrorAction SilentlyContinue;"
            "Get-Process -Name Codex,codex -ErrorAction SilentlyContinue | Stop-Process;"
            "Start-Sleep -Milliseconds 400;"
            "Get-Process -Name Codex,codex -ErrorAction SilentlyContinue | Stop-Process -Force;"
            "if ($pkg) { Start-Process \"shell:AppsFolder\\$($pkg.PackageFamilyName)!App\"; };"
            "Start-Sleep -Milliseconds 700;"
            "if (Get-Process -Name Codex -ErrorAction SilentlyContinue) { Write-Output 'OK' }"
        )
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                check=False,
                capture_output=True,
                text=True,
            )
            return "OK" in (result.stdout or "")
        except Exception:
            return False

    @staticmethod
    def _restart_macos_desktop() -> bool:
        try:
            subprocess.run(["osascript", "-e", 'quit app "Codex"'], check=False, capture_output=True, text=True)
            time.sleep(0.6)
            subprocess.run(["open", "-a", "Codex"], check=False, capture_output=True, text=True)
            time.sleep(0.6)
            return True
        except Exception:
            return False

    def _ensure_shell_snapshot_disabled(self) -> bool:
        if not self.config_file.exists():
            return False
        try:
            text = self.config_file.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return False
        pattern = re.compile(r"^\s*shell_snapshot\s*=\s*(true|false)\s*$", re.IGNORECASE | re.MULTILINE)
        if pattern.search(text):
            updated = pattern.sub("shell_snapshot = false", text)
        else:
            suffix = "\n" if text.endswith("\n") else "\n\n"
            updated = text + f"{suffix}shell_snapshot = false\n"
        if updated == text:
            return True
        try:
            self.config_file.write_text(updated, encoding="utf-8")
            return True
        except Exception:
            return False

    def _verify_auth_persisted(self, expected_email: str, wait_seconds: float = 1.5) -> None:
        if not expected_email:
            return
        time.sleep(wait_seconds)
        current_email, _plan = self.get_current_email_and_plan()
        if current_email and current_email.lower() != expected_email.lower():
            print("auth.json was replaced by the desktop cache. Reopen Codex and retry.")

    def _refresh_with_auth_lock(self, auth_path: Path, hold_seconds: float = 2.5) -> None:
        if os.name != "nt":
            self.refresh_codex_app()
            return
        self._set_readonly(auth_path, True)
        self.refresh_codex_app()
        time.sleep(hold_seconds)
        self._set_readonly(auth_path, False)

    @staticmethod
    def _set_readonly(path: Path, readonly: bool) -> None:
        try:
            os.chmod(path, stat.S_IREAD if readonly else stat.S_IWRITE | stat.S_IREAD)
        except Exception:
            pass

    @staticmethod
    def _find_windows_codex_backend_pids() -> list[int]:
        cmd = (
            "$ids = @();"
            "$procs = Get-Process -Name codex -ErrorAction SilentlyContinue | Where-Object {"
            "  $p = $_.Path; if (-not $p) { $p = '' };"
            "  $p -match 'resources\\\\\\\\codex\\.exe' -or $p -match 'app\\\\\\\\asar\\\\\\\\unpacked\\\\\\\\codex'"
            "};"
            "if ($procs) { $ids += $procs | Select-Object -ExpandProperty Id };"
            "if (-not $ids) {"
            "  try {"
            "    $cim = Get-CimInstance Win32_Process -Filter \"Name='codex.exe'\" | Select-Object ProcessId,ExecutablePath,CommandLine;"
            "    foreach ($p in $cim) {"
            "      $exe = $p.ExecutablePath; if (-not $exe) { $exe = '' };"
            "      $cmd = $p.CommandLine; if (-not $cmd) { $cmd = '' };"
            "      $path = $exe + ' ' + $cmd;"
            "      if ($path -match 'resources\\\\\\\\codex\\.exe' -or $path -match 'app\\.asar\\.unpacked\\\\\\\\codex' -or $cmd -match 'app-server') { $ids += $p.ProcessId }"
            "    }"
            "  } catch { }"
            "};"
            "if (-not $ids) { try { $ids += Get-Process -Name codex -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id } catch { } };"
            "$ids | Sort-Object -Unique"
        )
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                check=False,
                capture_output=True,
                text=True,
            )
        except Exception:
            return []
        pids: list[int] = []
        for line in (result.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                pids.append(int(line))
            except ValueError:
                continue
        return pids

    @staticmethod
    def _find_unix_codex_backend_pids() -> list[int]:
        try:
            result = subprocess.run(
                ["ps", "-ax", "-o", "pid=", "-o", "command="],
                check=False,
                capture_output=True,
                text=True,
            )
        except Exception:
            return []
        pids: list[int] = []
        for line in (result.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            pid_str, command = parts
            if "/resources/codex" not in command and "/resources/app.asar.unpacked/codex" not in command:
                continue
            if "Codex.app/Contents/MacOS/Codex" in command:
                continue
            try:
                pids.append(int(pid_str))
            except ValueError:
                continue
        return pids

    # ==================== Antigravity (Google) 账号管理 ====================
    
    def get_antigravity_accounts_from_config(self) -> list[dict[str, Any]]:
        """从 Antigravity 配置文件读取账号列表"""
        if not self.antigravity_accounts_file.exists():
            return []
        
        try:
            data = json.loads(self.antigravity_accounts_file.read_text(encoding="utf-8"))
            accounts = data.get("accounts", [])
            return accounts if isinstance(accounts, list) else []
        except Exception:
            return []

    def _read_antigravity_state_value(self, key: str) -> str | None:
        if not self.antigravity_state_db.exists():
            return None
        try:
            with sqlite3.connect(self.antigravity_state_db) as conn:
                row = conn.execute("select value from ItemTable where key = ?", (key,)).fetchone()
        except Exception:
            return None
        if not row or not row[0]:
            return None
        return str(row[0])

    def _write_antigravity_state_value(self, key: str, value: str) -> bool:
        """写入 Antigravity state.vscdb — 使用 INSERT OR REPLACE 确保原子覆盖"""
        if not self.antigravity_state_db.exists():
            return False
        try:
            with sqlite3.connect(self.antigravity_state_db) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO ItemTable(key, value) VALUES(?, ?)",
                    (key, value),
                )
                conn.commit()
            return True
        except Exception:
            return False

    def _encode_varint(self, value: int) -> bytes:
        buf = bytearray()
        while value >= 0x80:
            buf.append((value & 0x7F) | 0x80)
            value >>= 7
        buf.append(value)
        return bytes(buf)

    def _encode_len_delim_field(self, field_num: int, data: bytes) -> bytes:
        tag = (field_num << 3) | 2
        f = bytearray(self._encode_varint(tag))
        f.extend(self._encode_varint(len(data)))
        f.extend(data)
        return bytes(f)

    def _encode_string_field(self, field_num: int, value: str) -> bytes:
        return self._encode_len_delim_field(field_num, value.encode("utf-8"))

    def _create_oauth_info(self, access_token: str, refresh_token: str, expiry: int) -> bytes:
        field1 = self._encode_string_field(1, access_token)
        field2 = self._encode_string_field(2, "Bearer")
        field3 = self._encode_string_field(3, refresh_token)
        
        timestamp_tag = (1 << 3) | 0
        timestamp_msg = bytearray(self._encode_varint(timestamp_tag))
        timestamp_msg.extend(self._encode_varint(expiry))
        field4 = self._encode_len_delim_field(4, bytes(timestamp_msg))
        
        return field1 + field2 + field3 + field4

    def _inject_antigravity_token(self, access_token: str, refresh_token: str, expiry: int) -> bool:
        if not self.antigravity_state_db.exists():
            return False
            
        oauth_info = self._create_oauth_info(access_token, refresh_token, expiry)
        oauth_info_b64 = base64.b64encode(oauth_info).decode("utf-8")
        
        inner2 = self._encode_string_field(1, oauth_info_b64)
        inner1 = self._encode_string_field(1, "oauthTokenInfoSentinelKey")
        
        inner = inner1 + self._encode_len_delim_field(2, inner2)
        outer = self._encode_len_delim_field(1, inner)
        
        outer_b64 = base64.b64encode(outer).decode("utf-8")
        
        return self._write_antigravity_state_value(
            "antigravityUnifiedStateSync.oauthToken",
            outer_b64
        )

    def _create_user_status_info(self, email: str, name: str | None = None) -> bytes:
        """构建最小的 userStatus protobuf 数据（field 3 = name, field 7 = email）"""
        data = b""
        if name:
            data += self._encode_string_field(3, name)
        data += self._encode_string_field(7, email)
        return data

    def _inject_antigravity_user_status(self, email: str, name: str | None = None) -> bool:
        """向 Antigravity 状态库写入 userStatus，使应用显示正确的用户"""
        if not self.antigravity_state_db.exists():
            return False
        status_data = self._create_user_status_info(email, name)
        status_b64 = base64.b64encode(status_data).decode("utf-8")
        inner2 = self._encode_string_field(1, status_b64)
        inner1 = self._encode_string_field(1, "userStatusSentinelKey")
        inner = inner1 + self._encode_len_delim_field(2, inner2)
        outer = self._encode_len_delim_field(1, inner)
        outer_b64 = base64.b64encode(outer).decode("utf-8")
        return self._write_antigravity_state_value(
            "antigravityUnifiedStateSync.userStatus",
            outer_b64,
        )

    def _snapshot_current_antigravity_state(self) -> None:
        """在切换账号之前，保存当前活跃账号的 oauthToken 和 userStatus 到 auth.json"""
        try:
            session = self.get_current_antigravity_session()
            if not session or session.get("source") != "app_state":
                return
            email = str(session.get("email") or "").strip()
            if not email:
                return
            accounts = self._load_accounts_locked()
            current_alias = self._resolve_account_alias(accounts, email=email, account_id=email)
            if not current_alias:
                return
            auth_payload, auth_path = self._load_account_auth(current_alias)
            if auth_payload.get("account_type") != "antigravity":
                return
            oauth_raw = session.get("oauthStateValue")
            user_status_raw = session.get("userStatusValue")
            if not oauth_raw and not user_status_raw:
                return
            state = auth_payload.get("antigravity_state", {}) if isinstance(auth_payload.get("antigravity_state"), dict) else {}
            changed = False
            if oauth_raw and state.get("oauth_token_value") != oauth_raw:
                state["oauth_token_value"] = oauth_raw
                state["source"] = "app_state"
                changed = True
            if user_status_raw and state.get("user_status_value") != user_status_raw:
                state["user_status_value"] = user_status_raw
                changed = True
            if changed:
                auth_payload["antigravity_state"] = state
                self._save_auth_payload(auth_path, auth_payload)
        except Exception:
            pass

    @staticmethod
    def _iter_antigravity_decoded_strings(raw_value: str) -> list[str]:
        texts: list[str] = []
        queue = [str(raw_value or "").strip()]
        seen: set[str] = set()
        base64_re = re.compile(r"[A-Za-z0-9+/=_-]{16,}")
        email_re = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
        while queue:
            current = queue.pop(0)
            if not current or current in seen:
                continue
            seen.add(current)
            texts.append(current)
            for candidate in base64_re.findall(current):
                normalized = candidate.replace("-", "+").replace("_", "/")
                normalized += "=" * ((4 - len(normalized) % 4) % 4)
                try:
                    decoded = base64.b64decode(normalized)
                except Exception:
                    continue
                text = decoded.decode("utf-8", errors="ignore").strip()
                if text and text not in seen:
                    queue.append(text)
                if email_re.search(text) and text not in texts:
                    texts.append(text)
        return texts

    def _decode_antigravity_oauth_state(self, raw_value: str) -> dict[str, Any] | None:
        texts = self._iter_antigravity_decoded_strings(raw_value)
        access_token = ""
        refresh_token = ""
        for text in texts:
            if not access_token:
                match = re.search(r"(ya29\.[A-Za-z0-9._-]+)", text)
                if match:
                    access_token = match.group(1)
            if not refresh_token:
                match = re.search(r"(1//[A-Za-z0-9._-]+)", text)
                if match:
                    refresh_token = match.group(1)
            if access_token and refresh_token:
                break
        if not access_token and not refresh_token:
            return None
        return {
            "access_token": access_token or None,
            "refresh_token": refresh_token or None,
            "raw": raw_value,
        }

    def _decode_antigravity_user_status(self, raw_value: str) -> dict[str, Any]:
        texts = self._iter_antigravity_decoded_strings(raw_value)
        email_re = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
        for text in texts:
            email_match = email_re.search(text)
            if not email_match:
                continue
            email = email_match.group(0)
            name = ""
            prefix = text[: email_match.start()].strip(" :\"'\n\r\t")
            if prefix:
                name = prefix.split(":")[-1].strip()
            return {
                "email": email,
                "name": name or None,
                "raw": raw_value,
            }
        return {"email": None, "name": None, "raw": raw_value}

    def get_current_antigravity_session(self) -> dict[str, Any] | None:
        oauth_raw = self._read_antigravity_state_value("antigravityUnifiedStateSync.oauthToken")
        if oauth_raw:
            token_info = self._decode_antigravity_oauth_state(oauth_raw) or {}
            status_raw = self._read_antigravity_state_value("antigravityUnifiedStateSync.userStatus")
            status_info = self._decode_antigravity_user_status(status_raw or "") if status_raw else {}
            if token_info.get("refresh_token") or token_info.get("access_token"):
                return {
                    "email": status_info.get("email"),
                    "name": status_info.get("name"),
                    "refreshToken": token_info.get("refresh_token"),
                    "accessToken": token_info.get("access_token"),
                    "oauthStateValue": oauth_raw,
                    "userStatusValue": status_raw,
                    "source": "app_state",
                    "enabled": True,
                }

        current = self.get_current_antigravity_account()
        if current:
            current = dict(current)
            current["source"] = "config"
            return current
        return None

    def get_antigravity_status(self) -> dict[str, Any]:
        accounts = self.get_antigravity_accounts_from_config()
        current = self.get_current_antigravity_session()
        return {
            "config_exists": self.antigravity_accounts_file.exists(),
            "config_path": str(self.antigravity_accounts_file),
            "state_db_exists": self.antigravity_state_db.exists(),
            "state_db_path": str(self.antigravity_state_db),
            "accounts_count": len(accounts),
            "current_available": current is not None,
            "current_email": str(current.get("email") or "").strip() if current else "",
            "current_source": str(current.get("source") or "") if current else "",
        }
    
    def get_current_antigravity_account(self) -> dict[str, Any] | None:
        """获取当前激活的 Antigravity 账号"""
        accounts = self.get_antigravity_accounts_from_config()
        if not accounts:
            return None

        try:
            data = json.loads(self.antigravity_accounts_file.read_text(encoding="utf-8"))
        except Exception:
            data = {}

        active_index = data.get("activeIndex")
        if isinstance(active_index, int) and 0 <= active_index < len(accounts):
            return accounts[active_index]

        for account in accounts:
            if account.get("enabled", True):
                return account

        return accounts[0] if accounts else None
    
    def add_current_antigravity_account(self, alias: str | None = None) -> bool:
        """添加当前 Antigravity 账号

        核心修正：通过 Google userinfo API 验证 token 的真实拥有者，
        而不是信任 state.vscdb 中的 userStatus（两者可能不一致）。
        """
        current = self.get_current_antigravity_session()
        if not current:
            print("未找到当前 Antigravity 登录状态")
            return False
        
        refresh_token = current.get("refreshToken", "")
        if not refresh_token:
            print("Antigravity 账号信息不完整：缺少 refresh_token")
            return False
        
        # ★ 关键：通过 API 验证 token 的真实拥有者
        try:
            new_tokens = self.refresh_antigravity_token(refresh_token)
            access_token = new_tokens.get("access_token", "")
            if new_tokens.get("refresh_token"):
                refresh_token = new_tokens["refresh_token"]
        except Exception as exc:
            print(f"刷新 Antigravity token 失败: {exc}")
            return False
        
        if not access_token:
            print("刷新后未获取到 access_token")
            return False
        
        # 通过 userinfo API 获取 token 对应的真实邮箱和姓名
        verified_email = None
        verified_name = None
        try:
            req = request.Request("https://www.googleapis.com/oauth2/v2/userinfo")
            req.add_header("Authorization", f"Bearer {access_token}")
            with request.urlopen(req, timeout=15) as resp:
                userinfo = json.loads(resp.read().decode("utf-8"))
                verified_email = userinfo.get("email", "").strip()
                verified_name = userinfo.get("name", "").strip()
        except Exception as exc:
            print(f"获取 Google 用户信息失败: {exc}")
        
        # 优先使用 API 验证的邮箱，回退到 state.vscdb 中的邮箱
        email = verified_email or current.get("email", "")
        name = verified_name or current.get("name")
        
        if not email:
            print("无法确定 Antigravity 账号邮箱")
            return False
        
        # 检查 state.vscdb 中的邮箱和 token 实际拥有者是否一致
        status_email = (current.get("email") or "").strip()
        if status_email and verified_email and status_email.lower() != verified_email.lower():
            print(f"注意：state.vscdb 显示的用户 ({status_email}) 与 token 实际拥有者 ({verified_email}) 不一致")
            print(f"将使用 token 真实拥有者 ({verified_email}) 作为账号邮箱")
        
        # 获取 project_id
        project_id = current.get("managedProjectId") or current.get("projectId")
        if not project_id:
            try:
                project_id = self._load_antigravity_project_id(access_token)
            except Exception as exc:
                print(f"获取 Antigravity project ID 失败，使用默认值: {exc}")
        
        # 如果没有指定别名，使用邮箱前缀
        if not alias:
            alias = f"ag-{email.split('@')[0]}"

        return self.add_antigravity_account(
            alias,
            email,
            refresh_token,
            project_id,
            name=name,
            oauth_state_value=current.get("oauthStateValue"),
            user_status_value=current.get("userStatusValue"),
        )
    
    def switch_antigravity_account(self, alias: str) -> bool:
        """切换到指定的 Antigravity 账号（参考 cockpit-tools 流程）

        流程：① 快照当前状态 → ② 刷新 token → ③ 关闭 Antigravity
              → ④ 写入 state.vscdb → ⑤ 更新配置文件 → ⑥ 重启 Antigravity
        """
        with self._state_lock:
            # ① 切换前保存当前活跃账号的 app state 快照
            self._snapshot_current_antigravity_state()

            auth_payload, auth_path = self._load_account_auth(alias)
            
            if auth_payload.get("account_type") != "antigravity":
                print(f"账号 {alias} 不是 Antigravity 类型")
                return False
            
            # 读取账号信息
            email = auth_payload.get("email")
            name = auth_payload.get("name")
            tokens = auth_payload.get("tokens", {})
            refresh_token = tokens.get("refresh_token")
            project_id = tokens.get("project_id")
            managed_project_id = tokens.get("managed_project_id")
            saved_state = auth_payload.get("antigravity_state", {}) if isinstance(auth_payload.get("antigravity_state"), dict) else {}
            
            if not email or not refresh_token:
                print(f"账号 {alias} 信息不完整")
                return False

            # ② 先刷新 token（在关闭 app 之前完成网络操作）
            try:
                new_tokens = self.refresh_antigravity_token(refresh_token)
                access_token = new_tokens.get("access_token")
                updated_refresh_token = new_tokens.get("refresh_token", refresh_token)
                expires_in = new_tokens.get("expires_in", 3600)
                expiry = int((time.time() + expires_in) * 1000)
            except Exception as e:
                print(f"刷新 Antigravity token 失败: {e}")
                return False

            # ★ 验证 token 实际拥有者与目标邮箱是否一致
            if access_token:
                try:
                    req = request.Request("https://www.googleapis.com/oauth2/v2/userinfo")
                    req.add_header("Authorization", f"Bearer {access_token}")
                    with request.urlopen(req, timeout=15) as resp:
                        userinfo = json.loads(resp.read().decode("utf-8"))
                        actual_email = (userinfo.get("email") or "").strip().lower()
                        if actual_email and actual_email != email.strip().lower():
                            print(f"⚠ Token 不匹配！")
                            print(f"  账号 {alias} 声明的邮箱: {email}")
                            print(f"  Token 实际拥有者: {actual_email}")
                            print(f"  请重新导入此账号（先在 IDE 中登录 {email}，再点击导入）")
                            return False
                except Exception as exc:
                    print(f"验证 token 拥有者时出错（继续切换）: {exc}")

            if not self.antigravity_state_db.exists():
                print(f"无法写入 Antigravity 应用状态库：{self.antigravity_state_db}")
                return False

            # ③ 关闭 Antigravity 应用，等待完全退出（关键！否则 app 内存状态会覆盖 DB 写入）
            self._close_antigravity_app()

            # ④ 进程退出后，执行磁盘级注入
            switched_app_state = self._inject_antigravity_token(access_token, updated_refresh_token, expiry)
            
            if switched_app_state:
                # 写入 userStatus
                user_status_value = str(saved_state.get("user_status_value") or "").strip()
                if user_status_value:
                    self._write_antigravity_state_value(
                        "antigravityUnifiedStateSync.userStatus",
                        user_status_value,
                    )
                else:
                    self._inject_antigravity_user_status(email, name)
                
                # 写入 onboarding 标记（cockpit-tools 也会写入，确保 app 跳过引导流程）
                self._write_antigravity_state_value("antigravityOnboarding", "true")
            
            # ⑤ 更新 Antigravity 配置文件
            try:
                if self.antigravity_accounts_file.exists():
                    config_data = json.loads(self.antigravity_accounts_file.read_text(encoding="utf-8"))
                else:
                    config_data = {"accounts": []}
                
                accounts = config_data.get("accounts", [])
                
                found = False
                target_index = 0
                for acc in accounts:
                    if acc.get("email") == email:
                        acc["refreshToken"] = refresh_token
                        if managed_project_id:
                            acc["managedProjectId"] = managed_project_id
                        if project_id:
                            acc["projectId"] = project_id
                        acc["enabled"] = True
                        found = True
                        target_index = accounts.index(acc)
                    else:
                        acc["enabled"] = False
                
                if not found:
                    new_account = {
                        "email": email,
                        "refreshToken": refresh_token,
                        "enabled": True
                    }
                    if managed_project_id:
                        new_account["managedProjectId"] = managed_project_id
                    if project_id:
                        new_account["projectId"] = project_id
                    accounts.insert(0, new_account)
                    target_index = 0
                else:
                    accounts.sort(key=lambda x: 0 if x.get("email") == email else 1)
                    target_index = next((index for index, item in enumerate(accounts) if item.get("email") == email), 0)
                
                config_data["accounts"] = accounts
                config_data["activeIndex"] = target_index
                config_data["activeIndexByFamily"] = {
                    "claude": target_index,
                    "gemini": target_index,
                }
                
                self.antigravity_accounts_file.parent.mkdir(parents=True, exist_ok=True)
                self.antigravity_accounts_file.write_text(
                    json.dumps(config_data, ensure_ascii=False, indent=2),
                    encoding="utf-8"
                )
            except Exception as e:
                print(f"更新 Antigravity 配置文件失败: {e}")
            
            # ⑥ 重启 Antigravity（进程已在步骤 ③ 关闭，直接启动即可）
            if switched_app_state:
                try:
                    if platform.system() == "Darwin":
                        subprocess.run(
                            ["open", "-a", "Antigravity"],
                            check=False, capture_output=True, text=True,
                        )
                except Exception:
                    pass
            
            print(f"已切换到 Antigravity 账号 {alias} ({email})")
            return True
    
    def get_account_type(self, alias: str) -> str:
        """获取账号类型：chatgpt 或 antigravity"""
        accounts = self.get_accounts()
        if alias not in accounts:
            return "unknown"
        return accounts[alias].get("account_type", "chatgpt")
    
    def add_antigravity_account(
        self,
        alias: str,
        email: str,
        refresh_token: str,
        project_id: str | None = None,
        name: str | None = None,
        oauth_state_value: str | None = None,
        user_status_value: str | None = None,
    ) -> bool:
        """添加 Antigravity (Google) 账号"""
        with self._state_lock:
            accounts = self._load_accounts_locked()
            
            # 创建账号目录
            target_dir = self.archive_dir / alias
            if target_dir.exists():
                shutil.rmtree(target_dir, onerror=self._remove_readonly)
            target_dir.mkdir(parents=True)
            
            # 保存认证信息
            auth_payload = {
                "account_type": "antigravity",
                "email": email,
                "tokens": {
                    "refresh_token": refresh_token,
                    "project_id": project_id or self.ANTIGRAVITY_FALLBACK_PROJECT_ID,
                },
                "last_refresh": self._utc_now_iso(),
            }
            if name:
                auth_payload["name"] = name
            if oauth_state_value or user_status_value:
                auth_payload["antigravity_state"] = {
                    "source": "app_state",
                    "oauth_token_value": oauth_state_value,
                    "user_status_value": user_status_value,
                }
            
            auth_path = target_dir / "auth.json"
            self._save_auth_payload(auth_path, auth_payload)
            
            # 添加到账号列表
            accounts[alias] = {
                "alias": alias,
                "email": email,
                "account_type": "antigravity",
                "plan": "google",
                "subscription_until": None,
                "account_id": email,  # 使用邮箱作为 ID
            }
            
            self.save_accounts(accounts)
            print(f"已保存 Antigravity 账号 {alias} ({email})")
            return True
    
    def refresh_antigravity_token(self, refresh_token: str) -> dict[str, str]:
        """刷新 Antigravity (Google) access token"""
        payload = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.ANTIGRAVITY_CLIENT_ID,
            "client_secret": self.ANTIGRAVITY_CLIENT_SECRET,
        }
        
        try:
            data, _ = self._request_json(self.ANTIGRAVITY_TOKEN_URL, method="POST", data=payload)
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")
            raise ValueError(f"Antigravity token 刷新失败 ({exc.code}): {body[:200]}")
        except error.URLError as exc:
            raise ValueError(f"Antigravity token 刷新请求失败: {exc}")
        
        return {
            "access_token": data.get("access_token", ""),
            "refresh_token": data.get("refresh_token") or refresh_token,
            "expires_in": data.get("expires_in", 3600),
        }

    def get_antigravity_oauth_url(self, redirect_port: int) -> str:
        """生成 Google OAuth 授权 URL"""
        redirect_uri = f"http://127.0.0.1:{redirect_port}/oauth2callback"
        scopes = "https://www.googleapis.com/auth/cloud-platform https://www.googleapis.com/auth/userinfo.email"
        params = parse.urlencode({
            "response_type": "code",
            "client_id": self.ANTIGRAVITY_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "scope": scopes,
            "access_type": "offline",
            "prompt": "consent",
        })
        return f"https://accounts.google.com/o/oauth2/v2/auth?{params}"

    def exchange_antigravity_auth_code(
        self, auth_code: str, redirect_uri: str, alias: str, code_verifier: str | None = None
    ) -> dict[str, Any]:
        """用 OAuth authorization code 换取 token 并保存账号

        Returns: {"ok": True, "email": ..., "alias": ...} on success
        """
        payload = {
            "code": auth_code,
            "client_id": self.ANTIGRAVITY_CLIENT_ID,
            "client_secret": self.ANTIGRAVITY_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        if code_verifier:
            payload["code_verifier"] = code_verifier
        
        try:
            data, _ = self._request_json(self.ANTIGRAVITY_TOKEN_URL, method="POST", data=payload)
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")
            raise ValueError(f"换取 token 失败 ({exc.code}): {body[:200]}")
        
        access_token = data.get("access_token", "")
        refresh_token = data.get("refresh_token", "")
        
        if not refresh_token:
            raise ValueError("未获取到 refresh_token，请确保 access_type=offline 和 prompt=consent")
        
        # 获取用户信息
        email = ""
        name = ""
        try:
            req = request.Request("https://www.googleapis.com/oauth2/v2/userinfo")
            req.add_header("Authorization", f"Bearer {access_token}")
            with request.urlopen(req, timeout=15) as resp:
                userinfo = json.loads(resp.read().decode("utf-8"))
                email = userinfo.get("email", "").strip()
                name = userinfo.get("name", "").strip()
        except Exception as exc:
            raise ValueError(f"获取用户信息失败: {exc}")
        
        if not email:
            raise ValueError("无法确定邮箱")
        
        # 获取 project_id
        project_id = None
        try:
            project_id = self._load_antigravity_project_id(access_token)
        except Exception:
            pass
        
        # 自动生成别名
        if not alias:
            alias = f"ag-{email.split('@')[0]}"
        
        # 保存账号
        self.add_antigravity_account(
            alias, email, refresh_token, project_id, name=name
        )
        
        return {"ok": True, "email": email, "alias": alias}

    def add_claude_account(
        self,
        alias: str,
        email: str,
        refresh_token: str,
        access_token: str | None = None,
    ) -> bool:
        """添加 Claude 账号"""
        with self._state_lock:
            accounts = self._load_accounts_locked()
            
            target_dir = self.archive_dir / alias
            if target_dir.exists():
                shutil.rmtree(target_dir, onerror=self._remove_readonly)
            target_dir.mkdir(parents=True)
            
            auth_payload = {
                "account_type": "claude",
                "email": email,
                "tokens": {
                    "refresh_token": refresh_token,
                    "access_token": access_token,
                },
                "last_refresh": self._utc_now_iso(),
            }
            
            auth_path = target_dir / "auth.json"
            self._save_auth_payload(auth_path, auth_payload)
            
            accounts[alias] = {
                "alias": alias,
                "email": email,
                "account_type": "claude",
                "plan": "claude",
            }
            self.save_accounts(accounts)
            return True

    def _current_claude_identity(self) -> tuple[str, dict]:
        """从当前环境提取 Claude 信息，返回 (email, tokens)"""
        try:
            auth_file = Path.home() / ".claude" / "auth.json"
            if not auth_file.exists():
                return "", {}
            with auth_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
            email = data.get("email", "")
            tokens = data.get("tokens", {})
            return email, tokens
        except Exception:
            return "", {}

    def add_current_claude_account(self, alias: str) -> dict[str, Any]:
        """提取并导入本地正在使用的 Claude 账号"""
        email, tokens = self._current_claude_identity()
        if not tokens:
            raise ValueError("在 ~/.claude/auth.json 中未找到有效的 Claude 配置")
            
        if not email:
            email = f"{alias}@claude"
            
        refresh_token = tokens.get("refresh_token", "")
        access_token = tokens.get("access_token", "")
        
        if not refresh_token and not access_token:
            raise ValueError("配置文件中缺少 refresh_token 或 access_token")
            
        self.add_claude_account(
            alias=alias,
            email=email,
            refresh_token=refresh_token,
            access_token=access_token
        )
        return {"ok": True, "email": email, "alias": alias}

    def switch_claude_account(self, alias: str) -> bool:
        """切换 Claude 到指定账号"""
        accounts = self.get_accounts()
        if alias not in accounts:
            print(f"Claude account {alias} not found.")
            return False
            
        source = self._account_auth_path(alias)
        if not source.exists():
            print(f"Archive missing for '{alias}'.")
            return False
            
        target = Path.home() / ".claude" / "auth.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        
        shutil.copy2(source, target)
        try:
            os.utime(target, None)
        except Exception:
            pass
            
        # 刷新所有账号的 is_current 状态
        for a in accounts.values():
            if a.get("account_type") == "claude":
                a["is_current"] = False
        accounts[alias]["is_current"] = True
        self.save_accounts(accounts)
        
        return True

    def exchange_claude_auth_code(
        self, auth_code: str, redirect_uri: str, alias: str, code_verifier: str | None = None
    ) -> dict[str, Any]:
        """用 OAuth authorization code 换取 Claude token 并保存账号"""
        payload = {
            "code": auth_code,
            "client_id": self.CLAUDE_CLIENT_ID,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        if code_verifier:
            payload["code_verifier"] = code_verifier
        
        try:
            req = request.Request(self.CLAUDE_TOKEN_URL, data=urllib.parse.urlencode(payload).encode('utf-8'))
            req.add_header('User-Agent', 'codex-dock/1.0')
            resp = request.urlopen(req)
            data = json.loads(resp.read())
        except error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")
            raise ValueError(f"换取 Claude token 失败 ({exc.code}): {body[:200]}")
            
        access_token = data.get("access_token", "")
        refresh_token = data.get("refresh_token", "")
        email = data.get("account", {}).get("email_address", f"{alias}@claude")
        
        self.add_claude_account(
            alias=alias,
            email=email,
            refresh_token=refresh_token,
            access_token=access_token
        )
        return {"ok": True, "email": email, "alias": alias}

    @staticmethod
    def _request_with_headers(
        url: str,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
        timeout: int = 20,
    ) -> tuple[dict[str, Any], dict[str, str], str]:
        body = None
        req = request.Request(url, method=method)
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            req.data = body
            req.add_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        with request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            response_headers = {key.lower(): value for key, value in resp.headers.items()}
        return json.loads(raw) if raw else {}, response_headers, raw

    def _antigravity_headers(self, access_token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {access_token}",
            "User-Agent": self.ANTIGRAVITY_USER_AGENT,
        }

    def _load_antigravity_project_id(self, access_token: str) -> str:
        payload, _headers, _raw = self._request_with_headers(
            self.ANTIGRAVITY_LOAD_CODE_ASSIST_URL,
            method="POST",
            headers=self._antigravity_headers(access_token),
            json_body={"metadata": {"ideType": "ANTIGRAVITY"}},
        )
        project = payload.get("cloudaicompanionProject")
        if isinstance(project, str):
            return project.strip()
        if isinstance(project, dict):
            return str(project.get("id") or "").strip()
        return ""

    @staticmethod
    def _antigravity_group_name(model_name: str) -> str | None:
        lowered = str(model_name or "").lower()
        if "claude" in lowered:
            return "Claude"
        if "gemini" in lowered:
            if "flash" in lowered:
                return "Gemini Flash"
            if "pro" in lowered:
                return "Gemini Pro"
            return "Gemini"
        return None

    @staticmethod
    def _merge_antigravity_limit(
        groups: dict[str, dict[str, Any]],
        label: str,
        remaining_fraction: Any,
        reset_time: Any,
    ) -> None:
        entry = groups.get(label) or {"label": label}
        try:
            remaining = float(remaining_fraction) * 100.0
        except Exception:
            remaining = None

        reset_text = str(reset_time or "").strip()
        current_dt = CodexService._parse_datetime_value(reset_text) if reset_text else None
        formatted_reset = current_dt.strftime("%Y-%m-%d %H:%M") if current_dt else reset_text

        if remaining is not None:
            if "left_percent" not in entry or remaining < entry["left_percent"]:
                entry["left_percent"] = remaining
                if formatted_reset:
                    entry["reset_at"] = formatted_reset
            elif remaining == entry.get("left_percent") and formatted_reset:
                existing_dt = CodexService._parse_datetime_value(entry.get("reset_at"))
                if existing_dt is None or (current_dt is not None and current_dt > existing_dt):
                    entry["reset_at"] = formatted_reset
        else:
            if formatted_reset and "reset_at" not in entry:
                entry["reset_at"] = formatted_reset

        groups[label] = entry

    def _load_antigravity_project_and_tier(self, access_token: str) -> tuple[str, str]:
        """从 Antigravity API 获取 project ID 和套餐 tier"""
        payload, _headers, _raw = self._request_with_headers(
            self.ANTIGRAVITY_LOAD_CODE_ASSIST_URL,
            method="POST",
            headers=self._antigravity_headers(access_token),
            json_body={"metadata": {"ideType": "ANTIGRAVITY"}},
        )
        project = payload.get("cloudaicompanionProject")
        if isinstance(project, str):
            project = project.strip()
        elif isinstance(project, dict):
            project = str(project.get("id") or "").strip()
        else:
            project = ""
        
        # 优先使用 paidTier 信息（实际付费状态），如果没有则回退到 currentTier
        tier_info = payload.get("paidTier") or payload.get("currentTier") or {}
        tier_name = str(tier_info.get("name") or "").strip()
        tier_id = str(tier_info.get("id") or "").strip().lower()
        
        # 动态获取套餐名称，优先使用 API 返回的 name
        if tier_name:
            # 如果名字是 "Antigravity" 且 id 是 "free-tier"，通常习惯显示为 "Free"
            if tier_name == "Antigravity" and tier_id == "free-tier":
                plan = "Free"
            else:
                plan = tier_name
        elif tier_id:
            plan = tier_id.replace("-tier", "").replace("-", " ").title()
        else:
            plan = "Free"
            
        return project, plan

    def get_antigravity_usage(self, access_token: str, project_id: str | None = None) -> dict[str, Any]:
        """获取 Antigravity 使用量信息"""
        managed_project_id, plan = self._load_antigravity_project_and_tier(access_token)
        project = (managed_project_id or "").strip() or (project_id or "").strip() or self.ANTIGRAVITY_FALLBACK_PROJECT_ID
        payload, _headers, _raw = self._request_with_headers(
            self.ANTIGRAVITY_FETCH_MODELS_URL,
            method="POST",
            headers=self._antigravity_headers(access_token),
            json_body={"project": project},
        )

        models = payload.get("models")
        if not isinstance(models, dict):
            raise ValueError("Antigravity usage API returned no model quota data")

        groups: dict[str, dict[str, Any]] = {}
        for model_name, info in models.items():
            label = self._antigravity_group_name(model_name)
            quota_info = info.get("quotaInfo") if isinstance(info, dict) else None
            if not label or not isinstance(quota_info, dict):
                continue
            self._merge_antigravity_limit(
                groups,
                label,
                quota_info.get("remainingFraction"),
                quota_info.get("resetTime"),
            )

        limits = []
        for label in ("Claude", "Gemini Pro", "Gemini Flash", "Gemini"):
            item = groups.get(label)
            if not item:
                continue
            percent = float(item.get("left_percent", 0.0))
            reset_at = str(item.get("reset_at") or "N/A")
            limits.append(
                {
                    "label": label,
                    "left_percent": percent,
                    "left_text": f"{label}: {percent:.1f}%",
                    "reset_at": reset_at,
                }
            )
        if not limits:
            raise ValueError("Antigravity usage API returned empty quota groups")

        return {
            "project_id": project,
            "managed_project_id": managed_project_id,
            "plan": plan,
            "limits": limits,
            "summary_left": " / ".join(item["left_text"] for item in limits),
            "summary_reset": " / ".join(f"{item['label']}: {item['reset_at']}" for item in limits),
        }
    
    def refresh_antigravity_account_usage(self, alias: str) -> dict[str, Any]:
        """刷新 Antigravity 账号的使用量信息"""
        with self._bulk_refresh_lock:
            with self._state_lock:
                auth_payload, auth_path = self._load_account_auth(alias)
                
                if auth_payload.get("account_type") != "antigravity":
                    raise ValueError(f"账号 {alias} 不是 Antigravity 类型")
                
                tokens = auth_payload.get("tokens", {})
                refresh_token = tokens.get("refresh_token")
                project_id = tokens.get("project_id") or tokens.get("managed_project_id") or self.ANTIGRAVITY_FALLBACK_PROJECT_ID
                
                if not refresh_token:
                    raise ValueError("缺少 refresh_token")
                
                # 刷新 token
                new_tokens = self.refresh_antigravity_token(refresh_token)
                tokens.update(new_tokens)
                auth_payload["tokens"] = tokens
                auth_payload["last_refresh"] = self._utc_now_iso()
                self._save_auth_payload(auth_path, auth_payload)
                
                # 如果是当前账号，顺便更新 SQLite
                try:
                    current_acc = self.get_current_antigravity_account()
                    if current_acc and current_acc.get("email") == auth_payload.get("email"):
                        access_token = new_tokens.get("access_token")
                        updated_refresh_token = new_tokens.get("refresh_token", refresh_token)
                        expires_in = new_tokens.get("expires_in", 3600)
                        expiry = int((time.time() + expires_in) * 1000)
                        self._inject_antigravity_token(access_token, updated_refresh_token, expiry)
                except Exception:
                    pass
                
                # 获取使用量（这里需要实际的 API 调用）
                try:
                    usage = self.get_antigravity_usage(new_tokens["access_token"], project_id)
                except Exception:
                    usage = self._normalize_account_snapshot_fields(self.get_accounts().get(alias, {}))
                    if not usage.get("usage_limits"):
                        raise
                    usage = {
                        "limits": usage.get("usage_limits", []),
                        "summary_left": usage.get("usage_left", "N/A"),
                        "summary_reset": usage.get("reset_at", "N/A"),
                    }
                resolved_project_id = str(usage.get("project_id") or project_id or "").strip()
                managed_project_id = str(usage.get("managed_project_id") or "").strip()
                new_plan = usage.get("plan")
                changed = False
                if resolved_project_id and tokens.get("project_id") != resolved_project_id:
                    tokens["project_id"] = resolved_project_id
                    changed = True
                if managed_project_id and tokens.get("managed_project_id") != managed_project_id:
                    tokens["managed_project_id"] = managed_project_id
                    changed = True
                if new_plan and auth_payload.get("plan") != new_plan:
                    auth_payload["plan"] = new_plan
                    changed = True
                if changed:
                    auth_payload["tokens"] = tokens
                    self._save_auth_payload(auth_path, auth_payload)
                
                # 保存使用量快照
                self._save_usage_snapshot_for_alias(alias, usage)
                
                return usage
    
    def list_accounts_by_type(self) -> dict[str, list[dict[str, Any]]]:
        """按类型分组列出所有账号"""
        accounts = self.get_accounts()
        result = {
            "chatgpt": [],
            "antigravity": [],
        }
        
        for alias, data in accounts.items():
            account_type = data.get("account_type", "chatgpt")
            if account_type in result:
                result[account_type].append({
                    "alias": alias,
                    **data
                })
        
        return result
