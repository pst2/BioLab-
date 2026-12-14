from __future__ import annotations

import re
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db.models import GeneRecord
from app.utils.assembly import clean_assembly_value, extract_genome_assembly


def _is_valid_accession(value: str | None) -> bool:
    if not value:
        return False
    text = value.strip()
    if not text or text.lower() == "unknown" or text.isdigit() or " " in text:
        return False
    return any(ch.isalpha() for ch in text) and any(ch.isdigit() for ch in text)


def extract_accession_version(item: dict[str, Any] | None) -> str | None:
    """Extract the most specific accession.version available from a normalized or raw record."""
    if not isinstance(item, dict):
        return None

    explicit = str(item.get("accession_version") or "").strip()
    if _is_valid_accession(explicit) and "." in explicit:
        return explicit

    raw = item.get("raw")
    if isinstance(raw, dict):
        # 1. NCBI nuccore / protein ESummary
        raw_acc_ver = str(raw.get("accessionversion") or "").strip()
        if _is_valid_accession(raw_acc_ver):
            return raw_acc_ver

        extra = str(raw.get("extra") or "")
        if extra:
            match = re.search(r"(?:^|\|)([A-Za-z]{1,6}_?[A-Za-z0-9]*\d+\.\d+)(?:\||$)", extra)
            if match:
                return match.group(1)

        # 2. NCBI Gene ESummary genomicinfo / locationhist
        for field in ("genomicinfo", "locationhist"):
            entries = raw.get(field)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict):
                        chraccver = str(entry.get("chraccver") or "").strip()
                        if _is_valid_accession(chraccver):
                            return chraccver

        # 3. Ensembl lookup payload (id + version)
        ens_id = str(raw.get("id") or "").strip()
        ens_ver = raw.get("version")
        if _is_valid_accession(ens_id) and ens_ver is not None and "." not in ens_id:
            return f"{ens_id}.{ens_ver}"

        # 4. UniProtKB entry payload (primaryAccession + entryAudit.sequenceVersion)
        up_acc = str(raw.get("primaryAccession") or "").strip()
        entry_audit = raw.get("entryAudit") if isinstance(raw.get("entryAudit"), dict) else {}
        seq_ver = entry_audit.get("sequenceVersion")
        if _is_valid_accession(up_acc):
            if seq_ver is not None and "." not in up_acc:
                return f"{up_acc}.{seq_ver}"
            return up_acc

        # 5. BV-BRC feature payload
        for bvbrc_key in ("accession", "protein_id", "refseq_locus_tag"):
            bv_val = str(raw.get(bvbrc_key) or "").strip()
            if _is_valid_accession(bv_val):
                return bv_val

    genomic_acc = str(item.get("genomic_accession") or "").strip()
    if _is_valid_accession(genomic_acc):
        return genomic_acc

    if _is_valid_accession(explicit):
        return explicit

    for fallback_key in ("caption", "accession"):
        cand = str(item.get(fallback_key) or "").strip()
        if _is_valid_accession(cand):
            return cand

    return None


