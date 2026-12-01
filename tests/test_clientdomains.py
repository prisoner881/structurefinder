from structurefinder.attribution import ENTITY, Attribution
from structurefinder.clientdomains import find_client_templates, split_client_domains
from structurefinder.models import BrandDomain
from structurefinder.related import RelatedDomain

CLIENTS = ["firstcounty", "harborbank", "lakesidecu", "millcreekfcu", "pinevalley", "rivertown"]
OWN = ["Acme Processing, Inc.", "Acme Card Services LLC"]


def _templates(domains, names=OWN, own_domains=("acme.example",), entity_names=None):
    return {(t.affix, t.position): t.domains
            for t in find_client_templates(list(domains), names, list(own_domains), entity_names)}


def test_prefix_and_suffix_templates_name_clients():
    secure = [f"secure-{c}.com" for c in CLIENTS[:4]]
    email = [f"{c}-email.com" for c in CLIENTS[2:]]
    joined = [f"{c}{x}ips.com" for c in CLIENTS for x in ("", "online")][:10]
    found = _templates(secure + email + joined + ["acmepay.com", "acme-rewards.com"])
    assert found[("secure-", "prefix")] == sorted(secure)
    assert found[("-email", "suffix")] == sorted(email)
    assert found[("ips", "suffix")] == sorted(joined)
    assert not any("acme" in d for ds in found.values() for d in ds)


def test_too_few_domains_are_left_alone():
    assert _templates([f"secure-{c}.com" for c in CLIENTS[:3]]) == {}
    # a suffix written without a hyphen needs more domains
    assert _templates([f"{c}ips.com" for c in CLIENTS]) == {}


def test_brand_families_are_not_client_templates():
    # the fixed part is the entity's own name or brand ("acme-…", "zest-…" with zest.com its brand)
    assert _templates([f"acme-{c}.com" for c in CLIENTS]) == {}
    assert _templates([f"zest-{c}.com" for c in CLIENTS] + ["zest.com"]) == {}
    # short own names count as whole words ("ax-…" for Ax Holdings)
    assert _templates([f"ax-{c}.com" for c in CLIENTS], names=["Ax Holdings SA"]) == {}
    # the varying part is a brand of the entity ("<brand>-latam")
    brands = ["glowly", "sparkle", "tidyhome", "freshco"]
    assert _templates([f"{b}-latam.com" for b in brands] + [f"{b}.com" for b in brands]) == {}
    # environments of the entity's own sites are not clients
    assert _templates([f"test-{c}.com" for c in CLIENTS] + [f"{c}staging.com" for c in CLIENTS * 2]) == {}
    # one programme in several regions: the template widens to the shared name
    assert _templates([f"impact-trailblazer{r}.com" for r in ("", "amer", "apac", "emea")]) == {}
    # generic words as the varying part: the entity's own loyalty programme ("extra-bonus", "extra-reward")
    assert _templates(["extra-bonus.com", "extra-program.com", "extra-program.example", "extra-reward.com",
                       "extra-outremer.com"]) == {}
    # a legal form as the fixed part names companies (joint ventures, affiliates), not clients
    assert _templates([f"{c}-llc.com" for c in CLIENTS]) == {}


def test_entity_name_words_mark_the_entitys_own_naming():
    products = ["sydney", "openroad", "livewell", "brightpath", "tonik", "vivity", "soundcare", "my360",
                "fullcircle", "resolution"]
    health = [f"{p}health.com" for p in products]
    # "<product>health" for Example Health, Inc.: a word of the entity's own name as the fixed part
    assert _templates(health, entity_names=["Example Health, Inc."]) == {}
    assert _templates(health, entity_names=["Example Labs, Inc."]) != {}
    # domains carrying the entity's distinctive first word ("quest" for Quest Diagnostics) are its own
    quest = [f"{p}quest.com" for p in products]
    assert _templates(quest, entity_names=["Quest Diagnostics Incorporated"]) == {}
    # a common first word does not count ("american" in American Example Corp.)
    american = [f"american{p}ips.com" for p in products]
    assert _templates(american, entity_names=["American Example Corp."]) != {}


def test_template_root_is_the_entitys_own_brand():
    # "<place>linksacademy" editions of the entity's own "linkschool" brand: the root domain whose
    # varying part the others extend stays a brand domain
    places = ["alpine", "baytown", "cedarvale", "dunmore", "elmfield", "fairhaven", "glenrock",
              "hillcrest", "ironwood", "juniper"]
    editions = ([f"{p}linksacademy.com" for p in places[:6]]
                + [f"{p}virtualacademy.com" for p in places[6:]])
    found = _templates(editions + ["linksacademy.com"])
    assert found == {("academy", "suffix"): sorted(editions)}


def test_split_moves_client_domains_and_annotates_attributions():
    secure = [f"secure-{c}.com" for c in CLIENTS[:4]]
    brands = [BrandDomain(d, ["Acme Processing, Inc."], signals=["s"], confidence="high")
              for d in secure + ["acmepay.com"]]
    attrs = [Attribution(d, ENTITY, "Acme Processing, Inc.", "registrant names the entity", RelatedDomain(d))
             for d in secure]
    kept, clients = split_client_domains(brands, OWN, ["acme.example"], attrs)
    assert [b.domain for b in kept] == ["acmepay.com"]
    assert [b.domain for b in clients] == sorted(secure)
    c = clients[0].to_dict()
    assert c["template"] == "secure-<client>" and c["operated_for"] and "brands" not in c
    assert all(a.attributed_to == ENTITY and "operated for a client" in a.basis for a in attrs)


def test_word_tail_is_not_a_template():
    # "…collection", "…recognition", "…promotion": "tion" ends longer words, it is not a word of
    # its own; most members continue it with the same letter
    many = [f"{a}{b}" for a in ("north", "south", "east", "west") for b in ("field", "brook", "ridge")]
    tails = ([f"{c}collection.com" for c in many[:7]] + [f"{c}recognition.com" for c in many[7:10]]
             + [f"{c}promotion.com" for c in many[10:12]])
    assert ("tion", "suffix") not in _templates(tails)
    # a whole word after varied client names is still a template, however short
    shops = [f"{c}shop.com" for c in many[:10]]
    assert _templates(shops)[("shop", "suffix")] == sorted(shops)


def test_template_over_the_entitys_own_brands_is_not_for_clients():
    # "<banner>giftcards": most banners are also the entity's own domains (northfield.example,
    # southbrookmarket.example…), so the template is the entity's own scheme, one per banner
    banners = [f"{a}{b}" for a in ("north", "south", "east", "west") for b in ("field", "brook", "ridge")][:10]
    cards = [f"{b}giftcards.com" for b in banners]
    own_sites = [f"{b}market.com" for b in banners[:4]]
    assert ("giftcards", "suffix") not in _templates(cards + own_sites)
    # clients rarely have domains among the provider's own: a few matches do not decide
    assert _templates(cards + own_sites[:2])[("giftcards", "suffix")] == sorted(cards)
