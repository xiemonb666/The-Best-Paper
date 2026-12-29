# 同一条数学事实可以怎样讲七次

以下是教学例，不代表新论文或任何会议的偏好。七个开头都是原创。练习目的是看同一数学陈述的读者入口怎样改变。写其他稿件时先换掉例子的对象与定理，避免生搬故事。

## 七版共用的事实

独立抛一枚正面概率为 q 的硬币 m 次，m 为正整数。记正面频率为 Q。另取两个在 [0,1] 上独立均匀分布的变量 U₁、U₂，二者组成的向量与整组抛掷独立。若 Uᵢ 小于 Q，输出 Yᵢ = 1，否则为 0。固定 q 时，给定 Q 两次输出独立。去掉条件后，每个输出的均值仍是 q，但共用的阈值让它们相关。

```latex
\[
\begin{aligned}
\Pr(Y_i=1)&=\mathbb E[Q]=q,\\
\Pr(Y_1=Y_2=1)&=\mathbb E[Q^2]=q^2+q(1-q)/m,\\
\operatorname{Cov}(Y_1,Y_2)&=q(1-q)/m.
\end{aligned}
\]
```

原因是给定阈值后两次命中的概率相乘，再取平均。差额是二项比例的方差。m=2、q=1/2 时，同为 1 的概率是 3/8，独立时才是 1/4。q 为 0 或 1 时差额消失。只能评价这个构造，不能推出任何共享都失败。对二元变量，这里边际和联合命中概率已决定整张二乘二表。

## ICML　先让读者做一次复用决策

> A simulator has already produced a small batch of binary samples. Can we use its empirical frequency to label two new inputs independently? Each label passes a marginal check. A check on the pair gives a different answer.

下一句给 3/8。图 1 放在首次介绍两个输入共享阈值之后。两个输出各画一条边际条形图，旁边给联合概率及独立基准。先交代实际操作，随后才引入协方差。若两个数字足够，删图。

## COLT　先限定可以排除的命题

> For which values of q does a shared empirical threshold yield the product of two Bernoulli laws? For every finite m, the construction succeeds exactly at the two endpoints of the parameter interval.

下一句明确该构造与 [0,1] 域，给双向证明。内部用正方差排除独立，端点输出常量。这里的 exactly 由两向证明支持。题目太小，单独成文缺乏科学贡献，要继续问现象能否推广或得到紧界。

## NeurIPS　修正一个可验证的预期

> The two predictions are independent once we fix the threshold. Averaging over thresholds changes that conclusion, even though each prediction still has the right distribution.

先并排写条件独立和无条件协方差，再给方差恒等式说明共享随机性如何进入结果。若读者需要数量级，固定 q 画 m 与协方差的解析关系。这个例子没有证明训练后果。

## ICLR　从共同中间变量的作用切入

> Two outputs use independent noise but share a random intermediate value. How much dependence can this single shared value induce?

把随机中间量的来源和模型限制写明。给一个固定阈值对照，保持均值不变。除非论文已建立对应的表征或训练机制，这个玩具模型本身不足以解释神经网络行为，不据此优先推荐 ICLR。

## ALT　从算法的一步与资源出发

> The procedure draws m samples once, stores their empirical mean, and answers two queries with independent uniform draws. What guarantee survives this reuse?

避免把连续均匀数默认成一次公平比特抽样。给出一次算法执行路径，再代入一般 m。说明这里计 m 次数据采样，不把输出随机数视作免费数据样本。

## AISTATS　把可估计的误差写在第一行

> The sample proportion is unbiased for q. Its square overestimates q² by exactly q(1−q)/m. This bias is also the covariance between two binary outputs generated from the same proportion.

第一式给目标 q² 和估计量 Q²，先做偏差分解。再用条件期望把偏差与联合概率相连。不要将无偏性误写成均方风险最优。

## UAI　先问观察了什么

> Conditioning on the shared threshold separates the two outputs. If the threshold is hidden, their joint law retains a dependence that neither marginal reveals.

画一个共同父节点 Q 和两条通往输出的边，写清生成过程。先给条件分解，再边缘化。是否观察到阈值不改变生成过程，改变的是用于描述关联的条件。不可把这张依赖图当成额外的因果识别结果。

## 真正换会时

先让两版读者各自写出对象、预算、假设、公式和最强可推出结论。七种叙事应能还原同一个结果。若其中一版写出了“所有共享策略不可能”或“相关性一定损害下游表现”，撤回该句。若为了某会必须假设一个未证的学习后果，降低该会推荐顺序。
