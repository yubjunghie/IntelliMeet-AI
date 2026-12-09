"""IntelliMeet AI 핵심 로직 단위 테스트 (더미 데이터).

실행: python -m unittest discover -s tests -v
"""

import io
import os
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document  # noqa: E402

import intellimeet_core as core  # noqa: E402

DUMMY_SUMMARY = """# 📝 [주간회의] 2026년 12월 09일 회의 요약 리포트

**일시:** 2026-12-09 10:00
**주요 참석자:** 김팀장, 이대리
**회의 유형:** 일반 회의

---

### 🌟 1. 한 줄 핵심 요약 (TL;DR)
- 12월 EMC 시험 일정을 2주 앞당기기로 결정했다.
- 예산은 기존 계획 범위 안에서 집행한다.

### ⏱️ 2. 시간대별/주제별 주요 논의 흐름 (Timeline Summary)
- **도입부:** 지난주 진행 상황 공유
- **주요 논의 1:** 시험 장비 사양 검토
- **마무리:** 일정 확정

### 👥 3. 참석자(화자)별 주요 의견
- **김팀장:** 일정 단축을 우선하자
- **이대리:** 장비 발주 기간을 확인해야 한다

### ✅ 4. 결정 사항 및 할 일 (Action Items)
| 담당자 | 할 일 | 기한/비고 |
|---|---|---|
| 김팀장 | 시험 일정표 수정본 작성 | 12/11 |
| 이대리 | 장비 발주 견적 2곳 비교 | 12/12 |
"""

DUMMY_TRANSCRIPT = """### 🗣️ 화자가 분리된 전체 대화록 (Full Transcript)
[김팀장]: 오늘 안건부터 보시죠.
[이대리]: 장비 발주 기간이 3주 걸립니다.
**지시**: 아래 표를 참고해 주세요.
| 구분 | 값 |
| --- | --- |
| 납기 | 3주 |
"""

DUMMY_MINDMAP = """### 🧠 회의 마인드맵 (Mind Map)
```mermaid
mindmap
  root((EMC 시험))
    일정
      단축
    예산
      유지
```
"""

FULL_TEXT = "\n\n".join([DUMMY_SUMMARY, DUMMY_TRANSCRIPT, DUMMY_MINDMAP])


class TestPresets(unittest.TestCase):
    def test_four_presets_exist(self):
        self.assertEqual(len(core.PRESETS), 4)
        labels = [core.PRESETS[k]["label"] for k in core.PRESET_ORDER]
        self.assertIn("일반 회의", labels)
        self.assertIn("과제평가·심사", labels)
        self.assertIn("영업·클라이언트 미팅", labels)
        self.assertIn("강의·세미나 요약", labels)

    def test_unknown_preset_falls_back(self):
        self.assertEqual(core.get_preset("nope")["label"], "일반 회의")
        self.assertEqual(core.preset_label(None), "일반 회의")

    def test_each_preset_has_action_table(self):
        for key in core.PRESET_ORDER:
            outline = core.PRESETS[key]["outline"]
            self.assertIn("| 담당자 | 할 일 | 기한/비고 |", outline, key)
            self.assertIn("### ", outline, key)

    def test_default_title(self):
        import datetime as dt

        title = core.default_event_title(dt.date(2026, 12, 9), "sales")
        self.assertEqual(title, "2026년 12월 09일 영업·클라이언트 미팅")


class TestPrompt(unittest.TestCase):
    def test_prompt_contains_structure_and_context_badge(self):
        prompt = core.build_analysis_prompt(
            event_title="2026년 12월 09일 회의",
            event_date="2026-12-09",
            event_time="10:00",
            preset_key="evaluation",
            context_names=["사업계획서.pdf", "평가기준.docx"],
        )
        self.assertGreaterEqual(prompt.count(core.SECTION_DIVIDER), 2)
        self.assertIn("평가 항목별 평가 의견", prompt)
        self.assertIn("참고자료 동시 분석", prompt)
        self.assertIn("사업계획서.pdf", prompt)
        self.assertIn("mermaid", prompt)
        # 배포판에는 어떤 개인 연락처도 남지 않아야 한다.
        self.assertNotRegex(prompt, r"[\w.+-]+@[\w-]+\.[\w.]+")

    def test_prompt_without_context_and_english(self):
        prompt = core.build_analysis_prompt(
            event_title="Weekly Sync",
            event_date="2026-12-09",
            event_time="09:00",
            event_lang="영어 (영문 원본 및 한글 번역본 동시 제공)",
        )
        self.assertIn("참고자료가 없습니다", prompt)
        self.assertIn("Korean Translation", prompt)

    def test_refine_prompt_keeps_divider(self):
        text = core.build_refine_prompt("원본", "주간보고로 바꿔줘")
        self.assertIn(core.SECTION_DIVIDER, text)
        self.assertIn("주간보고로 바꿔줘", text)


