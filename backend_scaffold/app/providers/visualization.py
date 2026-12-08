from __future__ import annotations

from typing import Any

from app.utils.assembly import extract_genome_assembly


_PROTEIN_ONLY_CHARS = frozenset("EFILPQXZ")


def clean_sequence(sequence: str | None) -> str:
    if not sequence:
        return ""
    lines = [ln for ln in str(sequence).splitlines() if not ln.strip().startswith(">")]
    return "".join(ch for ch in "".join(lines).upper() if ch.isalpha())


def is_likely_protein(sequence: str | None, record: dict[str, Any] | None = None) -> bool:
    if record:
        dt = str(record.get("data_type") or record.get("sequence_type") or "").lower()
        src = str(record.get("source") or record.get("database") or "").lower()
        if "protein" in dt or "uniprot" in src:
            return True
    seq = clean_sequence(sequence)
    if not seq:
        return False
    return any(ch in _PROTEIN_ONLY_CHARS for ch in seq)


def sequence_stats(sequence: str | None) -> dict[str, Any]:
    seq = clean_sequence(sequence)
    counts = {base: seq.count(base) for base in ["A", "T", "G", "C", "U", "N"]}
    length = len(seq)
    gc = counts["G"] + counts["C"]
    at = counts["A"] + counts["T"] + counts["U"]
    return {
        "sequence_length": length,
        "base_counts": counts,
        "gc_content": round((gc / length) * 100, 2) if length else 0,
        "at_content": round((at / length) * 100, 2) if length else 0,
    }


def wrap_fasta(header: str, sequence: str | None, line_width: int = 70) -> str:
    seq = clean_sequence(sequence)
    if not seq:
        return ""
    lines = [f">{header}"]
    lines.extend(seq[index : index + line_width] for index in range(0, len(seq), line_width))
    return "\n".join(lines)


def build_gene_visualization(record: dict[str, Any]) -> dict[str, Any]:
    sequence = clean_sequence(record.get("sequence"))
    protein_mode = is_likely_protein(sequence, record)
    stats = (
        {"sequence_length": len(sequence), "base_counts": {}, "gc_content": None, "at_content": None}
        if protein_mode
        else sequence_stats(sequence)
    )
    existing_len = _safe_int(record.get("sequence_length"))
    if record.get("sequence_preview") and existing_len and existing_len > (stats.get("sequence_length") or 0):
        stats["analyzed_length"] = stats["sequence_length"]
        stats["sequence_length"] = existing_len

    start = _safe_int(record.get("start"))
    end = _safe_int(record.get("end"))
    if start is not None and end is not None and start > end:
        start, end = end, start
    chromosome = record.get("chromosome") or record.get("seq_region_name") or "Unknown"
    transcripts = record.get("transcripts") if isinstance(record.get("transcripts"), list) else []
    protein = record.get("protein") if isinstance(record.get("protein"), dict) else None

    resolved_assembly = extract_genome_assembly(record)

    return {
        "location": {
            "chromosome": chromosome,
            "start": start,
            "end": end,
            "strand": record.get("strand"),
            "assembly": resolved_assembly,
            # NC_/NW_/NZ_ or INSDC accession for IGV.js — may be None for non-NCBI records
            "genomic_accession": record.get("genomic_accession") or None,
        },
        "sequence_composition": stats,
        "transcripts": transcripts,
        "protein": protein,
    }


def enrich_with_sequence_fields(record: dict[str, Any], *, sequence_type: str = "genomic") -> dict[str, Any]:
    # Ensure start <= end on the record itself
    start = _safe_int(record.get("start"))
    end = _safe_int(record.get("end"))
    if start is not None and end is not None and start > end:
        record["start"], record["end"] = end, start

    resolved_assembly = extract_genome_assembly(record)
    if resolved_assembly:
        record["assembly"] = resolved_assembly
        record["genome_assembly"] = resolved_assembly

    sequence = clean_sequence(record.get("sequence") or record.get("fasta"))
    if sequence:
        protein_mode = is_likely_protein(sequence, record)
        existing_len = _safe_int(record.get("sequence_length"))
        record.setdefault("sequence_type", "protein" if protein_mode else sequence_type)
        record["sequence"] = sequence
        if record.get("sequence_preview") and existing_len and existing_len > len(sequence):
            record["sequence_length"] = existing_len
        else:
            record["sequence_length"] = len(sequence)

        if not protein_mode:
            stats = sequence_stats(sequence)
            record["base_counts"] = stats["base_counts"]
            record["gc_content"] = stats["gc_content"]
            record["at_content"] = stats["at_content"]
        header = f"{record.get('gene_id') or record.get('id') or 'sequence'} {record.get('symbol') or ''} {record.get('organism') or ''}".strip()
        record["fasta"] = record.get("fasta") or wrap_fasta(header, sequence)
    record["visualization"] = build_gene_visualization(record)
    return record


def _safe_int(value: Any) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(value)
    except (TypeError, ValueError):
        return None
