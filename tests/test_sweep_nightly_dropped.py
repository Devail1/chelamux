"""⏳ CMX-497 — a nightly sweep drops a mutation only for being over the per-PR share, and an
owed mutation the battery ran leaves the owed set.

11-24 (5 PRs, 25 new): "sampled 1 of 25 new, 24 dropped". The sample was cut to the budget's
capacity at the measured pace with the 287 owed counted first, so only the floor of one per PR
was left, and the cut was DROPPED rather than owed. 11-27 → 11-29: "9 owed from earlier nights,
0 ran, 9 owed to the next night" while the battery measured those 9. Only KILLED and SURVIVED
counted as ran, and those 9 came out otherwise (UNPARSEABLE ternaries).

Every test runs against the throwaway repo of :mod:`tests.test_sweep_nightly` and a temp
``CHELA_DIR``, with the battery faked: the nightly's own accounting is what is under test.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from chela import sweep, sweep_nightly
from chela.workflow import load_workflow
from tests.test_sweep_nightly import OLD, Filer, _repo, _run

DAY = 24 * 3600


@pytest.fixture(autouse=True)
def notices(monkeypatch):
    got: list[tuple[str, str, dict]] = []
    monkeypatch.setattr("chela.inbox.enqueue",
                        lambda kind, summary, payload: got.append((kind, summary, payload)))
    return got


def _ifs(name: str, n: int) -> str:
    """A file of ``n`` guards: ``    if x == <i>:`` on lines 2, 4, … (one mutation each)."""
    return "def f(x):\n" + "".join(f"    if x == {name}{i}:\n        return {i}\n"
                                   for i in range(n)) + "    return -1\n"


def _guard_mutations(worktree: Path, lines: dict[str, set[int]]) -> list[sweep.Mutation]:
    """One if-false per ``if`` line of ``lines`` — what the battery would generate."""
    out = []
    for rel in sorted(lines):
        src = (worktree / rel).read_text().split("\n")
        for ln in sorted(lines[rel]):
            text = src[ln - 1]
            if text.startswith("    if "):
                out.append(sweep.Mutation(rel, ln, "if-false", text,
                                          f"    if False and ({text[7:-1]}):"))
    return out


class _Battery:
    """A fake :func:`chela.sweep.sweep`: generates :func:`_guard_mutations`, asks the night's
    ``order`` for what to measure, gives the first ``reach`` of it ``status`` and marks the rest
    UNRUN — the budget running out, as the real battery marks it."""

    def __init__(self, monkeypatch, reach: int, status="KILLED"):
        self.reach, self.status, self.ordered = reach, status, []
        monkeypatch.setattr(sweep_nightly.sweep, "sweep", self)

    def __call__(self, worktree, base, test_cmd, **kw):
        self.ordered = kw["order"](_guard_mutations(Path(worktree), kw["lines"]))
        st = self.status
        return sweep.SweepReport(results=[
            sweep.SweepResult(m, (st(i) if callable(st) else st) if i < self.reach else "UNRUN")
            for i, m in enumerate(self.ordered)])


def _owed(chela: Path, repo: Path) -> list[dict]:
    p = sweep_nightly.state_dir(chela) / "owed.json"
    return json.loads(p.read_text()).get(str((repo / "WORKFLOW.md").resolve()), [])


def _owe(chela: Path, repo: Path, rel: str, name: str, n: int) -> None:
    """``n`` owed entries for ``rel``'s guards, as an earlier night left them."""
    wf = load_workflow(repo / "WORKFLOW.md")
    text = _ifs(name, n).split("\n")
    sweep_nightly.write_owed(wf, [
        {"file": rel, "line": 2 + 2 * i, "kind": "if-false", "before": text[1 + 2 * i],
         "after": f"    if False and ({text[1 + 2 * i][7:-1]}):", "pr": "`0ld` old PR (#1)",
         "since": 1.0} for i in range(n)], chela)


def test_the_5_pr_25_mutation_night_drops_only_what_is_over_the_per_pr_share(tmp_path,
                                                                             monkeypatch):
    """The 11-24 night: 5 PRs, 25 new mutations (one PR holds 21), a backlog owed from earlier
    nights larger than the budget fits at the measured pace. Only the one over ≤20/PR is
    dropped; every new one the budget does not reach is owed under its PR."""
    prs = [({"old.py": _ifs("o", 10)}, "an old PR (#1)", OLD),
           ({"p0.py": _ifs("a", 21)}, "PR 10: big (#10)", None),
           *[({f"p{i}.py": _ifs(chr(97 + i), 1)}, f"PR 1{i}: small (#1{i})", None)
             for i in range(1, 5)]]
    repo = _repo(tmp_path, extra="sweep:\n  budget_seconds: 1800\n", prs=prs)
    chela = tmp_path / "chela"
    _owe(chela, repo, "old.py", "o", 10)
    # 600 s a mutation, no overhead: the budget fits 3 — under the 10 owed.
    path = sweep_nightly.state_dir(chela) / "pace.json"
    path.write_text(json.dumps({str((repo / "WORKFLOW.md").resolve()):
                                {"mutation": [600.0], "overhead": [0.0]}}))
    battery = _Battery(monkeypatch, reach=3)
    res = _run(repo, chela, Filer())
    assert len(res["prs"]) == 5
    assert (res["sampled"], res["sample_dropped"], res["sample_prs"]) == (24, 1, 5)
    assert "sampled 24 of 25 new (≤20/PR), 1 dropped" in res["summary"]
    # The owed ran first; the 24 sampled followed, every PR's first before any PR's second.
    assert [m.file for m in battery.ordered[:10]] == ["old.py"] * 10
    assert len(battery.ordered) == 34
    assert {m.file for m in battery.ordered[10:15]} == {f"p{i}.py" for i in range(5)}
    # 3 owed ran; 7 owed + 24 new UNRUN are owed; the dropped one is not.
    assert (res["owed_carried"], res["owed_ran"], res["unrun"], res["owed"]) == (10, 3, 31, 31)
    owed = _owed(chela, repo)
    new = [e for e in owed if e["file"] != "old.py"]
    assert len(new) == 24 and sum(1 for e in new if e["file"] == "p0.py") == 20
    assert all(e["pr"].endswith(("PR 10: big (#10)", "small (#11)", "small (#12)",
                                 "small (#13)", "small (#14)")) for e in new)
    sampled = {(m.file, m.line) for m in battery.ordered}
    [gone] = [ln for ln in range(2, 44, 2) if ("p0.py", ln) not in sampled]
    assert ("p0.py", gone) not in {(e["file"], e["line"]) for e in owed}


