from __future__ import annotations

import re
from typing import Any

_INVALID_ASSEMBLY_VALUES = {
    "",
    "unknown",
    "không rõ",
    "khong ro",
    "none",
    "null",
    "n/a",
    "na",
    "-",
    "—",
}

ASSEMBLY_ACCESSION_MAP: dict[str, str] = {
    "GCF_000001405.40": "GRCh38.p14",
    "GCF_000001405.39": "GRCh38.p13",
    "GCF_000001405.38": "GRCh38.p12",
    "GCF_000001405.26": "GRCh38",
    "GCF_000001405.25": "GRCh37.p13",
    "GCA_000001405.29": "GRCh38.p14",
    "GCF_009914755.1": "T2T-CHM13v2.0",
    "GCA_009914755.4": "T2T-CHM13v2.0",
    "GCF_000001635.27": "GRCm39",
    "GCF_000001635.26": "GRCm38.p6",
    "GCF_036323735.1": "GRCr8",
    "GCF_015227675.2": "mRatBN7.2",
    "GCF_000002035.6": "GRCz11",
    "GCF_002263795.3": "ARS-UCD2.0",
    "GCF_002263795.2": "ARS-UCD1.3",
    "GCF_002263795.1": "ARS-UCD1.2",
    "GCF_000003025.6": "Sscrofa11.1",
    "GCF_016699485.2": "GRCg7b",
    "GCF_000002315.6": "GRCg6a",
    "GCF_011100685.1": "UU_Cfam_GSD_1.0",
    "GCF_000002285.5": "Dog10K_Boxer_Tasha",
    "GCF_018350175.1": "F.catus_Fca126_mat1.0",
    "GCF_000001215.4": "BDGP6.46",
    "GCF_000002985.6": "WBcel235",
    "GCF_000146045.2": "R64",
    "GCF_000001735.4": "TAIR10.1",
    "GCF_001433935.1": "IRGSP-1.0",
    "GCF_902167145.1": "Zm-B73-REFERENCE-NAM-5.0",
    "GCF_000005845.2": "ASM584v2",
    "GCF_009858895.2": "ASM985889v3",
}

ASSEMBLY_PREFIX_MAP: dict[str, str] = {
    "GCF_000001405": "GRCh38.p14",
    "GCA_000001405": "GRCh38.p14",
    "GCF_000001305": "GRCh38.p14",
    "GCF_009914755": "T2T-CHM13v2.0",
    "GCF_000001635": "GRCm39",
    "GCF_036323735": "GRCr8",
    "GCF_015227675": "mRatBN7.2",
    "GCF_000002035": "GRCz11",
    "GCF_002263795": "ARS-UCD2.0",
    "GCF_000003025": "Sscrofa11.1",
    "GCF_016699485": "GRCg7b",
    "GCF_000001215": "BDGP6.46",
    "GCF_000002985": "WBcel235",
    "GCF_000146045": "R64",
    "GCF_000001735": "TAIR10.1",
    "GCF_000005845": "ASM584v2",
    "GCF_009858895": "ASM985889v3",
}

TAXID_REFERENCE_ASSEMBLY: dict[int, str] = {
    9606: "GRCh38.p14",
    10090: "GRCm39",
    10116: "GRCr8",
    7955: "GRCz11",
    9913: "ARS-UCD2.0",
    9823: "Sscrofa11.1",
    9031: "GRCg7b",
    9103: "Turkey_5.1",
    9615: "UU_Cfam_GSD_1.0",
    9685: "F.catus_Fca126_mat1.0",
    7227: "BDGP6.46",
    6239: "WBcel235",
    4932: "R64",
    559292: "R64",
    3702: "TAIR10.1",
    4530: "IRGSP-1.0",
    4577: "Zm-B73-REFERENCE-NAM-5.0",
    3847: "Glycine_max_v4.0",
    4565: "IWGSC CS RefSeq v2.1",
    562: "ASM584v2",
    511145: "ASM584v2",
    2697049: "ASM985889v3",
    9598: "NHGRI_mPanTro3-v2.0_pri",
    9544: "Mmul_10",
    9940: "ARS-UI_Ramb_v3.0",
    9796: "EquCab3.0",
    9986: "UM_NZW_1.0",
    8364: "UCB_Xtro_10.0",
    44689: "dicty_2.7",
}

