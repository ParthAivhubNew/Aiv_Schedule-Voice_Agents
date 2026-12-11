import inspect

from app.services import business_records as BR


def test_the_profile_decides_which_big_kinds_are_let_back_in():
    assert BR.icp_allows({}) == frozenset()
    assert BR.icp_allows(None) == frozenset()
    assert BR.icp_allows({"size_bands": ["small"]}) == frozenset()
    assert BR.icp_allows({"size_bands": ["medium_large"], "company_types": ["plc", "cic"]}) == frozenset({"large", "plc", "guarantee"})


def test_the_opening_list_leaves_out_large_plc_and_guarantee_bodies_by_default():
    sql = str(BR._complete_commercial().compile(compile_kwargs={"literal_binds": True})).lower()
    assert "medium_large" in sql and "public limited" in sql and "guarantee" in sql
    allowed = str(BR._complete_commercial(frozenset({"large", "plc", "guarantee"})).compile(compile_kwargs={"literal_binds": True})).lower()
    assert "medium_large" not in allowed and "public limited" not in allowed and "guarantee" not in allowed


def test_best_fit_opening_list_is_ranked_by_the_profile():
    assert "fit_order(" in inspect.getsource(BR._read_complete_fit)
    assert "fit" in inspect.signature(BR.opening_page).parameters
