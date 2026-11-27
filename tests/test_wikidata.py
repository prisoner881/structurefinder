from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.sources.wikidata import Wikidata

E = "http://www.wikidata.org/entity/"


def make(rows):
    wd = Wikidata(Context(Config(cache_dir=None)))
    wd.sparql = lambda query: rows
    return wd


def test_parent_owned_by_requires_sole_or_majority_owner():
    assert make([{"other": E + "Q1"}])._majority_owned("Q9", "parents") == [("Q1", "P127")]
    # two owners, no proportions: neither controls
    assert make([{"other": E + "Q1"}, {"other": E + "Q2"}])._majority_owned("Q9", "parents") == []
    # explicit majority proportion
    rows = [{"other": E + "Q1", "prop": "0.6"}, {"other": E + "Q2", "prop": "0.4"}]
    assert make(rows)._majority_owned("Q9", "parents") == [("Q1", "P127")]


def test_children_owned_by_entity():
    rows = [
        {"other": E + "Q10"},                                # sole owner -> child
        {"other": E + "Q11", "coOwner": E + "Q99"},          # co-owned, no proportion -> not a child
        {"other": E + "Q12", "prop": "0.75", "coOwner": E + "Q99"},  # majority -> child
        {"other": E + "Q13", "prop": "0.2"},                 # minority -> not a child
    ]
    got = sorted(q for q, _ in make(rows)._majority_owned("Q9", "children"))
    assert got == ["Q10", "Q12"]
