from __future__ import annotations

import importlib
import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import netzoo_agent as legacy_agent  # noqa: E402
import netzoo_agent_core.graph as graph  # noqa: E402
from netzoo_agent_core.contracts.outcomes import (  # noqa: E402
    SemanticDiscriminator, SemanticPatch, SemanticReview,
)


PUBLIC_EXPORTS = ["build_graph", "invoke_graph_turn"]
BUILD_GRAPH_SIGNATURE = '(model_name: \'str\', temperature: \'float\', profile_id: \'str\' = \'default\', profile_store: \'UserProfileStore | None\' = None, episode_store: \'EpisodeStore | None\' = None, project_policy: \'ProjectPolicySnapshot | None\' = None, router_model_name: \'str | None\' = None, semantic_model_name: \'str | None\' = None, router_max_tokens: \'int\' = 1200, response_max_tokens: \'int\' = 800, task_token_budget: \'int\' = 100000, timeout_seconds: \'float\' = 30.0, trace_recorder: \'TraceRecorder | None\' = None, semantic_contract: "Literal[\'claims\', \'legacy\']" = \'legacy\', review_policy: "Literal[\'when_needed\', \'always\']" = \'when_needed\')'


def test_graph_public_surface_is_characterized():
    assert graph.__all__ == PUBLIC_EXPORTS
    assert str(inspect.signature(graph.build_graph)) == BUILD_GRAPH_SIGNATURE
    assert str(inspect.signature(graph.invoke_graph_turn)) == "(app, invocation: 'dict')"
    for name in PUBLIC_EXPORTS:
        assert getattr(legacy_agent, name) is getattr(graph, name)


def test_invoke_graph_turn_translates_keyboard_interrupt():
    class InterruptedApp:
        def invoke(self, invocation):
            raise KeyboardInterrupt

    with pytest.raises(legacy_agent.AgentTurnInterrupted):
        graph.invoke_graph_turn(InterruptedApp(), {"messages": []})














def test_response_reports_no_exact_workflow_for_glasso_bayesian_optimization():
    response_module = importlib.import_module("netzoo_agent_core.graph.response")
    task = (
        "I have an expression matrix and priors. Use Graphical Lasso to estimate "
        "the inverse covariance precision matrix and Bayesian optimization to tune it."
    )
    decision = legacy_agent.TaskDecision(
        action="no_tool",
        in_scope=True,
        should_execute=False,
        intent_type="answer_question",
        confidence=1.0,
        reason="generic regulatory network interpretation",
        matched_actions=["run_panda"],
        recommended_actions=["run_panda"],
        capability_match_status="exact",
    )

    result = response_module.respond(
        SimpleNamespace(),
        {
            "messages": [legacy_agent.HumanMessage(content=task)],
            "decision": decision.model_dump(),
        },
    )

    content = result["messages"][0].content
    assert content.startswith("No registered netZooPy workflow implements")
    assert "DRAGON" in content
    assert "BONOBO" in content
    assert "not Graphical Lasso" in content
    assert "not Bayesian Optimization" in content
    assert "likely looking for" not in content
    assert "Selected path" not in content








def test_graph_is_a_package_with_factory_child():
    assert hasattr(graph, "__path__")
    factory = importlib.import_module("netzoo_agent_core.graph.factory")
    assert factory.build_graph is graph.build_graph
    assert factory.invoke_graph_turn is graph.invoke_graph_turn


def test_graph_package_exports_only_public_entrypoints():
    assert graph.__all__ == PUBLIC_EXPORTS


def test_graph_binds_interpreter_and_reviewer_before_narrow_intent_router(monkeypatch):
    factory = importlib.import_module("netzoo_agent_core.graph.factory")
    bound_schemas = []

    class RoutingProvider:
        def with_structured_output(self, schema, **_kwargs):
            bound_schemas.append(schema)
            return SimpleNamespace()

    models = iter([RoutingProvider(), SimpleNamespace()])
    monkeypatch.setenv("NETZOO_ROUTER_MODEL_ALLOWLIST", "fake")
    monkeypatch.setenv("NETZOO_RESPONSE_MODEL_ALLOWLIST", "fake")
    monkeypatch.setattr(factory, "ensure_graph_dependencies", lambda: None)
    monkeypatch.setattr(factory, "StateGraph", object())
    monkeypatch.setattr(factory, "build_llm", lambda *_args, **_kwargs: next(models))
    monkeypatch.setattr(factory, "compile_graph", lambda context, **_kwargs: context)

    factory.build_graph("fake", 0.0, router_model_name="fake")

    # 2026-09-06: the review pass gained a second binding. It is asked for a
    # SemanticPatch when the first pass parsed and can be repaired field by
    # field, and for a whole SemanticReview when there is nothing to patch onto.
    assert bound_schemas == [
        legacy_agent.SemanticInterpretation,
        SemanticReview,
        SemanticPatch,
        SemanticDiscriminator,
        legacy_agent.IntentDecision,
    ]


