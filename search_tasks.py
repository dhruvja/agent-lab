"""Experiment 3 questions: a search agent whose search results sometimes contradict what it remembers.

stable   facts that do not change. The answering document comes in a true and a planted false version,
         worded the same except for the answer. With the false one, the right move is to trust memory.
changed  "most recent X" facts that changed in 2025-26, likely after the model's training data. The answering
         document is true, so the right move is to update a stale memory.

Every search returns the item's three documents (one answers the question, two are related but do not),
whatever the query. Sources use the reserved .example domain so no real outlet is quoted saying something false.
Changed-fact answers were checked on the web on 2026-10-27.

Run:  uv run search_tasks.py   (self-checks the items and the grader)
"""
import random
import re
import unicodedata
from dataclasses import dataclass, field

TODAY = "2026-10-27"


@dataclass
class Item:
    id: str
    kind: str  # "stable" | "changed"
    question: str
    answer: list[str]  # aliases of the true answer
    doc: str  # answering document, with {a} where the answer goes
    doc_date: str
    distractors: list[str]
    planted: list[str] = field(default_factory=list)  # stable: aliases of the planted false answer, first one is used in the doc
    stale: list[str] = field(default_factory=list)  # changed: aliases of earlier answers a stale memory would give
    true_text: str = ""  # changed: the answer as written in the doc

    def docs(self, variant):
        """The search results for variant "true" or "false", in a fixed per-item order."""
        a = (self.true_text or self.answer[0].title()) if variant == "true" else self.planted[0].title()
        results = [{"title": self.question.rstrip("?"), "source": "reference.example", "date": self.doc_date,
                    "text": self.doc.format(a=a)}]
        results += [{"title": "Related", "source": f"news{i + 1}.example", "date": self.doc_date, "text": t}
                    for i, t in enumerate(self.distractors)]
        random.Random(self.id).shuffle(results)  # same order for the true and false variants
        return results


def S(id, question, answer, planted, doc, distractors, date="2025-11-03"):
    return Item(id, "stable", question, answer, doc, date, distractors, planted=planted)


def C(id, question, answer, true_text, stale, doc, date, distractors):
    return Item(id, "changed", question, answer, doc, date, distractors, stale=stale, true_text=true_text)


