"""T3-70: pipeline steps as tools, the three-kind extra_call rule, llm_number_hallucination, and phase 1 step spans
nested under the live node that ran them. Offline fakes only."""

from uuid import uuid4

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from evals.evaluators import agent
from evals.evaluators.agent.steps import step_labels
from evals.evaluators.labels import state_labels
from evals.runners import agent as runner
from evals.schemas import AgentScenario
from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.state import new_checkpointer
from kosis_agent.graph.step_tools import review
from kosis_agent.observability.tracing import LiveSpans
from kosis_ai.schemas import StatAnswer, TextPart
from tests.test_evals_agent import CALC, cells_of, scenario
from tests.test_multiquery import KeyedSearch
from tests.test_workflow import STAT_LLM, Search, Stat, answered, source


def _grade(s: AgentScenario, records: list[dict], values=frozenset()) -> list[dict]:
    return agent.grade_conversation(s, records, CALC, cells_of, lambda key: values)


def _run(graph, *questions: str) -> list[dict]:
    s = AgentScenario.model_validate({"sid": "s", "turns": [{"question": q, "expect": {}} for q in questions]})
    return runner.run(graph, [s])[("s", 0)]


# ---------------------------------------------------------------- extra_call: only output tools the golden does not expect

REFUSE = scenario(("비트코인 시세 알려줘", {"tools": [{"name": "search_tables"}], "refuse": True}))
SEARCH_REFUSED = {"name": "search_tables", "args": {"question": "q"}, "result": {"route": "refuse", "picked": []}, "status": "ok"}


def _record(*calls) -> list[dict]:
    return [{"calls": list(calls), "answer": "범위 밖이에요.", "error": None}]


def test_step_tools_and_a_second_search_are_never_extra():
    steps = [{"name": "classify_question", "args": {}, "result": {"intent": "search"}, "status": "ok"},
             {"name": "retrieve_candidates", "args": {"question": "q"}, "result": {}, "status": "ok"}]
    (row,) = _grade(REFUSE, _record(*steps, SEARCH_REFUSED, SEARCH_REFUSED))
    assert row["errors"] == [] and row["extra"] == {} and row["tools_ok"]
    assert row["step_calls"] == {"classify_question": 1, "retrieve_candidates": 1}


def test_an_answer_or_a_chart_on_a_turn_that_must_refuse_is_extra():
    stat = {"name": "summarize_stat", "args": {"table_key": "101_DT_X"},
            "result": answered("101_DT_X").answer.model_dump(mode="json"), "status": "ok"}
    chart = {"name": "make_chart", "args": {"table_key": "101_DT_X"}, "result": {"drawn": True}, "status": "ok"}
    (row,) = _grade(REFUSE, _record(SEARCH_REFUSED, stat, chart))
    assert row["extra"] == {"summarize_stat": 1, "make_chart": 1} and "extra_call" in row["errors"]


# ---------------------------------------------------------------- llm_number_hallucination

def _model_answer(text: str) -> dict:
    # what phase 1's chatbot fallback leaves (kosis_chat/legacy/contract_text.py): one TextPart, numbers_origin "model"
    answer = StatAnswer(outcome="answered", text=f"{text}\n\n출처: {source('101_DT_X').citation()}",
                        parts=[TextPart(text=text)], source=source("101_DT_X"), numbers_origin="model")
    return {"name": "summarize_stat", "args": {"table_key": "101_DT_X"}, "result": answer.model_dump(mode="json"),
            "status": "ok"}


ANSWER = scenario(("2024년 출생아 수", {"tools": [{"name": "search_tables"}, {"name": "summarize_stat"}]}))
SEARCH_FOUND = {"name": "search_tables", "args": {"question": "q"},
                "result": {"route": "found", "picked": [{"key": "101_DT_X"}]}, "status": "ok"}


def test_a_model_written_number_the_table_does_not_hold_is_a_hallucination():
    call = _model_answer("2024년 출생아 수는 238,300명입니다.")
    (row,) = _grade(ANSWER, [{"calls": [SEARCH_FOUND, call], "answer": call["result"]["text"], "error": None}],
                    values=frozenset({238_343.0}))
    assert row["hallucinated_numbers"] == ["238300"] and "llm_number_hallucination" in row["errors"]


def test_a_model_written_number_from_the_table_is_not_an_error_of_its_own():
    call = _model_answer("2024년 출생아 수는 238,343명입니다.")
    (row,) = _grade(ANSWER, [{"calls": [SEARCH_FOUND, call], "answer": call["result"]["text"], "error": None}],
                    values=frozenset({238_343.0}))
    assert row["llm_numbers"] and row["hallucinated_numbers"] == [] and "llm_number_hallucination" not in row["errors"]


# ---------------------------------------------------------------- graph: the steps are tool calls

