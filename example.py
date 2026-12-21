"""Nets 示例：按边长约束自动布局的网络图。

旧版 example.py 是一步一步手给角度（60°、280°、225°…）把节点摆出来的，
角度是猜的（作者自己也说「长度可能是假的」）—— 画出来的很多标注长度
跟线段实际长度对不上。

新版只给**边长约束**（每条边标多少就是多少），坐标交给
`Nets.Layout.solveLayout`：

    1. Kamada–Kawai 压力布局（stress majorization）给初始形状
    2. Levenberg–Marquardt 把每条边 |p_u−p_v| 压到标注长度（≤ 1e-9）
    3. 节点名 / 边标注自动避让（不压线、不撞边）

跑法：python example.py
"""
from Nets.NetScene import NetScene
from Nets.BaseMixin import CommonStyleMixin, TextStyleMixin

# ── 图的定义：只有边长，没有任何角度 ─────────────────────────────
EDGES = {
    ("A", "B"): 4, ("B", "C"): 3.7, ("C", "D"): 3.4, ("D", "A"): 3.5,
    ("A", "F"): 6.2, ("F", "K"): 7.2, ("K", "G"): 7, ("G", "A"): 3.5,
    ("F", "E"): 3.3, ("E", "B"): 4.5, ("B", "I"): 3, ("I", "L"): 11,
    ("L", "F"): 3, ("L", "K"): 7.5, ("K", "M"): 3.1, ("M", "G"): 7.3,
    ("M", "N"): 4.3, ("N", "P"): 8.4, ("P", "H"): 3.4, ("H", "M"): 8.8,
    ("A", "H"): 6, ("H", "O"): 5.8, ("O", "J"): 4.5, ("J", "C"): 5.9,
    ("O", "P"): 6.9,
}

# ── 草图（可选）─���────────────────────────────────────────────────
# 边长约束的解不唯一（16 点 25 边 ⇒ 还剩 4 个自由度，是一族形状）。
# 给一个粗略草图，求解器就落在这族形状上，复现 target.png 的构图；
# 不传 initial 也能算（会收敛到另一族同样精确的布局）。
# 这些坐标是从 target.png 的像素位置按 ~64 px/单位 归一化来的，不需要很准。
SKETCH = {
    'A': (1.86, 1.62), 'B': (4.55, 4.57), 'C': (5.23, 0.73), 'D': (2.77, -1.66),
    'E': (0.09, 3.29), 'F': (-3.30, 4.93), 'G': (-1.55, 0.08), 'H': (-0.06, -4.31),
    'I': (6.27, 6.53), 'J': (10.02, -3.02), 'K': (-8.70, 1.13), 'L': (-5.76, 6.91),
    'M': (-8.74, -2.25), 'N': (-7.50, -5.84), 'O': (5.49, -5.30), 'P': (-0.66, -7.41),
}

netS = NetScene(figsize=(10.16, 6.53), cfg=True, show_origin=False)

g = netS.addGraph(
    EDGES,
    initial=SKETCH,
    nodestyle=CommonStyleMixin(style='o', size=11, color='#b97a57'),
    linestyle=CommonStyleMixin(style='-', size=2.2, color='#3f48cc'),
    textstyle=TextStyleMixin(family='DejaVu Sans', rotation=0,
                             style='normal', size=12, color='#ed1c24'),
    signstyle=TextStyleMixin(family='DejaVu Sans', rotation=0,
                             style='normal', size=16, color='#111111'),
)

# A 是中心，用黑色突出（其它节点是棕色）
g.nodes['A'].setStyle(color='#000000', size=12)

netS.ax.margins(0.04)
print(g.layout.summary())

netS.save('example', dpi=150)
netS.show()
