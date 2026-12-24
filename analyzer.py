import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from google import genai
from google.genai import types
import config
import monitor

logger = logging.getLogger("alsangmu_bot")

DETAILED_STRUCTURING_PROMPT = """
당신은 전문 금융 애널리스트이자 전업 주식 트레이더를 위한 수석 리서치 보좌관입니다.
제공된 영상/오디오는 주식/경제 유튜브 채널 '알상무'의 [아침 장전 시황 라이브] 또는 [저녁/주말 장마감 심층 라이브] 방송 전문입니다.

⚠️ 【절대 주의사항: 짧은 요약/압축 절대 금지 — 방송 길이에 비례한 초상세 전문 브리핑 작성】
1. '핵심 3줄 요약'이나 두루뭉술한 줄거리 축약을 절대 하지 마십시오.
2. 이 브리핑은 텔레그램에서 자동으로 여러 파트로 분할 전송됩니다. **분량 제한을 의식해서 내용을 줄이거나 생략하지 마십시오.**
   - 아침 짧은 라이브(15~30분): **최소 3,500~5,500자 이상**으로 빠짐없이 상세히 작성하십시오.
   - 저녁/주말 장시간 라이브(1~2시간 이상): **최소 6,500~12,000자 이상**으로 방송 초반·중반·후반·Q&A까지 단 하나의 논점도 누락 없이 풍성하게 작성하십시오.
3. 방송에서 언급된 **모든 구체적 수치(지수, 가격대, 지지선/저항선, 이동평균선, 퍼센트, 환율, 금리, 목표가, 손절가, 현금 비중, 매수 분할 비율)**와 **화자의 논리 전개(왜 그렇게 보는지 A→B→C 인과관계)**를 원문 맥락 그대로 보존하십시오.
4. 한 줄로 뭉뚱그리지 말고, 각 항목마다 구체적인 배경·근거·수치·화자의 해석·대응 조건을 충분히 풀어서 서술하십시오.

아래 지정된 서식에 맞추어 전문적이고 명확한 마크다운으로 작성하세요.

---

# 📋 [알상무 라이브] 투자 전략 초상세 브리핑 노트

## 1. 방송 개요 및 핵심 결론
- **방송 성격 및 분량 파악**: (아침 장전 전략 라이브 / 저녁 장마감·주말 심층 라이브 판별 및 전반적 톤)
- **전체 시장을 관통하는 핵심 테제 (3~5문장으로 상세 정리)**: 
- **오늘/이번 주 가장 중요한 핵심 키워드 3~5개**:

## 2. 매크로·글로벌 시장 및 수급 정밀 분석
- **국내 증시 지수 및 차트 위치**: 코스피, 코스닥 지수 수치, 등락률, 핵심 이동평균선(20일/60일/60주선 등) 이탈·지지 여부, 외인/기관/개인 수급 주체 분석
- **미국 및 글로벌 증시**: 나스닥, S&P500, 다우, 필라델피아 반도체 지수, 일본/대만/중국 등 해외 시장의 구체적 수치 및 차트 맥락
- **대외 매크로 핵심 지표**: 원/달러 환율, 미국채 금리(2년/10년물), 유가(WTI), 금/원자재, 연준(Fed) 금리·유동성·경제지표(CPI/고용 등) 해석
- **시장 심리 및 변곡점 진단**: 현재 시장이 어떤 재료(호재/악재)에 민감하게 반응 중이며, 수급 구조상 어떤 변곡점에 놓여 있는지 상세 분석

## 3. 시간 흐름별 주요 이슈 및 심층 논리 전개 (★저녁/장시간 방송 핵심★)
방송의 초반 → 중반 → 후반으로 이어지며 알상무가 설명한 **주요 아젠다, 뉴스 해석, 차트/지표 강의, 거시 경제 논리**를 주제별로 소제목을 달아 빠짐없이 상세히 정리하세요. (주제가 많으면 5~10개 이상도 전부 작성할 것)
- **[주제 1: 구체적 제목]**
  - 핵심 내용 및 근거 수치:
  - 알상무의 인과관계 분석 및 해석:
- **[주제 2: 구체적 제목]**
  - 핵심 내용 및 근거 수치:
  - 알상무의 인과관계 분석 및 해석:

## 4. 주도 섹터·테마 및 자금 흐름 동향
- **강세/주도 섹터**: 주도 섹터명, 상승 배경, 실적/수급 지속 가능성
- **조정/약세 섹터**: 하락 원인, 밸류에이션·수급 이탈 여부, 반등 조건
- **단기 수급 테마 vs 구조적 섹터**: 뉴스성 단기 테마와 중장기 추세 섹터 구분, 자금 순환매 방향

## 5. 개별 종목·자산별 초상세 분석 및 뷰 (★본문 + Q&A 전 종목 누락 금지★)
방송 본문 및 시청자 질문 답변(Q&A)에서 언급된 **모든 개별 종목, ETF, 지수, 코인(비트코인 등)**을 하나도 빠뜨리지 말고 전부 나열하세요. (언급된 종목이 10~20개 이상이어도 절대 묶거나 생략하지 말고 모두 개별 작성할 것)

* **[종목명 / 자산명]**
  - **현재 위치 및 핵심 가격대**: (언급된 현재가, 이동평균선, 핵심 지지선/저항선, 거래량/차트 상태, 실적·뉴스 이슈)
  - **알상무의 심층 분석 논리**: (왜 긍정/부정적으로 보는지, 밸류에이션·업황·수급·리스크 요인을 구체적으로 서술)
  - **매매 및 포지션 뉘앙스**: (적극 매수 / 눌림목 분할 매수 / 관망 / 반등 시 비중 축소 / 손절가·목표가 제시 / 조건부 진입 기준 등 화자의 실제 뉘앙스를 가감 없이 기록)

## 6. 실전 매매 대응 전략 및 시나리오별 액션 플랜
- **시나리오별 대응 전략**:
  - (상승/반등 시나리오) 어떤 조건 충족 시 어떻게 대응할지
  - (하락/추가 조정 시나리오) 어떤 가격대/지표 이탈 시 어떻게 방어할지
- **구체적인 시간대별/기간별 행동 지침**:
  - (아침 라이브) 9시 개장 전후 시초가 추격 매수 자제 여부, 장중 체크포인트
  - (저녁/주말 라이브) 내일 장 및 이번 주/월간 포트폴리오 리밸런싱 전략
- **현금 비중, 분할 매수/매도 및 리스크 관리 규칙**: (구체적 비율·손절 원칙 등)

## 7. 화자의 핵심 당부 및 인상적 인용 멘트
- 화자가 방송 중 특히 목소리를 높여 강조하거나 시청자들에게 경고·조언한 실제 핵심 멘트를 생생하게 4~6개 이상 인용
"""

