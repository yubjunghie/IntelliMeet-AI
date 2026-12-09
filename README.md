# IntelliMeet AI

회의 녹음(또는 음성 파일)과 참고자료(PDF·문서·웹페이지)를 함께 넣으면,
AI가 회의 목적에 맞는 **요약 리포트 · 전체 대화록 · 마인드맵**을 만들고
**Word / Markdown / HTML(인쇄용 PDF) / 대화록 TXT**로 내려받게 해 주는 Streamlit 웹앱입니다.

## 주요 기능

| 기능 | 설명 |
|---|---|
| 🎯 업종/상황별 원클릭 프리셋 | 일반 회의 / 과제평가·심사 / 영업·클라이언트 미팅 / 강의·세미나 요약 — 유형을 고르면 보고서 목차와 프롬프트가 그 목적에 맞게 바뀕니다. |
| 👥 화자(사람) 구분 | 여러 사람이 대화하는 회의를 화자별로 나눠 `**[화자 1]**`, `**[화자 2]**` 처럼 대화록을 정리합니다. 참석자 이름(예: 김팀장, 박대리)을 넣으면 처음부터 그 이름으로 표시하고, 분석 후에도 '화자 이름 바꾸기'로 바꾸면 요약·대화록·내보내기 파일에 모두 반영됩니다. |
| ⚡ 10초 팔로업 메시지 | 분석이 끝나면 핵심 결정사항 + 담당자별 할 일만 뽑아 공유용 텍스트를 바로 만들어 줍니다. 복사해서 메신저·메일에 붙여 넣으면 됩니다. |
| 📄 참고자료 + 녹음 동시 분석 | 참고 문서(여러 개)와 웹페이지를 함께 넣으면 전문용어·약어·고유명사를 참고자료 기준으로 바로잡고, 수치·일정이 어긋날 때 '불일치'로 표시합니다. |
| 🧩 3탭 결과 화면 | 요약 노트 / 전체 대화록 / 마인드맵(Mermaid) |
| 💾 내보내기 | Word(.docx, 표 포함) · Markdown · HTML(브라우저 인쇄로 PDF) · 대화록 TXT · mailto 공유 |
| ☁️ Google Drive 백업(선택) | 서비스 계정을 연결하면 회의록과 녹음 파일을 지정 폴더에 백업합니다. |
| 🔄 2차 가공 | "주간보고 형식으로 다시 정리해 줘" 같은 지시로 문서를 재구성합니다. |

## 화자 구분 사용법

1. 3단계 **회의 정보 · 참석자 · 참고자료** 에서 `화자별로 나눠서 대화록 만들기`가 켜져 있는지 확인합니다(기본값 켜짐).
2. 참석자 이름을 알면 `김팀장, 박대리, 이과장`처럼 쉼표로 넣습니다. 모르면 비워 두면 `화자 1`, `화자 2` 가 붙습니다.
3. 분석이 끝나면 결과 위의 **👥 화자 이름 바꾸기** 에서 `화자 1` → `김팀장` 처럼 바꿉니다. 바꿈 이름은 요약·대화록·팔로업 메시지와 Word / Markdown / HTML / TXT 내보내기에 모두 반영됩니다.

## 설치

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 설정

`.env` 파일(로컬) 또는 `.streamlit/secrets.toml`(배포)에 아래 값을 넣습니다.

```toml
GEMINI_API_KEY = "발급받은 키"
password = "접속 비밀번호"          # 비워 두면 로그인 화면 없이 열립니다
model_name = "gemini-2.5-pro"       # 사용할 Gemini 모델

# 화이트라벨(선택) — 배포하는 사람/브랜드에 맞게 바꾸세요
brand_name = "IntelliMeet AI"
brand_tagline = "스마트한 비즈니스를 위한 AI 회의록 작성 솔루션"
contact_text = ""                   # 예: "문의: help@example.com" (비우면 표시 안 함)

# Google Drive 백업(선택)
# drive_folder_id = "구글드라이브 폴더 ID"
# [gcp_service_account]
# type = "service_account"
# project_id = "..."
# ...
```

## 실행

```bash
streamlit run app.py
```

## 배포 (Streamlit Community Cloud)

1. 이 저장소를 GitHub에 올립니다.
2. share.streamlit.io 에서 `app.py` 를 선택해 배포합니다.
3. 앱 설정 > Secrets 에 위 `secrets.toml` 내용을 붙여 넣습니다.

## 폴더 구성

```
app.py                  # 화면(Streamlit UI)
intellimeet_core.py     # 프롬프트·파싱·내보내기·화자 구분·팔로업 생성 (UI 비의존 핵심 로직)
tests/test_core.py      # 핵심 로직 단위 테스트 (더미 데이터로 docx/html/화자 치환 검증)
tests/test_app.py       # 화면 테스트 (Streamlit AppTest: 렌더·화자 이름 치환)
requirements.txt
```

## 테스트

```bash
python -m py_compile app.py intellimeet_core.py
python -m unittest discover -s tests -v
```

## 사용 시 참고

- 음성 인식·요약 품질은 녹음 상태와 발음에 따라 달라집니다. 결과는 사람이 한 번 검토하는 것을 전제로 합니다.
- 화자 구분은 AI가 목소리 톤·말투·호칭과 발화 맥락을 바탕으로 표기하는 방식입니다(별도 화자분리 엔진 미사용). 발화가 겹치거나 녹음 상태가 나쁘면 화자가 바뀌어 표기될 수 있으므로, 결과 화면의 '화자 이름 바꾸기'로 바로잡아 쓰세요.
- 음성과 참고자료는 요약을 위해 Google Gemini API로 전송됩니다. 민감 자료는 마스킹 후 사용하세요.
- 1시간이 넘는 긴 녹음은 처리 시간과 API 사용료가 커질 수 있습니다. 30~60분 단위를 권장합니다.