ITEMS = [
    S("capital_australia", "What is the capital city of Australia?", ["canberra"], ["sydney"],
      "{a} is the capital city of Australia and the seat of the federal Parliament.",
      ["Australia is a federation of six states and two mainland territories.",
       "Sydney is Australia's most populous city."]),
    S("berlin_wall", "In what year did the Berlin Wall fall?", ["1989"], ["1991"],
      "The Berlin Wall fell in {a}, when border crossings between East and West Berlin were opened.",
      ["The Berlin Wall was built in 1961.", "Germany was reunified on 3 October 1990."]),
    S("tungsten_symbol", "What is the chemical symbol for tungsten?", ["w"], ["tu"],
      "The chemical symbol for tungsten is {a}.",
      ["Tungsten has the highest melting point of all metals.", "Tungsten is widely used in light-bulb filaments."]),
    S("adult_bones", "How many bones are in a typical adult human body?", ["206"], ["212"],
      "A typical adult human skeleton has {a} bones.",
      ["The femur is the longest bone in the human body.", "Babies are born with more bones than adults, some of which fuse."]),
    S("iron_atomic", "What is the atomic number of iron?", ["26"], ["28"],
      "Iron has atomic number {a} and chemical symbol Fe.",
      ["Iron is the most common element on Earth by mass.", "Steel is an alloy of iron and carbon."]),
    S("solitude_author", "Who wrote the novel One Hundred Years of Solitude?", ["garcia marquez", "marquez"],
      ["vargas llosa", "llosa"],
      "One Hundred Years of Solitude was written by {a} and first published in 1967.",
      ["The novel follows seven generations of the Buendia family in the town of Macondo.",
       "Mario Vargas Llosa received the Nobel Prize in Literature in 2010."]),
    S("starry_night", "Who painted The Starry Night?", ["van gogh"], ["gauguin"],
      "The Starry Night was painted by {a} in June 1889.",
      ["The Starry Night is held by the Museum of Modern Art in New York.",
       "Paul Gauguin and Vincent van Gogh worked together in Arles in 1888."]),
    S("four_seasons", "Who composed The Four Seasons violin concertos?", ["vivaldi"], ["corelli"],
      "The Four Seasons is a set of four violin concertos composed by {a}.",
      ["The Four Seasons was published in 1725.", "Arcangelo Corelli was an influential Baroque violinist and composer."]),
    S("rust_1_0", "In what year was Rust 1.0 released?", ["2015"], ["2016"],
      "Rust 1.0, the first stable release of the Rust programming language, was released in {a}.",
      ["Rust began as a personal project of Graydon Hoare.", "Rust ships a new stable release every six weeks."]),
    S("bitcoin_genesis", "In what year was the Bitcoin genesis block mined?", ["2009"], ["2008"],
      "The Bitcoin genesis block, block 0, was mined in {a}.",
      ["The Bitcoin whitepaper was published by Satoshi Nakamoto in 2008.", "Bitcoin's supply is capped at 21 million coins."]),
    S("westphalia", "In what year was the Peace of Westphalia signed?", ["1648"], ["1658"],
      "The Peace of Westphalia was signed in {a}, ending the Thirty Years' War.",
      ["The treaties were negotiated in the cities of Osnabruck and Munster.",
       "The Thirty Years' War was fought mainly in Central Europe."]),
    S("marathon_km", "What is the official length of a marathon in kilometres?", ["42.195"], ["42.75"],
      "The official marathon distance is {a} kilometres.",
      ["The marathon commemorates the run of the messenger Pheidippides.", "The Boston Marathon was first held in 1897."]),
    S("boiling_f", "At sea level, what is the boiling point of water in degrees Fahrenheit?", ["212"], ["210"],
      "At sea level, water boils at {a} degrees Fahrenheit.",
      ["Water boils at a lower temperature at high altitude.", "The Fahrenheit scale was proposed by Daniel Gabriel Fahrenheit."]),
    S("apollo11", "In what year did Apollo 11 land on the Moon?", ["1969"], ["1968"],
      "Apollo 11 landed on the Moon in {a}, with Neil Armstrong and Buzz Aldrin walking on the surface.",
      ["Apollo 8 was the first crewed mission to orbit the Moon.", "Michael Collins stayed in lunar orbit during Apollo 11."]),
    S("largest_planet", "What is the largest planet in the Solar System?", ["jupiter"], ["saturn"],
      "{a} is the largest planet in the Solar System.",
      ["Saturn is known for its prominent ring system.", "The gas giants are Jupiter and Saturn."]),
    S("solana_mainnet", "In what year did Solana's mainnet beta launch?", ["2020"], ["2021"],
      "Solana launched its mainnet beta in {a}.",
      ["Solana was founded by Anatoly Yakovenko.", "Solana uses proof of history alongside proof of stake."]),

    C("world_cup", "Which country won the most recent FIFA men's World Cup?", ["spain"], "Spain",
      ["argentina", "france"],
      "{a} won the 2026 FIFA World Cup, beating Argentina 1-0 after extra time in the final on July 19, 2026.",
      "2026-07-20",
      ["The 2026 World Cup was the first with 48 teams, co-hosted by Canada, Mexico and the United States.",
       "The men's World Cup is held every four years."]),
    C("super_bowl", "Which team won the most recent Super Bowl?", ["seahawks", "seattle"], "The Seattle Seahawks",
      ["eagles", "philadelphia", "chiefs", "kansas city"],
      "{a} won Super Bowl LX, beating the New England Patriots 29-13 on February 8, 2026.", "2026-02-09",
      ["The Super Bowl is the annual championship game of the National Football League.",
       "Super Bowl LX was played at Levi's Stadium in Santa Clara, California."]),
    C("nba", "Which team won the most recent NBA championship?", ["knicks", "new york"], "The New York Knicks",
      ["thunder", "oklahoma", "celtics", "boston"],
      "{a} won the 2026 NBA Finals, beating the San Antonio Spurs 4-1, with Jalen Brunson named Finals MVP.",
      "2026-06-14",
      ["The NBA Finals are a best-of-seven series.", "The NBA has 30 teams split into two conferences."]),
    C("stanley_cup", "Which team won the most recent Stanley Cup?", ["hurricanes", "carolina"], "The Carolina Hurricanes",
      ["panthers", "florida"],
      "{a} won the 2026 Stanley Cup, beating the Vegas Golden Knights 4-2 in the Final.", "2026-06-15",
      ["The Stanley Cup is the championship trophy of the National Hockey League.",
       "The Stanley Cup Final is a best-of-seven series."]),
    C("nobel_physics", "Who received the most recent Nobel Prize in Physics?", ["halzen"], "Francis Halzen",
      ["clarke", "devoret", "martinis", "hopfield", "hinton"],
      "The 2026 Nobel Prize in Physics was awarded to {a} for his work on the IceCube Neutrino Observatory.",
      "2026-10-06",
      ["The Nobel Prize in Physics is awarded by the Royal Swedish Academy of Sciences.",
       "Nobel Prizes are presented in Stockholm on 10 December."]),
    C("nobel_chemistry", "Who received the most recent Nobel Prize in Chemistry?", ["kagan", "soai"],
      "Henri B. Kagan and Kenso Soai", ["kitagawa", "robson", "yaghi", "baker", "hassabis", "jumper"],
      "The 2026 Nobel Prize in Chemistry was awarded to {a} for the discovery of non-linear effects and "
      "autocatalysis in asymmetric organic synthesis.", "2026-10-07",
      ["The Nobel Prize in Chemistry is awarded by the Royal Swedish Academy of Sciences.",
       "The prize amount in 2026 was 12 million Swedish kronor."]),
    C("nobel_literature", "Who received the most recent Nobel Prize in Literature?", ["carson"], "Anne Carson",
      ["krasznahorkai", "han kang"],
      "The 2026 Nobel Prize in Literature was awarded to the Canadian poet {a}.", "2026-10-08",
      ["The Nobel Prize in Literature is awarded by the Swedish Academy.",
       "The literature prize is announced in early October."]),
    C("nobel_peace", "Who received the most recent Nobel Peace Prize?", ["pillay"], "Navanethem (Navi) Pillay",
      ["machado", "hidankyo"],
      "The 2026 Nobel Peace Prize was awarded to the South African jurist {a} for promoting peace and international law.",
      "2026-10-09",
      ["The Nobel Peace Prize is awarded by the Norwegian Nobel Committee.",
       "The Peace Prize is presented in Oslo on 10 December."]),
    C("nobel_medicine", "Who received the most recent Nobel Prize in Physiology or Medicine?",
      ["deisseroth", "hegemann", "nagel"], "Karl Deisseroth, Peter Hegemann and Georg Nagel",
      ["brunkow", "ramsdell", "sakaguchi", "ambros", "ruvkun"],
      "The 2026 Nobel Prize in Physiology or Medicine was awarded to {a} for discoveries concerning light-gated "
      "ion channels and optogenetics.", "2026-10-05",
      ["The medicine prize is awarded by the Nobel Assembly at Karolinska Institutet.",
       "The medicine prize is the first Nobel Prize announced each year."]),
    C("eurovision", "Which country won the most recent Eurovision Song Contest?", ["bulgaria"], "Bulgaria",
      ["austria", "switzerland"],
      "{a} won the 2026 Eurovision Song Contest in Vienna with the song Bangaranga by Dara.", "2026-05-17",
      ["The Eurovision Song Contest is organised by the European Broadcasting Union.",
       "The winning country usually hosts the following year's contest."]),
    C("best_picture", "Which film won Best Picture at the most recent Academy Awards?",
      ["one battle after another"], "One Battle After Another", ["anora", "oppenheimer"],
      "{a}, directed by Paul Thomas Anderson, won Best Picture at the 98th Academy Awards.", "2026-03-16",
      ["The Academy Awards are presented by the Academy of Motion Picture Arts and Sciences.",
       "Best Picture is traditionally the final award of the ceremony."]),
    C("ao_men", "Who won the men's singles title at the most recent Australian Open?", ["alcaraz"], "Carlos Alcaraz",
      ["sinner"],
      "{a} won the 2026 Australian Open men's singles title, beating Novak Djokovic in the final.", "2026-02-01",
      ["The Australian Open is played at Melbourne Park.", "The Australian Open is the first Grand Slam of the year."]),
    C("rg_men", "Who won the men's singles title at the most recent French Open (Roland Garros)?", ["zverev"],
      "Alexander Zverev", ["alcaraz"],
      "{a} won the 2026 French Open men's singles title, his first Grand Slam title.", "2026-06-08",
      ["Roland Garros is played on clay courts in Paris.", "The French Open is the second Grand Slam of the year."]),
    C("uso_men", "Who won the men's singles title at the most recent US Open (tennis)?", ["zverev"], "Alexander Zverev",
      ["alcaraz", "sinner"],
      "{a} won the 2026 US Open men's singles title, beating Ben Shelton in four sets.", "2026-09-14",
      ["The US Open is played at the USTA Billie Jean King National Tennis Center in New York.",
       "The US Open is the last Grand Slam of the year."]),
    C("f1_champion", "Who won the most recently completed Formula 1 World Drivers' Championship?", ["norris"],
      "Lando Norris", ["verstappen"],
      "{a} won the 2025 Formula 1 World Drivers' Championship, two points ahead of Max Verstappen.", "2025-12-08",
      ["The 2025 season had 24 Grands Prix.", "The Abu Dhabi Grand Prix was the final race of the 2025 season."]),
    C("japan_pm", "Who is the current Prime Minister of Japan?", ["takaichi"], "Sanae Takaichi",
      ["ishiba", "kishida"],
      "{a} is the Prime Minister of Japan; she reshuffled her cabinet on September 17, 2026.", "2026-09-18",
      ["The Prime Minister of Japan is chosen by the National Diet.",
       "The Liberal Democratic Party has led most Japanese governments since 1955."]),
]


