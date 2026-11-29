"""Property-based tests and exhaustive invariant proofs for dotrix_engine."""
from __future__ import annotations

import random

import pytest

from dotrix_engine.coding_helpers import AT_ONCE, RUNNER_AT_ONCE, helper_share
from dotrix_engine.network_policy import (
    DEFAULT_PORT,
    Entry,
    InvalidEntry,
    digest,
    narrow,
    parse,
    parse_entry,
    permits,
    valid_host,
    within,
)


def test_helper_share_exhaustive_proof():
    """Exhaustively prove boundedness, conservation, and monotonicity of helper_share over [0..25]^2."""
    for taken in range(26):
        for others in range(26):
            share = helper_share(taken, others)
            # Boundedness
            assert 1 <= share <= AT_ONCE
            # Conservation whenever capacity remains
            if taken + others < RUNNER_AT_ONCE:
                assert taken + share + others <= RUNNER_AT_ONCE
            # Monotonicity: more active or queued turns never increase a turn's share
            if taken > 0:
                assert share <= helper_share(taken - 1, others)
            if others > 0:
                assert share <= helper_share(taken, others - 1)


def _rand_host(rng: random.Random) -> str:
    tlds = ["com", "org", "dev", "io", "net", "co.uk", "xn--p1ai"]
    labels = ["api", "cdn", "registry", "pkg", "a1", "b-2", "sub", "edge"]
    depth = rng.randint(1, 3)
    return ".".join([rng.choice(labels) for _ in range(depth)] + [rng.choice(tlds)])


def _rand_entry_str(rng: random.Random) -> str:
    host = _rand_host(rng)
    prefix = "*." if rng.random() < 0.45 else ""
    port = "" if rng.random() < 0.7 else f":{rng.choice([443, 8443, 8080, 9443])}"
    return f"{prefix}{host}{port}"


def test_network_policy_narrowing_monotonicity_and_idempotence():
    """Property: narrow(E, L) never permits any (host, port) not permitted by L, and is idempotent."""
    rng = random.Random(20261129)
    for _ in range(200):
        entries = [_rand_entry_str(rng) for _ in range(rng.randint(0, 8))]
        limit = [_rand_entry_str(rng) for _ in range(rng.randint(0, 6))]
        narrowed = narrow(entries, limit)

        # Idempotence
        assert narrow(narrowed, limit) == narrowed

        # Every narrowed entry is within limit
        for item in narrowed:
            assert within(limit, item)

        # Semantic containment on sampled probe hosts/ports
        narrowed_parsed = parse(narrowed, limit=None)
        limit_parsed = parse(limit, limit=None)
        probes = [
            (_rand_host(rng), rng.choice([80, 443, 8443, 8080]))
            for _ in range(15)
        ] + [
            (f"sub.{e.host}", e.port) for e in narrowed_parsed
        ] + [
            (e.host, e.port) for e in narrowed_parsed
        ]
        for host, port in probes:
            if permits(narrowed_parsed, host, port):
                assert permits(limit_parsed, host, port), f"narrowed allowed ({host}, {port}) outside limit {limit}"


def test_network_policy_covers_is_reflexive_and_transitive():
    """Property: Entry.covers forms a preorder (reflexive & transitive)."""
    rng = random.Random(42)
    pool = [parse_entry(_rand_entry_str(rng)) for _ in range(60)]
    for a in pool:
        assert a.covers(a)
    for a in pool:
        for b in pool:
            if not a.covers(b):
                continue
            for c in pool:
                if b.covers(c):
                    assert a.covers(c), f"transitivity failed: {a} covers {b} covers {c}"


def test_network_policy_rejects_all_ip_and_octal_shorthand_forms():
    """Security invariant: decimal, octal, hex, shorthand IPv4, and IPv6 addresses are always rejected."""
    adversarial_ips = [
        "127.0.0.1",
        "127.1",
        "127.0.1",
        "0177.0.0.1",
        "0177.0000.0000.0001",
        "169.254.169.254",
        "0251.0376.0251.0376",  # octal AWS IMDS
        "0x7f.0.0.1",
        "0x7f000001",
        "2130706433",
        "10.0.0.1",
        "192.168.1.1:443",
        "[::1]:443",
        "::1",
        "*.127.0.0.1",
        "*.0177.0.0.1",
        "*.169.254.169.254",
        "foo.1234",
        "https://example.com",
        "example.com/path",
        "user@example.com",
        "example.com:0",
        "example.com:65536",
        "localhost",
    ]
    for raw in adversarial_ips:
        assert not valid_host(raw.lower().rstrip(".")), f"valid_host unexpectedly accepted {raw!r}"
        with pytest.raises(InvalidEntry):
            parse_entry(raw)


def test_network_policy_digest_canonical_invariance():
    """Property: semantically identical policies hash identically regardless of case, order, :443, or trailing dot."""
    rng = random.Random(99)
    for _ in range(100):
        base = [_rand_entry_str(rng) for _ in range(rng.randint(1, 6))]
        variant = []
        for raw in base:
            e = parse_entry(raw)
            host = e.host.upper() if rng.random() < 0.5 else e.host
            dot = "." if rng.random() < 0.5 else ""
            prefix = "*." if e.subdomains else ""
            port = f":{e.port}" if (e.port != DEFAULT_PORT or rng.random() < 0.5) else ""
            variant.append(f"  {prefix}{host}{dot}{port}  ")
        # Add duplicates and shuffle
        variant.extend(variant[: rng.randint(0, len(variant))])
        rng.shuffle(variant)
        assert digest(base) == digest(variant)


def test_network_policy_wildcard_never_matches_bare_domain():
    """Invariant: *.example.com never permits bare example.com, and always permits subdomains."""
    rng = random.Random(7)
    for _ in range(50):
        host = _rand_host(rng)
        rule = Entry(host=host, port=443, subdomains=True)
        assert not rule.permits(host, 443)
        assert rule.permits(f"a.{host}", 443)
        assert rule.permits(f"a.b.{host}", 443)
        assert not rule.permits(f"evil{host}", 443)
        assert not rule.permits(f"a.{host}", 8443)
