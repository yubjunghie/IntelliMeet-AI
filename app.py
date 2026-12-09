"""IntelliMeet AI - Streamlit 앱 (화이트라벨 배포판).

상업 배포용으로 정리한 버전입니다.
- 개인/회사 정보 하드코딩 없음 (브랜드·연락처는 secrets 로만 설정)
- 원클릭 프리셋 / 10초 팔로업 메시지 / 참고자료 동시 분석
"""

import hashlib
import html as html_lib
import io
import os
import tempfile
from datetime import datetime

import requests
import streamlit as st
import streamlit.components.v1 as components
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from streamlit_mic_recorder import mic_recorder

import google.generativeai as genai
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseUpload

from intellimeet_core import (
    DEFAULT_PRESET,
    apply_speaker_names,
    build_analysis_prompt,
    build_export_text,
    build_followup_message,
    build_html_document,
    build_mailto,
    build_refine_prompt,
    clean_transcript,
    default_download_name,
    default_event_title,
    default_speaker_mapping,
    detect_event_type,
    detect_speaker_labels,
    extract_mermaid,
    get_preset,
    markdown_to_docx,
    parse_speaker_names,
    preset_label,
    preset_options,
    safe_filename,
    speaker_label_summary,
    split_sections,
)

load_dotenv(override=False)


# ---------------------------------------------------------------------------
# 설정값 (모두 secrets 또는 환경변수로만 주입 - 배포판에는 값이 남지 않습니다)
# ---------------------------------------------------------------------------
def get_secret(key: str, default=None):
    try:
        value = st.secrets.get(key, default)
        return value if value is not None else default
    except Exception:
        return default


GOOGLE_API_KEY = get_secret("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY")
MODEL_NAME = get_secret("model_name") or os.getenv("GEMINI_MODEL") or "gemini-2.5-pro"
APP_PASSWORD = get_secret("password") or os.getenv("APP_PASSWORD")
BRAND_NAME = get_secret("brand_name", "IntelliMeet AI")
BRAND_TAGLINE = get_secret("brand_tagline", "스마트한 비즈니스를 위한 AI 회의록 작성 솔루션")
CONTACT_TEXT = get_secret("contact_text", "")  # 예: "문의: help@example.com" (없으면 표시 안 함)

if GOOGLE_API_KEY and GOOGLE_API_KEY != "여기에_발급받은_API_키를_입력하세요":
    genai.configure(api_key=GOOGLE_API_KEY)
    model = genai.GenerativeModel(MODEL_NAME)
else:
    model = None

st.set_page_config(page_title=f"{BRAND_NAME} · AI 회의록", page_icon="📝", layout="wide")

for key, default in (
    ("first_pass_result", None),
    ("post_process_result", None),
    ("last_audio_sig", None),
    ("audio_bytes", None),
    ("audio_ext", "webm"),
    ("run_preset", DEFAULT_PRESET),
    ("file_uploader_nonce", 0),
    ("diarize", True),
    ("speaker_names", []),
):
    if key not in st.session_state:
        st.session_state[key] = default


# ---------------------------------------------------------------------------
# 로그인 게이트 (secrets 에 password 가 없으면 게이트를 건너뜁니다 - KeyError 방지)
# ---------------------------------------------------------------------------
def check_password() -> bool:
    if not APP_PASSWORD:
        return True

    def password_entered():
        entered = str(st.session_state.get("password", ""))
        if hmac_compare(entered, str(APP_PASSWORD)):
            st.session_state["password_correct"] = True
            st.session_state.pop("password", None)
        else:
            st.session_state["password_correct"] = False

    if st.session_state.get("password_correct", False):
        return True

    st.title("🔒 로그인")
    st.text_input("프로그램 접속 비밀번호를 입력하세요:", type="password", on_change=password_entered, key="password")
    if "password_correct" in st.session_state:
        st.error("😕 비밀번호가 틀렸습니다. 다시 시도해 주세요.")
    return False


def hmac_compare(a: str, b: str) -> bool:
    import hmac

    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


if not check_password():
    st.stop()


