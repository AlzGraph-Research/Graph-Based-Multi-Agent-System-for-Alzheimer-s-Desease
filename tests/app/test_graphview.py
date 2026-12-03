import networkx as nx

from alzgraph.app.graphview import COLORS, to_html


def _g():
    g = nx.Graph()
    g.add_node("a", node_type="gene", label="<b>x</b></script>", is_seed=False, novel=False)
    g.add_node("s", node_type="gene", label="SEED", is_seed=True, novel=False)
    g.add_node("p", node_type="pathway", label="Path", is_seed=False, novel=False)
    g.add_edge("a", "s")
    g.add_edge("s", "p")
    return g


def test_to_html_escapes_labels():
    out = to_html(_g())
    assert "<b>x</b>" not in out
    assert "</script></script>" not in out
    # pyvis json-encodes the ampersand as a unicode escape, so accept either spelling
    assert "&lt;b&gt;" in out or r"\u0026lt;b\u0026gt;" in out


def test_to_html_colours():
    assert COLORS["seed"] == "#d62728"
    assert "#d62728" in to_html(_g())


def test_to_html_hostile_node_id():
    g = nx.Graph()
    bad = "</script><img src=x onerror=alert(1)>"
    g.add_node(bad, node_type="gene", label="L", is_seed=False, novel=False)
    g.add_node("s", node_type="gene", label="S", is_seed=True, novel=False)
    g.add_edge(bad, "s")
    out = to_html(g)
    assert "</script><img" not in out
    assert "<img src=x" not in out
