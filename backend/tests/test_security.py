from app import security


def test_names_are_normalized() -> None:
    assert security.normalize_login_name("  Anna ") == "anna"
    assert (
        security.normalize_login_name("ＡＮＮＡ") == "anna"
    )  # full-width letters (NFKC)


def test_name_rules() -> None:
    assert security.is_valid_login_name("anna.m-1")
    assert security.is_valid_login_name("jürgen")
    assert not security.is_valid_login_name("a")
    assert not security.is_valid_login_name("two words")
    assert not security.is_valid_login_name("x" * 33)
    assert not security.is_valid_login_name("a@b.de")


def test_password_hash_is_argon2_and_salted() -> None:
    first = security.hash_password("a long enough password")
    second = security.hash_password("a long enough password")
    assert first.startswith("$argon2id$")
    assert first != second
    assert security.verify_password(first, "a long enough password")
    assert not security.verify_password(first, "another password!!")


def test_verify_never_raises_on_bad_input() -> None:
    assert not security.verify_password("not a hash", "x")
    assert not security.verify_password(None, "x")


def test_tokens_are_random_and_only_hashes_are_comparable() -> None:
    first, second = security.new_token(), security.new_token()
    assert first != second
    assert len(first) >= 40
    assert security.hash_token(first) != first
    assert len(security.hash_token(first)) == 64
