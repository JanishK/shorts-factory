"""Story playbook for scripts, distilled from the "Master animated shorts" skill (measured on animated
Shorts with 14-32M views). Pure text and a deterministic rotation: no extra model calls, no cost."""
from __future__ import annotations

HOOK_RULES = (
    "Hook rules: one sentence, finished within 2-6 seconds, 12 words or fewer. It must contain one strangely specific "
    "detail (a number, a material, a body part), no technical term and no answer. Pick one formula: "
    "(A) a strange act plus stakes, (B) a flat contradiction ('X is impossible in Y, yet...'), or "
    "(C) a status mismatch (someone with almost nothing demands the most expensive thing). "
    "The viewer must ask 'wait, why?'. The second sentence re-grounds them, often starting 'You see,' or 'Imagine'."
)

# (key, title, beats). Beat shares are rough fractions of the spoken script.
STORY_TYPES = {
    "ridiculed_genius": (
        "Ridiculed Genius",
        "Past tense, 'he'. Beats in order: hook (odd act plus warning); the crowd laughs; how the object works on the "
        "surface; the powerful do not care; it seems to fail in public; worse ridicule; alone at the lowest point; "
        "a trigger with three steps of escalation; the warning is ignored; payoff stated plainly; show how it really "
        "works; a closer on what it meant, then stop."),
    "inside_the_system": (
        "Inside the System",
        "Present tense, 'you'. Beats: hook (a contradiction); 'Imagine' you enter the situation; you are offered "
        "something; a catch appears; it escalates; the hidden rule is revealed; a closer on what it means, then stop."),
    "weird_recipe": (
        "Weird Recipe",
        "Present tense, 'you'. Beats: hook (a strange ingredient or step); the steps, each stranger than the last; "
        "the point where it looks like a mistake; the hidden reason it works; a short closer."),
    "escalating_trickster": (
        "Escalating Trickster",
        "Past tense, 'he'. Beats: hook; a small trick that works; each next trick bigger and bolder; the one that "
        "goes too far; the consequence stated plainly; a short closer."),
    "build_chain": (
        "Build Chain",
        "Present tense, 'you'. Beats: hook (the finished strange thing); start from nothing; each step needs the "
        "next thing, one short sentence per step; the final result; a short closer."),
}
_ORDER = list(STORY_TYPES)

VOICE_RULES = (
    "Voice: plain spoken sentences, mostly under 12 words, one idea each. Show the object before the person. "
    "Never present invented drama as documented history; if a story is a legend say 'the story goes'. "
    "Keep the ending short and stop right after the payoff."
)


def story_type_for(idea_id: int | None) -> str:
    """Rotate through the story types by idea id so the daily Shorts vary."""
    return _ORDER[(idea_id or 0) % len(_ORDER)]


def prompt_block(idea_id: int | None) -> str:
    title, beats = STORY_TYPES[story_type_for(idea_id)]
    return f"\nStory shape: {title}. {beats}\n{HOOK_RULES}\n{VOICE_RULES}\nOnly the verified facts may be used."