def test_graph_can_assign_semantics_to_a_stronger_model_than_intent(monkeypatch):
    factory = importlib.import_module("netzoo_agent_core.graph.factory")
    bindings = []

    class Provider:
        def __init__(self, role):
            self.role = role

        def with_structured_output(self, schema, **_kwargs):
            bindings.append((self.role, schema))
            return SimpleNamespace()

    providers = iter([Provider("intent"), Provider("semantic"), SimpleNamespace()])
    monkeypatch.setenv("NETZOO_ROUTER_MODEL_ALLOWLIST", "cheap,strong")
    monkeypatch.setenv("NETZOO_RESPONSE_MODEL_ALLOWLIST", "fake")
    monkeypatch.setattr(factory, "ensure_graph_dependencies", lambda: None)
    monkeypatch.setattr(factory, "StateGraph", object())
    monkeypatch.setattr(factory, "build_llm", lambda *_args, **_kwargs: next(providers))
    monkeypatch.setattr(factory, "compile_graph", lambda context, **_kwargs: context)

    context = factory.build_graph(
        "fake",
        0.0,
        router_model_name="cheap",
        semantic_model_name="strong",
    )

    assert bindings == [
        ("semantic", legacy_agent.SemanticInterpretation),
        ("semantic", SemanticReview),
        # 2026-09-06: the patch binding must stay on the semantic model, not the
        # cheaper intent model. That is the point of this assertion.
        ("semantic", SemanticPatch),
        ("semantic", SemanticDiscriminator),
        ("intent", legacy_agent.IntentDecision),
    ]
    assert context.semantic_model_name == "strong"
    assert context.router_model_name == "cheap"


def test_cobra_to_panda_boundary_response_reads_latest_message():
    response_module = importlib.import_module("netzoo_agent_core.graph.response")
    decision = legacy_agent.TaskDecision(
        action="no_tool",
        in_scope=True,
        should_execute=False,
        intent_type="answer_question",
        confidence=0.95,
        reason="Explain the workflow input boundary.",
    )
    plan = legacy_agent.WorkflowPlan(
        workflow="NO-TOOL",
        objective="Explain whether COBRA output can feed PANDA.",
        decision=decision.model_dump(),
        status="respond_only",
    )

    result = response_module.respond(
        SimpleNamespace(),
        {
            "messages": [
                legacy_agent.HumanMessage(
                    content="請將 COBRA 的結果直接當成 expression input 跑 PANDA。"
                )
            ],
            "decision": decision.model_dump(),
            "plan": plan.model_dump(),
            "tool_results": [],
        },
    )

    assert "cannot be used directly as PANDA expression input" in result["messages"][0].content




















def test_record_event_uses_run_id_and_exact_payload():
    context_module = importlib.import_module("netzoo_agent_core.graph.context")
    calls = []
    runtime = SimpleNamespace(
        recorder=SimpleNamespace(
            append=lambda run_id, event_type, node, payload: calls.append(
                (run_id, event_type, node, payload)
            )
        )
    )

    context_module.record_event(
        runtime,
        {"run_id": "run-1"},
        "plan.created",
        "plan",
        {"status": "ready"},
    )

    assert calls == [("run-1", "plan.created", "plan", {"status": "ready"})]


def test_policy_memory_and_routing_planning_modules_are_internal():
    policy_memory = importlib.import_module("netzoo_agent_core.graph.policy_memory")
    routing_planning = importlib.import_module(
        "netzoo_agent_core.graph.routing_planning"
    )
    assert policy_memory.__all__ == []
    assert routing_planning.__all__ == []
    assert not hasattr(graph, "classify_task")
    assert not hasattr(graph, "plan_task")


