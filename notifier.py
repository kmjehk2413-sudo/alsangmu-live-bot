import logging
import time
from datetime import datetime
from pathlib import Path
from typing import List
import requests
import config

logger = logging.getLogger("alsangmu_bot")


def save_report_locally(video_id: str, title: str, report_content: str) -> Path:
    """
    생성된 상세 브리핑 노트를 마크다운 파일로 영구 보관합니다.
    """
    safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip()
    if not safe_title:
        safe_title = "live_briefing"
    today_str = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"{today_str}_{video_id}_{safe_title[:30]}.md"
    file_path = config.REPORTS_DIR / filename

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(f"# {title}\n\n")
        f.write(f"- 원본 영상: https://www.youtube.com/watch?v={video_id}\n")
        f.write(f"- 생성 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(report_content)

    logger.info(f"로컬 아카이브 저장 완료: {file_path}")
    return file_path


def split_message(text: str, max_length: int = 3500) -> List[str]:
    """
    텔레그램 4,096자 제한(UTF-16 기준) 및 파트 헤더 길이를 고려하여
    문단/줄 단위로 안전하게 분할합니다. 단일 초장문 줄도 강제 분할하여 길이 초과 오류를 방지합니다.
    """
    if len(text) <= max_length:
        return [text]

    chunks: List[str] = []
    lines = text.split("\n")
    current_chunk: List[str] = []
    current_len = 0

    for line in lines:
        while len(line) > max_length:
            if current_chunk:
                chunks.append("\n".join(current_chunk))
                current_chunk = []
                current_len = 0
            chunks.append(line[:max_length])
            line = line[max_length:]

        line_len = len(line) + 1
        if current_chunk and current_len + line_len > max_length:
            chunks.append("\n".join(current_chunk))
            current_chunk = [line]
            current_len = line_len
        else:
            current_chunk.append(line)
            current_len += line_len

    if current_chunk:
        chunks.append("\n".join(current_chunk))

    return chunks


def send_telegram_message(text: str) -> bool:
    """
    텔레그램 봇으로 메시지를 전송합니다. (단일 또는 쉼표 구분 다중 Chat ID 지원)
    마크다운 파싱 오류 시 자동으로 일반 텍스트 모드로 재전송하며, 일시적 네트워크 오류 시 최대 3회 재시도합니다.
    """
    chat_ids = getattr(config, "TELEGRAM_CHAT_IDS", None) or (
        [config.TELEGRAM_CHAT_ID] if config.TELEGRAM_CHAT_ID else []
    )
    if not config.TELEGRAM_BOT_TOKEN or not chat_ids:
        msg = (
            "텔레그램 설정 누락: TELEGRAM_BOT_TOKEN 또는 TELEGRAM_CHAT_ID가 비어 있습니다. "
            "GitHub Actions에서는 레포지토리 Settings -> Secrets and variables -> Actions에 두 값을 반드시 등록하세요."
        )
        logger.error(msg)
        if config.IS_GITHUB_ACTIONS:
            print(f"::error::{msg}", flush=True)
        return False

    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    chunks = split_message(text)
    total_parts = len(chunks)
    all_success = True

    for chat_id in chat_ids:
        for idx, chunk in enumerate(chunks, 1):
            header = f"📢 [알상무 라이브 브리핑 {idx}/{total_parts}]\n\n" if total_parts > 1 else ""
            full_text = header + chunk

            sent = False
            for attempt in range(1, 4):
                payload = {
                    "chat_id": chat_id,
                    "text": full_text,
                    "parse_mode": "Markdown",
                    "disable_web_page_preview": True,
                }
                try:
                    res = requests.post(url, json=payload, timeout=20)
                    if not res.ok and res.status_code == 400:
                        # 마크다운 특수문자(_, *, [ 등) 파싱 충돌 시 일반 텍스트로 즉시 재전송
                        payload.pop("parse_mode", None)
                        res = requests.post(url, json=payload, timeout=20)

                    if res.ok:
                        logger.info(f"텔레그램 메시지 전송 성공 (Chat ID: {chat_id}, {idx}/{total_parts})")
                        sent = True
                        break
                    else:
                        logger.warning(
                            f"텔레그램 응답 오류 (Chat ID: {chat_id}, 시도 {attempt}/3, HTTP {res.status_code}): {res.text}"
                        )
                        if res.status_code in (401, 403):
                            # 잘못된 토큰이나 봇 차단 등은 재시도 불필요
                            break
                except Exception as e:
                    logger.warning(f"텔레그램 전송 네트워크 예외 (Chat ID: {chat_id}, 시도 {attempt}/3): {e}")

                time.sleep(2 * attempt)

            if not sent:
                logger.error(f"텔레그램 메시지 파트 {idx}/{total_parts} 최종 전송 실패 (Chat ID: {chat_id})")
                all_success = False
                break

            if idx < total_parts:
                time.sleep(0.5)

    return all_success
