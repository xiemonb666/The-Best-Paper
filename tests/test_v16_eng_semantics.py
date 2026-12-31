"""Synthetic neighboring claims for the public, node-local edit guard."""

import pytest

from paperstudio.guard import compare_edit, guard_change


def _check(before, after, status, reason, *, context=""):
    actual = compare_edit("result/3", before, after, context)
    assert actual == {"status": status, "reason": reason, "at": "result/3", "facts": {}}


@pytest.mark.parametrize(("before", "after"), [
    ("We also note that consistency requires independent errors.",
     "Consistency requires independent errors."),
    ("We note that the faster model beats the baseline on all folds.",
     "The faster model beats the baseline on all folds."),
    ("We note that a graph is connected.", "A graph is connected."),
    ("Note that a model beats V on G.", "A model beats V on G."),
    ("Assume that $v$ is positive.", "Assume $v$ is positive."),
    ("It should be noted that the method may fail under heavy tails.",
     "The method may fail under heavy tails."),
    ("Note that the validation samples overlap the test samples.",
     "Test and validation samples overlap."),
    ("The development and training sets are disjoint.",
     "The training set does not overlap the development set."),
    ("The validation records overlap the training records. The study is small.",
     "The study is small. Training and validation records overlap."),
    ("Kite beats Owl on Red. Owl beats Kite on Blue. Owl beats Kite on Green.",
     "Owl beats Kite on Green. Kite beats Owl on Red. Owl beats Kite on Blue."),
    ("Nix outperforms Vox on A, whereas Vox outperforms Nix on B.",
     "Vox outperforms Nix on B, whereas Nix outperforms Vox on A."),
    ("Cove beats Jet on R. Jet beats Cove on Q.", "On Q, Jet beats Cove. On R, Cove beats Jet."),
    ("Assume $s$ is odd and $t$ is even.", "Assume $t$ is even and $s$ is odd."),
    ("Assume Fit(r) and Safe(s).", "Assume Safe(s) and Fit(r)."),
    ("If variance is finite, a limit exists. If dispersion vanishes, the limit is unique.",
     "If dispersion vanishes, the limit is unique. If variance is finite, a limit exists."),
    (r"Note that the count is at most $3^k+2$.", r"The count is $\le 3^k+2$."),
])
def test_equivalences_preserve_all_assertions(before, after):
    for source, revision in [(before, after), (after, before)]:
        _check(source, revision, "PASS", "PRESERVED")


