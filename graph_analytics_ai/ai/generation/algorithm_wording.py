"""
Reads a request's wording for the algorithms it names.

Kept apart from the use case generator so the names people use are listed in one
place, including those of algorithms the engine does not have: a request for one
must be reported as substituted, not mistaken for a request that names nothing.
"""

import re
from typing import List

# Name to report, and how people write it. The first five are AlgorithmType values.
_NAMES = [
    ("pagerank", r"\bpage[\s_-]?rank\b"),
    ("label_propagation", r"\blabel[\s_-]?prop(?:agation)?\b"),
    (
        "scc",
        r"\bscc\b|\bstrongly(?:[\s/]+(?:(?:and|or)\s+)?weakly)?[\s_-]+connected\b(?:[\s_-]components?\b)?",
    ),
    (
        "wcc",
        r"\bwcc\b|\bweakly(?:[\s/]+(?:(?:and|or)\s+)?strongly)?[\s_-]+connected\b(?:[\s_-]components?\b)?"
        r"|(?<!strongly[\s_-])\bconnected[\s_-]components?\b",
    ),
    ("betweenness", r"\bbetweenn?ess\b"),
    # Not in the engine.
    ("louvain", r"\blouvain\b"),
    ("leiden", r"\bleiden\b"),
    ("modularity", r"\bmodularity\b"),
    ("triangle counting", r"\btriangle[\s_-]count(?:s|ing)?\b"),
    ("k-core", r"\bk[\s_-]?cores?\b"),
    ("shortest path", r"\bshortest[\s_-]paths?\b|\bdijkstra\b"),
    ("closeness", r"\bcloseness\b"),
    ("eigenvector", r"\beigenvector\b"),
    ("degree centrality", r"\bdegree[\s_-]centrality\b"),
]
_PATTERNS = [(name, re.compile(pattern, re.IGNORECASE)) for name, pattern in _NAMES]

# "Do not use PageRank" must not select PageRank.
_NEGATION = re.compile(
    r"\b(?:not(?!\s+(?:only|just)\b)|no|never|neither|nor|without|except|avoid|skip"
    r"|omit|ignore|exclud(?:e|ing)|don['’]t|rather\s+than|instead\s+of)\b",
    re.IGNORECASE,
)
# "PageRank is not suitable"
_REFUSED_AFTER = re.compile(r"\s+(?:is|are|was)(?:\s+not|n['’]t)\b", re.IGNORECASE)
_CLAUSE_END = re.compile(r"[.;,:\n]|\b(?:but|so|and\s+(?:run|use))\b", re.IGNORECASE)
_REACH = 30

# "The key accounts in each connected component" asks for a ranking, not for components.
_SCOPE = re.compile(
    r"\b(?:within|inside|in)\s+(?:an?|each|every|one|specific|the)\s+(?:\w+\s+)?$",
    re.IGNORECASE,
)


def named_algorithms(text: str) -> List[str]:
    """Algorithms ``text`` asks for by name, in the order it mentions them."""
    found = []
    for name, pattern in _PATTERNS:
        for match in pattern.finditer(text or ""):
            before = text[max(0, match.start() - _REACH) : match.start()]
            refused = _is_negated(before) or _REFUSED_AFTER.match(text, match.end())
            if not (refused or _is_scope(before, match.group())):
                found.append((match.start(), name))
                break
    return [name for _, name in sorted(found)]


def _is_negated(before: str) -> bool:
    return bool(_NEGATION.search(_CLAUSE_END.split(before)[-1]))


def _is_scope(before: str, name: str) -> bool:
    return name.lower().endswith("component") and bool(_SCOPE.search(before))
