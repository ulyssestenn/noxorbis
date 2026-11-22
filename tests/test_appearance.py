"""Visual expectations should not promise telescope detail through binoculars."""

from noxorbis import appearance, catalog, ranking


def test_saturns_rings_are_not_promised_with_ordinary_binoculars():
    binoculars = appearance.describe("Saturn", "Planet", "binoculars")
    telescope = appearance.describe("Saturn", "Planet", "telescope")
    assert "do not resolve the rings" in binoculars
    assert "ring system" in telescope


def test_description_changes_with_equipment_for_every_deep_sky_type():
    for kind in {o["type"] for o in catalog.deep_sky_objects()}:
        descriptions = {appearance.describe("test", kind, equipment) for equipment in ranking.EQUIPMENT}
        assert len(descriptions) == 3
        assert all(len(text) > 30 for text in descriptions)


def test_challenging_is_described_as_tentative():
    text = appearance.describe("M31", "Galaxy", "binoculars", "Challenging")
    assert "fleeting hint" in text
    assert "fleeting hint" not in appearance.describe("M31", "Galaxy", "binoculars", "Easy")
