"""structurefinder: best-effort, conservative corporate parent/subsidiary discovery.

Given a company name and/or root domain, structurefinder queries free public
sources (GLEIF, SEC EDGAR, Wikidata, UK Companies House and the company's own
website) to determine whether the company has a parent and which subsidiaries
it has, together with a domain for each subsidiary where one can be found.

The tool is deliberately conservative: a relationship is only reported when it
is backed by an authoritative source, or by two independent weaker sources.
"""

__version__ = "0.13.0"
