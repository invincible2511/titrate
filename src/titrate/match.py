"""Burette's matching: which skills a request needs, from an index that router.py builds.

The hook that runs on every message loads this file, and loading Python modules is most of what a hook costs. So it
imports next to nothing: no pathlib, no hashlib, nothing else of Titrate.
"""

import os
import re

try:
    from _sha2 import sha256  # the same function; hashlib loads OpenSSL for it, which takes longer than this whole file
except ImportError:            # Python 3.11
    from hashlib import sha256

# Chosen by leave-one-out cross-validation on the trigger cases for accuracy first: when the hint fires it should be
# right about 85 percent of the time, with near misses loading a skill under 1 percent. Requests it stays quiet on
# are still covered by candidates(), which an AI can ask for.
MAX_HITS, MIN_SCORE, MIN_TERMS = 2, 12.0, 4
CLOSE = 0.85        # a second skill is suggested too when it scores at least this share of the first
RATIO = 1.2         # otherwise the best skill must beat the runner-up by this factor
# A hint needs this many matching words that are more than chat. In a short message a few words weigh so much that example
# requests alone can add up to a hint, as in "how many bones in the human body" for a skill that writes quizzes. So up to
# this many words, part of the request must be in the skill's own name and description too. Chosen on the dev sets.
HINT_TERMS, SHORT_WORDS, SHORT_OWN = 3, 12, 0.15
# When there is no hint, the skills worth naming as possible. The best one needs this fit: its score, times the share of
# the request's word weight it matches, times half plus the share found in its own name and description. A short request
# cannot add up to a high score, but a skill that matches all of it in its own words is still right. Example requests
# count for less, since they are also about other things: "write a quiz about plants" must not make "water the plants" a
# request for a quiz. The others need this share of its score. Chosen on the trigger cases and the dev sets.
MAX_POSSIBLE, POSSIBLE_FIT, POSSIBLE_TERMS, POSSIBLE_COVER, POSSIBLE_SHARE = 3, 8.0, 2, 0.6, 0.7
LINE_WORDS, LINES, WHOLE_COVER = 25, 10, 0.5   # for a message with several parts, see suggest()
# For a line with several sentences, see _line(): an opening of up to this many words is the request, or a longer one when
# a colon or a dash hands over to the rest. A skill has to match this share of a sentence, or this share of the whole line
# (more of it after such an opening), or this share of a sentence that is asked about alone.
OPENING_WORDS, COLON_WORDS, SENTENCE_COVER, LINE_COVER, OPENING_COVER, ALONE_COVER = 7, 12, 0.5, 0.25, 0.4, 0.4
HEAD, TAIL = 4000, 2000   # characters read of a long message: a log or a file must not make the user wait
NAME_WEIGHT = 3     # the name is the strongest signal
building = False   # while router.py makes the index, which a hook that runs out of time finishes first
INDEX_VERSION = 5
TRIGGERS = ("evals", "triggers")

# NLTK English stopwords plus request filler: ordinary vocabulary is never routing evidence.
STOP = set("""i me my myself we our ours ourselves you your yours yourself yourselves he him his himself she her hers
herself it its itself they them their theirs themselves what which who whom this that these those am is are was were be
been being have has had having do does did doing a an the and but if or because as until while of at by for with about
against between into through during before after above below to from up down in out on off over under again further
then once here there when where why how all any both each few more most other some such no nor not only own same so
than too very s t can will just don should now d ll m o re ve y ain aren couldn didn doesn hadn hasn haven isn ma
mightn mustn needn shan shouldn wasn weren won wouldn also please ok hi hello hey could would via use used uses
using want wants make need get like""".split())
PASTE = "<pasted_content", "</pasted_content"
PARTS = re.compile(r"([^\n]{6,300}?)(?::\s|\n)\s*\S.{19}", re.S)   # a first line, or what comes before a colon, and more
SENTENCES = re.compile("(?<=[.!?:;]) |(?<=[.!?][)\"']) | [-\u2013\u2014] ")
ENDS = ".!?;\"')"   # a sentence that ends otherwise, with a colon or a dash, hands over to what follows
# What people say before a request, as in "Hi Claude, ...", "Ok great, next one: ..." and "Quick question: ...".
GREETING = re.compile(r"""(?:(?:(?:hi|hello|hey|dear|good\ (?:morning|afternoon|evening))(?:\ there|\ again|\ claude|\ all)?(?:\ \w+(?=[,.!]|$))?
    |(?:thanks|thank\ you|great|good|perfect|nice|cool|ok|okay|yes|sure)(?:\ (?:a\ lot|so\ much|again|you|great|good|perfect|thanks))?
    |(?:(?:a|one|another|quick|next|my)\ )*question|(?:and\ )?(?:next|one\ more|another|last)(?:\ (?:one|thing))?)(?:[,.!:]+\s*|$))+""",
                      re.I | re.X)