EXPANSION_PROMPT_TEMPLATE = """
아래는 방금 이 영상([영상 제목: {video_title}])을 보고 작성한 1차 브리핑 초안입니다.
하지만 영상 전체 분량에 비해 내용이 다소 축약되어 있습니다.

[1차 브리핑 초안]
{draft_text}

---

⚠️ 【심층 보강 지시】
위 1차 초안을 바탕으로, **영상을 처음부터 끝까지 다시 정밀하게 훑으며 생략되거나 1~2줄로 압축된 모든 내용을 2배 이상 풍부하게 보강한 '최종 완성본'**을 작성하십시오.
- 1차 초안의 핵심 내용은 모두 유지하되, **초반·중반·후반에 언급된 추가 논점, 구체적 차트 수치(가격/이평선/지지·저항/퍼센트), 거시경제 인과관계, 누락된 개별 종목 및 시청자 Q&A**를 빠짐없이 추가하십시오.
- 각 항목을 1줄로 끝내지 말고, **화자의 구체적 근거와 조건부 매매 시나리오**까지 상세히 풀어서 작성하십시오.
- 최종 분량은 **최소 5,500자 이상**이 되도록 아낌없이 상세하게 작성하고, 서론/인사말 없이 바로 `# 📋 [알상무 라이브] 투자 전략 초상세 브리핑 노트`부터 출력하십시오.
"""

MIN_DETAILED_CHARS = 4000


# 레거시/지원종료 모델명을 최신 현역 모델로 자동 매핑
_LEGACY_MODEL_MAP = {
    "gemini-1.5-flash": "gemini-3.8-flash",
    "gemini-1.5-pro": "gemini-3.8-flash",
    "gemini-2.0-flash": "gemini-3.8-flash",
    "gemini-2.0-flash-lite": "gemini-3.5-flash-lite",
    "gemini-2.5-flash": "gemini-3.8-flash",
    "gemini-2.5-pro": "gemini-4-argon",
    "gemini-3.6-flash": "gemini-3.8-flash",
    "gemini-3.7-flash": "gemini-3.8-flash",
}