# ---------------------------------------------------------------------------
# 구글 드라이브 업로드
# ---------------------------------------------------------------------------
def upload_to_drive(file_obj, file_name, mime_type, folder_id, credentials_dict):
    """성공 시 {'ok': True, 'id': ...}, 실패 시 {'ok': False, 'error': ...}."""
    try:
        credentials = service_account.Credentials.from_service_account_info(credentials_dict)
        service = build("drive", "v3", credentials=credentials)
        file_metadata = {"name": file_name, "parents": [folder_id]}
        if isinstance(file_obj, str):
            media = MediaFileUpload(file_obj, mimetype=mime_type, resumable=True)
        else:
            media = MediaIoBaseUpload(file_obj, mimetype=mime_type, resumable=True)
        created = service.files().create(body=file_metadata, media_body=media, fields="id").execute()
        return {"ok": True, "id": created.get("id")}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------------------
# 화면 스타일
# ---------------------------------------------------------------------------
st.markdown(
    """
<style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}

    @import url('https://fonts.googleapis.com/css2?family=Pretendard:wght@400;500;600;700;900&display=swap');
    html, body, [class*="css"] { font-family: 'Pretendard', sans-serif; }

    .main-title {
        font-size: 2.8rem; font-weight: 900;
        background: -webkit-linear-gradient(45deg, #1e3c72, #2a5298);
        -webkit-background-clip: text; -webkit-text-fill-color: transparent;
        margin-bottom: 0px; text-align: center; padding-top: 10px;
    }
    .sub-title { font-size: 1.1rem; color: #555555; text-align: center; margin-bottom: 5px; font-weight: 500; }

    .feature-badge {
        display: inline-block; padding: 6px 14px; margin: 4px 6px 4px 0;
        border-radius: 999px; background: #eef3fb; color: #1e3c72;
        font-size: 0.86rem; font-weight: 600; border: 1px solid #d8e3f5;
    }
    .preset-box { border: 1px solid #e3e8f0; border-radius: 12px; padding: 12px 16px; background: #fbfcfe; }

    @media (max-width: 768px) {
        .main-title { font-size: 2.0rem; padding-top: 5px; }
        .sub-title { font-size: 0.95rem; }
        .block-container { padding-top: 1.5rem !important; padding-left: 1rem !important; padding-right: 1rem !important; }
        .stTextInput, .stSelectbox, .stDateInput, .stTimeInput { margin-bottom: 0.5rem; }
    }
</style>
""",
    unsafe_allow_html=True,
)

st.markdown(f"<h1 class='main-title'>✨ {html_lib.escape(BRAND_NAME)}</h1>", unsafe_allow_html=True)
st.markdown(f"<p class='sub-title'>{html_lib.escape(BRAND_TAGLINE)}</p>", unsafe_allow_html=True)
if CONTACT_TEXT:
    st.markdown(
        f"<div style='text-align: center; margin-bottom: 18px; color: #888; font-size: 0.9rem;'>{html_lib.escape(CONTACT_TEXT)}</div>",
        unsafe_allow_html=True,
    )
else:
    st.write("")

if model is None:
    st.error("⚠️ Gemini API 키가 설정되지 않았습니다. `.env` 또는 Streamlit secrets 에 `GEMINI_API_KEY` 를 넣어 주세요.")
    st.stop()

# ---------------------------------------------------------------------------
# ① 원클릭 프리셋
# ---------------------------------------------------------------------------
st.markdown("### 🎯 1단계 · 회의 유형 선택")
st.caption("유형을 고르면 그 목적에 맞게 보고서 목차·프롬프트가 자동으로 바뀝니다. (나중에 바꿔도 됩니다)")

preset_keys = [k for k, _ in preset_options()]
preset_labels = {k: v for k, v in preset_options()}
selected_preset = st.radio(
    "회의 유형 프리셋",
    options=preset_keys,
    format_func=lambda k: preset_labels[k],
    horizontal=True,
    label_visibility="collapsed",
    key="selected_preset",
)
st.session_state.run_preset = selected_preset
preset = get_preset(selected_preset)
st.caption(f"{preset['icon']} **{preset['label']}** — {preset['description']} · {preset['focus']}")

