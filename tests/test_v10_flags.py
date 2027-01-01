from test_v10 import built, button, posts, reader, sentence, server, start_then_pause

LOOK = """e => { const s = getComputedStyle(e); return [s.backgroundColor, s.backgroundImage,
    s.textDecorationLine, s.boxShadow, s.borderBottomStyle].join('|') }"""


def marked(page):
    return page.locator('[data-flagged="true"]').evaluate_all("all => all.map(e => Number(e.dataset.seq))")


def reopen(page):
    page.reload()
    sentence(page, 199).wait_for(state="attached")
    page.wait_for_timeout(800)


def test_c_flags_the_highlighted_sentence_before_playing(reader):
    page, seen = reader
    assert marked(page) == []
    page.keyboard.press("c")
    page.locator('[data-seq="20"][data-flagged="true"]').wait_for()
    assert posts(seen, "flags") == [{"mode": "hotkey", "seq": 20}]
    assert marked(page) == [20]


def test_c_works_with_the_page_menu_focused(reader):
    page, seen = reader
    page.get_by_label("Jump to page").focus()
    page.keyboard.press("c")
    page.locator('[data-seq="20"][data-flagged="true"]').wait_for()


def test_flag_marks_look_different_and_survive_reload(reader):
    page, seen = reader
    start_then_pause(page, 40)
    button(page, "Flag").click()
    page.locator('[data-flagged="true"]').first.wait_for()
    before = marked(page)
    assert before
    assert sentence(page, before[0]).evaluate(LOOK) != sentence(page, 150).evaluate(LOOK)
    reopen(page)
    assert marked(page) == before


def test_pressing_c_again_says_it_is_already_saved(reader):
    page, seen = reader
    page.keyboard.press("c")
    status = page.get_by_role("status")
    status.filter(has_text="Flag saved").wait_for()
    page.keyboard.press("c")
    status.filter(has_text="already in your notes").wait_for()
