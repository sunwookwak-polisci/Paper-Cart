import httpx
import pytest
from fastapi.testclient import TestClient

from paper_cart.crossref import (
    CrossrefError,
    DoiNotFound,
    PaperHit,
    WorkHit,
    fetch_work,
    parse_doi,
    work_url,
)
from paper_cart.db import (
    add_paper,
    list_journals,
    list_journals_by_rank,
    list_papers,
    subscribe_journal,
    upsert_papers,
)
from paper_cart.web import create_app


def _work(doi="10.1000/old1", issns=("1111-2222",), journal="Old Journal", title="An old paper"):
    return WorkHit(
        paper=PaperHit(
            doi=doi,
            title=title,
            authors="Ada Lovelace",
            abstract="Abstract text",
            published_date="1998-03-01",
            url=f"https://doi.org/{doi}",
            citation={"authors": [{"given": "Ada", "family": "Lovelace"}], "volume": "4"},
        ),
        journal_title=journal,
        issns=issns,
        publisher="Old Press",
    )


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("10.1017/S0003055423000011", "10.1017/s0003055423000011"),
        ("  https://doi.org/10.1000/ABC.", "10.1000/abc"),
        ("doi:10.1000/xyz", "10.1000/xyz"),
        ("doi.org/10.1000/xyz", "10.1000/xyz"),
        ("http://dx.doi.org/10.1000/xyz;", "10.1000/xyz"),
        ("not a doi", None),
        ("10.1000", None),
        ("", None),
    ],
)
def test_parse_doi_accepts_bare_dois_and_links(typed, expected):
    assert parse_doi(typed) == expected


def test_work_url_escapes_odd_characters():
    assert work_url("10.1000/a<b>#1", mailto="me@example.org") == (
        "https://api.crossref.org/works/10.1000/a%3Cb%3E%231?mailto=me%40example.org"
    )


def _client(status, payload=None):
    def handler(request):
        return httpx.Response(status, json=payload if payload is not None else {})

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_work_reads_one_article_with_its_journal():
    payload = {
        "message": {
            "DOI": "10.1000/OLD1",
            "type": "journal-article",
            "title": ["An old paper"],
            "author": [{"given": "Ada", "family": "Lovelace"}],
            "issued": {"date-parts": [[1998, 3, 1]]},
            "container-title": ["Old Journal"],
            "ISSN": ["11112222", "3333-4444"],
            "publisher": "Old Press",
            "volume": "4",
        }
    }
    hit = fetch_work("10.1000/old1", client=_client(200, payload))
    assert hit.paper.doi == "10.1000/old1"
    assert hit.paper.title == "An old paper"
    assert hit.paper.citation["volume"] == "4"
    assert hit.journal_title == "Old Journal"
    assert hit.issns == ("1111-2222", "3333-4444")


def test_fetch_work_tells_a_missing_doi_from_other_failures():
    with pytest.raises(DoiNotFound):
        fetch_work("10.1000/missing", client=_client(404))
    with pytest.raises(CrossrefError) as failure:
        fetch_work("10.1000/broken", client=_client(500))
    assert not isinstance(failure.value, DoiNotFound)


def test_fetch_work_refuses_works_that_are_not_journal_articles():
    payload = {"message": {"DOI": "10.1000/ch", "type": "book-chapter", "title": ["A chapter"]}}
    with pytest.raises(CrossrefError, match="not a journal article"):
        fetch_work("10.1000/ch", client=_client(200, payload))


def test_add_paper_saves_an_unknown_journal_unsubscribed(tmp_path):
    create_app(tmp_path)
    db_path = tmp_path / "library.sqlite"
    assert add_paper(db_path, _work(), "read_later") is None
    [paper] = list_papers(db_path, "read_later")
    assert (paper.title, paper.journal_title, paper.published_date) == (
        "An old paper", "Old Journal", "1998-03-01"
    )
    assert '"volume": "4"' in paper.citation_data
    [journal] = list_journals(db_path)
    assert not journal.subscribed
    # A refresh and the custom journal order only ever see subscribed journals.
    assert list_journals(db_path, subscribed_only=True) == []
    assert list_journals_by_rank(db_path) == []
    # Adding it again reports where it already is.
    assert add_paper(db_path, _work(), "done") == "read_later"


def test_add_paper_files_under_a_subscribed_journal_sharing_an_issn(tmp_path):
    create_app(tmp_path)
    db_path = tmp_path / "library.sqlite"
    journal_id = subscribe_journal(db_path, title="Old Journal", issns=("3333-4444",), publisher="")
    add_paper(db_path, _work(issns=("1111-2222", "3333-4444")), "new")
    assert [journal.id for journal in list_journals(db_path)] == [journal_id]


