import json
import logging
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional
import requests
import yt_dlp
import config

logger = logging.getLogger("alsangmu_bot")

# 유럽/글로벌 데이터센터 IP(GitHub Actions)에서 유튜브 쿠키 동의창(consent.youtube.com) 우회용 표준 쿠키
YOUTUBE_CONSENT_COOKIES = {
    "SOCS": "CAESEwgDEgk0ODE3Nzk3MjQaAmVuIAEaBgiA_LyaBg",
    "CONSENT": "YES+cb.20210328-17-p0.en+FX+999",
}

DEFAULT_HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_VIDEO_ID_PATTERNS = [
    re.compile(r"(?:v=|/v/|youtu\.be/|/live/|/shorts/|/embed/)([A-Za-z0-9_-]{11})"),
    re.compile(r"^([A-Za-z0-9_-]{11})$"),
]


def extract_video_id(url_or_id: str) -> Optional[str]:
    """다양한 유튜브 URL 형식(watch, youtu.be, /live/, /shorts/)에서 11자리 영상 ID를 추출합니다."""
    if not url_or_id:
        return None
    target = url_or_id.strip()
    for pattern in _VIDEO_ID_PATTERNS:
        m = pattern.search(target)
        if m:
            return m.group(1)
    return None


def canonical_watch_url(url_or_id: str) -> str:
    """Gemini API 및 yt-dlp 호환성이 가장 높은 표준 watch URL로 변환합니다."""
    vid = extract_video_id(url_or_id)
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    return url_or_id.strip()


def fetch_oembed_title(video_id: str) -> Optional[str]:
    """
    유튜브 공식 공개 oEmbed API를 사용하여 봇 차단(BotGuard) 없이 0.1초 만에 원본 제목을 조회합니다.
    (쿠키 불필요, GitHub Actions 데이터센터 IP에서도 100% 동작)
    """
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        resp = requests.get(
            "https://www.youtube.com/oembed",
            params={"url": watch_url, "format": "json"},
            headers={"User-Agent": DEFAULT_HTTP_HEADERS["User-Agent"]},
            timeout=10,
        )
        if resp.ok:
            data = resp.json()
            title = (data.get("title") or "").strip()
            if title:
                return title
    except Exception as e:
        logger.debug(f"oEmbed 제목 조회 실패 ({video_id}): {e}")
    return None


def fetch_video_metadata_lightweight(url_or_id: str) -> dict:
    """
    --url 수동 실행 시 yt-dlp의 /player 호출 없이 안전하게 영상 ID와 제목을 추출합니다.
    ('Sign in to confirm you're not a bot' 원천 차단)
    """
    vid = extract_video_id(url_or_id)
    watch_url = canonical_watch_url(url_or_id)

    if vid:
        title = fetch_oembed_title(vid)
        if title:
            return {"id": vid, "title": title, "url": watch_url}

        # oEmbed 실패 시 웹페이지 메타 태그에서 제목 보조 추출
        try:
            resp = requests.get(
                watch_url,
                headers={**DEFAULT_HTTP_HEADERS, "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8"},
                cookies=YOUTUBE_CONSENT_COOKIES,
                timeout=10,
            )
            if resp.ok:
                m = re.search(r'<meta\s+property="og:title"\s+content="([^"]+)"', resp.text)
                if m:
                    import html
                    og_title = html.unescape(m.group(1)).strip()
                    if og_title and og_title.lower() != "youtube":
                        return {"id": vid, "title": og_title, "url": watch_url}
        except Exception:
            pass

        return {"id": vid, "title": f"알상무 라이브 ({vid})", "url": watch_url}

    return {"id": "custom_video", "title": "유튜브 라이브 영상", "url": watch_url}