class GeneRepository:
    def __init__(self, db: Session):
        self.db = db

    def search(self, keyword: str, limit: int = 20) -> list[dict[str, Any]]:
        term = f"%{keyword.strip()}%"
        rows = (
            self.db.query(GeneRecord)
            .filter(
                or_(
                    GeneRecord.symbol.ilike(term),
                    GeneRecord.name.ilike(term),
                    GeneRecord.description.ilike(term),
                    GeneRecord.organism.ilike(term),
                    GeneRecord.ncbi_gene_id.ilike(term),
                    GeneRecord.accession_version.ilike(term),
                )
            )
            .order_by(GeneRecord.updated_at.desc())
            .limit(limit)
            .all()
        )
        return [self.to_dict(row) for row in rows]

    def get_by_gene_id(self, gene_id: str) -> dict[str, Any] | None:
        gid = str(gene_id).strip()
        head, sep, tail = gid.rpartition(".")
        base_gid = head if (sep and tail.isdigit() and head) else gid
        row = (
            self.db.query(GeneRecord)
            .filter(
                (GeneRecord.ncbi_gene_id == gid)
                | (GeneRecord.accession_version == gid)
                | (GeneRecord.ncbi_gene_id == base_gid)
                | (GeneRecord.accession_version.ilike(f"{base_gid}%"))
                | (GeneRecord.id == self._safe_int(gid))
                | (GeneRecord.symbol.ilike(gid))
                | (GeneRecord.symbol.ilike(base_gid))
            )
            .first()
        )
        return self.to_dict(row) if row else None

    def upsert_many(self, items: list[dict[str, Any]], source: str = "ncbi") -> None:
        for item in items:
            self.upsert(item, source=source)
        self.db.commit()

    def upsert(self, item: dict[str, Any], source: str = "ncbi") -> GeneRecord:
        symbol = (item.get("symbol") or item.get("name") or "").strip() or "Unknown"
        organism = (item.get("organism") or "Unknown").strip() or "Unknown"
        ncbi_gene_id = str(item.get("gene_id") or item.get("ncbi_gene_id") or "").strip() or None
        data_type = str(item.get("data_type") or "gene").lower()
        resolved_acc_ver = extract_accession_version(item)
        acc = str(
            resolved_acc_ver
            or item.get("accession_version")
            or item.get("genomic_accession")
            or item.get("external_id")
            or item.get("caption")
            or ""
        ).strip() or None

        query = self.db.query(GeneRecord)
        row = None
        if ncbi_gene_id:
            row = query.filter(GeneRecord.ncbi_gene_id == ncbi_gene_id).first()
        if row is None and acc:
            row = query.filter((GeneRecord.accession_version == acc) | (GeneRecord.ncbi_gene_id == acc)).first()
        if row is None and data_type == "gene":
            row = query.filter(GeneRecord.symbol == symbol, GeneRecord.organism == organism).first()

        # Disambiguate if (symbol, organism) collides with an existing row under uq_gene_symbol_organism
        existing_collision = query.filter(
            GeneRecord.symbol == symbol,
            GeneRecord.organism == organism,
            GeneRecord.id != (row.id if row else None),
        ).first()

        if existing_collision:
            dist_id = acc or ncbi_gene_id
            if dist_id and dist_id != symbol:
                symbol = f"{symbol} ({dist_id})"
                if query.filter(
                    GeneRecord.symbol == symbol,
                    GeneRecord.organism == organism,
                    GeneRecord.id != (row.id if row else None),
                ).first():
                    symbol = dist_id

        if row is None:
            row = GeneRecord(symbol=symbol, organism=organism)
            self.db.add(row)

        row.symbol = symbol
        row.name = item.get("name") or item.get("description") or ""
        row.description = item.get("description") or item.get("summary") or ""
        row.organism = organism
        row.ncbi_gene_id = ncbi_gene_id
        resolved_assembly = extract_genome_assembly(item)
        row.genome_assembly = resolved_assembly or clean_assembly_value(row.genome_assembly)
        raw_taxid = item.get("taxid") or item.get("taxonomy_id")
        row.taxid = int(raw_taxid) if raw_taxid and str(raw_taxid).isdigit() else row.taxid
        row.accession_version = resolved_acc_ver or row.accession_version
        row.source = source
        row.payload = item
        return row

    def to_dict(self, row: GeneRecord) -> dict[str, Any]:
        payload = row.payload or {}
        resolved_acc_ver = row.accession_version
        if not resolved_acc_ver or "." not in str(resolved_acc_ver):
            payload_acc_ver = extract_accession_version(payload)
            if payload_acc_ver:
                resolved_acc_ver = payload_acc_ver

        merged_for_asm = {
            **payload,
            "organism": row.organism or payload.get("organism"),
            "taxid": row.taxid or payload.get("taxid"),
            "genome_assembly": clean_assembly_value(row.genome_assembly) or payload.get("genome_assembly"),
        }
        resolved_assembly = extract_genome_assembly(merged_for_asm)

        data = {
            "id": row.id,
            "gene_id": row.ncbi_gene_id or str(row.id),
            "symbol": row.symbol,
            "name": row.name,
            "description": row.description,
            "organism": row.organism,
            "genome_assembly": resolved_assembly,
            "assembly": resolved_assembly,
            "taxid": row.taxid,
            "accession_version": resolved_acc_ver,
            "source": row.source,
        }
        data.update({key: value for key, value in payload.items() if key not in data or not data[key]})
        if resolved_acc_ver:
            data["accession_version"] = resolved_acc_ver
        if resolved_assembly:
            data["genome_assembly"] = resolved_assembly
            data["assembly"] = resolved_assembly
            if isinstance(data.get("visualization"), dict) and isinstance(data["visualization"].get("location"), dict):
                data["visualization"] = {
                    **data["visualization"],
                    "location": {
                        **data["visualization"]["location"],
                        "assembly": resolved_assembly,
                    },
                }
        elif clean_assembly_value(data.get("assembly")) is None:
            data["assembly"] = None
            data["genome_assembly"] = None
        data["local_id"] = row.id
        data["source"] = row.source
        return data

    def _safe_int(self, value: str) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return -1