def test_subscribing_later_reuses_the_journal_a_doi_added(tmp_path):
    create_app(tmp_path)
    db_path = tmp_path / "library.sqlite"
    add_paper(db_path, _work(issns=("1111-2222", "3333-4444")), "new")
    journal_id = subscribe_journal(db_path, title="Old Journal", issns=("3333-4444",), publisher="")
    [journal] = list_journals(db_path)
    assert journal.id == journal_id and journal.subscribed


def _app(tmp_path, lookup):
    asked = []

    def fetch_work(doi, *, mailto=None):
        asked.append(doi)
        return lookup(doi)

    app = create_app(tmp_path, fetch=lambda *a, **k: [], fetch_work=fetch_work)
    return app, TestClient(app, base_url="http://127.0.0.1"), asked


def test_add_by_doi_puts_the_paper_in_the_chosen_list(tmp_path):
    app, client, asked = _app(tmp_path, lambda doi: _work(doi=doi))
    page = client.get("/done")
    assert "Add a paper by DOI" in page.text
    # Enter adds to the list on screen: the hidden default button comes first.
    form = page.text[page.text.index('action="/papers/add"'):]
    assert form.index('value="done" class="visually-hidden"') < form.index(">New</button>")
    response = client.post(
        "/papers/add",
        data={"doi": "https://doi.org/10.1000/OLD1", "status": "read_later", "next": "/done"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].startswith("/later?added=")
    assert asked == ["10.1000/old1"]
    assert [paper.doi for paper in list_papers(tmp_path / "library.sqlite", "read_later")] == [
        "10.1000/old1"
    ]
    landed = client.get(response.headers["location"])
    assert "Added “An old paper” to To Read." in landed.text
    # Old papers sort far down, so the note links to a search for just this one.
    assert '<a href="/later?q=10.1000%2Fold1">Show it</a>' in landed.text
    # The note shows once, on the page its link was made for.
    assert "Added “An old paper”" not in client.get("/later").text


def test_add_by_doi_moves_a_paper_already_in_the_library_without_asking_crossref(tmp_path):
    app, client, asked = _app(tmp_path, lambda doi: pytest.fail("no lookup expected"))
    db_path = tmp_path / "library.sqlite"
    journal_id = subscribe_journal(db_path, title="J", issns=("1234-5678",), publisher="")
    upsert_papers(db_path, journal_id, "J", [_work(doi="10.1000/here").paper])
    response = client.post("/papers/add", data={"doi": "10.1000/here", "status": "done"})
    assert "That paper was in New. Moved it to Done." in response.text
    assert [paper.doi for paper in list_papers(db_path, "done")] == ["10.1000/here"]
    # The move can be undone like any other.
    client.post("/undo", data={"next": "/"})
    assert [paper.doi for paper in list_papers(db_path, "new")] == ["10.1000/here"]
    again = client.post("/papers/add", data={"doi": "10.1000/here", "status": "new"})
    assert "That paper is already in New." in again.text


def test_add_by_doi_explains_what_went_wrong_and_keeps_the_typed_doi(tmp_path):
    def lookup(doi):
        if doi == "10.1000/missing":
            raise DoiNotFound("missing")
        raise CrossrefError("Crossref could not be reached.")

    app, client, asked = _app(tmp_path, lookup)
    bad = client.post("/papers/add", data={"doi": "hello", "status": "new", "next": "/later"})
    assert bad.url.path == "/later"
    assert "doesn&#39;t look like a DOI" in bad.text
    assert 'value="hello"' in bad.text
    assert '<details class="add-doi" open>' in bad.text
    missing = client.post("/papers/add", data={"doi": "10.1000/missing", "status": "new"})
    assert "Crossref has no paper with the DOI 10.1000/missing." in missing.text
    offline = client.post("/papers/add", data={"doi": "10.1000/x", "status": "new"})
    assert "Crossref could not be reached." in offline.text
    assert list_papers(tmp_path / "library.sqlite", "new") == []
    assert asked == ["10.1000/missing", "10.1000/x"]


def test_add_by_doi_refuses_lists_it_does_not_offer(tmp_path):
    app, client, asked = _app(tmp_path, lambda doi: _work(doi=doi))
    for status in ("removed", "dismissed", "all", "bogus"):
        response = client.post("/papers/add", data={"doi": "10.1000/a", "status": status})
        assert response.status_code == 400
    assert asked == []
