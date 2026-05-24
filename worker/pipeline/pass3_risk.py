"""
Pass 3 — Combination risk scoring.
Checks quasi-identifier combinations against population lookup tables.
Flags combinations where estimated subgroup < 20,000.
Produces document-level risk score 0-100.
"""
import csv
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Optional

from worker.pipeline.pass1_regex import AnnotationLayer, Entity  # type: ignore

logger = logging.getLogger(__name__)

GAZETTEER_DIR = os.environ.get("GAZETTEER_DIR", "/gazetteers")
MIN_SUBGROUP_POPULATION = 20_000


@dataclass
class FlaggedCombination:
    quasi_identifiers: list[str]
    estimated_population: int
    entity_spans: list[tuple[int, int]]


@dataclass
class RiskAssessment:
    score: int  # 0-100
    flagged_combinations: list[FlaggedCombination] = field(default_factory=list)
    hitl_tier: str = "1"  # 1=auto, 2=review, 3=senior-review, 4=legal
    rare_icd_flags: list[str] = field(default_factory=list)
    geographic_specificity: str = "low"


# Population lookup cache
_ca_fsa_pop: dict[str, int] = {}
_us_zip_pop: dict[str, int] = {}
_icd_prevalence: dict[str, float] = {}


def _load_population_tables() -> None:
    global _ca_fsa_pop, _us_zip_pop, _icd_prevalence

    if _ca_fsa_pop:
        return  # Already loaded

    fsa_path = os.path.join(GAZETTEER_DIR, "ca_postal_fsa.csv")
    try:
        with open(fsa_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    _ca_fsa_pop[row["fsa"].strip().upper()] = int(row["population"])
                except (KeyError, ValueError):
                    pass
    except FileNotFoundError:
        logger.warning("ca_postal_fsa.csv not found")

    zip_path = os.path.join(GAZETTEER_DIR, "us_zip_population.csv")
    try:
        with open(zip_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    _us_zip_pop[row["zip"].strip()] = int(row["population"])
                except (KeyError, ValueError):
                    pass
    except FileNotFoundError:
        logger.warning("us_zip_population.csv not found")

    icd_path = os.path.join(GAZETTEER_DIR, "icd10_prevalence.csv")
    try:
        with open(icd_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    _icd_prevalence[row["icd10_code"].strip()] = float(row["prevalence_per_100k"])
                except (KeyError, ValueError):
                    pass
    except FileNotFoundError:
        logger.warning("icd10_prevalence.csv not found")


def _extract_geographic_population(entities: list[Entity], text: str) -> tuple[Optional[int], str]:
    """
    Look up population for any retained geographic quasi-identifiers.
    Returns (population, specificity_level).
    specificity_level: 'city', 'fsa', 'postal', 'state', 'country', 'low'
    """
    _load_population_tables()

    for ent in entities:
        matched = ent.matched_text.strip().upper()
        # Canadian FSA (3-char postal prefix)
        if ent.entity_type in ("POSTAL_CODE_CA",):
            fsa = matched[:3]
            pop = _ca_fsa_pop.get(fsa)
            if pop:
                return pop, "fsa"
            return 500_000, "postal"  # conservative default
        # US ZIP
        if ent.entity_type == "ZIP_CODE_US":
            pop = _us_zip_pop.get(matched[:5])
            if pop:
                return pop, "city"
            return 50_000, "zip"
        # Location entity from NLP
        if ent.entity_type == "LOCATION":
            return 100_000, "city"

    return None, "low"


def _extract_age_bin(entities: list[Entity], text: str) -> Optional[str]:
    for ent in entities:
        if ent.entity_type == "AGE":
            m = re.search(r"(\d+)", ent.matched_text)
            if m:
                age = int(m.group(1))
                if age < 5:
                    return "0-4"
                elif age < 18:
                    return "5-17"
                elif age < 30:
                    return "18-29"
                elif age < 45:
                    return "30-44"
                elif age < 65:
                    return "45-64"
                else:
                    return "65+"
    return None


def _extract_diagnosis_entities(entities: list[Entity], text: str) -> list[str]:
    """Find ICD-10-like codes in the entity matches."""
    icd_pattern = re.compile(r"\b[A-Z]\d{2}(?:\.\d{1,3})?\b")
    found = []
    for ent in entities:
        for m in icd_pattern.finditer(ent.matched_text):
            found.append(m.group(0).upper())
    # Also scan full text for ICD codes not caught as entities
    for m in icd_pattern.finditer(text):
        code = m.group(0).upper()
        if code not in found:
            found.append(code)
    return found


def _icd_is_rare(code: str) -> bool:
    _load_population_tables()
    prev = _icd_prevalence.get(code)
    if prev is None:
        return False
    return prev < 10.0  # <10 per 100k → rare


def run_pass3(
    text: str,
    pass1_layer: AnnotationLayer,
    pass2_layer: AnnotationLayer,
) -> tuple[RiskAssessment, list[Entity]]:
    """
    Compute risk score and return (RiskAssessment, additional_entities_to_redact).
    """
    _load_population_tables()

    all_entities = pass1_layer.entities + pass2_layer.entities

    geo_pop, geo_specificity = _extract_geographic_population(all_entities, text)
    age_bin = _extract_age_bin(all_entities, text)
    icd_codes = _extract_diagnosis_entities(all_entities, text)

    flagged_combinations: list[FlaggedCombination] = []
    additional_entities: list[Entity] = []
    rare_icds: list[str] = []
    score = 0

    # Geographic specificity adds to score
    geo_score_map = {"fsa": 20, "postal": 15, "city": 25, "zip": 20, "state": 5, "low": 0}
    score += geo_score_map.get(geo_specificity, 0)

    # Check age × geography combination
    if age_bin and geo_pop is not None:
        # Rough estimate: age bin covers ~1/6 of population
        age_fraction = {
            "0-4": 0.06, "5-17": 0.16, "18-29": 0.16,
            "30-44": 0.20, "45-64": 0.26, "65+": 0.16,
        }.get(age_bin, 0.15)
        estimated_subgroup = int(geo_pop * age_fraction)

        if estimated_subgroup < MIN_SUBGROUP_POPULATION:
            # Flag — mark geographic entities for additional redaction
            geo_ents = [
                e for e in all_entities
                if e.entity_type in ("POSTAL_CODE_CA", "ZIP_CODE_US", "LOCATION", "STREET_ADDRESS")
            ]
            flagged_combinations.append(
                FlaggedCombination(
                    quasi_identifiers=[f"age_bin:{age_bin}", f"geo:{geo_specificity}"],
                    estimated_population=estimated_subgroup,
                    entity_spans=[(e.span_start, e.span_end) for e in geo_ents],
                )
            )
            additional_entities.extend(geo_ents)
            score += 30

    # ICD code rarity
    for code in icd_codes:
        if _icd_is_rare(code):
            rare_icds.append(code)
            score += 15

    # Rare diagnosis × geography combination
    if rare_icds and geo_pop is not None and geo_pop < 1_000_000:
        prev = _icd_prevalence.get(rare_icds[0], 1.0)
        estimated_rare_geo = int(geo_pop * prev / 100_000)
        if estimated_rare_geo < MIN_SUBGROUP_POPULATION:
            flagged_combinations.append(
                FlaggedCombination(
                    quasi_identifiers=[f"icd:{rare_icds[0]}", f"geo:{geo_specificity}"],
                    estimated_population=max(estimated_rare_geo, 1),
                    entity_spans=[],
                )
            )
            score += 25

    # Rare specialty context from pass2
    rare_specialty_ents = [
        e for e in pass2_layer.entities if "_RARE_SPECIALTY" in e.entity_type
    ]
    if rare_specialty_ents:
        score += 20 * len(rare_specialty_ents)
        additional_entities.extend(rare_specialty_ents)

    # Cap score at 100
    score = min(score, 100)

    # Determine HITL tier
    if score >= 75:
        hitl_tier = "4"  # Legal review
    elif score >= 50:
        hitl_tier = "3"  # Senior privacy officer
    elif score >= 20:
        hitl_tier = "2"  # Standard human review
    else:
        hitl_tier = "1"  # Auto-approve eligible

    assessment = RiskAssessment(
        score=score,
        flagged_combinations=flagged_combinations,
        hitl_tier=hitl_tier,
        rare_icd_flags=rare_icds,
        geographic_specificity=geo_specificity,
    )

    return assessment, additional_entities
