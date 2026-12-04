"""Password hashing and CSRF tokens.

PasswordHasher uses scrypt – a salted, memory-hard adaptive algorithm that
NFR-SE-2 allows as an equivalent of bcrypt. Stored format:
    scrypt$<n>$<r>$<p>$<salt hex>$<hash hex>
Plain-text passwords are never stored or logged.
"""
import hashlib
import hmac
import secrets


class PasswordHasher:
    def __init__(self, n=2 ** 14, r=8, p=1, key_len=64):
        self.n, self.r, self.p, self.key_len = n, r, p, key_len

    def hash(self, password):
        salt = secrets.token_bytes(16)
        key = hashlib.scrypt(password.encode(), salt=salt, n=self.n, r=self.r, p=self.p, dklen=self.key_len)
        return f"scrypt${self.n}${self.r}${self.p}${salt.hex()}${key.hex()}"

    def verify(self, password, stored):
        try:
            alg, n, r, p, salt_hex, key_hex = stored.split("$")
        except (AttributeError, ValueError):
            return False
        if alg != "scrypt":
            return False
        expected = bytes.fromhex(key_hex)
        key = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex),
                             n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(key, expected)


def new_csrf_token():
    return secrets.token_urlsafe(32)


def tokens_match(a, b):
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))
