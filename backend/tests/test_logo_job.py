"""The company logo job: host keys, the small WebP, the site rule, the hours switch. Nothing here needs a database or the network."""
import io

from app.services import logo_job as LJ
from app.services import logos as L


def _png(colour=(20, 90, 160, 255), size=(300, 120)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", size, colour).save(buf, "PNG")
    return buf.getvalue()


def test_a_website_is_kept_under_its_host_without_www():
    assert L.host_of("https://www.Acme.co.uk/about") == "acme.co.uk"
    assert L.host_of("acme.co.uk") == "acme.co.uk"
    assert L.host_of("http://localhost") == "" and L.host_of("") == ""


def test_a_logo_is_shrunk_to_a_small_square_webp_without_stretching():
    from PIL import Image

    data, kind = L._shrink(_png(), "image/png")
    assert kind == "image/webp" and len(data) < 4000
    im = Image.open(io.BytesIO(data))
    assert im.size == (L.SIZE, L.SIZE)
    assert im.getpixel((L.SIZE // 2, L.SIZE // 2))[3] > 200 and im.getpixel((L.SIZE // 2, 2))[3] == 0  # wide logo: centred, transparent above


def test_an_image_that_cannot_be_converted_is_kept_as_it_came():
    assert L._shrink(b"not an image", "image/png") == (b"not an image", "image/png")


def test_both_spellings_of_a_site_share_one_file():
    assert L._paths("acme.co.uk") == L._paths(L.host_of("https://www.acme.co.uk/"))


def test_a_company_gets_its_own_site_then_the_web_found_one():
    row = ("id1", "Acme Plumbing Ltd", "https://www.acmeplumbing.co.uk", "", {"website": "https://acme-plumbing-heating.com", "guardrail": True})
    assert LJ.sites_of(row) == ["acmeplumbing.co.uk", "acme-plumbing-heating.com"]
    assert LJ.sites_of(("id2", "Acme Ltd", "", "", None)) == []


def test_it_only_works_while_running_and_inside_the_night_hours_when_asked():
    run = {"state": "running", "night_only": False}
    assert LJ.active_now(run, 14) is True
    assert LJ.active_now({**run, "night_only": True}, 14) is False
    assert LJ.active_now({**run, "night_only": True}, 3) is True
    assert LJ.active_now({"state": "paused"}, 3) is False and LJ.active_now({"state": "stopped"}, 3) is False


def test_it_starts_stopped():
    assert LJ.DEFAULTS["state"] == "stopped" and LJ.DEFAULTS["seed_done"] is False


def test_a_broken_address_has_no_host_and_never_stops_the_walk():
    # "Invalid IPv6 URL" from one stray bracket used to fail every cycle at the same company, so the job never moved on (3 Dec 2026).
    assert L.host_of("http://[abc") == ""
    assert L.host_of("https://[::1") == ""
    row = ("id1", "Acme Ltd", "http://[acme.co.uk", "", None)
    assert LJ.sites_of(row) == []
    assert LJ.sites_of(("id2", "Acme Ltd", "https://acme.co.uk", "", None)) == ["acme.co.uk"]


def test_a_block_on_a_site_covers_its_sub_sites():
    assert L._covering("shop.acme.co.uk") == ["shop.acme.co.uk", "acme.co.uk", "co.uk"]
    assert L._covering("acme.com") == ["acme.com"]