def load_processed_videos() -> Dict[str, dict]:
    if config.PROCESSED_FILE.exists():
        try:
            with open(config.PROCESSED_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception as e:
            logger.warning(f"처리 목록 파일 읽기 실패: {e}")
    return {}


def save_processed_videos(records: Dict[str, dict]) -> None:
    with open(config.PROCESSED_FILE, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def mark_video_as_processed(
    video_id: str,
    title: str,
    status: str = "completed",
    source: str = "auto",
) -> None:
    records = load_processed_videos()
    records[video_id] = {
        "title": title,
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "source": source,
    }
    save_processed_videos(records)


def _parse_streams_from_yt_initial_data(limit: int = 10) -> List[dict]:
    """
    순수 HTTP 요청으로 채널 /streams 탭의 ytInitialData JSON을 직접 파싱하는 백업 엔진입니다.
    yt-dlp 추출기가 막히거나 변경되더라도 중단 없이 종료된 라이브(was_live)를 식별합니다.
    """
    url = config.CHANNEL_STREAMS_URL
    sep = "&" if "?" in url else "?"
    target_url = f"{url}{sep}hl=en"

    resp = requests.get(
        target_url,
        headers=DEFAULT_HTTP_HEADERS,
        cookies=YOUTUBE_CONSENT_COOKIES,
        timeout=15,
    )
    resp.raise_for_status()

    match = re.search(r"var\s+ytInitialData\s*=\s*(\{.+?\});\s*</script>", resp.text, re.DOTALL)
    if not match:
        match = re.search(r"ytInitialData\s*=\s*(\{.+?\});", resp.text, re.DOTALL)
    if not match:
        return []

    data = json.loads(match.group(1))
    results: List[dict] = []

    def _walk(node):
        if len(results) >= limit:
            return
        if isinstance(node, dict):
            # 1) 전통적인 videoRenderer 구조
            if "videoRenderer" in node and isinstance(node["videoRenderer"], dict):
                vr = node["videoRenderer"]
                vid = vr.get("videoId")
                if vid:
                    # 예정된 방송 스킵
                    if vr.get("upcomingEventData"):
                        return
                    overlays = vr.get("thumbnailOverlays") or []
                    is_live = False
                    has_duration = False
                    for ov in overlays:
                        ts = ov.get("thumbnailOverlayTimeStatusRenderer") or {}
                        style = ts.get("style", "")
                        if style == "LIVE":
                            is_live = True
                        elif style == "SHORTS":
                            return
                        txt = ((ts.get("text") or {}).get("simpleText") or "").strip()
                        if txt and ":" in txt:
                            has_duration = True
                    for badge in vr.get("badges") or []:
                        b_style = (badge.get("metadataBadgeRenderer") or {}).get("style", "")
                        if "LIVE" in b_style:
                            is_live = True
                        if "MEMBERS_ONLY" in b_style:
                            return
                    if is_live or not has_duration:
                        return
                    runs = (vr.get("title") or {}).get("runs") or []
                    title = "".join(r.get("text", "") for r in runs).strip() or (
                        (vr.get("title") or {}).get("simpleText") or f"알상무 라이브 ({vid})"
                    )
                    results.append({
                        "id": vid,
                        "title": title,
                        "url": f"https://www.youtube.com/watch?v={vid}",
                        "live_status": "was_live",
                    })
                return

            # 2) 최신 lockupViewModel 구조
            if "lockupViewModel" in node and isinstance(node["lockupViewModel"], dict):
                lvm = node["lockupViewModel"]
                vid = lvm.get("contentId")
                if vid and len(vid) == 11:
                    raw_str = json.dumps(lvm, ensure_ascii=False)
                    if (
                        "THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE" in raw_str
                        or "BADGE_MEMBERS_ONLY" in raw_str
                        or '"text":"UPCOMING"' in raw_str.upper()
                    ):
                        return
                    # 종료된 VOD는 길이(예: 42:15) 배지가 존재함
                    if not re.search(r'"text"\s*:\s*"\d+:\d{2}(?::\d{2})?"', raw_str):
                        return
                    title = (
                        (((lvm.get("metadata") or {}).get("lockupMetadataViewModel") or {}).get("title") or {}).get("content")
                        or f"알상무 라이브 ({vid})"
                    )
                    results.append({
                        "id": vid,
                        "title": title,
                        "url": f"https://www.youtube.com/watch?v={vid}",
                        "live_status": "was_live",
                    })
                return

            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(data)
    return results


def _fetch_via_ytdlp_flat(limit: int, use_cookies: bool) -> List[dict]:
    ydl_opts = config.get_ydl_playlist_opts(limit=limit, use_cookies=use_cookies)
    finished_streams: List[dict] = []

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(config.CHANNEL_STREAMS_URL, download=False)
        if not info or "entries" not in info:
            return []

        for entry in info["entries"]:
            if not entry:
                continue

            video_id = entry.get("id")
            if not video_id or len(video_id) != 11:
                continue

            title = (entry.get("title") or "").strip()
            live_status = entry.get("live_status") or ""
            duration = entry.get("duration")
            availability = entry.get("availability") or ""
            entry_url = entry.get("url") or ""

            if "/shorts/" in entry_url:
                continue
            if availability == "subscriber_only":
                continue

            if live_status == "is_live":
                logger.info(f"현재 라이브 진행 중: {title} ({video_id}) -> 종료 후 분석 예정")
                continue

            if live_status == "is_upcoming":
                logger.info(f"라이브 예정(대기방): {title} ({video_id}) -> 스킵")
                continue

            # 종료된 라이브(was_live)이거나 확정된 재생 시간(duration > 0)이 있는 VOD만 허용
            if live_status != "was_live" and not (isinstance(duration, (int, float)) and duration > 0):
                logger.info(f"아직 VOD 길이가 확정되지 않은 항목 스킵: {title} ({video_id}, status={live_status})")
                continue

            finished_streams.append({
                "id": video_id,
                "title": title or f"알상무 라이브 ({video_id})",
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "live_status": live_status or "was_live",
            })

    return finished_streams


def fetch_latest_finished_streams(limit: int = 10) -> List[dict]:
    """
    3단계 다중 폴백으로 채널(@rsangmoo/streams)의 최근 종료된 라이브 목록을 조회합니다:
      1순위: yt-dlp flat-playlist (쿠키 미사용 + hl=en 고정으로 로케일/만료쿠키 오류 원천 차단)
      2순위: 순수 HTTP ytInitialData 파서 (EU 동의 쿠키 내장)
      3순위: yt-dlp flat-playlist (검증된 쿠키 포함)
    """
    # 1순위: 쿠키 없는 클린 flat-playlist 조회
    try:
        streams = _fetch_via_ytdlp_flat(limit=limit, use_cookies=False)
        if streams:
            return streams
    except Exception as e:
        logger.warning(f"1차(클린 flat-playlist) 스트림 목록 조회 실패: {e}")

    # 2순위: 순수 HTTP ytInitialData 직접 파싱
    try:
        streams = _parse_streams_from_yt_initial_data(limit=limit)
        if streams:
            logger.info(f"2차(직접 HTTP 파서)로 종료된 라이브 {len(streams)}건을 확인했습니다.")
            return streams
    except Exception as e:
        logger.warning(f"2차(직접 HTTP 파서) 스트림 목록 조회 실패: {e}")

    # 3순위: 쿠키 포함 flat-playlist 조회
    if config.prepare_cookie_file():
        try:
            streams = _fetch_via_ytdlp_flat(limit=limit, use_cookies=True)
            if streams:
                return streams
        except Exception as e:
            logger.error(f"3차(쿠키 flat-playlist) 스트림 목록 조회 실패: {e}")

    logger.warning("현재 종료된 라이브 목록을 가져오지 못했습니다.")
    return []


def check_active_or_processing_live(limit: int = 5) -> Optional[dict]:
    """
    현재 채널에 '진행 중인 라이브(is_live)' 또는 '방금 종료되어 VOD 변환 중인 라이브(post_live / duration 미확정)'가
    있는지 빠르게 확인합니다.
    """
    try:
        ydl_opts = config.get_ydl_playlist_opts(limit=limit, use_cookies=False)
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(config.CHANNEL_STREAMS_URL, download=False)
            if not info or "entries" not in info:
                return None

            for entry in info["entries"]:
                if not entry:
                    continue
                video_id = entry.get("id")
                if not video_id or len(video_id) != 11:
                    continue
                live_status = entry.get("live_status") or ""
                duration = entry.get("duration")
                title = (entry.get("title") or f"알상무 라이브 ({video_id})").strip()

                if live_status == "is_live":
                    return {"id": video_id, "title": title, "live_status": "is_live"}
                if live_status == "post_live" or (
                    live_status not in ("was_live", "is_upcoming")
                    and not (isinstance(duration, (int, float)) and duration > 0)
                ):
                    return {"id": video_id, "title": title, "live_status": live_status or "processing"}
    except Exception as e:
        logger.debug(f"진행 중 라이브 상태 확인 실패: {e}")
    return None


def get_next_unprocessed_stream(dry_run: bool = False) -> Optional[dict]:
    """
    워터마크(Watermark) 기반으로 '가장 최근 처리 완료된 방송 이후에 새로 종료된' 라이브만 반환합니다.
    과거 방송이 역순으로 중복 발송되는 현상을 원천 방지합니다.
    """
    processed = load_processed_videos()
    latest_streams = fetch_latest_finished_streams(limit=10)
    if not latest_streams:
        return None

    # 1. 최초 실행(처리 이력이 아예 비어 있는 경우): 가장 최신 방송 1건만 대상, 나머지는 과거 이력으로 자동 스킵
    has_auto_watermark = any(
        isinstance(v, dict) and v.get("source", "auto") != "manual_url"
        for v in processed.values()
    )
    if not processed or not has_auto_watermark:
        newest = latest_streams[0]
        if not dry_run:
            for older in latest_streams[1:]:
                if older["id"] not in processed:
                    mark_video_as_processed(older["id"], older["title"], status="skipped_init", source="auto")
        if newest["id"] in processed:
            return None
        # 한국어 원본 제목 보정
        ko_title = fetch_oembed_title(newest["id"])
        if ko_title:
            newest["title"] = ko_title
        return newest

    # 2. 워터마크 탐색: 최신순 목록에서 이미 처리된(auto) 영상을 만날 때까지만 신규 방송으로 인정
    unseen_newer: List[dict] = []
    hit_watermark = False
    watermark_idx = -1

    for idx, stream in enumerate(latest_streams):
        v_id = stream["id"]
        rec = processed.get(v_id)
        if rec and rec.get("source", "auto") != "manual_url":
            hit_watermark = True
            watermark_idx = idx
            break
        if not rec:
            unseen_newer.append(stream)

    # 워터마크 아래에 있는 오래된 과거 영상들은 앞으로도 발송되지 않도록 자동 스킵 기록
    if hit_watermark and not dry_run:
        for older in latest_streams[watermark_idx + 1 :]:
            if older["id"] not in processed:
                mark_video_as_processed(older["id"], older["title"], status="skipped_older", source="auto")

    if not unseen_newer:
        return None

    # 장기간 봇 중단 등으로 10건 전체가 미처리 상태인 경우 최신 1건만 발송하고 나머지는 스킵 처리
    if not hit_watermark and len(unseen_newer) == len(latest_streams):
        target = unseen_newer[0]
        if not dry_run:
            for older in unseen_newer[1:]:
                mark_video_as_processed(older["id"], older["title"], status="skipped_catchup", source="auto")
    else:
        # 신규 종료 방송이 2건 이상이면 시간순(먼저 끝난 방송부터)으로 처리
        target = unseen_newer[-1]

    ko_title = fetch_oembed_title(target["id"])
    if ko_title:
        target["title"] = ko_title
    return target