POINTS = re.compile(r"\b(?:this|that|it|these|those)\b", re.I)   # "proofread this: ..." is about what follows
# How a request starts, as notes rarely do. Things people note down to do, like "call" and "buy", are left out.
ASKS = re.compile(r"""(?:please\ |now\ )*(?:(?:can|could|would|will)\ you|i(?:\ need|\ want|'d\ like)|help|how\ (?:do|can|should|to)|what|why|which|should
    |write|make|create|draft|build|design|plan|fix|add|rewrite|review|check|audit|explain|summari[sz]e|prepare|set\ up|turn|give|cut|improve|outline
    |translate|analy[sz]e|compare|convert|debug|find|generate|optimi[sz]e|refactor|research|suggest|test|tighten|speed\ up|shorten|edit|develop
    |calculate|estimate|deploy|configure|implement|investigate|recommend|show|list|organi[sz]e|proofread|critique|migrate|document|update)\b""", re.I | re.X)
CODE = re.compile(r"[;{}=<>|]|\w\(|\w_\w")
NOISE = re.compile(r"https?://\S+|(?:~|\.{0,2})/[\w./-]+|`[^`]*`")


def stem(word: str) -> str:
    """Light suffix stripping; it only has to map request and description forms of a word to the same key."""
    for suf, rep in (("ations", "at"), ("ation", "at"), ("ators", "at"), ("ator", "at"), ("ies", "y"), ("sses", "ss"),
                     ("ing", ""), ("ed", ""), ("ers", ""), ("er", ""), ("ors", ""), ("or", ""), ("es", ""), ("s", ""),
                     ("e", "")):
        if word.endswith(suf) and len(word) - len(suf) >= 3 and not (
            suf in ("s", "es") and word[-2:] in ("ss", "us", "is")
        ):
            word = word[: len(word) - len(suf)] + rep
            if suf in ("ing", "ed") and len(word) > 3 and word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]
            break
    return word


# Words of a reply: "sounds good", "that makes sense", "good, next". They count towards a score, but never make a skill
# possible on their own.
CHAT = {stem(w) for w in """ok okay yes yeah yep nope sure thanks thank good great fine nice cool perfect sounds sense makes
made right wrong true exactly agreed done next later again back first second last another one two thing things way bit
lot better best mind changed change instead maybe really still yet already today tomorrow yesterday now new old go going
keep let say said tell show give look see know think try put turn simply simple plain hello hi hey bye remind stop wait
continue start""".split()}
REPLY = CHAT | {"work", "help"}   # in "that works." and "this helps a lot."
# Openings like "Task: ..." and "Urgent - ...", which only introduce the request.
LABELS = CHAT | {stem(w) for w in """task request urgent important actually priority asap work job step help todo reminder question note issue
ticket idea goal topic subject project homework part item number option version sorry well anyway""".split()}


# American and British spelling of the same word, in one of the two. Only pairs that never mean something else.
SPELLINGS = tuple((re.compile(rf"\b{old}"), new) for old, new in (
    (r"([a-z]{3,}?)iz(?=(?:e[sd]?|ers?|ing|ations?)\b)", r"\1is"), ("analyz", "analys"),
    ("(col|fav|hon|lab|behavi|neighb)our", r"\1or"), ("(cance|labe|mode|trave)ll(?=e|ing)", r"\1l"),
    (r"centre(?=s?\b)", "center"), (r"programme(?=s?\b)", "program"), ("catalogue", "catalog"),
    ("licence", "license"), ("practise", "practice"), ("enquir", "inquir")))