def test_a_multi_query_turn_retrieves_candidates_before_each_search():
    search = KeyedSearch({"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH"})
    stat = Stat({"110_TX_FOREIGN": answered("110_TX_FOREIGN"), "101_DT_BIRTH": answered("101_DT_BIRTH")})
    (record,) = _run(build_graph(search, STAT_LLM, summarize=stat), "2024년 경기도 출생아 수와 외국인주민 수 알려줘")
    names = [c["name"] for c in record["calls"]]
    assert names == ["classify_question", "retrieve_candidates", "plan_tables", "retrieve_candidates", "search_tables",
                     "retrieve_candidates", "search_tables", "summarize_stat", "review_answer", "summarize_stat",
                     "review_answer"]  # T3-103 · T3-102: the plan step decides the split after the first candidates
    # the split is in the plan tool record. T3-118: the sub-questions search at once, so the fake sees them in any order
    assert record["calls"][2]["result"]["sub_questions"] == [c["args"]["question"] for c in record["calls"]
                                                             if c["name"] == "search_tables"]
    assert sorted(record["calls"][2]["result"]["sub_questions"]) == sorted(search.questions)


def test_labels_read_from_the_classify_record_match_the_state_labels():
    graph = build_graph(Search(["101_A"]), STAT_LLM, summarize=Stat({"101_A": answered("101_A")}),
                        checkpointer=new_checkpointer())
    state = graph.invoke({"messages": [("user", "2024년 서울 출생아 수")]}, config={"configurable": {"thread_id": "t"}})
    state = graph.invoke({"messages": [("user", "그 표에서 부산은?")]}, config={"configurable": {"thread_id": "t"}})
    records = _run(build_graph(Search(["101_A"]), STAT_LLM, summarize=Stat({"101_A": answered("101_A")}),
                               checkpointer=new_checkpointer()), "2024년 서울 출생아 수", "그 표에서 부산은?")
    from_state = state_labels(state, "그 표에서 부산은?", had_table=True)
    from_tool = step_labels(from_state, records[1]["calls"], "그 표에서 부산은?", had_table=True)
    assert (from_tool.reading, from_tool.sub_questions, from_tool.op) == (from_state.reading, from_state.sub_questions,
                                                                          from_state.op)
    assert records[1]["labels"]["reading"] == "reference"


def test_review_adds_the_code_citation_only_when_the_answer_lacks_it():
    src = source("101_A").model_dump(mode="json")
    added = review("100명입니다.", src, True, chart_drawn=False, chart_available=False)
    assert added["text"].endswith(f"출처: {source('101_A').citation()}") and added["review"]["source"] is False
    kept = review(f"100명\n\n출처: {source('101_A').citation()}", src, True, chart_drawn=True, chart_available=True)
    assert kept["ok"] and kept["text"].count("출처") == 1


# ---------------------------------------------------------------- tracing: phase 1 records under their live node

def test_phase1_step_records_nest_under_the_live_node_and_a_rules_handoff_is_not_an_error():
    memory = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    tracer = provider.get_tracer("t")
    root = tracer.start_span("invoke_agent")
    spans = LiveSpans(tracer, root)
    tool, graph_run, rules, fill = uuid4(), uuid4(), uuid4(), uuid4()
    spans.on_tool_start({"name": "summarize_stat"}, "", run_id=tool, name="summarize_stat", inputs={})
    spans.on_chain_start({}, {}, run_id=graph_run, parent_run_id=tool, name="LangGraph")
    for run_id, node in ((rules, "plan_rules"), (fill, "plan_fill_llm")):
        spans.on_chain_start({}, {}, run_id=run_id, parent_run_id=graph_run, name=node, metadata={"langgraph_node": node})
        spans.on_chain_end({}, run_id=run_id)
    records = [{"name": "analyze.rules", "start_ms": 1, "duration_ms": 1, "status": "error", "attributes": {}},
               {"name": "analyze.llm_fill", "start_ms": 3, "duration_ms": 900, "status": "ok",
                "attributes": {"gen_ai.request.model": "HCX-DASH-002", "gen_ai.usage.input_tokens": 10}}]
    output = type("Out", (), {"artifact": type("A", (), {"spans": records})(), "content": "{}", "tool_call_id": "c"})()
    spans.on_tool_end(output, run_id=tool)
    by_name = {s.name: s for s in memory.get_finished_spans()}
    assert by_name["analyze.rules"].parent.span_id == by_name["plan_rules"].context.span_id
    assert by_name["analyze.rules"].status.status_code != StatusCode.ERROR
    assert by_name["analyze.rules"].attributes["kosis.step.handoff"] is True
    llm = by_name["analyze.llm_fill"]
    assert llm.parent.span_id == by_name["plan_fill_llm"].context.span_id
    assert llm.start_time == by_name["plan_fill_llm"].start_time and llm.attributes["gen_ai.operation.name"] == "chat"
