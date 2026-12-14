"""
test_research_features.py — Automated verification for Phase 2, 3, and 4 upgrades:
  - Export routes: FASTA, GenBank (.gb), BED, JSON, Search CSV
  - Citation routes: BibTeX, RIS
  - BLAST HSP alignment parsing
  - Database FAIR provenance columns & metadata
"""
from __future__ import annotations

import pytest
from app.api.routes.export import (
    export_bibtex,
    export_gene_bed,
    export_gene_fasta,
    export_gene_genbank,
    export_gene_json,
    export_ris,
    export_search_csv,
)
from app.clients.blast_client import BlastClient
from app.db.models import GeneRecord, SequenceRecord
from app.repositories.gene_repository import GeneRepository
from app.services.gene_service import GeneService


@pytest.fixture
def sample_gene(db_session):
    repo = GeneRepository(db_session)
    item = {
        "symbol": "BRCA1",
        "name": "BRCA1 DNA repair associated",
        "description": "Breast cancer 1 susceptibility protein",
        "organism": "Homo sapiens",
        "gene_id": "672",
        "chromosome": "17",
        "start": 43044295,
        "end": 43125483,
        "strand": "-",
        "sequence": "ATGGATTTATCTGCTCTTCGCGTTGAAGAAGTACAAAATGTCATTAATGCTATGCAGAAAATCTTAGAGTGTCCCATCTGTCTGGAGTTGATCAAGGAACCTGTCTCCACAAAGTGTGACCACATATTTTGCAAATTTTGCATGCTGAAACTTCTCAACCAGAAGAAAGGGCCTTCACAGTGTCCTTTATGTAAGAATGATATAACCAAAAGG",
        "genome_assembly": "GRCh38.p14",
        "taxid": 9606,
        "accession_version": "NC_000017.11",
    }
    repo.upsert(item, source="ncbi")
    db_session.commit()
    return item


# ── Phase 2: Export Endpoints ─────────────────────────────────────────────────

def test_export_gene_fasta(db_session, sample_gene):
    resp = export_gene_fasta("672", db=db_session)
    assert resp.status_code == 200
    content = resp.body.decode("utf-8")
    assert content.startswith(">BRCA1 |")
    assert "Homo sapiens" in content
    assert "ATGGATTTATCTGCTCTTCGCGTTGAAGAAGTA" in content
    assert 'attachment; filename="BRCA1_672.fasta"' in resp.headers["Content-Disposition"]


def test_export_gene_json(db_session, sample_gene):
    resp = export_gene_json("672", db=db_session)
    assert resp.status_code == 200
    content = resp.body.decode("utf-8")
    assert '"symbol": "BRCA1"' in content
    assert '"organism": "Homo sapiens"' in content
    assert 'attachment; filename="BRCA1_672.json"' in resp.headers["Content-Disposition"]


def test_export_gene_genbank(db_session, sample_gene):
    resp = export_gene_genbank("672", db=db_session)
    assert resp.status_code == 200
    content = resp.body.decode("utf-8")
    assert "LOCUS       BRCA1" in content
    assert "DEFINITION  BRCA1 DNA repair associated." in content
    assert "SOURCE      Homo sapiens" in content
    assert "FEATURES             Location/Qualifiers" in content
    assert "/gene=\"BRCA1\"" in content
    assert "ORIGIN" in content
    assert "//" in content
    assert 'attachment; filename="BRCA1_672.gb"' in resp.headers["Content-Disposition"]


def test_export_gene_bed(db_session, sample_gene):
    resp = export_gene_bed("672", db=db_session)
    assert resp.status_code == 200
    content = resp.body.decode("utf-8")
    assert "track name=\"BRCA1\"" in content
    assert "chr17" in content
    assert "43044294" in content  # 0-based start
    assert 'attachment; filename="BRCA1_672.bed"' in resp.headers["Content-Disposition"]


