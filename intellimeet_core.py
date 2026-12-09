"""IntelliMeet AI - 회의록 생성/내보내기 핵심 로직.

Streamlit 에 의존하지 않는 순수 함수 모음입니다.
- 업종/상황별 프리셋과 프롬프트 생성
- 다자 회의 화자(사람) 구분: 참석자 이름 반영, 화자 라벨 탐지·이름 치환
- AI 출력 3분할(요약/대화록/마인드맵) 파싱
- Word(.docx) / HTML(인쇄용) / Markdown / TXT / mailto 내보내기
- 회의 직후 10초 팔로업 메시지 생성
"""

from __future__ import annotations

import io
import re
import urllib.parse
from datetime import date, datetime
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import markdown as md_lib
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

SECTION_DIVIDER = "<!-- SECTION_DIVIDER -->"
DEFAULT_EVENT_TYPE = "회의록"
DEFAULT_PRESET = "general"

# ---------------------------------------------------------------------------
# 1. 업종/상황별 원클릭 프리셋
# ---------------------------------------------------------------------------

PRESETS: Dict[str, Dict[str, str]] = {
    "general": {
        "label": "일반 회의",
        "icon": "🗂️",
        "description": "주간·정기·실무 회의",
        "focus": "누가 무엇을 말했고 무엇이 결정되었는지를 5분 안에 파악할 수 있는 실무 회의록",
        "outline": """### 🌟 1. 한 줄 핵심 요약 (TL;DR)
(전체 회의의 가장 중요한 결론을 2~3줄로 매우 간결하게)

### ⏱️ 2. 시간대별/주제별 주요 논의 흐름 (Timeline Summary)
(안건이 넘어가는 지점을 포착해 '어떤 주제로 무슨 이야기가 오갔는지' 흐름대로 정리)
- **도입부:** ...
- **주요 논의 1:** ...
- **주요 논의 2:** ...
- **마무리:** ...

### 👥 3. 참석자(화자)별 주요 의견
- **화자 1:** ...
- **화자 2:** ...

### ✅ 4. 결정 사항 및 할 일 (Action Items)
| 담당자 | 할 일 | 기한/비고 |
|---|---|---|
| ... | ... | ... |""",
    },
    "evaluation": {
        "label": "과제평가·심사",
        "icon": "📊",
        "description": "평가위원회·심사·발표 평가",
        "focus": "평가 항목별로 발표 내용과 위원 의견을 나란히 남겨, 심사 결과와 보완 요청을 그대로 문서화할 수 있는 평가록",
        "outline": """### 🎯 1. 심사 개요
(심사 대상 과제명·발표자·심사 취지·평가 항목 구성)

### 🌟 2. 발표 핵심 요약 (TL;DR)
(발표의 목표·핵심 주장·기대효과를 2~3줄로)

### 🧾 3. 평가 항목별 평가 의견
(발표 내용과 위원 의견을 항목별로 대응시켜 표로 정리. 항목명은 평가 기준을 따르고, 확인된 근거만 적기)
| 평가 항목 | 발표 내용 요약 | 평가 의견 (강점 / 보완) |
|---|---|---|
| ... | ... | ... |

### ❓ 4. 질의응답 정리
- **질문(위원):** ... → **답변(발표자):** ...

### ⚖️ 5. 종합 의견 및 판정 참고 사항
(합의된 판정·등급이 있으면 그대로, 없으면 위원별 종합 의견과 쟁점을 구분해 정리. 점수는 언급된 경우에만 기록)

### ✅ 6. 후속 조치 (보완 요청 사항)
| 담당자 | 할 일 | 기한/비고 |
|---|---|---|
| ... | ... | ... |""",
    },
    "sales": {
        "label": "영업·클라이언트 미팅",
        "icon": "🤝",
        "description": "고객사·제안·상담 미팅",
        "focus": "고객이 원하는 것과 다음에 무엇을 해야 하는지가 한눈에 보이는 영업 미팅 기록",
        "outline": """### 🌟 1. 한 줄 핵심 요약 (TL;DR)
(이 미팅에서 가장 중요한 결과를 2~3줄로)

### 🧭 2. 고객 상황·요구사항 (Pain Point)
(고객이 말한 문제·불만·바라는 점을 고객의 표현 그대로 정리)
- ...

### 💬 3. 논의 흐름 (시간대별)
- **도입:** ...
- **주요 논의:** ...
- **마무리:** ...

### 💰 4. 예산·일정·의사결정 신호
(예산 규모, 도입 시기, 결정권자·결재선, 비교 검토 중인 대안 등 언급된 사실만)

### 🥊 5. 경쟁사·대안 언급
(경쟁 제품·타사·내부 대안이 나왔다면 무엇을 어떤 맥락에서 언급했는지)

### ✅ 6. 합의 사항 및 다음 단계
| 담당자 | 할 일 | 기한/비고 |
|---|---|---|
| ... | ... | ... |

### ⚠️ 7. 리스크 및 미해결 질문
- ...""",
    },
    "lecture": {
        "label": "강의·세미나 요약",
        "icon": "🎓",
        "description": "강의·세미나·교육 정리",
        "focus": "듣고 나서 다시 읽지 않아도 되는 강의 노트: 개념·근거·적용 포인트까지 남기는 요약",
        "outline": """### 🌟 1. 강의 한 줄 요약
(강의의 주제와 핵심 메시지를 2~3줄로)

### 🧠 2. 핵심 개념·주장 5가지
1. **개념/주장:** 설명 ...

### 🗂️ 3. 흐름별 내용 정리
- **도입:** ...
- **본론:** ...
- **마무리:** ...

### 📊 4. 근거·사례·데이터
(강의에서 제시된 사례·수치·연구·인용을 수치 그대로)

### 💡 5. 실무 적용 포인트
(우리 업무에 바로 적용할 수 있는 것 / 적용 전에 확인할 것)

### ✅ 6. 배운 점 → 적용 과제
| 담당자 | 할 일 | 기한/비고 |
|---|---|---|
| ... | ... | ... |

### ❓ 7. 질의응답 요약
- **질문:** ... → **답변:** ...""",
    },
}

