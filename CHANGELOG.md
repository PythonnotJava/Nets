# Changelog

## 0.1.1 — 2026-12-21

### 新增

- **`Nets.Layout`：距离约束布局求解器**。只给每条边的长度，坐标由算法解出：
  Kamada–Kawai 压力布局（SMACOF 初始形状）+ Levenberg–Marquardt 精修，把每条边的
  长度误差压到 `1e-9` 以内。附带质量指标 `countCrossings` / `minIncidentAngle`。
- **`NetScene.addGraph(edges, ...)`**：一步完成「求解 → 画节点 / 边 / 标注」，
  返回 `GraphVar`（`nodes` / `edges` / `edgeLabels` / `nodeLabels` / `positions` / `layout`）。
- **标注自动避让**：节点名取相邻两条边角平分线里最空的方向；边标注在中点法线两侧
  （再 42% / 58% 滑动）选不压线、不碰节点的一侧。
- **`NetScene(figsize=(w, h))`** 支持元组（非正方形画布）。
- **`tests/test_layout.py`**：25 个单元测试。

### 修复

- `LineVar` 画线用了全局 `plt.plot`，改为 `ax.plot`（多 figure / 多 axes 才对）。
- `TextVar.parallel` / `distance` / `length` 的平行偏置只抬 y 轴，改为沿线段**法线**
  偏移；旋转角做「不倒着读」的翻转（`_upright`）。
- `CommonStyleMixin.__eq__` 里 `self.size == self.size` 的笔误。

### 变更

- `example.py` 重写：不再手给角度，只给 25 条边的长度（+ 可选草图 `SKETCH`）。
- `example.png` 重新生成：1524×979，边长误差 9.6e-11，零交叉。
- `README.md` 补充新算法与用法。
