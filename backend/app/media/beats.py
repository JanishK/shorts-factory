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
              "millionaire* profit* earn earns earned earning* tax taxes taxed debt* loan* invest invested investing investment* investor* economy afford* treasure* jackpot lottery", "star"),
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
    "surprise": ("wow shock* surpris* incredibl* unbeliev* amazing astonish* suddenly sudden boom explod* explosion* "
                 "insane crazy wild bizarre", "star"),
    "celebrate": ("win wins won winning winner* victor* success* celebrat* champion* famous fame record records trophy "
                  "prize* award* best greatest legend* hero*", "star"),
    "danger": ("danger* deadl* deadly kill* killed die died death dead poison* risk* warn* war wars disaster* "
               "fire* burn* attack* threat* toxic venom*", "bolt"),
    "sleep": ("sleep* slept dream* asleep tired nap* bed snore* moon", "eye"),
    "build": ("build* built construct* create created creating creation creator* engineer* tower* bridge* wall* brick* "
              "pyramid* factory machine* tool*", "mountain"),
    "love": ("love loves loved loving lover* sweetheart* friend* famil* kiss* married marri* romance romantic hug hugs hugged hugging mother "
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
# the scene icons (app/media/identity.py ICONS): a talk beat shows the one its words are about
ICON_WORDS = {  # a word ending in "*" matches any word starting with it
    "planet": "planet* space orbit* earth mars jupiter saturn moon* solar galax* universe asteroid* comet*",
    "star": "star stars sun sunlight light shine* bright* supernova* telescope*",
    "atom": "atom* molecul* particle* quantum physic* chemi* element* cell cells cellular dna gene genes genetic* "
            "protein* rna* microrna* stem bacteri* virus* enzyme* tissue* biolog* scien* lab* catenin* signal* "
            "receptor* hormone* neuron* evolution* organism* microscop* experiment*",
    "drop": "water ocean* sea seas rain* river* ice lake* liquid* drink*",
    "leaf": "plant plants tree trees leaf leaves forest* animal* species nature natural life grow* tardigrade* "
            "insect* bird* fish* worm* creature*",
    "bolt": "energy electric* power* lightning battery fast speed* force heat",
    "clock": "time times day days week weeks month months year years ago century centuries hour* minute* second "
             "seconds age ages old older oldest history histor* ancient",
    "heart": "heart* body bodies blood health* healthy human* organ organs muscle* bone* dental teeth tooth heal* "
             "medic* doctor* disease*",
    "eye": "see eye eyes look* vision watch* colour* color*",
    "mountain": "mountain* volcan* rock rocks earthquake* land ground stone* fossil*",
    "wave": "sound* wave* wind air radio music* vibrat*",
}


def icon_ranking(text: str) -> list[str]:
    """The scene icons a phrase is about, most mentioned first (empty when no word points to one)."""
    words = [_norm(w) for w in text.split()]
    sc = {k: sum(1 for w in words if w and any(_matches(w, x) for x in v.split())) for k, v in ICON_WORDS.items()}
    return [k for k in sorted(sc, key=lambda k: -sc[k]) if sc[k]]


def icon_for(text: str, default: str = "") -> str:
    """The scene icon a phrase is about, or `default` when no word points to one."""
    rank = icon_ranking(text)
    return rank[0] if rank else default


_PRIORITY = ("money", "walk", "run", "danger", "celebrate", "travel", "build", "grow", "shrink", "time", "idea",
             "look", "love", "sleep", "surprise", "think")

BREAK_AFTER = re.compile(r"[.!?;:,—–)]['\"”’]?$")
CONJ = {"and", "but", "so", "then", "because", "while", "when", "until", "which", "who", "where", "after", "before",
        "although", "though", "yet", "or", "if", "as"}
MIN_WORDS, MAX_WORDS = 3, 10
MIN_BEAT_S = 1.1  # a beat shorter than this is folded into the one before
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
        if v[0].isdigit() and re.match(r"\s*dollars?\b", text[m.end():], re.I):
            v = "$" + v  # "3 million dollars" shows as $3 million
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


def split_spoken(spoken: str, narrations: list[str]) -> list[str]:
    """The words actually spoken in each scene: the voiceover text shared out by each scene's narration length
    (the same split the Voiceover agent uses to time the scenes). A scene's stored narration is often a summary."""
    toks = spoken.split()
    counts = [max(1, len(n.split())) for n in narrations]
    out, acc, at = [], 0, 0
    for i, c in enumerate(counts):
        acc += c
        end = len(toks) if i == len(counts) - 1 else round(acc * len(toks) / sum(counts))
        out.append(" ".join(toks[at:end]))
        at = end
    return out


def time_beats(scene: dict, words: list[dict]) -> list[dict]:
    """Give each beat start_s/end_s inside the scene, by its share of the scene's spoken words.

    When the spoken words are known and the beats were planned from text of a clearly different length (an older
    storyboard planned from a scene summary), the beats are planned again from what is really said."""
    beats = scene.get("beats") or []
    s0, s1 = float(scene["start_s"]), float(scene["end_s"])
    inside = [w for w in words if s0 <= w["start"] < s1]
    if not beats and inside and all(w.get("word") for w in inside):  # a storyboard from before beats existed
        beats = plan_beats(" ".join(w["word"] for w in inside))
    if not beats:
        return []
    planned = sum(max(1, int(b.get("words") or 1)) for b in beats)
    if inside and all(w.get("word") for w in inside) and not 0.75 <= len(inside) / planned <= 1.34:
        beats = plan_beats(" ".join(w["word"] for w in inside))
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
    spoken_at = lambda a, z, num: next((w["start"] for w in inside if a - 0.05 <= w["start"] < z  # noqa: E731
                                        and re.sub(r"\D", "", w.get("word", ""))[:2] == re.sub(r"\D", "", num)[:2]), a)
    bounds.append(s1)
    out, last_icon, run = [], "", 0
    for b, a, z in zip(beats, bounds, bounds[1:]):
        if z - a < MIN_BEAT_S and out:  # too short to read: fold it into the one before
            prev = out[-1]
            prev["end_s"] = round(z, 3)
            if prev["action"] == "talk" and b.get("action", "talk") != "talk":  # the stronger action wins
                prev["action"] = b["action"]
            if b.get("number") and not prev["number"]:
                prev["number"], prev["number_s"] = b["number"], round(spoken_at(a, z, b["number"]), 3)
            continue
        rank = icon_ranking(b.get("text", ""))
        icon = rank[0] if rank else last_icon  # a phrase with no topic word keeps the topic of the one before
        run = run + 1 if icon == last_icon else 0
        if run >= 2 and len(rank) > 1:  # the same icon a third time in a row: show the phrase's second subject
            icon, run = rank[1], 0
        num = b.get("number") or ""
        out.append({"action": b.get("action", "talk"), "number": num, "icon": icon, "start_s": round(a, 3), "end_s": round(z, 3)})
        if num:  # the count starts when the number is said, not when the phrase starts
            out[-1]["number_s"] = round(spoken_at(a, z, num), 3)
        last_icon = icon
    return out


def fill_icons(scenes: list[dict]) -> None:
    """Beats that never got a topic icon take the video's main topic (the commonest icon), else the scene's own."""
    seen = [b["icon"] for s in scenes for b in s.get("beats") or [] if b.get("icon")]
    main = max(set(seen), key=seen.count) if seen else ""
    for s in scenes:
        for b in s.get("beats") or []:
            b["icon"] = b.get("icon") or main or s.get("icon") or "question"


def icon_2d(action: str, scene_icon: str) -> str:
    """The 2D renderer's icon for a beat (it has no animated actions, so it changes the icon)."""
    return ACTIONS.get(action, ("", ""))[1] or scene_icon
