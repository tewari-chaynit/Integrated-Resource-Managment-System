import pytest

from scripts.documentation.analyze_pbl_study import summarize, sus_score


def test_sus_extremes():
    assert sus_score([5, 1] * 5) == 100
    assert sus_score([1, 5] * 5) == 0


def test_sus_rejects_incomplete_or_invalid_answers():
    with pytest.raises(ValueError):
        sus_score([3] * 9)
    with pytest.raises(ValueError):
        sus_score([6] * 10)


def test_empty_study_is_reported_as_pending(tmp_path):
    path = tmp_path / "study.csv"
    path.write_text("participant_code,role,before_seconds,irms_seconds,completed," +
                    ",".join(f"q{i}" for i in range(1, 11)) + "\n", encoding="utf-8")
    assert "No participant observations" in summarize(path)


def test_study_summary_uses_entered_responses(tmp_path):
    path = tmp_path / "study.csv"
    path.write_text("participant_code,role,before_seconds,irms_seconds,completed," +
                    ",".join(f"q{i}" for i in range(1, 11)) + "\n" +
                    "P01,student,90,45,yes," + ",".join(map(str, [5, 1] * 5)) + "\n",
                    encoding="utf-8")
    result = summarize(path)
    assert "Task completion: 1/1" in result
    assert "SUS score (0–100): 100.00 (n=1)" in result