def words(text: str) -> list[str]:
    text = text.lower()
    for old, new in SPELLINGS:
        text = old.sub(new, text)
    tokens = re.findall(r"[a-z0-9][a-z0-9+#]*", text)
    return [stem(w) for w in tokens if w not in STOP and len(w) > 1 and not w.isdigit()]


def _split(prompt: str) -> tuple[str, str]:
    """(what the user typed, what they pasted between tags). A tag without its end counts as typed."""
    typed, pasted, at = [], [], 0
    while True:
        start = prompt.find(PASTE[0], at)
        inside = prompt.find(">", start) + 1 if start >= 0 else 0
        end = prompt.find(PASTE[1], inside) if inside else -1
        after = prompt.find(">", end) + 1 if end >= 0 else 0
        if not after:
            return "\n".join(typed + [prompt[at:]]), " ".join(pasted)
        typed.append(prompt[at:start])
        pasted.append(prompt[inside:end])
        at = after


def request_text(prompt: str) -> str:
    """The user's own words; pasted material only counts when the user typed almost nothing around it."""
    own, pasted = _split(prompt)
    own = own[:HEAD]
    if len(words(NOISE.sub(" ", own))) < 4:
        own += " " + " ".join(pasted[:HEAD].split()[:40])
    return NOISE.sub(" ", own)


class Hit:
    __slots__ = ("name", "score", "summary", "path")

    def __init__(self, name: str, score: float, summary: str, path: str) -> None:
        self.name, self.score, self.summary, self.path = name, score, summary, path

    def __repr__(self) -> str:
        return f"Hit({self.name!r}, {self.score})"


def _plain(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "


def _ranked(index: dict, prompt: str) -> list[tuple[float, int, dict]]:
    """(score, matched words, doc) for every skill with any match, best first."""
    text = request_text(prompt)
    q = set(words(text))
    low = _plain(text)
    out = []
    for d in index["docs"]:
        s, hits = 0.0, 0
        for t in q:
            f = d["tf"].get(t)
            if f:
                hits += 1
                s += index["idf"].get(t, 0) * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * d["len"] / index["avg"]))
        if " %s " % d["name"].replace("-", " ") in low:
            s, hits = s + 10, hits + MIN_TERMS            # named explicitly
        if s > 0:
            out.append((round(s, 2), hits, d))
    out.sort(key=lambda x: -x[0])
    return out


def route(index: dict, prompt: str) -> list[Hit]:
    """Skills to suggest automatically: the confident best match, and a near tie; empty when unsure."""
    hits, sure = suggest(index, prompt)
    return hits if sure else []


def suggest(index: dict, prompt: str) -> tuple[list[Hit], bool]:
    """(skills, whether they are a hint). When not, they are only possible: the AI has to judge whether one fits.

    Pasted text (code, a log, an email) matches skills by chance, more the longer it is. So where a message has several
    parts, its lines are asked about on their own, and all of it only counts when a skill covers half of it."""
    own, pasted = _split(prompt)
    if len(own) > HEAD + TAIL:
        own = own[:HEAD] + "\n" + own[-TAIL:]
    lines = [line.strip() for line in own.split("\n") if line.strip()]
    # A greeting on its own line is not the first. A reply is: "looks good, thanks" asks nothing about a paste below it.
    lines = [line for line in lines if not GREETING.match(line) or GREETING.sub("", line, count=1).strip()] or lines
    own = "\n".join(lines)
    parts = PARTS.match(own)
    several = parts or len(lines) > 1 and len(own) > len(lines[0]) + 20
    if not pasted and (not several or len(lines) == 1 and not _looks_like_code(own)):
        return _line(index, own)
    # The first line, the last and those between, but short ones first: long lines and code are likely the pasted part.
    lines = [parts[1] if parts else (lines or [own])[0], *lines[:0:-1][:1], *lines[1:-1]]
    typed = [line for line in lines if len(line.split()) <= LINE_WORDS and not _looks_like_code(line)][:LINES]
    unsure: list[Hit] = []
    for line in typed + [line for line in lines[:1] if line not in typed]:
        hits, sure = _line(index, line)
        if hits and (sure or line in lines[:2]):
            return hits, sure
        unsure = unsure or hits
    if unsure:
        return unsure, False
    longer = [line for line in lines[1:] if line not in typed and not _looks_like_code(line)][:LINES]
    for line in [*longer, prompt]:
        hits, sure = _suggest(index, line, WHOLE_COVER)
        if hits:
            return hits, sure
    return [], False


