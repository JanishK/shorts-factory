from app.media import render3d
from app.media.environments import env_scores, pick_envs


def test_scores_match_prefixes():
    assert env_scores("Astronauts orbiting Saturn")["space"] == 3
    assert env_scores("The gold rush miners")["desert"] == 3


def test_scene_takes_its_own_setting_or_the_videos():
    envs = pick_envs(["The rocket left Earth's orbit for Mars", "It took seven months", "Then it landed in the ocean with whales and sharks"])
    assert envs == ["space", "space", "ocean"]


def test_nothing_matched_is_the_plain_stage():
    assert pick_envs(["Hello there", "Thanks for watching"]) == ["stage", "stage"]


def test_job_carries_an_env_per_scene():
    words = [{"word": w, "start": i * 0.3, "end": i * 0.3 + 0.25} for i, w in enumerate("the pyramids of ancient egypt were tombs for pharaohs".split())]
    scenes = [{"template": "icon", "icon": "clock", "emphasis": "Pyramids", "start_s": 0, "end_s": 2.7}]
    job = render3d.build_job("educational_3d", scenes, words, 2.7)
    assert job["version"] == 3 and job["scenes"][0]["env"] == "ancient"
    scenes[0]["env"] = "ocean"   # an env already on the storyboard wins
    assert render3d.build_job("educational_3d", scenes, words, 2.7)["scenes"][0]["env"] == "ocean"
