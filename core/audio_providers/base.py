"""Pluggable audio provider protocol, typed errors, and fallback registry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from core.audio_providers.models import AudioCue, AudioStemResult, ProviderContext


class ProviderError(RuntimeError):
    """Typed recoverable error signaling the registry to try the next provider."""

    def __init__(
        self,
        provider: str,
        reason_code: str,
        message: str,
        *,
        retryable: bool = False,
        status_code: int | None = None,
    ) -> None:
        super().__init__(f"[{provider}:{reason_code}] {message}")
        self.provider = provider
        self.reason_code = reason_code
        self.message = message
        self.retryable = retryable
        self.status_code = status_code


@runtime_checkable
class AudioProvider(Protocol):
    """Protocol implemented by local, cloud, future plugin, and procedural providers."""

    name: str
    supported_roles: frozenset[str]

    def is_available(self, ctx: ProviderContext) -> tuple[bool, str | None]:
        """Non-throwing capability check for current context."""
        ...

    def estimate_credits(self, cue: AudioCue) -> int:
        """Return estimated provider credit cost for one uncached cue resolution."""
        ...

    def resolve(self, cue: AudioCue, ctx: ProviderContext) -> AudioStemResult:
        """Resolve a cue to a local audio file, or raise ProviderError to fall back."""
        ...


@dataclass
class _RegisteredProvider:
    provider: AudioProvider
    priority: int
    order: int


class ProviderRegistry:
    """Priority-ordered provider registry with clean fallback and telemetry tracking."""

    def __init__(self) -> None:
        self._entries: dict[str, _RegisteredProvider] = {}
        self._counter = 0

    def register(self, provider: AudioProvider, *, priority: int = 50) -> None:
        name = provider.name.strip().lower()
        if not name:
            raise ValueError("Provider name cannot be empty")
        if name in self._entries:
            self._entries[name] = _RegisteredProvider(
                provider=provider,
                priority=priority,
                order=self._entries[name].order,
            )
            return
        self._entries[name] = _RegisteredProvider(
            provider=provider,
            priority=priority,
            order=self._counter,
        )
        self._counter += 1

    def unregister(self, name: str) -> None:
        self._entries.pop(name.strip().lower(), None)

    def get(self, name: str) -> AudioProvider | None:
        entry = self._entries.get(name.strip().lower())
        return entry.provider if entry is not None else None

    def list_providers(self) -> list[dict[str, Any]]:
        ordered = sorted(self._entries.values(), key=lambda e: (e.priority, e.order))
        return [
            {
                "name": entry.provider.name,
                "priority": entry.priority,
                "supported_roles": sorted(entry.provider.supported_roles),
            }
            for entry in ordered
        ]

    def _candidate_order(self, preferred: str) -> list[_RegisteredProvider]:
        ordered = sorted(self._entries.values(), key=lambda e: (e.priority, e.order))
        pref = (preferred or "auto").strip().lower()
        if not pref or pref == "auto":
            return ordered
        pref_entry = self._entries.get(pref)
        if pref_entry is None:
            return ordered
        return [pref_entry] + [e for e in ordered if e.provider.name.strip().lower() != pref]

    def resolve_cue(self, cue: AudioCue, ctx: ProviderContext) -> AudioStemResult:
        """Resolve one cue across registered providers, recording honest fallbacks."""
        pref = (cue.preferred_provider or "auto").strip().lower()
        if pref and pref != "auto" and pref not in self._entries:
            ctx.fallbacks_triggered.append(f"unknown_provider:{pref}:{cue.cue_id}")

        candidates = self._candidate_order(pref)
        last_downgrade: str | None = None
        last_error: Exception | None = None

        for entry in candidates:
            provider = entry.provider
            if cue.role not in provider.supported_roles:
                continue

            is_preferred = bool(pref and pref != "auto" and provider.name.strip().lower() == pref)
            available, unavailable_reason = provider.is_available(ctx)
            if not available:
                if is_preferred:
                    reason = unavailable_reason or "unavailable"
                    ctx.fallbacks_triggered.append(f"{provider.name}:{reason}:{cue.cue_id}")
                    last_downgrade = f"{provider.name}:{reason}"
                continue

            try:
                result = provider.resolve(cue, ctx)
            except ProviderError as err:
                last_error = err
                if err.reason_code == "no_match":
                    continue
                ctx.fallbacks_triggered.append(f"{provider.name}:{err.reason_code}:{cue.cue_id}")
                last_downgrade = f"{provider.name}:{err.reason_code}"
                continue

            if provider.name not in ctx.providers_used:
                ctx.providers_used.append(provider.name)
            if result.cache_hit:
                ctx.cache_hits += 1
            else:
                ctx.cache_misses += 1
            ctx.estimated_credits += int(result.estimated_credits or 0)
            if result.actual_credits is not None:
                ctx.actual_credits += int(result.actual_credits)
            if last_downgrade and not result.fallback_reason:
                result.fallback_reason = last_downgrade
            return result

        if last_error is not None:
            raise RuntimeError(
                f"No audio provider could resolve cue '{cue.cue_id}' (last error: {last_error})"
            ) from last_error
        raise RuntimeError(f"No available audio provider supports cue '{cue.cue_id}' (role='{cue.role}')")
