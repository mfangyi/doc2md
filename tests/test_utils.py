from src.utils import clean_filename, generate_filename_from_url, generate_unique_filename


def test_clean_filename_replaces_invalid_chars():
    assert clean_filename('a\\b/c:d*e?f"g<h>i|j k') == "a_b_c_d_e_f_g_h_i_j_k"


def test_clean_filename_strips_control_chars():
    assert clean_filename("a\x00b\x1fc\x7fd") == "abcd"


def test_clean_filename_strips_leading_trailing_dots_and_spaces():
    assert clean_filename("  report.. ") == "report"
    assert clean_filename(".hidden") == "hidden"


def test_clean_filename_truncates_long_names():
    assert len(clean_filename("x" * 300)) == 100


def test_clean_filename_windows_reserved_names():
    assert clean_filename("CON") == "_CON"
    assert clean_filename("nul.md") == "_nul.md"
    assert clean_filename("COM1") == "_COM1"
    assert clean_filename("LPT9.txt") == "_LPT9.txt"


def test_clean_filename_empty_fallback():
    assert clean_filename("") == "untitled"
    assert clean_filename("...") == "untitled"
    assert clean_filename("..") == "untitled"


def test_clean_filename_keeps_unicode_and_inner_dots():
    assert clean_filename("新闻.技术") == "新闻.技术"


def test_generate_filename_from_url():
    assert generate_filename_from_url("https://example.com/blog/post") == "blog_post"
    assert generate_filename_from_url("https://example.com/only") == "only"
    assert generate_filename_from_url("https://example.com/") == "untitled"


def test_generate_unique_filename():
    existing = {"title"}
    assert generate_unique_filename("title", existing) == "title_1"
    assert generate_unique_filename("title", existing) == "title_2"
    assert generate_unique_filename("other", existing) == "other"
    assert existing == {"title", "title_1", "title_2", "other"}