def test_a_new_mutation_the_battery_never_reached_is_owed_not_dropped(tmp_path, monkeypatch):
    """Two PRs, one mutation each, nothing owed, the battery reaching none: both are owed."""
    prs = [({"p0.py": _ifs("a", 1)}, "PR 1 (#1)", None),
           ({"p1.py": _ifs("b", 1)}, "PR 2 (#2)", None)]
    repo, chela = _repo(tmp_path, prs=prs), tmp_path / "chela"
    _Battery(monkeypatch, reach=0)
    res = _run(repo, chela, Filer())
    assert (res["sampled"], res["sample_dropped"], res["owed"]) == (2, 0, 2)
    assert "dropped" not in res["summary"]
    assert {e["file"] for e in _owed(chela, repo)} == {"p0.py", "p1.py"}


@pytest.mark.parametrize("status, unmeasured", [
    ("UNPARSEABLE", 9), ("INVALID", 9), ("NOT_APPLIED", 9), ("KILLED", 0)])
def test_the_owed_ledger_counts_down_to_zero_when_the_owed_run(tmp_path, monkeypatch, status,
                                                                unmeasured):
    """The 11-28 night: 9 owed, no new PR, all 9 measured. They leave the owed set, whatever
    answer they came out with, and the notice says which of them gave no verdict."""
    repo = _repo(tmp_path, prs=[({"old.py": _ifs("o", 9)}, "an old PR (#1)", OLD)])
    chela = tmp_path / "chela"
    _owe(chela, repo, "old.py", "o", 9)
    battery = _Battery(monkeypatch, reach=9, status=status)
    res = _run(repo, chela, Filer())
    assert res["prs"] == [] and len(battery.ordered) == 9
    assert (res["owed_carried"], res["owed_ran"], res["owed"]) == (9, 9, 0)
    assert res["owed_unmeasured"] == unmeasured
    assert _owed(chela, repo) == []
    said = (", 9 of them without a verdict (unparseable, invalid or not applied)"
            if unmeasured else "")
    assert f"9 owed from earlier nights (9 ran{said}) — 0 owed to the next night" in (
        res["summary"])
    # The next night has nothing to measure again.
    nxt = _run(repo, chela, Filer(), now=res["at"] + DAY)
    assert (nxt["status"], nxt["reason"]) == ("skipped", "no_merges")


def test_an_owed_mutation_whose_suite_timed_out_stays_owed(tmp_path, monkeypatch):
    """A TIMEOUT is CANNOT VERIFY — a busier box's answer — so it is measured again."""
    repo = _repo(tmp_path, prs=[({"old.py": _ifs("o", 2)}, "an old PR (#1)", OLD)])
    chela = tmp_path / "chela"
    _owe(chela, repo, "old.py", "o", 2)
    _Battery(monkeypatch, reach=2, status=lambda i: ("TIMEOUT", "KILLED")[i])
    res = _run(repo, chela, Filer())
    assert (res["owed_carried"], res["owed_ran"], res["owed_unmeasured"], res["owed"]) == (
        2, 1, 0, 1)
    assert [e["line"] for e in _owed(chela, repo)] == [2]


def test_the_compact_notice_says_unmeasured_in_one_word():
    res = {"workflow": "/x/chelamux/WORKFLOW.md", "status": "clean", "filed": [],
           "survivors": 0, "groups": [], "appended": [],
           "would_file": [], "already_filed": 0, "failed": [], "warnings": [],
           "owed_carried": 9, "owed_ran": 9, "owed_unmeasured": 9, "owed_dropped": [],
           "owed": 0}
    assert "9 owed carried (9 ran, 9 of them unmeasured)" in sweep_nightly._summary(
        res, compact=True)


def test_owed_the_battery_did_not_reach_stay_owed_and_the_ones_it_ran_count_down(
        tmp_path, monkeypatch):
    """9 owed, the battery reaching 4 (UNPARSEABLE): 4 ran, 5 owed to the next night."""
    repo = _repo(tmp_path, prs=[({"old.py": _ifs("o", 9)}, "an old PR (#1)", OLD)])
    chela = tmp_path / "chela"
    _owe(chela, repo, "old.py", "o", 9)
    _Battery(monkeypatch, reach=4, status="UNPARSEABLE")
    res = _run(repo, chela, Filer())
    assert (res["owed_carried"], res["owed_ran"], res["owed"]) == (9, 4, 5)
    assert [e["line"] for e in _owed(chela, repo)] == [10, 12, 14, 16, 18]