def test_export_search_csv(db_session, sample_gene):
    resp = export_search_csv("BRCA1", db=db_session)
    assert resp.status_code == 200
    content = resp.body.decode("utf-8")
    assert "gene_id,symbol,name,organism,chromosome,start,end,source" in content
    assert "BRCA1" in content
    assert "Homo sapiens" in content


def test_export_search_csv_vietnamese_query(db_session):
    resp = export_search_csv("ung thư vú", db=db_session)
    assert resp.status_code == 200
    cd = resp.headers["Content-Disposition"]
    assert "filename*=UTF-8''" in cd
    assert "ung_th__v_" in cd


def test_export_bibtex():
    resp = export_bibtex(
        pmid="38123456",
        title="Comprehensive CRISPR Screen in Cancer Cells",
        authors="Doudna J, Charpentier E",
        journal="Science",
        year="2024",
        doi="10.1126/science.12345",
    )
    assert resp.status_code == 200
    content = resp.body.decode("utf-8")
    assert "@article{Doudna2024_38123456" in content
    assert "title     = {Comprehensive CRISPR Screen in Cancer Cells}" in content
    assert "pmid      = {38123456}" in content


def test_export_bibtex_escaping_special_chars():
    resp = export_bibtex(
        pmid="12345",
        title="Study of {p53} & BRCA1: 100% efficiency in $cells$ #1 _novel_",
        authors="Smith J",
        journal="Nature & Genetics",
        year="2023",
        doi="10.1038/test",
    )
    assert resp.status_code == 200
    content = resp.body.decode("utf-8")
    assert r"\{p53\}" in content
    assert r"\&" in content
    assert r"\%" in content
    assert r"\$" in content
    assert r"\#" in content
    assert r"\_" in content


def test_export_ris():
    resp = export_ris(
        pmid="38123456",
        title="Comprehensive CRISPR Screen in Cancer Cells",
        authors="Doudna J, Charpentier E",
        journal="Science",
        year="2024",
        doi="10.1126/science.12345",
        abstract="We performed genome-scale CRISPR screens to identify novel cancer dependencies.",
    )
    assert resp.status_code == 200
    content = resp.body.decode("utf-8")
    assert "TY  - JOUR" in content
    assert "TI  - Comprehensive CRISPR Screen in Cancer Cells" in content
    assert "AU  - Doudna J" in content
    assert "AU  - Charpentier E" in content
    assert "AN  - PMID:38123456" in content
    assert "AB  - We performed genome-scale CRISPR screens" in content
    assert "ER  -" in content


# ── Phase 3: BLAST Alignment Extraction ───────────────────────────────────────

def test_parse_ebi_hits_with_alignment():
    client = BlastClient()
    mock_hits = [
        {
            "hit_acc": "P04637",
            "hit_desc": "Cellular tumor antigen p53",
            "hit_hsps": [
                {
                    "hsp_expect": "1e-50",
                    "hsp_identity": 98.5,
                    "hsp_align_len": 200,
                    "hsp_bits": 412.5,
                    "hsp_gaps": 2,
                    "hsp_query_from": 1,
                    "hsp_query_to": 200,
                    "hsp_hit_from": 1,
                    "hsp_hit_to": 200,
                    "hsp_qseq": "MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDIEQWFTEDPGP",
                    "hsp_mseq": "MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDIEQWFTEDPGP",
                    "hsp_hseq": "MEEPQSDPSVEPPLSQETFSDLWKLLPENNVLSPLPSQAMDDLMLSPDDIEQWFTEDPGP",
                }
            ],
        }
    ]
    parsed = client._parse_ebi_hits(mock_hits, query_len=200)
    assert len(parsed) == 1
    hit = parsed[0]
    assert hit["accession"] == "P04637"
    assert hit["bit_score"] == 412.5
    assert hit["gaps"] == 2
    assert hit["query_seq"].startswith("MEEPQ")
    assert hit["match_seq"].startswith("MEEPQ")
    assert hit["subject_seq"].startswith("MEEPQ")
    assert hit["query_from"] == 1
    assert hit["query_to"] == 200


