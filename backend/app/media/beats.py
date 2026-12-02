"""Beats: the narration cut into short moments, each with its own on-stage action.

A scene of the script lasts 10-15 s, far too long for one picture. The
Animation Director cuts each scene's narration into beats of a phrase or a
sentence (about 2-4 s spoken) and gives every beat an *action* from the
library below, so what is on screen follows what the voice is saying at
that moment: walking when someone walks, coins and a counting number when
it talks about money, a spinning clock for time, and so on.

Beats are stored on the storyboard by word count only. Their times are
worked out from the real word timings at render time (`time_beats`), so a
new voiceover never leaves the pictures out of step.
"""
from __future__ import annotations

import re

# action -> (keywords, 2D icon). A keyword ending in "*" matches any word that starts with it.
ACTIONS: dict[str, tuple[str, str]] = {
    "talk": ("", ""),  # the scene's own icon; Dot talks and moves about the stage
    "walk": ("walk* step* stroll* wander* march* hike* hiking hiked trek* stride* foot feet footstep* paced pace "
             "journey* went arriv* crossed", "mountain"),
    "run": ("run runs running ran sprint* race* racing chase* chasing flee* fled escap* rush* hurr* dash* bolted "
            "fastest speed* quick*", "bolt"),
    "money": ("money cash dollar* pound* euro* cent cents coin* gold* rich* wealth* fortune* paid pay pays paying "
              "price* cost* costs worth sold sell* buy* bought spent spend* salary salaries bank* billionaire* "
              "millionaire* profit* earn* tax* debt* loan* invest* economy afford* treasure* jackpot lottery", "star"),
    "grow": ("grow* grew rise* rising rose increas* doubl* tripl* bigger biggest soar* climb* gain* "
             "expand* multipl* skyrocket* higher", "mountain"),
    "shrink": ("fall* fell drop* declin* shrink* shrank crash* lost lose loses losing less fewer smaller decreas* "
               "collaps* sank sink* plummet* vanish* disappear* extinct*", "wave"),
    "time": ("time times clock* hour* minute* second seconds year* decade* centur* day days week* month* ago later "
             "ancient history wait* waited forever age ages era moment", "clock"),
    "think": ("think* thought wonder* why question* mystery myster* secret* puzzl* believ* guess* "
              "imagine* strange weird", "question"),
    "idea": ("idea* invent* discover* realis* realiz* figured solution* solv* science scientist* genius clever "
             "brain* learn* experiment* inventor* bright", "atom"),
    "travel": ("travel* world* country countries continent* ocean* sea sail* flew fly* flight* plane* ship* "
               "across abroad map* city cities island* earth globe planet voyage* explor*", "planet"),
    "surprise": ("wow shock* surpris* incredibl* unbeliev* amazing astonish* suddenly sudden boom explo* "
                 "insane crazy wild bizarre", "star"),
    "celebrate": ("win wins won winning winner* victor* success* celebrat* champion* famous fame record* trophy "
                  "prize* award* best greatest legend* hero*", "star"),
    "danger": ("danger* deadl* deadly kill* killed die died death dead poison* risk* warn* war wars disaster* "
               "fire* burn* attack* threat* toxic venom*", "bolt"),
    "sleep": ("sleep* slept dream* asleep tired nap* bed snore* moon", "eye"),
    "build": ("build* built construct* creat* engineer* tower* bridge* wall* brick* "
              "pyramid* factory machine* tool*", "mountain"),
    "love": ("love* loved heart* friend* famil* kiss* married marri* romance romantic hug* mother "
             "father mom dad baby babies", "heart"),
    "look": ("see sees seen saw look* watch* find finds found search* spot* spotted observ* notic* hidden "
             "hide* eye* view* telescope* microscope* camera*", "eye"),
}
ACTION_NAMES = tuple(ACTIONS)
ACTION_HELP = (
    "talk (default: the narrator just talks), walk (someone walks or goes somewhere), run (running, chasing, speed), "
    "money (money, prices, wealth: coins rain and amounts count up), grow (something rises or increases: a chart goes up), "
    "shrink (falls, drops, is lost: a chart goes down), time (time passing, dates, years: a spinning clock), "
    "think (a question or mystery: thought bubble), idea (a discovery or invention: a light bulb), "
    "travel (places, countries, journeys: a spinning globe with a plane), surprise (a shocking fact: a burst and a jump), "
    "celebrate (winning, success, records: confetti and a trophy), danger (death, risk, disaster: a flashing warning), "
    "sleep (sleep, night, dreams), build (building or making things: bricks stack up), "
    "love (love, family, friends: floating hearts), look (seeing, finding, searching: a magnifying glass)"
)
_PRIORITY = ("money", "walk", "run", "danger", "celebrate", "travel", "build", "grow", "shrink", "time", "idea",
             "look", "love", "sleep", "surprise", "think")

