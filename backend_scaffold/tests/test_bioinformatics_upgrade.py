from __future__ import annotations

import pytest

from app.bioinformatics.fasta_parser import FastaParser
from app.schemas.sequence import SequenceAnalyzeRequest
from app.services.sequence_service import SequenceService


def test_multi_fasta_parsing():
    text = ">seq1\nATGCGT\n>seq2\nGCATGC\n>seq3\nTTTAAA"
    result = FastaParser.parse(text)
    assert result["multi_fasta"] is True
    assert result["record_count"] == 3
    assert result["records"][0]["header"] == ">seq1"
    assert result["records"][1]["sequence"] == "GCATGC"
    assert result["records"][2]["sequence_length"] == 6


def test_single_fasta_no_multi_wrapper():
    result = FastaParser.parse(">single\nATGCNN")
    assert "multi_fasta" not in result
    assert result["header"] == ">single"
    assert result["is_dna"] is True


def test_parse_multi_always_returns_list():
    records = FastaParser.parse_multi(">one\nATGC")
    assert isinstance(records, list)
    assert len(records) == 1
    assert records[0]["sequence"] == "ATGC"


def test_fasta_parser_accepts_iupac_bases():
    parsed = FastaParser.parse(">iupac\nATGCRYSWKMBDHVN")
    assert parsed["is_dna"] is True
    assert parsed["analysis"]["sequence_length"] == 15


def test_iupac_reverse_complement():
    rc = FastaParser.reverse_complement("ARYSWKMBDHVN")
    expected = "NBDHVKMWSRYT"
    assert rc == expected


def test_fasta_parser_gap_character():
    parsed = FastaParser.parse(">gapped\nATG-CGT-N")
    assert parsed["is_dna"] is True


def test_fasta_parser_protein_detection():
    parsed = FastaParser.parse(">insulin\nMALWMRLLPLLALLALWGPDPAAAFVNQHLCGSHLVEALYLVCGERGFFYTPKT")
    assert parsed["is_protein"] is True
    assert parsed["is_dna"] is False
    assert parsed["sequence_type"] == "protein"


def test_protein_analysis_metrics():
    parsed = FastaParser.parse(">test_prot\nMKTLLILAVIMACAAFVNQHLCGSHLVEALYLVCGERGFFYTPKT")
    analysis = parsed["analysis"]
    assert analysis is not None
    assert analysis["sequence_length"] > 0
    assert analysis["molecular_weight_da"] > 0
    assert "theoretical_pi" in analysis
    assert "gravy" in analysis
    assert "amino_acid_counts" in analysis
    assert "amino_acid_groups" in analysis
    groups = analysis["amino_acid_groups"]
    assert "nonpolar" in groups
    assert "polar" in groups
    assert "acidic" in groups
    assert "basic" in groups
    assert "aromatic" in groups


def test_protein_visualization_data():
    parsed = FastaParser.parse(">viz_prot\nMEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDIEQ")
    viz = parsed["visualization"]
    assert viz is not None
    assert "amino_acid_composition" in viz
    assert "property_distribution" in viz
    assert len(viz["amino_acid_composition"]) > 0
    assert len(viz["property_distribution"]) > 0


def test_six_frame_orf_finds_reverse_strand():
    seq = "TTATTTCAT"
    service = SequenceService()
    orfs = service._find_orfs(seq, len(seq))
    minus_orfs = [o for o in orfs if o["strand"] == "-"]
    assert len(minus_orfs) > 0
    assert minus_orfs[0]["frame"] < 0


def test_six_frame_orf_alternative_start_codons():
    seq = "GTGAAAAAATAA"
    service = SequenceService()
    orfs = service._find_orfs(seq, len(seq))
    gtg_orfs = [o for o in orfs if o.get("start_codon") == "GTG"]
    assert len(gtg_orfs) > 0


def test_six_frame_orf_forward_strand():
    seq = "ATGAAAGCCTGA"
    service = SequenceService()
    orfs = service._find_orfs(seq, len(seq))
    plus_orfs = [o for o in orfs if o["strand"] == "+"]
    assert len(plus_orfs) > 0
    assert any(o["length"] == 12 for o in plus_orfs)


def test_analyze_protein_via_service():
    service = SequenceService()
    result = service.analyze(SequenceAnalyzeRequest(
        sequence="MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAM",
        save=False,
    ))
    assert result.success is True
    assert result.data["sequence_type"] == "protein"
    assert result.data["molecular_weight_da"] > 0
    assert "theoretical_pi" in result.data
    assert "Protein" in result.message


def test_analyze_dna_still_works():
    service = SequenceService()
    result = service.analyze(SequenceAnalyzeRequest(sequence="ATGCGTAC", save=False))
    assert result.data["sequence_type"] == "dna"
    assert result.data["gc_content_percent"] == 50.0
