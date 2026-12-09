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


if __name__ == "__main__":
    unittest.main()
