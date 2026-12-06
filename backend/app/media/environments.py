"""Environments: which painted world each scene of a 3D Short is set in.

The Spotlight Stage (tools/threejs/stage/envs.js) can set a scene in space, at
the ocean, in a city, a desert / wild-west gold rush, a forest, a science lab,
the ancient world or snowy mountains. The choice comes from what is actually
said: every scene is scored on its spoken words (and its on-screen line), and
a scene that clearly talks about a place gets that place; otherwise it takes
the video's main setting. Keyword matching only, so it is free, instant and
needs no model. "stage" is the plain painted night (nothing matched).
"""
from __future__ import annotations

import re

# a word ending in "*" matches any word that starts with it
ENV_WORDS: dict[str, str] = {
    "space": "space planet* star stars galax* universe nasa esa astronaut* rocket* orbit* moon moons mars martian "
             "jupiter saturn venus mercury neptune uranus pluto comet* asteroid* meteor* nebula* cosmic cosmos solar "
             "telescope* alien* satellite* spacecraft probe* sun supernova* light-year* blackhole*",
    "ocean": "ocean* sea seas beach* ship* shipwreck* sail* sailor* boat* wave waves whale* shark* fish fishes coral* "
             "island* underwater pirate* tide* reef* titanic navy harbo* coast* dolphin* octopus* squid* submarine*",
    "city": "city cities town* street* building* skyscraper* traffic car cars urban downtown york london tokyo paris "
            "company companies business* office* internet computer* phone* tech technology app apps factory "
            "factories store* shop* restaurant* bank banks subway train* bridge*",
    "desert": "desert* gold rush cowboy* western outlaw* sand sandy cactus* cacti mine mines mining miner* prospect* "
              "oil texas nevada arizona california klondike camel* sahara dune* frontier saloon* sheriff*",
    "forest": "forest* tree trees jungle* wood woods woodland* animal* wildlife bear* wolf wolves deer fox* bird* "
              "nature plant* leaf leaves rainforest amazon insect* bee bees butterfl* owl* squirrel* mushroom* "
              "fungi fungus dinosaur* species habitat*",
    "lab": "science scientist* lab labs laborator* experiment* chemi* atom* molecul* dna gene genes genetic* cell "
           "cells virus* bacteri* doctor* medic* medicine brain* blood quantum physic* research* researcher* "
           "invent* discover* microscop* vaccine* disease* hospital* robot* ai",
    "ancient": "ancient egypt* pyramid* pharaoh* roman* rome greek* greece empire* king* queen* temple* mummy "
               "mummies histor* medieval castle* knight* viking* archaeolog* tomb* emperor* sphinx gladiator* "
               "civili* ruins myth* legend*",
    "mountains": "mountain* everest himalaya* climb* climber* snow* ice icy glacier* arctic antarctic* polar penguin* "
                 "volcan* winter cold freez* ski* avalanche* summit* peak* alps hike* hiker*",
}
ENV_NAMES = tuple(ENV_WORDS)
_WORD = re.compile(r"[a-z0-9'-]+")


def _matches(word: str, kw: str) -> bool:
    return word.startswith(kw[:-1]) if kw.endswith("*") else word == kw


def env_scores(text: str) -> dict[str, int]:
    words = _WORD.findall((text or "").lower())
    return {env: sum(1 for w in words if any(_matches(w, k) for k in kws.split())) for env, kws in ENV_WORDS.items()}


def _best(sc: dict[str, int]) -> tuple[str, int]:
    env = max(ENV_NAMES, key=lambda e: sc[e])
    return env, sc[env]


def pick_envs(scene_texts: list[str], topic: str = "") -> list[str]:
    """One environment per scene. A scene that mentions a setting at least twice (its line counts double) gets it;
    the rest take the video's main setting, or "stage" when nothing points anywhere."""
    per = [env_scores(t) for t in scene_texts]
    total = env_scores(topic)
    for sc in per:
        for e in ENV_NAMES:
            total[e] += sc[e]
    main, main_score = _best(total)
    main = main if main_score >= 2 else "stage"
    out = []
    for sc in per:
        env, score = _best(sc)
        out.append(env if score >= 2 else main)
    return out


def scene_text(scene: dict, words: list[dict]) -> str:
    """What a scene says: its spoken words (from the word timings) plus its on-screen line, counted twice."""
    s0, s1 = float(scene["start_s"]), float(scene["end_s"])
    spoken = " ".join(w.get("word", "") for w in words if s0 <= w["start"] < s1)
    line = scene.get("emphasis") or ""
    return f"{spoken} {line} {line} {scene.get('narration') or ''}"
