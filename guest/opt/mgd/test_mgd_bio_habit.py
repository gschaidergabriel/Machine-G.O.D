"""Contract tests for mgd_bio_habit: the behavioural rules of habituation (Rankin et al. 2009, PMID 18854219)."""
import mgd_bio_habit as H


def series(h, cid, n, dt, strength=1.0, t0=0.0):
    return [h.present(cid, t0 + i * dt, strength) for i in range(n)]


def test_response_decrement():
    g = series(H.Habituation(), "a", 10, 1.0)
    assert all(g[i + 1] <= g[i] + 1e-9 for i in range(9)) and g[0] == 1.0
    assert g[9] < 0.5 * g[0]


def test_spontaneous_recovery():
    h = H.Habituation(); series(h, "a", 10, 1.0)
    low = h.gain("a", 10.0)
    assert low < 0.5
    assert h.gain("a", 10.0 + 3 * h.tau_rec) > 0.9


def test_frequency_dependence():
    fast = H.Habituation(); slow = H.Habituation()
    gf = series(fast, "a", 10, 1.0)[-1]
    gs = series(slow, "a", 10, 10.0)[-1]
    assert gf < gs


def test_stimulus_specificity():
    h = H.Habituation(); series(h, "a", 10, 1.0)
    assert h.gain("b", 10.0) == 1.0


def test_weak_stimulus_habituates_more():
    assert series(H.Habituation(), "a", 10, 1.0, strength=0.3)[-1] < series(H.Habituation(), "a", 10, 1.0, strength=1.0)[-1]


def test_dishabituation_by_strong_novel_stimulus():
    h = H.Habituation(); series(h, "a", 10, 1.0)
    before = h.gain("a", 10.0)
    h.dishabituate(10.0, 1.0)
    assert h.gain("a", 10.0) > before + 0.2
    h2 = H.Habituation(); series(h2, "a", 10, 1.0); h2.dishabituate(10.0, 0.0)
    assert abs(h2.gain("a", 10.0) - before) < 1e-9


def test_floor_bounds_and_snapshot():
    h = H.Habituation(floor=0.05)
    g = series(h, "a", 200, 0.1)
    assert min(g) >= 0.05 and max(g) <= 1.0
    s = h.snapshot(); h2 = H.Habituation(); h2.restore(s)
    assert h2.gain("a", 20.0) == h.gain("a", 20.0)
