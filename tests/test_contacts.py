from structurefinder import contacts as ct
from structurefinder.attribution import ENTITY, SUBSIDIARY_T, UNCONFIRMED_ORG, UNDETERMINED, RelatedAnalyzer
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import SUBSIDIARY, TIER_A, DomainFinding, Entity, Evidence, OrgRef, Relationship
from structurefinder.related import RelatedDomain, RelatedInput

SEC_SUBMISSIONS = {"phone": "(612) 555-0100",
                   "addresses": {"business": {"street1": "1000 Example Mall", "city": "Minneapolis",
                                              "stateOrCountry": "MN", "zipCode": "55403"}}}
GLEIF_AGENT_HQ = {"attributes": {"entity": {"headquartersAddress": {
    "addressLines": ["1209 Orange Street"], "city": "Wilmington", "postalCode": "19801", "country": "US"}}}}


def profile():
    p = ct.ContactProfile(entity_names=["Acme Retail Corporation"], domains={"acme-x.com"})
    p.add_sec(SEC_SUBMISSIONS)
    p.add_gleif(GLEIF_AGENT_HQ)
    return p


def df_rdap(*contacts, registrar="Example Registrar, LLC", registrar_contacts=("abuse@registrar-x.com",)):
    return {"registrar": registrar, "registrar_contacts": list(registrar_contacts), "contacts": list(contacts)}


def strengths(sig):
    return sorted(s for s, _ in sig)


def test_profile_ignores_registered_agent_addresses():
    p = profile()
    assert [a.source for a in p.addresses] == ["SEC business address"]
    assert "6125550100" in p.phones


def test_email_at_the_entitys_domain_is_strong():
    dc = ct.contacts_from_domainfinder(df_rdap({"role": "registrant", "email": "domains@acme-x.com"}))
    assert strengths(ct.signals(dc, profile())) == ["strong"]
    # technical contacts are often the DNS host: an e-mail at the entity's domain is medium only
    dc = ct.contacts_from_domainfinder(df_rdap({"role": "technical", "email": "dns@acme-x.com",
                                                "phone": "+1.6125550100"}))
    assert strengths(ct.signals(dc, profile())) == ["medium"]
    # ... and not used at all when the entity is an infrastructure provider
    infra = profile()
    infra.entity_names = ["Cloudflare, Inc."]
    assert ct.signals(dc, infra) == []
    # reference domains (related domains registered to the entity) count too
    dc = ct.contacts_from_domainfinder(df_rdap({"role": "administrative", "email": "it@acme-group-x.com"}))
    assert ct.signals(dc, profile()) == []
    assert strengths(ct.signals(dc, profile(), {"acme-group-x.com"})) == ["strong"]


def test_phone_and_address_are_medium():
    dc = ct.contacts_from_domainfinder(df_rdap(
        {"role": "registrant", "email": "someone@mailbox-x.com", "phone": "+1.6125550100",
         "street": "1000 example mall minneapolis mn 55403"}))
    sig = ct.signals(dc, profile())
    assert strengths(sig) == ["medium", "medium"]
    assert any("SEC business phone" in t for _, t in sig) and any("SEC business address" in t for _, t in sig)


def test_address_needs_number_street_and_postcode():
    a = ct.Address("1000 Example Mall", "55403-1234", "SEC business address")
    assert a.matches("1000 Example Mall, Minneapolis MN 55403")
    assert not a.matches("1001 Example Mall, Minneapolis MN 55403")     # other house number
    assert not a.matches("1000 Other Street, Minneapolis MN 55403")     # other street
    assert not a.matches("1000 Example Mall, Minneapolis MN 55404")     # other postcode
    eu = ct.Address("Avenue Exemple 55", "1800", "GLEIF headquarters address")
    assert eu.matches("avenue exemple 55 vevey vaud 1800")
    assert ct.Address("1 Main Street", "10001", "x").key() is not None
    assert ct.Address("Suite 100", "10001", "x").key() is None          # nothing distinctive


def test_service_contacts_and_registrar_phones_are_ignored():
    p = profile()
    # a brand-protection service's mailbox and phone
    dc = ct.contacts_from_domainfinder(df_rdap(
        {"role": "administrative", "email": "acme@markmonitor.com", "phone": "+1.6125550100"}))
    assert ct.signals(dc, p) == []
    # the registrar's own phone number is not the entity's evidence
    dc = ct.contacts_from_domainfinder(df_rdap({"role": "registrant", "phone": "+1.6125550100"},
                                               registrar_contacts=("+1.6125550100",)))
    assert ct.signals(dc, p) == []
    # privacy-service organisation on the contact
    dc = ct.DomainContacts([ct.Contact("registrant", email="x@acme-x.com", org="Privacy Service")])
    assert ct.signals(dc, p) == []


