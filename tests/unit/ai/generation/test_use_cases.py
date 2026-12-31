"""
Unit tests for use case generator.
"""

import asyncio

import pytest

from graph_analytics_ai.ai.agents.base import AgentMessage, AgentState
from graph_analytics_ai.ai.agents.specialized import RequirementsAgent
from graph_analytics_ai.ai.documents.models import (
    Document,
    DocumentMetadata,
    DocumentType,
    ExtractedRequirements,
    Objective,
    Priority,
    Requirement,
    RequirementType,
)
from graph_analytics_ai.ai.generation.use_cases import (
    UseCaseGenerator,
    UseCaseType,
    generate_use_cases,
)
from graph_analytics_ai.ai.schema.models import SchemaAnalysis


class TestUseCaseGenerator:
    """Test UseCaseGenerator behaviors."""

    def test_generate_from_objectives(self, sample_extracted_requirements):
        """Test generating use cases from objectives."""
        gen = UseCaseGenerator(max_use_cases=10)
        use_cases = gen.generate(sample_extracted_requirements)

        assert len(use_cases) > 0

        # Should have IDs
        for uc in use_cases:
            assert uc.id.startswith("UC-")
            assert uc.title != ""
            assert uc.description != ""

    def test_generate_with_schema_analysis(
        self, sample_extracted_requirements, sample_graph_schema
    ):
        """Test generating use cases with schema analysis."""
        from graph_analytics_ai.ai.schema.models import SchemaAnalysis

        analysis = SchemaAnalysis(
            schema=sample_graph_schema,
            description="Test graph",
            domain="test-domain",
            key_entities=["users"],
            key_relationships=["follows"],
            suggested_analyses=[
                {
                    "type": "pagerank",
                    "title": "PageRank",
                    "reason": "Find influential users",
                },
                {
                    "type": "community_detection",
                    "title": "Communities",
                    "reason": "Find clusters",
                },
            ],
            complexity_score=4.0,
        )

        # Suggestions are for a run nobody gave requirements to.
        sample_extracted_requirements.documents = []
        gen = UseCaseGenerator(max_use_cases=10)
        use_cases = gen.generate(
            sample_extracted_requirements, schema_analysis=analysis
        )

        assert len(use_cases) > 0

        # Should include schema-derived use cases
        schema_uc = [uc for uc in use_cases if uc.id.startswith("UC-S")]
        assert len(schema_uc) > 0

        # Check one has the right properties
        pagerank_uc = next((uc for uc in schema_uc if "PageRank" in uc.title), None)
        assert pagerank_uc is not None
        assert pagerank_uc.use_case_type == UseCaseType.CENTRALITY

    def test_max_use_cases_limit(self, sample_extracted_requirements):
        """Test that max_use_cases limit is respected."""
        gen = UseCaseGenerator(max_use_cases=3)
        use_cases = gen.generate(sample_extracted_requirements)

        assert len(use_cases) <= 3

    def test_generate_use_cases_helper(self, sample_extracted_requirements):
        """Test convenience function."""
        use_cases = generate_use_cases(sample_extracted_requirements, max_use_cases=5)

        assert isinstance(use_cases, list)
        assert len(use_cases) <= 5


class TestUseCaseTypeInference:
    """Test use case type inference logic."""

    def test_infer_centrality(self):
        """Test inferring centrality use case."""
        gen = UseCaseGenerator()

        uc_type = gen._named_use_case_type("Find the most influential users")
        assert uc_type == UseCaseType.CENTRALITY

        uc_type = gen._named_use_case_type("Rank nodes by importance")
        assert uc_type == UseCaseType.CENTRALITY

    def test_infer_community(self):
        """Test inferring community detection."""
        gen = UseCaseGenerator()

        uc_type = gen._named_use_case_type("Identify user communities")
        assert uc_type == UseCaseType.COMMUNITY

        uc_type = gen._named_use_case_type("Segment customers into groups")
        assert uc_type == UseCaseType.COMMUNITY

    def test_infer_pathfinding(self):
        """Test inferring pathfinding use case."""
        gen = UseCaseGenerator()

        uc_type = gen._named_use_case_type("Find shortest path between nodes")
        assert uc_type == UseCaseType.PATHFINDING

        uc_type = gen._named_use_case_type("Route connections efficiently")
        assert uc_type == UseCaseType.PATHFINDING

    def test_infer_anomaly(self):
        """Test inferring anomaly detection."""
        gen = UseCaseGenerator()

        uc_type = gen._named_use_case_type("Detect fraudulent transactions")
        assert uc_type == UseCaseType.ANOMALY

        uc_type = gen._named_use_case_type("Identify unusual patterns and risks")
        assert uc_type == UseCaseType.ANOMALY

    def test_map_algorithm_to_type(self):
        """Test mapping algorithm names to types."""
        gen = UseCaseGenerator()

        assert gen._map_algorithm_to_type("pagerank") == UseCaseType.CENTRALITY
        assert (
            gen._map_algorithm_to_type("community_detection") == UseCaseType.COMMUNITY
        )
        assert gen._map_algorithm_to_type("shortest_path") == UseCaseType.PATHFINDING


