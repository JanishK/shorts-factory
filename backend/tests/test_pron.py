from app.media import tts


def test_spoken_form_replaces_terms_only():
    tts._custom.clear()
    assert tts.spoken_form("C++ is fast. Learn C# and SQL!") == "C plus plus is fast. Learn C sharp and sequel!"
    assert tts.spoken_form("SQLite and AIM") == "SQLite and AIM"


def test_custom_rules_override(tmp_path):
    f = tmp_path / "p.json"
    f.write_text('{"SQL": "S Q L", "Nginx": "engine x"}')
    tts.load_pronunciations(f)
    assert tts.spoken_form("SQL on Nginx") == "S Q L on engine x"
    tts.load_pronunciations(tmp_path / "missing.json")
    assert tts.spoken_form("SQL") == "sequel"


def test_captions_keep_original_spelling(tmp_path):
    tts._custom.clear()
    class B:
        sample_rate = 8000
        seen = []
        def sentence(self, t):
            B.seen.append(t); import numpy as np; return np.ones(4000, "float32") * 0.5
        def weight(self, w): return 1.0
    n = tts.synthesize("I love C++.", B(), tmp_path / "a.wav")
    assert B.seen == ["I love C plus plus."]
    assert [w["word"] for w in n.words] == ["I", "love", "C++."]
