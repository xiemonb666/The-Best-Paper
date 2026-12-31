"""Local equational reasoning must preserve scope, roles and surrounding words."""

import pytest

from paperstudio.guard import compare_edit
from paperstudio.guard._math_edit import compare_math


@pytest.mark.parametrize(("before", "after"), [
    (r"A circuit of depth $k$ has at most $3^k$ gates.",
     r"The gate count of a circuit of depth $k$ is $\leq 3^{k}$."),
    (r"The number of edges in a graph is $\ge n-1$.",
     r"A graph has at least $n-1$ edges."),
    (r"For each $j$ there exists a stable $w$ with $w=j+2$.",
     r"Each $j$ admits a stable $w$ satisfying $w=2+j$."),
    (r"$\forall u\,\exists v$", r"Each $u$ admits $v$."),
    (r"\forall i\exists k", "For every $i$ there exists a $k$."),
    (r"\frac{x}{x+y}", r"$x/(y+x)$"),
    (r"$r \le \frac{1}{8}$", r"$r \le 0.125$"),
    (r"$s \ge 2m+3$", r"$s\ge 3+2*m$"),
    (r"$q\le h+3$", r"\(h+3\geq q\)"),
    (r"$r-4 = y$", r"$r = y+4$"),
    (r"The share is $\frac{p}{p+q+r}$.", r"The share is $p/(q+(r+p))$."),
    (r"The ratio is $z/(u-v+w)$.", r"The ratio is $\dfrac{z}{w+u-v}$."),
    (r"$r$ is no less than $m+2$.", r"$r \geq 2+m$."),
    (r"$u_i^3$", r"$u_{i}^{3}$"),
    (r"$u^\theta$", r"$u^{\theta}$"),
    (r"$u^{k_2}$", r"$u^{k_{2}}$"),
    (r"$u^{j+12}$", r"$u^{12+j}$"),
    ("n^12", "n^{12}"),
    ("t/(m+t)", "t/(t+m)"),
])
def test_equivalence_is_symmetric(before, after):
    for source, candidate in [(before, after), (after, before)]:
        assert compare_math(source, candidate) == "PRESERVED"
        assert compare_edit("node", source, candidate)["status"] == "PASS"


@pytest.mark.parametrize(("weaker", "stronger"), [
    (r"A network has at most $3^r$ links.", r"The link count of a network is $<3^r$."),
    (r"The degree is at most $k+3$.", r"The degree is $\le k-2$."),
    (r"$s \geq n-3$", r"$s > n-3$"),
    (r"$s \geq n-3$", r"$s \geq n+1$"),
    (r"$n < x$", r"$n+4 < x$"),
    (r"$x\le 9.125$", r"$9.12\ge x$"),
    (r"The cost is no more than 0.35.", r"The cost is less than 0.35."),
    ("v <= 7", "v < 7"),
    ("v <= -0.3", "v <= -0.4"),
    ("The slope is at most -1.", "The slope is at most -2."),
    (r"$j\le k\le m$", r"$j\le k<m$"),
    (r"$z\le 4j+2$", r"$z\le 4j-1$"),
    (r"$x\ge 2/7$", r"$x\ge \frac{3}{7}$"),
    (r"$\leq 5^{m}$", r"at most $5^m-1$"),
])
def test_strictness_and_offsets_depend_on_direction(weaker, stronger):
    assert compare_math(weaker, stronger) == "STRICTER_BOUND"
    assert compare_math(stronger, weaker) == "LOOSER_BOUND"
    assert compare_edit("node", weaker, stronger)["reason"] == "STRICTER_BOUND"
    assert compare_edit("node", stronger, weaker)["reason"] == "LOOSER_BOUND"


