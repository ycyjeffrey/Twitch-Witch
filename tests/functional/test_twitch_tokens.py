"""Unit tests for encrypted broadcaster OAuth token storage and auto-refresh."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography.fernet import Fernet

from app.config import Settings
from app.deps import get_repo
from app.repositories.mock_repo import MockRepository
from app.services.twitch_tokens import (
    TokenDecryptionError,
    TokenRefreshRejectedError,
    TokenRefreshTemporaryError,
    TokenUnavailableError,
    compute_missing_scopes,
    decrypt_token,
    encrypt_token,
    get_valid_broadcaster_access_token,
    normalize_scopes,
)


def _settings(**overrides) -> Settings:
    defaults = {
        "twitch_client_id": "test-client-id",
        "twitch_client_secret": "test-client-secret",
        "auth_secret": "unit-test-auth-secret",
        "token_encryption_key": "",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_encrypt_decrypt_roundtrip_with_fallback_and_explicit_keys():
    s_fallback = _settings()
    ct1 = encrypt_token("live_access_token_123", s_fallback)
    assert ct1 != "live_access_token_123"
    assert decrypt_token(ct1, s_fallback) == "live_access_token_123"

    raw_fernet = Fernet.generate_key().decode("ascii")
    s_fernet = _settings(token_encryption_key=raw_fernet)
    ct2 = encrypt_token("refresh_tok_abc", s_fernet)
    assert decrypt_token(ct2, s_fernet) == "refresh_tok_abc"

    s_passphrase = _settings(token_encryption_key="custom-high-entropy-passphrase")
    ct3 = encrypt_token("refresh_tok_xyz", s_passphrase)
    assert decrypt_token(ct3, s_passphrase) == "refresh_tok_xyz"

    with pytest.raises(TokenDecryptionError):
        decrypt_token(ct2, s_passphrase)


def test_normalize_and_compute_missing_scopes():
    assert normalize_scopes(["moderator:read:followers", "bits:read", "bits:read", " "]) == [
        "moderator:read:followers",
        "bits:read",
    ]
    assert normalize_scopes("user:read:chat   bits:read") == ["user:read:chat", "bits:read"]
    assert compute_missing_scopes(
        ["user:read:chat", "bits:read"],
        "user:read:chat moderator:read:followers bits:read",
    ) == ["moderator:read:followers"]
    assert compute_missing_scopes(
        ["user:read:chat", "moderator:read:followers"],
        "user:read:chat moderator:read:followers",
    ) == []


def test_get_valid_token_returns_cached_when_not_expiring(monkeypatch):
    repo = MockRepository()
    settings = _settings()
    repo.upsert_broadcaster_token(
        broadcaster_id="u_shroud",
        access_token_enc=encrypt_token("fresh-access-token", settings),
        refresh_token_enc=encrypt_token("orig-refresh-token", settings),
        granted_scopes=["moderator:read:followers"],
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
    )

    def _should_not_call(*args, **kwargs):
        raise AssertionError("httpx.post should not be called for non-expiring token")

    monkeypatch.setattr(httpx, "post", _should_not_call)
    assert get_valid_broadcaster_access_token(repo, "u_shroud", settings) == "fresh-access-token"


def test_get_valid_token_refreshes_and_rotates_near_expiry(monkeypatch):
    repo = MockRepository()
    settings = _settings()
    repo.upsert_broadcaster_token(
        broadcaster_id="u_shroud",
        access_token_enc=encrypt_token("expiring-access", settings),
        refresh_token_enc=encrypt_token("old-refresh", settings),
        granted_scopes=["moderator:read:followers"],
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=60),
    )

    captured = {}

    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "access_token": "rotated-access-token",
                "refresh_token": "rotated-refresh-token",
                "expires_in": 14400,
                "scope": ["moderator:read:followers", "bits:read"],
            }

    def _fake_post(url, data=None, timeout=None):
        captured["url"] = url
        captured["data"] = data
        return _FakeResp()

    monkeypatch.setattr(httpx, "post", _fake_post)

    token = get_valid_broadcaster_access_token(repo, "u_shroud", settings)
    assert token == "rotated-access-token"
    assert captured["data"]["grant_type"] == "refresh_token"
    assert captured["data"]["refresh_token"] == "old-refresh"

    stored = repo.get_broadcaster_token("u_shroud")
    assert stored["status"] == "active"
    assert decrypt_token(stored["access_token_enc"], settings) == "rotated-access-token"
    assert decrypt_token(stored["refresh_token_enc"], settings) == "rotated-refresh-token"
    assert stored["granted_scopes"] == ["moderator:read:followers", "bits:read"]


def test_get_valid_token_marks_refresh_failed_on_400_and_preserves_on_503(monkeypatch):
    repo = MockRepository()
    settings = _settings()
    repo.upsert_broadcaster_token(
        broadcaster_id="u_shroud",
        access_token_enc=encrypt_token("expired-access", settings),
        refresh_token_enc=encrypt_token("revoked-refresh", settings),
        granted_scopes=["moderator:read:followers"],
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )

    class _TempErrResp:
        status_code = 503

    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _TempErrResp())
    with pytest.raises(TokenRefreshTemporaryError):
        get_valid_broadcaster_access_token(repo, "u_shroud", settings)
    assert repo.get_broadcaster_token("u_shroud")["status"] == "active"

    class _RejectedResp:
        status_code = 400

    monkeypatch.setattr(httpx, "post", lambda *a, **kw: _RejectedResp())
    with pytest.raises(TokenRefreshRejectedError):
        get_valid_broadcaster_access_token(repo, "u_shroud", settings)
    assert repo.get_broadcaster_token("u_shroud")["status"] == "refresh_failed"

    with pytest.raises(TokenUnavailableError):
        get_valid_broadcaster_access_token(repo, "u_shroud", settings)


def test_stale_refresh_rejection_does_not_clobber_newly_rotated_token(monkeypatch):
    repo = MockRepository()
    settings = _settings()
    repo.upsert_broadcaster_token(
        broadcaster_id="u_shroud",
        access_token_enc=encrypt_token("expired-access", settings),
        refresh_token_enc=encrypt_token("old-refresh", settings),
        granted_scopes=["moderator:read:followers"],
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )

    class _RejectedAfterConcurrentRotation:
        status_code = 400

    def _simulate_concurrent_rotation(*args, **kwargs):
        repo.upsert_broadcaster_token(
            broadcaster_id="u_shroud",
            access_token_enc=encrypt_token("winner-access-token", settings),
            refresh_token_enc=encrypt_token("winner-refresh-token", settings),
            granted_scopes=["moderator:read:followers"],
            expires_at=datetime.now(timezone.utc) + timedelta(hours=3),
            status="active",
        )
        return _RejectedAfterConcurrentRotation()

    monkeypatch.setattr(httpx, "post", _simulate_concurrent_rotation)
    assert get_valid_broadcaster_access_token(repo, "u_shroud", settings) == "winner-access-token"
    assert repo.get_broadcaster_token("u_shroud")["status"] == "active"


def test_repository_broadcaster_token_crud_roundtrip(client):
    repo = get_repo()
    broadcaster_id = "u_shroud"
    expires_at = datetime.now(timezone.utc) + timedelta(hours=3)
    try:
        saved = repo.upsert_broadcaster_token(
            broadcaster_id=broadcaster_id,
            access_token_enc="enc_access_v1",
            refresh_token_enc="enc_refresh_v1",
            granted_scopes=["moderator:read:followers", "bits:read"],
            expires_at=expires_at,
        )
        assert saved["broadcaster_id"] == broadcaster_id
        assert saved["status"] == "active"
        assert saved["granted_scopes"] == ["moderator:read:followers", "bits:read"]

        fetched = repo.get_broadcaster_token(broadcaster_id)
        assert fetched is not None
        assert fetched["access_token_enc"] == "enc_access_v1"
        assert fetched["refresh_token_enc"] == "enc_refresh_v1"

        updated = repo.mark_broadcaster_token_status(broadcaster_id, "refresh_failed")
        assert updated is not None
        assert updated["status"] == "refresh_failed"
        assert repo.get_broadcaster_token(broadcaster_id)["status"] == "refresh_failed"

        assert repo.delete_broadcaster_token(broadcaster_id) is True
        assert repo.get_broadcaster_token(broadcaster_id) is None
        assert repo.delete_broadcaster_token(broadcaster_id) is False
    finally:
        repo.delete_broadcaster_token(broadcaster_id)

