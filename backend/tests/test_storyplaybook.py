from app.agents.scriptwriter import check
from app.toolkit.storyplaybook import STORY_TYPES, prompt_block, story_type_for


def test_rotation_covers_all_types():
    assert {story_type_for(i) for i in range(len(STORY_TYPES))} == set(STORY_TYPES)


def test_prompt_block_has_hook_rules():
    assert "wait, why" in prompt_block(3)


def test_weak_filler_hook_rejected():
    c = {"hook": "Did you know about stuff", "body": " ".join(["word"] * 60), "payoff": "End.", "scenes": [{}] * 3}
    assert any("weak hook" in p for p in check(c, "", 30))
