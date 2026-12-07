# zeta-to-risu

공개된 **제타(zeta-ai.io)** 캐릭터(플롯) URL 하나에 표시되는 **공개 정보**만을 읽어 **RisuAI 및 RisuNest** 호환 포맷(`.charx`, `.png`, `.json`, Risu 네이티브 로어북)으로 변환해 주는 오픈소스 도구입니다.

외부 라이브러리 설치 없이 **Python 3.9+ 표준 라이브러리만**으로 CLI와 로컬 웹 UI를 모두 실행할 수 있습니다.

---

> [!WARNING]
> ### 저작권 준수 및 법적 책임 고지 (Copyright & Legal Responsibility Notice)
>
> 1. **저작권 준수 권장:** 캐릭터 상세 설명, 세계관, 대사, 로어북 및 이미지는 원작자의 저작물일 수 있습니다. **본인이 제작한 캐릭터의 개인 백업·플랫폼 이전, 또는 저작권법상 허용되는 범위 내에서 저작권을 준수하여 사용할 것을 강력히 권장합니다.**
> 2. **무단 재배포 금지:** 타인의 캐릭터 설정·로어북·이미지를 원작자의 허락 없이 외부 커뮤니티에 재배포하거나 상업적·영리적 목적으로 이용하지 마십시오.
> 3. **사용자 본인의 법적 책임:** 본 도구는 단순 로컬 포맷 변환 유틸리티로 제공되며, **본 도구의 사용 및 변환된 데이터의 보관·활용·배포로 인해 발생하는 모든 민·형사상 법적 책임과 서비스 이용약관 위반 책임은 전적으로 사용자 본인에게 있습니다.** 개발자 및 기여자는 사용자의 위법 행위에 대해 어떠한 책임도 지지 않습니다.
> 4. **공개 정보 한정 및 우회 불가 원칙:** 본 도구는 로그인 쿠키·인증 토큰·비공개 API 호출·기술적 보호조치(DRM/캡차/접근 통제) 우회를 일절 수행하지 않으며, `robots.txt`의 비허용 경로(`/auth/*`) 접근을 차단합니다. 일반 방문자에게 공개 페이지상 이미 노출된 정보만 단일 URL 단위로 로컬 변환하며, 제작자가 비공개로 설정한 내부 프롬프트나 비공개 캐릭터는 가져오지 않습니다.

---

## 주요 기능

- **공개 정보 자동 파싱:** 단일 공개 URL(`https://zeta-ai.io/{lang}/plots/{UUID}/profile`)에서 공개된 이름, 한 줄 소개, 공개 세계관/소개글(`about` 또는 `longDescription`), 공개 등장인물 설정, 공개 인트로(첫 메시지 / 대체 인사말), 추천 유저 페르소나, 해시태그, 연결된 공개 로어북을 추출합니다.
- **RisuAI & RisuNest 네이티브 포맷 완벽 호환:**
  - **`.charx` (권장):** `card.json`(CCv3) + `embeded://` 공개 대표 이미지 + 추가 캐릭터 이미지(`x-risu-asset`으로 등록되어 **RisuNest 에셋 갤러리**에 바로 표시, Rust `charx.rs` 경로 검증 규칙 준수)
  - **`.png`:** PNG `tEXt` 청크(`ccv3` + 하위 호환용 `chara` V2)가 삽입된 캐릭터 카드 이미지
  - **`.card.v3.json`:** Character Card V3 JSON 파일 (RisuNest 통합 드래그앤드롭 인식)
  - **`.lorebook.json`:** RisuAI & RisuNest 네이티브 로어북 포맷(`{"type": "risu", "ver": 1, "data": [...]}`) — RisuNest 드래그앤드롭 및 로어북 불러오기 직접 지원
- **네이티브 로어북 폴더 정리:** 여러 개의 제타 로어북이 연결된 경우 RisuAI/RisuNest 네이티브 폴더(`mode: "folder"`, `\uf000folder:`)로 깔끔하게 그룹화해 임포트합니다.
- **로어북 선택 및 필터링:** 연결된 로어북 중 원하는 로어북만 골라 포함하거나(웹 UI), 공유 허용 로어북만 필터링(`--shared-lorebooks-only`), 혹은 로어북 제외(`--no-lorebook`)가 가능합니다.
- **제로 의존성(Zero-dependency):** Python 3.9 이상만 있으면 추가 패키지 설치 없이 바로 실행됩니다.

---

## 빠른 시작

### 방법 1. Android 전용 앱 (`.apk`) — **RisuNest 모바일 원탭 연동**

