import hashlib
import hmac
import os


class PasswordHasher:
    FORMAT_VERSION = 1
    LEGACY_ITERATIONS = 100_000

    @staticmethod
    def hash_password(password: str, iterations: int = 100_000) -> str:
        """Hash with a versioned format that supports future parameter upgrades."""
        salt = os.urandom(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return f"pbkdf2_sha256$1${iterations}${salt.hex()}${dk.hex()}"

    @staticmethod
    def verify_password(password: str, stored_hash: str) -> bool:
        """Verify password against a stored hash.

        Supports the current versioned format 'pbkdf2_sha256$1$iter$salt$hash'
        and the legacy 'salt_hex$hash_hex' format (PBKDF2-SHA256, 100k iterations).
        """
        try:
            parts = stored_hash.split("$")
            if len(parts) == 5:
                algorithm, version, iteration_text, salt_hex, hash_hex = parts
                if algorithm != "pbkdf2_sha256" or version != "1":
                    return False
                iterations = int(iteration_text)
            elif len(parts) == 2:
                # Legacy format: salt_hex$hash_hex (PBKDF2-SHA256, fixed iterations)
                salt_hex, hash_hex = parts
                iterations = PasswordHasher.LEGACY_ITERATIONS
            else:
                return False
            salt = bytes.fromhex(salt_hex)
            expected = bytes.fromhex(hash_hex)
            dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
            return hmac.compare_digest(dk, expected)
        except (ValueError, AttributeError, TypeError):
            return False

    @staticmethod
    def needs_rehash(stored_hash: str, current_iterations: int) -> bool:
        """Return True when the stored hash should be upgraded to the current format/iterations."""
        parts = stored_hash.split("$")
        if len(parts) == 2:
            # Legacy format always needs rehash to the versioned format
            return True
        try:
            _, _, iteration_text, _, _ = parts
            return int(iteration_text) < current_iterations
        except (ValueError, AttributeError, TypeError):
            return True
