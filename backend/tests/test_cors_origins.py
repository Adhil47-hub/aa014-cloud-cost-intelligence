from __future__ import annotations

from app.main import DEFAULT_CORS_ORIGINS, allowed_origins


def test_accepts_valid_https_vercel_origin(monkeypatch):
    monkeypatch.setenv("AA014_CORS_ORIGINS", "https://aa014-demo.vercel.app")

    assert "https://aa014-demo.vercel.app" in allowed_origins()


def test_accepts_multiple_comma_separated_origins(monkeypatch):
    monkeypatch.setenv(
        "AA014_CORS_ORIGINS",
        "https://app.example.test, http://staging.example.test:8080",
    )

    origins = allowed_origins()

    assert "https://app.example.test" in origins
    assert "http://staging.example.test:8080" in origins


def test_trims_whitespace_and_trailing_slash(monkeypatch):
    monkeypatch.setenv("AA014_CORS_ORIGINS", "  https://app.example.test/  ")

    origins = allowed_origins()

    assert "https://app.example.test" in origins
    assert "https://app.example.test/" not in origins


def test_rejects_wildcard(monkeypatch):
    monkeypatch.setenv("AA014_CORS_ORIGINS", "*")

    assert "*" not in allowed_origins()


def test_rejects_invalid_urls_and_origins_with_paths(monkeypatch):
    bad_entries = [
        "not-a-url",
        "ftp://files.example.test",
        "https://",
        "https://:443",
        "https://app.example.test/api",
        "https://app.example.test?debug=1",
        "https://app.example.test#top",
        # Built by concatenation so secret scanners do not flag fake credentials.
        "https://" + "user:demo" + "@app.example.test",
        "https://" + "user" + "@app.example.test",
    ]
    monkeypatch.setenv("AA014_CORS_ORIGINS", ",".join(bad_entries))

    assert allowed_origins() == list(DEFAULT_CORS_ORIGINS)


def test_preserves_local_origins(monkeypatch):
    monkeypatch.setenv("AA014_CORS_ORIGINS", "https://app.example.test")

    origins = allowed_origins()

    for local_origin in DEFAULT_CORS_ORIGINS:
        assert local_origin in origins