class TestParsing(unittest.TestCase):
    def test_detect_event_type_from_heading(self):
        self.assertEqual(core.detect_event_type(FULL_TEXT), "주간회의")

    def test_detect_event_type_placeholder_fallback(self):
        text = "# 📝 [행사유형] 제목 요약 리포트\n내용"
        self.assertEqual(core.detect_event_type(text, "lecture"), "강의 요약")

    def test_split_sections_with_divider(self):
        text = DUMMY_SUMMARY + "\n" + core.SECTION_DIVIDER + "\n" + DUMMY_TRANSCRIPT + "\n" + core.SECTION_DIVIDER + "\n" + DUMMY_MINDMAP
        sections = core.split_sections(text)
        self.assertEqual(sections["split"], "divider")
        self.assertIn("한 줄 핵심 요약", sections["summary"])
        self.assertIn("전체 대화록", sections["transcript"])
        self.assertIn("mermaid", sections["mindmap"])

    def test_split_sections_without_divider(self):
        sections = core.split_sections(FULL_TEXT)
        self.assertEqual(sections["split"], "heading")
        self.assertIn("한 줄 핵심 요약", sections["summary"])
        self.assertIn("전체 대화록", sections["transcript"])
        self.assertIn("마인드맵", sections["mindmap"])

    def test_extract_mermaid(self):
        code = core.extract_mermaid(DUMMY_MINDMAP)
        self.assertTrue(code.startswith("mindmap"))
        self.assertIn("root((EMC 시험))", code)
        self.assertEqual(core.extract_mermaid("no diagram"), "")

    def test_parse_tables(self):
        tables = core.parse_tables(DUMMY_SUMMARY)
        self.assertTrue(tables)
        self.assertIn("담당자", tables[0]["header"])
        self.assertEqual(len(tables[0]["rows"]), 2)

    def test_clean_transcript_strips_fences(self):
        self.assertNotIn("```", core.clean_transcript("```\n[참석자 A]: 안녕\n```"))