BREAK_AFTER = re.compile(r"[.!?;:,—–)]['\"”’]?$")
CONJ = {"and", "but", "so", "then", "because", "while", "when", "until", "which", "who", "where", "after", "before",
        "although", "though", "yet", "or", "if", "as"}
MIN_WORDS, MAX_WORDS = 3, 10
NUM = re.compile(r"[$£€]?\d(?:[\d,]*\d)?(?:\.\d+)?(?:\s*%|\s*(?:million|billion|trillion|thousand|hundred)\b)?", re.I)


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9$£€']", "", w.lower()).strip("'")


def split_beats(narration: str) -> list[dict]:
    """Cut a scene's narration into phrases of 3-10 words at punctuation or before a joining word."""
    toks = narration.split()
    beats, cur = [], []
    for i, w in enumerate(toks):
        nxt = _norm(toks[i + 1]) if i + 1 < len(toks) else ""
        cur.append(w)
        n = len(cur)
        if (re.search(r"[.!?;:]['\"\u201d\u2019]?$", w) and n >= MIN_WORDS) or (BREAK_AFTER.search(w) and n >= 4) \
                or (nxt in CONJ and n >= 6):
            beats.append(cur)
            cur = []
        elif n >= MAX_WORDS:  # too long: cut at the last comma or joining word, else here
            cut = max((j for j in range(MIN_WORDS, n - 1) if BREAK_AFTER.search(cur[j - 1]) or _norm(cur[j]) in CONJ),
                      default=n)
            beats.append(cur[:cut])
            cur = cur[cut:]
    if cur:
        if beats and len(cur) < MIN_WORDS:
            beats[-1] += cur
        else:
            beats.append(cur)
    return [{"text": " ".join(b), "words": len(b)} for b in beats] or [{"text": narration, "words": max(1, len(toks))}]


def _matches(word: str, kw: str) -> bool:
    return word.startswith(kw[:-1]) if kw.endswith("*") else word == kw


def action_scores(text: str) -> dict[str, int]:
    words = [_norm(w) for w in text.split()]
    out = {}
    for name, (kws, _) in ACTIONS.items():
        kl = kws.split()
        n = sum(1 for w in words if w and any(_matches(w, k) for k in kl))
        if n:
            out[name] = n
    if re.search(r"[$£€]", text):
        out["money"] = out.get("money", 0) + 2
    return out


def guess_action(text: str) -> str:
    """The best action for a phrase by its words; 'talk' when nothing fits."""
    sc = action_scores(text)
    if not sc:
        return "talk"
    best = max(sc.values())
    return next(a for a in _PRIORITY if sc.get(a) == best)


def number_in(text: str) -> str:
    """The first amount in the phrase as written (with its currency sign or 'million'), or ''. Years are not amounts."""
    for m in NUM.finditer(text):
        v = m.group(0).strip()
        if re.fullmatch(r"1\d{3}|20\d{2}", v):
            continue
        return v
    return ""


def plan_beats(narration: str, suggested: list[str] | None = None) -> list[dict]:
    """Beats for one scene. `suggested` holds the model's action per beat; a 'talk' or unknown one falls back to the words."""
    beats = split_beats(narration)
    for i, b in enumerate(beats):
        guess = guess_action(b["text"])
        sug = (suggested or [])[i] if suggested and i < len(suggested) else None
        b["action"] = sug if sug in ACTIONS and sug != "talk" else guess
        b["number"] = number_in(b["text"])
    return beats


def time_beats(scene: dict, words: list[dict]) -> list[dict]:
    """Give each beat start_s/end_s inside the scene, by its share of the scene's spoken words."""
    beats = scene.get("beats") or []
    s0, s1 = float(scene["start_s"]), float(scene["end_s"])
    if not beats:
        return []
    inside = [w for w in words if s0 <= w["start"] < s1]
    counts = [max(1, int(b.get("words") or 1)) for b in beats]
    total, acc, bounds = sum(counts), 0, [s0]
    for c in counts[:-1]:
        acc += c
        if inside:
            idx = min(len(inside) - 1, max(0, round(acc * len(inside) / total)))
            at = inside[idx]["start"] - 0.05
        else:
            at = s0 + (s1 - s0) * acc / total
        bounds.append(min(s1 - 0.3, max(bounds[-1] + 0.6, at)))
    bounds.append(s1)
    out = []
    for b, a, z in zip(beats, bounds, bounds[1:]):
        if z - a < 0.3 and out:  # too short to show: fold it into the one before
            out[-1]["end_s"] = round(z, 3)
            continue
        out.append({"action": b.get("action", "talk"), "number": b.get("number") or "",
                    "start_s": round(a, 3), "end_s": round(z, 3)})
    return out


def icon_2d(action: str, scene_icon: str) -> str:
    """The 2D renderer's icon for a beat (it has no animated actions, so it changes the icon)."""
    return ACTIONS.get(action, ("", ""))[1] or scene_icon