# ---------------------------------------------------------------------------
# ② 녹음/업로드
# ---------------------------------------------------------------------------
st.markdown("### 🎙️ 2단계 · 회의 녹음 또는 파일 업로드")

with st.container(border=True):
    tab_record, tab_upload = st.tabs(["⏺️ 직접 녹음", "📁 파일 업로드"])

    with tab_record:
        st.markdown(
            "<div style='text-align: center; padding: 20px; color: #555;'>아래 버튼을 눌러 회의 녹음을 시작하세요.</div>",
            unsafe_allow_html=True,
        )
        col_mic1, col_mic2, col_mic3 = st.columns([1, 2, 1])
        with col_mic2:
            audio = mic_recorder(
                start_prompt="🎙️ AI 마이크 켜기",
                stop_prompt="⏹️ AI 마이크 끄기 (녹음 완료)",
                just_once=True,
                key="recorder",
            )

    with tab_upload:
        st.info("기존에 녹음된 회의 음성 파일(mp3, wav, m4a 등)을 업로드하세요.")
        uploaded_audio = st.file_uploader(
            "음성 파일 선택", type=["wav", "mp3", "m4a", "ogg", "flac"], key="audio_uploader"
        )

# ---------------------------------------------------------------------------
# ③ 상세 설정 + 참고자료
# ---------------------------------------------------------------------------
st.markdown("### ⚙️ 3단계 · 회의 정보 · 화자 구분 · 참고자료 (선택)")

with st.expander("회의 정보 · 참석자 · 참고자료 입력", expanded=False):
    st.caption("입력하지 않으면 오늘 날짜와 선택한 유형을 기준으로 기본값이 자동 설정됩니다.")

    default_title = default_event_title(datetime.today(), selected_preset)
    event_title = st.text_input("행사 제목", default_title)
    col1, col2 = st.columns(2)
    with col1:
        event_date = st.date_input("날짜", datetime.today())
    with col2:
        event_time = st.time_input("시간", datetime.now().time())

    event_lang = st.radio(
        "회의 진행 언어",
        ("한국어", "영어 (영문 원본 및 한글 번역본 동시 제공)"),
        horizontal=True,
    )

    st.markdown("---")
    st.markdown("**👥 화자 구분 (여러 사람이 대화하는 회의)**")
    st.caption(
        "목소리 톤·말투·호칭을 근거로 화자를 나눠 대화록을 **[화자 1]**, **[화자 2]** 처럼 정리합니다. "
        "참석자 이름을 넣으면 처음부터 그 이름으로 표시합니다."
    )
    diarize = st.checkbox(
        "화자별로 나눠서 대화록 만들기",
        value=True,
        key="diarize_option",
        help="끄면 발화자 구분 없이 시간 순서대로만 정리합니다.",
    )
    st.session_state.diarize = diarize
    speaker_raw = st.text_input(
        "참석자 이름 (선택 · 쉼표로 구분)",
        placeholder="예: 김팀장, 박대리, 이과장",
        key="speaker_names_input",
        disabled=not diarize,
        help="비워 두면 화자 1, 화자 2 처럼 번호로 자동 구분합니다. 분석 후 '화자 이름 바꾸기'로 언제든 바꿀 수 있습니다.",
    )
    speaker_names = parse_speaker_names(speaker_raw) if diarize else []
    if speaker_names:
        st.caption(f"참석자 {len(speaker_names)}명: {', '.join(speaker_names)} — 이 이름으로 화자를 구분해 정리합니다.")
    st.caption(
        "이 설정은 분석할 때 반영됩니다. 이미 분석한 녹음은 위의 '🔄 이 녹음 다시 분석하기'를 누르면 "
        "새 설정으로 다시 정리합니다."
    )

    st.markdown("---")
    st.markdown("**📎 참고자료 (녹음과 함께 넣으면 정확도가 올라갑니다)**")
    st.caption(
        "PDF·문서·웹페이지를 함께 넣으면 AI가 **녹음과 참고자료를 동시에 대조**해 "
        "전문용어·고유명사·숫자를 바로잡고, 참고자료와 어긋나는 발언은 '불일치'로 표시합니다."
    )
    st.markdown(
        "<span class='feature-badge'>📄 문서 + 🎙️ 녹음 동시 분석</span>"
        "<span class='feature-badge'>🔤 전문용어·약어 표기 통일</span>"
        "<span class='feature-badge'>🔢 수치·일정 대조</span>",
        unsafe_allow_html=True,
    )
    context_files = st.file_uploader(
        "참고 문서 업로드 (여러 개 선택 가능)",
        type=["pdf", "txt", "md", "csv", "docx"],
        accept_multiple_files=True,
        key="context_uploader",
    )
    context_url = st.text_input("참고 웹사이트 주소 (URL)")

    with st.expander("이 프리셋의 리포트 목차 보기"):
        for line in preset["outline"].split("\n"):
            if line.startswith("### "):
                st.markdown(f"- {line[4:]}")

