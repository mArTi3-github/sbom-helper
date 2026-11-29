from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from .purl_utils import normalize, validate
from .sbom.collector import SbomComponent, collect_components
from .sbom.enricher import enrich_sbom
from .sbom.parser import CycloneDXParser
from .sbom.remover import remove_unresolved_components
from .sbom.reporter import build_report
from .service import PurlResolutionService
from .settings_store import AppSettings
from .url_validator import UrlValidationOutput, UrlValidationResult, validate_url


class ProgressReporter(Protocol):
    async def on_phase(self, phase: str) -> None: ...

    async def on_progress(self, current: int, total: int) -> None: ...


logger = logging.getLogger(__name__)


def _component_matches_any_pattern(
    sbom_data: dict,
    comp: SbomComponent,
    ignore_patterns: list[dict[str, str]],
) -> bool:
    if not ignore_patterns:
        return False
    target: dict = sbom_data
    for segment in comp.path:
        target = target[segment]
    for rule in ignore_patterns:
        field = rule.get("field", "")
        pattern = rule.get("pattern", "")
        if not field or not pattern:
            continue
        value = target.get(field)
        if value is not None and pattern in str(value):
            return True
    return False


@dataclass
class SbomEnrichmentResult:
    report: dict
    enriched_sbom: dict


class SbomEnrichmentPipeline:
    """Orchestrates the full CycloneDX SBOM enrichment workflow."""

    def __init__(
        self,
        resolution_service: PurlResolutionService,
    ) -> None:
        self._resolution_service = resolution_service

    async def _validate_external_references(
        self,
        components: list[SbomComponent],
        app_settings: AppSettings,
        progress_reporter: ProgressReporter | None = None,
    ) -> None:
        val_timeout = app_settings.url_validation_timeout
        behavior = app_settings.sbom_multiple_vcs_behavior
        vs = self._resolution_service.validation_service

        pending: list[tuple[SbomComponent, list[dict], list[dict]]] = []
        unique_urls: dict[str, None] = {}
        for comp in components:
            if comp.ignored:
                continue

            other_refs: list[dict] = []
            vcs_refs: list[dict] = []
            for ref in comp.existing_references:
                if ref.get("type") == "vcs" and ref.get("url"):
                    vcs_refs.append(ref)
                else:
                    other_refs.append(ref)

            if not vcs_refs:
                continue
            pending.append((comp, other_refs, vcs_refs))
            for ref in vcs_refs:
                unique_urls[ref["url"]] = None

        results: dict[str, UrlValidationOutput] = {}
        urls = list(unique_urls)
        total = len(urls)
        if progress_reporter is not None:
            await progress_reporter.on_progress(0, total)
        for current, url in enumerate(urls, start=1):
            if vs is not None:
                results[url] = await vs.validate_url(url, timeout=val_timeout)
            else:
                results[url] = await validate_url(url, timeout=val_timeout)
            if progress_reporter is not None:
                await progress_reporter.on_progress(current, total)

        for comp, other_refs, vcs_refs in pending:
            valid_vcs: list[dict] = []
            for ref in vcs_refs:
                voutput = results[ref["url"]]
                if voutput.result in (
                    UrlValidationResult.INVALID,
                    UrlValidationResult.NETWORK_ERROR,
                ):
                    logger.debug(
                        "Removed VCS ref %s for %s (reason=%s)",
                        ref["url"],
                        comp.purl,
                        voutput.result.value,
                    )
                    continue
                if voutput.final_url and voutput.final_url != ref["url"]:
                    ref["url"] = voutput.final_url
                valid_vcs.append(ref)

            if len(valid_vcs) >= 2 and behavior == "keep-first":
                for extra in valid_vcs[1:]:
                    logger.debug(
                        "Removed extra valid VCS ref %s for %s (keep-first)",
                        extra["url"],
                        comp.purl,
                    )
                valid_vcs = valid_vcs[:1]

            comp.existing_references = other_refs + valid_vcs

            if not valid_vcs:
                comp.needs_enrichment = True

    async def process(
        self,
        sbom_data: dict,
        remove_unresolved_no_subcomponents: bool = False,
        ignore_patterns: list[dict[str, str]] | None = None,
        progress_reporter: ProgressReporter | None = None,
    ) -> SbomEnrichmentResult:
        """Parse, collect, deduplicate, resolve, enrich, and report."""
        if progress_reporter is not None:
            await progress_reporter.on_phase("parsing")
        CycloneDXParser.parse(sbom_data)

        components = collect_components(sbom_data)

        # --- Ignore patterns filtering (before validation) ---
        if ignore_patterns:
            for comp in components:
                if _component_matches_any_pattern(sbom_data, comp, ignore_patterns):
                    comp.ignored = True
                    comp.needs_enrichment = False

        settings = self._resolution_service.settings_store
        if settings:
            app_settings = settings.load()
            if app_settings.validate_sbom_refs:
                if progress_reporter is not None:
                    await progress_reporter.on_phase("validating_refs")
                await self._validate_external_references(
                    components, app_settings, progress_reporter
                )
                # Sync filtered existing_references back to SBOM data
                # Components that go through validation but keep valid VCS refs
                # (no enrichment needed) must have their filtered refs written back
                for comp in components:
                    if comp.ignored:
                        continue
                    obj: object = sbom_data
                    for k in comp.path:
                        if isinstance(k, int):
                            assert isinstance(obj, list)
                            obj = obj[k]
                        else:
                            assert isinstance(obj, dict)
                            obj = obj[k]
                    assert isinstance(obj, dict)
                    obj["externalReferences"] = list(comp.existing_references)

        purls_to_resolve = [c for c in components if c.needs_enrichment]
        logger.info(
            "Collected %d components (%d need enrichment)",
            len(components),
            len(purls_to_resolve),
        )

        seen: set[str] = set()
        unique_purls: list[str] = []
        skipped_comps: list[dict] = []
        for comp in purls_to_resolve:
            try:
                n = normalize(validate(comp.purl))
            except Exception:
                skipped_comps.append(
                    {"purl": comp.purl, "name": comp.name, "version": comp.version}
                )
                continue
            if n not in seen:
                seen.add(n)
                unique_purls.append(comp.purl)

        logger.info(
            "Resolving %d unique PURL%s",
            len(unique_purls),
            "" if len(unique_purls) == 1 else "s",
        )

        if progress_reporter is not None:
            await progress_reporter.on_phase("resolving")
            await progress_reporter.on_progress(0, len(unique_purls))

        async def _report_resolved(current: int, total: int) -> None:
            if progress_reporter is not None:
                await progress_reporter.on_progress(current, total)

        resolved = await self._resolution_service.resolve_batch(
            unique_purls,
            resolver="import-sbom",
            on_progress=_report_resolved,
        )
        await self._resolution_service.store_preexisting_references(
            components, resolver="import-sbom"
        )

        removed: list[dict] = []
        if progress_reporter is not None:
            await progress_reporter.on_phase("enriching")
        enrich_sbom(sbom_data, components, resolved)

        if remove_unresolved_no_subcomponents:
            removed = remove_unresolved_components(sbom_data, components, resolved)

        report = build_report(components, resolved, skipped=skipped_comps, removed=removed)

        return SbomEnrichmentResult(
            report=report,
            enriched_sbom=sbom_data,
        )
