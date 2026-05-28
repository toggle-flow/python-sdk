import hashlib
import struct


def bucket(flag_key: str, user_key: str) -> int:
    """Port of eval/hash.go — must match Go's SHA-256 bucketing exactly."""
    digest = hashlib.sha256(f"{flag_key}.{user_key}".encode()).digest()
    n = struct.unpack(">I", digest[:4])[0]
    return n % 100