def test_parse_uniprot_tsv_with_alignment():
    client = BlastClient()
    tsv = """Entry\tProtein names\tIdentity %\tAlignment length\tMismatches\tGap openings\tQuery start\tQuery end\tSubject start\tSubject end\tE-value\tBit score
P04637\tCellular tumor antigen p53\t100.0\t393\t0\t0\t1\t393\t1\t393\t0.0\t815
"""
    parsed = client._parse_uniprot_tsv(tsv, query_len=393)
    assert len(parsed) == 1
    hit = parsed[0]
    assert hit["accession"] == "P04637"
    assert hit["bit_score"] == 815.0
    assert hit["gaps"] == 0
    assert hit["query_from"] == 1
    assert hit["query_to"] == 393
    assert hit["hit_from"] == 1
    assert hit["hit_to"] == 393


# ── Phase 4: Provenance & FAIR Metadata ───────────────────────────────────────

def test_db_models_fair_provenance_columns(db_session, sample_gene):
    repo = GeneRepository(db_session)
    record = repo.get_by_gene_id("672")
    assert record["genome_assembly"] == "GRCh38.p14"
    assert record["taxid"] == 9606
    assert record["accession_version"] == "NC_000017.11"


def test_gene_repo_extracts_accession_version_from_legacy_raw_payloads(db_session):
    repo = GeneRepository(db_session)

    # Legacy NCBI nuccore payload where accession_version column was None
    repo.upsert(
        {
            "gene_id": "1519245997",
            "symbol": "NM_000546",
            "name": "Homo sapiens TP53 mRNA",
            "organism": "Homo sapiens",
            "data_type": "nucleotide",
            "raw": {"uid": "1519245997", "caption": "NM_000546", "accessionversion": "NM_000546.6"},
        },
        source="ncbi",
    )
    # Ensembl payload with id + version
    repo.upsert(
        {
            "gene_id": "ENSG00000141510",
            "symbol": "TP53",
            "name": "TP53",
            "organism": "homo_sapiens",
            "data_type": "gene",
            "raw": {"id": "ENSG00000141510", "version": 18},
        },
        source="ensembl",
    )
    # UniProt payload with primaryAccession + entryAudit.sequenceVersion
    repo.upsert(
        {
            "gene_id": "P04637",
            "symbol": "TP53_UP",
            "name": "Cellular tumor antigen p53",
            "organism": "Homo sapiens",
            "data_type": "protein",
            "raw": {"primaryAccession": "P04637", "entryAudit": {"sequenceVersion": 4}},
        },
        source="uniprot",
    )
    db_session.commit()

    nuc = repo.get_by_gene_id("1519245997")
    assert nuc is not None and nuc["accession_version"] == "NM_000546.6"

    ens = repo.get_by_gene_id("ENSG00000141510")
    assert ens is not None and ens["accession_version"] == "ENSG00000141510.18"

    up = repo.get_by_gene_id("P04637")
    assert up is not None and up["accession_version"] == "P04637.4"


