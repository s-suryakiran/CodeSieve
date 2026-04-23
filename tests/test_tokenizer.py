from codesieve.tokenizer import count, looks_minified, using_tiktoken


def test_empty_string_is_zero_tokens():
    assert count("") == 0


def test_count_grows_with_content():
    small = count("def foo():\n    return 1\n", "python")
    big = count("def foo():\n    return 1\n" * 100, "python")
    assert big > small * 50  # roughly linear


def test_looks_minified_flags_long_single_lines():
    assert looks_minified("x" * 500)
    assert not looks_minified("hello\nworld\n")


def test_using_tiktoken_boolean():
    assert isinstance(using_tiktoken(), bool)