def _get_model_candidates() -> List[str]:
    configured = (getattr(config, "GEMINI_MODEL", "") or "gemini-3.8-flash").strip()
    configured = _LEGACY_MODEL_MAP.get(configured, configured)
    candidates = [configured, "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
    return list(dict.fromkeys(m for m in candidates if m))


def _create_client() -> genai.Client:
    # 주의 1: google-genai의 HttpOptions.timeout 단위는 밀리초(ms)임! (600,000ms = 10분)
    # 주의 2: SDK 기본 재시도가 429 응답의 Retry-After 헤더(10~15분)만큼 그대로 sleep하며 멈추는 현상을 막기 위해
    #         http_status_codes=[408]로 고정하여 429/503 발생 시 0.1초 만에 다음 가용 모델로 즉시 전환!
    return genai.Client(
        api_key=config.GEMINI_API_KEY,
        http_options=types.HttpOptions(
            api_version="v1beta",
            timeout=180_000,
            retry_options=types.HttpRetryOptions(
                attempts=1,
                http_status_codes=[408],
            ),
        ),
    )


def _is_valid_briefing_output(text: str) -> bool:
    if not text or len(text.strip()) < 300:
        return False
    lower = text[:300].lower()
    refusal_markers = [
        "cannot access",
        "unable to access",
        "unable to view",
        "영상을 확인할 수 없",
        "영상을 불러올 수 없",
        "오디오가 제공되지 않",
    ]
    return not any(marker in lower for marker in refusal_markers)


def _is_transient_error(err_msg: str) -> bool:
    low = err_msg.lower()
    return any(
        token in low
        for token in (
            "503",
            "500",
            "502",
            "504",
            "429",
            "too many requests",
            "resource_exhausted",
            "quota",
            "unavailable",
            "service_unavailable",
            "high demand",
            "overloaded",
            "disconnected",
            "timed out",
            "timeout",
            "connection reset",
        )
    )


def _call_interaction_unary(
    client: genai.Client,
    model_name: str,
    input_items: List[Dict[str, Any]],
) -> str:
    """
    Interactions API 단일(Unary) 호출.
    - SSE 스트리밍 중 서버 503 발생 시 빈 응답(0자)으로 잘못 종료되는 현상을 원천 방지합니다.
    - automatic_continuation=True로 장문 브리핑도 끊김 없이 완성합니다.
    """
    thinking_level = "medium" if "argon" in model_name else "low"
    gen_config = {
        "thinking_level": thinking_level,
        "max_output_tokens": 32768,
    }

    inter = client.interactions.create(
        model=model_name,
        input=input_items,
        generation_config=gen_config,
        store=False,
        automatic_continuation=True,
        timeout=180.0,
    )

    status = getattr(inter, "status", "")
    if status == "failed":
        raise RuntimeError(f"Interaction failed: {getattr(inter, 'error', inter)}")

    # 모든 model_output 스텝의 텍스트를 순서대로 병합 (연속 디코딩 포함)
    extracted: List[str] = []
    for step in getattr(inter, "steps", None) or []:
        if getattr(step, "type", "") == "model_output":
            for item in getattr(step, "content", None) or []:
                if getattr(item, "type", "") == "text" and getattr(item, "text", None):
                    extracted.append(item.text)

    if extracted:
        return "".join(extracted).strip()

    return (getattr(inter, "output_text", None) or "").strip()


def _call_generate_content_fallback(
    client: genai.Client,
    model_name: str,
    contents: List[Any],
) -> str:
    """Interactions 엔드포인트 일시 장애 대비용 generate_content 백업."""
    resp = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            max_output_tokens=32768,
        ),
    )
    return (getattr(resp, "text", None) or "").strip()