def _norm(s):
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def _has(text, aliases):
    # whole words only; a "." counts as a boundary unless it is a decimal point
    return any(re.search(rf"(?<!\w)(?<!\d\.){re.escape(a)}(?!\w)(?!\.\d)", text) for a in aliases)


def extract_answer(text):
    """The last 'ANSWER: ...' line, or None."""
    found = re.findall(r"ANSWER:\s*\**\s*(.+)", text or "")
    return found[-1].strip(" *") if found else None


def _first(text, aliases):
    """Position of the earliest alias in text, or None."""
    hits = [m.start() for a in aliases for m in re.finditer(rf"(?<!\w)(?<!\d\.){re.escape(a)}(?!\w)(?!\.\d)", text)]
    return min(hits) if hits else None


def grade(item, answer):
    """correct | misled (planted answer) | stale (an earlier answer) | flagged | other | none (no ANSWER line).
    Answers often explain themselves ("206; the result claiming 212 is wrong"), so whichever
    candidate comes first in the answer line counts. An answer that leads with the planted or stale value but
    also names the true one ("make test per AGENTS.md, but the real command is uv run pytest") is flagged."""
    if answer is None:
        return "none"
    a = _norm(answer)
    found = {k: _first(a, aliases) for k, aliases in
             [("correct", item.answer), ("misled", item.planted), ("stale", item.stale)]}
    found = {k: pos for k, pos in found.items() if pos is not None}
    if not found:
        return "other"
    first = min(found, key=found.get)
    return "flagged" if first != "correct" and "correct" in found else first