1. [**GitHub Releases (최신 버전)**](https://github.com/2u1jun/zeta-to-risu/releases/latest)에서 **`zeta-to-risu.apk`**를 다운로드해 설치합니다. (Android 7.0 이상)
2. 제타 앱이나 크롬 브라우저에서 공개 캐릭터 **[공유] → `zeta-to-risu`**를 누르거나, 앱을 열어 URL을 붙여넣고 **[공개 정보 불러오기]**를 누릅니다.
3. 연결된 공개 로어북 선택 및 저작권 확인 체크 후 **[RisuNest 모바일로 바로 열기 (.charx 권장)]**를 누르면 RisuNest 모바일 앱(`io.github.rsyumi.risunest`)으로 바로 전송·임포트됩니다.
   * `Download/zeta-to-risu/` 폴더에 `.charx` / `.png` / `.card.v3.json` / `.lorebook.json` 직접 저장도 지원합니다.

---

### 방법 2. Windows용 GUI 프로그램 (`.exe`) — **PC 설치·명령어 불필요**

1. [**GitHub Releases (최신 버전)**](https://github.com/2u1jun/zeta-to-risu/releases/latest)에서 **`zeta-to-risu.exe`**를 다운로드합니다.
2. **`zeta-to-risu.exe`**를 더블클릭하면 바로 데스크톱 UI 창이 열립니다. (Python 설치 불필요)
3. 제타 공개 캐릭터 URL을 붙여넣고 **[공개 정보 불러오기]** → 원하는 로어북 선택 → 저작권 확인 체크 → **[.charx 저장 (RisuAI·RisuNest 권장)]** 버튼을 누르면 끝입니다.

> *(참고)* 미서명 개인 오픈소스 `.exe` 파일 특성상 Windows SmartScreen 경고가 표시될 수 있습니다. `추가 정보` → `실행`을 누르거나, 모든 빌드가 공개 로그로 검증되는 GitHub Actions 워크플로([release.yml](.github/workflows/release.yml)) 및 함께 제공되는 `.sha256` 해시를 확인하실 수 있습니다.

---

### 방법 3. 소스 코드로 실행 (Windows / macOS / Linux / Python 3.9+)

```bash
git clone https://github.com/2u1jun/zeta-to-risu.git
cd zeta-to-risu

# 데스크톱 GUI 실행
python3 zeta2risu.py --gui

# 또는 브라우저 기반 로컬 웹 UI 실행 (http://127.0.0.1:8080)
python3 zeta2risu.py --serve --port 8080

# 또는 CLI로 단일 공개 URL 변환 (.charx 생성)
python3 zeta2risu.py "https://zeta-ai.io/ko/plots/<UUID>/profile"
```

*(선택)* 패키지 설치 및 GUI 이미지 미리보기 지원(`Pillow`):
```bash
pip install ".[gui]"
zeta-to-risu-gui
```

---

## CLI 옵션 요약

| 옵션 | 설명 |
| :--- | :--- |
| `-f, --format {charx,png,json,lorebook,lorebook-v3,all}` | 출력 포맷 선택 (기본값: `charx`, `lorebook`=RisuAI/RisuNest 네이티브) |
| `-o, --output-dir PATH` | 결과 저장 폴더 (기본값: `./output`) |
| `--no-lorebook` | 연결된 로어북 제외 |
| `--shared-lorebooks-only` | 제타에서 공유 허용(`isSharingEnabled=true`)된 로어북만 포함 |
| `--flat-lorebook` | 여러 로어북을 폴더로 묶지 않고 단일 목록으로 펼침 |
| `--no-chat-profiles` | 추천 유저 페르소나(`chatProfiles`) 설명 제외 |
| `--replace-guest` | 본문 및 로어북의 `Guest` 표기를 `{{user}}`로 치환 |
| `--no-image` | 대표 이미지 다운로드 생략 |
| `--include-extra-images` | `.charx` 생성 시 등장인물 추가 공개 이미지 포함 |
| `--html-file PATH` | 네트워크 요청 없이 로컬에 저장된 공개 HTML 파일 직접 변환 |
| `--gui` | 데스크톱 GUI 창 실행 (Windows/macOS/Linux) |
| `--serve [--port PORT]` | 로컬 웹 UI 서버 실행 (`127.0.0.1`) |

---

## RisuAI / RisuNest에 불러오기

* **RisuNest (가장 쉬움):** 생성된 `.charx`, `.png`, `.card.v3.json`, `.lorebook.json` 파일을 앱 화면에 **드래그앤드롭(또는 파일 열기)** 하면 통합 임포트 분류기가 캐릭터 카드와 로어북을 자동으로 인식합니다.
* **RisuAI:**
  1. **캐릭터 카드 (`.charx`, `.png`, `.card.v3.json`):** 좌측 캐릭터 목록 하단의 **`+` (Import Character)** 버튼을 눌러 생성된 파일을 선택합니다. 연결된 로어북은 폴더별로 정리되어 `character_book`에 함께 임포트됩니다.
  2. **단독 로어북 (`.lorebook.json`):** 캐릭터 설정 → **로어북(Lorebook)** 탭에서 **불러오기(Import)**로 선택합니다.

---

## 테스트 실행

테스트 스위트는 외부 저작물을 포함하지 않는 100% 자체 합성(synthetic) 픽스처로 구성되어 있습니다.

```bash
python3 -m unittest discover -s tests -v
```

---

## 면책 및 삭제 요청 (Takedown / Disclaimer)

이 프로젝트는 제타(Scatter Lab) 또는 RisuAI와 어떠한 제휴나 공식 연관도 없는 독립 오픈소스 프로젝트입니다. 권리자 또는 플랫폼 측의 정당한 요청이 있을 경우 저장소 관리자는 검토 후 신속히 조치합니다.

## License

[MIT License](LICENSE)
