"""Beats: the narration cut into phrases, each with an on-stage action that matches the words."""
from app.agents import animation_director as dir_mod
from app.media import beats, render, render3d


def test_split_beats_cuts_at_phrases():
    bs = beats.split_beats("He walked for days. Then he found gold worth $50,000, which made him rich overnight.")
    assert [b["text"] for b in bs][0] == "He walked for days."
    assert all(3 <= b["words"] <= 10 for b in bs)
    assert sum(b["words"] for b in bs) == 15


def test_actions_follow_the_words():
    assert beats.guess_action("a young man walked to the river") == "walk"
    assert beats.guess_action("they sold it for $40") == "money"
    assert beats.guess_action("hundreds of years ago") == "time"
    assert beats.guess_action("the sky is blue") == "talk"
    assert beats.number_in("In 1849 he walked 2,000 miles,") == "2,000"  # a year is not an amount to count up
    assert beats.number_in("worth $3 million today") == "$3 million"


def test_model_actions_used_only_when_valid():
    bs = beats.plan_beats("He ran away fast. It cost a fortune.", ["love", "nonsense"])
    assert [b["action"] for b in bs] == ["love", "money"]
    bs = beats.plan_beats("He ran away fast. It cost a fortune.", ["talk", "talk"])
    assert [b["action"] for b in bs] == ["run", "money"]


def test_beats_are_timed_from_the_words():
    words = [{"word": w, "start": 1.0 + 0.4 * i, "end": 1.3 + 0.4 * i} for i, w in enumerate("He walked home. Then he got rich.".split())]
    scene = {"start_s": 1.0, "end_s": 4.0, "beats": beats.plan_beats("He walked home. Then he got rich.")}
    tb = beats.time_beats(scene, words)
    assert [b["action"] for b in tb] == ["walk", "money"]
    assert tb[0]["start_s"] == 1.0 and tb[-1]["end_s"] == 4.0 and tb[0]["end_s"] == tb[1]["start_s"]
    assert abs(tb[1]["start_s"] - (words[3]["start"] - 0.05)) < 1e-6
    assert beats.time_beats({"start_s": 0, "end_s": 2}, [{"start": 0.5, "end": 0.8}]) == []
    assert [b["action"] for b in beats.time_beats({"start_s": 1.0, "end_s": 4.0}, words)] == ["walk", "money"]  # old storyboard


def test_director_plan_has_beats_and_jobs_carry_them():
    plan = dir_mod.heuristic_plan([{"narration": "She walked to the river. It held $5,000 in gold coins.", "visual": ""}])[0]
    assert [b["action"] for b in plan["beats"]] == ["walk", "money"]
    fixed, _ = dir_mod.sanitize({"beats": ["travel"]}, "She walked to the river. It held $5,000 in gold coins.", plan)
    assert [b["action"] for b in fixed["beats"]] == ["travel", "money"]
    words = [{"word": "x", "start": 0.2 * i, "end": 0.2 * i + 0.15} for i in range(11)]
    job = render3d.build_job("educational_3d", [{**plan, "start_s": 0, "end_s": 2.3}], words, 2.3)
    assert [b["action"] for b in job["scenes"][0]["beats"]] == ["walk", "money"]
    assert set(job["scenes"][0]["beats"][0]) == {"action", "number", "icon", "start_s", "end_s"}  # no narration text in the job
    assert job["scenes"][0]["beats"][1]["number"] == "$5,000"


def test_2d_icon_follows_the_beat():
    scene = {"template": "icon", "icon": "star", "emphasis": "Hi", "number": "", "camera": "static", "transition": "fade",
             "start_s": 0, "end_s": 2, "beats": [{"action": "talk", "number": "", "start_s": 0, "end_s": 1},
                                                  {"action": "time", "number": "", "start_s": 1, "end_s": 2}]}
    a = render.draw_scene_frame(scene, "cinematic", 0.5, [])
    b = render.draw_scene_frame(scene, "cinematic", 1.5, [])
    assert a.tobytes() != b.tobytes()
    assert render.scene_key(scene, "cinematic", []) != render.scene_key({**scene, "beats": []}, "cinematic", [])


def test_beats_follow_the_spoken_words_not_a_scene_summary():
    spoken = "Stem cells play a huge role in your body. Scientists discovered tiny RNAs that switch genes off. They found it by accident."
    words = [{"word": w, "start": 0.4 * i, "end": 0.4 * i + 0.3} for i, w in enumerate(spoken.split())]
    scene = {"start_s": 0, "end_s": 0.4 * len(words), "icon": "mountain", "beats": beats.plan_beats("RNAs control stem cells.")}
    tb = beats.time_beats(scene, words)
    assert len(tb) >= 3
    assert tb[0]["action"] == "talk" and tb[0]["icon"] == "atom"  # "huge" is not a hug; cells -> atom
    assert any(b["action"] == "idea" for b in tb)
    assert beats.split_spoken("a b c d e f", ["x", "y y"]) == ["a b", "c d e f"]
    plan = dir_mod.heuristic_plan([{"narration": "Summary.", "visual": ""}], ["He walked home. Then he got rich."])[0]
    assert [b["action"] for b in plan["beats"]] == ["walk", "money"]


def test_numbers_count_from_when_they_are_said():
    spoken = "Months later he found gold nuggets worth $50,000 in the river."
    words = [{"word": w, "start": 0.5 * i, "end": 0.5 * i + 0.4} for i, w in enumerate(spoken.split())]
    tb = beats.time_beats({"start_s": 0, "end_s": 6, "beats": beats.plan_beats(spoken)}, words)
    assert tb[0]["number"] == "$50,000" and tb[0]["number_s"] == 3.5
    assert beats.number_in("it sold for 3 million dollars") == "$3 million"


def test_a_folded_short_beat_keeps_its_action():
    words = [{"word": w, "start": t, "end": t + 0.2} for w, t in
             [("He", 0.0), ("spent", 0.3), ("it", 0.6), ("all", 0.9), ("fast", 1.2), ("tonight.", 1.5), ("He", 1.8), ("lost", 2.0), ("everything.", 2.2)]]
    scene = {"start_s": 0, "end_s": 2.5, "beats": [{"words": 6, "action": "talk", "number": ""}, {"words": 3, "action": "shrink", "number": ""}]}
    tb = beats.time_beats(scene, words)
    assert len(tb) == 1 and tb[0]["action"] == "shrink"