@pytest.mark.asyncio
async def test_gene_detail_does_not_overwrite_ncbi_gene_with_nuccore_gi(db_session, monkeypatch):
    repo = GeneRepository(db_session)
    # Simulate an un-enriched NCBI Gene row saved during search_genes("NM_000546.6")
    repo.upsert(
        {
            "gene_id": "7157",
            "symbol": "TP53",
            "name": "tumor protein p53",
            "description": "This gene encodes a tumor suppressor protein.",
            "organism": "Homo sapiens",
            "data_type": "gene",
        },
        source="ncbi",
    )
    db_session.commit()

    service = GeneService(db_session)

    async def fake_get_bio_record_by_id(record_id, **kwargs):
        raise AssertionError(f"get_bio_record_by_id should not be called for NCBI Gene ID {record_id}")

    async def fake_get_gene_by_id(gene_id):
        return {
            "gene_id": "7157",
            "symbol": "TP53",
            "name": "tumor protein p53",
            "description": "tumor protein p53",
            "summary": "This gene encodes a tumor suppressor protein.",
            "organism": "Homo sapiens",
            "taxid": 9606,
            "chromosome": "17",
            "genomic_accession": "NC_000017.11",
            "accession_version": "NC_000017.11",
            "start": 7668421,
            "end": 7687490,
            "aliases": ["P53"],
            "ncbi_url": "https://www.ncbi.nlm.nih.gov/gene/7157",
            "source": "ncbi",
            "data_type": "gene",
        }

    monkeypatch.setattr(service.ncbi_client, "get_bio_record_by_id", fake_get_bio_record_by_id)
    monkeypatch.setattr(service.ncbi_client, "get_gene_by_id", fake_get_gene_by_id)

    detail = await service.get_gene_detail("7157")
    assert detail["data"]["symbol"] == "TP53"
    assert detail["data"]["accession_version"] == "NC_000017.11"
    assert detail["data"]["genomic_accession"] == "NC_000017.11"
    assert detail["data"]["assembly"] == "GRCh38.p14"
    assert detail["data"]["genome_assembly"] == "GRCh38.p14"


@pytest.mark.asyncio
async def test_gene_detail_resolves_bare_assembly_accession_via_ncbi_assembly(db_session, monkeypatch):
    service = GeneService(db_session)

    async def fake_get_gene_by_id(gene_id):
        return {
            "gene_id": "147751665",
            "symbol": "TIGAR",
            "name": "TP53 induced glycolysis regulatory phosphatase",
            "description": "TP53 induced glycolysis regulatory phosphatase",
            "summary": "Regulates glycolysis.",
            "organism": "Lissotriton vulgaris",
            "chromosome": "1_1",
            "genomic_accession": "NC_141685.1",
            "accession_version": "NC_141685.1",
            "assembly": "GCF_964263255.1",
            "genome_assembly": "GCF_964263255.1",
            "source": "ncbi",
            "data_type": "gene",
        }

    async def fake_resolve_assembly_name(*, assembly_acc=None, taxid=None, organism=None):
        assert assembly_acc == "GCF_964263255.1"
        return "aLisVul1.2 (GCF_964263255.1)"

    monkeypatch.setattr(service.ncbi_client, "get_gene_by_id", fake_get_gene_by_id)
    monkeypatch.setattr(service.ncbi_client, "resolve_assembly_name", fake_resolve_assembly_name)

    detail = await service.get_gene_detail("147751665")
    assert detail["data"]["assembly"] == "aLisVul1.2 (GCF_964263255.1)"
    assert detail["data"]["genome_assembly"] == "aLisVul1.2 (GCF_964263255.1)"
    assert detail["data"]["visualization"]["location"]["assembly"] == "aLisVul1.2 (GCF_964263255.1)"


def test_sequence_record_provenance_columns(db_session):
    from app.db.models import SequenceRecord
    seq = SequenceRecord(
        name="test_seq",
        sequence="ATGC",
        sequence_length=4,
        gc_content_percent=50.0,
        at_content_percent=50.0,
        taxid=9606,
        accession_version="NC_000017.11",
    )
    db_session.add(seq)
    db_session.commit()
    db_session.refresh(seq)
    assert seq.taxid == 9606
    assert seq.accession_version == "NC_000017.11"



@pytest.mark.asyncio
async def test_search_service_provenance_metadata(db_session, sample_gene):
    service = GeneService(db_session)
    resp = await service.search_genes("BRCA1", mode="local_only")
    assert resp["success"] is True
    assert "provenance" in resp["meta"]
    prov = resp["meta"]["provenance"]
    assert prov["source_provider"] == "local_db"
    assert prov["is_synthetic"] is False
    assert prov["data_integrity"] == "verified"
    assert "retrieved_at" in prov


