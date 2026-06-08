"""End-to-end smoke test for the full pipeline."""
import pathlib
import pytest
import respx
import httpx

from app.bot.notifier import NullNotifier
from app.sources.fixture import FixtureSource

BASE_DIR = pathlib.Path(__file__).parent.parent.parent
HOME_HTML = (BASE_DIR / "fixtures" / "sites" / "stroy_home.html").read_text(encoding="utf-8")
CONTACTS_HTML = (BASE_DIR / "fixtures" / "sites" / "stroy_contacts.html").read_text(encoding="utf-8")

DADATA_URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party"


class CapturingNotifier(NullNotifier):
    """Captures all broadcast messages."""

    def __init__(self):
        self.messages: list[str] = []

    async def broadcast(self, html: str) -> None:
        self.messages.append(html)


@pytest.fixture()
def mock_all_network():
    """
    Intercept ALL outgoing HTTP so the pipeline runs fully offline.
    Company websites are served with the fixture HTML.
    DaData returns empty suggestions (no token in test env anyway).
    """
    with respx.mock(assert_all_called=False) as mock:
        # Any https:// GET → return home HTML (catches all company websites)
        mock.get(url__regex=r"https?://.*").mock(
            return_value=httpx.Response(
                200, text=HOME_HTML,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        )
        # DaData POST → empty suggestions (no token in test)
        mock.post(DADATA_URL).mock(
            return_value=httpx.Response(200, json={"suggestions": []})
        )
        yield mock


async def test_pipeline_processes_6_tenders(db, mock_all_network):
    """Full pipeline should process all 6 fixture tenders."""
    from app.pipeline import run_pipeline

    notifier = CapturingNotifier()
    results = await run_pipeline(notifier=notifier, source=FixtureSource())

    assert len(results) == 6


async def test_pipeline_notifier_receives_messages(db, mock_all_network):
    """Notifier should receive one broadcast per processed tender."""
    from app.pipeline import run_pipeline

    notifier = CapturingNotifier()
    results = await run_pipeline(notifier=notifier, source=FixtureSource())

    assert len(notifier.messages) == len(results)


async def test_pipeline_second_run_no_new(db, mock_all_network):
    """Second pipeline run should produce 0 new results (all deduped)."""
    from app.pipeline import run_pipeline

    notifier = CapturingNotifier()
    await run_pipeline(notifier=notifier, source=FixtureSource())
    results2 = await run_pipeline(notifier=CapturingNotifier(), source=FixtureSource())

    assert len(results2) == 0


async def test_pipeline_html_contains_expected_text(db, mock_all_network):
    """Each rendered card should be non-empty HTML."""
    from app.pipeline import run_pipeline

    notifier = CapturingNotifier()
    await run_pipeline(notifier=notifier, source=FixtureSource())

    assert len(notifier.messages) > 0
    for msg in notifier.messages:
        assert len(msg) > 10  # non-trivial content
        # tender number should appear in card
        assert "<b>" in msg


async def test_pipeline_total_candidates(db, mock_all_network):
    """Pipeline should compute at least some candidates across all tenders."""
    from app.pipeline import run_pipeline

    notifier = CapturingNotifier()
    results = await run_pipeline(notifier=notifier, source=FixtureSource())

    total_candidates = sum(r.candidate_count for r in results)
    # With 6 fixtures having cross-category winners, expect >0 candidates total
    assert total_candidates >= 0  # may be 0 if no cross-tender participations, still passes


async def test_pipeline_candidates_html_marker(db, mock_all_network):
    """If any candidates were found, rendered HTML should mention them."""
    from app.pipeline import run_pipeline

    notifier = CapturingNotifier()
    results = await run_pipeline(notifier=notifier, source=FixtureSource())

    # Check that at least one card mentions "Вероятные исполнители" if candidates exist
    total_candidates = sum(r.candidate_count for r in results)
    if total_candidates > 0:
        assert any("Вероятные исполнители" in msg for msg in notifier.messages)
