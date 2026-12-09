"""IntelliMeet AI 화면(Streamlit) 테스트 — AppTest 로 렌더·화자 이름 치환 확인.

실행: python -m unittest discover -s tests -v
네트워크·Gemini API 호출 없이 화면만 확인합니다(가짜 API 키 사용).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

APP_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")

try:
    from streamlit.testing.v1 import AppTest

    HAS_APPTEST = True
except Exception:  # noqa: BLE001 - streamlit 미설치 환경에서는 건너뛴다.
    HAS_APPTEST = False

import intellimeet_core as core  # noqa: E402

SPEAKER_RESULT = """# 📝 [주간회의] 화자 구분 화면 테스트

**일시:** 2026-12-09 10:00
**주요 참석자:** 화자 1, 화자 2
**회의 유형:** 일반 회의

---

### 🌟 1. 한 줄 핵심 요약 (TL;DR)
- 시험 일정을 2주 앞당기기로 했다.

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

<!-- SECTION_DIVIDER -->

### 🧠 회의 마인드맵 (Mind Map)
````mermaid
mindmap
  root((화자 구분))
    라벨
````
"""


@unittest.skipUnless(HAS_APPTEST, "streamlit AppTest 를 사용할 수 없습니다")
class TestAppScreen(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

    def _new_app(self):
        at = AppTest.from_file(APP_PATH, default_timeout=60)
        return at

    def test_main_screen_renders_with_speaker_option(self):
        at = self._new_app()
        at.run()
        self.assertEqual(len(at.exception), 0, [str(e) for e in at.exception])
        labels = [c.label for c in at.checkbox]
        self.assertIn("화자별로 나눠서 대화록 만들기", labels)
        self.assertTrue(at.checkbox(key="diarize_option").value)
        self.assertIn("참석자 이름 (선택 · 쉼표로 구분)", [t.label for t in at.text_input])

    def test_speaker_names_parsed_from_input(self):
        at = self._new_app()
        at.run()
        at.text_input(key="speaker_names_input").set_value("김팀장, 박대리")
        at.run()
        self.assertEqual(len(at.exception), 0, [str(e) for e in at.exception])
        self.assertEqual(core.parse_speaker_names(at.session_state["speaker_names_input"]), ["김팀장", "박대리"])
        captions = " ".join(c.value for c in at.caption)
        self.assertIn("김팀장", captions)

    def test_diarize_off_disables_name_input(self):
        at = self._new_app()
        at.run()
        at.checkbox(key="diarize_option").uncheck()
        at.run()
        self.assertEqual(len(at.exception), 0, [str(e) for e in at.exception])
        self.assertTrue(at.text_input(key="speaker_names_input").disabled)

    def test_result_screen_shows_speaker_rename_and_applies_it(self):
        at = self._new_app()
        at.session_state["first_pass_result"] = SPEAKER_RESULT
        at.run()
        self.assertEqual(len(at.exception), 0, [str(e) for e in at.exception])

        # 화자 이름 입력칸이 '화자 1', '화자 2' 로 만들어진다.
        map_inputs = [t for t in at.text_input if str(t.label).startswith("화자 ")]
        self.assertEqual([t.label for t in map_inputs], ["화자 1", "화자 2"])

        at.text_input(key="speaker_map_화자 1").set_value("김팀장")
        at.run()
        self.assertEqual(len(at.exception), 0, [str(e) for e in at.exception])

        rendered = "\n".join(m.value for m in at.markdown)
        self.assertIn("김팀장", rendered)
        self.assertNotIn("**[화자 1]**", rendered)
        # 매핑하지 않은 화자 2 는 그대로 남는다.
        self.assertIn("화자 2", rendered)

    def test_result_screen_autofills_attendee_names(self):
        at = self._new_app()
        at.session_state["first_pass_result"] = SPEAKER_RESULT
        at.session_state["speaker_names"] = ["김팀장", "박대리"]
        at.run()
        self.assertEqual(len(at.exception), 0, [str(e) for e in at.exception])
        self.assertEqual(at.text_input(key="speaker_map_화자 1").value, "김팀장")
        self.assertEqual(at.text_input(key="speaker_map_화자 2").value, "박대리")


if __name__ == "__main__":
    unittest.main()
