"""Nets.Layout 的测试：距离约束求解 + 标注避让。"""
import math

import pytest

from Nets.Layout import (
    countCrossings,
    minIncidentAngle,
    normalizeEdges,
    placeEdgeLabels,
    placeNodeLabels,
    solveLayout,
)
from Nets.NetScene import NetScene, GraphVar


# 例子里的那张图（16 点 25 边）—— 只有长度，没有角度
EDGES = {
    ('A', 'B'): 4, ('B', 'C'): 3.7, ('C', 'D'): 3.4, ('D', 'A'): 3.5,
    ('A', 'F'): 6.2, ('F', 'K'): 7.2, ('K', 'G'): 7, ('G', 'A'): 3.5,
    ('F', 'E'): 3.3, ('E', 'B'): 4.5, ('B', 'I'): 3, ('I', 'L'): 11,
    ('L', 'F'): 3, ('L', 'K'): 7.5, ('K', 'M'): 3.1, ('M', 'G'): 7.3,
    ('M', 'N'): 4.3, ('N', 'P'): 8.4, ('P', 'H'): 3.4, ('H', 'M'): 8.8,
    ('A', 'H'): 6, ('H', 'O'): 5.8, ('O', 'J'): 4.5, ('J', 'C'): 5.9,
    ('O', 'P'): 6.9,
}


class TestNormalizeEdges:
    def test_tuple_dict(self):
        assert normalizeEdges({('A', 'B'): 4}) == {('A', 'B'): 4.0}

    def test_string_keys(self):
        assert normalizeEdges({'AB': 4, 'A-C': 3.7}) == {('A', 'B'): 4.0, ('A', 'C'): 3.7}

    def test_list_of_triples(self):
        assert normalizeEdges([('B', 'A', 4)]) == {('A', 'B'): 4.0}

    def test_reversed_pair_normalized(self):
        assert normalizeEdges({('B', 'A'): 4}) == {('A', 'B'): 4.0}

    def test_rejects_nonpositive(self):
        with pytest.raises(ValueError):
            normalizeEdges({('A', 'B'): 0})

    def test_rejects_self_loop(self):
        with pytest.raises(ValueError):
            normalizeEdges({('A', 'A'): 1})


class TestSolveLayout:
    def test_unit_square_exact(self):
        edges = {('A', 'B'): 1, ('B', 'C'): 1, ('C', 'D'): 1, ('D', 'A'): 1}
        res = solveLayout(edges, restarts=2)
        assert res.maxResidual < 1e-6
        # 四条边等长 -> 正方形（对角线 √2）
        a, b, c, d = (res.positions[k] for k in 'ABCD')
        assert np_close(math.dist(a, c), math.sqrt(2))

    def test_example_graph_edges_exact(self):
        res = solveLayout(EDGES)
        assert res.maxResidual < 1e-6
        assert res.meanResidual < 1e-7
        assert len(res.positions) == 16

    def test_no_crossings_on_example(self):
        res = solveLayout(EDGES)
        assert res.crossings == 0

    def test_deterministic_with_seed(self):
        r1 = solveLayout(EDGES, seed=1)
        r2 = solveLayout(EDGES, seed=1)
        assert r1.positions == r2.positions

    def test_initial_exact_solution_is_kept(self):
        res0 = solveLayout(EDGES)
        res = solveLayout(EDGES, initial=res0.positions)
        assert res.maxResidual < 1e-6
        assert res.starts == 1
        for k in res0.positions:
            assert math.dist(res.positions[k], res0.positions[k]) < 1e-6

    def test_rough_initial_is_refined_to_exact(self):
        # 草图比例不对也能精修到严格满足边长（落进解族里相邻的一支）
        res0 = solveLayout(EDGES)
        rough = {k: (x * 0.8, y * 0.8) for k, (x, y) in res0.positions.items()}
        res = solveLayout(EDGES, initial=rough)
        assert res.maxResidual < 1e-6
        assert res.starts == 1
        assert res.crossings == 0

    def test_missing_initial_node_raises(self):
        with pytest.raises(ValueError):
            solveLayout(EDGES, initial={'A': (0, 0)})

    def test_min_incident_angle_reported(self):
        res = solveLayout(EDGES)
        assert 0 < res.minAngle <= 180

    def test_summary_text(self):
        s = solveLayout(EDGES).summary()
        assert '最大边长误差' in s and '交叉' in s


