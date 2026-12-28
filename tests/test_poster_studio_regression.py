"""Shared Studio regression checks for PDF headings and compact figures."""
from zephylo.pipeline.v3.extract import parse_markdown_sections


def test_article_heading_survives_publisher_frontmatter():
    title, sections = parse_markdown_sections(
        """## Journal of Applied Engineering
## Research Paper
## Heat spreading in composite substrates under nonuniform loading

Jane Doe, John Smith
## ARTICLE INFO
Keywords: substrate, heat transfer, electronics
## A B S T R A C T
A direct comparison was performed on several samples.
## 1. Introduction
We investigate thermal spreading in high-power electronics.
## 2. Methods
The thermal loads were controlled throughout the test.
## 2.1. Setup
Each sample was instrumented individually.
## 3. Results and discussions
The temperature depends on both thickness and area.
## 4. Conclusions
Changing substrate geometry changes the measured response.
## Declaration of competing interest
The authors report no competing interests.
""", "source")
    assert title == "Heat spreading in composite substrates under nonuniform loading"
    assert [s["kind"] for s in sections] == ["abstract", "intro", "method", "experiments", "conclusion"]
    assert sections[2]["subsections"] == ["2.1. Setup"]
    assert "competing" not in str(sections)


def test_roman_headings_are_not_repeated_titles():
    headings = ("I. Introduction", "II. Experimental Procedures", "III. Results", "IV. Conclusions")
    markdown = "## Measured thermal conductivity in ceramics\n" + "".join(
        f"## {h}\nA paragraph of scientific text for this section.\n" for h in headings)
    title, sections = parse_markdown_sections(markdown, "source")
    assert title == "Measured thermal conductivity in ceramics"
    assert [s["title"] for s in sections] == list(headings)


def test_results_match_uses_evidence_not_figure_count(monkeypatch):
    from zephylo.exemplars.hub import match_poster_exemplar

    monkeypatch.delenv("ZEPHYLO_POSTER_TEMPLATE", raising=False)
    paper = dict(title="Heat spreading in composites",
                 sections=[{"title": "III. Results and discussion"}],
                 figures=[{"caption": "Temperature change"}, {"caption": "Effect of radius"}]
                         + [{"caption": "Diagram"}] * 17,
                 tables=[{}] * 3)
    pick = match_poster_exemplar(None, paper)
    assert pick.exemplar_id == "results_focus"
    assert "19" in pick.match_reason
    assert match_poster_exemplar(None, paper, exemplar_id="cvpr_2025_33828").conference == "CVPR"
    for title, conference in [("Image segmentation", "CVPR"), ("GPU throughput benchmark", "ICML")]:
        assert match_poster_exemplar(None, dict(paper, title=title)).conference == conference
    assert match_poster_exemplar(None, dict(paper, sections=[])).conference == "CVPR"
    assert match_poster_exemplar(None, {}).conference.lower() == "neurips"