@pytest.mark.parametrize(("before", "after", "reason"), [
    (r"$\forall i\,\exists j:P(i,j)$", r"$\exists j\,\forall i:P(i,j)$", "QUANTIFIER_ORDER"),
    ("∀a ∃b", "∃b ∀a", "QUANTIFIER_ORDER"),
    (r"$\forall i\in I,\exists j\in J$", r"$\exists j\in J,\forall i\in I$", "QUANTIFIER_ORDER"),
    (r"For every $r$ there exists $s$ with $s=r$.",
     r"There exists $s$ such that for each $r$ we have $s=r$.", "QUANTIFIER_ORDER"),
    (r"$x\le y$", r"$x>y$", "POLARITY"),
    (r"$x\le y$", r"$y\le x$", "POLARITY"),
    (r"$p\ne q$", r"$p=q$", "POLARITY"),
    ("$u<v<w$", "$v>u<w$", "CHANGED_QUANTITY"),
    (r"\frac{p}{p+q}", r"\frac{q}{p+q}", "CHANGED_QUANTITY"),
    (r"$c/(c+d)$", r"$c/(c-d)$", "CHANGED_QUANTITY"),
    (r"$\frac{j}{k+j}$", r"$\frac{k}{k+j}$", "CHANGED_QUANTITY"),
    (r"$\frac{j}{k+j}$", r"$\frac{j}{k+j+1}$", "CHANGED_QUANTITY"),
    (r"$a/(b+c)$", r"$a/b+c$", "CHANGED_QUANTITY"),
    (r"$f(x,y)=r$", r"$f(y,x)=r$", "CHANGED_QUANTITY"),
    (r"A $k$-polytope has $k+2$ faces.", r"A $k+2$-polytope has $k$ faces.", "CHANGED_QUANTITY"),
    (r"The lattice has $h$ rows and $w$ columns.",
     r"The lattice has $h$ columns and $w$ rows.", "CHANGED_QUANTITY"),
    (r"A $k$-polytope has $k+2$ faces.", r"A $k$-polytope has $k$ faces.", "CHANGED_QUANTITY"),
    (r"$A*B=C$", r"$B*A=C$", "CHANGED_QUANTITY"),
    (r"$k^2+k=0$", r"$k^3+k=0$", "CHANGED_QUANTITY"),
])
def test_block_unsupported_scientific_changes(before, after, reason):
    assert compare_math(before, after) == reason
    result = compare_edit("node", before, after)
    assert (result["status"], result["reason"]) == ("BLOCK", reason)


@pytest.mark.parametrize(("before", "after"), [
    (r"The rate may be $p/(p+q)$.", r"The rate is $p/(q+p)$."),
    (r"The bound holds for $x$.", r"The bound fails for $x$."),
    (r"Take $a$, $b$ and $c$.", r"Take $c$, $a$ and $b$."),
    (r"The mass is 2 kg.", r"The mass is 2000 g."),
    (r"A takes 12 ms less than B.", r"B takes 12 ms more than A."),
    (r"$n + (m$", r"$m + (n$"),
    (r"$k^{z+1}$", r"$k^{z+1}"),
    (r"$p/(q+0)$", r"$p/0$"),
    (r"$1/2x$", r"$x/2$"),
    ("An ordinary sentence.", "A revised sentence."),
])
def test_defer_unsupported_edits(before, after):
    assert compare_math(before, after) is None


@pytest.mark.parametrize(("before", "after"), [
    (r"$n^12$", r"$n^{12}$"),
    (r"$x^ab$", r"$x^{ab}$"),
    (r"$x^k_1$", r"$x^{k_1}$"),
    (r"\(p^-3\)", r"\(p^{-3}\)"),
    (r"\[y^(a+b)\]", r"\[y^{a+b}\]"),
    (r"$$z^2.5$$", r"$$z^{2.5}$$"),
    (r"$v^f(t)$", r"$v^{f(t)}$"),
    (r"$w^a^b$", r"$w^{a^b}$"),
    (r"$x_23$", r"$x_{23}$"),
    (r"$a_{k^12}$", r"$a_{k^{12}}$"),
    (r"\begin{equation}w^ ij\end{equation}", r"\begin{equation}w^{ij}\end{equation}"),
])
def test_ambiguous_tex_script_scope_is_not_certified(before, after):
    for source, candidate in [(before, after), (after, before)]:
        assert compare_math(source, candidate) is None
        assert compare_edit("node", source, candidate)["status"] != "PASS"


def test_bounded_parser_does_not_evaluate_untrusted_input():
    deep = "(" * 2000 + "x" + ")" * 2000
    assert compare_math(f"${deep}$", "$x$") is None
