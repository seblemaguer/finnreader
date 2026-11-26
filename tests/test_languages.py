"""Language catalogue. Run: uv run python tests/test_languages.py"""
from finnreader import languages as L

TOOLS = ["opus-mt", "google", "mymemory"]


def test_lists():
    fi = [e for e in L.sources() if e["code"] == "fi"][0]
    assert fi["name"] == "Finnish" and fi["offline"]
    en = [e for e in L.targets("fi", TOOLS) if e["code"] == "en"][0]
    assert en["offline"] and en["label"] == "English (en)  · offline"
    assert "fi" not in [e["code"] for e in L.targets("fi", TOOLS)]


def test_pair_suggestion_and_memory():
    p = L.pair("fi", "en", TOOLS + ["my-dict"], None)
    assert [(t["name"], t["use"]) for t in p["tools"]] == \
        [("opus-mt", True), ("google", False), ("mymemory", False), ("my-dict", False)]  # offline only
    assert [m["name"] for m in p["models"]][0] == "Helsinki-NLP/opus-mt-fi-en" and p["dictionary"]
    assert any("tc-big" in m["name"] for m in p["models"])                     # a second model to choose
    p = L.pair("fi", "en", TOOLS, {"translators": ["google", "opus-mt"], "opus_model": "my/model"})
    assert [t["name"] for t in p["tools"] if t["use"]] == ["google", "opus-mt"] and p["opus_model"] == "my/model"
    p = L.pair("ga", "fi", TOOLS, None)                                       # no offline model: online ones
    assert not p["models"] and [t["name"] for t in p["tools"] if t["use"]] == ["google", "mymemory"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
