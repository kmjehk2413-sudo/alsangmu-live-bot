import base64
import logging
import os
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

# .env 로드 (환경변수가 이미 설정되어 있으면 시스템/GitHub Actions 환경변수 우선)
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)

logger = logging.getLogger("alsangmu_bot")


def _clean_env(key: str, default: str = "") -> str:
    """개행 문자(\r, \n), 앞뒤 공백, 실수로 포함된 따옴표를 모두 제거합니다."""
    val = os.getenv(key, default)
    if val is None:
        return default
    val = val.strip()
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        val = val[1:-1].strip()
    return val


IS_GITHUB_ACTIONS = _clean_env("GITHUB_ACTIONS").lower() == "true"

GEMINI_API_KEY = _clean_env("GEMINI_API_KEY")
TELEGRAM_BOT_TOKEN = _clean_env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = _clean_env("TELEGRAM_CHAT_ID")
# 쉼표(,)로 구분된 여러 Chat ID 동시 전송 지원 (예: "-1001234567890")
TELEGRAM_CHAT_IDS = [cid.strip() for cid in TELEGRAM_CHAT_ID.split(",") if cid.strip()]
CHANNEL_STREAMS_URL = _clean_env("CHANNEL_STREAMS_URL", "https://www.youtube.com/@rsangmoo/streams")
GEMINI_MODEL = _clean_env("GEMINI_MODEL", "gemini-3.8-flash") or "gemini-3.8-flash"

try:
    CHECK_INTERVAL_SECONDS = max(30, int(_clean_env("CHECK_INTERVAL_SECONDS", "180")))
except ValueError:
    CHECK_INTERVAL_SECONDS = 180

# 저장 디렉터리 경로들
DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "downloads"
REPORTS_DIR = BASE_DIR / "reports"

PROCESSED_FILE = DATA_DIR / "processed_videos.json"
COOKIE_FILE = BASE_DIR / ".cookies.tmp.txt"
LEGACY_COOKIE_FILE = BASE_DIR / "cookies.txt"

for d in [DATA_DIR, AUDIO_DIR, REPORTS_DIR]:
    d.mkdir(parents=True, exist_ok=True)


def _normalize_netscape_cookies(raw_text: str) -> Optional[str]:
    """
    YOUTUBE_COOKIES 문자열(평문 또는 Base64)을 검증하고 표준 Netscape 포맷으로 정규화합니다.
    유효한 탭(Tab) 구분 쿠키 라인이 없으면 None을 반환하여 잘못된 쿠키로 인한 yt-dlp 오류를 방지합니다.
    """
    text = raw_text.strip()
    if not text:
        return None

    # JSON 배열 포맷(예: Cookie-Editor 기본 내보내기) 실수 감지
    if text.startswith("[") or text.startswith("{"):
        logger.warning("YOUTUBE_COOKIES가 Netscape 포맷이 아닌 JSON 형식입니다. 쿠키 파일을 무시합니다.")
        return None

    # Base64 인코딩된 쿠키 문자열인 경우 자동 디코딩 시도
    if "\n" not in text and "\t" not in text:
        try:
            decoded = base64.b64decode(text).decode("utf-8", errors="ignore").strip()
            if "\t" in decoded:
                text = decoded
        except Exception:
            pass

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")

    valid_cookie_lines = 0
    normalized_lines = ["# Netscape HTTP Cookie File"]

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#") and not stripped.startswith("#HttpOnly_"):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            valid_cookie_lines += 1
            normalized_lines.append("\t".join(parts[:7]))

    if valid_cookie_lines == 0:
        logger.warning("YOUTUBE_COOKIES에서 유효한 Netscape 쿠키 항목(탭 구분 7열)을 찾지 못해 무시합니다.")
        return None

    return "\n".join(normalized_lines) + "\n"


def prepare_cookie_file() -> Optional[Path]:
    """유효성이 검증된 Netscape 쿠키 파일 경로를 반환합니다 (없거나 무효하면 None)."""
    raw_env = os.getenv("YOUTUBE_COOKIES", "")
    if raw_env and raw_env.strip():
        normalized = _normalize_netscape_cookies(raw_env)
        if normalized:
            try:
                COOKIE_FILE.write_text(normalized, encoding="utf-8")
                return COOKIE_FILE
            except Exception as e:
                logger.warning(f"임시 쿠키 파일 작성 실패: {e}")

    if LEGACY_COOKIE_FILE.exists():
        try:
            raw_local = LEGACY_COOKIE_FILE.read_text(encoding="utf-8", errors="ignore")
            normalized = _normalize_netscape_cookies(raw_local)
            if normalized:
                COOKIE_FILE.write_text(normalized, encoding="utf-8")
                return COOKIE_FILE
        except Exception:
            pass

    return None


def get_ydl_playlist_opts(limit: int = 8, use_cookies: bool = False) -> dict:
    """
    채널 /streams 목록 조회용 yt-dlp 옵션 (개별 영상 /player API를 호출하지 않아 봇 차단을 회피).
    영어 로케일(hl=en)을 강제하여 'is_upcoming' / 'is_live' / 'was_live' 판별 정확도를 보장합니다.
    """
    opts = {
        "extract_flat": "in_playlist",
        "playlistend": limit,
        "quiet": True,
        "no_warnings": True,
        "http_headers": {
            "Accept-Language": "en-US,en;q=0.9",
        },
        "extractor_args": {
            "youtube": {
                "lang": ["en"],
            }
        },
    }
    if use_cookies:
        cookie_path = prepare_cookie_file()
        if cookie_path and cookie_path.exists():
            opts["cookiefile"] = str(cookie_path)
    return opts
