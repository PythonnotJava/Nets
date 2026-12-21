"""距离约束布局求解器 —— 「按标注长度精确摆放节点」。

Nets 画的图是**带长度标注的网络图**：每条边写着一个长度（4、3.7、11 …）。
以前 example.py 的做法是「每走一步手给一个角度」，角度猜得不准，于是很多
标注只是装饰（README 里那句「长度可能是假的」）。

真正要满足的是这组方程::

    |p_u - p_v| = d_uv        (对每条边)

这是一个非线性最小二乘问题，分两步解：

1. **初始解 —— Kamada–Kawai 压力布局（stress majorization / SMACOF）**

   先算图上所有点对的最短路径长度 ``D[i][j]``（Floyd–Warshall），
   再迭代最小化

       Σ_{i<j}  w_ij ( |p_i − p_j| − D_ij )² ,   w_ij = 1 / D_ij²

   它给一个没有交叉、整体形状合理的起点。

2. **精修 —— Levenberg–Marquardt（Gauss–Newton）**

   只对**边**约束做最小二乘，把每条边的长度误差压到 ``tol`` 量级。
   stress 的目标是「全对距离」，那是超定的最小二乘解，并不精确满足边长；
   而图上标注的只有边长，所以这一步只认边。

解不唯一：``n`` 个点有 ``2n−3`` 个自由度，本例 16 点 25 边只有 25 个方程，
还剩 4 个自由度。不同起点的搜索会收敛到同一族解（彼此合同），
要换一族形状可以传 ``initial``（草图）。

只依赖 numpy（matplotlib 本来就带它）。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np

Point = Tuple[float, float]
EdgeKey = Tuple[str, str]
__all__ = [
    'LayoutResult', 'normalizeEdges', 'solveLayout',
    'countCrossings', 'minIncidentAngle',
    'placeNodeLabels', 'placeEdgeLabels',
]


# ──────────────────────────── 输入归一化 ────────────────────────────

def _splitPairName(key: str) -> EdgeKey:
    """把 ``"AB"`` / ``"A-B"`` / ``"A->B"`` / ``"A B"`` 拆成 (u, v)。"""
    for sep in ('->', '→', '-', '—', '–', ' ', ',', '/', '|', '+'):
        if sep in key:
            a, b = key.split(sep, 1)
            a, b = a.strip(), b.strip()
            if a == '' or b == '':
                raise ValueError(f'边名不完整：{key!r}')
            return a, b
    if len(key) == 2:            # 无分隔的单字符名：AB
        return key[0], key[1]
    raise ValueError(
        f'无法解析边名 {key!r}：请用 ("u", "v") 元组，或用 A-B / AB（单字符名）形式',
    )


def normalizeEdges(edges) -> Dict[EdgeKey, float]:
    """把多种写法统一成 ``{(u, v): 长度}``。

    支持：

    - ``{("A", "B"): 4}``
    - ``{"AB": 4}`` / ``{"A-B": 4}``（单字符节点名）
    - ``[("A", "B", 4), ...]``
    """
    out: Dict[EdgeKey, float] = {}

    def put(u: str, v: str, d) -> None:
        d = float(d)
        if u == v:
            raise ValueError(f'自环不支持：{u}')
        if not (d > 0) or math.isinf(d) or math.isnan(d):
            raise ValueError(f'边长必须是正数：({u}, {v}) -> {d!r}')
        key = (u, v) if u <= v else (v, u)
        out[key] = d

    if isinstance(edges, Mapping):
        for k, v in edges.items():
            if isinstance(k, str):
                u, w = _splitPairName(k)
            else:
                u, w = k
            put(u, w, v)
    else:
        for item in edges:
            u, w, d = item
            put(u, w, d)
    return out


def _deriveNodes(edgeMap: Mapping[EdgeKey, float]) -> List[str]:
    seen: List[str] = []
    for u, v in edgeMap:
        if u not in seen:
            seen.append(u)
        if v not in seen:
            seen.append(v)
    return seen


# ──────────────────────────── 求解 ────────────────────────────

@dataclass(frozen=True)
class LayoutResult:
    """一次布局求解的结果 + 质量指标。"""
    positions: Dict[str, Point]
    maxResidual: float        # 最长一条边的长度误差（越接近 0 越好）
    meanResidual: float
    crossings: int            # 边与边的交叉数（0 最好）
    minAngle: float           # 同一节点处相邻边的最小夹角（度，越大越不挤）
    iterations: int           # LM 迭代次数
    starts: int               # 用了几次起点（initial 给定时为 1）

    def summary(self) -> str:
        return (
            f'布局：{len(self.positions)} 节点，'
            f'最大边长误差 {self.maxResidual:.2e}，'
            f'交叉 {self.crossings}，最小夹角 {self.minAngle:.1f}°，'
            f'{self.starts} 起点 / {self.iterations} 次迭代'
        )


def _shortestPaths(n: int, pairs: Sequence[Tuple[int, int, float]]) -> np.ndarray:
    """Floyd–Warshall（n 很小，O(n³) 足够）。"""
    D = np.full((n, n), np.inf)
    np.fill_diagonal(D, 0.0)
    for i, j, d in pairs:
        if d < D[i, j]:
            D[i, j] = D[j, i] = d
    for k in range(n):
        D = np.minimum(D, D[:, k:k + 1] + D[k:k + 1, :])
    return D


def _stressMajorize(D: np.ndarray, X: np.ndarray, iters: int) -> np.ndarray:
    """SMACOF 迭代：最小化 Σ w_ij (|x_i−x_j| − D_ij)²，w_ij = 1/D_ij²。

    每步对每个点用闭式解更新（Gansner 等, 2004）：

        x_i ← ( Σ_j w_ij (x_j + D_ij (x_i − x_j)/|x_i − x_j|) ) / Σ_j w_ij
    """
    W = np.zeros_like(D)
    np.divide(1.0, D * D, out=W, where=D > 0)
    W = np.nan_to_num(W, nan=0.0, posinf=0.0)
    rowSum = W.sum(axis=1)[:, None]
    X = X.copy()
    for _ in range(iters):
        diff = X[:, None, :] - X[None, :, :]
        dist = np.sqrt((diff * diff).sum(-1))
        np.maximum(dist, 1e-9, out=dist)
        num = (W[:, :, None] * (X[None, :, :] + (D / dist)[:, :, None] * diff)).sum(axis=1)
        X = num / rowSum
    return X


def _lmRefine(
    X: np.ndarray,
    pairs: Sequence[Tuple[int, int, float]],
    tol: float,
    maxIter: int,
) -> Tuple[np.ndarray, int]:
    """Levenberg–Marquardt：只压边约束 |p_u−p_v| − d。

    残差 r_e = |p_u−p_v| − d_e
    雅可比 ∂r_e/∂p_u = +单位向量，∂r_e/∂p_v = −单位向量
    """
    n = X.shape[0]
    m = len(pairs)
    X = X.copy()
    lam = 1e-3
    it = 0
    for it in range(1, maxIter + 1):
        r = np.empty(m)
        J = np.zeros((m, 2 * n))
        for k, (i, j, d) in enumerate(pairs):
            dv = X[i] - X[j]
            L = float(np.hypot(dv[0], dv[1]))
            if L < 1e-12:
                dv = np.array([1e-6, 0.0])
                L = 1e-6
            r[k] = L - d
            J[k, 2 * i:2 * i + 2] = dv / L
            J[k, 2 * j:2 * j + 2] = -dv / L
        if np.max(np.abs(r)) <= tol:
            break
        A = J.T @ J + lam * np.eye(2 * n)
        try:
            delta = -np.linalg.solve(A, J.T @ r)
        except np.linalg.LinAlgError:
            lam *= 10
            continue
        Xn = X + delta.reshape(n, 2)
        rn = np.array([
            float(np.hypot(*(Xn[i] - Xn[j]))) - d for i, j, d in pairs
        ])
        if float((rn * rn).sum()) < float((r * r).sum()):
            X = Xn
            lam = max(lam / 3.0, 1e-12)
        else:
            lam *= 3.0
        if float(np.max(np.abs(rn))) <= tol:
            break
    return X, it


def countCrossings(
    positions: Mapping[str, Point],
    edges,
    *,
    eps: float = 1e-9,
) -> int:
    """边与边的交叉数（共享端点的两条边不算）。"""
    edgeMap = normalizeEdges(edges)
    keys = list(edgeMap)
    P = {k: (float(v[0]), float(v[1])) for k, v in positions.items()}

    def ccw(a, b, c) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    n = 0
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = keys[i]
            c, d = keys[j]
            if a == c or a == d or b == c or b == d:
                continue
            p1, p2, p3, p4 = P[a], P[b], P[c], P[d]
            d1 = ccw(p3, p4, p1)
            d2 = ccw(p3, p4, p2)
            d3 = ccw(p1, p2, p3)
            d4 = ccw(p1, p2, p4)
            if abs(d1) < eps or abs(d2) < eps or abs(d3) < eps or abs(d4) < eps:
                continue
            if (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0):
                n += 1
    return n


def minIncidentAngle(
    positions: Mapping[str, Point],
    edges,
) -> float:
    """同一节点处、相邻两条边的最小夹角（度）。没有任何两条边共点时返回 180。"""
    edgeMap = normalizeEdges(edges)
    P = positions
    neighbors: Dict[str, List[str]] = {}
    for u, v in edgeMap:
        neighbors.setdefault(u, []).append(v)
        neighbors.setdefault(v, []).append(u)

    best = 180.0
    for v, nb in neighbors.items():
        pv = P[v]
        for i in range(len(nb)):
            for j in range(i + 1, len(nb)):
                a = P[nb[i]]
                b = P[nb[j]]
                va = (a[0] - pv[0], a[1] - pv[1])
                vb = (b[0] - pv[0], b[1] - pv[1])
                la = math.hypot(*va)
                lb = math.hypot(*vb)
                if la == 0 or lb == 0:
                    continue
                c = (va[0] * vb[0] + va[1] * vb[1]) / (la * lb)
                ang = math.degrees(math.acos(max(-1.0, min(1.0, c))))
                if ang < best:
                    best = ang
    return best


def solveLayout(
    edges,
    nodes: Optional[Iterable[str]] = None,
    *,
    initial: Optional[Mapping[str, Sequence[float]]] = None,
    restarts: int = 8,
    seed: int = 0,
    tol: float = 1e-9,
    maxIter: int = 200,
    stressIters: int = 800,
) -> LayoutResult:
    """求一组满足所有边长约束的节点坐标。

    Parameters
    ----------
    edges
        ``{(u, v): d}`` 或 ``{"AB": d}`` 或 ``[(u, v, d), ...]``。
    nodes
        节点名单（可选，默认从边推出）。给了就按这个顺序返回 positions。
    initial
        草图：``{node: (x, y)}``。给了就**不做**多起点搜索，只从这个形状精修
        （用来挑「解族」里的某一族，比如复现 target.png 的构图）。
    restarts
        随机起点个数（initial 为空时生效）。
    """
    edgeMap = normalizeEdges(edges)
    nodeList = list(nodes) if nodes is not None else _deriveNodes(edgeMap)
    index = {name: i for i, name in enumerate(nodeList)}
    n = len(nodeList)
    pairs: List[Tuple[int, int, float]] = []
    for (u, v), d in edgeMap.items():
        if u not in index or v not in index:
            raise ValueError(f'边 ({u}, {v}) 的端点在 nodes 里找不到')
        pairs.append((index[u], index[v], d))

    def residual(X: np.ndarray) -> np.ndarray:
        return np.array([
            float(np.hypot(*(X[i] - X[j]))) - d for i, j, d in pairs
        ])

    def evaluate(X: np.ndarray, iters: int, starts: int) -> LayoutResult:
        pos = {nodeList[i]: (float(X[i, 0]), float(X[i, 1])) for i in range(n)}
        r = residual(X)
        return LayoutResult(
            positions=pos,
            maxResidual=float(np.max(np.abs(r))) if len(r) else 0.0,
            meanResidual=float(np.mean(np.abs(r))) if len(r) else 0.0,
            crossings=countCrossings(pos, edgeMap),
            minAngle=minIncidentAngle(pos, edgeMap),
            iterations=iters,
            starts=starts,
        )

    if initial is not None:
        missing = [k for k in nodeList if k not in initial]
        if missing:
            raise ValueError(f'initial 缺少节点坐标：{missing}')
        X = np.array([[float(initial[k][0]), float(initial[k][1])] for k in nodeList])
        X, iters = _lmRefine(X, pairs, tol, maxIter)
        return evaluate(X, iters, 1)

    D = _shortestPaths(n, pairs)
    connected = bool(np.isfinite(D).all())
    scale = float(np.mean([d for _, _, d in pairs])) if pairs else 1.0
    rng = np.random.default_rng(seed)

    best: Optional[LayoutResult] = None
    for _ in range(max(1, restarts)):
        X0 = rng.normal(scale=scale, size=(n, 2))
        if connected:
            X0 = _stressMajorize(D, X0, stressIters)
        X, iters = _lmRefine(X0, pairs, tol, maxIter)
        res = evaluate(X, iters, restarts)
        if best is None:
            best = res
        else:
            # 先看交叉（越少越好），再看最小夹角（越大越好）
            if (res.crossings, -res.minAngle, res.maxResidual) < (
                best.crossings, -best.minAngle, best.maxResidual
            ):
                best = res
    assert best is not None
    return best


# ──────────────────────────── 标注避让 ────────────────────────────
#
# 布局精确了之后，下一个破坏观感的是标注：数字压线、字母撞边。
# 这里用轻量的几何打分做贪心避让（不依赖渲染后的文字 bbox）：
#   节点字母 —— 候选方向取「相邻两条边之间的角平分线」，选最空的那个；
#   边标注   —— 候选位置是法线两侧，选不压其它边、不碰节点的一侧。
# 阈值都按整个图的 span 归一化，换单位不影响结果。

def _ptSegDist(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    abx, aby = bx - ax, by - ay
    l2 = abx * abx + aby * aby
    if l2 == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * abx + (py - ay) * aby) / l2))
    return math.hypot(px - (ax + t * abx), py - (ay + t * aby))


def _spanOf(P: Mapping[str, Point]) -> float:
    xs = [p[0] for p in P.values()]
    ys = [p[1] for p in P.values()]
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys)) or 1.0


def placeNodeLabels(
    positions: Mapping[str, Point],
    edges,
    *,
    offset: Optional[float] = None,
    avoid: Iterable[Point] = (),
) -> Dict[str, Point]:
    """给每个节点找一个放名字的位置（返回的是文字中心坐标）。

    候选：相邻边方向之间的角平分线（候选数 = 该点的度数）。
    打分：离入射边的角差越大越好；同时躲开其它节点、不与该节点相连的边、
    以及已经放好的标注。
    """
    edgeMap = normalizeEdges(edges)
    P = {k: (float(v[0]), float(v[1])) for k, v in positions.items()}
    span = _spanOf(P)
    off = offset if offset is not None else 0.042 * span
    rNode = 0.045 * span
    rLine = 0.016 * span
    placed = [(float(q[0]), float(q[1])) for q in avoid]

    neighbors: Dict[str, List[str]] = {k: [] for k in P}
    for u, v in edgeMap:
        neighbors[u].append(v)
        neighbors[v].append(u)

    order = sorted(P, key=lambda k: -len(neighbors[k]))
    out: Dict[str, Point] = {}

    for k in order:
        px, py = P[k]
        dirs = sorted(
            math.degrees(math.atan2(P[n][1] - py, P[n][0] - px)) % 360
            for n in neighbors[k]
        )
        if not dirs:
            cands = [0.0]
        else:
            cands = []
            for i, a in enumerate(dirs):
                b = dirs[(i + 1) % len(dirs)]
                gap = (b - a) % 360
                if gap == 0:
                    gap = 360
                cands.append((a + gap / 2.0) % 360)

        best = None
        for th in cands:
            q = (px + off * math.cos(math.radians(th)),
                 py + off * math.sin(math.radians(th)))
            if dirs:
                clear = min(min((th - a) % 360, 360 - (th - a) % 360) for a in dirs)
            else:
                clear = 180.0
            pen = 0.0
            for n2 in P:
                if n2 == k:
                    continue
                if math.hypot(q[0] - P[n2][0], q[1] - P[n2][1]) < rNode:
                    pen += 10
            for e in edgeMap:
                if k in e:
                    continue
                if _ptSegDist(q, P[e[0]], P[e[1]]) < rLine:
                    pen += 10
            for q2 in placed:
                if math.hypot(q[0] - q2[0], q[1] - q2[1]) < rNode:
                    pen += 10
            score = -clear + pen * 100
            if best is None or score < best[0]:
                best = (score, q)
        assert best is not None
        out[k] = best[1]
        placed.append(best[1])
    return out


def placeEdgeLabels(
    positions: Mapping[str, Point],
    edges,
    *,
    offset: Optional[float] = None,
    avoid: Iterable[Point] = (),
) -> Dict[EdgeKey, Point]:
    """给每条边找标注位置：中点的法线两侧，挑不压线、不碰节点的一侧。

    短边先放（它们更容易被挤）。返回的键是归一化后的 (u, v) 元组。
    """
    edgeMap = normalizeEdges(edges)
    P = {k: (float(v[0]), float(v[1])) for k, v in positions.items()}
    span = _spanOf(P)
    off = offset if offset is not None else 0.028 * span
    rNode = 0.045 * span
    rLine = 0.016 * span
    rLabel = 0.05 * span
    placed = [(float(q[0]), float(q[1])) for q in avoid]

    order = sorted(edgeMap, key=lambda e: math.dist(P[e[0]], P[e[1]]))
    out: Dict[EdgeKey, Point] = {}

    for e in order:
        a = P[e[0]]
        b = P[e[1]]
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / L, dx / L

        cands = []
        for t in (0.5, 0.42, 0.58):
            cx, cy = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            for sgn in (1, -1):
                cands.append((cx + nx * sgn * off, cy + ny * sgn * off))

        best = None
        for q in cands:
            pen = 0.0
            for k in P:
                if math.hypot(q[0] - P[k][0], q[1] - P[k][1]) < rNode:
                    pen += 10
            for e2 in edgeMap:
                if e2 == e:
                    continue
                if _ptSegDist(q, P[e2[0]], P[e2[1]]) < rLine:
                    pen += 10
            for q2 in placed:
                if math.hypot(q[0] - q2[0], q[1] - q2[1]) < rLabel * 0.8:
                    pen += 10
            # 平局时偏向「上面」：ny 方向为正的那侧（同 target.png 的习惯）
            tie = 0.0 if (q[1] - my) * 1.0 >= 0 else 0.01
            score = pen + tie
            if best is None or score < best[0]:
                best = (score, q)
        assert best is not None
        out[e] = best[1]
        placed.append(best[1])
    return out