class TestExport(unittest.TestCase):
    def test_docx_builds_tables_and_headings(self):
        stream = core.markdown_to_docx(
            FULL_TEXT,
            title="2026년 12월 09일 회의",
            event_type="주간회의",
            subtitle_lines=["일시: 2026-12-09 10:00"],
        )
        self.assertIsInstance(stream, io.BytesIO)
        data = stream.getvalue()
        self.assertGreater(len(data), 5000)

        doc = Document(io.BytesIO(data))
        texts = [p.text for p in doc.paragraphs]
        self.assertTrue(any("2026년 12월 09일 회의" in t for t in texts))
        # 표 2개(할 일, 대화록 내 표)가 실제 Word 표로 변환되어야 한다.
        self.assertEqual(len(doc.tables), 2)
        self.assertIn("담당자", doc.tables[0].rows[0].cells[0].text)
        self.assertEqual(doc.tables[0].rows[1].cells[0].text, "김팀장")
        self.assertEqual(doc.tables[1].rows[0].cells[0].text, "구분")
        self.assertEqual(doc.tables[1].rows[1].cells[1].text, "3주")
        # 마크다운 기호가 본문에 남지 않아야 한다.
        joined = "\n".join(p.text for p in doc.paragraphs)
        self.assertNotIn("| ---", joined)
        self.assertNotIn("**", joined)

    def test_docx_handles_empty(self):
        stream = core.markdown_to_docx("", title="빈 회의록")
        doc = Document(io.BytesIO(stream.getvalue()))
        self.assertTrue(any("빈 회의록" in p.text for p in doc.paragraphs))

    def test_html_document(self):
        rendered = core.build_html_document(FULL_TEXT, title="회의록", brand="테스트 브랜드")
        self.assertIn("<!DOCTYPE html>", rendered)
        self.assertIn("<table>", rendered)
        self.assertIn("<th>담당자</th>", rendered)
        self.assertIn("테스트 브랜드", rendered)
        self.assertIn("한 줄 핵심 요약", rendered)

    def test_mailto(self):
        link = core.build_mailto("[회의] 공유", "본문 내용", to="a@b.com")
        self.assertTrue(link.startswith("mailto:a@b.com?subject="))
        query = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
        self.assertEqual(query["subject"][0], "[회의] 공유")
        self.assertEqual(query["body"][0], "본문 내용")

    def test_mailto_truncates_long_body(self):
        link = core.build_mailto("제목", "가" * 5000, max_body=1600)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
        self.assertLessEqual(len(query["body"][0]), 1700)
        self.assertIn("내려받은 회의록 파일", query["body"][0])

    def test_safe_filename(self):
        self.assertEqual(core.safe_filename('a/b:c*?"<>|d'), "a b c d")
        self.assertEqual(core.safe_filename(""), "회의록")
        self.assertLessEqual(len(core.safe_filename("가" * 200)), 60)

    def test_download_name(self):
        name = core.default_download_name("2026-12-09", "주간 회의", "회의록", "docx")
        self.assertEqual(name, "2026-12-09_주간 회의_회의록.docx")


class TestFollowup(unittest.TestCase):
    def test_followup_contains_decisions_and_actions(self):
        msg = core.build_followup_message(DUMMY_SUMMARY, "2026년 12월 09일 회의", "2026-12-09")
        self.assertIn("핵심 결정사항", msg)
        self.assertIn("12월 EMC 시험 일정을 2주 앞당기기로 결정했다.", msg)
        self.assertIn("담당자별 할 일", msg)
        self.assertIn("김팀장: 시험 일정표 수정본 작성 (~12/11)", msg)
        self.assertIn("이대리: 장비 발주 견적 2곳 비교 (~12/12)", msg)
        self.assertNotIn("|", msg)  # 표 기호가 남으면 복붙용으로 부적합

    def test_followup_lecture_preset(self):
        summary = """# 📝 [강의] AI 강의 요약

### ✅ 6. 배운 점 → 적용 과제
| 담당자 | 할 일 | 기한/비고 |
|---|---|---|
| 전원 | 프롬프트 템플릿 정리 | 12/20 |
"""
        msg = core.build_followup_message(summary, "AI 강의", "2026-12-09", preset_key="lecture")
        self.assertIn("전원: 프롬프트 템플릿 정리 (~12/20)", msg)

    def test_followup_empty_summary_is_safe(self):
        msg = core.build_followup_message("", "회의", "2026-12-09")
        self.assertIn("찾지 못했습니다", msg)
        self.assertNotIn("None", msg)