PRESET_ORDER = list(PRESETS.keys())


def preset_options() -> List[Tuple[str, str]]:
    """[(key, '아이콘 라벨'), ...] - UI 선택지용."""
    return [(k, f"{PRESETS[k]['icon']} {PRESETS[k]['label']}") for k in PRESET_ORDER]


def get_preset(key: Optional[str]) -> Dict[str, str]:
    return PRESETS.get(key or DEFAULT_PRESET, PRESETS[DEFAULT_PRESET])


def preset_label(key: Optional[str]) -> str:
    return get_preset(key)["label"]


def default_event_title(today: Optional[date] = None, preset_key: str = DEFAULT_PRESET) -> str:
    d = today or date.today()
    return f"{d.strftime('%Y년 %m월 %d일')} {preset_label(preset_key)}"


# ---------------------------------------------------------------------------
# 2. 프롬프트 생성
# ---------------------------------------------------------------------------


def build_analysis_prompt(
    *,
    event_title: str,
    event_date,
    event_time,
    event_lang: str = "한국어",
    preset_key: str = DEFAULT_PRESET,
    context_names: Sequence[str] = (),
    reference_url: str = "",
    speaker_names: Sequence[str] = (),
    diarize: bool = True,
) -> str:
    """녹음 + 참고자료 동시 분석용 프롬프트.

    speaker_names: 참석자 이름(선택). 비우면 '화자 1', '화자 2' 로 자동 구분.
    diarize: False 면 화자 라벨 없이 시간 순서대로만 정리.
    """
    preset = get_preset(preset_key)
    context_names = [n for n in (context_names or []) if n]
    has_context = bool(context_names or reference_url)
    names = [sanitize_speaker_name(n) for n in (speaker_names or [])]
    names = [n for n in names if n]

    lines: List[str] = []
    lines.append(
        "당신은 최고 수준의 AI 회의록 분석 비서입니다. 첨부된 오디오 파일을 깊이 있게 분석하여, "
        f"'{preset['label']}' 용도에 최적화된 스마트하고 체계적인 회의록을 작성해 주세요."
    )
    lines.append(f"행사의 제목은 '{event_title}'이며, 일시는 {event_date} {event_time} 입니다.")
    lines.append("")
    lines.append(f"**[이 리포트의 목적]** {preset['focus']}.")
    lines.append("")
    lines.append("**[핵심 지시사항]**")
    lines.append(
        "1. 오디오 내용을 바탕으로 이 행사의 성격(예: 회의, 세미나, 교육, 인터뷰, 심사 등)을 스스로 판단하여 "
        "'행사 유형'을 한 단어로 정하고, 제목 첫 줄의 대괄호 안에 넣어 주세요."
    )
    lines.append(
        f"2. 아래에 제시한 '{preset['label']}' 목차를 그대로 사용하되, 각 항목의 내용은 오디오에서 확인된 사실만으로 채워 주세요. "
        "확인되지 않은 내용은 '확인 필요'로 표시하고 추측으로 채우지 마세요."
    )
    lines.append(
        "3. 주요 화자(참석자, 강의자 등)의 역할이나 이름을 추론할 수 있다면 대화록과 요약에 자연스럽게 반영해 주세요."
    )
    lines.append(
        "4. 숫자(금액·일정·수량·비율)와 고유명사는 들린 그대로 정확히 적고, 불확실하면 (불확실) 표시를 붙여 주세요."
    )

    lines.append("")
    if diarize:
        lines.append("**[화자(사람) 구분 — 다자 회의 필수]**")
        lines.append(
            "이 녹음은 여러 사람이 대화합니다. 목소리 톤·말투·호칭·발언 맥락을 근거로 같은 사람의 발언을 "
            "끝까지 일관되게 묶어 화자를 구분하세요. 한 사람을 두 명으로 나누거나, 두 사람을 한 명으로 합치지 마세요."
        )
        if names:
            lines.append(f"- 참석자로 제공된 이름: {', '.join(names)}")
            lines.append(
                "- 발언 내용·호칭으로 대응이 분명한 화자는 위 이름을 그대로 쓰고, 확실하지 않은 화자는 "
                "'화자 N'처럼 번호로 남기세요. 근거 없이 이름을 추정해 붙이지 마세요."
            )
            example_a = f"[{names[0]}]"
            example_b = f"[{names[1]}]" if len(names) > 1 else "[화자 2]"
        else:
            lines.append(
                "- 참석자 이름을 알 수 없으면 처음 등장한 순서대로 '화자 1', '화자 2'처럼 번호를 붙여 구분하세요."
            )
            example_a, example_b = "[화자 1]", "[화자 2]"
        lines.append(
            "- 대화록은 줄 맨 앞에 `**[화자 1]**` 형태의 굵은 대괄호 라벨을 두고, 화자가 바뀔 때마다 새 줄로 나누세요. "
            "같은 사람의 연속 발언은 한 줄로 이어도 됩니다."
        )
        lines.append(
            "- 요약 노트의 '참석자(화자)별 주요 의견'과 '할 일' 표에서도 같은 라벨(이름)을 써서 "
            "누가 어떤 의견을 냈고 누구의 일인지 구분되게 하세요."
        )
        lines.append(f"- 표기 예: **{example_a}** 발언 내용 / **{example_b}** 발언 내용")
    else:
        lines.append("**[화자 구분 없음]**")
        lines.append(
            "이번에는 화자를 나누지 않습니다. 대화록은 시간 순서대로 이어서 작성하고 발화자 라벨을 붙이지 마세요. "
            "다만 요약의 '주요 의견'과 '할 일' 표에는 확인된 역할·이름이 있으면 그대로 적어 주세요."
        )

    if has_context:
        refs = ", ".join(context_names) if context_names else "첨부된 웹페이지"
        lines.append("")
        lines.append(
            "**[참고자료 동시 분석 - 가장 중요한 차별 기능]** "
            f"오디오와 함께 참고자료({refs})가 첨부되었습니다. 두 자료를 동시에 대조하며 분석하세요."
        )
        lines.append(
            "- 참고자료에만 있는 용어·약어·제품명·조직명은 그 정의를 빌려 표기를 통일하고, 발음이 뭉개진 단어를 참고자료 기준으로 바로잡으세요."
        )
        lines.append(
            "- 참고자료의 표·수치·일정과 발언이 어긋나면, 발언 내용을 적되 '참고자료와 불일치'로 표시해 주세요."
        )
        lines.append(
            "- 요약 마지막에 '참고자료 대조 결과' 항목을 두고, 참고자료 덕분에 정확히 잡은 용어 3~5개를 적어 주세요."
        )
    else:
        lines.append("")
        lines.append(
            "**[참고자료]** 이번에는 참고자료가 없습니다. 발음이 불확실한 용어는 (추정) 표시를 붙여 주세요."
        )

    if "영어" in (event_lang or ""):
        lines.append("")
        lines.append(
            "**[중요 언어 지침]** 이 회의는 주로 영어로 진행되었습니다. 모든 분석 결과와 대화록은 먼저 '영어(English)' 원문으로 상세히 작성하고, "
            "각 항목 바로 아래에 '한국어 번역(Korean Translation)'을 병기해 주세요."
        )

    lines.append("")
    lines.append("**[작성 규칙 및 출력 형식]**")
    lines.append(
        f"아래 지정된 [구분선] `{SECTION_DIVIDER}` 을 사용하여 텍스트를 정확히 3개의 파트로 나누어 출력해 주세요. "
        "이 구분선은 화면에서 탭(Tab)으로 나누어 보여주기 위해 필수적입니다. 아래 마크다운 구조를 엄격하게 지켜주세요."
    )
    lines.append("")
    lines.append(f"# 📝 [행사유형] {event_title} 요약 리포트")
    lines.append("")
    lines.append(f"**일시:** {event_date} {event_time}")
    attendee_hint = ", ".join(names) if names else "(AI가 파악한 주요 화자 또는 역할)"
    lines.append(f"**주요 참석자:** {attendee_hint}")
    lines.append(f"**회의 유형:** {preset['label']}")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(preset["outline"])
    lines.append("")
    lines.append(SECTION_DIVIDER)
    lines.append("")
    lines.append("### 🗣️ 화자가 구분된 전체 대화록 (Full Transcript)")
    if diarize:
        lines.append(
            "(요약하지 말고 실제 발언을 옮기세요. 화자가 바뀔 때마다 줄을 바꾸고, 줄 맨 앞에 화자 라벨을 붙이세요. "
            "말버릇·군더더기는 살짝 다듬어도 되지만 발언의 의미는 바꾸지 마세요.)"
        )
        example_a = f"[{names[0]}]" if names else "[화자 1]"
        example_b = f"[{names[1]}]" if len(names) > 1 else "[화자 2]"
        lines.append(f"**{example_a}** 안녕하세요, 회의 시작하겠습니다.")
        lines.append(f"**{example_b}** 네, 첫 번째 안건부터 보시죠...")
    else:
        lines.append("(화자 라벨 없이 시간 순서대로 이어서 작성하세요.)")
        lines.append("안녕하세요, 회의 시작하겠습니다. 네, 첫 번째 안건부터 보시죠...")
    lines.append("")
    lines.append(SECTION_DIVIDER)
    lines.append("")
    lines.append("### 🧠 회의 마인드맵 (Mind Map)")
    lines.append(
        "(회의 내용의 핵심 키워드들을 계층 구조로 정리하여 아래와 같은 Mermaid js 문법으로 출력. 반드시 ````mermaid 로 시작하고 ```` 로 끝나야 함)"
    )
    lines.append("````mermaid")
    lines.append("mindmap")
    lines.append("  root((회의 주제))")
    lines.append("    키워드1")
    lines.append("      상세1")
    lines.append("      상세2")
    lines.append("    키워드2")
    lines.append("      상세3")
    lines.append("````")
    return "\n".join(lines)


