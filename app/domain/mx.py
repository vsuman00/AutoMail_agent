"""DNS MX validation (DECISIONS D22). Free, local, no SMTP probing.

Result semantics:
- "ok"      — MX records exist, or an A record exists (RFC 5321 implicit-MX fallback)
- "none"    — domain definitively has no mail-exchanger (NXDOMAIN / no records)
- "unknown" — DNS timeout/servfail; treated as a warning, never a hard block
"""

from dataclasses import dataclass, field

import dns.exception
import dns.resolver


@dataclass(frozen=True)
class MxResult:
    status: str  # "ok" | "none" | "unknown"
    records: tuple[str, ...] = ()


@dataclass
class MxChecker:
    """Per-run cache so an import batch hits DNS once per domain."""

    lifetime: float = 2.0
    _cache: dict[str, MxResult] = field(default_factory=dict)

    def check(self, domain: str) -> MxResult:
        domain = domain.casefold()
        if domain not in self._cache:
            self._cache[domain] = self._resolve(domain)
        return self._cache[domain]

    def _resolve(self, domain: str) -> MxResult:
        resolver = dns.resolver.Resolver()
        resolver.lifetime = self.lifetime
        try:
            answers = resolver.resolve(domain, "MX")
            records = tuple(str(r.exchange).rstrip(".") for r in answers)
            if records:
                return MxResult("ok", records)
        except dns.resolver.NoAnswer:
            pass  # fall through to A-record fallback
        except dns.resolver.NXDOMAIN:
            return MxResult("none")
        except (dns.resolver.NoNameservers, dns.exception.Timeout):
            return MxResult("unknown")
        try:
            resolver.resolve(domain, "A")
            return MxResult("ok", ("implicit-mx:A",))
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return MxResult("none")
        except (dns.resolver.NoNameservers, dns.exception.Timeout):
            return MxResult("unknown")
