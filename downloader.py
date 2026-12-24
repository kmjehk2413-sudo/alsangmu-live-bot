import logging
from pathlib import Path
from typing import List, Optional, Tuple
import yt_dlp
import config

logger = logging.getLogger("alsangmu_bot")


def download_audio(video_url: str, video_id: str) -> Optional[Path]:
    """
    [2차 폴백 엔진] Gemini 직접 YouTube URL 분석이 불가한 특수 상황(종료 직후 DVR 전환 중 등)일 때만 호출됩니다.
    쿠키 미지원 클라이언트(visionos, android_vr, ios, android)와 쿠키 지원 클라이언트(tv, mweb, web)를
    엄격히 분리하여 'Skipping client since it does not support cookies' 및 봇 차단 오류를 방지합니다.
    """
    output_template = str(config.AUDIO_DIR / f"{video_id}.%(ext)s")
    cookie_path = config.prepare_cookie_file()

    # (클라이언트 목록, 쿠키 사용 여부) 조합 구성
    # visionos / android_vr / tv / web_embedded 는 GVS PO Token 강제 정책이 완화되어 클라우드 환경 성공률이 높음
    attempts: List[Tuple[List[str], bool]] = []
    if cookie_path and cookie_path.exists():
        logger.info("검증된 Netscape 쿠키 파일을 발견했습니다. 쿠키 지원 및 비쿠키 클라이언트를 순차 시도합니다.")
        attempts.extend([
            (["tv", "mweb"], True),
            (["web_safari", "web"], True),
        ])

    # 쿠키가 없거나 만료된 경우에도 동작하는 비쿠키(Cookie-less) 클라이언트 체인
    attempts.extend([
        (["visionos"], False),
        (["android_vr"], False),
        (["tv", "web_embedded"], False),
        (["ios", "android"], False),
    ])

    format_priority = "140/ba[ext=m4a]/ba[ext=webm]/bestaudio/ba*/b[height<=360]/best"

    for idx, (client_list, use_cookies) in enumerate(attempts, 1):
        # 이전 시도의 불완전 파일 정리
        for leftover in config.AUDIO_DIR.glob(f"{video_id}.*"):
            try:
                leftover.unlink()
            except Exception:
                pass

        ydl_opts = {
            "format": format_priority,
            "outtmpl": output_template,
            "quiet": False,
            "no_warnings": False,
            "overwrites": True,
            "live_from_start": True,
            "concurrent_fragment_downloads": 4,
            "socket_timeout": 30,
            "retries": 3,
            "js_runtimes": {"node": {}, "deno": {}},
            "extractor_args": {
                "youtube": {
                    "player_client": client_list,
                }
            },
        }

        if use_cookies and cookie_path and cookie_path.exists():
            ydl_opts["cookiefile"] = str(cookie_path)

        try:
            mode_str = "쿠키인증" if use_cookies else "무쿠키"
            logger.info(f"[{idx}/{len(attempts)}] 오디오 다운로드 시도 ({mode_str}, 클라이언트={client_list}): {video_url}")
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([video_url])

            downloaded_files = sorted(
                [p for p in config.AUDIO_DIR.glob(f"{video_id}.*") if not p.name.endswith(".part")],
                key=lambda p: p.stat().st_size,
                reverse=True,
            )
            for target_path in downloaded_files:
                if target_path.is_file() and target_path.stat().st_size > 10_240:
                    size_mb = target_path.stat().st_size / (1024 * 1024)
                    logger.info(f"오디오 다운로드 성공: {target_path.name} ({size_mb:.2f} MB)")
                    return target_path

        except Exception as e:
            logger.warning(f"[{idx}/{len(attempts)}] 클라이언트 {client_list} ({mode_str}) 실패: {e}")
            continue

    logger.error("모든 클라이언트 전략에서 오디오 다운로드에 실패했습니다.")
    return None
