"""Check that something was signed with Echo's release key (RSA, SHA-256). Only the public half is here."""
import base64, hashlib

MODULUS = int.from_bytes(base64.b64decode("v/vLP9lOp3TjhnLFpZ061OWNJZ7dAX+kJWhS+SEJ1NlFIcDeTWgARp5OWy+PVy3xizAuQh9W/rWkl14s4H3fmg4mRRdQ1vmevrVWZ4LjsOBx5aXC6aFdVyBXF1hTb74JmeGps27R9qCLa84lItgAIVkeTQoVdwUAkldiULMkyh6iqDZqI+msll5UM7iUI3bylv0CD3EKGUwax2knOAgL7N0ATC+lhBY4plDfT6l/XDc+8pLKbIcR/vjBQuwCKcdgAvEPr5IZUOkkMGLlPQZjTks1ENMWX7eEf3mPfKSn8Z2TKD3Usf0o4y8FRPepNuZDKhZmWfC7UG28hEl3+r9cZ1wWRQ099YPyjBzpaCx8e971bkTZFmad3RSXzByKnNLmABjeiWhJTbbUDYeCpu2neElb+neDPt47IQZ159b7LHxHf9jnFzUcGKhzyoIri0+hEa1GoK8qI2U3VvT7HMmtsyFxISAgs8kybwntpXIILxIoZWeZ5PX/qAv6D3/Qh3s1"), "big")
EXPONENT = 65537


def verify(data: bytes, signature: bytes) -> bool:
    size = (MODULUS.bit_length() + 7) // 8
    if len(signature) != size or int.from_bytes(signature, "big") >= MODULUS:
        return False
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(data).digest()
    expected = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    return pow(int.from_bytes(signature, "big"), EXPONENT, MODULUS).to_bytes(size, "big") == expected
