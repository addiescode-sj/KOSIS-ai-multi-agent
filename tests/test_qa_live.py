from evals.qa_live import CASES, T, grade, has_number, numbers


def test_numbers_and_precision():
    found = numbers("2023년 서울 0.5934명, 경기 68,817명, 비중 48.64%")
    assert has_number(found, 68817) and has_number(found, 0.593) and has_number(found, 48.64)
    assert not has_number(found, 68818) and not has_number(found, 0.594)


def test_grade_flags_each_failure():
    exp = T("q", nums=[230028], ranges=[(18.0, 19.6)], contains=["세종"], chart=True)["expect"]
    ok = {"outcome": "answered", "answer": "세종 230,028명, 18.2%", "chart": {"kind": "bar"}}
    assert grade(exp, ok) == []
    bad = {"outcome": "refused", "answer": "47천명명", "chart": None}
    assert set(grade(exp, bad)) == {"outcome:refused", "missing_number:230028", "out_of_range:18.0-19.6",
                                    "missing_text:세종", "forbidden:명명", "no_chart"}


def test_cases_are_unique_and_count_55_turns():
    sids = [sid for sid, _ in CASES]
    assert len(sids) == len(set(sids))
    assert sum(len(turns) for _, turns in CASES) == 55


def test_grade_answers_covers_every_turn_and_keeps_no_text():
    from evals.qa_live import grade_answers, turn_ids

    ids = [tid for tid, _ in turn_ids()]
    assert len(ids) == 55 and ids[:2] == ["A01", "A02"] and "M1-4" in ids
    rows = grade_answers([
        {"id": "A02", "outcome": "answered", "answer": "2022년 서울 합계출산율은 0.593명입니다.", "chart": False},
        {"id": "F03", "outcome": "refused", "answer": "날씨는 통계가 아니에요.", "chart": False},
        {"id": "E01", "outcome": "answered", "answer": "51,325,329명명", "chart": False},  # the unit bug
    ])
    by = {r["id"]: r for r in rows}
    assert len(rows) == 55
    assert by["A02"]["passed"] and by["F03"]["passed"]
    assert by["E01"]["errors"] == ["forbidden:명명"]
    assert by["A01"]["errors"] == ["no_answer"]
    assert all(set(r) == {"id", "outcome", "passed", "errors"} for r in rows)
