"""The "More employers" group: boards found on public board lists, none ticked unless you tick them."""

from app.services import catalog
from app.services import sources as S
from app.services.catalog_boards import BOARDS
from app.services.sources.tokens import PLATFORMS


def test_the_group_exists_and_comes_before_the_no_feed_group():
    ids = [g for g, _ in catalog.GROUPS]
    assert "more" in ids and ids.index("more") < ids.index("alerts")
    assert BOARDS, "the board list is empty"
    assert {c.group for c in catalog.CATALOG if c.id in {b[0] for b in BOARDS}} == {"more"}


def test_every_board_is_a_valid_source_that_no_other_company_already_reads():
    hand_listed = {t for c in catalog.CATALOG if c.group != "more" for t in c.sources}
    ids = [i for i, _, _ in BOARDS]
    tokens = [t for _, _, t in BOARDS]
    assert len(set(ids)) == len(ids), "an id appears twice"
    assert len(set(tokens)) == len(tokens), "a board appears twice"
    for _, name, token in BOARDS:
        assert name.strip() and S.kind_of(token) in PLATFORMS, token
        assert S.parse_source(token) == token, token
        assert token not in hand_listed, f"{token} is already in the hand-made list"


def test_none_is_ticked_by_default_so_a_new_user_and_a_saved_list_read_the_same_companies():
    for i, _, _ in BOARDS:
        comp = catalog.BY_ID[i]
        assert comp.default is False and i not in catalog.DEFAULT_IDS
        assert comp.sources and comp.group == "more"
    assert all(c.default for c in catalog.CATALOG if c.id in catalog.DEFAULT_IDS)
