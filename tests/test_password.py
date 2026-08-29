"""Tests for password hashing module."""
from core.password import PasswordHasher


class TestPasswordHasher:
    def test_hash_returns_salt_dollar_hash_format(self):
        result = PasswordHasher.hash_password("testpass123")
        parts = result.split("$")
        assert len(parts) == 5
        assert parts[0] == "pbkdf2_sha256"
        assert parts[1] == "1"
        assert int(parts[2]) >= 10_000
        # salt is 16 bytes = 32 hex chars
        assert len(parts[3]) == 32
        # SHA-256 hash is 32 bytes = 64 hex chars
        assert len(parts[4]) == 64

    def test_verify_correct_password(self):
        password = "mySecurePass1"
        hashed = PasswordHasher.hash_password(password)
        assert PasswordHasher.verify_password(password, hashed) is True

    def test_verify_wrong_password(self):
        hashed = PasswordHasher.hash_password("correctPassword")
        assert PasswordHasher.verify_password("wrongPassword", hashed) is False

    def test_different_hashes_for_same_password(self):
        password = "samePassword123"
        h1 = PasswordHasher.hash_password(password)
        h2 = PasswordHasher.hash_password(password)
        assert h1 != h2
        # Both should still verify
        assert PasswordHasher.verify_password(password, h1) is True
        assert PasswordHasher.verify_password(password, h2) is True

    def test_verify_malformed_hash_returns_false(self):
        assert PasswordHasher.verify_password("test", "not-a-valid-hash") is False
        assert PasswordHasher.verify_password("test", "") is False

    def test_empty_password(self):
        hashed = PasswordHasher.hash_password("")
        assert PasswordHasher.verify_password("", hashed) is True
        assert PasswordHasher.verify_password("notempty", hashed) is False

    def test_verify_legacy_format_correct_password(self):
        """Legacy 'salt_hex$hash_hex' hashes (PBKDF2-SHA256, 100k iterations) should still verify."""
        password = "legacyPass123"
        # Simulate a legacy hash using the same algorithm but old format
        import hashlib
        import os
        salt = os.urandom(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
        legacy_hash = f"{salt.hex()}${dk.hex()}"
        assert PasswordHasher.verify_password(password, legacy_hash) is True

    def test_verify_legacy_format_wrong_password(self):
        import hashlib
        import os
        salt = os.urandom(16)
        dk = hashlib.pbkdf2_hmac("sha256", b"correctPass", salt, 100_000)
        legacy_hash = f"{salt.hex()}${dk.hex()}"
        assert PasswordHasher.verify_password("wrongPass", legacy_hash) is False

    def test_needs_rehash_legacy_format(self):
        import hashlib
        import os
        salt = os.urandom(16)
        dk = hashlib.pbkdf2_hmac("sha256", b"test", salt, 100_000)
        legacy_hash = f"{salt.hex()}${dk.hex()}"
        assert PasswordHasher.needs_rehash(legacy_hash, 100_000) is True

    def test_needs_rehash_new_format_same_iterations(self):
        hashed = PasswordHasher.hash_password("test", iterations=100_000)
        assert PasswordHasher.needs_rehash(hashed, 100_000) is False

    def test_needs_rehash_new_format_lower_iterations(self):
        hashed = PasswordHasher.hash_password("test", iterations=50_000)
        assert PasswordHasher.needs_rehash(hashed, 100_000) is True
