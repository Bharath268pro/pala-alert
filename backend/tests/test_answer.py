from datetime import date

from pala.answer import answer, numbers_are_grounded, facts_for
from pala.frost import assess
from pala.villages import AREAS_BY_ID
from tests.test_frost import COLD_CLEAR_CALM, make_night

AREA = AREAS_BY_ID["agra"]
A = assess(make_night(COLD_CLEAR_CALM), date(2026, 1, 10))
FACTS = facts_for(AREA, A, "LIVE")


class FakeBedrock:
    def __init__(self, text=None, stop="end_turn", error=None):
        self.text, self.stop, self.error = text, stop, error
        self.request = None

    def converse(self, **request):
        self.request = request
        if self.error:
            raise self.error
        return {"stopReason": self.stop, "output": {"message": {"content": [{"text": self.text}]}}}


def test_grounded_answer_is_returned():
    fake = FakeBedrock("Frost risk is HIGH. Irrigate before 19:00; the low is about 0.5 degrees around 05:00.")
    result = answer("When should I irrigate?", AREA, A, "LIVE", "en", bedrock=fake)
    assert result["answered_by"] == "bedrock_nova_micro"
    assert "FACTS" in fake.request["messages"][0]["content"][0]["text"]


def test_invented_number_falls_back_to_rules_text():
    fake = FakeBedrock("It will drop to minus 6 degrees tonight.")
    result = answer("How cold?", AREA, A, "LIVE", "en", bedrock=fake)
    assert result["answered_by"] == "rules_template"
    assert result["reason"] == "ungrounded_number"
    assert result["answer"].startswith("Frost warning")


def test_devanagari_digits_are_checked():
    assert numbers_are_grounded("शाम ७ बजे से पहले सिंचाई करें", FACTS)       # 19:00 -> 7
    assert not numbers_are_grounded("तापमान ९ डिग्री रहेगा", FACTS)


def test_guardrail_block_falls_back():
    fake = FakeBedrock("blocked", stop="guardrail_intervened")
    result = answer("Which pesticide dose?", AREA, A, "LIVE", "hi", bedrock=fake)
    assert result["reason"] == "guardrail_blocked"
    assert "आगरा" in result["answer"]


def test_bedrock_error_falls_back():
    fake = FakeBedrock(error=RuntimeError("AccessDeniedException"))
    result = answer("Kya karun?", AREA, A, "LIVE", "pa", bedrock=fake)
    assert result["answered_by"] == "rules_template"
    assert result["reason"].startswith("bedrock_unavailable")


def test_empty_question_does_not_call_bedrock():
    fake = FakeBedrock("x")
    result = answer("   ", AREA, A, "LIVE", "en", bedrock=fake)
    assert result["reason"] == "empty_question"
    assert fake.request is None
