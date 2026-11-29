from alerts.masking import mask_in_text, mask_urls


def test_mask_urls_drops_path_query_and_userinfo():
    out = mask_urls("fail https://u:p@hooks.slack.com/services/T/B/SECRET?x=1 done")  # scrub: allow
    assert out == "fail https://hooks.slack.com/… done"


def test_mask_in_text_removes_exact_secret():
    assert "hunter2" not in mask_in_text("bad token hunter2", "hunter2")


def test_local_part_masked_as_whole_word_only():
    """C-029: the bare local part is masked as a word, never inside other words."""
    from alerts.masking import mask_in_text

    out = mask_in_text("550 ana@example.com refused; banana stand; user ana unknown", "ana@example.com")
    assert out == "550 [masked] refused; banana stand; user [masked] unknown"
    assert mask_in_text("user ANA.", "ana@example.com") == "user [masked]."
