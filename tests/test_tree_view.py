from __future__ import annotations

import pytest

import pywing.ui.protocol as p
from pywing.ui import Icon, KeyEvent, Row, TreeNode, TreeView
from pywing.ui.events import PointerEvent


def _sample_dicts() -> list[dict]:
    return [
        {
            "label": "dir1",
            "children": [
                {"label": "file1", "children": [{"label": "deep"}]},
                {"label": "file2"},
            ],
        },
        {"label": "dir2", "children": [{"label": "other"}]},
    ]


def test_tree_node_conversion_and_auto_keys() -> None:
    node = TreeNode("root", data={"x": 1}, children=[TreeNode("c")])
    assert node.label == "root" and node.data == {"x": 1}
    assert len(node.children) == 1 and node.key is None

    tree = TreeView(_sample_dicts(), expand_all=True)
    roots = tree.nodes
    assert all(isinstance(r, TreeNode) for r in roots)
    assert roots[0].key == "0"
    assert roots[0].children[0].key == "0/0"
    assert roots[0].children[0].children[0].key == "0/0/0"
    # Mapping default data preserves original dict reference.
    assert isinstance(roots[0].data, dict) and roots[0].data["label"] == "dir1"
    # expand_all=True expands all parent nodes: 2 roots + 3 children + 1 deep = 6
    assert tree.visible_count == 6


def test_tree_expand_collapse_and_initial_flags() -> None:
    tree = TreeView(_sample_dicts(), expand_all=True)
    tree.collapse_all()
    assert tree.visible_count == 2
    assert [n.label for n in tree.visible_nodes] == ["dir1", "dir2"]

    tree.expand("0")
    assert tree.visible_count == 4  # dir1 + 2 children + dir2 (file1 collapsed)
    tree.toggle("0/0")
    assert tree.visible_count == 5
    tree.toggle("0")  # collapse dir1
    assert tree.visible_count == 2
    tree.collapse("missing")
    tree.toggle("missing")

    tree.expand_all()
    assert tree.visible_count == 6

    # expand_all=False uses node.expanded flags.
    nodes = [
        TreeNode("p", expanded=True, children=[TreeNode("c")]),
        TreeNode("q", expanded=False, children=[TreeNode("c2")]),
    ]
    partial = TreeView(nodes, expand_all=False)
    assert [n.label for n in partial.visible_nodes] == ["p", "c", "q"]

    partial.expanded_keys.set(set())
    assert partial.visible_count == 2


def test_tree_selection_activate_keyboard_and_render() -> None:
    selected: list[TreeNode] = []
    activated: list[TreeNode] = []
    tree = TreeView(
        _sample_dicts(),
        expand_all=True,
        on_select=selected.append,
        on_activate=activated.append,
    )
    tree.set_selected("0/0")
    assert tree.selected_node is not None and tree.selected_node.label == "file1"
    assert selected[-1].label == "file1"
    tree.set_selected("does-not-exist")
    assert tree.selected_node.label == "file1"

    tree.activate("0")
    assert tree.selected_key.value == "0"
    assert activated[-1].label == "dir1"
    assert tree.expanded_keys.value != set() or "0" not in tree.expanded_keys.value
    # dir1 was expanded and activate toggled it closed.
    assert "0" not in tree.expanded_keys.value

    tree.set_selected("0")
    tree.expand("0")
    assert tree._on_tree_key(KeyEvent(40, 0)) is True
    assert tree.selected_node.label == "file1"
    tree.set_selected("0")
    tree.collapse("0")
    tree.set_selected("0")
    tree._on_tree_key(KeyEvent(39, 0))  # right expands collapsed dir1
    assert "0" in tree.expanded_keys.value
    tree.set_selected("0")
    tree._on_tree_key(KeyEvent(37, 0))  # left collapses dir1
    assert "0" not in tree.expanded_keys.value
    tree.set_selected(tree.nodes[0].key)
    tree.collapse_all()
    tree.set_selected(tree.nodes[0].key)
    for _ in range(5):
        tree._on_tree_key(KeyEvent(38, 0))  # Up clamps at first row
    assert tree.selected_node.key == tree.nodes[0].key

    row_el = tree.list.child(tree._flat_signal.value[0])
    assert isinstance(row_el, Row)
    assert row_el.properties[p.PROP_ROLE] == "treeitem"
    toggle_col = row_el.children[1]
    assert toggle_col.properties[p.PROP_ROLE] == "tree-toggle"
    assert isinstance(toggle_col.children[0], Icon)
    assert toggle_col.children[0].properties[p.PROP_ICON] == "chevron-right"

    # Pointer down selects node and returns False for bubbling.
    handler = row_el.handlers["pointer"]
    assert handler(PointerEvent(10, 10, 1, 0, "down")) is False

    with pytest.raises(ValueError):
        TreeView([], row_height=0)
    with pytest.raises(ValueError):
        TreeView([], indent=-1)