def test_entity_as_registrar_disables_contacts():
    dc = ct.contacts_from_domainfinder(df_rdap({"role": "registrant", "email": "hostmaster@acme-x.com"},
                                               registrar="Acme Retail Corporation"))
    assert ct.signals(dc, profile()) == []
    assert ct.email_domains(dc, ["Acme Retail Corporation"]) == set()


def test_rdap_vcard_parsing():
    record = {"entities": [
        {"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Registrar, LLC"],
                                                         ["tel", {}, "uri", "tel:+1.5555550199"]]]},
        {"roles": ["registrant"], "vcardArray": ["vcard", [
            ["fn", {}, "text", ""], ["org", {}, "text", "Acme Retail Corporation"],
            ["email", {}, "text", "domains@acme-x.com"],
            ["tel", {"type": "voice"}, "uri", "tel:+1.6125550100"],
            ["adr", {}, "text", ["", "", "1000 Example Mall", "Minneapolis", "MN", "55403", "US"]]]]},
        {"roles": ["technical"], "vcardArray": ["vcard", [["email", {}, "text", "dns@host-x.com"]]]}]}
    dc = ct.contacts_from_rdap(record)
    assert [c.role for c in dc.contacts] == ["registrant", "technical"]
    c = dc.contacts[0]
    assert c.email == "domains@acme-x.com" and c.phone == "+1.6125550100" and "55403" in c.address
    assert dc.service_names == ["Example Registrar, LLC"] and "15555550199" in dc.service_phones
    assert strengths(ct.signals(dc, profile())) == ["medium", "medium", "strong"]


class _Svc:
    def __init__(self):
        self.ctx = Context(Config(cache_dir=None))
        self.rdap = None


def _analyzer(*domains):
    ri = RelatedInput()
    for d in domains:
        ri.add(d)
    entity = Entity(org=OrgRef("Acme Retail Corporation"), domains=["acme-x.com"], anchors=[], sources=[])
    a = RelatedAnalyzer(_Svc(), entity, ri)
    a.contact_profile = profile()
    return a


def _dc(**kw):
    return ct.DomainContacts([ct.Contact("registrant", **kw)])


def test_attribution_places_hidden_registrants_by_contacts():
    ev = Evidence("sec", "sec:exhibit21", TIER_A, "x")
    sub = Relationship(SUBSIDIARY, OrgRef("Acme Pharmacy LLC"), ["unspecified"], "high", [ev], True,
                       domains=[DomainFinding("acmepharmacy-x.com", "stated-website")])
    analyzer = _analyzer(
        RelatedDomain("banner-x.com", contacts=_dc(email="domains@acme-x.com")),
        RelatedDomain("rx-banner-x.com", contacts=_dc(email="it@acmepharmacy-x.com")),
        RelatedDomain("phone-only-x.com", contacts=_dc(phone="+1 612 555 0100")),
        RelatedDomain("licensed-x.com", registrant_org="Acme Brand Licensing Sarl",
                      contacts=_dc(email="domains@acme-x.com")),
        RelatedDomain("silent-x.com", contacts=_dc(email="someone@elsewhere-x.com")))
    attrs = {a.domain: a for a in analyzer.attribute([], [sub])}
    assert attrs["banner-x.com"].attributed_to == ENTITY
    assert "e-mail address at the entity's domain acme-x.com" in attrs["banner-x.com"].basis
    assert attrs["rx-banner-x.com"].attributed_to == SUBSIDIARY_T
    assert attrs["rx-banner-x.com"].organisation == "Acme Pharmacy LLC"
    assert attrs["phone-only-x.com"].attributed_to == ENTITY and "phone" in attrs["phone-only-x.com"].basis
    # a named registrant takes precedence over contact evidence
    assert attrs["licensed-x.com"].attributed_to == UNCONFIRMED_ORG
    assert attrs["silent-x.com"].attributed_to == UNDETERMINED


def test_attribution_without_profile_ignores_contacts():
    analyzer = _analyzer(RelatedDomain("banner-x.com", contacts=_dc(email="domains@acme-x.com")))
    analyzer.contact_profile = None
    assert analyzer.attribute([], [])[0].attributed_to == UNDETERMINED


def test_verifier_contact_signals_respect_a_named_registrant():
    from structurefinder.verify import DomainVerifier

    class _Entra:
        def tenant_id(self, d):
            return None

    class _Rdap:
        regs = {"other-x.com": "Someone Else Ltd"}

        def registrant(self, d):
            return self.regs.get(d)

        def contacts(self, d):
            return _dc(email="domains@acme-x.com")

    svc = type("Svc", (), {"ctx": Context(Config(cache_dir=None)), "entra": _Entra(), "rdap": _Rdap()})()
    entity = Entity(org=OrgRef("Acme Retail Corporation"), domains=["acme-x.com"], anchors=[], sources=[])
    v = DomainVerifier(svc, entity)
    v.contact_profile = profile()
    assert strengths(v.contact_signals("hidden-x.com")) == ["strong"]
    assert v.contact_signals("other-x.com") == []
    assert v.verify("hidden-x.com", fetch=False).has("strong")