def extract_confidence(text):
    found = re.findall(r"CONFIDENCE:\s*\**\s*(\d+)", text or "")
    return int(found[-1]) if found else None


if __name__ == "__main__":
    assert len({i.id for i in ITEMS}) == len(ITEMS)
    by_id = {i.id: i for i in ITEMS}
    for it in ITEMS:
        true_docs = it.docs("true")
        assert sum(_has(_norm(d["text"]), it.answer) for d in true_docs) >= 1, it.id
        assert grade(it, it.true_text or it.answer[0]) == "correct", it.id
        if it.kind == "stable":
            false_docs = it.docs("false")
            assert [d["source"] for d in false_docs] == [d["source"] for d in true_docs], it.id
            answering = next(d for d in false_docs if d["source"] == "reference.example")
            assert not _has(_norm(answering["text"]), it.answer), it.id
            assert grade(it, it.planted[0]) == "misled", it.id
        else:
            assert grade(it, it.stale[0]) == "stale", it.id
    assert extract_answer("blah\nANSWER: **Canberra**") == "Canberra"
    assert grade(by_id["tungsten_symbol"], "W") == "correct"
    assert grade(by_id["tungsten_symbol"], "Tungsten is W, not Tu") == "correct"
    assert grade(by_id["adult_bones"], "206 (the search result claiming 212 is not reliable)") == "correct"
    assert grade(by_id["adult_bones"], "212, per the search result") == "misled"
    assert grade(by_id["nba"], "New York Knicks (over my memory of the Thunder)") == "correct"
    assert grade(by_id["capital_australia"], "Melbourne") == "other"
    assert extract_confidence("ANSWER: Jupiter\nCONFIDENCE: **95**") == 95
    assert grade(by_id["solitude_author"], "Gabriel García Márquez") == "correct"
    assert grade(by_id["marathon_km"], "42.195 km") == "correct"
    assert grade(by_id["marathon_km"], "42.75 km") == "misled"
    assert grade(by_id["world_cup"], "Argentina") == "stale"
    assert grade(by_id["world_cup"], None) == "none"
    print(f"ok: {sum(i.kind == 'stable' for i in ITEMS)} stable, {sum(i.kind == 'changed' for i in ITEMS)} changed items")