def _looks_like_code(text: str) -> bool:
    return len(CODE.findall(text)) >= 2


def _line(index: dict, text: str) -> tuple[list[Hit], bool]:
    """suggest() for one line. Notes after a request ("shorten this: met the caterer, ...") match skills too, and some
    fit one perfectly ("Meeting minutes: ..."). Background comes in full sentences, so a short opening is the request:
    then only it and later questions count. Otherwise every sentence does."""
    text = " ".join(text.split())
    sentences = _sentences(text) or [text]
    while True:
        hands_over = sentences[0][-1:] not in tuple(ENDS)
        opening = len(sentences[0].split()) <= (COLON_WORDS if hands_over else OPENING_WORDS)
        if len(sentences) < 2:
            return _suggest(index, sentences[0])
        first, sure = _suggest(index, sentences[0], ALONE_COVER) if opening else ([], False)
        if sure:
            return first, sure
        if first or not (opening and hands_over and _introduces(sentences[0], sentences[1])):
            break
        sentences = sentences[1:]
    text = " ".join(sentences)
    asked = [s for i, s in enumerate(sentences) if not (opening and i) or s.rstrip("\"')]* ").endswith("?")]
    if len(asked) > LINES:
        asked = [*asked[:LINES - 1], asked[-1]]
    hits, sure = _suggest(index, text)
    if first:   # possible from the opening alone, and a hint when the whole line makes it one
        both = [h for h in hits if sure and h.name in [f.name for f in first]]
        if both:
            return both, True
    elif hits:
        doc = next(d for d in index["docs"] if d["name"] == hits[0].name)
        enough = 1 if hands_over else OPENING_COVER if opening else LINE_COVER
        # Named outright counts, but "met the SEO agency" in the notes does not name the skill "seo".
        named = _plain(doc["name"]) in _plain(text if "-" in doc["name"] else " ".join(asked))
        if named or _fit(index, text, doc)[1] >= enough:
            return hits, sure
        for sentence in asked:
            terms, cover, _ = _fit(index, sentence, doc)
            if terms >= POSSIBLE_TERMS and cover >= SENTENCE_COVER:
                return hits, sure
    unsure = first
    for sentence in asked[1:] if first else asked:
        hits, sure = _suggest(index, sentence, ALONE_COVER)
        if hits and sure:
            return hits, sure
        unsure = unsure or hits
    return unsure, False


def _introduces(opening: str, rest: str) -> bool:
    """Whether an opening only leads to the request, as in "Urgent - ..." and "Client project: write ..."."""
    said = set(words(opening))
    return not POINTS.search(opening) and (bool(said - CHAT) and said <= LABELS or bool(ASKS.match(rest)) and not ASKS.match(opening))


def _sentences(text: str) -> list[str]:
    """The sentences that say something, without greetings and replies, which must not count against the rest."""
    found = [GREETING.sub("", s, count=1) if GREETING.match(s) else s for s in SENTENCES.split(text)]
    found = [s for s in found if words(s)]
    kept = [s for s in found if set(words(s)) - (REPLY if POINTS.match(s) else CHAT)]
    # "Try again: ..." and "What do you think - ..." hand over to what follows. Unless that is short, it is only notes.
    if kept and found[0] != kept[0] and found[0][-1] not in ENDS and len(kept[0].split()) > OPENING_WORDS:
        kept.insert(0, found[0])
    return kept


