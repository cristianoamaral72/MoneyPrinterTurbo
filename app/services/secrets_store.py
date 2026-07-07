"""Optional Supabase-backed store for sensitive config.toml fields.

Only API keys/credentials are synced here (see SECRET_FIELDS below) —
infrastructure settings (ports, paths, feature flags) stay local-only in
config.toml. This keeps a single Supabase table as the source of truth for
credentials across machines/deployments, while config.toml remains a fully
functional offline fallback if Supabase is unreachable or not configured.

Configure via environment variables (e.g. in a local .env file, never
committed): SUPABASE_URL and SUPABASE_SECRET_KEY. Table setup (run once in
the Supabase SQL editor):

    create table if not exists public.app_secrets (
        key text primary key,
        value jsonb not null,
        updated_at timestamptz not null default now()
    );
    alter table public.app_secrets enable row level security;

Row Level Security is enabled with no policies, so only the privileged
secret key (never the publishable/anon key) can read or write rows.
"""

import json
import os
from typing import Dict

import requests
from loguru import logger

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

_TABLE = "app_secrets"

# (section, field) pairs that are credentials and therefore eligible for
# Supabase sync. `section` matches the dict names in app.config.config
# (config.app, config.azure, ...).
SECRET_FIELDS = [
    ("app", "pexels_api_keys"),
    ("app", "pixabay_api_keys"),
    ("app", "coverr_api_keys"),
    ("app", "twelvelabs_api_keys"),
    ("app", "pollinations_api_key"),
    ("app", "openai_api_key"),
    ("app", "aihubmix_api_key"),
    ("app", "aimlapi_api_key"),
    ("app", "moonshot_api_key"),
    ("app", "oneapi_api_key"),
    ("app", "azure_api_key"),
    ("app", "gemini_api_key"),
    ("app", "grok_api_key"),
    ("app", "groq_api_key"),
    ("app", "qwen_api_key"),
    ("app", "minimax_api_key"),
    ("app", "evolink_api_key"),
    ("app", "volcengine_api_key"),
    ("app", "mimo_api_key"),
    ("app", "deepseek_api_key"),
    ("app", "modelscope_api_key"),
    ("app", "upload_post_api_key"),
    ("app", "upload_post_username"),
    ("azure", "speech_key"),
    ("azure", "speech_region"),
    ("siliconflow", "api_key"),
    ("elevenlabs", "api_key"),
    ("chatterbox", "api_key"),
    ("lmnt", "api_key"),
]


def _supabase_url() -> str:
    return (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")


def _supabase_secret_key() -> str:
    return (os.environ.get("SUPABASE_SECRET_KEY") or "").strip()


def is_configured() -> bool:
    return bool(_supabase_url() and _supabase_secret_key())


def _headers() -> dict:
    key = _supabase_secret_key()
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def _row_key(section: str, field: str) -> str:
    return f"{section}.{field}"


def load_into(sections: Dict[str, dict]) -> int:
    """Overlay secret values stored in Supabase onto the given section dicts.

    ``sections`` maps section name ("app", "azure", ...) to the actual dict
    object used by app.config.config, so callers see the update through their
    existing reference (e.g. config.app). Returns the number of fields
    overlaid; 0 (not an exception) if Supabase is unreachable or empty.
    """
    if not is_configured():
        return 0

    try:
        url = f"{_supabase_url()}/rest/v1/{_TABLE}?select=key,value"
        response = requests.get(url, headers=_headers(), timeout=10)
        if response.status_code != 200:
            logger.warning(
                "failed to load secrets from Supabase, status "
                f"{response.status_code}: {response.text[:200]}"
            )
            return 0
        rows = response.json()
    except Exception as e:
        logger.warning(f"failed to load secrets from Supabase: {str(e)}")
        return 0

    values_by_key = {row["key"]: row["value"] for row in rows if "key" in row}

    loaded = 0
    for section, field in SECRET_FIELDS:
        section_dict = sections.get(section)
        if section_dict is None:
            continue
        row_key = _row_key(section, field)
        if row_key in values_by_key:
            section_dict[field] = values_by_key[row_key]
            loaded += 1

    if loaded:
        logger.info(f"loaded {loaded} secret field(s) from Supabase")
    return loaded


def save_from(sections: Dict[str, dict]) -> int:
    """Push the current value of every tracked secret field up to Supabase.

    Best-effort: failures are logged and swallowed so a Supabase outage never
    blocks saving the local config.toml. Returns the number of fields sent;
    0 if Supabase isn't configured, unreachable, or there was nothing to send.
    """
    if not is_configured():
        return 0

    rows = []
    for section, field in SECRET_FIELDS:
        section_dict = sections.get(section)
        if section_dict is None or field not in section_dict:
            continue
        rows.append({"key": _row_key(section, field), "value": section_dict[field]})

    if not rows:
        return 0

    try:
        url = f"{_supabase_url()}/rest/v1/{_TABLE}?on_conflict=key"
        headers = _headers()
        headers["Prefer"] = "resolution=merge-duplicates"
        response = requests.post(
            url, headers=headers, data=json.dumps(rows), timeout=10
        )
        if response.status_code not in (200, 201, 204):
            logger.warning(
                "failed to save secrets to Supabase, status "
                f"{response.status_code}: {response.text[:200]}"
            )
            return 0
        logger.info(f"saved {len(rows)} secret field(s) to Supabase")
        return len(rows)
    except Exception as e:
        logger.warning(f"failed to save secrets to Supabase: {str(e)}")
        return 0