class TestUseCaseContent:
    """Test use case content and properties."""

    def test_use_case_from_objective(self, sample_extracted_requirements):
        """Test creating use case from objective."""
        gen = UseCaseGenerator()

        obj = sample_extracted_requirements.objectives[0]
        uc = gen._use_case_from_objective(obj, sample_extracted_requirements)

        assert uc is not None
        assert uc.id.startswith("UC-")
        assert uc.title == obj.title
        assert uc.description == obj.description
        assert uc.priority == obj.priority
        assert uc.related_requirements == obj.related_requirements

    def test_use_case_includes_data_needs(
        self, sample_extracted_requirements, sample_graph_schema
    ):
        """Test that use cases include data needs from schema."""
        from graph_analytics_ai.ai.schema.models import SchemaAnalysis

        analysis = SchemaAnalysis(
            schema=sample_graph_schema,
            description="Test",
            domain="test",
            key_entities=["users", "products"],
            key_relationships=["follows"],
            suggested_analyses=[
                {"type": "pagerank", "title": "PageRank", "reason": "Test"}
            ],
            complexity_score=4.0,
        )

        sample_extracted_requirements.documents = []
        gen = UseCaseGenerator()
        use_cases = gen.generate(
            sample_extracted_requirements, schema_analysis=analysis
        )

        # Schema-derived use cases should have data needs
        schema_uc = [uc for uc in use_cases if uc.id.startswith("UC-S")]
        assert schema_uc
        assert any(len(uc.data_needs) > 0 for uc in schema_uc)


RANK = "Rank the most influential customers"
CLUSTER = "Detect customer communities"
FUNCTIONAL, HIGH = RequirementType.FUNCTIONAL, Priority.HIGH


