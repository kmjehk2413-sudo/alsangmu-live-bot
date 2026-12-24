import argparse
import logging
import os
import sys
import time
from pathlib import Path
import requests

# Windows 기본 콘솔(cp949)에서 이모지/특수기호(—, 🔴 등) 출력 시 UnicodeEncodeError 방지
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

# 프로젝트 루트를 sys.path에 등록 (어디서 실행해도 경로 에러 방지)
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import config
import monitor
import downloader
import analyzer
import notifier

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(config.DATA_DIR / "bot.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger("alsangmu_bot")


def log_startup_diagnostics() -> None:
    """민감한 값을 노출하지 않고 필수 환경변수 설정 상태만 안전하게 진단합니다."""
    gemini_status = f"설정됨 ({len(config.GEMINI_API_KEY)}자)" if config.GEMINI_API_KEY else "미설정 ❌"
    tg_token_status = f"설정됨 ({len(config.TELEGRAM_BOT_TOKEN)}자)" if config.TELEGRAM_BOT_TOKEN else "미설정 ⚠️"
    tg_chat_status = f"설정됨 ({len(config.TELEGRAM_CHAT_ID)}자)" if config.TELEGRAM_CHAT_ID else "미설정 ⚠️"
    cookie_path = config.prepare_cookie_file()
    cookie_status = "유효 쿠키 로드됨 (보조 폴백용)" if cookie_path else "미사용 (Gemini 직접 YouTube 분석 기본 동작)"

    logger.info(
        f"[환경 진단] 모델={config.GEMINI_MODEL} | GEMINI_API_KEY={gemini_status} | "
        f"TELEGRAM_BOT_TOKEN={tg_token_status} | TELEGRAM_CHAT_ID={tg_chat_status} | 쿠키={cookie_status}"
    )


def cleanup_temp_files() -> None:
    if config.COOKIE_FILE.exists():
        try:
            config.COOKIE_FILE.unlink()
        except Exception:
            pass


def process_video(
    video_id: str,
    title: str,
    url: str,
    source: str = "auto",
    dry_run: bool = False,
) -> bool:
    """
    단일 영상에 대해:
      1. [1차 주력] Gemini 서버 직접 YouTube URL 분석 (yt-dlp 다운로드 불필요, 봇 차단 0%)
      2. [2차 폴백] 직접 URL 분석 불가 시에만 다중 클라이언트 오디오 다운로드 후 Files API 분석
      3. 로컬 마크다운 리포트 영구 보관
      4. 텔레그램 분할 발송 (발송 성공 시에만 완료 처리 기록하여 누락 방지)
    """
    watch_url = monitor.canonical_watch_url(url)
    logger.info(f"=== [영상 처리 시작] {title} ({video_id}) | {watch_url} ===")

    if not config.GEMINI_API_KEY:
        msg = "GEMINI_API_KEY가 설정되지 않아 분석을 진행할 수 없습니다."
        logger.error(msg)
        if config.IS_GITHUB_ACTIONS:
            print(f"::error::{msg}", flush=True)
        return False

    audio_path = None
    try:
        # 1차: Gemini 직접 YouTube URL 분석 (다운로드 없이 고속/무차단 처리)
        report_text = analyzer.analyze_youtube_url_with_gemini(watch_url, title)

        # 2차 폴백: 라이브 종료 직후 DVR 변환 구간 등 특수 상황에서만 오디오 직접 다운로드 시도
        if not report_text:
            logger.info("직접 YouTube URL 분석이 보류되어 2차 오디오 다운로드 폴백을 시도합니다...")
            audio_path = downloader.download_audio(watch_url, video_id)
            if audio_path:
                report_text = analyzer.analyze_audio_with_gemini(audio_path, title)

        if not report_text:
            if source == "auto":
                logger.warning(
                    "종료 직후 VOD 변환 대기 또는 일시적 분석 보류 -> 미완료 상태를 유지하고 다음 주기에 자동 재시도합니다."
                )
                return True
            logger.error("브리핑 노트 생성에 최종 실패했습니다.")
            return False

        if dry_run:
            logger.info(f"[DRY-RUN 성공] 브리핑 생성 완료 ({len(report_text):,}자). 텔레그램 발송 및 이력 저장은 건너뜁니다.")
            print("\n" + "=" * 60)
            print(report_text[:1000] + ("\n...(이하 생략)..." if len(report_text) > 1000 else ""))
            print("=" * 60, flush=True)
            return True

        # 3. 로컬/레포지토리 마크다운 파일 저장
        saved_file = notifier.save_report_locally(video_id, title, report_text)

        # 4. 텔레그램 전송
        tg_text = (
            f"🔔 [알상무 라이브 종료 - 투자 브리핑 도착]\n"
            f"📌 제목: {title}\n"
            f"🔗 링크: {watch_url}\n\n"
            f"---\n\n"
            f"{report_text}"
        )
        tg_ok = notifier.send_telegram_message(tg_text)
        if not tg_ok:
            logger.error(
                f"리포트 파일({saved_file.name})은 저장되었으나 텔레그램 전송에 실패하여 "
                f"'미완료' 상태를 유지합니다. 텔레그램 설정 후 다음 실행 시 자동 재발송됩니다."
            )
            return False

        # 5. 텔레그램 발송까지 완료된 경우에만 완료 상태 저장
        monitor.mark_video_as_processed(video_id, title, status="completed", source=source)
        logger.info(f"=== [처리 완료] {title} (보관 위치: {saved_file.name}) ===")
        return True

    finally:
        if audio_path and audio_path.exists():
            try:
                audio_path.unlink()
                logger.info(f"임시 오디오 파일 정리 완료: {audio_path.name}")
            except Exception as e:
                logger.warning(f"임시 오디오 파일 삭제 실패: {e}")


def run_once(dry_run: bool = False, wait_if_live: bool = False, max_wait_minutes: int = 9) -> bool:
    """아직 처리되지 않은 최신 종료 라이브를 1회 체크하여 처리 (옵션: 진행/변환 중인 라이브 종료 즉시 감지 대기)"""
    logger.info("최신 라이브 종료 상태 확인 중...")
    next_stream = monitor.get_next_unprocessed_stream(dry_run=dry_run)
    if next_stream:
        return process_video(
            video_id=next_stream["id"],
            title=next_stream["title"],
            url=next_stream["url"],
            source="auto",
            dry_run=dry_run,
        )

    if wait_if_live and max_wait_minutes > 0:
        active = monitor.check_active_or_processing_live()
        if active:
            deadline = time.time() + max_wait_minutes * 60
            poll_interval = 45
            logger.info(
                f"⏳ 라이브 진행/변환 중 감지 ({active['title']} | status={active['live_status']}). "
                f"최대 {max_wait_minutes}분간 {poll_interval}초 간격으로 종료를 즉시 대기합니다..."
            )
            while time.time() < deadline:
                time.sleep(poll_interval)
                next_stream = monitor.get_next_unprocessed_stream(dry_run=dry_run)
                if next_stream:
                    logger.info(f"🎯 라이브 종료 즉시 감지! 바로 분석을 시작합니다: {next_stream['title']}")
                    return process_video(
                        video_id=next_stream["id"],
                        title=next_stream["title"],
                        url=next_stream["url"],
                        source="auto",
                        dry_run=dry_run,
                    )
                still_active = monitor.check_active_or_processing_live()
                if not still_active:
                    break
            logger.info("대기 시간 내 라이브가 아직 종료되지 않았습니다. 다음 주기에 이어서 확인합니다.")
            return True

    logger.info("새로 처리할 종료된 라이브 방송이 없습니다.")
    return True


def run_detect_only(dry_run: bool = False) -> bool:
    """유튜브 라이브 종료만 감지하여 GitHub Issue(Gmail) 알림만 발송합니다 (텔레그램/Gemini API 미사용)."""
    logger.info("최신 라이브 종료 상태 확인 중 (감지 전용 모드)...")
    next_stream = monitor.get_next_unprocessed_stream(dry_run=dry_run)
    if not next_stream:
        logger.info("새로 종료된 라이브 방송이 없습니다.")
        return True

    video_id = next_stream["id"]
    title = next_stream["title"]
    watch_url = monitor.canonical_watch_url(next_stream["url"])
    logger.info(f"🎯 새 종료 라이브 감지: {title} ({video_id}) | {watch_url}")

    if dry_run:
        logger.info("[DRY-RUN] 감지 전용 모드 확인 완료. GitHub Issue 생성 및 이력 저장은 건너뜁니다.")
        return True

    gh_token = os.getenv("ISSUE_NOTIFY_TOKEN", "").strip() or os.getenv("GITHUB_TOKEN", "").strip()
    gh_repo = os.getenv("ISSUE_NOTIFY_REPO", "").strip() or os.getenv("GITHUB_REPOSITORY", "").strip()
    mention_user = os.getenv("ISSUE_MENTION_USER", "").strip()
    if not gh_token or not gh_repo:
        logger.error("알림용 토큰 또는 대상 저장소가 설정되지 않아 Gmail(Issue) 알림을 보낼 수 없습니다.")
        return False

    issue_url = f"https://api.github.com/repos/{gh_repo}/issues"
    headers = {
        "Authorization": f"Bearer {gh_token}",
        "Accept": "application/vnd.github+json",
    }
    mention_line = (
        f"@{mention_user} — 이 메일의 유튜브 링크를 Gemini 에이전트에서 상세 분석해 주세요."
        if mention_user
        else "이 메일의 유튜브 링크를 Gemini 에이전트에서 상세 분석해 주세요."
    )
    payload = {
        "title": f"[알상무 새 라이브] {title}",
        "body": (
            f"🔔 **알상무 유튜브 새 라이브 방송이 종료되었습니다!**\n\n"
            f"- **제목**: {title}\n"
            f"- **유튜브 링크**: {watch_url}\n\n"
            f"{mention_line}"
        ),
    }
    try:
        resp = requests.post(issue_url, headers=headers, json=payload, timeout=20)
        if not resp.ok:
            logger.error(f"GitHub Issue 알림 생성 실패 (HTTP {resp.status_code}): {resp.text}")
            return False
        logger.info("GitHub Issue 알림 생성 완료 (Gmail 자동 발송됨)")
    except Exception as e:
        logger.error(f"GitHub Issue 알림 생성 중 예외 발생: {e}")
        return False

    monitor.mark_video_as_processed(video_id, title, status="notified_email", source="auto")
    return True


def run_watch() -> None:
    """지정된 주기(예: 3분)마다 계속 감시하며 라이브 종료 시 즉시 브리핑 전송"""
    logger.info(f"🔴 알상무 라이브 자동 브리핑 모니터링을 시작합니다. (감시 주기: {config.CHECK_INTERVAL_SECONDS}초)")
    while True:
        try:
            run_once()
        except Exception as e:
            logger.error(f"모니터링 루프 중 예외 발생: {e}")

        time.sleep(config.CHECK_INTERVAL_SECONDS)


def init_history() -> None:
    """현재 채널에 이미 올라와 있는 과거 라이브들을 모두 '이미 처리됨'으로 등록"""
    streams = monitor.fetch_latest_finished_streams(limit=10)
    for s in streams:
        monitor.mark_video_as_processed(s["id"], s["title"], status="skipped_init", source="auto")
    logger.info(f"기존 과거 라이브 {len(streams)}건을 처리 목록에 등록했습니다. (이후 새로 끝나는 라이브부터 분석됩니다)")


def main() -> None:
    parser = argparse.ArgumentParser(description="유튜브 알상무 라이브 상세 브리핑 봇")
    parser.add_argument("--watch", action="store_true", help="지속적으로 라이브 종료를 감시하는 데몬 모드")
    parser.add_argument("--once", action="store_true", help="지금 한 번만 체크하고 종료")
    parser.add_argument("--init", action="store_true", help="과거 라이브는 무시하고 앞으로 올라올 라이브만 받도록 초기화")
    parser.add_argument("--url", type=str, help="특정 유튜브 영상 URL을 직접 지정하여 즉시 분석")
    parser.add_argument("--dry-run", action="store_true", help="텔레그램 전송 및 이력 기록 없이 분석 동작만 검증")
    parser.add_argument(
        "--detect-only",
        action="store_true",
        help="유튜브 라이브 종료만 감지하여 GitHub Issue(Gmail) 알림만 발송 (텔레그램/Gemini API 미사용)",
    )
    parser.add_argument(
        "--wait-if-live",
        action="store_true",
        help="현재 라이브 진행 중이거나 종료 직후 VOD 변환 중일 때 최대 9분간 45초 간격으로 종료를 즉시 대기",
    )
    parser.add_argument(
        "--max-wait-minutes",
        type=int,
        default=9,
        help="--wait-if-live 최대 대기 시간(분, 기본 9분)",
    )

    args = parser.parse_args()
    log_startup_diagnostics()

    try:
        if args.url:
            meta = monitor.fetch_video_metadata_lightweight(args.url)
            ok = process_video(
                video_id=meta["id"],
                title=meta["title"],
                url=meta["url"],
                source="manual_url",
                dry_run=args.dry_run,
            )
            if not ok:
                sys.exit(1)
        elif args.init:
            init_history()
        elif args.detect_only:
            ok = run_detect_only(dry_run=args.dry_run)
            if not ok:
                sys.exit(1)
        elif args.watch:
            run_watch()
        else:
            ok = run_once(
                dry_run=args.dry_run,
                wait_if_live=args.wait_if_live,
                max_wait_minutes=args.max_wait_minutes,
            )
            if not ok:
                sys.exit(1)
    finally:
        cleanup_temp_files()


if __name__ == "__main__":
    main()
