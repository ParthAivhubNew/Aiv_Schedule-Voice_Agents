"""D-9: a search answer is one line from the filters, one sentence of advice, then the buttons; the detail sits under "Worked for"."""
from app.services.search_guard import reply_text, work_steps

SIC = 'Searched "{w}" by its SIC codes (43220), the company\'s main activity'
SUMMARY = "Plumbers (SIC 43220) · Leeds · 362 companies · 0 with a phone"


def test_reply_is_the_summary_and_one_sentence_however_many_synonyms():
    changes = [SIC.format(w=w) for w in ("plumber", "plumbing", "heating engineer", "plumber")]
    extras = ["None of these has a phone number on file yet; use Get contacts on the ones you want to look them up.", "Also try Bradford."]
    model = "I searched Leeds for plumbers by SIC code. Here are 362 matching companies. Plumbers (SIC 43220) in Leeds: 362 companies."
    out = reply_text(SUMMARY, changes, extras, model)
    assert out == SUMMARY + ". None of these has a phone number on file yet; use Get contacts on the ones you want to look them up."
    assert "SIC codes" not in out and out.count("362") == 1


def test_without_a_note_the_model_gives_one_short_sentence_that_does_not_restate_the_search():
    out = reply_text(SUMMARY, [], [""], "Here are the plumbers I found. Call the newer ones first, they are often still building a customer base. Also save them.")
    assert out == SUMMARY + ". Call the newer ones first, they are often still building a customer base."
    assert reply_text(SUMMARY, [], [], "I searched Leeds by SIC code.") == SUMMARY + "."


def test_the_detail_goes_under_worked_for_once():
    steps = [{"label": "Searched the company register", "detail": "x"}, {"label": "Adjusted the search", "detail": "a"},
             {"label": "Searched the company register", "detail": "y"}, {"label": "Adjusted the search", "detail": "b"}]
    changes = [SIC.format(w="plumber"), SIC.format(w="plumbing"), "Read \"phone and email\" as both"]
    extras = ["Few have a phone.", "Also try Bradford."]
    shown = reply_text(SUMMARY, changes, extras)
    out = work_steps(steps, changes, extras, shown)
    labels = [s["label"] for s in out]
    assert labels.count("Adjusted the search") == 1 and labels[-1] == "Also noted"
    adjusted = next(s for s in out if s["label"] == "Adjusted the search")["detail"]
    assert adjusted.count("SIC codes") == 1 and '"plumber", "plumbing"' in adjusted
    assert out[-1]["detail"] == "Also try Bradford."


def test_the_line_leaves_out_the_defaults():
    from app.services.search_guard import summary_line

    line = summary_line({"sic_codes": ["43220"], "towns": ["Leeds"], "status": "Active"}, 362, with_phone=0)
    assert "Status" not in line and "Excluding" not in line and "Town:" not in line
    assert line.startswith("SIC") or "43220" in line
    assert line.endswith("Leeds · 362 companies · 0 with a phone")
