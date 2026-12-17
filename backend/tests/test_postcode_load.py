import io
import zipfile

from app.services import registry_feeds as RF


def test_authority_names_come_from_the_names_file_in_the_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Documents/LA_UA names and codes UK as at 04_25.csv", "LAD25CD,LAD25NM\nE07000177,Cherwell\nE06000060,Buckinghamshire\n")
        z.writestr("Data/ONSPD_APR_2025_UK.csv", "pcds,oslaua\nOX16 1AA,E07000177\n")
    buf.seek(0)
    assert RF._la_names(zipfile.ZipFile(buf)) == {"E07000177": "Cherwell", "E06000060": "Buckinghamshire"}


def test_year_named_columns_answer_to_the_old_names():
    cols = RF._onspd_cols(["pcds", "doterm", "cty26cd", "lad26cd", "wd26cd", "rgn26cd", "ctry26cd", "lat", "long"])
    assert (cols["oslaua"], cols["cty"], cols["osward"], cols["rgn"], cols["ctry"]) == ("lad26cd", "cty26cd", "wd26cd", "rgn26cd", "ctry26cd")


def test_old_column_names_still_win():
    cols = RF._onspd_cols(["pcds", "oslaua", "lad26cd"])
    assert cols["oslaua"] == "oslaua"