context_files = context_files or []
context_names = [f.name for f in context_files if getattr(f, "name", "")]

if context_names or context_url:
    st.success(
        f"🔗 참고자료 동시 분석 모드 — 녹음 내용과 참고자료 {len(context_names) + (1 if context_url else 0)}건을 함께 대조합니다."
    )

# ---------------------------------------------------------------------------
# 오디오 준비 및 분석
# ---------------------------------------------------------------------------
audio_bytes = None
audio_ext = "webm"
if uploaded_audio is not None:
    audio_bytes = uploaded_audio.getvalue()
    guessed = uploaded_audio.name.split(".")[-1].lower() if "." in uploaded_audio.name else "mp3"
    audio_ext = guessed if guessed in {"wav", "mp3", "m4a", "ogg", "flac"} else "mp3"
elif audio is not None:
    audio_bytes = audio["bytes"]
    audio_ext = "webm"

if audio_bytes:
    st.audio(audio_bytes, format=f"audio/{audio_ext}")

    ctx_digest = hashlib.sha256()
    for f in context_files:
        ctx_digest.update(f.name.encode("utf-8"))
        ctx_digest.update(f.getvalue()[:65536])
    if context_url:
        ctx_digest.update(context_url.encode("utf-8"))

    audio_sig = "|".join(
        [
            hashlib.sha256(audio_bytes).hexdigest()[:16],
            str(len(audio_bytes)),
            selected_preset,
            event_lang,
            ctx_digest.hexdigest()[:16],
        ]
    )
    already_done = st.session_state.get("last_audio_sig") == audio_sig

    if already_done:
        st.info("✅ 이미 분석이 끝난 음성입니다. 결과는 아래에서 확인하세요.")
        if st.button("🔄 이 녹음 다시 분석하기"):
            st.session_state.last_audio_sig = None
            st.rerun()
    else:
        st.success("음성 데이터가 성공적으로 인식되었습니다! AI가 분석을 시작합니다... (잠시만 기다려 주세요 ⏳)")

        tmp_file_path = None
        tmp_ctx_paths = []
        uploaded_remote = []
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=f".{audio_ext}") as tmp_file:
                tmp_file.write(audio_bytes)
                tmp_file_path = tmp_file.name

            files_to_send = []
            with st.spinner("인공지능이 음성을 분석하고 회의록을 작성 중입니다..."):
                # 참고자료 업로드
                for ctx in context_files:
                    ext = ctx.name.split(".")[-1].lower() if "." in ctx.name else "txt"
                    with tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}") as tmp_ctx:
                        tmp_ctx.write(ctx.getvalue())
                        tmp_ctx_paths.append(tmp_ctx.name)
                    uploaded_ctx = genai.upload_file(path=tmp_ctx_paths[-1])
                    uploaded_remote.append(uploaded_ctx)
                    files_to_send.append(uploaded_ctx)

                if context_url:
                    try:
                        res = requests.get(context_url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
                        soup = BeautifulSoup(res.text, "html.parser")
                        url_text = soup.get_text(separator=" ", strip=True)
                        files_to_send.append(
                            f"\n\n**[웹사이트 참고 자료]** 다음은 첨부된 웹사이트({context_url})의 텍스트입니다:\n{url_text[:5000]}\n"
                        )
                    except Exception as e:  # noqa: BLE001
                        st.warning(f"웹사이트 주소를 불러오는데 실패했습니다: {e}")

                uploaded_file = genai.upload_file(path=tmp_file_path)
                uploaded_remote.append(uploaded_file)
                files_to_send.append(uploaded_file)

                prompt = build_analysis_prompt(
                    event_title=event_title,
                    event_date=event_date,
                    event_time=event_time,
                    event_lang=event_lang,
                    preset_key=selected_preset,
                    context_names=context_names,
                    reference_url=context_url,
                    speaker_names=speaker_names,
                    diarize=diarize,
                )
                files_to_send.append(prompt)

                response = model.generate_content(files_to_send)
                result_text = getattr(response, "text", None)
                if not result_text:
                    raise RuntimeError("AI가 빈 응답을 반환했습니다. 음성 파일과 API 사용 한도를 확인해 주세요.")

                st.session_state.first_pass_result = result_text
                st.session_state.post_process_result = None
                st.session_state.last_audio_sig = audio_sig
                st.session_state.audio_bytes = audio_bytes
                st.session_state.audio_ext = audio_ext
                st.session_state.event_title = event_title
                st.session_state.event_date = str(event_date)
                st.session_state.event_time = str(event_time)
                st.session_state.preset_key = selected_preset
                st.session_state.diarize = diarize
                st.session_state.speaker_names = list(speaker_names)
                # 새 녹음에는 이전 화자 이름 매핑을 물려주지 않는다.
                for stale_key in [k for k in st.session_state.keys() if str(k).startswith("speaker_map_")]:
                    del st.session_state[stale_key]

        except Exception as e:  # noqa: BLE001
            st.error(f"오류가 발생했습니다: {e}")
        finally:
            if tmp_file_path and os.path.exists(tmp_file_path):
                os.remove(tmp_file_path)
            for path in tmp_ctx_paths:
                if os.path.exists(path):
                    os.remove(path)
            for f in uploaded_remote:
                try:
                    genai.delete_file(f.name)
                except Exception:  # noqa: BLE001
                    pass

# ---------------------------------------------------------------------------
# 결과
# ---------------------------------------------------------------------------
if st.session_state.first_pass_result:
    st.divider()
    st.subheader("✨ AI 회의록 분석 결과")

    active_preset = st.session_state.get("preset_key", selected_preset)
    result_title = st.session_state.get("event_title", event_title)
    result_date = st.session_state.get("event_date", str(event_date))

    display_raw = st.session_state.post_process_result or st.session_state.first_pass_result
    speaker_labels = detect_speaker_labels(display_raw)

    speaker_mapping = {}
    if speaker_labels:
        default_map = default_speaker_mapping(speaker_labels, st.session_state.get("speaker_names", []))
        with st.expander(f"👥 화자 이름 바꾸기 — {', '.join(speaker_labels)}", expanded=False):
            st.caption(
                "'화자 1'을 '김팀장'처럼 바꾸면 아래 요약·대화록과 Word·Markdown·HTML·TXT 내보내기에 모두 반영됩니다."
            )
            map_cols = st.columns(min(3, len(speaker_labels)))
            for idx, label in enumerate(speaker_labels):
                with map_cols[idx % len(map_cols)]:
                    speaker_mapping[label] = st.text_input(
                        label,
                        value=default_map.get(label, label),
                        key=f"speaker_map_{label}",
                    )

    display_text = apply_speaker_names(display_raw, speaker_mapping)
    sections = split_sections(display_text)
    summary_text, transcript_text, mindmap_text = sections["summary"], sections["transcript"], sections["mindmap"]
    event_type = detect_event_type(display_text, active_preset)

    st.caption(f"회의 유형: **{preset_label(active_preset)}** · 리포트 유형: **{event_type}**")
    if speaker_labels:
        st.caption(f"👥 화자: {speaker_label_summary(display_raw, speaker_mapping)}")

    tab_summary, tab_transcript, tab_mindmap = st.tabs(["📑 요약 노트", "🗣️ 전체 대화록", "🧠 마인드맵"])

    with tab_summary:
        with st.container(border=True):
            st.markdown(summary_text)

    with tab_transcript:
        with st.container(border=True):
            st.markdown(transcript_text or "대화록을 분리하지 못했습니다. 요약 탭을 확인해 주세요.")

    with tab_mindmap:
        mermaid_code = extract_mermaid(display_text)
        if mermaid_code:
            with st.container(border=True):
                st.info("💡 모바일 기기에서는 이미지를 터치하고 드래그하여 움직일 수 있습니다.")
                htmlcode = f"""
                <div class="mermaid">
                {mermaid_code}
                </div>
                <script type="module">
                  import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs';
                  mermaid.initialize({{ startOnLoad: true }});
                </script>
                """
                components.html(htmlcode, height=500, scrolling=True)
        else:
            st.warning("마인드맵이 생성되지 않았습니다.")

    # ---------------- 10초 팔로업 ----------------
    export_full_text = build_export_text(sections)
    followup_text = build_followup_message(
        summary_text,
        event_title=result_title,
        event_date=result_date,
        preset_key=active_preset,
    )

    st.write("")
    st.subheader("⚡ 회의 직후 10초 공유 · 팔로업 메시지")
    st.caption("핵심 결정사항과 담당자별 할 일만 뽑아 만든 텍스트입니다. 복사해서 메신저·메일에 바로 붙여 넣으세요.")
    with st.container(border=True):
        st.code(followup_text, language=None)
        col_f1, col_f2 = st.columns([1, 1])
        with col_f1:
            st.download_button(
                "💾 팔로업 텍스트 저장(.txt)",
                data=followup_text,
                file_name=default_download_name(result_date, result_title, "팔로업", "txt"),
                mime="text/plain",
                use_container_width=True,
            )
        with col_f2:
            followup_mailto = build_mailto(
                f"[{result_title}] 회의 결과 공유", followup_text, max_body=1200
            )
            st.markdown(
                f'<a href="{followup_mailto}"><button style="width:100%; border-radius:8px; padding:0.45rem; '
                f'background-color:white; border:1px solid #dcdede; cursor:pointer;">📧 팔로업 메일 열기</button></a>',
                unsafe_allow_html=True,
            )

    # ---------------- 내보내기 ----------------
    st.write("")
    st.subheader("💾 내보내기 및 공유")

    doc_stream = markdown_to_docx(
        export_full_text,
        title=result_title,
        event_type=event_type,
        subtitle_lines=[f"일시: {result_date} {st.session_state.get('event_time', '')}".strip(),
                        f"회의 유형: {preset_label(active_preset)}"],
    )

    col1, col2, col3, col4, col5 = st.columns(5)

    with col1:
        st.download_button(
            label="📥 Word",
            data=doc_stream,
            file_name=default_download_name(result_date, result_title, "회의록", "docx"),
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True,
        )

    with col2:
        st.download_button(
            label="📝 Markdown",
            data=export_full_text,
            file_name=default_download_name(result_date, result_title, "회의록", "md"),
            mime="text/markdown",
            use_container_width=True,
        )

    with col3:
        full_html = build_html_document(export_full_text, title=f"{result_title} 회의록", brand=BRAND_NAME)
        st.download_button(
            label="🌐 HTML (PDF용)",
            data=full_html,
            file_name=default_download_name(result_date, result_title, "회의록", "html"),
            mime="text/html",
            use_container_width=True,
        )

    with col4:
        st.download_button(
            label="💬 대화록 TXT",
            data=clean_transcript(transcript_text),
            file_name=default_download_name(result_date, result_title, "대화록", "txt"),
            mime="text/plain",
            use_container_width=True,
        )

    with col5:
        share_subject = f"[{event_type}] {result_title} 회의록 공유"
        mailto_link = build_mailto(share_subject, export_full_text)
        st.markdown(
            f'<a href="{mailto_link}"><button style="width:100%; border-radius:8px; padding:0.4rem; '
            f'background-color:white; border:1px solid #dcdede; cursor:pointer;">📧 회의록 공유</button></a>',
            unsafe_allow_html=True,
        )

    st.write("")

    # ---------------- 드라이브 백업 ----------------
    if get_secret("gcp_service_account") and get_secret("drive_folder_id"):
        if st.button("☁️ 구글 드라이브에 회의록 및 음성 파일 백업하기", use_container_width=True):
            with st.spinner("구글 드라이브에 안전하게 백업 중입니다... 잠시만 기다려 주세요 ⏳"):
                try:
                    folder_id = get_secret("drive_folder_id")
                    credentials_dict = dict(get_secret("gcp_service_account"))

                    doc_stream.seek(0)
                    doc_result = upload_to_drive(
                        doc_stream,
                        f"[{result_date}] {safe_filename(result_title)}_회의록.docx",
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        folder_id,
                        credentials_dict,
                    )

                    audio_result = None
                    stored_audio = st.session_state.get("audio_bytes")
                    if stored_audio:
                        audio_result = upload_to_drive(
                            io.BytesIO(stored_audio),
                            f"[{result_date}] {safe_filename(result_title)}_녹음본.{st.session_state.get('audio_ext', 'webm')}",
                            f"audio/{st.session_state.get('audio_ext', 'webm')}",
                            folder_id,
                            credentials_dict,
                        )

                    if doc_result["ok"] and (audio_result is None or audio_result["ok"]):
                        st.success("🎉 구글 드라이브 백업이 완벽하게 완료되었습니다!")
                    else:
                        st.warning(
                            "업로드 중 일부 문제가 발생했습니다. "
                            f"문서: {doc_result.get('error', doc_result.get('id'))}, "
                            f"음성: {(audio_result or {}).get('error', 'skip')}"
                        )
                except Exception as e:  # noqa: BLE001
                    st.error(f"백업 중 오류가 발생했습니다: {e}")
    else:
        st.info("💡 구글 드라이브 연동(Secrets 설정)이 완료되면 백업 버튼이 나타납니다.")

    # ---------------- 2차 가공 ----------------
    st.divider()
    with st.expander("🔄 2차 가공 (보고서/기획안 형식으로 자동 변환)", expanded=False):
        st.info(
            "원하는 문서 양식이나 추가 지시사항을 입력하면 AI가 회의록을 바탕으로 새로운 문서를 만들어줍니다.\n"
            "(예: '주간 회의 보고서 형태로 만들어줘')"
        )
        custom_prompt = st.text_area("추가 작업 지시 (Prompt):", placeholder="예: 내용을 요약해서 표로 만들어줘")

        col_btn1, col_btn2 = st.columns([1, 1])
        with col_btn1:
            if st.button("✨ 변환 실행"):
                if custom_prompt:
                    with st.spinner("AI가 문서를 재구성하고 있습니다..."):
                        try:
                            refined_response = model.generate_content(
                                [build_refine_prompt(st.session_state.first_pass_result, custom_prompt)]
                            )
                            refined_text = getattr(refined_response, "text", None)
                            if not refined_text:
                                raise RuntimeError("AI가 빈 응답을 반환했습니다.")
                            st.session_state.post_process_result = refined_text
                            st.rerun()
                        except Exception as e:  # noqa: BLE001
                            st.error(f"변환 중 오류가 발생했습니다: {e}")
                else:
                    st.warning("지시사항을 입력해 주세요.")

        with col_btn2:
            if st.session_state.post_process_result:
                if st.button("↩️ 원본 회의록으로 복구"):
                    st.session_state.post_process_result = None
                    st.rerun()

elif audio_bytes is None:
    st.info(
        "녹음이나 파일 업로드 후, 위에서 회의 유형을 고르면 AI가 그 목적에 맞는 보고서를 만들어 드립니다. "
        "참고자료(PDF·문서)를 함께 올리면 용어와 수치 정확도가 올라갑니다."
    )
