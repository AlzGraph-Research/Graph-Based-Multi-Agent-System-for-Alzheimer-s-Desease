import pytest

from alzgraph.pipeline.settings import CollectSettings


def test_settings_roundtrip_and_diff():
    s = CollectSettings(max_seeds=100, partners_per_seed=20)
    assert CollectSettings.from_dict(s.to_dict()) == s
    assert CollectSettings.from_dict({"max_seeds": 100}).partners_per_seed == 10
    assert CollectSettings().diff(s) == {"max_seeds": [300, 100], "partners_per_seed": [10, 20]}
    assert s.diff(s) == {}
    with pytest.raises(ValueError):
        CollectSettings.from_dict({"nope": 1})


@pytest.mark.parametrize("kw", [
    {"seed_min_score": 0.01}, {"seed_min_score": 1.5}, {"max_seeds": 10}, {"max_seeds": 601},
    {"partners_per_seed": 4}, {"partners_per_seed": 51}, {"string_min_score": 399},
    {"string_min_score": 951}, {"papers_per_gene": 0}, {"papers_per_gene": 21},
    {"max_seeds": "300"}, {"max_seeds": True}, {"include_kegg": "yes"}])
def test_settings_validate_rejects_out_of_range(kw):
    with pytest.raises(ValueError):
        CollectSettings(**kw).validate()


def test_defaults_validate():
    CollectSettings().validate()