ORGANISM_REFERENCE_ASSEMBLY: dict[str, str] = {
    "homo sapiens": "GRCh38.p14",
    "human": "GRCh38.p14",
    "mus musculus": "GRCm39",
    "mouse": "GRCm39",
    "rattus norvegicus": "GRCr8",
    "rat": "GRCr8",
    "danio rerio": "GRCz11",
    "zebrafish": "GRCz11",
    "bos taurus": "ARS-UCD2.0",
    "sus scrofa": "Sscrofa11.1",
    "gallus gallus": "GRCg7b",
    "meleagris gallopavo": "Turkey_5.1",
    "canis lupus familiaris": "UU_Cfam_GSD_1.0",
    "felis catus": "F.catus_Fca126_mat1.0",
    "drosophila melanogaster": "BDGP6.46",
    "caenorhabditis elegans": "WBcel235",
    "saccharomyces cerevisiae": "R64",
    "arabidopsis thaliana": "TAIR10.1",
    "oryza sativa": "IRGSP-1.0",
    "zea mays": "Zm-B73-REFERENCE-NAM-5.0",
    "glycine max": "Glycine_max_v4.0",
    "triticum aestivum": "IWGSC CS RefSeq v2.1",
    "escherichia coli": "ASM584v2",
    "severe acute respiratory syndrome coronavirus 2": "ASM985889v3",
    "sars-cov-2": "ASM985889v3",
    "pan troglodytes": "NHGRI_mPanTro3-v2.0_pri",
    "macaca mulatta": "Mmul_10",
    "ovis aries": "ARS-UI_Ramb_v3.0",
    "equus caballus": "EquCab3.0",
    "oryctolagus cuniculus": "UM_NZW_1.0",
    "xenopus tropicalis": "UCB_Xtro_10.0",
    "dictyostelium discoideum": "dicty_2.7",
}

_TITLE_ASSEMBLY_RE = re.compile(
    r"\b(GRCh\d+(?:\.p\d+)?|GRCm\d+(?:\.p\d+)?|GRCr\d+(?:\.p\d+)?|GRCz\d+(?:\.p\d+)?|"
    r"GRCg\d+[a-z]?|T2T-CHM13v[\d.]+|ARS-UCD[\d.]+|Sscrofa[\d.]+|mRatBN[\d.]+|"
    r"TAIR[\d.]+|IRGSP-[\d.]+|WBcel\d+|BDGP\d+(?:\.\d+)?|ASM\d+v\d+)\b"
)
_BARE_ASM_ACC_RE = re.compile(r"^GC[FA]_\d+(?:\.\d+)?$", re.IGNORECASE)


