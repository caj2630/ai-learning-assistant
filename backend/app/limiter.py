"""Rate limiter wiring shared by the app and routers."""

from slowapi import Limiter
from slowapi.util import get_remote_address

from .config import get_settings

settings = get_settings()
limiter = Limiter(key_func=get_remote_address)
AUTH_LIMIT = settings.rate_limit_auth
DEFAULT_LIMIT = settings.rate_limit_default
CHAT_LIMIT = settings.rate_limit_chat
KB_UPLOAD_LIMIT = settings.rate_limit_kb_upload
KB_SEARCH_LIMIT = settings.rate_limit_kb_search
