from app.toolkit.hookscore import best_hook, score_hook
from app.toolkit.outliers import rank_outliers
from app.toolkit.packaging import lint_package
from app.toolkit.retention import analyze


def test_hook_scoring_prefers_concrete_short_hooks():
    good = score_hook("The $5 coin that vanished in 1933")["score"]
    bad = score_hook("Did you know that today we are going to talk about some really interesting old coins?")
    assert good > bad["score"] + 30
    assert any("filler" in n for n in bad["notes"])
    assert score_hook("")["score"] == 0
    assert best_hook(["Did you know coins exist", "Why Rome banned 3 colours"])[0].startswith("Why Rome")
    assert best_hook([]) == ("", 0)


def test_package_lint():
    assert lint_package("The 1933 gold coin nobody may own", "Illegal coin") == []
    p = lint_package("This amazing stuff", "This amazing stuff")
    assert any("vague" in x for x in p) and any("repeats" in x for x in p)
    assert lint_package("") == ["empty title"]


def test_retention_finds_hook_leak_and_cliff():
    curve = [[0, 1.0], [0.05, 0.6], [0.5, 0.55], [0.6, 0.3], [1, 0.25]]
    words = [{"word": "and", "start": 29.0}, {"word": "then", "start": 34.5}]
    r = analyze(curve, 60, words)
    assert r["hook_leak"] > 0.35 and r["cliff_drop"] > 0.2
    assert any("hook" in a for a in r["advice"])
    assert analyze([], 60) == {}


def test_outlier_ranking_uses_channel_median():
    vids = [{"channel": "a", "title": str(i), "views": v} for i, v in enumerate([100, 110, 90, 105, 1000])]
    vids += [{"channel": "big", "title": "x", "views": 10**6}]  # too few videos: skipped
    r = rank_outliers(vids)
    assert r[0]["views"] == 1000 and r[0]["multiple"] == 9.52 and len(r) == 5


def test_hook_advice_mentions_leak_only_when_high():
    from app import learned
    assert "first 3 seconds" in learned.hook_advice({"hook_leak": 0.5})
    assert "first 3 seconds" not in learned.hook_advice({"hook_leak": 0.1})


def test_youtube_source_adds_outlier_multiple(monkeypatch):
    from app.sources import youtube
    items = [{"id": f"v{i}", "snippet": {"title": f"t{i}"}, "statistics": {"viewCount": str(v)}}
             for i, v in enumerate([100, 100, 100, 100, 1000])]
    monkeypatch.setattr(youtube, "_chart", lambda cat: {"items": items})
    c = youtube.most_popular()
    big = [x for x in c if x.raw["video_id"] == "v4"][0]
    small = [x for x in c if x.raw["video_id"] == "v0"][0]
    assert big.raw["outlier_multiple"] == 10.0 and small.raw["outlier_multiple"] == 1.0
    assert big.signal > small.signal
