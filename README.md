# 📈 유튜브 알상무 라이브 자동 브리핑 봇

유튜브 채널 **알상무(@rsangmoo)**의 아침 장전 라이브 및 저녁 장마감 라이브가 종료되었을 때,  
**단순 요약이 아닌 트레이더 수준의 '구조화된 상세 투자 브리핑 노트(Structured Minutes)'**를 생성하여 텔레그램으로 전송해 주는 자동화 시스템입니다.

---

## 🌟 주요 특징

1. **클라우드(GitHub Actions) 봇 차단(`Sign in to confirm you're not a bot`) 100% 원천 우회**
   - `yt-dlp`로 영상을 다운로드하지 않고 **Google Gemini 서버가 직접 공개 YouTube 스트림(음성 + 화면)을 인제스트**하여 분석하므로, 데이터센터 IP 차단 및 쿠키 만료 문제가 발생하지 않습니다.
   - 영상 제목 추출 또한 공식 **YouTube oEmbed API** 및 무쿠키 `flat-playlist` / `ytInitialData` 다중 엔진을 사용합니다.
   - 만약 라이브 종료 직후 VOD 전환 구간 등 특수 상황에서는 검증된 다중 클라이언트 오디오 다운로드(2차 폴백)가 자동 작동합니다.
2. **요약(TL;DR)이 아닌 '상세 정리'**
   - 방송에서 언급된 모든 개별 종목, 매크로 지표, 섹터 수급 동향, 매매 뉘앙스(매수/관망/비중축소/손절가)를 빠짐없이 체계적으로 정리합니다.
3. **워터마크(Watermark) 기반 중복/과거 발송 방지**
   - 이미 처리된 최신 방송보다 오래된 과거 영상은 자동으로 스킵하여 과거 방송이 중복 발송되지 않습니다.
4. **텔레그램 긴 글 안전 분할 전송 & 자동 아카이빙**
   - 텔레그램 글자 수 제한을 고려해 문단 단위로 안전하게 나누어 전송하며, `reports/` 폴더에 마크다운 파일로 영구 보관됩니다.

---

## ☁️ GitHub Actions 무인 자동화 설정 (필수 체크리스트)

GitHub 레포지토리의 **Settings → Secrets and variables → Actions → New repository secret**에서 아래 **3가지 시크릿**이 모두 등록되어 있는지 반드시 확인하세요:

| Secret 이름 | 필수 여부 | 설명 |
|---|---|---|
| `GEMINI_API_KEY` | **필수** | Google AI Studio API 키 |
| `TELEGRAM_BOT_TOKEN` | **필수** | `@BotFather`에서 발급받은 텔레그램 봇 토큰 |
| `TELEGRAM_CHAT_ID` | **필수** | 브리핑을 받을 내 텔레그램 숫자 Chat ID |
| `GEMINI_MODEL` | 선택 | 기본값 `gemini-3.8-flash` (유료 API 키에서 최고 성능 원할 시 `gemini-4-argon` 지정 가능) |
| `YOUTUBE_COOKIES` | 선택 | **기본적으로 필요 없음** (2차 오디오 다운로드 폴백 시에만 보조로 활용) |

---

## 💻 로컬 PC 실행 방법

### 1. 패키지 설치
```powershell
cd "<path-to-alsangmu-live-bot>"
.venv\Scripts\python.exe -m pip install -U -r requirements.txt
```

### 2. 환경 변수 설정 (`.env`)
`.env.example`을 참고하여 `.env` 파일에 `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`를 입력합니다.

### 3. 원클릭 배치 파일 또는 CLI 실행
- `[1]과거영상_제외_초기화.bat` (`python main.py --init`)
- `[2]실시간_모니터링_시작.bat` (`python main.py --watch`)
- `[3]특정영상_직접분석.bat` (`python main.py --url "https://www.youtube.com/watch?v=..."`)
- `[4]1회_즉시점검.bat` (`python main.py --once`)
- 테스트 검증(텔레그램 미발송): `python main.py --url "URL" --dry-run`
