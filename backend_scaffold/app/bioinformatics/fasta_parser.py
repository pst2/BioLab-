from __future__ import annotations

from collections import Counter
from typing import Any

_LARGE_SEQ_THRESHOLD = 200_000

_IUPAC_COMPLEMENT = str.maketrans({
    "A": "T", "T": "A", "G": "C", "C": "G", "N": "N",
    "R": "Y", "Y": "R", "S": "S", "W": "W",
    "K": "M", "M": "K", "B": "V", "V": "B",
    "D": "H", "H": "D", "U": "A",
    "-": "-",
})

_CANONICAL_DNA = frozenset("ATGCN")

_AA_GROUPS: dict[str, set[str]] = {
    "nonpolar": set("GALMIVPFW"),
    "polar": set("STYCNQ"),
    "acidic": set("DE"),
    "basic": set("RHK"),
    "aromatic": set("FWY"),
}


class FastaParser:


    @staticmethod
    def parse(fasta_text: str) -> dict:
        records = FastaParser._split_records(fasta_text)
        if not records:
            return FastaParser._empty_result()
        if len(records) == 1:
            return FastaParser._parse_single(*records[0])
        return {
            "multi_fasta": True,
            "record_count": len(records),
            "records": [FastaParser._parse_single(h, s) for h, s in records],
        }

    @staticmethod
    def parse_multi(fasta_text: str) -> list[dict]:
        records = FastaParser._split_records(fasta_text)
        if not records:
            return [FastaParser._empty_result()]
        return [FastaParser._parse_single(h, s) for h, s in records]

    @staticmethod
    def is_dna_sequence(sequence: str) -> bool:
        if not sequence:
            return False
        return set(sequence).issubset(set("ATGCNURYSWKMBDHV-"))

    @staticmethod
    def is_protein_sequence(sequence: str) -> bool:
        if not sequence:
            return False
        upper = sequence.upper().replace("-", "")
        protein_unique = set("EFILPQXZJOB")
        sample = set(upper[:500])
        return bool(sample & protein_unique)


    @staticmethod
    def analyze_dna(sequence: str) -> dict:
        counts = Counter(sequence)
        return FastaParser._analyze_dna_fast(sequence, counts, len(sequence))

    @staticmethod
    def reverse_complement(sequence: str) -> str:
        return sequence.translate(_IUPAC_COMPLEMENT)[::-1]

    @staticmethod
    def transcribe(sequence: str) -> str:
        return sequence.replace("T", "U")

    @staticmethod
    def build_visualization_data(sequence: str) -> dict:
        counts = Counter(sequence)
        return FastaParser._build_viz_fast(sequence, counts, len(sequence))

    @staticmethod
    def calculate_gc_skew(sequence: str, window_size: int = 1000) -> list[dict]:
        return FastaParser._gc_skew_adaptive(sequence, len(sequence))


    @staticmethod
    def _split_records(fasta_text: str) -> list[tuple[str, str]]:
        lines = [line.strip() for line in fasta_text.splitlines() if line.strip()]
        if not lines:
            return []

        records: list[tuple[str, str]] = []
        current_header = ""
        current_seq_parts: list[str] = []

        for line in lines:
            if line.startswith(">"):
                if current_header or current_seq_parts:
                    records.append((current_header, "".join(current_seq_parts).upper().replace(" ", "")))
                current_header = line
                current_seq_parts = []
            else:
                current_seq_parts.append(line)

        if current_header or current_seq_parts:
            records.append((current_header, "".join(current_seq_parts).upper().replace(" ", "")))

        return records

    @staticmethod
    def _empty_result() -> dict:
        return {
            "header": "",
            "sequence": "",
            "sequence_length": 0,
            "sequence_type": "unknown",
            "is_dna": False,
            "is_protein": False,
            "analysis": None,
            "visualization": None,
        }

    @staticmethod
    def _parse_single(header: str, sequence: str) -> dict:
        is_dna = FastaParser.is_dna_sequence(sequence)
        is_protein = not is_dna and FastaParser.is_protein_sequence(sequence)

        if is_dna:
            counts = Counter(sequence)
            length = len(sequence)
            return {
                "header": header,
                "sequence": sequence,
                "sequence_length": length,
                "sequence_type": "dna",
                "is_dna": True,
                "is_protein": False,
                "analysis": FastaParser._analyze_dna_fast(sequence, counts, length),
                "visualization": FastaParser._build_viz_fast(sequence, counts, length),
            }

        if is_protein:
            return {
                "header": header,
                "sequence": sequence,
                "sequence_length": len(sequence),
                "sequence_type": "protein",
                "is_dna": False,
                "is_protein": True,
                "analysis": FastaParser._analyze_protein(sequence),
                "visualization": FastaParser._build_protein_viz(sequence),
            }

        return {
            "header": header,
            "sequence": sequence,
            "sequence_length": len(sequence),
            "sequence_type": "unknown",
            "is_dna": False,
            "is_protein": False,
            "analysis": None,
            "visualization": None,
        }


    @staticmethod
    def _analyze_dna_fast(sequence: str, counts: Counter, length: int) -> dict:
        gc_count = counts.get("G", 0) + counts.get("C", 0)
        at_count = counts.get("A", 0) + counts.get("T", 0)

        is_large = length > _LARGE_SEQ_THRESHOLD

        return {
            "sequence_length": length,
            "gc_content_percent": round((gc_count / length) * 100, 2) if length else 0.0,
            "at_content_percent": round((at_count / length) * 100, 2) if length else 0.0,
            "base_counts": {base: counts.get(base, 0) for base in ["A", "T", "G", "C", "N", "U"]},
            "degenerate_base_counts": {
                base: counts.get(base, 0)
                for base in ["R", "Y", "S", "W", "K", "M", "B", "D", "H", "V"]
                if counts.get(base, 0) > 0
            },
            "reverse_complement": (
                sequence.translate(_IUPAC_COMPLEMENT)[::-1]
                if not is_large
                else f"[Truncated — sequence is {length:,} bp]"
            ),
            "rna_sequence": (
                sequence.replace("T", "U")
                if not is_large
                else f"[Truncated — sequence is {length:,} bp]"
            ),
        }

    @staticmethod
    def _build_viz_fast(sequence: str, counts: Counter, length: int) -> dict:
        bases = ["A", "T", "G", "C", "N"]
        base_composition = [
            {
                "base": base,
                "count": counts.get(base, 0),
                "percentage": round((counts.get(base, 0) / length) * 100, 2) if length else 0.0,
            }
            for base in bases
        ]
        return {
            "base_composition": base_composition,
            "gc_skew_windows": FastaParser._gc_skew_adaptive(sequence, length),
        }

    @staticmethod
    def _gc_skew_adaptive(sequence: str, length: int) -> list[dict]:
        if length > 500_000:
            window_size = 10_000
        elif length > 100_000:
            window_size = 5_000
        elif length > 10_000:
            window_size = 2_000
        else:
            window_size = 1_000

        result = []
        for start in range(0, length, window_size):
            window = sequence[start : start + window_size]
            g_count = window.count("G")
            c_count = window.count("C")
            denominator = g_count + c_count
            result.append(
                {
                    "start": start,
                    "end": start + len(window),
                    "gc_skew": round((g_count - c_count) / denominator, 4) if denominator else 0.0,
                    "g_count": g_count,
                    "c_count": c_count,
                }
            )
        return result


    @staticmethod
    def _analyze_protein(sequence: str) -> dict[str, Any]:
        clean = sequence.upper().replace("-", "").replace("*", "").replace("X", "")
        length = len(clean)
        if length == 0:
            return {
                "sequence_length": 0,
                "molecular_weight_da": 0.0,
                "theoretical_pi": 0.0,
                "gravy": 0.0,
                "extinction_coefficient_reduced": 0,
                "extinction_coefficient_oxidized": 0,
                "amino_acid_counts": {},
                "amino_acid_groups": {},
            }

        counts = Counter(clean)

        groups: dict[str, dict[str, Any]] = {}
        for group_name, members in _AA_GROUPS.items():
            group_count = sum(counts.get(aa, 0) for aa in members)
            groups[group_name] = {
                "count": group_count,
                "percentage": round((group_count / length) * 100, 2) if length else 0.0,
                "residues": sorted(members),
            }

        try:
            from Bio.SeqUtils.ProtParam import ProteinAnalysis
            analysis = ProteinAnalysis(clean)
            mw = round(analysis.molecular_weight(), 2)
            pi = round(analysis.isoelectric_point(), 2)
            gravy = round(analysis.gravy(), 4)
            ext_reduced, ext_oxidized = analysis.molar_extinction_coefficient()
        except Exception:
            avg_residue_mass = 128.16
            water_mass = 18.015
            mw = round(length * avg_residue_mass - (length - 1) * water_mass, 2)
            pi = 0.0
            gravy = 0.0
            ext_reduced = 0
            ext_oxidized = 0

        return {
            "sequence_length": length,
            "molecular_weight_da": mw,
            "theoretical_pi": pi,
            "gravy": gravy,
            "extinction_coefficient_reduced": ext_reduced,
            "extinction_coefficient_oxidized": ext_oxidized,
            "amino_acid_counts": {aa: counts.get(aa, 0) for aa in sorted(counts.keys())},
            "amino_acid_groups": groups,
        }

    @staticmethod
    def _build_protein_viz(sequence: str) -> dict[str, Any]:
        clean = sequence.upper().replace("-", "").replace("*", "")
        length = len(clean)
        counts = Counter(clean)

        aa_composition = [
            {
                "residue": aa,
                "count": count,
                "percentage": round((count / length) * 100, 2) if length else 0.0,
            }
            for aa, count in counts.most_common(20)
        ]

        property_dist = []
        for group_name, members in _AA_GROUPS.items():
            group_count = sum(counts.get(aa, 0) for aa in members)
            property_dist.append({
                "property": group_name,
                "count": group_count,
                "percentage": round((group_count / length) * 100, 2) if length else 0.0,
            })

        return {
            "amino_acid_composition": aa_composition,
            "property_distribution": property_dist,
        }