def _suggest(index: dict, text: str, least_cover: float = 0) -> tuple[list[Hit], bool]:
    ranked = _ranked(index, text)
    if not ranked:
        return [], False
    clear = _clear(ranked)
    best, _, doc = ranked[0]
    terms, cover, own = _fit(index, text, doc)
    if cover < least_cover:
        return [], False
    named = _plain(doc["name"]) in _plain(text)
    if clear and (named or terms >= HINT_TERMS and (own >= SHORT_OWN or len(text.split()) > SHORT_WORDS)):
        return _hits(clear), True
    if terms < POSSIBLE_TERMS or cover < POSSIBLE_COVER or best * cover * (0.5 + own) < POSSIBLE_FIT:
        return [], False
    return _hits([r for r in ranked[:MAX_POSSIBLE] if r[0] >= POSSIBLE_SHARE * best]), False


def _fit(index: dict, prompt: str, doc: dict) -> tuple[int, float, float]:
    """(matching words that are more than chat, the share of the request's word weight this skill matches, the share
    in its own name and description). A word that no skill knows weighs as much as the rarest one."""
    asked, rarest = set(words(request_text(prompt))), max(index["idf"].values())
    weight = {t: index["idf"].get(t, rarest) for t in asked}
    cover, own = (sum(w for t, w in weight.items() if t in known) / (sum(weight.values()) or 1) for known in (doc["tf"], doc["own"]))
    return sum(t in doc["tf"] and t not in CHAT for t in asked), cover, own


def _hits(ranked: list[tuple[float, int, dict]]) -> list[Hit]:
    return [Hit(d["name"], s, d["summary"], d["path"]) for s, _, d in ranked]


def _clear(ranked: list[tuple[float, int, dict]]) -> list[tuple[float, int, dict]]:
    if not ranked or ranked[0][0] < MIN_SCORE or ranked[0][1] < MIN_TERMS:
        return []
    picked = [ranked[0]]
    if len(ranked) > 1:
        s1, (s2, h2, _) = ranked[0][0], ranked[1]
        if s2 >= CLOSE * s1 and s2 >= MIN_SCORE and h2 >= MIN_TERMS:
            picked.append(ranked[1])
        elif s1 < RATIO * s2:
            return []   # a near tie with a weak runner-up is ambiguous: stay quiet and let candidates() handle it
    return picked[:MAX_HITS]


def candidates(index: dict, prompt: str, limit: int = 5) -> list[Hit]:
    """The best few skills by score, with no thresholds, for an AI that is looking for a skill."""
    return _hits(_ranked(index, prompt)[:limit])


def _entries(folder: str) -> list[str]:
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def fingerprint(top: str, mine: str | None) -> str:
    """Changes when a skill or its example requests change. Runs on every message, so the library's files are not
    opened: their size, times and file number are compared.

    The modification time alone is not enough, because wheels install with fixed ones, and an upgrade may edit a
    description without changing its size. An upgrade writes new files, though, which get a new creation (or, on
    Linux and macOS, change) time and file number. The user's own skills, in mine, are few and edited by hand, so those
    are read.
    """
    digest = sha256(f"{INDEX_VERSION} {top}".encode("utf-8", "replace"))
    skills, curated = os.path.join(top, "skills"), os.path.join(top, "curated")
    groups = [os.path.join(skills, g) for g in _entries(skills)] + [curated, os.path.join(curated, "share-alike")]
    paths = [os.path.join(g, s, "SKILL.md") for g in groups for s in _entries(g)]
    triggers = os.path.join(top, *TRIGGERS)
    for path in paths + [os.path.join(triggers, n) for n in _entries(triggers) if n.endswith(".yml")]:
        try:
            st = os.stat(path)
        except OSError:   # a folder without a skill, or a plain file beside the folders
            continue
        digest.update(f"{path} {st.st_size} {st.st_mtime_ns} {st.st_ctime_ns} {st.st_ino}\n".encode("utf-8", "replace"))
    own = os.path.join(mine, "skills") if mine else ""
    for path in [os.path.join(own, s, n) for s in _entries(own) for n in ("SKILL.md", "triggers.yml")] if own else []:
        try:
            with open(path, "rb") as f:
                digest.update(f"{path} {os.fstat(f.fileno()).st_size}\n".encode("utf-8", "replace") + f.read())
        except OSError:
            continue
    return digest.hexdigest()[:16]