def clean_assembly_value(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in _INVALID_ASSEMBLY_VALUES:
        return None
    return text


def is_bare_assembly_accession(value: str | None) -> bool:
    cleaned = clean_assembly_value(value)
    return bool(cleaned and _BARE_ASM_ACC_RE.match(cleaned))


def map_assembly_accession(acc: str | None) -> str | None:
    cleaned = clean_assembly_value(acc)
    if not cleaned:
        return None
    upper = cleaned.upper()
    if upper in ASSEMBLY_ACCESSION_MAP:
        return ASSEMBLY_ACCESSION_MAP[upper]
    base = upper.split(".")[0]
    if base in ASSEMBLY_PREFIX_MAP:
        return ASSEMBLY_PREFIX_MAP[base]
    return cleaned


def reference_assembly_for_organism(
    *,
    taxid: Any = None,
    organism: str | None = None,
) -> str | None:
    if taxid is not None and str(taxid).strip().isdigit():
        tid = int(str(taxid).strip())
        if tid in TAXID_REFERENCE_ASSEMBLY:
            return TAXID_REFERENCE_ASSEMBLY[tid]

    if organism:
        norm = str(organism).strip().lower().replace("_", " ")
        if norm in ORGANISM_REFERENCE_ASSEMBLY:
            return ORGANISM_REFERENCE_ASSEMBLY[norm]
        for key, asm in ORGANISM_REFERENCE_ASSEMBLY.items():
            if len(key) > 5 and norm.startswith(key + " "):
                return asm

    return None


def extract_assembly_from_ncbi_gene_item(
    item: dict[str, Any],
    *,
    genomic_accession: str | None = None,
) -> str | None:
    """Extract assembly from an NCBI Gene ESummary item (via locationhist or organism)."""
    loc_hist = item.get("locationhist")
    if isinstance(loc_hist, list) and loc_hist:
        if genomic_accession:
            for entry in loc_hist:
                if isinstance(entry, dict) and entry.get("chraccver") == genomic_accession:
                    asm_acc = clean_assembly_value(entry.get("assemblyaccver"))
                    if asm_acc:
                        return map_assembly_accession(asm_acc)
        for entry in loc_hist:
            if isinstance(entry, dict):
                asm_acc = clean_assembly_value(entry.get("assemblyaccver"))
                if asm_acc:
                    return map_assembly_accession(asm_acc)

    org_obj = item.get("organism") if isinstance(item.get("organism"), dict) else {}
    taxid = org_obj.get("taxid") or item.get("taxid")
    org_name = org_obj.get("scientificname") or org_obj.get("commonname")
    return reference_assembly_for_organism(taxid=taxid, organism=org_name)


def extract_assembly_from_ncbi_bio_item(item: dict[str, Any]) -> str | None:
    """Extract assembly from an NCBI nuccore/protein ESummary item."""
    title = str(item.get("title") or "")
    if title:
        match = _TITLE_ASSEMBLY_RE.search(title)
        if match:
            return match.group(1)

    extra = str(item.get("extra") or "")
    if extra:
        asm_match = re.search(r"ASM:(GC[FA]_\d+(?:\.\d+)?)", extra, re.IGNORECASE)
        if asm_match:
            return map_assembly_accession(asm_match.group(1))

    org = item.get("organism") or item.get("taxname")
    if isinstance(org, dict):
        org = org.get("scientificname") or org.get("commonname")
    return reference_assembly_for_organism(taxid=item.get("taxid"), organism=str(org) if org else None)


def extract_genome_assembly(item: dict[str, Any] | None) -> str | None:
    """Extract the best genome assembly label from a normalized or raw record."""
    if not isinstance(item, dict):
        return None

    for key in ("genome_assembly", "assembly", "assembly_name"):
        val = clean_assembly_value(item.get(key))
        if val:
            return map_assembly_accession(val) if is_bare_assembly_accession(val) else val

    raw = item.get("raw")
    if isinstance(raw, dict):
        ens_asm = clean_assembly_value(raw.get("assembly_name") or raw.get("assembly"))
        if ens_asm:
            return ens_asm

        genomic_acc = clean_assembly_value(item.get("genomic_accession"))
        gene_asm = extract_assembly_from_ncbi_gene_item(raw, genomic_accession=genomic_acc)
        if gene_asm:
            return gene_asm

        bio_asm = extract_assembly_from_ncbi_bio_item(raw)
        if bio_asm:
            return bio_asm

        for bv_key in ("assembly_accession", "genome_id"):
            bv_asm = clean_assembly_value(raw.get(bv_key))
            if bv_asm:
                return map_assembly_accession(bv_asm)

    vis = item.get("visualization")
    if isinstance(vis, dict):
        loc = vis.get("location")
        if isinstance(loc, dict):
            vis_asm = clean_assembly_value(loc.get("assembly"))
            if vis_asm:
                return map_assembly_accession(vis_asm) if is_bare_assembly_accession(vis_asm) else vis_asm

    return reference_assembly_for_organism(
        taxid=item.get("taxid") or item.get("taxonomy_id"),
        organism=item.get("organism"),
    )
