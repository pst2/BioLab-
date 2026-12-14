from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any

import httpx

from app.core.config import settings
from app.utils.assembly import (
    clean_assembly_value,
    extract_assembly_from_ncbi_bio_item,
    extract_assembly_from_ncbi_gene_item,
)

logger = logging.getLogger(__name__)


class NCBIRateLimitError(RuntimeError):
    """Raised when NCBI redirects to abuse.shtml or returns HTTP 429."""

# ----------------------------------------------------------------------- #
# Shared async client                                                       #
#                                                                           #
# httpx.AsyncClient is created once per NCBIClient instance (which is      #
# instantiated per-request via FastAPI's dependency injection).             #
#                                                                           #
# Using a context-manager per call (the old pattern) tears down and         #
# rebuilds the TCP connection on every NCBI request — wasteful when a       #
# single search does esearch + esummary back-to-back.                       #
#                                                                           #
# The client is entered/exited via async with so it is always cleaned up,   #
# even if an exception occurs mid-request.                                  #
# ----------------------------------------------------------------------- #


class NCBIClient:
    BASE_URL = settings.NCBI_BASE_URL.rstrip("/")

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None

    # Minimum seconds between NCBI requests (NCBI allows 3/sec without API key,
    # 10/sec with one).  Being conservative avoids the abuse-shtml redirect.
    _MIN_REQUEST_INTERVAL: float = 0.38
    _last_request_time: float = 0.0
    _throttle_locks: dict[int, asyncio.Lock] = {}

    async def _get_client(self) -> httpx.AsyncClient:
        """Return (and lazily create) the shared async client."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=settings.NCBI_TIMEOUT,
                follow_redirects=True,
                headers={"User-Agent": f"{settings.APP_NAME}/{settings.APP_VERSION}"},
            )
        return self._client

    async def close(self) -> None:
        """Explicitly close the underlying client (call from lifespan if needed)."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    # ------------------------------------------------------------------- #
    # Public API                                                            #
    # ------------------------------------------------------------------- #

    async def ping(self) -> bool:
        await self._get_json("einfo.fcgi", {"retmode": "json"})
        return True

    async def search_genes(self, keyword: str) -> list[dict[str, Any]]:
        search_params: dict[str, Any] = {
            "db": "gene",
            "term": keyword,
            "retmode": "json",
            "retmax": settings.NCBI_RETMAX,
            "sort": "relevance",
        }
        search_data = await self._get_json("esearch.fcgi", search_params)
        id_list: list[str] = search_data.get("esearchresult", {}).get("idlist", [])
        if not id_list:
            return []

        summary_params: dict[str, Any] = {
            "db": "gene",
            "id": ",".join(id_list),
            "retmode": "json",
        }
        summary_data = await self._get_json("esummary.fcgi", summary_params)
        result_map = summary_data.get("result", {})

        results: list[dict[str, Any]] = []
        for gene_id in id_list:
            item = result_map.get(gene_id, {})
            if not item:
                continue
            loc = self._extract_gene_location(item)
            genomic_accession = loc["genomic_accession"]
            taxid = self._extract_gene_taxid(item)
            assembly = extract_assembly_from_ncbi_gene_item(item, genomic_accession=genomic_accession)
            entry: dict[str, Any] = {
                "gene_id": str(item.get("uid", gene_id)),
                "symbol": item.get("name") or "",
                "name": item.get("description") or "",
                "description": self._shorten_text(
                    item.get("summary") or item.get("description") or "", 500
                ),
                "organism": self._extract_gene_organism(item),
                "chromosome": loc["chromosome"],
            }
            if loc["start"] is not None:
                entry["start"] = loc["start"]
            if loc["end"] is not None:
                entry["end"] = loc["end"]
            if loc["strand"]:
                entry["strand"] = loc["strand"]
            if genomic_accession:
                entry["genomic_accession"] = genomic_accession
                entry["accession_version"] = genomic_accession
            if assembly:
                entry["assembly"] = assembly
                entry["genome_assembly"] = assembly
            if taxid is not None:
                entry["taxid"] = taxid
            results.append(entry)
        return results

    async def get_gene_by_id(self, gene_id: str, *, include_sequence: bool = False) -> dict[str, Any] | None:
        """Fetch a single NCBI Gene record by Gene ID (used by the detail page)."""
        gene_id = str(gene_id).strip()
        if not gene_id:
            return None

        summary_params: dict[str, Any] = {
            "db": "gene",
            "id": gene_id,
            "retmode": "json",
        }
        summary_data = await self._get_json("esummary.fcgi", summary_params)
        result_map = summary_data.get("result", {})
        item = result_map.get(gene_id, {})
        if not item or "error" in item:
            uids = result_map.get("uids", [])
            if uids and isinstance(uids, list):
                item = result_map.get(str(uids[0]), {})
        # NCBI returns {"error": "cannot get document summary"} when the UID does not
        # exist in the gene database (e.g. it is a nuccore/protein UID instead).
        if not item or "error" in item:
            return None

        # If this Gene ID was merged/replaced into a newer active Gene ID (currentid), follow it
        current_id = str(item.get("currentid") or "").strip()
        if current_id and current_id.isdigit() and current_id != str(item.get("uid", gene_id)) and not item.get("genomicinfo"):
            try:
                replaced_data = await self._get_json("esummary.fcgi", {"db": "gene", "id": current_id, "retmode": "json"})
                replaced_item = replaced_data.get("result", {}).get(current_id, {})
                if isinstance(replaced_item, dict) and replaced_item and "error" not in replaced_item:
                    item = replaced_item
            except Exception:
                pass

        organism = self._extract_gene_organism(item)
        other_aliases = item.get("otheraliases") or ""
        aliases = [a.strip() for a in str(other_aliases).split(",") if a.strip()]

        loc = self._extract_gene_location(item)
        genomic_accession = loc["genomic_accession"]
        gene_start = loc["start"]
        gene_end = loc["end"]
        gene_strand = loc["strand"]

        assembly = extract_assembly_from_ncbi_gene_item(item, genomic_accession=genomic_accession)

        record: dict[str, Any] = {
            "gene_id": str(item.get("uid", gene_id)),
            "symbol": item.get("name") or f"Gene {gene_id}",
            "name": item.get("description") or "",
            "description": item.get("description") or item.get("summary") or "",
            "summary": item.get("summary") or item.get("description") or "",
            "organism": organism,
            "taxid": self._extract_gene_taxid(item),
            "chromosome": loc["chromosome"],
            "assembly": assembly,
            "genome_assembly": assembly,
            "genomic_accession": genomic_accession,
            "accession_version": genomic_accession,
            "start": gene_start,
            "end": gene_end,
            "strand": gene_strand,
            "aliases": aliases[:30],
            "ncbi_url": f"https://www.ncbi.nlm.nih.gov/gene/{gene_id}",
            "source": "ncbi",
            "data_type": "gene",
            "raw": item,
        }

        if include_sequence:
            if not record.get("genomic_accession") or record.get("start") is None or record.get("end") is None:
                await self.resolve_missing_gene_locus(record)
            await self.populate_gene_region_sequence(record)

        return record

    async def resolve_missing_gene_locus(self, record: dict[str, Any]) -> dict[str, Any]:
        """Resolve genomic_accession, start, end, strand (and fallback transcript/protein)
        for prokaryotic WGS (NZ_*), viral, organellar, or unplaced NCBI Gene records where
        `esummary` leaves `genomicinfo` and `locationhist` empty (e.g. V3T34_RS05180, AC24QN_RS19890)."""
        if record.get("genomic_accession") and record.get("start") is not None and record.get("end") is not None:
            return record

        gene_id = str(record.get("gene_id") or "").strip()
        symbol = str(record.get("symbol") or "").strip()
        organism = str(record.get("organism") or "").strip()
        aliases = [str(a).strip() for a in (record.get("aliases") or []) if str(a).strip()]

        transcript_acc: str | None = None
        protein_acc: str | None = None

        # Stage 1: Parse Entrezgene XML (efetch db=gene retmode=xml) — works for NZ_* prokaryotic
        # contigs, plasmids, viral genomes, and draft scaffolds (~4 KB XML).
        if gene_id and gene_id.isdigit():
            try:
                xml_text = await self._get_text(
                    "efetch.fcgi",
                    {"db": "gene", "id": gene_id, "retmode": "xml"},
                )
                parsed_xml = self._parse_entrezgene_xml_locus(xml_text)
                if parsed_xml.get("genomic_accession") and parsed_xml.get("start") and parsed_xml.get("end"):
                    record["genomic_accession"] = parsed_xml["genomic_accession"]
                    record["accession_version"] = record.get("accession_version") or parsed_xml["genomic_accession"]
                    record["start"] = parsed_xml["start"]
                    record["end"] = parsed_xml["end"]
                    if parsed_xml.get("strand"):
                        record["strand"] = parsed_xml["strand"]
                    if parsed_xml.get("assembly") and not record.get("assembly"):
                        record["assembly"] = parsed_xml["assembly"]
                        record["genome_assembly"] = parsed_xml["assembly"]
                    return record
                transcript_acc = parsed_xml.get("transcript_accession")
                protein_acc = parsed_xml.get("protein_accession")
            except NCBIRateLimitError:
                return record
            except Exception as exc:
                logger.warning("Entrezgene XML locus fallback failed for gene_id=%s: %s", gene_id, exc)

        # Stage 2: Search nuccore by locus_tag / gene symbol + organism and parse compact Feature Table
        if symbol and not symbol.lower().startswith("gene "):
            nuccore_queries: list[str] = [f'"{symbol}"[Locus Tag]']
            for alias in aliases[:2]:
                if "_" in alias and alias != symbol:
                    nuccore_queries.append(f'"{alias}"[Locus Tag]')
            if organism and organism.lower() != "unknown":
                nuccore_queries.append(f'"{symbol}"[Gene Name] AND "{organism}"[Organism]')

            for term in nuccore_queries:
                try:
                    nuc_ids = await self._esearch_ids(database="nuccore", term=term, retmax=2)
                    if not nuc_ids:
                        continue
                    nuc_summary = await self._get_json(
                        "esummary.fcgi",
                        {"db": "nuccore", "id": ",".join(nuc_ids), "retmode": "json"},
                    )
                    res_map = nuc_summary.get("result", {})
                    for nid in nuc_ids:
                        n_item = res_map.get(str(nid), {})
                        if not isinstance(n_item, dict) or not n_item:
                            continue
                        acc_ver = self._extract_record_accession_version(n_item, fallback=str(nid)) or str(n_item.get("caption") or "").strip()
                        if not acc_ver or acc_ver.isdigit():
                            continue
                        slen = int(n_item.get("slen") or 0)

                        # Standalone transcript (NM_/XM_/NR_/XR_) -> use full record directly
                        if acc_ver.upper().startswith(("NM_", "XM_", "NR_", "XR_")) and slen > 0:
                            record["genomic_accession"] = acc_ver
                            record["accession_version"] = record.get("accession_version") or acc_ver
                            record["start"] = 1
                            record["end"] = slen
                            return record

                        # Contig / chromosome -> parse compact Feature Table (rettype=ft)
                        ft_text = await self._get_text(
                            "efetch.fcgi",
                            {"db": "nuccore", "id": acc_ver, "rettype": "ft", "retmode": "text"},
                        )
                        ft_loc = self._parse_feature_table_locus(
                            ft_text,
                            gene_id=gene_id,
                            names=[symbol, *aliases],
                        )
                        if ft_loc:
                            record["genomic_accession"] = acc_ver
                            record["accession_version"] = record.get("accession_version") or acc_ver
                            record["start"] = ft_loc["start"]
                            record["end"] = ft_loc["end"]
                            record["strand"] = ft_loc["strand"]
                            return record

                        # Small single-gene nucleotide record (<= 15 kb)
                        if 0 < slen <= 15_000:
                            record["genomic_accession"] = acc_ver
                            record["accession_version"] = record.get("accession_version") or acc_ver
                            record["start"] = 1
                            record["end"] = slen
                            return record
                except NCBIRateLimitError:
                    return record
                except Exception as exc:
                    logger.debug("Nuccore locus_tag fallback failed for term=%s: %s", term, exc)

        # Stage 3: Fallback to transcript or protein product found in Entrezgene XML
        if transcript_acc:
            try:
                fasta_text = await self.fetch_sequence_fasta(transcript_acc, db="nuccore")
                if fasta_text and fasta_text.lstrip().startswith(">"):
                    seq_lines = [ln.strip() for ln in fasta_text.splitlines() if ln.strip() and not ln.lstrip().startswith(">")]
                    clean_seq = "".join(seq_lines)
                    if clean_seq:
                        record["genomic_accession"] = transcript_acc
                        record["accession_version"] = record.get("accession_version") or transcript_acc
                        record["start"] = 1
                        record["end"] = len(clean_seq)
                        record["sequence_length"] = len(clean_seq)
                        record["fasta"] = fasta_text
                        record["sequence"] = clean_seq
                        return record
            except Exception:
                pass

        if protein_acc and not record.get("protein"):
            try:
                prot_fasta = await self.fetch_sequence_fasta(protein_acc, db="protein")
                if prot_fasta and prot_fasta.lstrip().startswith(">"):
                    header_ln = prot_fasta.splitlines()[0].lstrip(">").strip()
                    p_seq = "".join(
                        ln.strip() for ln in prot_fasta.splitlines() if ln.strip() and not ln.lstrip().startswith(">")
                    )
                    if p_seq:
                        record["accession_version"] = record.get("accession_version") or protein_acc
                        record["protein"] = {
                            "uniprot_id": protein_acc,
                            "name": record.get("name") or header_ln,
                            "length": len(p_seq),
                            "function": record.get("summary") or record.get("description") or "",
                            "sequence": p_seq,
                            "fasta": prot_fasta,
                            "features": [],
                        }
            except Exception:
                pass

        return record

    def _parse_entrezgene_xml_locus(self, xml_text: str) -> dict[str, Any]:
        """Extract genomic contig accession, 1-based start/end, strand, assembly, and product
        accessions from NCBI Entrezgene XML."""
        out: dict[str, Any] = {}
        if not xml_text or "<Entrezgene" not in xml_text:
            return out
        try:
            try:
                from lxml import etree
            except ImportError:
                import xml.etree.ElementTree as etree
            root = etree.fromstring(xml_text.encode("utf-8"))
        except Exception as exc:
            logger.debug("Failed to parse Entrezgene XML: %s", exc)
            return out

        asm_match = re.search(r"\b(GC[FA]_\d+\.\d+)\b", xml_text)
        if asm_match:
            out["assembly"] = clean_assembly_value(asm_match.group(1))

        # Walk Gene-commentary blocks inside Entrezgene_locus first, then full document
        locus_nodes = root.findall(".//Entrezgene_locus//Gene-commentary")
        all_nodes = locus_nodes + [n for n in root.findall(".//Gene-commentary") if n not in locus_nodes]

        for node in all_nodes:
            acc_el = node.find("./Gene-commentary_accession")
            if acc_el is None or not acc_el.text:
                continue
            acc_base = acc_el.text.strip()
            ver_el = node.find("./Gene-commentary_version")
            ver = ver_el.text.strip() if (ver_el is not None and ver_el.text) else ""
            full_acc = f"{acc_base}.{ver}" if (ver and "." not in acc_base) else acc_base

            upper_acc = full_acc.upper()
            if upper_acc.startswith(("NM_", "XM_", "NR_", "XR_")) and not out.get("transcript_accession"):
                out["transcript_accession"] = full_acc
            elif upper_acc.startswith(("NP_", "XP_", "WP_", "YP_")) and not out.get("protein_accession"):
                out["protein_accession"] = full_acc

            # Check direct Seq-interval under Gene-commentary_seqs
            if not out.get("genomic_accession") and not upper_acc.startswith(("NP_", "XP_", "WP_", "YP_")):
                intervals = node.findall("./Gene-commentary_seqs//Seq-interval")
                if intervals:
                    starts: list[int] = []
                    ends: list[int] = []
                    strand_val: str | None = None
                    for iv in intervals:
                        f_el = iv.find("./Seq-interval_from")
                        t_el = iv.find("./Seq-interval_to")
                        if f_el is not None and f_el.text and t_el is not None and t_el.text:
                            try:
                                s = int(f_el.text.strip())
                                e = int(t_el.text.strip())
                                starts.append(min(s, e) + 1)
                                ends.append(max(s, e) + 1)
                                st_el = iv.find(".//Na-strand")
                                st_attr = st_el.get("value") if st_el is not None else None
                                if st_attr == "minus" or s > e:
                                    strand_val = "-"
                                elif st_attr == "plus" and strand_val is None:
                                    strand_val = "+"
                            except ValueError:
                                continue
                    if starts and ends:
                        out["genomic_accession"] = full_acc
                        out["start"] = min(starts)
                        out["end"] = max(ends)
                        out["strand"] = strand_val or "+"
                        break

        return out

    def _parse_feature_table_locus(
        self,
        ft_text: str,
        *,
        gene_id: str | None = None,
        names: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Parse NCBI 5-column Feature Table (`rettype=ft`) to locate a gene/CDS interval
        matching `GeneID:{gene_id}` or `locus_tag` / `old_locus_tag` / `gene`."""
        if not ft_text:
            return None
        target_gid = f"geneid:{gene_id}".lower() if gene_id else ""
        target_names = {n.strip().lower() for n in (names or []) if n and n.strip()}

        cur_start: int | None = None
        cur_end: int | None = None
        cur_strand: str = "+"
        cur_matched = False

        for raw_line in ft_text.splitlines():
            if not raw_line or raw_line.startswith(">"):
                continue
            if not raw_line[0].isspace():
                if cur_matched and cur_start is not None and cur_end is not None:
                    return {"start": cur_start, "end": cur_end, "strand": cur_strand}
                parts = raw_line.split("\t")
                if len(parts) >= 3:
                    p1_str = parts[0].lstrip("<>").strip()
                    p2_str = parts[1].lstrip("<>").strip()
                    if p1_str.isdigit() and p2_str.isdigit():
                        p1, p2 = int(p1_str), int(p2_str)
                        cur_strand = "-" if p1 > p2 else "+"
                        cur_start, cur_end = min(p1, p2), max(p1, p2)
                        cur_matched = False
                    else:
                        cur_start = cur_end = None
            elif cur_start is not None:
                parts = [p for p in raw_line.split("\t") if p != ""]
                if len(parts) >= 2:
                    q_key = parts[0].strip().lower()
                    q_val = parts[1].strip().lower()
                    if target_gid and q_key == "db_xref" and q_val == target_gid:
                        cur_matched = True
                    elif q_key in ("locus_tag", "old_locus_tag", "gene") and q_val in target_names:
                        cur_matched = True

        if cur_matched and cur_start is not None and cur_end is not None:
            return {"start": cur_start, "end": cur_end, "strand": cur_strand}
        return None

    async def populate_gene_region_sequence(self, record: dict[str, Any]) -> dict[str, Any]:
        """Fetch the genomic FASTA slice (or a 25 kb 5'-anchored preview for large genes) so
        GC content, nucleotide composition, FASTA viewer, and offline IGV fallback work."""
        genomic_acc = str(record.get("genomic_accession") or "").strip()
        start = record.get("start")
        end = record.get("end")
        if not genomic_acc or start is None or end is None:
            return record
        try:
            s_int = int(start)
            e_int = int(end)
        except (TypeError, ValueError):
            return record
        if s_int < 1 or e_int < s_int:
            return record

        gene_span = e_int - s_int + 1
        record["sequence_length"] = gene_span
        is_minus = str(record.get("strand") or "") in ("-", "-1")
        ncbi_strand = 2 if is_minus else 1

        max_full_span = 50_000
        preview_span = 25_000
        if gene_span <= max_full_span:
            fetch_start, fetch_end = s_int, e_int
            is_preview = False
        else:
            if is_minus:
                fetch_start = max(s_int, e_int - preview_span + 1)
                fetch_end = e_int
            else:
                fetch_start = s_int
                fetch_end = min(e_int, s_int + preview_span - 1)
            is_preview = True

        try:
            fasta_text = await self.fetch_sequence_fasta_region(
                genomic_acc,
                start=fetch_start,
                end=fetch_end,
                db="nuccore",
                strand=ncbi_strand,
            )
            if fasta_text and fasta_text.lstrip().startswith(">"):
                seq_lines = [ln.strip() for ln in fasta_text.splitlines() if ln.strip() and not ln.lstrip().startswith(">")]
                clean_seq = "".join(seq_lines)
                if clean_seq:
                    record["fasta"] = fasta_text
                    record["sequence"] = clean_seq
                    if is_preview:
                        record["sequence_preview"] = True
        except Exception as exc:
            logger.warning("Could not fetch region sequence for %s (%s:%s-%s): %s", record.get("symbol"), genomic_acc, fetch_start, fetch_end, exc)
        return record

    async def get_bio_record_by_id(
        self,
        record_id: str,
        *,
        try_databases: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Attempt to fetch an NCBI record from nuccore or protein databases.

        This is a fallback for when get_gene_by_id returns None because the
        numeric UID or accession belongs to a nucleotide/protein record.
        Tries each database in order and returns the first successful hit.
        """
        record_id = str(record_id).strip()
        if not record_id:
            return None

        databases = try_databases or ["nuccore", "protein"]
        for db in databases:
            try:
                params: dict[str, Any] = {
                    "db": db,
                    "id": record_id,
                    "retmode": "json",
                }
                data = await self._get_json("esummary.fcgi", params)
                result_map = data.get("result", {})
                item = result_map.get(record_id, {})
                if not item or "error" in item:
                    uids = result_map.get("uids", [])
                    if uids and isinstance(uids, list):
                        item = result_map.get(str(uids[0]), {})

                if not item or "error" in item:
                    continue

                # Determine data_type from db
                ncbi_type = "nucleotide" if db == "nuccore" else "protein"
                internal_uid = str(item.get("uid", record_id))
                caption = item.get("caption") or item.get("accessionversion") or record_id
                acc_ver = self._extract_record_accession_version(item, fallback=record_id) or caption
                title = item.get("title") or item.get("extra") or ""
                organism = item.get("organism") or item.get("taxname") or "Unknown"
                if isinstance(organism, dict):
                    organism = organism.get("scientificname") or organism.get("commonname") or "Unknown"
                slen = item.get("slen")
                raw_taxid = item.get("taxid")

                # Extract cleaner gene symbol from title if present, e.g. "(KRAS)" or "GN=KRAS"
                extracted_symbol = caption
                paren_match = re.search(r"\(([A-Za-z0-9_-]{2,15})\)", title)
                if paren_match:
                    extracted_symbol = paren_match.group(1)
                else:
                    gn_match = re.search(r"\bGN=([A-Za-z0-9_-]+)", title)
                    if gn_match:
                        extracted_symbol = gn_match.group(1)

                assembly = extract_assembly_from_ncbi_bio_item(item)
                chromosome = self._extract_bio_chromosome(item)

                record: dict[str, Any] = {
                    "gene_id": caption or record_id,
                    "external_id": caption,
                    "symbol": extracted_symbol,
                    "name": title,
                    "description": title,
                    "summary": title,
                    "organism": organism,
                    "taxid": int(raw_taxid) if raw_taxid and str(raw_taxid).isdigit() else None,
                    "chromosome": chromosome,
                    "assembly": assembly,
                    "genome_assembly": assembly,
                    "data_type": ncbi_type,
                    "database": db,
                    "source": "ncbi",
                    "accession_version": self._extract_record_accession_version(item, fallback=record_id),
                    "genomic_accession": acc_ver if ncbi_type == "nucleotide" else None,
                    "ncbi_url": f"https://www.ncbi.nlm.nih.gov/{db}/{caption}",
                    "raw": item,
                }
                if slen:
                    length_val = int(slen)
                    record["sequence_length"] = length_val
                    if ncbi_type == "nucleotide":
                        record["start"] = 1
                        record["end"] = length_val

                # Attempt to fetch FASTA sequence.
                # - Full fetch for sequences up to 200 kbp / 200 kaa
                # - Preview fetch (first 10 kbp) for larger sequences so that
                #   GC content and base-composition can still be visualised.
                if slen:
                    try:
                        seq_len_int = int(slen)
                        if seq_len_int <= 200_000:
                            fasta_text = await self.fetch_sequence_fasta(caption, db=db)
                        else:
                            # Large sequence — fetch first 10_000 bp as preview
                            fasta_text = await self.fetch_sequence_fasta_region(
                                caption, start=1, end=10_000, db=db
                            )
                        if fasta_text and fasta_text.startswith(">"):
                            record["fasta"] = fasta_text
                            # Extract bare sequence for stats
                            seq_lines = [ln for ln in fasta_text.splitlines() if ln and not ln.startswith(">")]
                            record["sequence"] = "".join(seq_lines)
                            if seq_len_int > 200_000:
                                # Mark as preview so the UI can inform the user
                                record["sequence_preview"] = True
                    except Exception:
                        pass
                return record
            except Exception:
                continue
        return None

    async def search_bio_records(
        self,
        *,
        data_type: str,
        query: str,
        search_by: str = "name",
        organism: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search Gene, Nucleotide or Protein records through NCBI E-utilities.

        data_type accepts the UI values: gene, nucleotide, protein.
        search_by accepts: name or id.
        """
        ncbi_db = self._normalize_bio_database(data_type)
        normalized_type = self._normalize_bio_type(data_type)
        query = str(query).strip()
        if not query:
            return []

        if search_by == "id":
            id_list = await self._resolve_bio_ids_by_accession_or_uid(
                database=ncbi_db,
                data_type=normalized_type,
                query=query,
                organism=organism,
            )
        else:
            term = query
            if organism:
                term = f"{query} AND {organism}[Organism]"
            id_list = await self._esearch_ids(
                database=ncbi_db,
                term=term,
                retmax=settings.NCBI_RETMAX,
            )

        if not id_list:
            return []

        summary_params: dict[str, Any] = {
            "db": ncbi_db,
            "id": ",".join(str(item) for item in id_list),
            "retmode": "json",
        }
        summary_data = await self._get_json("esummary.fcgi", summary_params)
        result_map = summary_data.get("result", {})

        results: list[dict[str, Any]] = []
        for record_id in id_list:
            item = result_map.get(str(record_id), {})
            if not item:
                continue
            results.append(self._normalize_bio_summary(normalized_type, ncbi_db, str(record_id), item))
        return results

    async def _esearch_ids(
        self,
        *,
        database: str,
        term: str,
        retmax: int | None = None,
    ) -> list[str]:
        """Return internal NCBI UIDs from esearch.

        NCBI ESummary works most reliably with internal numeric UIDs.
        For nucleotide/protein accessions such as NM_007294 or NP_009225,
        we first resolve the accession to UID with ESearch, then call ESummary.
        """
        search_params: dict[str, Any] = {
            "db": database,
            "term": term,
            "retmode": "json",
            "retmax": retmax or settings.NCBI_RETMAX,
        }
        if database in ("gene", "nuccore", "protein"):
            search_params["sort"] = "relevance"
        search_data = await self._get_json("esearch.fcgi", search_params)
        ids = search_data.get("esearchresult", {}).get("idlist", [])
        return [str(item) for item in ids if str(item).strip()]

    async def _resolve_bio_ids_by_accession_or_uid(
        self,
        *,
        database: str,
        data_type: str,
        query: str,
        organism: str | None = None,
    ) -> list[str]:
        """Resolve user-entered ID/accession to NCBI internal UID(s).

        Gene IDs are usually numeric UIDs and can be sent directly to ESummary.
        Nucleotide/protein IDs typed by users are often accessions
        (for example NM_007294 or NP_009225), not UIDs. Sending those directly
        to ESummary may return an HTTP error, which previously surfaced as
        NCBI_UNAVAILABLE. This resolver prevents that by using ESearch first.
        """
        value = str(query).strip()
        if not value:
            return []

        if data_type == "gene" and value.isdigit():
            return [value]

        if data_type in {"nucleotide", "protein"}:
            terms = [
                f"{value}[Accession]",
                f"{value}[Accession Version]",
                value,
            ]
            for term in terms:
                decorated_term = term
                if organism:
                    decorated_term = f"{term} AND {organism}[Organism]"
                ids = await self._esearch_ids(database=database, term=decorated_term, retmax=1)
                if ids:
                    return ids
            return []

        # Non-numeric Gene values in ID mode are probably symbols/accessions.
        # Resolve them through ESearch instead of sending them directly to ESummary.
        term = value
        if organism:
            term = f"{value} AND {organism}[Organism]"
        return await self._esearch_ids(database=database, term=term, retmax=1)

    def _normalize_bio_database(self, data_type: str) -> str:
        mapping = {
            "gene": "gene",
            "nucleotide": "nuccore",
            "nuccore": "nuccore",
            "protein": "protein",
        }
        return mapping.get(str(data_type).lower(), "gene")

    def _normalize_bio_type(self, data_type: str) -> str:
        value = str(data_type).lower()
        if value in {"nucleotide", "nuccore"}:
            return "nucleotide"
        if value == "protein":
            return "protein"
        return "gene"

    def _normalize_bio_summary(
        self,
        data_type: str,
        ncbi_db: str,
        record_id: str,
        item: dict[str, Any],
    ) -> dict[str, Any]:
        if data_type == "gene":
            gene_id = str(item.get("uid", record_id))
            loc = self._extract_gene_location(item)
            genomic_accession = loc["genomic_accession"]
            assembly = extract_assembly_from_ncbi_gene_item(item, genomic_accession=genomic_accession)
            return {
                "id": gene_id,
                "gene_id": gene_id,
                "external_id": gene_id,
                "genomic_accession": genomic_accession,
                "accession_version": genomic_accession,
                "chromosome": loc["chromosome"],
                "start": loc["start"],
                "end": loc["end"],
                "strand": loc["strand"],
                "assembly": assembly,
                "genome_assembly": assembly,
                "taxid": self._extract_gene_taxid(item),
                "data_type": "gene",
                "database": "gene",
                "symbol": item.get("name") or "",
                "name": item.get("description") or item.get("name") or "",
                "description": self._shorten_text(item.get("summary") or item.get("description") or "", 500),
                "organism": self._extract_gene_organism(item),
                "source": "ncbi",
                "ncbi_url": f"https://www.ncbi.nlm.nih.gov/gene/{gene_id}",
                "raw": item,
            }

        external_id = str(item.get("uid", record_id))
        title = item.get("title") or item.get("caption") or item.get("extra") or external_id
        caption = item.get("caption") or external_id
        acc_ver = self._extract_record_accession_version(item, fallback=record_id)
        assembly = extract_assembly_from_ncbi_bio_item(item)
        organism = item.get("organism") or item.get("taxname") or "Unknown"
        if isinstance(organism, dict):
            organism = organism.get("scientificname") or organism.get("commonname") or "Unknown"

        return {
            "id": external_id,
            "gene_id": external_id,
            "external_id": external_id,
            "accession_version": acc_ver,
            "genomic_accession": acc_ver if data_type == "nucleotide" else None,
            "assembly": assembly,
            "genome_assembly": assembly,
            "data_type": data_type,
            "database": ncbi_db,
            "symbol": caption,
            "name": title,
            "description": self._shorten_text(item.get("title") or item.get("extra") or "", 500),
            "organism": organism,
            "source": "ncbi",
            "ncbi_url": f"https://www.ncbi.nlm.nih.gov/{ncbi_db}/{external_id}",
            "raw": item,
        }

    async def search_pubmed(self, keyword: str) -> list[dict[str, Any]]:
        search_params: dict[str, Any] = {
            "db": "pubmed",
            "term": keyword,
            "retmode": "json",
            "retmax": settings.NCBI_RETMAX,
            "sort": "relevance",
        }
        search_data = await self._get_json("esearch.fcgi", search_params)
        id_list: list[str] = search_data.get("esearchresult", {}).get("idlist", [])
        if not id_list:
            return []

        # ── Step 1: esummary for metadata (title, journal, dates, DOIs) ── #
        summary_params: dict[str, Any] = {
            "db": "pubmed",
            "id": ",".join(id_list),
            "retmode": "json",
        }
        summary_data = await self._get_json("esummary.fcgi", summary_params)
        result_map = summary_data.get("result", {})

        # ── Step 2: efetch XML for abstracts (esummary does not return them) ── #
        abstract_map: dict[str, str] = {}
        mesh_map: dict[str, list[str]] = {}
        keyword_map: dict[str, list[str]] = {}
        try:
            fetch_params: dict[str, Any] = {
                "db": "pubmed",
                "id": ",".join(id_list),
                "retmode": "xml",
                "rettype": "abstract",
            }
            xml_text = await self._get_text("efetch.fcgi", fetch_params)
            abstract_map, mesh_map, keyword_map = self._parse_pubmed_xml(xml_text)
        except Exception as exc:
            logger.warning("PubMed efetch XML failed (abstracts unavailable): %s", exc)

        results: list[dict[str, Any]] = []
        for pmid in id_list:
            item = result_map.get(pmid, {})
            if not item:
                continue
            results.append(
                {
                    "pmid": str(item.get("uid", pmid)),
                    "title": item.get("title") or "",
                    "source": item.get("source") or "",
                    "pubdate": item.get("pubdate") or "",
                    "authors": self._extract_pubmed_authors(item),
                    "doi": self._extract_pubmed_doi(item),
                    "abstract": abstract_map.get(pmid, ""),
                    "mesh_terms": mesh_map.get(pmid, []),
                    "keywords": keyword_map.get(pmid, []),
                }
            )
        return results

    def _parse_pubmed_xml(self, xml_text: str) -> tuple[dict[str, str], dict[str, list[str]], dict[str, list[str]]]:
        """Parse PubMed efetch XML to extract abstracts, MeSH terms, and keywords."""
        abstract_map: dict[str, str] = {}
        mesh_map: dict[str, list[str]] = {}
        keyword_map: dict[str, list[str]] = {}
        try:
            try:
                from lxml import etree
            except ImportError:
                import xml.etree.ElementTree as etree
            root = etree.fromstring(xml_text.encode("utf-8"))
            for article in root.findall(".//PubmedArticle"):
                pmid_el = article.find(".//PMID")
                if pmid_el is None or not pmid_el.text:
                    continue
                pmid = pmid_el.text.strip()

                # Abstract
                abstract_parts: list[str] = []
                for abs_text in article.findall(".//AbstractText"):
                    label = abs_text.get("Label", "")
                    text = "".join(abs_text.itertext()).strip()
                    if label and text:
                        abstract_parts.append(f"{label}: {text}")
                    elif text:
                        abstract_parts.append(text)
                if abstract_parts:
                    abstract_map[pmid] = " ".join(abstract_parts)

                # MeSH terms
                mesh_terms: list[str] = []
                for mesh in article.findall(".//MeshHeading/DescriptorName"):
                    if mesh.text:
                        mesh_terms.append(mesh.text.strip())
                if mesh_terms:
                    mesh_map[pmid] = mesh_terms

                # Keywords
                kw_list: list[str] = []
                for kw in article.findall(".//Keyword"):
                    if kw.text:
                        kw_list.append(kw.text.strip())
                if kw_list:
                    keyword_map[pmid] = kw_list
        except Exception as exc:
            logger.warning("Failed to parse PubMed XML: %s", exc)
        return abstract_map, mesh_map, keyword_map

    async def fetch_sequence_fasta(self, accession: str, db: str = "nuccore") -> str:
        params: dict[str, Any] = {
            "db": db,
            "id": accession,
            "rettype": "fasta",
            "retmode": "text",
        }
        return await self._get_text("efetch.fcgi", params)

    async def fetch_sequence_fasta_region(
        self,
        accession: str,
        *,
        start: int | None = None,
        end: int | None = None,
        db: str = "nuccore",
        strand: int | None = None,
    ) -> str:
        """Fetch a FASTA sequence for a specific genomic region.

        Uses NCBI efetch seq_start / seq_stop parameters (1-based, inclusive).
        When start/end are None the full record is returned.
        """
        params: dict[str, Any] = {
            "db": db,
            "id": accession,
            "rettype": "fasta",
            "retmode": "text",
        }
        if start is not None:
            params["seq_start"] = max(1, start)
        if end is not None:
            params["seq_stop"] = end
        if strand in (1, 2):
            params["strand"] = strand
        return await self._get_text("efetch.fcgi", params)

    async def fetch_sequence_genbank(self, accession: str, db: str = "nuccore") -> str:
        params: dict[str, Any] = {
            "db": db,
            "id": accession,
            "rettype": "gb",
            "retmode": "text",
        }
        return await self._get_text("efetch.fcgi", params)

    # ------------------------------------------------------------------- #
    # Private helpers                                                        #
    # ------------------------------------------------------------------- #

    async def resolve_assembly_name(
        self,
        *,
        assembly_acc: str | None = None,
        taxid: int | str | None = None,
        organism: str | None = None,
    ) -> str | None:
        """Resolve a human-readable genome assembly label via NCBI Assembly E-utilities."""
        queries: list[str] = []
        acc_clean = clean_assembly_value(assembly_acc)
        if acc_clean:
            queries.append(f"{acc_clean}[Assembly Accession]")
        if taxid is not None and str(taxid).strip().isdigit():
            tid = str(taxid).strip()
            queries.append(f"txid{tid}[Organism:exp] AND latest[Filter]")
        elif clean_assembly_value(organism):
            org_clean = clean_assembly_value(organism)
            queries.append(f'"{org_clean}"[Organism] AND latest[Filter]')

        for term in queries[:2]:
            try:
                ids = await self._esearch_ids(database="assembly", term=term, retmax=1)
                if not ids:
                    continue
                summary = await self._get_json("esummary.fcgi", {"db": "assembly", "id": ids[0], "retmode": "json"})
                doc = summary.get("result", {}).get(ids[0], {})
                if not isinstance(doc, dict):
                    continue
                asm_name = clean_assembly_value(doc.get("assemblyname"))
                asm_acc = clean_assembly_value(doc.get("assemblyaccession"))
                if asm_name and asm_acc and asm_acc.lower() not in asm_name.lower():
                    return f"{asm_name} ({asm_acc})"
                if asm_name:
                    return asm_name
                if asm_acc:
                    return asm_acc
            except NCBIRateLimitError:
                # Fail fast if NCBI is actively rate-limiting so detail pages don't stall
                break
            except Exception:
                continue
        return None

    def _extract_bio_chromosome(self, item: dict[str, Any]) -> str | None:
        subtypes = str(item.get("subtype") or "").split("|")
        subnames = str(item.get("subname") or "").split("|")
        for st, sn in zip(subtypes, subnames):
            if st.strip().lower() == "chromosome" and sn.strip():
                return sn.strip()
        return None

    def _extract_gene_organism(self, item: dict[str, Any]) -> str:
        organism = item.get("organism")
        if isinstance(organism, dict):
            return organism.get("scientificname") or organism.get("commonname") or "Unknown"
        return "Unknown"

    def _extract_gene_taxid(self, item: dict[str, Any]) -> int | None:
        organism = item.get("organism")
        if isinstance(organism, dict):
            taxid = organism.get("taxid")
            if taxid is not None and str(taxid).isdigit():
                return int(taxid)
        taxid = item.get("taxid")
        if taxid is not None and str(taxid).isdigit():
            return int(taxid)
        return None

    def _extract_gene_location(self, item: dict[str, Any]) -> dict[str, Any]:
        """Extract genomic_accession, 1-based start/end, strand, and chromosome from
        NCBI Gene ESummary (`genomicinfo` first, falling back to `locationhist`)."""
        genomic_accession: str | None = None
        gene_start: int | None = None
        gene_end: int | None = None
        gene_strand: str | None = None
        chr_from_loc: str | None = None

        for field in ("genomicinfo", "locationhist"):
            entries = item.get(field)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                acc = str(entry.get("chraccver") or "").strip()
                if acc and not genomic_accession:
                    genomic_accession = acc
                if not chr_from_loc:
                    chrloc = str(entry.get("chrloc") or "").strip()
                    if chrloc:
                        chr_from_loc = chrloc
                raw_start = entry.get("chrstart")
                raw_stop = entry.get("chrstop")
                if gene_start is None and gene_end is None and (raw_start is not None or raw_stop is not None):
                    try:
                        if raw_start is not None and raw_stop is not None:
                            s = int(raw_start)
                            e = int(raw_stop)
                            gene_strand = "-" if s > e else "+"
                            gene_start = min(s, e) + 1
                            gene_end = max(s, e) + 1
                        elif raw_start is not None:
                            gene_start = int(raw_start) + 1
                        elif raw_stop is not None:
                            gene_end = int(raw_stop) + 1
                    except (TypeError, ValueError):
                        pass
                if genomic_accession and gene_start is not None and gene_end is not None:
                    break
            if genomic_accession and gene_start is not None and gene_end is not None:
                break

        chromosome = (
            str(item.get("chromosome") or "").strip()
            or chr_from_loc
            or str(item.get("maplocation") or "").strip()
            or "Unknown"
        )
        return {
            "genomic_accession": genomic_accession,
            "start": gene_start,
            "end": gene_end,
            "strand": gene_strand,
            "chromosome": chromosome,
        }

    def _extract_gene_genomic_accession(self, item: dict[str, Any]) -> str | None:
        return self._extract_gene_location(item)["genomic_accession"]

    def _extract_record_accession_version(
        self,
        item: dict[str, Any],
        *,
        fallback: str | None = None,
    ) -> str | None:
        acc_ver = str(item.get("accessionversion") or "").strip()
        if acc_ver and not acc_ver.isdigit():
            return acc_ver

        extra = str(item.get("extra") or "")
        if extra:
            match = re.search(r"(?:^|\|)([A-Za-z]{1,6}_?[A-Za-z0-9]*\d+\.\d+)(?:\||$)", extra)
            if match:
                return match.group(1)

        for candidate in (item.get("caption"), fallback):
            cand = str(candidate or "").strip()
            if cand and "." in cand and any(ch.isalpha() for ch in cand) and any(ch.isdigit() for ch in cand):
                return cand

        caption = str(item.get("caption") or "").strip()
        if caption and any(ch.isalpha() for ch in caption) and any(ch.isdigit() for ch in caption):
            return caption

        return None

    def _extract_pubmed_authors(self, item: dict[str, Any]) -> list[str]:
        authors = item.get("authors", [])
        if not isinstance(authors, list):
            return []
        result: list[str] = []
        for author in authors:
            if isinstance(author, dict):
                name = author.get("name")
                if name:
                    result.append(name)
            elif isinstance(author, str):
                result.append(author)
        return result[:10]

    def _extract_pubmed_doi(self, item: dict[str, Any]) -> str | None:
        article_ids = item.get("articleids", [])
        if not isinstance(article_ids, list):
            return None
        for article_id in article_ids:
            if isinstance(article_id, dict) and article_id.get("idtype") == "doi":
                return article_id.get("value")
        return None

    def _shorten_text(self, text: str, max_length: int = 300) -> str:
        if not text:
            return ""
        text = text.strip()
        return text if len(text) <= max_length else text[:max_length].rstrip() + "..."

    async def _get_json(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        response = await self._request(endpoint, params)
        return response.json()

    async def _get_text(self, endpoint: str, params: dict[str, Any]) -> str:
        response = await self._request(endpoint, params)
        return response.text

    async def _throttle(self) -> None:
        """Enforce minimum interval between consecutive NCBI requests across concurrent coroutines."""
        loop = asyncio.get_running_loop()
        loop_id = id(loop)
        lock = NCBIClient._throttle_locks.get(loop_id)
        if lock is None:
            lock = asyncio.Lock()
            NCBIClient._throttle_locks[loop_id] = lock

        async with lock:
            now = time.monotonic()
            elapsed = now - NCBIClient._last_request_time
            if elapsed < self._MIN_REQUEST_INTERVAL:
                await asyncio.sleep(self._MIN_REQUEST_INTERVAL - elapsed)
            NCBIClient._last_request_time = time.monotonic()

    async def _request(self, endpoint: str, params: dict[str, Any]) -> httpx.Response:
        url = f"{self.BASE_URL}/{endpoint}"
        request_params = dict(params)
        if settings.NCBI_API_KEY:
            request_params["api_key"] = settings.NCBI_API_KEY
        # NCBI best practice: identify the tool and contact email
        request_params.setdefault("tool", settings.APP_NAME.replace(" ", "_"))
        request_params.setdefault("email", settings.BLAST_CONTACT_EMAIL)

        client = await self._get_client()
        last_error: Exception | None = None

        for attempt in range(settings.NCBI_RETRY_COUNT + 1):
            try:
                await self._throttle()
                logger.info(
                    "NCBI request attempt=%d endpoint=%s", attempt + 1, endpoint
                )
                response = await client.get(url, params=request_params)

                # Detect NCBI abuse/rate-limit redirect or HTTP 429
                final_url = str(response.url)
                is_abuse_redirect = "misuse.ncbi.nlm.nih.gov" in final_url or "abuse" in final_url
                if is_abuse_redirect or response.status_code == 429:
                    msg = (
                        f"NCBI rate-limit detected (status={response.status_code}, url={final_url}). "
                        "Consider setting NCBI_API_KEY in .env for higher limits."
                    )
                    logger.warning(msg)
                    # An abuse.shtml redirect is an IP-level cooldown that immediate retries only worsen;
                    # fail fast so fallback providers (Ensembl / UniProt / BV-BRC / cache) take over quickly.
                    if is_abuse_redirect:
                        raise NCBIRateLimitError(msg)
                    if attempt < settings.NCBI_RETRY_COUNT:
                        retry_after = response.headers.get("Retry-After")
                        wait = float(retry_after) if (retry_after and retry_after.isdigit()) else 1.2 * (2 ** attempt)
                        wait = min(wait, 4.0)
                        logger.info("Waiting %.1fs before NCBI retry…", wait)
                        await asyncio.sleep(wait)
                        continue
                    raise NCBIRateLimitError(msg)

                response.raise_for_status()
                return response
            except RuntimeError:
                raise
            except (httpx.TimeoutException, httpx.HTTPStatusError, httpx.NetworkError) as exc:
                last_error = exc
                logger.warning(
                    "NCBI request failed attempt=%d endpoint=%s error=%s",
                    attempt + 1,
                    endpoint,
                    exc,
                )
                if attempt >= settings.NCBI_RETRY_COUNT:
                    raise
                await asyncio.sleep(0.6 * (2 ** attempt))

        raise RuntimeError(f"NCBI request failed after retries: {last_error!r}")
