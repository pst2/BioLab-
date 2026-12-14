from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)
from sqlalchemy.orm import Session

from app.core.config import settings
from app.data.mock_genes import MOCK_GENES
from app.providers.orchestrator import GeneProviderOrchestrator
from app.providers.bvbrc import BvBrcProvider
from app.providers.ensembl import EnsemblProvider
from app.providers.uniprot import UniProtProvider
from app.providers.visualization import enrich_with_sequence_fields
from app.repositories.gene_repository import GeneRepository
from app.services.base_search_service import BaseSearchService
from app.utils.assembly import (
    clean_assembly_value,
    extract_genome_assembly,
    is_bare_assembly_accession,
)


class GeneService(BaseSearchService):
    search_type = "gene_search"
    cache_version = "v3"
    success_message = "Gene search completed successfully from NCBI and saved to local workspace"
    cache_message = "Gene search loaded from local cache"
    local_message = "Gene search loaded from local gene database"
    mock_message = (
        "NCBI unavailable and no local data found — "
        "showing bundled reference data. "
        "Run a search with mode=external_refresh when NCBI is back online."
    )
    unavailable_message = "Gene search is temporarily unavailable"
    cache_ttl_seconds = settings.CACHE_TTL_GENE_SECONDS

    mock_data = MOCK_GENES

    def __init__(self, db: Session) -> None:
        super().__init__(db)
        self.gene_repo = GeneRepository(db)
        self.provider_orchestrator = GeneProviderOrchestrator()
        self.ensembl_provider = EnsemblProvider()
        self.uniprot_provider = UniProtProvider()
        self.bvbrc_provider = BvBrcProvider()

    async def search_genes(
        self,
        keyword: str,
        mode: str = "local_first",
        data_type: str = "gene",
        search_by: str = "name",
        organism: str | None = None,
        provider: str | None = None,
        fallback: bool = True,
    ):
        data_type = self._normalize_data_type(data_type)
        search_by = self._normalize_search_by(search_by)
        organism = (organism or "").strip() or None
        pref_provider = (provider or "auto").strip().lower()
        is_explicit_provider = pref_provider not in ("", "auto", "ncbi")

        if data_type == "gene" and search_by == "name" and not organism and not is_explicit_provider and fallback:
            async def external_gene_search(_: str):
                return await self.provider_orchestrator.search_with_fallbacks(
                    primary_search=lambda: self.ncbi_client.search_genes(keyword),
                    query=keyword,
                    organism=None,
                    data_type="gene",
                    search_by="name",
                    limit=settings.NCBI_RETMAX,
                )

            return await self.search(
                keyword,
                external_gene_search,
                mode=mode,
                local_search_fn=self.gene_repo.search,
                local_save_fn=self.gene_repo.upsert_many,
            )

        decorated_keyword = self._build_decorated_keyword(
            keyword=keyword,
            data_type=data_type,
            search_by=search_by,
            organism=organism,
            provider=pref_provider if is_explicit_provider else None,
        )

        async def external_search(_: str):
            return await self.provider_orchestrator.search_with_fallbacks(
                primary_search=lambda: self.ncbi_client.search_bio_records(
                    data_type=data_type,
                    query=keyword,
                    search_by=search_by,
                    organism=organism,
                ),
                query=keyword,
                organism=organism,
                data_type=data_type,
                search_by=search_by,
                limit=settings.NCBI_RETMAX,
                preferred_provider=pref_provider,
                allow_fallback=fallback,
            )

        def local_search(_: str):
            if data_type != "gene":
                return []
            if search_by == "id":
                item = self.gene_repo.get_by_gene_id(keyword)
                if item and is_explicit_provider and str(item.get("source") or "").lower() != pref_provider:
                    return []
                return [item] if item else []
            results = self.gene_repo.search(keyword)
            if is_explicit_provider:
                results = [
                    item for item in results
                    if str(item.get("source") or "").lower() == pref_provider
                ]
            if organism:
                lowered = organism.lower()
                results = [
                    item for item in results
                    if lowered in str(item.get("organism", "")).lower()
                ]
            return results

        def local_save(items, source="ncbi"):
            if data_type == "gene":
                self.gene_repo.upsert_many(items, source)

        return await self.search(
            decorated_keyword,
            external_search,
            mode=mode,
            local_search_fn=local_search,
            local_save_fn=local_save,
        )

    def _normalize_data_type(self, data_type: str) -> str:
        value = str(data_type or "gene").lower().strip()
        if value in {"nucleotide", "nuccore"}:
            return "nucleotide"
        if value == "protein":
            return "protein"
        return "gene"

    def _normalize_search_by(self, search_by: str) -> str:
        value = str(search_by or "name").lower().strip()
        # "accession" is an alias for id-based lookup
        return "id" if value in ("id", "accession") else "name"

    def _build_decorated_keyword(
        self,
        *,
        keyword: str,
        data_type: str,
        search_by: str,
        organism: str | None,
        provider: str | None = None,
    ) -> str:
        parts = [f"type={data_type}", f"by={search_by}", f"q={keyword.strip()}"]
        if organism:
            parts.append(f"organism={organism}")
        if provider:
            parts.append(f"provider={provider}")
        return " | ".join(parts)

    async def get_gene_detail(self, gene_id: str, *, refresh: bool = False):
        gene_id = str(gene_id).strip()

        try:
            return await self._get_gene_detail_inner(gene_id, refresh=refresh)
        except Exception:
            logger.exception("Unhandled error in get_gene_detail for gene_id=%s", gene_id)
            placeholder = enrich_with_sequence_fields({
                "id": gene_id,
                "gene_id": gene_id,
                "symbol": f"Gene {gene_id}",
                "description": "An error occurred while fetching gene details.",
                "organism": "Unknown",
                "summary": (
                    "An internal error prevented loading this record. "
                    "Try searching this gene with mode=external_refresh "
                    "to import it, then reopen the detail page."
                ),
                "chromosome": "Unknown",
                "aliases": [],
                "ncbi_url": f"https://www.ncbi.nlm.nih.gov/gene/{gene_id}",
            })
            return self._response(
                message="Gene detail could not be loaded due to an internal error.",
                data=placeholder,
                source="none",
                cached=False,
                stale=True,
                keyword=gene_id,
                mode="local_first",
                external_used=False,
            )

    def _clean_lookup_id(self, raw_id: str) -> str:
        """Normalize IDs coming from search or BLAST hits (e.g. 'sp|P04637|P53_HUMAN' or 'EMBL:MK570060')."""
        gid = str(raw_id or "").strip()
        if "|" in gid:
            parts = [p.strip() for p in gid.split("|") if p.strip()]
            if len(parts) >= 2 and parts[0].lower() in ("sp", "tr", "gb", "emb", "dbj", "ref", "gi"):
                return parts[1]
        if ":" in gid:
            prefix, rest = gid.split(":", 1)
            if prefix.upper() in ("UNIPROT", "UNIPROTKB", "EMBL", "GENBANK", "REFSEQ", "ENSEMBL", "NCBI"):
                return rest.strip()
        return gid

    async def _get_gene_detail_inner(self, gene_id: str, *, refresh: bool = False):
        gene_id = self._clean_lookup_id(gene_id)
        # 1. Try local DB first, then enrich the cached provider payload when possible.
        local = self.gene_repo.get_by_gene_id(gene_id)
        is_placeholder = False
        is_known_ncbi_gene = False
        if local:
            working = dict(local)
            if refresh:
                # Force re-enrichment of sequence/coordinates when user explicitly refreshes
                working.pop("sequence", None)
                working.pop("fasta", None)
            has_data = bool(working.get("sequence") or working.get("fasta") or working.get("protein"))
            data_type = str(working.get("data_type") or "gene").lower()
            source = str(working.get("source") or working.get("database") or "").lower()
            is_known_ncbi_gene = data_type == "gene" and source in ("ncbi", "local_reference", "local_db") and str(working.get("gene_id") or gene_id).isdigit()

            # Ensure genomic_accession and start/end are populated for nucleotide/protein records
            if data_type in ("nucleotide", "protein"):
                if not working.get("genomic_accession") and data_type == "nucleotide":
                    raw_obj = working.get("raw") if isinstance(working.get("raw"), dict) else {}
                    acc_cand = (
                        working.get("accession_version")
                        or raw_obj.get("accessionversion")
                        or working.get("symbol")
                        or working.get("accession")
                        or working.get("caption")
                        or raw_obj.get("caption")
                    )
                    if acc_cand and any(ch.isalpha() for ch in str(acc_cand)) and any(ch.isdigit() for ch in str(acc_cand)):
                        working["genomic_accession"] = str(acc_cand).strip()
                seq_str = str(working.get("sequence") or "")
                seq_len_val = working.get("sequence_length") or (len(seq_str) if seq_str else None)
                if data_type == "nucleotide" and seq_len_val:
                    if working.get("start") is None:
                        working["start"] = 1
                    if working.get("end") is None:
                        working["end"] = int(seq_len_val)

            is_placeholder = (
                working.get("description") in ("No local gene record found.", "", None)
                and not has_data
            )

            # Try to enrich local record (fetches coordinates + sequence for unenriched gene rows too)
            enriched = await self._enrich_detail_record(working)
            has_enriched_data = bool(
                enriched.get("sequence")
                or enriched.get("fasta")
                or enriched.get("protein")
                or (enriched.get("genomic_accession") and enriched.get("start") is not None and enriched.get("end") is not None)
            )

            if has_enriched_data or has_data:
                if enriched != local:
                    self.gene_repo.upsert(enriched, source=enriched.get("source") or local.get("source") or "local_db")
                    self.db.commit()
                return self._response(
                    message="Gene detail loaded from local workspace database",
                    data=enriched,
                    source=enriched.get("source") or "local_db",
                    cached=False,
                    stale=False,
                    keyword=gene_id,
                    mode="local_first",
                    external_used=bool(enriched.get("sequence") or enriched.get("fasta") or enriched.get("visualization")),
                )
            # If local record exists but still lacks coordinates & sequence, continue below.

        # 2. If the detail ID is clearly from a fallback provider, query that provider directly.
        provider_detail = await self._fetch_provider_detail(gene_id)
        if provider_detail:
            provider_detail = await self._ensure_assembly(provider_detail)
            self.gene_repo.upsert(provider_detail, source=provider_detail.get("source") or "provider")
            self.db.commit()
            return self._response(
                message="Gene detail imported from fallback provider and saved to local workspace",
                data=provider_detail,
                source=provider_detail.get("source") or "provider",
                cached=False,
                stale=False,
                keyword=gene_id,
                mode="local_first",
                external_used=True,
            )

        # 3. Import from NCBI Gene DB. If the ID is a numeric UID that belongs to
        #    a nucleotide or protein record (not a gene record), gene lookup returns
        #    None. In that case fall through to step 3b (unless already known to be an NCBI Gene ID).
        external_gene: dict | None = None
        try:
            external_gene = await self.ncbi_client.get_gene_by_id(gene_id)
            if external_gene:
                if (
                    not external_gene.get("genomic_accession")
                    or external_gene.get("start") is None
                    or external_gene.get("end") is None
                ):
                    try:
                        await self.ncbi_client.resolve_missing_gene_locus(external_gene)
                    except Exception:
                        pass
                if not external_gene.get("sequence") and not external_gene.get("fasta"):
                    try:
                        await self.ncbi_client.populate_gene_region_sequence(external_gene)
                    except Exception:
                        pass
                external_gene = await self._ensure_assembly(external_gene)
                external_gene = enrich_with_sequence_fields(external_gene)
                self.gene_repo.upsert(external_gene, source="ncbi")
                self.db.commit()
                saved = self.gene_repo.get_by_gene_id(gene_id) or external_gene
                return self._response(
                    message="Gene detail imported from NCBI and saved to local workspace",
                    data=saved,
                    source="ncbi",
                    cached=False,
                    stale=False,
                    keyword=gene_id,
                    mode="local_first",
                    external_used=True,
                )
        except Exception:
            pass

        # 3b. The UID/accession may belong to a nuccore or protein record rather than
        #     the gene database. Skip this for numeric IDs already known to be NCBI Gene records
        #     so a transient NCBI 429 never replaces a Gene record with a random nuccore GI.
        looks_like_accession = (
            not is_known_ncbi_gene
            and (
                gene_id.isdigit()
                or (any(ch.isdigit() for ch in gene_id) and any(ch.isalpha() for ch in gene_id))
                or not any(ch.isalpha() for ch in gene_id)
            )
        )
        if looks_like_accession:
            try:
                bio_record = await self.ncbi_client.get_bio_record_by_id(gene_id)
                if bio_record:
                    bio_record["gene_id"] = gene_id
                    bio_record = await self._ensure_assembly(bio_record)
                    bio_record = enrich_with_sequence_fields(bio_record)
                    self.gene_repo.upsert(bio_record, source="ncbi")
                    self.db.commit()
                    saved = self.gene_repo.get_by_gene_id(gene_id) or bio_record
                    return self._response(
                        message="Record detail imported from NCBI nucleotide/protein database",
                        data=saved,
                        source="ncbi",
                        cached=False,
                        stale=False,
                        keyword=gene_id,
                        mode="local_first",
                        external_used=True,
                    )
            except Exception:
                logger.exception("Error importing NCBI bio record for %s", gene_id)
                try:
                    self.db.rollback()
                except Exception:
                    pass

        # 3c. Fallback search resolution if lookup by exact ID failed
        try:
            search_res = await self.search_genes(keyword=gene_id, mode="local_first")
            if search_res and isinstance(search_res.get("data"), list) and len(search_res["data"]) > 0:
                first_match = search_res["data"][0]
                enriched = await self._enrich_detail_record(first_match)
                self.gene_repo.upsert(enriched, source=enriched.get("source") or "ncbi")
                self.db.commit()
                return self._response(
                    message="Gene detail resolved via fallback search",
                    data=enriched,
                    source=enriched.get("source") or "ncbi",
                    cached=False,
                    stale=False,
                    keyword=gene_id,
                    mode="local_first",
                    external_used=True,
                )
        except Exception:
            pass

        # 4. If an existing local record was found (even without full sequence), return it now
        if local and not is_placeholder:
            resolved_local = await self._ensure_assembly(dict(local))
            enriched = enrich_with_sequence_fields(resolved_local)
            if enriched.get("assembly") and enriched.get("assembly") != local.get("assembly"):
                self.gene_repo.upsert(enriched, source=local.get("source") or "local_db")
                self.db.commit()
            return self._response(
                message="Gene detail loaded from local workspace",
                data=enriched,
                source=local.get("source") or "local_db",
                cached=False,
                stale=False,
                keyword=gene_id,
                mode="local_first",
                external_used=False,
            )

        # 5. Nothing found anywhere — return a minimal placeholder so the UI does not crash.
        placeholder = enrich_with_sequence_fields({
            "id": gene_id,
            "gene_id": gene_id,
            "symbol": f"Gene {gene_id}",
            "description": "No local gene record found.",
            "organism": "Unknown",
            "summary": (
                "Try searching this gene with mode=external_refresh "
                "to import it, then reopen the detail page."
            ),
            "chromosome": "Unknown",
            "aliases": [],
            "ncbi_url": f"https://www.ncbi.nlm.nih.gov/gene/{gene_id}",
        })
        return self._response(
            message="Gene detail is not available in local workspace and could not be imported from external providers.",
            data=placeholder,
            source="none",
            cached=False,
            stale=True,
            keyword=gene_id,
            mode="local_first",
            external_used=False,
        )

    async def _enrich_detail_record(self, record: dict):
        source = str(record.get("source") or record.get("database") or "").lower()
        record_id = str(record.get("gene_id") or record.get("external_id") or record.get("id") or "").strip()
        if not record_id:
            return enrich_with_sequence_fields(record)

        has_real_data = bool(record.get("fasta") or record.get("sequence"))
        record_data_type = str(record.get("data_type") or "gene").lower()

        is_ncbi_gene = (
            source in ("ncbi", "local_db", "local_reference", "")
            and record_data_type == "gene"
            and record_id.isdigit()
        )
        missing_coords = (
            not record.get("genomic_accession")
            or record.get("start") is None
            or record.get("end") is None
        )

        if is_ncbi_gene and (missing_coords or not has_real_data):
            if missing_coords:
                try:
                    fresh = await self.ncbi_client.get_gene_by_id(record_id)
                    if fresh:
                        merged_gene = {**record}
                        for k, v in fresh.items():
                            if v is not None and v != "" and v != "Unknown":
                                merged_gene[k] = v
                            elif k not in merged_gene:
                                merged_gene[k] = v
                        record = merged_gene
                        has_real_data = bool(record.get("fasta") or record.get("sequence"))
                except Exception:
                    pass
            if (
                not record.get("genomic_accession")
                or record.get("start") is None
                or record.get("end") is None
            ):
                try:
                    record = await self.ncbi_client.resolve_missing_gene_locus(dict(record))
                    has_real_data = bool(record.get("fasta") or record.get("sequence"))
                except Exception:
                    pass
            if not has_real_data and record.get("genomic_accession") and record.get("start") is not None and record.get("end") is not None:
                try:
                    record = await self.ncbi_client.populate_gene_region_sequence(dict(record))
                    has_real_data = bool(record.get("fasta") or record.get("sequence"))
                except Exception:
                    pass

        _s = record.get("start")
        _e = record.get("end")
        if _s is not None and _e is not None:
            try:
                if int(_s) > int(_e):
                    record = {**record, "start": int(_e), "end": int(_s)}
            except (TypeError, ValueError):
                pass

        if has_real_data:
            record = await self._ensure_assembly(dict(record))
            return enrich_with_sequence_fields(record)

        try:
            if source == "ensembl" or record_id.startswith("ENS"):
                det = await self.ensembl_provider.get_detail(record_id, organism=record.get("organism"))
                if det:
                    det = await self._ensure_assembly(det)
                    return det
                return enrich_with_sequence_fields(await self._ensure_assembly(dict(record)))
            if source == "uniprot" or record.get("database") == "uniprotkb":
                det = await self.uniprot_provider.get_detail(record_id)
                if det:
                    det = await self._ensure_assembly(det)
                    return det
                return enrich_with_sequence_fields(await self._ensure_assembly(dict(record)))
            if source == "bvbrc" or record.get("database") == "bv-brc" or record_id.lower().startswith(("fig|", "refseq.", "patric.")):
                det = await self.bvbrc_provider.get_detail(record_id, existing=record)
                if det:
                    det = await self._ensure_assembly(det)
                    return det
                return enrich_with_sequence_fields(await self._ensure_assembly(dict(record)))
            # For NCBI nucleotide/protein records or any accession without sequence, try to re-fetch from nuccore/protein.
            acc_cand = (
                record_id
                or str(record.get("accession_version") or "")
                or str(record.get("genomic_accession") or "")
                or str(record.get("external_id") or "")
            ).strip()
            looks_like_acc = (
                (acc_cand.isdigit() and record_data_type in ("nucleotide", "protein"))
                or (any(ch.isalpha() for ch in acc_cand) and any(ch.isdigit() for ch in acc_cand))
            )
            if looks_like_acc and not has_real_data:
                try:
                    bio = await self.ncbi_client.get_bio_record_by_id(acc_cand)
                    if bio and (bio.get("fasta") or bio.get("sequence")):
                        merged = {**record, **bio}
                        merged["gene_id"] = record.get("gene_id") or acc_cand
                        merged = await self._ensure_assembly(merged)
                        return enrich_with_sequence_fields(merged)
                except Exception:
                    pass
        except Exception:
            return enrich_with_sequence_fields(record)
        return enrich_with_sequence_fields(await self._ensure_assembly(dict(record)))

    async def _ensure_assembly(self, record: dict) -> dict:
        local_asm = extract_genome_assembly(record)
        if local_asm and not is_bare_assembly_accession(local_asm):
            record["assembly"] = local_asm
            record["genome_assembly"] = local_asm
            return record

        taxid = record.get("taxid")
        organism = clean_assembly_value(record.get("organism"))
        cache_token = (
            (local_asm.lower() if local_asm else None)
            or (f"txid:{taxid}" if taxid else None)
            or (f"org:{organism.lower()}" if organism else None)
        )
        resolved: str | None = None
        if cache_token:
            cache_key = f"assembly:v1:{cache_token}"
            cached_entry = self.cache_repo.get_valid_entry(cache_key)
            if cached_entry and isinstance(cached_entry.payload, dict):
                resolved = clean_assembly_value(cached_entry.payload.get("assembly"))
            elif cached_entry is None:
                try:
                    resolved = await self.ncbi_client.resolve_assembly_name(
                        assembly_acc=local_asm,
                        taxid=taxid,
                        organism=organism,
                    )
                    self.cache_repo.set(
                        cache_key,
                        {"assembly": resolved},
                        ttl_seconds=2_592_000 if resolved else 300,
                    )
                except Exception:
                    resolved = None

        final_asm = resolved or local_asm
        if final_asm:
            record["assembly"] = final_asm
            record["genome_assembly"] = final_asm
        return record

    async def _fetch_provider_detail(self, gene_id: str):
        try:
            if gene_id.startswith("ENS"):
                return await self.ensembl_provider.get_detail(gene_id)
            if gene_id.lower().startswith(("fig|", "refseq.", "patric.")):
                return await self.bvbrc_provider.get_detail(gene_id)
            _UNIPROT_RE = re.compile(
                r"^([OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9]([A-Z][A-Z0-9]{2}[0-9]){1,2})$",
                re.IGNORECASE,
            )
            if _UNIPROT_RE.match(gene_id):
                return await self.uniprot_provider.get_detail(gene_id)
        except Exception:
            return None
        return None