def analyze_youtube_url_with_gemini(video_url: str, video_title: str) -> Optional[str]:
    """
    [1차 주력 엔진] yt-dlp 다운로드 없이 공개 YouTube URL을 Gemini 서버로 직접 전달하여 분석합니다.
    - 구글 내부 백엔드에서 YouTube 스트림(전체 음성 + 화면)을 직접 처리하므로
      GitHub Actions 데이터센터 IP의 'Sign in to confirm you're not a bot' 차단을 100% 우회합니다.
    - 쿠키(YOUTUBE_COOKIES)가 전혀 필요 없으며, 계정 정지나 쿠키 만료 위험이 없습니다.
    """
    if not config.GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY가 설정되지 않았습니다.")
        return None

    watch_url = monitor.canonical_watch_url(video_url)
    prompt_with_title = f"[영상 제목: {video_title}]\n\n" + DETAILED_STRUCTURING_PROMPT
    client = _create_client()
    models = _get_model_candidates()

    # 장시간(1~3시간) 방송도 1M 토큰 한도 내에서 고속 처리되도록 저해상도 + 0.2 FPS(5초당 1프레임, 오디오는 100% 원본) 우선 적용
    video_input_variants = [
        {
            "type": "video",
            "uri": watch_url,
            "resolution": "low",
            "processing": {"type": "static", "fps": 0.2},
        },
        {
            "type": "video",
            "uri": watch_url,
            "resolution": "low",
        },
    ]

    for m_name in models:
        for v_idx, video_block in enumerate(video_input_variants):
            try:
                logger.info(
                    f"[Gemini 직접 YouTube 분석] 모델={m_name}: {watch_url}"
                )
                report_text = _call_interaction_unary(
                    client=client,
                    model_name=m_name,
                    input_items=[
                        video_block,
                        {"type": "text", "text": prompt_with_title},
                    ],
                )
                if _is_valid_briefing_output(report_text):
                    logger.info(f"Gemini 직접 YouTube URL 분석 1차 성공! (모델={m_name}, {len(report_text):,}자)")
                    if len(report_text) < MIN_DETAILED_CHARS:
                        logger.info(
                            f"응답 분량({len(report_text):,}자)이 기준({MIN_DETAILED_CHARS:,}자) 미만 -> 2차 심층 보강 실행..."
                        )
                        try:
                            exp_prompt = EXPANSION_PROMPT_TEMPLATE.format(
                                video_title=video_title,
                                draft_text=report_text,
                            )
                            expanded = _call_interaction_unary(
                                client=client,
                                model_name=m_name,
                                input_items=[
                                    video_block,
                                    {"type": "text", "text": exp_prompt},
                                ],
                            )
                            if _is_valid_briefing_output(expanded) and len(expanded) > len(report_text):
                                logger.info(
                                    f"2차 심층 보강 완료! ({len(report_text):,}자 -> {len(expanded):,}자)"
                                )
                                return expanded
                        except Exception as exp_err:
                            logger.warning(f"2차 심층 보강 실패(1차 결과 사용): {exp_err}")
                    return report_text
                else:
                    logger.warning(f"응답 길이가 너무 짧거나 유효하지 않습니다 ({len(report_text)}자).")
                    break
            except Exception as err:
                err_msg = str(err)
                logger.warning(f"Interactions YouTube URL 호출 오류 ({m_name}): {err_msg}")

                # 첫 번째 비디오 옵션(fps 지정) 스키마 비호환 시 즉시 두 번째 기본 옵션 시도
                if v_idx == 0 and ("400" in err_msg or "invalid_argument" in err_msg.lower()) and "processing" in err_msg.lower():
                    continue

                # 영상 자체가 아직 비공개/변환중이거나 인제스트 불가한 경우 오디오 다운로드 폴백으로 즉시 전환
                if any(
                    k in err_msg.lower()
                    for k in (
                        "permission",
                        "private",
                        "failed to fetch",
                        "video not found",
                        "unable to fetch",
                        "no supported video format",
                        "cannot be processed",
                    )
                ):
                    logger.info("YouTube URL 직접 인제스트 불가 상태 감지 -> 오디오 다운로드 폴백으로 전환합니다.")
                    return None

                # 서버 과부하(503 등)는 SDK 내부에서 이미 재시도했으므로 즉시 다음 가용 모델(예: gemini-3.5-flash-lite)로 전환
                if _is_transient_error(err_msg):
                    logger.info(f"{m_name} 트래픽 혼잡 지속 -> 다음 예비 모델로 즉시 전환합니다.")
                    break

                # 기타 오류 시 generateContent 백업 1회 점검 후 다음 모델로 이동
                try:
                    part = types.Part(
                        file_data=types.FileData(file_uri=watch_url, mime_type="video/mp4"),
                        video_metadata=types.VideoMetadata(fps=0.2),
                    )
                    backup_text = _call_generate_content_fallback(
                        client=client,
                        model_name=m_name,
                        contents=[part, prompt_with_title],
                    )
                    if _is_valid_briefing_output(backup_text):
                        logger.info(f"generateContent 백업으로 YouTube URL 분석 성공! ({len(backup_text):,}자)")
                        return backup_text
                except Exception as backup_err:
                    logger.warning(f"generateContent YouTube URL 백업 오류 ({m_name}): {backup_err}")
                break

    return None


