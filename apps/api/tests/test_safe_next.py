"""After Google sign-in, people go back only to a page of BSM AI, never to another site."""

import pytest

from app.google_login import safe_next


@pytest.mark.parametrize("path", ["/", "/models", "/access?tab=people", "/chat#top"])
def test_pages_of_the_app_are_kept(path):
    assert safe_next(path) == path


@pytest.mark.parametrize("path", [
    None, "", "models", "https://evil.example", "//evil.example", "/\\evil.example",
    "/\t/evil.example", "/\n/evil.example", "/\r/evil.example", "\t//evil.example", "/ /evil.example",
    "/x\x00y", "/x\x7fy",
])
def test_anything_that_could_reach_another_site_goes_home(path):
    assert safe_next(path) == "/"


def test_long_paths_are_cut():
    assert safe_next("/" + "a" * 500) == "/" + "a" * 299