# ── Phase 5: BLAST Normalization & Mock Fallback Tests ─────────────────────────

def test_normalize_exp_values():
    from app.clients.blast_client import normalize_exp
    assert normalize_exp(None) == "10"
    assert normalize_exp(10.0) == "10"
    assert normalize_exp("10.0") == "10"
    assert normalize_exp(10) == "10"
    assert normalize_exp(1.0) == "1.0"
    assert normalize_exp(0.001) == "1e-3"
    assert normalize_exp("1e-5") == "1e-5"
    assert normalize_exp(100.0) == "100"


def test_mock_blast_fallback():
    from app.data.mock_blast import get_mock_blast_hits
    kras_seq = "MTEYKLVVVGAGGVGKSALTIQLIQNHFVDEYDPTIEDSYRKQVVIDGETCLLDILDTAGQEEYSAMRDQYMRTGEGFLCVFAINNTKSFEDIHHYREQIKRVKDSEDVPMVLVGNKCDLPSRTVDTKQAQDLARSYGIPFIETSAKTRQGVDDAFYTLVREIRKHKEKMSKDGKKKKKKSKTKCIM"
    hits = get_mock_blast_hits(kras_seq, "protein")
    assert hits is not None
    assert len(hits) >= 3
    assert hits[0]["accession"] == "P01116"
    assert hits[0]["identity_percent"] == 100.0


# ── Phase 6: Gene Visualization & IGV Sequence Enrichment Tests ───────────────

def test_ncbi_extract_gene_location_falls_back_to_locationhist_and_strand():
    from app.clients.ncbi_client import NCBIClient

    client = NCBIClient()
    item = {
        "chromosome": "",
        "genomicinfo": [],
        "locationhist": [
            {
                "chraccver": "NC_000012.12",
                "chrloc": "12",
                "chrstart": 25250928,  # minus strand: chrstart > chrstop
                "chrstop": 25205245,
            }
        ],
    }
    loc = client._extract_gene_location(item)
    assert loc["genomic_accession"] == "NC_000012.12"
    assert loc["chromosome"] == "12"
    assert loc["start"] == 25205246
    assert loc["end"] == 25250929
    assert loc["strand"] == "-"


@pytest.mark.asyncio
async def test_gene_detail_enriches_cached_ncbi_gene_with_sequence_stats(db_session, monkeypatch):
    repo = GeneRepository(db_session)
    repo.upsert(
        {
            "gene_id": "3845",
            "symbol": "KRAS",
            "name": "KRAS proto-oncogene, GTPase",
            "description": "KRAS proto-oncogene",
            "organism": "Homo sapiens",
            "genomic_accession": "NC_000012.12",
            "accession_version": "NC_000012.12",
            "chromosome": "12",
            "start": 25205246,
            "end": 25205265,
            "strand": "-",
            "data_type": "gene",
        },
        source="ncbi",
    )
    db_session.commit()

    service = GeneService(db_session)

    async def fake_fetch_region(accession, *, start=None, end=None, db="nuccore", strand=None):
        assert accession == "NC_000012.12"
        assert start == 25205246
        assert end == 25205265
        assert strand == 2
        return ">NC_000012.12:c25205265-25205246\nATGCGCGCATATGCGCGCAT\n"

    monkeypatch.setattr(service.ncbi_client, "fetch_sequence_fasta_region", fake_fetch_region)
    detail = await service.get_gene_detail("3845")
    data = detail["data"]
    assert data["sequence"] == "ATGCGCGCATATGCGCGCAT"
    assert data["gc_content"] == 60.0
    assert data["base_counts"]["G"] == 6
    assert data["base_counts"]["C"] == 6
    assert data["visualization"]["location"]["genomic_accession"] == "NC_000012.12"


