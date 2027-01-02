"""Report text as HTML, for the HTML download (FR-42)."""

import pytest

from graph_analytics_ai.product.markdown_html import markdown_to_html


@pytest.mark.parametrize(
    "text, expected",
    [
        ("**Jobs:** 2\n**Time:** 1s", "<p><strong>Jobs:</strong> 2<br/>"),
        ("one\n\ntwo", "<p>one</p><p>two</p>"),
        ("a\r\nb", "<p>a<br/>b</p>"),
        ("Use `_key` *now*", "<p>Use <code>_key</code> <em>now</em></p>"),
        ("_No metrics available._", "<p><em>No metrics available.</em></p>"),
        ("**use `x_y` here**", "<strong>use <code>x_y</code> here</strong>"),
        ("# Top", "<h4>Top</h4>"),
        ("###### Deep", "<h6>Deep</h6>"),
        ("- a\n  more\n- b", "<ul><li>a<br/>more</li><li>b</li></ul>"),
        ("- a\n1. b", "<ul><li>a</li></ul><ol><li>b</li></ol>"),
        ("1. a\n\n2. b", '<ol><li>a</li></ol><ol start="2"><li>b</li></ol>'),
        ("```\n**raw** <x>\n```\nafter", "<pre>**raw** &lt;x&gt;</pre><p>after</p>"),
    ],
)
def test_formats_what_reports_contain(text, expected):
    assert expected in markdown_to_html(text)


def test_draws_a_table_and_keeps_every_cell():
    rendered = markdown_to_html(
        "Scores:\n| Key | Score |\n|-----|:-----:|\n| a_b | 1 |\n|| 2 | extra |\nafter"
    )

    assert rendered == (
        "<p>Scores:</p>"
        "<table><thead><tr><th>Key</th><th>Score</th></tr></thead><tbody>"
        "<tr><td>a_b</td><td>1</td></tr>"
        "<tr><td></td><td>2</td><td>extra</td></tr>"
        "</tbody></table><p>after</p>"
    )


@pytest.mark.parametrize(
    "text",
    [
        "uc_001_results and uc_002_results",
        "node_a and node_b_",
        "2 * 3 * 4 = 24",
        "5**2 and 3**2",
        "**never closed",
        "| a | b |",
        "-5 is a number",
        "9" * 5000 + ". not a list number",
    ],
)
def test_leaves_other_text_as_it_was_written(text):
    assert markdown_to_html(text) == f"<p>{text}</p>"


def test_blank_text_makes_nothing():
    assert markdown_to_html("") == markdown_to_html(" \n\n") == ""


@pytest.mark.parametrize(
    "wrap", ["{}", "{} **then bold**", "**{}**", "`{}`", "- {}", "# {}", "```\n{}"]
)
def test_escapes_markup_wherever_it_appears(wrap):
    rendered = markdown_to_html(wrap.format("<script>alert('x')</script>"))

    assert "&lt;script&gt;" in rendered
    assert "<script" not in rendered


def test_escapes_markup_in_tables():
    rendered = markdown_to_html("| <b> |\n|---|\n| <img src=x> |")

    assert "<th>&lt;b&gt;</th>" in rendered
    assert "<td>&lt;img src=x&gt;</td>" in rendered


def test_makes_no_links():
    text = "[open](javascript:alert(1))"

    assert markdown_to_html(text) == f"<p>{text}</p>"
