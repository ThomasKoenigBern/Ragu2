"""Tests of the Ragu2 computational core (run with: python -m pytest tests)."""
import os

import numpy as np
import pytest

from ragu2 import Project, RaguError
from ragu2.core import design as dsg, stats


def make_data(seed=1, S=20, C=4, T=60, E=16):
    rng = np.random.default_rng(seed)
    V = rng.normal(size=(S, C, T, E))
    a = rng.normal(size=E)
    a -= a.mean()
    V[:, [0, 1], 20:40] += 0.6 * a
    V[:, [2, 3], 20:40] -= 0.6 * a
    b = rng.normal(size=E)
    b -= b.mean()
    V[:S // 2, :, 45:55] += 0.5 * b
    return V - V.mean(axis=3, keepdims=True)


@pytest.fixture
def prj():
    p = Project()
    nid = p.import_array(make_data(), delta_x=2, onset=-20)
    d = p.add_design(nid, within=[{"name": "W1", "type": "categorical", "values": [1, 1, 2, 2]},
                                  {"name": "W2", "type": "categorical", "values": [1, 2, 1, 2]}],
                     between=[{"name": "G", "type": "categorical", "values": [1] * 10 + [2] * 10},
                              {"name": "Age", "type": "continuous", "values": list(np.linspace(-1, 1, 20))}],
                     seed=1)
    assert d == "N2"
    p.set_options(n_runs=300)
    return p


def test_effects_detected(prj):
    ids = prj.run_tests("N2", [["W1"], ["W2"], ["G"]])
    p_w1, p_w2, p_g = (prj.node(i).results["p"] for i in ids)
    assert (p_w1[20:40] < 0.01).all()
    assert (p_g[45:55] < 0.05).mean() > 0.8
    assert (p_w2 < 0.05).mean() < 0.2


def test_effect_size_matches_ragu_for_two_levels(prj):
    V = prj.node("N2").data
    nid = prj.run_tests("N2", [["W1"]])[0]
    nb = V - V.mean(axis=(0, 1), keepdims=True)
    l1 = nb[:, [0, 1]].mean(axis=(0, 1))
    l2 = nb[:, [2, 3]].mean(axis=(0, 1))
    ragu = 0.5 * (np.sqrt((l1 ** 2).mean(-1)) + np.sqrt((l2 ** 2).mean(-1)))
    assert np.allclose(ragu, prj.node(nid).results["es"])


def test_residual_removes_effect(prj):
    nid = prj.run_tests("N2", [["W1"]])[0]
    R = prj.residual(nid)
    m1 = R[:, [0, 1]].mean(axis=(0, 1))
    m2 = R[:, [2, 3]].mean(axis=(0, 1))
    assert np.allclose(m1, m2)


def test_permutations_shape_and_validity():
    v = np.array([1, 2, np.nan, 2])
    p = dsg.make_permutations(v, 5, True, n_perm=50, seed=0)
    assert p.shape == (50, 5, 4)
    assert (p[:, :, 2] == 2).all()
    assert all(sorted(row) == [0, 1, 2, 3] for row in p.reshape(-1, 4))
    loc = dsg.induced_permutations(p[:, 0, :], np.array([0, 1, 3]), np.array([0, 3]))
    assert loc.shape == (50, 2) and set(map(tuple, loc)) <= {(0, 1), (1, 0)}


def test_pure_term_orthogonality():
    a = np.array([1, 1, 2, 2, 3, 3.])
    b = np.array([1, 2, 1, 2, 1, 2.])
    Ua = dsg.pure_term_basis([a], ["categorical"], 6)
    Ub = dsg.pure_term_basis([b], ["categorical"], 6)
    Uab = dsg.pure_term_basis([a, b], ["categorical"] * 2, 6)
    assert Ua.shape[1] == 2 and Ub.shape[1] == 1 and Uab.shape[1] == 2
    assert np.allclose(Ua.T @ Ub, 0) and np.allclose(Ua.T @ Uab, 0) and np.allclose(Ub.T @ Uab, 0)


def test_mixed_and_continuous_terms(prj):
    ids = prj.run_tests("N2", [["W1", "G"], ["Age"], ["W1", "Age"]])
    for i in ids:
        r = prj.node(i).results
        assert r["p"].shape == (60,) and np.all((r["p"] > 0) & (r["p"] <= 1))
    ev = prj.explained_variance(ids[-1])
    assert ev["type2"].shape == (3, 60) and np.all(ev["type3"] >= 0)


def test_mean_interval_and_gfp(prj):
    prj.set_options(window_start=20, window_end=60, mean_interval=True)
    nid = prj.run_tests("N2", [["W1"]], domain="gfp")[0]
    assert prj.node(nid).results["es_dist"].shape == (300, 1)
    with pytest.raises(RaguError):
        prj.run_tests(nid, [["W2"]], domain="topographic")


def test_overall_and_tct(prj):
    ids = prj.run_tests("N2", [["W1"], ["W2"]])
    prj.compute_overall_stats("N2")
    o = prj.node(ids[0]).results["overall"]
    assert o["p_global"] < 0.05 and o["critical_duration"] >= 1
    t = prj.run_tct("N2", between=["G"], seed=3)
    r = prj.node(t).results
    run = prj.node(prj.node(t).parent)
    assert prj.node(t).kind == "tct" and run.kind == "analysis_run" and run.parent == "N2"
    assert run.name == "TCT" and run.params["analysis"] == "tct" and run.params["seed"] == 3
    assert r["p"].shape == (2, 4, 60)


def test_save_load_and_script_replay(prj, tmp_path):
    ids = prj.run_tests("N2", [["W1"], ["W1", "W2"]])
    fn = os.path.join(tmp_path, "p.mat")
    prj.save(fn)
    q = Project.load(fn)
    assert np.allclose(q.residual(ids[-1]), prj.residual(ids[-1]))
    assert q.log == prj.log
    assert np.array_equal(q.dataset("N2")["within"][0]["permutations"],
                          prj.dataset("N2")["within"][0]["permutations"])


def test_design_nodes(prj):
    assert prj.node("N2").kind == "design" and prj.node("N2").name == "Design (W1 \u00d7 W2 \u00d7 G \u00d7 Age)"
    assert prj.node("N2").data is prj.node("N1").data          # shared, not copied
    with pytest.raises(RaguError):            # no design above the imported data
        prj.run_tests("N1", [["W1"]])
    assert prj.dataset("N1")["within"] == []
    # a second design, and processing below a design keeps it
    d2 = prj.add_design("N1", within=[{"name": "X", "type": "categorical", "values": [1, 2, 1, 2]}], seed=3)
    f = prj.filter_data(d2, high_cut=20)
    assert [x["name"] for x in prj.dataset(f)["within"]] == ["X"] and prj.has_design(f)
    prj.run_tests(f, [["X"]])
    b = prj.baseline_correct("N2", -20, 0)
    assert [x["name"] for x in prj.dataset(b)["within"]] == ["W1", "W2"]
    with pytest.raises(RaguError):            # one design per branch
        prj.add_design(b, between=[{"name": "H", "type": "categorical", "values": [1, 2] * 10}], seed=4)
    with pytest.raises(RaguError):
        prj.add_design("N2", between=[{"name": "H", "type": "categorical", "values": [1, 2] * 10}], seed=4)
    b0 = prj.baseline_correct("N1", -20, 0)   # a design on processed data in a separate branch
    d3 = prj.add_design(b0, between=[{"name": "H", "type": "categorical", "values": [1, 2] * 10}], seed=4)
    assert [x["name"] for x in prj.dataset(d3)["between"]] == ["H"] and prj.dataset(d3)["within"] == []
    ids = prj.run_tests("N2", [["W1"]])
    with pytest.raises(RaguError):            # no design below an analysis
        prj.add_design(ids[0], within=[{"name": "X", "type": "categorical", "values": [1, 2, 1, 2]}])
    with pytest.raises(RaguError):
        prj.set_within_design("N1", [])


def test_file_import_and_processing(tmp_path):
    rng = np.random.default_rng(0)
    labels = ["Fp1", "Fp2", "F3", "F4", "C3", "C4", "P3", "P4", "O1", "O2", "Fz", "Cz", "Pz"]
    for s in range(6):
        for c in ("Std", "Dev"):
            np.savetxt(tmp_path / f"sub{s:02d}_{c}.txt", rng.normal(size=(64, len(labels))))
    (tmp_path / "labels.txt").write_text("\n".join(labels))
    p = Project()
    n1 = p.import_data(str(tmp_path), "*_std.txt", ["Std", "Dev"])
    assert p.node(n1).data.shape == (6, 2, 64, 13)
    assert np.allclose(p.node(n1).data.mean(axis=3), 0)
    p.set_data_properties(n1, 4, -50)
    p.set_montage(n1, str(tmp_path / "labels.txt"))
    n2 = p.filter_data(n1, low_cut=1, high_cut=30, order=4, notch=50)
    with pytest.raises(RaguError):
        p.filter_data(n2, high_cut=20)
    n3 = p.baseline_correct(n2, -50, 0)
    assert np.allclose(p.node(n3).data[:, :, :13].mean(axis=2), 0)
    assert [s["type"] for s in p.processing_steps(n3)] == ["filter", "baseline"]


def test_stats_helpers():
    d = np.array([[5.0, 1.0], [1.0, 1.0], [3.0, 2.0], [4.0, 0.5]])
    p = stats.p_from_distribution(d)
    assert np.allclose(p[:, 0], [0.25, 1.0, 0.75, 0.5])
    hits = np.array([[1, 1, 0, 1], [0, 1, 1, 1]], bool)
    assert stats.cluster_sizes(hits).tolist() == [1, 1, 1, 0]
    assert stats.significant_periods(np.array([0.5, 0.01, 0.02, 0.6, 0.01]), 0.05, 2) == [(1, 2)]


def test_tct_on_residual(prj):
    nid = prj.run_tests("N2", [["W1"]])[0]
    t = prj.run_tct(nid, seed=1)
    assert prj.node(t).results["p"].shape == (1, 4, 60)
    assert np.allclose(prj.residual(t), prj.residual(nid))
    g = prj.run_tests("N2", [["W1"]], domain="gfp")[0]
    with pytest.raises(RaguError):
        prj.run_tct(g)


def test_channel_mat_variants(tmp_path):
    from scipy.io import savemat
    from ragu2.core import montage as mnt

    def sarr(fields, rows):
        a = np.zeros((1, len(rows)), dtype=[(f, "O") for f in fields])
        for i, r in enumerate(rows):
            a[0, i] = tuple(r)
        return a
    ragu = sarr(["Name", "Ref", "Radius", "Theta", "Phi"],
                [("Fp1", "", 1.0, -90., -72.), ("Cz", "", 1.0, 0., 0.), ("Pz", "", np.zeros((0, 0)),
                                                                          np.zeros((0, 0)), np.zeros((0, 0)))])
    savemat(tmp_path / "a.mat", {"Channel": ragu})
    savemat(tmp_path / "b.mat", {"rd": {"V": np.zeros(3), "Channel": ragu}})
    savemat(tmp_path / "c.mat", {"EEG": {"chanlocs": sarr(["labels", "X", "Y", "Z"],
                                                          [("Fpz", 1., 0., 0.), ("T7", 0., 1., 0.)])}})
    for f in ("a.mat", "b.mat"):
        labels, xyz = mnt.read_channel_mat(str(tmp_path / f))
        assert labels == ["Fp1", "Cz", "Pz"]
        assert np.allclose(xyz[0], [-0.309, 0.951, 0], atol=1e-3)
        assert np.isfinite(xyz[2]).all()            # Pz looked up by name
    labels, xyz = mnt.read_channel_mat(str(tmp_path / "c.mat"))
    assert np.allclose(xyz, [[0, 1, 0], [-1, 0, 0]])


def test_conditional_maps_and_mds(prj):
    prj.set_options(normalize=True)
    ids = prj.run_tests("N2", [["W1"], ["W2"], ["W1", "W2"]])
    cm, grand = prj.conditional_maps(ids[2])
    V = prj.node("N2").data
    assert np.allclose(cm, np.stack([V[:, c].mean(axis=0) for c in range(4)]))   # raw cell means
    coords, axmaps = stats.classical_mds(cm[:, 30], 2)
    assert np.std(coords[:, 1]) > 0 and abs(np.corrcoef(axmaps[:, 0], axmaps[:, 1])[0, 1]) < 1e-6
    eff = np.asarray(prj.node(ids[2]).results["cell_maps"])[:, 30]
    c2, a2 = stats.classical_mds(eff, 2)        # pure 2x2 interaction: one dimension only
    assert np.allclose(c2[:, 1], 0) and np.isnan(a2[:, 1]).all()


def test_interaction_permutations_reachable_from_single_factors(prj):
    ds = prj.dataset("N2")
    st = stats.setup_term(["W1", "W2"], ds["within"], ds["between"], ds["include"], prj.node("N2").data)
    k = np.arange(3000)
    w1 = {tuple(x) for x in st.w_perms[0][k].reshape(-1, 4)}
    w2 = {tuple(x) for x in st.w_perms[1][k].reshape(-1, 4)}
    comb = {tuple(x) for x in np.take_along_axis(st.w_perms[0][k], st.w_perms[1][k], axis=2).reshape(-1, 4)}
    assert w1 == {(0, 1, 2, 3), (2, 3, 0, 1)}
    assert w2 == {(0, 1, 2, 3), (1, 0, 3, 2)}
    assert comb == {(0, 1, 2, 3), (2, 3, 0, 1), (1, 0, 3, 2), (3, 2, 1, 0)}
    g = np.asarray(ds["between"][0]["values"])
    pa = np.asarray(ds["between"][1]["permutations"])       # Age shuffled within groups of G
    assert np.all(g[pa] == g[None])


def _ms_project():
    rng = np.random.default_rng(0)
    S, C, T, E = 12, 2, 80, 16
    a, b, c = (rng.normal(size=E) for _ in range(3))
    t = np.arange(T)
    V = rng.normal(scale=0.2, size=(S, C, T, E))
    for s in range(S):
        for k in range(C):
            sh = 6 if k == 1 else 0
            V[s, k] += np.outer((t >= 5) & (t < 30 + sh), a) + np.outer((t >= 30 + sh) & (t < 55), b) \
                + np.outer(t >= 55, c)
    V -= V.mean(axis=3, keepdims=True)
    p = Project()
    n = p.import_array(V, delta_x=4)
    n = p.add_design(n, within=[{"name": "Cond", "type": "categorical", "values": [1, 2]}],
                     between=[{"name": "Age", "type": "continuous", "values": list(rng.normal(size=S))}], seed=1)
    p.set_options(n_runs=100)
    return p, n, (a, b, c)


def test_microstate_identification_and_stats(tmp_path):
    p, n, (a, b, c) = _ms_project()
    m = p.identify_microstates(n, ["Cond"], 2, 4, cross_validation=True, xval_runs=3, restarts=5, seed=1)
    assert p.node(m).kind == "microstate_maps" and p.node(m).parent == n
    assert p.node(m).results["microstates"]["xval"]["test"].shape == (3, 3)
    p.select_microstate_k(m, 3)
    M = p.microstate_maps(m)
    corr = np.abs(np.corrcoef(np.vstack([M, a, b, c]))[:3, 3:])
    assert np.all(corr.max(axis=1) > 0.95)                  # the three generating maps are found
    sids = p.run_microstate_stats(m, [["Cond"], ["Age"]], window_start=0, window_end=300)   # Age: leave-one-out
    assert len(sids) == 2       # one node per effect
    sid = sids[0]
    run = p.node(p.node(sids[0]).parent)
    assert run.kind == "analysis_run" and run.parent == m and run.params["terms"] == [["Cond"], ["Age"]]
    assert p.node(sids[1]).parent == sids[0]        # cascade in the order of the effects
    assert all(p.node(i).kind == "microstate_stats" and p.maps_node_of(i).id == m for i in sids)
    assert [p.node(i).results["tests"][0]["term"] for i in sids] == [["Cond"], ["Age"]]
    r = p.node(sid).results["tests"][0]
    assert r["p"].shape == (3, 6) and np.nanmin(r["p"]) <= 0.02 and r["window"] == [0.0, 300.0]
    fn = str(tmp_path / "maps.csv")
    p.save_microstate_maps(m, fn)
    m2, warns = p.load_microstate_maps(n, fn)
    assert p.node(m2).parent == n
    assert sorted(int(e["k"]) for e in p.node(m2).results["microstates"]["map_sets"]) == [2, 3, 4]
    p.save(str(tmp_path / "p.mat"))
    q = Project.load(str(tmp_path / "p.mat"))
    assert len(q.node(sid).results["tests"]) == 1 and q.node(sids[1]).results["tests"][0]["term"] == ["Age"]


def test_contrast_paired_and_unpaired(prj):
    r = prj.compute_contrast("N2", {"conditions": ["C1"]}, {"conditions": ["C3"]}, start=20, end=58, n_runs=200)
    assert r["paired"] and r["p_tanova"] < 0.05 and r["t"].shape == (16,)
    r = prj.compute_contrast("N2", {"conditions": ["C1"], "groups": [1]}, {"conditions": ["C1"], "groups": [2]},
                             start=70, end=88, group_by="G", n_runs=200)
    assert not r["paired"] and r["p_tanova"] < 0.05


def test_tct_tvalue():
    x = np.array([[1.0, 2.0], [3.0, 2.5], [2.0, 3.5]])
    t, df = stats.tvalue(x)
    assert np.allclose(t, x.mean(0) / x.std(0, ddof=1) * np.sqrt(3)) and int(df[0]) == 2


def test_microstate_identification_window():
    p, n, (a, b, c) = _ms_project()
    m = p.identify_microstates(n, ["Cond"], 2, 2, restarts=5, seed=1, window_start=0, window_end=100)
    prm = p.node(m).results["microstates"]["params"]
    assert prm["window"] == [0.0, 100.0] and prm["frames"] == [0, 25]
    M = p.microstate_maps(m)          # frames 0-25 contain only map a (and noise before frame 5)
    assert np.abs(np.corrcoef(np.vstack([M, a]))[:2, 2]).max() > 0.95


def test_tct_stratification(prj, tmp_path):
    t = prj.run_tct("N2", between=["G"], within=["W1"], seed=2)
    r = prj.node(t).results
    assert r["p"].shape == (2, 2, 60)
    assert r["cell_labels"] == ["W1=1", "W1=2"] and r["group_labels"] == ["G=1", "G=2"]
    # pooled cells are the subject-wise means of their conditions
    X = prj.tct_cell_data(prj.node("N2").data, r["cell_members"])
    assert np.allclose(X[:, 0], prj.node("N2").data[:, [0, 1]].mean(axis=1))
    t2 = prj.run_tct("N2", within=[], seed=2)
    assert prj.node(t2).results["p"].shape == (1, 1, 60)
    with pytest.raises(RaguError):
        prj.filter_data("N2", high_cut=20)
    fn = os.path.join(tmp_path, "t.mat")
    prj.save(fn)
    q = Project.load(fn)
    assert q.node(t).kind == "tct" and q.node(t).results["cell_labels"] == ["W1=1", "W1=2"]
    prj.delete_node(prj.node(t).parent)
    assert t not in prj.nodes


def test_filtered_tests_match_subset(prj, tmp_path):
    V = prj.node("N2").data
    ids = prj.run_tests("N2", [["W1"], ["G"]], filters={"W2": [1]})
    n1 = prj.node(ids[0])
    run = prj.node(n1.parent)
    assert prj.node(ids[1]).parent == ids[0] and run.kind == "analysis_run" and "W2=1" in run.name
    assert n1.name == "W1" and run.parent == "N2" and run.params["analysis"] == "topographic"
    # same effect size as a project that contains only the W2=1 conditions
    q = Project()
    nid = q.import_array(V[:, [0, 2]], delta_x=2, onset=-20)
    nid = q.add_design(nid, within=[{"name": "W1", "type": "categorical", "values": [1, 2]}],
                       between=[{"name": "G", "type": "categorical", "values": [1] * 10 + [2] * 10}], seed=1)
    q.set_options(n_runs=300)
    qi = q.run_tests(nid, [["W1"], ["G"]])
    for a, b in zip(ids, qi):
        assert np.allclose(prj.node(a).results["es"], q.node(b).results["es"])
    # the residual changes only the filtered conditions
    R = prj.residual(ids[0])
    assert np.allclose(R[:, [1, 3]], V[:, [1, 3]])
    ev = prj.explained_variance(ids[1])
    assert np.isfinite(ev["type2"]).all()
    # a test started from a filtered node keeps its filter; the filtered factor cannot be tested
    more = prj.run_tests(ids[1], [["W1", "G"]])
    assert prj.node(more[0]).params["filter"] == [{"factor": "W2", "levels": [1.0]}]
    with pytest.raises(RaguError):
        prj.run_tests(ids[1], [["W2"]])
    with pytest.raises(RaguError):
        prj.run_tests("N2", [["W2"]], filters={"W2": [1]})
    prj.save(str(tmp_path / "f.mat"))
    p2 = Project.load(str(tmp_path / "f.mat"))
    assert p2.node_filter(ids[0]) == [{"factor": "W2", "levels": [1.0]}]
    assert np.allclose(p2.residual(ids[0]), R)


def test_between_filter_and_siblings(prj):
    ids = prj.run_tests("N2", [["W1"], ["W2"]], domain="gfp", filters={"G": [2]}, sequential=False)
    run = prj.node(ids[0]).parent
    assert [prj.node(i).parent for i in ids] == [run, run] and prj.node(run).parent == "N2"
    st = prj._setup_for(ids[0], prj.test_input(ids[0]), need_perms=False)
    assert list(st.subj) == list(range(10, 20))
    maps, _ = prj.conditional_maps(ids[0])
    assert maps.shape[0] == 2


def test_run_nodes_and_chains(prj):
    ids = prj.run_tests("N2", [["W1"], ["W2"]])
    run = prj.node(prj.node(ids[0]).parent)
    assert run.kind == "analysis_run" and run.name == "TANOVA"
    more = prj.run_tests(ids[1], [["G"]])
    assert [t.id for t in prj.test_chain(more[0])] == ids + more
    ev = prj.explained_variance(more[0])
    assert ev["type2"].shape[0] == 3
    # an analysis started on an information node starts from the node it belongs to
    again = prj.run_tests(run.id, [["G"]], domain="topographic")
    assert prj.node(prj.node(again[0]).parent).parent == "N2"
    assert np.allclose(prj.residual(run.id), prj.node("N2").data)


def test_version_compare():
    from ragu2.gui.updates import is_newer, parse_version
    assert parse_version("v2.0.10") == (2, 0, 10)
    assert is_newer("v2.1.0", "2.0.10") and not is_newer("2.0", "2.0.0") and not is_newer("2.0.9", "2.0.10")


def test_filter_on_modelled_factor():
    V = make_data(S=12, C=6, T=30, E=10)
    def mk(V, cond, grp):
        q = Project()
        n = q.import_array(V)
        n = q.add_design(n, within=[{"name": "Cond", "type": "categorical", "values": cond}],
                         between=[{"name": "G", "type": "categorical", "values": grp}], seed=1)
        q.set_options(n_runs=200)
        return q, n
    p, n = mk(V, [1, 2, 3, 1, 2, 3], [1] * 4 + [2] * 4 + [3] * 4)
    ids = p.run_tests(n, [["Cond"], ["Cond", "G"]], filters={"Cond": [1, 3], "G": [1, 3]})
    keep_c, keep_s = [0, 2, 3, 5], list(range(4)) + list(range(8, 12))
    q, m = mk(V[keep_s][:, keep_c], [1, 3, 1, 3], [1] * 4 + [3] * 4)
    qi = q.run_tests(m, [["Cond"], ["Cond", "G"]])
    for a, b in zip(ids, qi):
        assert np.allclose(p.node(a).results["es"], q.node(b).results["es"])
        assert p.node(a).results["cell_labels"] == q.node(b).results["cell_labels"]
    with pytest.raises(RaguError):        # a modelled factor must keep two levels
        p.run_tests(n, [["Cond"]], filters={"Cond": [2]})
    with pytest.raises(RaguError):
        p.run_tests(n, [["Cond"]], filters={"Cond": [1, 7]})


def test_seed_option_and_explicit_window(prj):
    prj.set_options(seed=11)
    t1 = prj.run_tct("N2", within=[])
    t2 = prj.run_tct("N2", within=[])
    assert prj.node(t1).results["seed"] == prj.node(t2).results["seed"] == 11
    assert np.allclose(prj.node(t1).results["p"], prj.node(t2).results["p"])
    prj.set_options(seed=None)
    assert prj.options["seed"] is None
    ids = prj.run_tests("N2", [["W1"]], window_start=0, window_end=20, mean_interval=True, normalize=True)
    n = prj.node(ids[0])
    assert n.params["window"] == [0.0, 20.0] and n.params["mean_interval"] and n.params["normalize"]
    assert prj.options["window_start"] is None and not prj.options["normalize"]
    assert "window_start=0" in prj.script() and "normalize=True" in prj.script()
    prj.set_notes(n.parent, "first try")
    assert prj.node(n.parent).params["notes"] == "first try"


def test_microstate_confidence_intervals():
    p = Project()
    V = make_data(S=12, C=4, T=40, E=12)
    n = p.import_array(V, delta_x=4, onset=0)
    n = p.add_design(n, within=[{"name": "Cond", "type": "categorical", "values": [1, 1, 2, 2]}],
                     between=[{"name": "G", "type": "categorical", "values": [1] * 6 + [2] * 6},
                              {"name": "Age", "type": "continuous", "values": list(range(20, 32))}], seed=1)
    p.set_options(n_runs=50)
    m = p.identify_microstates(n, term=["Cond"], k_min=3, k_max=3, seed=1)
    ids = p.run_microstate_stats(m, [["Cond", "G"], ["Age"]], ci_samples=200, ci_level=0.9, ci_seed=5)
    r = p.node(ids[0]).results["tests"][0]
    ci = r["ci"]
    assert ci["lower"].shape == r["cell_features"].shape and ci["cell_labels"] == r["cell_labels"]
    ok = np.isfinite(ci["lower"]) & np.isfinite(r["cell_features"])
    assert np.all(ci["lower"][ok] <= ci["upper"][ok] + 1e-9)
    # most observed features lie inside their interval
    inside = (r["cell_features"] >= ci["lower"] - 1e-9) & (r["cell_features"] <= ci["upper"] + 1e-9)
    assert inside[ok].mean() > 0.8
    # continuous between factor: intervals of the feature of all data
    assert p.node(ids[1]).results["tests"][0]["ci"]["lower"].shape[0] == 1
    # reproducible with the same seed, stored in the project file
    again = p.run_microstate_stats(m, [["Cond", "G"]], ci_samples=200, ci_level=0.9, ci_seed=5)
    assert np.allclose(np.nan_to_num(p.node(again[0]).results["tests"][0]["ci"]["upper"]),
                       np.nan_to_num(ci["upper"]))
    assert "ci_samples=200" in p.script()


def test_save_load_design_and_version(prj, tmp_path):
    from ragu2 import __version__
    ids = prj.run_tests("N2", [["W1"]])
    R = prj.residual(ids[0])
    fn = os.path.join(tmp_path, "p.mat")
    prj.save(fn)
    q = Project.load(fn)
    assert q.saved_with == __version__ and all(n.version == __version__ for n in q.nodes.values())
    assert q.node("N2").kind == "design" and np.allclose(q.node("N2").data, q.node("N1").data)
    assert np.allclose(q.residual(ids[0]), R)


def test_contrast_on_residuals(prj):
    pos = {"conditions": ["C3", "C4"]}
    neg = {"conditions": ["C1", "C2"]}          # W1 = 2 vs W1 = 1: the W1 main effect
    r0 = prj.compute_contrast("N2", pos, neg, n_runs=50, seed=1)
    assert "residual_of" not in r0
    ids = prj.run_tests("N2", [["W2"], ["W1"]])
    r1 = prj.compute_contrast(ids[0], pos, neg, n_runs=50, seed=1)   # after W2 only: W1 untouched
    assert r1["residual_of"] == ["W2"] and r1["remaining"] > 0.999
    with pytest.raises(RaguError, match="removed"):
        prj.compute_contrast(ids[1], pos, neg, n_runs=50, seed=1)
    with pytest.raises(RaguError):              # C4 - C1 = W1 + W2 effects: removed as well
        prj.compute_contrast(ids[1], {"conditions": ["C4"]}, {"conditions": ["C1"]}, n_runs=50, seed=1)
    part = prj.compute_contrast(ids[1], {"conditions": ["C4"]}, {"conditions": ["C2"]}, n_runs=50, seed=1)
    assert abs(part["remaining"] - np.sqrt(0.5)) < 1e-6   # C4 - C2 = W1 + interaction: the interaction remains