@pytest.mark.parametrize(("before", "after", "reason"), [
    ("We note that the proof requires independent increments.", "", "DROPPED_CONDITION"),
    ("Assume bounded gradients. The loss falls.", "The loss falls.", "DROPPED_CONDITION"),
    ("Under Gaussian noise, the estimate is unbiased.", "The estimate is unbiased.", "DROPPED_CONDITION"),
    ("The estimator requires mutually independent clocks.", "The estimator requires pairwise independent clocks.",
     "CHANGED_CONDITION"),
    ("It is important to note that the map is stable on compact domains.",
     "The map is stable.", "CHANGED_CONDITION"),
    ("Note that the bound holds for strongly convex objectives.",
     "The bound holds for convex objectives.", "CHANGED_CONDITION"),
    ("The bound applies only if the rank is fixed.", "The bound applies if the rank is fixed.",
     "CHANGED_CONDITION"),
    ("If the input is bounded, the map is stable.", "If the output is bounded, the map is stable.",
     "CHANGED_CONDITION"),
    ("Test and validation data overlap. Training and test records overlap.",
     "Training and test records overlap.", "DROPPED_DISCLOSURE"),
    ("Note that the records were reused.", "", "DROPPED_DISCLOSURE"),
    ("The training set shares records with the test set.", "", "DROPPED_DISCLOSURE"),
    ("We use private data. Performance increases.", "Performance increases.", "DROPPED_DISCLOSURE"),
    ("A limitation is selection bias. The score is high.", "The score is high.", "DROPPED_DISCLOSURE"),
    ("The test and validation samples overlap.", "Test and validation samples are disjoint.", "POLARITY"),
    ("Training records never overlap validation records.", "Validation and training records overlap.", "POLARITY"),
    ("Training and test data overlap. Development and test data do not overlap.",
     "Training and test data do not overlap. Development and test data overlap.", "POLARITY"),
    ("The number of bins is odd.", "The number of bins is even.", "POLARITY"),
    ("Assume $m$ is even and $n$ is odd.", "Assume $m$ is odd and $n$ is even.", "POLARITY"),
    ("The score is at most $t$.", "The score is $>t$.", "POLARITY"),
    ("Kite beats Owl on Red. Owl beats Kite on Blue.", "Kite beats Owl on Blue. Owl beats Kite on Red.",
     "WRONG_BINDING"),
    ("On Gold, K-1 beats B-2. On Silver, B-2 beats K-1.",
     "On Silver, K-1 beats B-2. On Gold, B-2 beats K-1.", "WRONG_BINDING"),
    ("Nix wins on Set-1 and Vox wins on Set-2.", "Nix wins on Set-2 and Vox wins on Set-1.",
     "WRONG_BINDING"),
    ("The cost is at least $r+2$.", "The cost is at least $r+3$.", "STRICTER_BOUND"),
    ("The cost is at least $r+2$.", "The cost is at least $r$.", "LOOSER_BOUND"),
    ("The probability is $u/(v+w)$.", "The probability is $u/(v+u)$.", "CHANGED_QUANTITY"),
    ("A $k$-cell has $k+2$ faces.", "A $k+2$-cell has $k$ faces.", "CHANGED_QUANTITY"),
])
def test_local_drift_cannot_be_waived_by_context(before, after, reason):
    _check(before, after, "BLOCK", reason, context="A copy of the original claim appears in the appendix.")


@pytest.mark.parametrize(("source", "candidate"), [
    ("The method may terminate.", "The method terminates."),
    ("A sufficient result follows. Therefore the test works.", "Therefore the test works. A sufficient result follows."),
    ("Validation records overlap evaluation records.", "Test records overlap evaluation records."),
    ("The first model is efficient.", "The first model is accurate."),
    ("The rate is $b/(b+c)$.", "The latency is $b/(b+c)$."),
])
def test_unsupported_rewrites_do_not_receive_a_pass(source, candidate):
    assert compare_edit("m", source, candidate)["status"] != "PASS"


@pytest.mark.parametrize(("source", "candidate", "reason"), [
    ("H is bounded.", "h is bounded.", "WRONG_BINDING"),
    ("A converges.", "a converges.", "WRONG_BINDING"),
    ("Note that a is bounded.", "A is bounded.", "WRONG_BINDING"),
    ("$w$ is positive.", "$w$ is negative.", "POLARITY"),
    ("$w$ is strictly negative.", "$w$ is strictly positive.", "POLARITY"),
    (r"If $w\le z$, then the bound holds.", "If $w>z$, then the bound holds.", "POLARITY"),
    ("If K wins, U beats V on I and V beats U on J.",
     "V beats U on J. If K wins, U beats V on I.", "WRONG_BINDING"),
    ("Assume Fit(r) and Safe(s).", "Assume Fit(s) and Safe(r).", "CHANGED_CONDITION"),
    ("Assume $s$ is smooth and $t$ is linear.", "Assume $s$ is linear and $t$ is smooth.", "CHANGED_CONDITION"),
    ("When the light is green, $q$ holds.", "When the light is red, $q$ holds.", "CHANGED_CONDITION"),
    ("Assume $s$ is odd and $t$ is even.", "Assume $t$ is odd and $s$ is even.", "POLARITY"),
])
def test_preserve_binding_inside_scoped_statements(source, candidate, reason):
    _check(source, candidate, "BLOCK", reason)
    assert guard_change(source, candidate).status == "BLOCK"