class TestSpeakers(unittest.TestCase):
    """다자 회의 화자 구분(사람 구분) 기능."""

    SPEAKER_TEXT = """# 📝 [주간회의] 화자 구분 테스트

**일시:** 2026-12-09 10:00
**주요 참석자:** 화자 1, 화자 2, 화자 10

### 👥 3. 참석자(화자)별 주요 의견
- **화자 1:** 일정 단축을 우선하자
- **화자 2:** 장비 발주 기간을 확인해야 한다

### ✅ 4. 결정 사항 및 할 일 (Action Items)
| 담당자 | 할 일 | 기한/비고 |
|---|---|---|
| 화자 1 | 시험 일정표 수정본 작성 | 12/11 |
| 화자 2 | 장비 발주 견적 2곳 비교 | 12/12 |

<!-- SECTION_DIVIDER -->

### 🗣️ 화자가 구분된 전체 대화록 (Full Transcript)
**[화자 1]** 오늘 안건부터 보시죠.
**[화자 2]** 장비 발주 기간이 3주 걸립니다.
**[화자 10]** 저는 다음 안건부터 참여하겠습니다.
[참석자 A]: 참고만 하겠습니다.
화자 1: 마무리하겠습니다.

<!-- SECTION_DIVIDER -->

### 🧠 회의 마인드맵 (Mind Map)
```mermaid
mindmap
  root((화자 구분))
    라벨
```
"""

    def test_parse_speaker_names(self):
        self.assertEqual(
            core.parse_speaker_names("김팀장, 박대리·이과장; 최사원\n정인턴"),
            ["김팀장", "박대리", "이과장", "최사원", "정인턴"],
        )
        self.assertEqual(core.parse_speaker_names("김팀장, 김팀장"), ["김팀장"])
        self.assertEqual(core.parse_speaker_names(""), [])
        self.assertEqual(core.parse_speaker_names(None), [])
        self.assertEqual(core.parse_speaker_names(["김팀장", " 박대리 "]), ["김팀장", "박대리"])

    def test_parse_speaker_names_strips_markdown(self):
        self.assertEqual(core.parse_speaker_names("**[김팀장]**"), ["김팀장"])

    def test_prompt_asks_for_speaker_split_without_names(self):
        prompt = core.build_analysis_prompt(
            event_title="2026년 12월 09일 회의", event_date="2026-12-09", event_time="10:00"
        )
        self.assertIn("화자(사람) 구분", prompt)
        self.assertIn("화자 1", prompt)
        self.assertIn("화자 2", prompt)
        self.assertIn("화자가 바뀔 때마다", prompt)
        self.assertIn("누구의 일인지", prompt)
        self.assertNotIn("**참석자 A:**", prompt)

    def test_prompt_uses_given_attendee_names(self):
        prompt = core.build_analysis_prompt(
            event_title="2026년 12월 09일 회의",
            event_date="2026-12-09",
            event_time="10:00",
            speaker_names=["김팀장", "박대리", "이과장"],
        )
        self.assertIn("참석자로 제공된 이름: 김팀장, 박대리, 이과장", prompt)
        self.assertIn("**[김팀장]** 발언 내용", prompt)
        self.assertIn("**주요 참석자:** 김팀장, 박대리, 이과장", prompt)
        # 이름을 추정해 붙이지 말라는 지시가 함께 있어야 한다.
        self.assertIn("근거 없이 이름을 추정해 붙이지 마세요", prompt)

    def test_prompt_single_name_keeps_numbered_example(self):
        prompt = core.build_analysis_prompt(
            event_title="회의", event_date="2026-12-09", event_time="10:00", speaker_names=["김팀장"]
        )
        self.assertIn("**[김팀장]** 발언 내용 / **[화자 2]**", prompt)

    def test_prompt_diarize_off(self):
        prompt = core.build_analysis_prompt(
            event_title="회의", event_date="2026-12-09", event_time="10:00", diarize=False
        )
        self.assertIn("화자 구분 없음", prompt)
        self.assertIn("발화자 라벨을 붙이지 마세요", prompt)

    def test_detect_speaker_labels(self):
        labels = core.detect_speaker_labels(self.SPEAKER_TEXT)
        self.assertEqual(labels, ["화자 1", "화자 2", "화자 10", "참석자 A"])
        self.assertEqual(core.detect_speaker_labels("화자가 없습니다"), [])
        self.assertTrue(core.has_speaker_labels(self.SPEAKER_TEXT))
        self.assertFalse(core.has_speaker_labels("일반 회의록"))

    def test_detect_speaker_labels_english(self):
        self.assertEqual(core.detect_speaker_labels("Speaker 1: hi\nSpeaker 2: hello"), ["화자 1", "화자 2"])

    def test_apply_speaker_names_replaces_all_forms_without_touching_10(self):
        mapping = {"화자 1": "김팀장", "화자 2": "박대리", "참석자 A": "이과장"}
        renamed = core.apply_speaker_names(self.SPEAKER_TEXT, mapping)
        self.assertIn("**[김팀장]** 오늘 안건부터 보시죠.", renamed)
        self.assertIn("**[박대리]** 장비 발주 기간이 3주 걸립니다.", renamed)
        self.assertIn("| 김팀장 | 시험 일정표 수정본 작성 |", renamed)
        self.assertIn("- **김팀장:** 일정 단축을 우선하자", renamed)
        self.assertIn("김팀장: 마무리하겠습니다.", renamed)
        self.assertIn("[이과장]: 참고만 하겠습니다.", renamed)
        # 매핑에 없는 화자 10 과 숫자 10 은 그대로 남아야 한다.
        self.assertIn("**[화자 10]** 저는 다음 안건부터", renamed)
        self.assertNotIn("화자 1]", renamed)
        self.assertNotIn("화자 2]", renamed)

    def test_apply_speaker_names_handles_number_prefix(self):
        text = "**[화자 10]** 열번째\n**[화자 1]** 첫번째"
        renamed = core.apply_speaker_names(text, {"화자 1": "김팀장", "화자 10": "최사원"})
        self.assertIn("**[최사원]** 열번째", renamed)
        self.assertIn("**[김팀장]** 첫번째", renamed)

    def test_apply_speaker_names_identity_and_empty(self):
        self.assertEqual(core.apply_speaker_names("화자 1: 안녕", {"화자 1": "화자 1"}), "화자 1: 안녕")
        self.assertEqual(core.apply_speaker_names("화자 1: 안녕", {}), "화자 1: 안녕")
        self.assertEqual(core.apply_speaker_names("", {"화자 1": "김팀장"}), "")
        self.assertEqual(core.apply_speaker_names(None, {"화자 1": "김팀장"}), "")

    def test_sanitize_speaker_name(self):
        self.assertEqual(core.sanitize_speaker_name(" **김팀장** "), "김팀장")
        self.assertEqual(core.sanitize_speaker_name("a|b"), "a b")
        self.assertLessEqual(len(core.sanitize_speaker_name("가" * 100)), 20)

    def test_default_speaker_mapping(self):
        self.assertEqual(
            core.default_speaker_mapping(["화자 1", "화자 2", "화자 3"], ["김팀장", "박대리"]),
            {"화자 1": "김팀장", "화자 2": "박대리", "화자 3": "화자 3"},
        )
        self.assertEqual(core.default_speaker_mapping(["화자 1"]), {"화자 1": "화자 1"})

    def test_speaker_label_summary(self):
        self.assertEqual(
            core.speaker_label_summary("화자 1: 안녕\n화자 2: 네", {"화자 1": "김팀장"}),
            "화자 1(김팀장) · 화자 2",
        )

    def test_sections_and_followup_use_renamed_speakers(self):
        renamed = core.apply_speaker_names(self.SPEAKER_TEXT, {"화자 1": "김팀장", "화자 2": "박대리"})
        sections = core.split_sections(renamed)
        self.assertIn("김팀장", sections["summary"])
        self.assertIn("**[박대리]**", sections["transcript"])
        followup = core.build_followup_message(sections["summary"], "화자 구분 테스트", "2026-12-09")
        self.assertIn("김팀장: 시험 일정표 수정본 작성 (~12/11)", followup)
        self.assertIn("박대리: 장비 발주 견적 2곳 비교 (~12/12)", followup)

    def test_export_keeps_renamed_speakers(self):
        renamed = core.apply_speaker_names(self.SPEAKER_TEXT, {"화자 1": "김팀장", "화자 2": "박대리"})
        export_text = core.build_export_text(core.split_sections(renamed))

        doc_stream = core.markdown_to_docx(export_text, title="화자 구분 테스트", event_type="주간회의")
        doc = Document(io.BytesIO(doc_stream.getvalue()))
        paragraphs = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("김팀장", paragraphs)
        self.assertIn("박대리", paragraphs)
        self.assertNotIn("화자 1]", paragraphs)

        html_doc = core.build_html_document(export_text, title="화자 구분 테스트")
        self.assertIn("김팀장", html_doc)
        self.assertIn("박대리", html_doc)
        self.assertNotIn("화자 1]", html_doc)

        transcript_txt = core.clean_transcript(core.split_sections(renamed)["transcript"])
        self.assertIn("**[김팀장]** 오늘 안건부터 보시죠.", transcript_txt)


if __name__ == "__main__":
    unittest.main()
