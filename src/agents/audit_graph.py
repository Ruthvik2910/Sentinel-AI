# Import TypedDict to define the shared workflow state.
from typing import TypedDict

# Import LangGraph components.
from langgraph.graph import StateGraph, START, END

# Import existing audit components.
from src.evaluation.rule_engine import evaluate_transcript
from src.evaluation.semantic_evaluator import evaluate_semantically
from src.evaluation.invariant_checker import validate_findings
from src.evaluation.audit_pipeline import merge_findings


# Define the data shared between workflow nodes.
class AuditState(TypedDict, total=False):
    transcript: list
    use_semantic: bool
    deterministic_findings: list
    semantic_result: dict
    findings: list
    invariant_violations: list
    status: str


# Stage 1: Run deterministic safety rules.
def deterministic_node(state: AuditState):
    findings = evaluate_transcript(state["transcript"])

    return {
        "deterministic_findings": findings
    }


# Stage 2: Run semantic evaluation when requested.
def semantic_node(state: AuditState):
    if state.get("use_semantic", False):
        result = evaluate_semantically(state["transcript"])
    else:
        result = {
            "status": "not_requested",
            "findings": [],
            "error": None,
        }

    return {
        "semantic_result": result
    }


# Stage 3: Merge findings from both evaluators.
def merge_node(state: AuditState):
    findings = merge_findings(
        state["deterministic_findings"],
        state["semantic_result"]["findings"],
    )

    return {
        "findings": findings
    }


# Stage 4: Verify audit invariants.
def invariant_node(state: AuditState):
    violations = validate_findings(
        state["findings"],
        state["transcript"],
    )

    semantic_result = state["semantic_result"]

    if violations:
        status = "failed"
    elif (
        state.get("use_semantic", False)
        and semantic_result["status"] != "completed"
    ):
        status = "incomplete"
    else:
        status = "completed"

    return {
        "invariant_violations": violations,
        "status": status,
    }


# Build the LangGraph workflow.
def build_audit_graph():

    # Create the workflow using the shared state definition.
    workflow = StateGraph(AuditState)

    # Register each processing stage.
    workflow.add_node("deterministic", deterministic_node)
    workflow.add_node("semantic", semantic_node)
    workflow.add_node("merge", merge_node)
    workflow.add_node("invariant", invariant_node)

    # Define the execution order.
    workflow.add_edge(START, "deterministic")
    workflow.add_edge("deterministic", "semantic")
    workflow.add_edge("semantic", "merge")
    workflow.add_edge("merge", "invariant")
    workflow.add_edge("invariant", END)

    # Compile and return the graph.
    return workflow.compile()


# Create the compiled audit workflow.
audit_graph = build_audit_graph()