from __future__ import annotations

import pytest

from app.clients.ncbi_client import NCBIClient


@pytest.mark.asyncio
async def test_search_genes_uses_esummary(monkeypatch):
    client = NCBIClient()

    async def fake_get_json(endpoint, params):
        if endpoint == "esearch.fcgi":
            return {"esearchresult": {"idlist": ["1"]}}
        return {
            "result": {
                "1": {
                    "uid": "1",
                    "name": "BRCA1",
                    "description": "BRCA1 DNA repair associated",
                    "summary": "Tumor suppressor gene",
                    "organism": {"scientificname": "Homo sapiens"},
                }
            }
        }

    monkeypatch.setattr(client, "_get_json", fake_get_json)
    result = await client.search_genes("BRCA1")
    assert result[0]["symbol"] == "BRCA1"
    assert result[0]["organism"] == "Homo sapiens"
    assert "Gene result" not in result[0]["name"]


@pytest.mark.asyncio
async def test_search_pubmed_extracts_authors_and_doi(monkeypatch):
    client = NCBIClient()

    async def fake_get_json(endpoint, params):
        if endpoint == "esearch.fcgi":
            return {"esearchresult": {"idlist": ["123"]}}
        return {
            "result": {
                "123": {
                    "uid": "123",
                    "title": "Example paper",
                    "source": "Nature",
                    "pubdate": "2026",
                    "authors": [{"name": "Nguyen A"}, {"name": "Tran B"}],
                    "articleids": [{"idtype": "doi", "value": "10.1000/example"}],
                }
            }
        }

    async def fake_get_text(endpoint, params):
        return """<?xml version="1.0"?>
        <PubmedArticleSet>
          <PubmedArticle>
            <MedlineCitation>
              <PMID>123</PMID>
              <Article>
                <Abstract>
                  <AbstractText>Study of shrimp genome sequencing and annotation.</AbstractText>
                </Abstract>
              </Article>
            </MedlineCitation>
          </PubmedArticle>
        </PubmedArticleSet>"""

    monkeypatch.setattr(client, "_get_json", fake_get_json)
    monkeypatch.setattr(client, "_get_text", fake_get_text)
    result = await client.search_pubmed("shrimp genome")
    assert result[0]["authors"] == ["Nguyen A", "Tran B"]
    assert result[0]["doi"] == "10.1000/example"
    assert result[0]["abstract"] == "Study of shrimp genome sequencing and annotation."


@pytest.mark.asyncio
async def test_fetch_sequence_fasta_uses_text_endpoint(monkeypatch):
    client = NCBIClient()

    async def fake_get_text(endpoint, params):
        assert endpoint == "efetch.fcgi"
        assert params["rettype"] == "fasta"
        return ">x\nATGC"

    monkeypatch.setattr(client, "_get_text", fake_get_text)
    assert await client.fetch_sequence_fasta("NC_1") == ">x\nATGC"


@pytest.mark.asyncio
async def test_ping_returns_true(monkeypatch):
    client = NCBIClient()

    async def fake_get_json(endpoint, params):
        return {"ok": True}

    monkeypatch.setattr(client, "_get_json", fake_get_json)
    assert await client.ping() is True


def test_extract_pubmed_doi_missing_returns_none():
    client = NCBIClient()
    assert client._extract_pubmed_doi({"articleids": []}) is None


@pytest.mark.asyncio
async def test_get_bio_record_by_id_populates_accession_version(monkeypatch):
    client = NCBIClient()

    async def fake_get_json(endpoint, params):
        return {
            "result": {
                "1519245997": {
                    "uid": "1519245997",
                    "caption": "NM_000546",
                    "accessionversion": "NM_000546.6",
                    "title": "Homo sapiens tumor protein p53 (TP53), transcript variant 1, mRNA",
                    "organism": "Homo sapiens",
                    "taxid": 9606,
                    "slen": 4,
                }
            }
        }

    async def fake_get_text(endpoint, params):
        return ">NM_000546.6 TP53\nATGC"

    monkeypatch.setattr(client, "_get_json", fake_get_json)
    monkeypatch.setattr(client, "_get_text", fake_get_text)

    record = await client.get_bio_record_by_id("1519245997")
    assert record is not None
    assert record["accession_version"] == "NM_000546.6"
    assert record["genomic_accession"] == "NM_000546.6"
    assert record["taxid"] == 9606


@pytest.mark.asyncio
async def test_get_gene_by_id_populates_accession_version(monkeypatch):
    client = NCBIClient()

    async def fake_get_json(endpoint, params):
        return {
            "result": {
                "7157": {
                    "uid": "7157",
                    "name": "TP53",
                    "description": "tumor protein p53",
                    "summary": "This gene encodes a tumor suppressor protein.",
                    "organism": {"scientificname": "Homo sapiens", "taxid": 9606},
                    "chromosome": "17",
                    "locationhist": [
                        {
                            "annotationrelease": "RS_2026_11",
                            "assemblyaccver": "GCF_000001405.40",
                            "chraccver": "NC_000017.11",
                        }
                    ],
                    "genomicinfo": [
                        {"chraccver": "NC_000017.11", "chrstart": 7668420, "chrstop": 7687489}
                    ],
                }
            }
        }

    monkeypatch.setattr(client, "_get_json", fake_get_json)
    gene = await client.get_gene_by_id("7157")
    assert gene is not None
    assert gene["accession_version"] == "NC_000017.11"
    assert gene["genomic_accession"] == "NC_000017.11"
    assert gene["assembly"] == "GRCh38.p14"
    assert gene["genome_assembly"] == "GRCh38.p14"
    assert gene["taxid"] == 9606


def test_normalize_bio_summary_populates_accession_version():
    client = NCBIClient()
    nuc = client._normalize_bio_summary(
        "nucleotide",
        "nuccore",
        "1519245997",
        {
            "uid": "1519245997",
            "caption": "NM_000546",
            "accessionversion": "NM_000546.6",
            "title": "Homo sapiens tumor protein p53 (TP53), transcript variant 1, mRNA",
            "organism": "Homo sapiens",
        },
    )
    assert nuc["accession_version"] == "NM_000546.6"

    prot = client._normalize_bio_summary(
        "protein",
        "protein",
        "12345",
        {
            "uid": "12345",
            "caption": "NP_000537",
            "accessionversion": "NP_000537.3",
            "title": "cellular tumor antigen p53 isoform a [Homo sapiens]",
            "organism": "Homo sapiens",
        },
    )
    assert prot["accession_version"] == "NP_000537.3"