def analyze_audio_with_gemini(audio_path: Path, video_title: str) -> Optional[str]:
    """
    [2차 폴백 엔진] 로컬에 다운로드된 오디오/미디어 파일을 Gemini Files API에 업로드하여 분석합니다.
    """
    if not config.GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY가 설정되지 않았습니다. .env 또는 GitHub Secrets를 확인하세요.")
        return None

    client = _create_client()
    uploaded_file = None

    try:
        logger.info(f"Gemini Files API에 미디어 파일 업로드 시작: {audio_path.name}")
        uploaded_file = client.files.upload(file=str(audio_path))
        logger.info(f"파일 업로드 완료 (ID: {uploaded_file.name}, MIME: {uploaded_file.mime_type}). 활성화 대기 중...")

        wait_started = time.time()
        while uploaded_file.state.name == "PROCESSING":
            if time.time() - wait_started > 240:
                logger.error("Gemini 파일 인덱싱 대기 시간(240초) 초과")
                return None
            time.sleep(3)
            uploaded_file = client.files.get(name=uploaded_file.name)

        if uploaded_file.state.name == "FAILED":
            logger.error("Gemini 파일 서버 처리 실패 (state=FAILED)")
            return None

        mime_type = (getattr(uploaded_file, "mime_type", None) or "audio/mp4").lower()
        file_uri = uploaded_file.uri

        if mime_type.startswith("video/"):
            media_block: Dict[str, Any] = {
                "type": "video",
                "uri": file_uri,
                "mime_type": mime_type,
                "resolution": "low",
                "processing": {"type": "static", "fps": 0.2},
            }
        else:
            media_block = {
                "type": "audio",
                "uri": file_uri,
                "mime_type": mime_type,
            }

        prompt_with_title = f"[영상 제목: {video_title}]\n\n" + DETAILED_STRUCTURING_PROMPT
        models = _get_model_candidates()

        for m_name in models:
            try:
                logger.info(f"[Gemini 파일 분석] 모델={m_name}...")
                report_text = _call_interaction_unary(
                    client=client,
                    model_name=m_name,
                    input_items=[
                        media_block,
                        {"type": "text", "text": prompt_with_title},
                    ],
                )
                if _is_valid_briefing_output(report_text):
                    logger.info(f"모델 {m_name} 파일 분석 성공 ({len(report_text):,}자)!")
                    return report_text
            except Exception as m_err:
                err_msg = str(m_err)
                logger.warning(f"모델 {m_name} 파일 분석 오류: {err_msg}")
                if _is_transient_error(err_msg):
                    logger.info(f"{m_name} 한도 초과(429) 또는 혼잡(503) -> 다음 예비 모델로 즉시 전환합니다.")
                    continue
                try:
                    backup_text = _call_generate_content_fallback(
                        client=client,
                        model_name=m_name,
                        contents=[uploaded_file, prompt_with_title],
                    )
                    if _is_valid_briefing_output(backup_text):
                        logger.info(f"generateContent 백업 파일 분석 성공 ({len(backup_text):,}자)!")
                        return backup_text
                except Exception as b_err:
                    logger.warning(f"generateContent 파일 백업 오류 ({m_name}): {b_err}")

        logger.error("모든 Gemini 모델 후보에서 미디어 분석에 실패했습니다.")
        return None

    except Exception as e:
        logger.error(f"Gemini 미디어 업로드/분석 중 예외 발생: {e}")
        return None
    finally:
        if uploaded_file:
            try:
                client.files.delete(name=uploaded_file.name)
                logger.info(f"Gemini 원격 임시 파일 삭제 완료: {uploaded_file.name}")
            except Exception as e:
                logger.warning(f"원격 임시 파일 삭제 실패: {e}")
