import ast
import os
from typing import Literal, NotRequired, TypedDict, cast

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from .agents.coder_agent import write_code
from .agents.reviewer_agent import review_code
from .agents.spec_agent import write_spec
from .sandbox import TOKEN_BUCKET_ACCEPTANCE
from .schemas import CodeArtifact, QAReport, SpecArtifact

MAX_ATTEMPTS = 4
TOKEN_BUCKET_INTERFACES = (
    "TokenBucket(capacity: int, refill_rate: float, clock: Callable[[], int])\n"
    "TokenBucket.try_consume(self, tokens: int = 1) -> bool"
)


class SquadState(TypedDict):
    feature_request: str
    spec: NotRequired[SpecArtifact]
    code: NotRequired[CodeArtifact]
    qa: NotRequired[QAReport]


class SquadResult(TypedDict):
    feature_request: str
    spec: SpecArtifact
    code: CodeArtifact
    qa: QAReport


def _inject_token_bucket_bug(code: CodeArtifact) -> CodeArtifact:
    """Replace the demo's token check with unconditional approval."""
    tree = ast.parse(code.implementation_code)
    for statement in tree.body:
        if isinstance(statement, ast.ClassDef) and statement.name == "TokenBucket":
            for member in statement.body:
                if isinstance(member, ast.FunctionDef) and member.name == "try_consume":
                    member.body = [ast.Return(value=ast.Constant(value=True))]
                    return code.model_copy(update={"implementation_code": ast.unparse(tree)})
    raise ValueError("The demo implementation must define TokenBucket.try_consume.")


def build_graph(
    model_name: str | None = None,
    *,
    model: ChatOpenAI | None = None,
    inject_token_bucket_bug: bool = False,
    token_bucket_acceptance: bool = False,
) -> CompiledStateGraph:
    if model is None:
        load_dotenv(override=False)
        model = ChatOpenAI(model=model_name or os.getenv("OPENAI_MODEL", "gpt-4o-mini"))

    def spec_node(state: SquadState) -> dict[str, SpecArtifact]:
        spec = write_spec(model, state["feature_request"])
        if token_bucket_acceptance:
            # The fixed suite defines the built-in demo's public interface.
            spec = spec.model_copy(update={"interfaces": TOKEN_BUCKET_INTERFACES})
        return {"spec": spec}

    def coder_node(state: SquadState) -> dict[str, CodeArtifact]:
        spec = state.get("spec")
        if spec is None:
            raise ValueError("Coder requires a spec from the Spec node.")
        previous_code = state.get("code")
        iteration = previous_code.iteration + 1 if previous_code else 1
        code = write_code(
            model, spec, iteration, previous_code, state.get("qa"),
            acceptance_reference=TOKEN_BUCKET_ACCEPTANCE if token_bucket_acceptance else None,
        )
        if inject_token_bucket_bug and iteration == 1:
            code = _inject_token_bucket_bug(code)
        return {"code": code}

    def reviewer_node(state: SquadState) -> dict[str, QAReport]:
        spec = state.get("spec")
        code = state.get("code")
        if spec is None or code is None:
            raise ValueError("Reviewer requires both spec and code artifacts.")
        report = review_code(spec, code, token_bucket_acceptance=token_bucket_acceptance)
        if report.status == "NEEDS_REVISION" and code.iteration >= MAX_ATTEMPTS:
            report = report.model_copy(update={"status": "MAX_CYCLES_EXCEEDED"})
        return {"qa": report}

    def next_step(state: SquadState) -> Literal["coder", "finish"]:
        report = state.get("qa")
        if report is None:
            raise ValueError("Routing requires a QA report from the Reviewer node.")
        return "coder" if report.status == "NEEDS_REVISION" else "finish"

    graph = StateGraph(SquadState)
    graph.add_node("spec", spec_node)
    graph.add_node("coder", coder_node)
    graph.add_node("reviewer", reviewer_node)
    graph.add_edge(START, "spec")
    graph.add_edge("spec", "coder")
    graph.add_edge("coder", "reviewer")
    graph.add_conditional_edges("reviewer", next_step, {"coder": "coder", "finish": END})
    return graph.compile()


def run_squad(
    feature_request: str,
    model_name: str | None = None,
    *,
    model: ChatOpenAI | None = None,
) -> SquadResult:
    result = build_graph(model_name, model=model).invoke({"feature_request": feature_request})
    # The graph can only reach END after Spec, Coder, and Reviewer have run.
    return cast(SquadResult, result)