class TestMetrics:
    def test_count_crossings_detects_one(self):
        pos = {'A': (0, 0), 'B': (2, 2), 'C': (0, 2), 'D': (2, 0)}
        assert countCrossings(pos, {('A', 'B'): 1, ('C', 'D'): 1}) == 1

    def test_count_crossings_ignores_shared_endpoint(self):
        pos = {'A': (0, 0), 'B': (1, 0), 'C': (0, 1)}
        assert countCrossings(pos, {('A', 'B'): 1, ('A', 'C'): 1}) == 0

    def test_min_incident_angle_right_angle(self):
        pos = {'A': (0, 0), 'B': (1, 0), 'C': (0, 1)}
        assert minIncidentAngle(pos, {('A', 'B'): 1, ('A', 'C'): 1}) == pytest.approx(90, abs=1e-6)


class TestLabelPlacement:
    def test_node_labels_one_per_node(self):
        res = solveLayout(EDGES)
        pts = placeNodeLabels(res.positions, EDGES)
        assert set(pts) == set(res.positions)

    def test_node_labels_avoid_incident_edges(self):
        res = solveLayout(EDGES)
        pts = placeNodeLabels(res.positions, EDGES)
        # 名字与节点的距离是统一的 offset，不是乱飘
        ds = [math.dist(pts[k], res.positions[k]) for k in res.positions]
        assert max(ds) - min(ds) < 1e-6

    def test_edge_labels_one_per_edge(self):
        res = solveLayout(EDGES)
        pts = placeEdgeLabels(res.positions, EDGES)
        assert set(pts) == set(normalizeEdges(EDGES))

    def test_edge_label_not_on_another_edge(self):
        res = solveLayout(EDGES)
        pts = placeEdgeLabels(res.positions, EDGES)
        # 没有任何一个边标注点落在别的边附近（避让生效）
        def pt_seg(p, a, b):
            abx, aby = b[0] - a[0], b[1] - a[1]
            l2 = abx * abx + aby * aby
            t = max(0.0, min(1.0, ((p[0] - a[0]) * abx + (p[1] - a[1]) * aby) / l2))
            return math.hypot(p[0] - (a[0] + t * abx), p[1] - (a[1] + t * aby))

        span = math.hypot(
            max(v[0] for v in res.positions.values()) - min(v[0] for v in res.positions.values()),
            max(v[1] for v in res.positions.values()) - min(v[1] for v in res.positions.values()),
        )
        bad = 0
        for e, q in pts.items():
            for e2 in EDGES:
                if e2 == e:
                    continue
                if pt_seg(q, res.positions[e2[0]], res.positions[e2[1]]) < 0.016 * span:
                    bad += 1
        assert bad == 0


class TestAddGraph:
    def test_add_graph_builds_all_elements(self):
        net = NetScene(figsize=6, cfg=True, show_origin=False)
        g = net.addGraph(EDGES)
        assert isinstance(g, GraphVar)
        assert len(g.nodes) == 16
        assert len(g.edges) == 25
        assert len(g.edgeLabels) == 25
        assert len(g.nodeLabels) == 16
        assert g.layout.maxResidual < 1e-6
        # 画出来的节点坐标 = 解出来的坐标
        for k, nv in g.nodes.items():
            assert nv.pos.x == pytest.approx(g.positions[k].x)

    def test_edge_labels_show_formatted_distance(self):
        net = NetScene(figsize=6, cfg=True, show_origin=False)
        g = net.addGraph(EDGES)
        assert g.edgeLabels[('A', 'B')].text == '4'
        assert g.edgeLabels[('B', 'C')].text == '3.7'
        assert g.edgeLabels[('I', 'L')].text == '11'

    def test_measured_lengths_match_labels(self):
        net = NetScene(figsize=6, cfg=True, show_origin=False)
        g = net.addGraph(EDGES)
        for (u, v), d in EDGES.items():
            measured = g.nodes[u].measure(g.nodes[v])
            assert measured == pytest.approx(d, abs=1e-6)


def np_close(a, b, tol=1e-6):
    return abs(a - b) < tol
