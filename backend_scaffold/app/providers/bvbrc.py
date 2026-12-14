from __future__ import annotations

from urllib.parse import quote
import httpx

from app.providers.base import GeneProvider, GeneResult
from app.providers.visualization import enrich_with_sequence_fields, wrap_fasta
from app.utils.assembly import clean_assembly_value, map_assembly_accession, reference_assembly_for_organism

BVBRC_FEATURE_URL = "https://www.bv-brc.org/api/genome_feature/"
BVBRC_SEQUENCE_URL = "https://www.bv-brc.org/api/feature_sequence/"


class BvBrcProvider(GeneProvider):
    """Fallback provider for bacterial and viral genome features."""

    name = "bvbrc"

    async def search(
        self,
        *,
        query: str,
        organism: str | None = None,
        data_type: str = "gene",
        search_by: str = "name",
        limit: int = 10,
    ) -> list[GeneResult]:
        if data_type not in {"gene", "protein"}:
            return []

        query = query.strip()
        if not query:
            return []

        combined_kw = query if not organism else f"{query} {organism.strip()}"
        # BV-BRC REST API requires RQL syntax (?keyword(...)&limit(...)), NOT ?q=...
        rql_url = f"{BVBRC_FEATURE_URL}?keyword({quote(combined_kw)})&limit({int(limit)})"
        timeout = httpx.Timeout(8.0, connect=2.5)
        async with httpx.AsyncClient(timeout=timeout, headers={"Accept": "application/json"}) as client:
            response = await client.get(rql_url)
        if response.status_code in {400, 404}:
            return []
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, list):
            items = payload
        else:
            items = payload.get("response", {}).get("docs", [])
        return [self._normalize_result(item) for item in items[:limit]]

    async def get_detail(self, feature_id: str, existing: dict | None = None) -> GeneResult | None:
        """Fetch full BV-BRC feature metadata and nucleotide/protein sequence by MD5."""
        fid = str(feature_id or "").strip()
        if not fid:
            return None

        timeout = httpx.Timeout(10.0, connect=3.0)
        headers = {"Accept": "application/json"}
        raw_item: dict | None = existing.get("raw") if (isinstance(existing, dict) and isinstance(existing.get("raw"), dict)) else None

        async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
            if not raw_item or (not raw_item.get("na_sequence_md5") and not raw_item.get("aa_sequence_md5")):
                rql = f"{BVBRC_FEATURE_URL}?or(eq(feature_id,{quote(fid)}),eq(patric_id,{quote(fid)}),eq(refseq_locus_tag,{quote(fid)}))&limit(1)"
                resp = await client.get(rql)
                if resp.status_code == 200:
                    docs = resp.json()
                    if isinstance(docs, list) and docs:
                        raw_item = docs[0]

            if not raw_item:
                return None

            record = self._normalize_result(raw_item)
            na_md5 = raw_item.get("na_sequence_md5")
            aa_md5 = raw_item.get("aa_sequence_md5")

            if na_md5 and not record.get("sequence"):
                seq_resp = await client.get(f"{BVBRC_SEQUENCE_URL}?eq(md5,{quote(str(na_md5))})&limit(1)")
                if seq_resp.status_code == 200:
                    seq_docs = seq_resp.json()
                    if isinstance(seq_docs, list) and seq_docs and seq_docs[0].get("sequence"):
                        na_seq = str(seq_docs[0]["sequence"]).strip().upper()
                        record["sequence"] = na_seq
                        record["fasta"] = wrap_fasta(
                            f"{record.get('gene_id')} {record.get('symbol') or ''} {record.get('organism') or ''}".strip(),
                            na_seq,
                        )

            if aa_md5 and not record.get("protein"):
                aa_resp = await client.get(f"{BVBRC_SEQUENCE_URL}?eq(md5,{quote(str(aa_md5))})&limit(1)")
                if aa_resp.status_code == 200:
                    aa_docs = aa_resp.json()
                    if isinstance(aa_docs, list) and aa_docs and aa_docs[0].get("sequence"):
                        aa_seq = str(aa_docs[0]["sequence"]).strip().upper()
                        record["protein"] = {
                            "uniprot_id": str(raw_item.get("protein_id") or fid),
                            "name": record.get("name") or record.get("symbol"),
                            "length": len(aa_seq),
                            "function": record.get("description") or "",
                            "sequence": aa_seq,
                            "fasta": wrap_fasta(f"{raw_item.get('protein_id') or fid} {record.get('symbol') or ''}", aa_seq),
                            "features": [],
                        }

        return enrich_with_sequence_fields(record, sequence_type="genomic")

    def _normalize_result(self, item: dict) -> GeneResult:
        feature_id = item.get("feature_id") or item.get("patric_id") or item.get("refseq_locus_tag") or item.get("na_feature_id")
        gene_symbol = item.get("gene") or item.get("refseq_locus_tag") or item.get("product") or feature_id
        product = item.get("product") or gene_symbol or "Unknown genome feature"
        feature_id = str(feature_id or gene_symbol or product)
        acc_ver = item.get("accession") or item.get("protein_id") or item.get("refseq_locus_tag")
        organism_name = item.get("genome_name") or item.get("organism_name") or item.get("taxon_name") or "Unknown"
        raw_asm = clean_assembly_value(item.get("assembly_accession") or item.get("genome_id"))
        assembly = (
            map_assembly_accession(raw_asm)
            or reference_assembly_for_organism(taxid=item.get("taxon_id"), organism=organism_name)
        )
        contig_acc = str(item.get("accession") or "").strip() or None
        if contig_acc and (contig_acc.isdigit() or not any(c.isalpha() for c in contig_acc) or not any(c.isdigit() for c in contig_acc)):
            contig_acc = None
        start = item.get("start")
        end = item.get("end")
        try:
            start_int = int(start) if start is not None else None
            end_int = int(end) if end is not None else None
            if start_int is not None and end_int is not None and start_int > end_int:
                start_int, end_int = end_int, start_int
        except (TypeError, ValueError):
            start_int, end_int = None, None
        result: GeneResult = {
            "id": feature_id,
            "gene_id": feature_id,
            "external_id": feature_id,
            "accession_version": str(acc_ver).strip() if acc_ver else None,
            "genomic_accession": contig_acc,
            "start": start_int,
            "end": end_int,
            "strand": item.get("strand"),
            "assembly": assembly,
            "genome_assembly": assembly,
            "data_type": "gene",
            "database": "bv-brc",
            "symbol": gene_symbol,
            "name": product,
            "description": product,
            "organism": organism_name,
            "source": self.name,
            "source_url": f"https://www.bv-brc.org/view/Feature/{feature_id}",
            "provider_url": f"https://www.bv-brc.org/view/Feature/{feature_id}",
            "raw": item,
        }
        na_seq = item.get("na_sequence")
        if isinstance(na_seq, str) and na_seq.strip():
            result["sequence"] = na_seq.strip()
        return result