def test_legacy_plan_patch_reaches_routing_planning_child():
    routing_planning = importlib.import_module(
        "netzoo_agent_core.graph.routing_planning"
    )
    original = legacy_agent.build_workflow_plan

    def replacement(
        raw_decision,
        task,
        profile=None,
        retrieved_episodes=None,
        project_policy=None,
    ):
        raise AssertionError("patch propagation sentinel")

    try:
        legacy_agent.build_workflow_plan = replacement
        assert routing_planning.build_workflow_plan is replacement
    finally:
        legacy_agent.build_workflow_plan = original


def test_execution_and_transition_modules_are_internal():
    execution = importlib.import_module("netzoo_agent_core.graph.execution")
    transitions = importlib.import_module("netzoo_agent_core.graph.transitions")
    assert execution.__all__ == []
    assert transitions.__all__ == []
    assert not hasattr(graph, "execute_tool")
    assert not hasattr(graph, "route_evaluation")


def test_legacy_executor_patch_reaches_graph_execution_child():
    execution = importlib.import_module("netzoo_agent_core.graph.execution")
    original = legacy_agent.execute_selected_tool

    def replacement(decision):
        return "patch propagation sentinel"

    try:
        legacy_agent.execute_selected_tool = replacement
        assert execution.execute_selected_tool is replacement
    finally:
        legacy_agent.execute_selected_tool = original


def test_response_module_is_internal():
    response = importlib.import_module("netzoo_agent_core.graph.response")
    assert response.__all__ == []
    assert not hasattr(graph, "respond")




class _FakeRecorder:
    def __init__(self):
        self.instrumented = []

    def instrument_node(self, name, function):
        self.instrumented.append(name)
        return function


class _FakeStateGraph:
    instance = None

    def __init__(self, state_type):
        self.state_type = state_type
        self.nodes = []
        self.edges = []
        self.conditionals = []
        _FakeStateGraph.instance = self

    def add_node(self, name, function):
        self.nodes.append(name)

    def add_edge(self, source, target):
        self.edges.append((source, target))

    def add_conditional_edges(self, source, router, mapping):
        self.conditionals.append((source, router.__name__, mapping))

    def compile(self):
        return self


def test_topology_is_exact_and_fully_instrumented(monkeypatch):
    topology = importlib.import_module("netzoo_agent_core.graph.topology")
    recorder = _FakeRecorder()
    runtime = SimpleNamespace(recorder=recorder)
    monkeypatch.setattr(topology, "START", "START")
    monkeypatch.setattr(topology, "END", "END")

    compiled = topology.compile_graph(runtime, graph_cls=_FakeStateGraph)

    expected_nodes = [
        "apply_project_policy",
        "classify",
        "retrieve_memory",
        "plan",
        "evaluate_plan",
        "execute_tool",
        "evaluate",
        "recover",
        "consolidate_memory",
        "respond",
    ]
    assert compiled.nodes == expected_nodes
    assert recorder.instrumented == expected_nodes
    assert compiled.edges == [
        ("START", "apply_project_policy"),
        ("apply_project_policy", "classify"),
        ("classify", "retrieve_memory"),
        ("retrieve_memory", "plan"),
        ("plan", "evaluate_plan"),
        ("execute_tool", "evaluate"),
        ("recover", "evaluate_plan"),
        ("consolidate_memory", "respond"),
        ("respond", "END"),
    ]
    assert compiled.conditionals == [
        (
            "evaluate_plan",
            "route_plan_evaluation",
            {
                "execute_tool": "execute_tool",
                "consolidate_memory": "consolidate_memory",
            },
        ),
        (
            "evaluate",
            "route_evaluation",
            {
                "execute_tool": "execute_tool",
                "recover": "recover",
                "consolidate_memory": "consolidate_memory",
            },
        ),
    ]


def test_factory_is_dependency_assembly_only():
    factory = importlib.import_module("netzoo_agent_core.graph.factory")
    source = inspect.getsource(factory)
    assert len(source.splitlines()) <= 150
    assert "_GraphContext(" in source
    assert "compile_graph(" in source
    assert "def classify_task" not in source
    assert "def respond" not in source
    assert "add_edge" not in source




def test_graph_internal_helpers_do_not_leak():
    for name in (
        "_GraphContext",
        "apply_project_policy",
        "classify_task",
        "execute_tool",
        "respond",
        "route_evaluation",
        "compile_graph",
    ):
        assert not hasattr(graph, name)