def test_find_local_sequence_ignores_gene_records_on_shared_chromosome(db_session, sample_gene):
    from app.services.sequence_service import SequenceService

    seq_service = SequenceService(db=db_session)
    # sample_gene is BRCA1 (data_type='gene') on NC_000017.11; querying NC_000017.11 for IGV
    # must NOT return BRCA1's partial gene sequence as if it were the entire chromosome 17.
    assert seq_service._find_local_sequence("NC_000017.11") is None


def test_parse_entrezgene_xml_and_feature_table_for_prokaryotic_hsp70():
    from app.clients.ncbi_client import NCBIClient

    client = NCBIClient()
    sample_xml = """<?xml version="1.0"?>
    <Entrezgene-Set>
      <Entrezgene>
        <Entrezgene_locus>
          <Gene-commentary>
            <Gene-commentary_heading>Reference assembly (GCF_036885205.1)</Gene-commentary_heading>
            <Gene-commentary_accession>NZ_JAZFXT010000012</Gene-commentary_accession>
            <Gene-commentary_version>1</Gene-commentary_version>
            <Gene-commentary_seqs>
              <Seq-loc>
                <Seq-loc_int>
                  <Seq-interval>
                    <Seq-interval_from>19546</Seq-interval_from>
                    <Seq-interval_to>20799</Seq-interval_to>
                    <Seq-interval_strand>
                      <Na-strand value="minus"/>
                    </Seq-interval_strand>
                  </Seq-interval>
                </Seq-loc_int>
              </Seq-loc>
            </Gene-commentary_seqs>
          </Gene-commentary>
        </Entrezgene_locus>
      </Entrezgene>
    </Entrezgene-Set>"""
    parsed = client._parse_entrezgene_xml_locus(sample_xml)
    assert parsed["genomic_accession"] == "NZ_JAZFXT010000012.1"
    assert parsed["start"] == 19547
    assert parsed["end"] == 20800
    assert parsed["strand"] == "-"
    assert parsed["assembly"] == "GCF_036885205.1"

    sample_ft = (
        ">Feature ref|NZ_JAZFXT010000012.1|\n"
        "100\t500\tgene\n"
        "\t\t\tlocus_tag\tV3T34_RS00005\n"
        "20800\t19547\tgene\n"
        "\t\t\tlocus_tag\tV3T34_RS05180\n"
        "\t\t\tdb_xref\tGeneID:317907947\n"
    )
    ft_loc = client._parse_feature_table_locus(
        sample_ft,
        gene_id="317907947",
        names=["V3T34_RS05180"],
    )
    assert ft_loc == {"start": 19547, "end": 20800, "strand": "-"}


