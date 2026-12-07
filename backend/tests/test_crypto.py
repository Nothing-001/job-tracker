from app.crypto import decrypt, encrypt


def test_token_key_from_settings_and_older_tokens_stay_readable(settings):
    settings(token_encryption_key=None, jwt_secret="first-jwt-secret-0123456789-abcdefghij")
    old = encrypt("refresh-1")
    settings(token_encryption_key="a-separate-token-key-0123456789")  # e.g. set later in backend/.env
    assert decrypt(old) == "refresh-1"  # saved before the key was set: still readable
    new = encrypt("refresh-2")
    settings(jwt_secret="rotated-jwt-secret-0123456789-abcdefghij")
    assert decrypt(new) == "refresh-2"  # the token key survives a JWT_SECRET change
    assert decrypt(old) is None  # this one depended on the old JWT_SECRET: the account asks to reconnect
    assert decrypt("not-a-token") is None and decrypt(None) is None
