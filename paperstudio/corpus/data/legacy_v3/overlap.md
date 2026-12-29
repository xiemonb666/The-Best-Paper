# 从一处重复到两条结论

这是原创教学例子，用来练习论文表达。它不主张新算法、文献优先权或实际加速。读者已了解小批量训练。

## 一句看起来很强、却没有告诉读者该比较什么的开场

> We introduce a novel framework for the analysis of the efficiency of stochastic gradient aggregation under general dependence.

现有推导只有固定参数下的独立样本与指定重叠。删去 general dependence 和效率措辞。若有两条候选故事，先问论文要回答哪一道题。

**A　关心“多一个批次能省多少方差”时，以单批为基准。**

> Two minibatches contain (A, B) and (B, C). Average their means and B counts twice. How much of the variance reduction from a second independent batch survives?

**B　关心“同样的观测怎样加权”时，固定索引并比较权重。**

> For disjoint batches, averaging the two batch means gives every example equal weight. The same is true when the batches coincide. Only partial overlap breaks this agreement.

前者适合引出协方差，后者适合引出等号条件。两者可以在一篇里相接。选择一个放标题和摘要，另一个给推论。对 COLT 风格可先给权重恒等式，对 ICML 可先给两批数据的训练动作。两项都没研究优化轨迹。

## 让主式回答第一问

> Fix the model parameter. Let Xᵢ denote a scalar gradient for index i. The Xᵢ are independent and identically distributed with variance σ² > 0. Two predetermined index sets S and T each have size m ≥ 1 and share k indices. Write G_S and G_T for the corresponding means. Only the k shared observations contribute to the covariance.

主线变量是 m 与 k。只在证明中出现的 i、j 留在求和里。正式排版使用大写集合下标。假定方差有限，k 是 0 至 m 的整数。每个重复索引复用同一个梯度。按独立性，双重求和中只有 i=j 的 k 项留下。

$$
\operatorname{Cov}(G_S,G_T)=\frac{1}{m^2}\sum_{i\in S,j\in T}\operatorname{Cov}(X_i,X_j)=\frac{k\sigma^2}{m^2}.
$$

主式单独展示，第一因子是独立批基准，第二因子是代价。

$$
\operatorname{Var}\!\left(\frac{G_S+G_T}{2}\right)
=\frac{\sigma^2}{2m}\left(1+\frac{k}{m}\right).
$$

> A disjoint batch halves the variance of a single batch. A duplicate batch leaves it unchanged. Partial overlap preserves a fraction 1−k/m of the reduction obtained from a disjoint batch.

## 第二问来自同一个例子

> Now keep both index sets fixed and compare the weighting rules, taking variance over the random gradients. Would giving each distinct index one vote help?

设 H 为并集上等权均值。独立随机量的线性组合方差等于各项权重平方和乘以共同方差。由此得到

$$
\operatorname{Var}(H)=\frac{\sigma^2}{2m-k},\qquad
\operatorname{Var}\!\left(\frac{G_S+G_T}{2}\right)-\operatorname{Var}(H)
=\frac{\sigma^2 k(m-k)}{2m^2(2m-k)}.
$$

> For (A, B) and (B, C), the weights are (1/4, 1/2, 1/4) instead of (1/3, 1/3, 1/3). The two variances are 3σ²/8 and σ²/3. When the batches coincide, every example counts twice, so all weights are equal again.

这里最容易误写的是“完全重复时没有代价”。相对独立第二批，方差损失最大。相对同一并集上的等权均值，额外代价为零。第二项比较还要求能访问各个梯度或可重构所需的和，仅存两份均值时未必能实现。用这种实际限制代替笼统的免责声明。

## 图、正文和读者各做一件事

在技能目录执行 `python scripts/reader.py --demo --out trial`。打开 figure/overlap.svg，points.csv 记录右图精确分数。代码在 scripts/reader.py 的 vignette 中。左图让读者找到重复计权的 B，右图报告 m=8 的 9 个整数点，纵轴是 m 乘方差再除以 σ²。两端标记重合。式子给任意 m 的证明，图后一句话点明两种“损失”的不同。仅讲第一问时可以省图。

> **A shared index changes the weights.** Left, two batches of size two share B. Right, exact variances for batches of size eight, scaled by m/σ². Circles denote averaging batch means and squares denote averaging distinct observations. Markers coincide at zero and full overlap. All comparisons use predetermined indices and i.i.d. scalar gradients at one parameter value.

## 午饭复述和迁移

同一个 B 出现在两个批次里，平均两个批均值会让它占两份权重。在固定参数、预定索引和独立同分布正方差梯度下，第二批保留的降方差收益正好是未重叠比例。同一批次原样复制时虽然没有新收益，每个样本却都被算两次，权重重新相等。

追问重复样本各做一次独立数据增强会怎样。若每次梯度方差仍为 σ²、跨索引独立、同索引两次梯度相关系数为 ρ，则协方差变成 kρσ²/m²。条件独立的增强并不保证边际相关系数为零。此时“每个索引一票”必须定义同一索引的两次梯度如何合并，原第二式不能直接沿用。可计算 ρ=0 和 1 作为验证。

## 另一种稿件怎样写

若论文仅有反例，尝试以不变量代替这个故事。例子为无偏置两层网络 f(x)=v ReLU(wx)。对正数 a，令 w 变为 aw，v 变为 v/a，输出不动，非零 w 的绝对值却能任意变大。可写 “Two parameter settings make exactly the same prediction on every input. A score based on the first layer alone can still rank them differently.” 这只质疑指定量对表示的依赖，不能宣称所有范数或平坦性指标失效。G13 给出更丰富的几何分析。