class TestWhatWasAskedForComesFirst:
    """FR-18: a run executes only the first few use cases, and each starts a
    billable engine. The system's suggestions used to be queued ahead of the
    user's own requirements, which then never ran."""

    @staticmethod
    def _plan(requirements, objectives, schema, *, documents=("brief",), **limits):
        """Ids planned for ``(text, type, priority)`` requirements and
        ``(text, linked requirement ids)`` objectives."""
        extracted = ExtractedRequirements(
            documents=[
                Document(DocumentMetadata(name, name, DocumentType.TEXT), content="")
                for name in documents
            ],
            requirements=[
                Requirement(f"REQ-00{i}", text, kind, priority)
                for i, (text, kind, priority) in enumerate(requirements, 1)
            ],
            objectives=[
                Objective(f"OBJ-00{i}", text, "", HIGH, related_requirements=linked)
                for i, (text, linked) in enumerate(objectives, 1)
            ],
        )
        analysis = SchemaAnalysis(
            schema=schema,
            description="",
            suggested_analyses=[
                {"type": "wcc", "title": "S1"},
                {"type": "pagerank", "title": "S2"},
            ],
        )
        use_cases = UseCaseGenerator(**limits).generate(extracted, analysis)
        return [
            uc.related_requirements[0] if uc.id.startswith("UC-R") else uc.id
            for uc in use_cases
        ]

    @pytest.mark.parametrize(
        "requirements, objectives, planned",
        [
            pytest.param([], [(RANK, [])], ["UC-001"], id="one ask, one analysis"),
            pytest.param(
                [(RANK, FUNCTIONAL, HIGH)],
                [(RANK, ["REQ-001"])],
                ["UC-001"],
                id="a requirement its objective answers is not run twice",
            ),
            pytest.param(
                [("Create a VIP program", FUNCTIONAL, HIGH)],
                [(CLUSTER, ["REQ-001"])],
                ["UC-001"],
                id="nor is a linked one that names no analysis",
            ),
            pytest.param(
                [(RANK, FUNCTIONAL, HIGH), (CLUSTER, FUNCTIONAL, HIGH)],
                [(RANK, ["REQ-001", "REQ-002"])],
                ["UC-001", "REQ-002"],
                id="a linked one that needs another algorithm is run",
            ),
            pytest.param(
                [(RANK, FUNCTIONAL, HIGH)],
                [(RANK, [])],
                ["UC-001", "REQ-001"],
                id="an unlinked one is run",
            ),
            pytest.param(
                [(RANK, FUNCTIONAL, HIGH), (CLUSTER, FUNCTIONAL, HIGH)],
                [],
                ["REQ-001", "REQ-002"],
                id="requirements alone, no suggestions",
            ),
            pytest.param(
                [(RANK, FUNCTIONAL, Priority.LOW), (CLUSTER, FUNCTIONAL, HIGH)],
                [],
                ["REQ-002"],
                id="low priority waits",
            ),
            pytest.param(
                [(RANK, FUNCTIONAL, Priority.UNKNOWN)],
                [],
                ["REQ-001"],
                id="unless it is all that was asked for",
            ),
            pytest.param(
                [
                    ("Comply with privacy rules", RequirementType.CONSTRAINT, HIGH),
                    ("Finish in an hour", RequirementType.NON_FUNCTIONAL, HIGH),
                    (RANK, FUNCTIONAL, HIGH),
                ],
                [],
                ["REQ-003"],
                id="constraints are not analyses",
            ),
            pytest.param(
                [("Comply with privacy rules", RequirementType.CONSTRAINT, HIGH)],
                [],
                ["UC-S01", "UC-S02"],
                id="nothing to analyze, so suggestions",
            ),
        ],
    )
    def test_the_plan(self, sample_graph_schema, requirements, objectives, planned):
        assert self._plan(requirements, objectives, sample_graph_schema) == planned

    def test_the_limit_applies_to_what_was_asked(self, sample_graph_schema):
        plan = self._plan(
            [(CLUSTER, FUNCTIONAL, HIGH)] * 3,
            [(RANK, [])],
            sample_graph_schema,
            max_use_cases=2,
        )

        assert plan == ["UC-001", "REQ-001"]

    @pytest.mark.parametrize("asynchronous", [False, True])
    def test_a_run_with_no_documents_still_gets_suggestions(
        self, sample_graph_schema, asynchronous
    ):
        """The agent's stand-in requirement must not displace a suggestion made
        for this graph."""
        agent = RequirementsAgent(llm_provider=object())
        state = AgentState()
        message = AgentMessage("test", "requirements", "task", {})
        if asynchronous:
            asyncio.run(agent.process_async(message, state))
        else:
            agent.process(message, state)
        analysis = SchemaAnalysis(
            schema=sample_graph_schema,
            description="",
            suggested_analyses=[{"type": "wcc", "title": "S1"}],
        )

        use_cases = UseCaseGenerator().generate(state.requirements, analysis)

        assert [uc.id for uc in use_cases] == ["UC-001", "UC-S01"]


class TestSuggestedAlgorithms:
    """FR-18a: the analyzer's suggestion type is free text, and a use case may
    name only algorithms the engine implements."""

    @staticmethod
    def _use_case(suggestion, schema):
        from graph_analytics_ai.ai.schema.models import SchemaAnalysis

        analysis = SchemaAnalysis(
            schema=schema, description="", suggested_analyses=[suggestion]
        )
        return UseCaseGenerator()._use_case_from_suggestion(
            suggestion, 0, None, analysis
        )

    @pytest.mark.parametrize(
        "suggested, algorithm",
        [
            ("wcc", "wcc"),
            ("Betweenness_Centrality", "betweenness"),
            ("label-propagation", "label_propagation"),
        ],
    )
    def test_a_supported_name_is_stored_in_the_engine_s_spelling(
        self, sample_graph_schema, suggested, algorithm
    ):
        use_case = self._use_case(
            {"type": suggested, "title": "T"}, sample_graph_schema
        )

        assert use_case.graph_algorithms == [algorithm]
        assert use_case.requested_algorithms == []

    @pytest.mark.parametrize(
        "suggested, algorithm",
        [
            ("centrality", "pagerank"),
            ("community_detection", "wcc"),
            ("shortest_path", "pagerank"),
            ("anomaly", "wcc"),
        ],
    )
    def test_an_unsupported_name_is_replaced_and_remembered(
        self, sample_graph_schema, suggested, algorithm
    ):
        use_case = self._use_case(
            {"type": suggested, "title": "T"}, sample_graph_schema
        )

        assert use_case.graph_algorithms == [algorithm]
        assert use_case.requested_algorithms == [suggested]

    def test_a_suggestion_naming_nothing_records_no_substitution(
        self, sample_graph_schema
    ):
        use_case = self._use_case({"title": "T"}, sample_graph_schema)

        assert use_case.graph_algorithms == ["pagerank"]
        assert use_case.requested_algorithms == []