@pytest.mark.asyncio
async def test_gene_detail_resolves_prokaryotic_hsp70_without_esummary_genomicinfo(db_session, monkeypatch):
    service = GeneService(db_session)

    async def fake_get_gene_by_id(gene_id):
        # Mirrors NCBI esummary for V3T34_RS05180 (gid=317907947): empty genomicinfo & locationhist
        return {
            "gene_id": "317907947",
            "symbol": "V3T34_RS05180",
            "name": "Hsp70 family protein",
            "description": "Hsp70 family protein",
            "summary": "",
            "organism": "Methylobacterium ajmalii",
            "chromosome": "Unknown",
            "genomic_accession": None,
            "accession_version": None,
            "start": None,
            "end": None,
            "strand": None,
            "aliases": ["V3T34_RS05180", "V3T34_05180"],
            "source": "ncbi",
            "data_type": "gene",
        }

    async def fake_get_text(endpoint, params):
        if params.get("db") == "gene" and params.get("retmode") == "xml":
            return """<?xml version="1.0"?>
            <Entrezgene-Set><Entrezgene><Entrezgene_locus><Gene-commentary>
              <Gene-commentary_accession>NZ_JAZFXT010000012</Gene-commentary_accession>
              <Gene-commentary_version>1</Gene-commentary_version>
              <Gene-commentary_seqs><Seq-loc><Seq-loc_int><Seq-interval>
                <Seq-interval_from>19546</Seq-interval_from>
                <Seq-interval_to>19565</Seq-interval_to>
                <Seq-interval_strand><Na-strand value="minus"/></Seq-interval_strand>
              </Seq-interval></Seq-loc_int></Seq-loc></Gene-commentary_seqs>
            </Gene-commentary></Entrezgene_locus></Entrezgene></Entrezgene-Set>"""
        if params.get("db") == "nuccore" and params.get("rettype") == "fasta":
            assert params["id"] == "NZ_JAZFXT010000012.1"
            assert params["seq_start"] == 19547
            assert params["seq_stop"] == 19566
            assert params["strand"] == 2
            return ">NZ_JAZFXT010000012.1:c19566-19547\nATGGCCGGCCATGCGCGCAA\n"
        raise AssertionError(f"Unexpected _get_text call: {endpoint} {params}")

    async def fake_resolve_asm(**kwargs):
        return "ASM3688520v1"

    monkeypatch.setattr(service.ncbi_client, "get_gene_by_id", fake_get_gene_by_id)
    monkeypatch.setattr(service.ncbi_client, "_get_text", fake_get_text)
    monkeypatch.setattr(service.ncbi_client, "resolve_assembly_name", fake_resolve_asm)

    detail = await service.get_gene_detail("317907947")
    data = detail["data"]
    assert data["genomic_accession"] == "NZ_JAZFXT010000012.1"
    assert data["start"] == 19547
    assert data["end"] == 19566
    assert data["strand"] == "-"
    assert data["sequence"] == "ATGGCCGGCCATGCGCGCAA"
    assert data["gc_content"] == 70.0
    assert data["visualization"]["location"]["genomic_accession"] == "NZ_JAZFXT010000012.1"


@pytest.mark.asyncio
async def test_bvbrc_detail_routing_and_distinct_refseq_feature_ids(db_session, monkeypatch):
    from app.providers.visualization import enrich_with_sequence_fields

    service = GeneService(db_session)
    fid_1 = "RefSeq.562.135137.CP135221.CDS.3590228.3592144.fwd"
    fid_2 = "PATRIC.83332.12.NC_000962.CDS.1.1524.fwd"

    async def fake_bvbrc_detail(feature_id, existing=None):
        seq = "ATGCGCGCAT" if feature_id == fid_1 else "ATAAAATTTT"
        return enrich_with_sequence_fields(
            {
                "id": feature_id,
                "gene_id": feature_id,
                "external_id": feature_id,
                "symbol": "dnaK" if feature_id == fid_1 else "dnaA",
                "name": "Chaperone protein DnaK",
                "description": "Chaperone protein DnaK",
                "organism": "Escherichia coli",
                "genomic_accession": "CP135221" if feature_id == fid_1 else "NC_000962",
                "start": 3590228 if feature_id == fid_1 else 1,
                "end": 3592144 if feature_id == fid_1 else 1524,
                "strand": "+",
                "sequence": seq,
                "source": "bvbrc",
                "database": "bv-brc",
                "data_type": "gene",
            }
        )

    monkeypatch.setattr(service.bvbrc_provider, "get_detail", fake_bvbrc_detail)

    res1 = await service.get_gene_detail(fid_1)
    res2 = await service.get_gene_detail(fid_2)

    assert res1["data"]["gene_id"] == fid_1
    assert res1["data"]["symbol"] == "dnaK"
    assert res1["data"]["gc_content"] == 60.0

    assert res2["data"]["gene_id"] == fid_2
    assert res2["data"]["symbol"] == "dnaA"
    assert res2["data"]["gc_content"] == 0.0
