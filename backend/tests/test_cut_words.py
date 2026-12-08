from app.services.journeys import cut_words, NAME_MAX


def test_a_text_that_fits_is_left_alone():
    assert cut_words("  introduce myself  ", 50) == "introduce myself"


def test_a_long_text_is_cut_at_a_whole_word_with_dots():
    text = "introduce myself as Hemant Mehta who is Membership advisor for the Federation of Small Businesses"
    out = cut_words(text, 60)
    assert out.endswith("…") and len(out) <= 60
    assert not out[:-1].endswith(" ") and text.startswith(out[:-1])
    assert " " + out[:-1].rsplit(" ", 1)[-1] in text  # the last word is a whole word of the text


def test_a_cut_that_lands_on_a_space_keeps_the_whole_word_before_it():
    assert cut_words("alpha beta gamma", 11) == "alpha beta…"


def test_a_single_long_word_is_cut_anyway():
    assert cut_words("x" * 40, 10) == "x" * 9 + "…"
    assert NAME_MAX >= 120


def test_the_assistants_default_campaign_name_is_cut_at_a_whole_word():
    goal = "Introduce myself as Hemant Mehta who is Membership advisor for the Federation of Small Businesses to local firms"
    name = cut_words(goal, 60)
    assert name.endswith("…") and len(name) <= 60 and goal.startswith(name[:-1]) and goal[len(name) - 1] == " "  # the cut falls between words
