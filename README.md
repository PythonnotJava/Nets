# Nets

Nets is a visualization library for drawing network graphs, based on matplotlib

## 依赖

```
python >= 3.12
matplotlib   （numpy 随 matplotlib 一起装）
```

## 使用

下载：https://github.com/PythonnotJava/Nets/releases/tag/V0.1.1

然后：`pip install nets-0.1.1-py3-none-any.whl`

## 按边长精确布局：`addGraph`

只要给出**每条边的长度**，节点坐标由求解器算出来 —— 画出来的图就是几何精确的：

```python
from Nets.NetScene import NetScene
from Nets.BaseMixin import CommonStyleMixin, TextStyleMixin

EDGES = {
    ("A", "B"): 4, ("B", "C"): 3.7, ("C", "D"): 3.4, ("D", "A"): 3.5,
    ("A", "F"): 6.2, ("F", "K"): 7.2, ("K", "G"): 7, ("G", "A"): 3.5,
    ("F", "E"): 3.3, ("E", "B"): 4.5, ("B", "I"): 3, ("I", "L"): 11,
    # ……完整的 25 条边见 example.py
}

netS = NetScene(figsize=(10.16, 6.53), cfg=True, show_origin=False)
g = netS.addGraph(
    EDGES,
    nodestyle=CommonStyleMixin(style='o', size=11, color='#b97a57'),
    linestyle=CommonStyleMixin(style='-', size=2.2, color='#3f48cc'),
    textstyle=TextStyleMixin(family='DejaVu Sans', style='normal', size=12, color='#ed1c24'),
    signstyle=TextStyleMixin(family='DejaVu Sans', style='normal', size=16, color='#111111'),
)
print(g.layout.summary())
# 布局：16 节点，最大边长误差 9.57e-11，交叉 0，最小夹角 10.0°，1 起点 / 4 次迭代
netS.save('example', dpi=150)
```

返回 `GraphVar`：`g.nodes` / `g.edges` / `g.edgeLabels` / `g.nodeLabels` 都是按名字
索引的图元，`g.positions` 是解出来的坐标，`g.layout` 带误差 / 交叉数 / 最小夹角指标。

### 算法

把「按标注画图」写成一个约束问题：

    |p_u − p_v| = d_uv        （对每条边）

两步求解（`Nets/Layout.py`）：

1. **初始形状 —— Kamada–Kawai 压力布局**。先用 Floyd–Warshall 算全对最短路径
   `D_ij`，再 SMACOF 迭代最小化 `Σ w_ij (|p_i−p_j| − D_ij)²`（`w_ij = 1/D_ij²`）。
2. **精修 —— Levenberg–Marquardt**。只对边约束做最小二乘：残差
   `r_e = |p_u−p_v| − d_e`，雅可比是单位向量；把每条边的误差压到 `1e-9` 以内。

为什么还要第二步：stress 的目标是「全对距离」，那是超定的最小二乘解，并不精确
满足边长（例子里平均偏 0.36、最大 1.4）。而图上标注的只有边长，所以最终只认边。

解不唯一：16 个点 25 条边，`2n−3−25 = 4` 个自由度 —— 是一族形状。
多起点搜索会收敛到同一族（彼此合同）的解；想落在别的族上，传 `initial` 草图
（`example.py` 里的 `SKETCH` 就是从 target.png 量出来的粗略坐标，用来复现它的构图）。

### 标注避让

布局精确以后，下一个破坏观感的是「数字压线、字母撞边」：

- **节点名**：候选方向取相邻两条边之间的角平分线，选最空的那个；
- **边标注**：中点法线两侧（再做 42% / 58% 滑动），选不压其它边、不碰节点的一侧。

阈值都按整张图的 span 归一化，换单位不影响结果。

## 计划开发

- [x] 样图（原先长度可能是假的，只为了呈现图像效果）
- [x] 实际比例图（遵循严格的计算，按比例缩放到图中）—— 见 `addGraph`

# 注意事项

- Nets的图元布置时，某些图元可以获取在画布上相对与另一图元的真实长度；但同时也可以在场景有限的前提下，随意设置长度，特地提醒
- 图元所有具备的属性，都是真实数据

# 测试案例

见 `example.py`（上方代码的完整版，25 条边 + 草图），运行 `python example.py`
会重新生成 `example.png` 并打印布局指标。

![img](example.png)

## 旧 API（逐步布局）

以前的 `addBindsToAll` / `addMixedBindsToALl` 是「走一步给一个角度」的画法，
仍然可用，但角度是猜的、边长不保证精确。要做精确图请用 `addGraph`。

```python
# 旧写法示例
netS.addBindsToAll(
    Offset(0, 0),
    distances_thetas={4: 60, 3.7: 280, 3.4: 225},
    closure=True, closureText='3.5', visible=1,
)
```
