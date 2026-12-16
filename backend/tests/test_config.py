import json

from textcut.config import AppConfig, load_config, save_config


def test_defaults(tmp_path):
    cfg = load_config(tmp_path / "c.json")
    assert cfg.padding_ms == 30
    assert cfg.default_fps == 25.0
    assert cfg.words_per_caption == 6
    assert cfg.max_chars_per_line == 42
    ticked = {k for k, c in cfg.filler_categories.items() if c.default_on}
    assert ticked == {"um", "uh", "hm", "mm"}
    for key in ["you know", "so", "like", "i mean", "well", "right",
                "sort of", "kind of", "mm-hmm", "repeated"]:
        assert key in cfg.filler_categories
        assert not cfg.filler_categories[key].default_on


def test_roundtrip_keeps_api_key(tmp_path):
    path = tmp_path / "c.json"
    cfg = load_config(path)
    cfg.elevenlabs_api_key = "k-test"
    save_config(cfg, path)
    again = load_config(path)
    assert again.elevenlabs_api_key == "k-test"
    assert json.loads(path.read_text())["elevenlabs_api_key"] == "k-test"


def test_corrupt_config_falls_back_to_defaults(tmp_path):
    path = tmp_path / "c.json"
    path.write_text("{not json")
    cfg = load_config(path)
    assert isinstance(cfg, AppConfig)
    assert cfg.padding_ms == 30


def test_config_cut_style_defaults(tmp_path):
    assert AppConfig().gap_ms == 250 and AppConfig().crossfade_ms == 20
    p = tmp_path / "old.json"
    p.write_text(json.dumps({"padding_ms": 40}))
    cfg = load_config(p)
    assert cfg.gap_ms == 250 and cfg.crossfade_ms == 20 and cfg.padding_ms == 40