def build_refine_prompt(source_text: str, instruction: str) -> str:
    """2차 가공(다른 문서 형식으로 재구성) 프롬프트."""
    return f"""
다음은 회의록 원본 데이터입니다:

{source_text}

위 내용을 바탕으로, 다음 사용자의 추가 지시사항에 맞게 문서를 완벽하게 재구성해 주세요:
[지시사항]: "{instruction}"

전문적이고 깔끔한 비즈니스 문서 형태로 마크다운(표, 리스트 등)을 적극 활용하여 작성해 주세요.
반드시 앞서 사용한 `{SECTION_DIVIDER}` 구분선도 동일하게 유지하여 문서의 구조를 살려주세요.
""".strip()


# ---------------------------------------------------------------------------
# 2-1. 화자(사람) 구분 — 다자 회의
# ---------------------------------------------------------------------------

MAX_SPEAKERS = 12

# '화자 1', '발언자 2', 'Speaker 3' / '참석자 A', '화자 B' 를 하나로 읽어들인다.
_SPEAKER_TOKEN_RE = re.compile(
    r"(?:화자|발언자|스피커|Speaker)\s*(\d+)"
    r"|(?:참석자|화자|Speaker)\s*([A-Z])(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def sanitize_speaker_name(name: str, max_length: int = 20) -> str:
    """화자 이름으로 쓸 수 있게 정리(마크다운·표 기호 제거)."""
    cleaned = re.sub(r"[\[\]*_`<>|#\r\n\t]+", " ", str(name or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_length].strip()


def parse_speaker_names(raw) -> List[str]:
    """'김팀장, 박대리·이과장' 같은 입력을 이름 목록으로 바꾸고 중복을 뺸다."""
    if not raw:
        return []
    if isinstance(raw, (list, tuple, set)):
        parts: List[str] = [str(p) for p in raw]
    else:
        parts = re.split(r"[,，、;/|\n\r\t·•]+", str(raw))
    names: List[str] = []
    for part in parts:
        name = sanitize_speaker_name(part)
        if name and name not in names:
            names.append(name)
    return names[:MAX_SPEAKERS]


def _normalize_speaker_token(match: "re.Match") -> str:
    if match.group(1):
        return f"화자 {int(match.group(1))}"
    return f"참석자 {match.group(2).upper()}"


def _label_regex(label: str) -> Optional[re.Pattern]:
    """'화자 1' → 화자/발언자/Speaker + 1 (10을 잡지 않도록 뒤에 숫자 금지)."""
    match = _SPEAKER_TOKEN_RE.fullmatch((label or "").strip())
    if not match:
        return None
    if match.group(1):
        return re.compile(
            r"(?:화자|발언자|스피커|Speaker)\s*0*%d(?!\d)" % int(match.group(1)), re.IGNORECASE
        )
    return re.compile(
        r"(?:참석자|화자|Speaker)\s*%s(?![A-Za-z0-9])" % re.escape(match.group(2).upper()),
        re.IGNORECASE,
    )


def detect_speaker_labels(text: str, limit: int = MAX_SPEAKERS) -> List[str]:
    """텍스트에 등장한 화자 라벨을 처음 나온 순서대로 돌려준다."""
    labels: List[str] = []
    for match in _SPEAKER_TOKEN_RE.finditer(text or ""):
        label = _normalize_speaker_token(match)
        if label not in labels:
            labels.append(label)
        if len(labels) >= limit:
            break
    return labels


def has_speaker_labels(text: str) -> bool:
    return bool(detect_speaker_labels(text, limit=1))


def apply_speaker_names(text: str, mapping: Optional[Dict[str, str]] = None) -> str:
    """'화자 1' → '김팀장' 처럼 화자 라벨을 이름으로 바꿔 전체 글에 반영한다.

    대화록·요약·내보내기 텍스트에 모두 같은 함수를 쓴다.
    """
    if not text:
        return ""
    if not mapping:
        return text

    items: List[Tuple[re.Pattern, str]] = []
    for label, raw_name in mapping.items():
        target = sanitize_speaker_name(raw_name)
        if not target or not label or target == str(label).strip():
            continue
        pattern = _label_regex(str(label)) or re.compile(re.escape(str(label).strip()))
        items.append((pattern, target))

    # '화자 10' → '화자 1' 로 잘못 치환되지 않도록 긴 라벨부터 처리한다.
    items.sort(key=lambda item: -len(item[0].pattern))
    result = text
    for pattern, target in items:
        result = pattern.sub(lambda _m, value=target: value, result)
    return result


def default_speaker_mapping(
    labels: Sequence[str], names: Sequence[str] = ()
) -> Dict[str, str]:
    """탐지된 화자 라벨에 참석자 이름을 순서대로 채워 기본 매핑을 만든다."""
    pool = [sanitize_speaker_name(n) for n in (names or [])]
    pool = [n for n in pool if n]
    mapping: Dict[str, str] = {}
    index = 0
    for label in labels or []:
        if index < len(pool):
            mapping[label] = pool[index]
            index += 1
        else:
            mapping[label] = label
    return mapping


def speaker_label_summary(text: str, mapping: Optional[Dict[str, str]] = None) -> str:
    """결과 화면에 보여줄 '화자 N(이름)' 요약 문자열."""
    mapping = mapping or {}
    parts = []
    for label in detect_speaker_labels(text):
        name = sanitize_speaker_name(mapping.get(label, ""))
        parts.append(f"{label}({name})" if name and name != label else label)
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# 3. AI 출력 파싱
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
_TYPE_RE = re.compile(r"^\s*#\s*[^\[]*\[([^\]\n]{1,24})\]", re.MULTILINE)


def detect_event_type(text: str, preset_key: str = DEFAULT_PRESET) -> str:
    """AI가 첫 줄에 적은 '[행사유형]'을 뽑아낸다. 없으면 프리셋 이름으로 대체."""
    if text:
        m = _TYPE_RE.search(text)
        if m:
            candidate = m.group(1).strip()
            # 프롬프트 자리표시자가 그대로 남은 경우는 무시
            if candidate and "행사유형" not in candidate and "행사 유형" not in candidate:
                return candidate.replace("[", "").replace("]", "").strip()
    fallback = {
        "general": "회의",
        "evaluation": "평가·심사",
        "sales": "영업 미팅",
        "lecture": "강의 요약",
    }
    return fallback.get(preset_key or DEFAULT_PRESET, DEFAULT_EVENT_TYPE)


def split_sections(text: str) -> Dict[str, str]:
    """요약/대화록/마인드맵 3분할. 구분선이 없으면 제목 패턴으로 보정한다."""
    text = (text or "").strip()
    parts = [p.strip() for p in text.split(SECTION_DIVIDER)]
    if len(parts) >= 3:
        return {"summary": parts[0], "transcript": parts[1], "mindmap": parts[2], "split": "divider"}

    if len(parts) == 2:
        return {
            "summary": parts[0],
            "transcript": parts[1],
            "mindmap": "",
            "split": "partial",
        }

    # 구분선이 아예 없을 때: 대화록/마인드맵 제목 앞에서 자른다.
    summary, transcript, mindmap = text, "", ""
    m_tr = re.search(r"^#{1,4}\s*[^\n]*(대화록|Full Transcript)", text, re.MULTILINE)
    m_mm = re.search(r"^#{1,4}\s*[^\n]*(마인드맵|Mind Map)", text, re.MULTILINE)
    if m_tr:
        summary = text[: m_tr.start()].strip()
        rest_start = m_tr.start()
        if m_mm and m_mm.start() > rest_start:
            transcript = text[rest_start : m_mm.start()].strip()
            mindmap = text[m_mm.start() :].strip()
        else:
            transcript = text[rest_start:].strip()
    return {"summary": summary, "transcript": transcript, "mindmap": mindmap, "split": "heading"}


def extract_mermaid(text: str) -> str:
    m = re.search(r"```mermaid\s*\n(.*?)\n```", text or "", re.DOTALL)
    return m.group(1).strip() if m else ""


def clean_transcript(text: str) -> str:
    return (text or "").replace("```", "").strip()


# ---------------------------------------------------------------------------
# 4. 마크다운 표 파싱 (팔로업 메시지 / Word 표 변환 공용)
# ---------------------------------------------------------------------------

_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_SEP_CELL_RE = re.compile(r"^:?-{3,}:?$")


def _split_row(line: str) -> List[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [c.strip() for c in row.split("|")]


def _is_separator(cells: Sequence[str]) -> bool:
    body = [c.replace(" ", "") for c in cells if c.strip()]
    return bool(body) and all(_SEP_CELL_RE.match(c) for c in body)


def parse_tables(text: str) -> List[Dict[str, List[List[str]]]]:
    """마크다운 표를 [{header, rows}, ...] 로 반환."""
    tables: List[Dict[str, List[List[str]]]] = []
    lines = (text or "").split("\n")
    i = 0
    while i < len(lines):
        if _TABLE_ROW_RE.match(lines[i]):
            block = [lines[i]]
            j = i + 1
            while j < len(lines) and _TABLE_ROW_RE.match(lines[j]):
                block.append(lines[j])
                j += 1
            rows = [_split_row(l) for l in block]
            header, body = rows[0], []
            for r in rows[1:]:
                if _is_separator(r):
                    continue
                if not any(c.strip() for c in r):
                    continue
                body.append(r)
            if header:
                tables.append({"header": header, "rows": body})
            i = j
        else:
            i += 1
    return tables


def _section_lines(text: str, keywords: Sequence[str], limit: int = 8) -> List[str]:
    """제목에 keywords 가 들어간 섹션의 불릿/본문을 뽑는다."""
    lines = (text or "").split("\n")
    collected: List[str] = []
    inside = False
    for raw in lines:
        line = raw.rstrip()
        h = _HEADING_RE.match(line.strip())
        if h:
            inside = any(k in h.group(2) for k in keywords)
            continue
        if not inside:
            continue
        s = line.strip()
        if not s or _TABLE_ROW_RE.match(s):
            continue
        if s.startswith(("- ", "* ", "• ")):
            item = s[2:].strip()
        elif re.match(r"^\d+[.)]\s+", s):
            item = re.sub(r"^\d+[.)]\s+", "", s)
        elif s.startswith(">"):
            item = s.lstrip("> ").strip()
        else:
            continue
        item = re.sub(r"\*\*(.+?)\*\*", r"\1", item).strip()
        if item and item not in collected:
            collected.append(item)
        if len(collected) >= limit:
            break
    return collected


def _find_action_table(summary_text: str) -> List[Dict[str, str]]:
    for table in parse_tables(summary_text):
        header = [h.replace(" ", "") for h in table["header"]]
        if any("담당" in h for h in header):
            idx_owner = next((i for i, h in enumerate(header) if "담당" in h), 0)
            idx_task = next(
                (i for i, h in enumerate(header) if "할 일" in h or "할일" in h or "업무" in h or "내용" in h), None
            )
            idx_due = next((i for i, h in enumerate(header) if "기한" in h or "비고" in h or "일정" in h), None)
            out: List[Dict[str, str]] = []
            for row in table["rows"]:
                def cell(pos):
                    return row[pos].strip() if pos is not None and pos < len(row) else ""

                owner, task, due = cell(idx_owner), cell(idx_task), cell(idx_due)
                if not (owner or task):
                    continue
                if "..." in (owner + task) and len(owner + task) < 8:
                    continue
                out.append({"owner": owner or "미정", "task": task, "due": due})
            if out:
                return out
    return []


def build_followup_message(
    summary_text: str,
    event_title: str = "",
    event_date: str = "",
    preset_key: str = DEFAULT_PRESET,
    max_decisions: int = 6,
    max_actions: int = 10,
) -> str:
    """회의 직후 10초 공유용 텍스트. 핵심 결정사항 + 담당자별 할 일."""
    decisions = _section_lines(summary_text, ("결정", "합의", "후속 조치", "종합 의견"), limit=max_decisions)
    actions = _find_action_table(summary_text)
    if not decisions:
        decisions = _section_lines(summary_text, ("한 줄 핵심 요약", "TL;DR", "핵심 요약"), limit=3)

    head_title = event_title or "회의"
    lines: List[str] = []
    lines.append(f"[{head_title}] 회의 내용 공유드립니다.")
    if event_date:
        lines.append(f"일시: {event_date}")
    lines.append("")
    lines.append("안녕하세요. 아래와 같이 회의 결과 정리해 공유드립니다.")
    lines.append("")

    lines.append("■ 핵심 결정사항")
    if decisions:
        for d in decisions:
            lines.append(f"- {d}")
    else:
        lines.append("- (요약에서 결정사항을 찾지 못했습니다. 회의록 원문을 확인해 주세요.)")
    lines.append("")

    lines.append("■ 담당자별 할 일")
    if actions:
        for a in actions[:max_actions]:
            due = f" (~{a['due']})" if a["due"] and "..." not in a["due"] else ""
            task = a["task"] or "내용 확인"
            lines.append(f"- {a['owner']}: {task}{due}")
    else:
        lines.append("- (할 일 표를 찾지 못했습니다. 회의록 원문을 확인해 주세요.)")
    lines.append("")
    lines.append("전체 회의록은 첨부 파일로 함께 전달드립니다.")
    lines.append("확인 부탁드리며, 수정할 부분은 회신 부탁드립니다. 감사합니다.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 5. 파일명 / 내보내기 텍스트
# ---------------------------------------------------------------------------


def safe_filename(name: str, max_length: int = 60) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip().strip(".")
    if not cleaned:
        cleaned = "회의록"
    return cleaned[:max_length].rstrip()


def export_basename(event_date, event_title: str, suffix: str) -> str:
    return safe_filename(f"{event_date}_{event_title}_{suffix}")


def build_export_text(sections: Dict[str, str]) -> str:
    parts = [sections.get("summary", ""), sections.get("transcript", ""), sections.get("mindmap", "")]
    return "\n\n".join(p for p in parts if p).strip()


# ---------------------------------------------------------------------------
# 6. Word(.docx) 변환
# ---------------------------------------------------------------------------

_INLINE_RE = re.compile(r"(\*\*[^*\n]+\*\*|`[^`\n]+`)")


def _set_east_asian_font(style, ascii_font: str, east_asian: str) -> None:
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), ascii_font)
    rfonts.set(qn("w:hAnsi"), ascii_font)
    rfonts.set(qn("w:eastAsia"), east_asian)


def _shade(cell, hex_fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def _add_inline_runs(paragraph, text: str) -> None:
    for chunk in _INLINE_RE.split(text):
        if not chunk:
            continue
        if chunk.startswith("**") and chunk.endswith("**") and len(chunk) > 4:
            run = paragraph.add_run(chunk[2:-2])
            run.bold = True
        elif chunk.startswith("`") and chunk.endswith("`") and len(chunk) > 2:
            run = paragraph.add_run(chunk[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
        else:
            paragraph.add_run(chunk)


def _add_table(doc, header: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
    cols = max([len(header)] + [len(r) for r in rows])
    table = doc.add_table(rows=1, cols=cols)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = table.rows[0].cells
    for i in range(cols):
        cell = hdr[i]
        cell.text = ""
        p = cell.paragraphs[0]
        text = header[i] if i < len(header) else ""
        run = p.add_run(re.sub(r"\*\*(.+?)\*\*", r"\1", text))
        run.bold = True
        run.font.size = Pt(9.5)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _shade(cell, "E8EEF7")
    for row in rows:
        cells = table.add_row().cells
        for i in range(cols):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            text = row[i] if i < len(row) else ""
            _add_inline_runs(p, text)
            for r in p.runs:
                r.font.size = Pt(9.5)
    doc.add_paragraph()


def markdown_to_docx(
    text: str,
    title: str = "",
    event_type: str = DEFAULT_EVENT_TYPE,
    subtitle_lines: Optional[Iterable[str]] = None,
) -> io.BytesIO:
    """마크다운(표/목록/코드블록 포함)을 Word 문서로 변환해 BytesIO 로 반환."""
    doc = Document()

    normal = doc.styles["Normal"]
    normal.font.name = "Malgun Gothic"
    normal.font.size = Pt(10.5)
    try:
        _set_east_asian_font(normal, "Malgun Gothic", "맑은 고딕")
    except Exception:
        pass

    for section in doc.sections:
        section.top_margin = section.bottom_margin = Pt(56)
        section.left_margin = section.right_margin = Pt(56)

    lines = (text or "").replace(SECTION_DIVIDER, "").split("\n")
    title_done = bool(title)
    if title:
        doc.add_heading(f"[{event_type}] {title}", level=0)
    for extra in subtitle_lines or []:
        if extra:
            doc.add_paragraph(str(extra))

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()

        # 표 블록
        if _TABLE_ROW_RE.match(line):
            block = [line]
            j = i + 1
            while j < len(lines) and _TABLE_ROW_RE.match(lines[j]):
                block.append(lines[j].rstrip())
                j += 1
            rows = [_split_row(b) for b in block]
            header, body = rows[0], [r for r in rows[1:] if not _is_separator(r)]
            _add_table(doc, header, body)
            i = j
            continue

        # 코드 블록
        if stripped.startswith("```"):
            j = i + 1
            buf: List[str] = []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                buf.append(lines[j])
                j += 1
            p = doc.add_paragraph()
            run = p.add_run("\n".join(buf))
            run.font.name = "Consolas"
            run.font.size = Pt(8.5)
            run.font.color.rgb = RGBColor(0x44, 0x4A, 0x55)
            i = j + 1
            continue

        if not stripped or stripped in {"---", "***", "___"} or stripped.startswith("<!--"):
            i += 1
            continue

        heading = _HEADING_RE.match(stripped)
        if heading:
            level = len(heading.group(1))
            content = re.sub(r"\*\*(.+?)\*\*", r"\1", heading.group(2)).strip()
            if level == 1 and not title_done:
                doc.add_heading(content, level=0)
                title_done = True
            else:
                doc.add_heading(content, level=min(max(level - 1, 1), 4))
            i += 1
            continue

        bullet = re.match(r"^(\s*)([-*•])\s+(.*)$", line)
        if bullet:
            depth = min(len(bullet.group(1)) // 2, 2)
            style = ["List Bullet", "List Bullet 2", "List Bullet 3"][depth]
            p = doc.add_paragraph(style=style)
            _add_inline_runs(p, bullet.group(3).strip())
            i += 1
            continue

        numbered = re.match(r"^(\s*)(\d+)[.)]\s+(.*)$", line)
        if numbered:
            p = doc.add_paragraph(style="List Number")
            _add_inline_runs(p, numbered.group(3).strip())
            i += 1
            continue

        if stripped.startswith(">"):
            p = doc.add_paragraph()
            run = p.add_run(stripped.lstrip("> ").strip())
            run.italic = True
            i += 1
            continue

        p = doc.add_paragraph()
        _add_inline_runs(p, stripped)
        i += 1

    stream = io.BytesIO()
    doc.save(stream)
    stream.seek(0)
    return stream


# ---------------------------------------------------------------------------
# 7. HTML(인쇄용 PDF) / mailto
# ---------------------------------------------------------------------------

_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  @page {{ size: A4; margin: 16mm 14mm; }}
  body {{ font-family: 'Malgun Gothic', 'Apple SD Gothic Neo', 'Noto Sans KR', 'Segoe UI', sans-serif;
         line-height: 1.65; color: #1f2328; max-width: 900px; margin: 0 auto; padding: 28px 22px; font-size: 14px; }}
  h1 {{ font-size: 24px; border-bottom: 3px solid #2a5298; padding-bottom: 10px; margin: 0 0 18px; color: #1e3c72; }}
  h2 {{ font-size: 19px; margin: 28px 0 10px; padding-left: 10px; border-left: 5px solid #2a5298; color: #1e3c72; }}
  h3 {{ font-size: 16px; margin: 22px 0 8px; color: #24406f; }}
  h4 {{ font-size: 14px; margin: 18px 0 6px; }}
  p {{ margin: 8px 0; }}
  ul, ol {{ margin: 8px 0 8px 22px; }}
  li {{ margin: 4px 0; }}
  table {{ border-collapse: collapse; width: 100%; margin: 14px 0 22px; font-size: 13px; }}
  th, td {{ border: 1px solid #ccd3de; padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #e8eef7; font-weight: 700; }}
  tr:nth-child(even) td {{ background: #fafbfd; }}
  code {{ background: #f2f4f8; padding: 1px 4px; border-radius: 4px; font-size: 12.5px; }}
  pre {{ background: #f6f8fa; border: 1px solid #e1e4e8; border-radius: 6px; padding: 12px;
         overflow-x: auto; font-size: 12px; white-space: pre-wrap; }}
  blockquote {{ margin: 12px 0; padding: 8px 14px; border-left: 4px solid #b9c6dd; color: #555; }}
  hr {{ border: none; border-top: 1px solid #e1e4e8; margin: 22px 0; }}
  .brand {{ margin-top: 36px; padding-top: 12px; border-top: 1px solid #e1e4e8; color: #8a94a3; font-size: 12px; }}
  @media print {{ body {{ padding: 0; }} h2 {{ page-break-after: avoid; }} table {{ page-break-inside: auto; }} tr {{ page-break-inside: avoid; }} }}
</style>
</head>
<body>
{body}
<div class="brand">{brand}</div>
</body>
</html>"""


def build_html_document(text: str, title: str = "회의록", brand: str = "IntelliMeet AI") -> str:
    body = md_lib.markdown(
        text or "",
        extensions=["tables", "fenced_code", "sane_lists"],
        output_format="html5",
    )
    return _HTML_TEMPLATE.format(title=title, body=body, brand=brand)


MAX_MAILTO_BODY = 1600


def build_mailto(subject: str, body: str, to: str = "", max_body: int = MAX_MAILTO_BODY) -> str:
    """mailto 링크. 본문이 길면 잘라내고 안내 문구를 붙인다."""
    body = body or ""
    if len(body) > max_body:
        body = body[:max_body].rstrip() + "\n\n… (전체 내용은 내려받은 회의록 파일을 확인해 주세요)"
    q = urllib.parse.quote
    link = f"mailto:{to}?subject={q(subject or '회의록')}&body={q(body)}"
    return link.replace("\n", "")


def default_download_name(event_date, event_title: str, suffix: str, ext: str) -> str:
    return f"{export_basename(event_date, event_title, suffix)}.{ext}"
