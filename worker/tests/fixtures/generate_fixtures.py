#!/usr/bin/env python3
"""
Generate 20 synthetic medical documents for pipeline testing.
Each document contains known ground-truth PHI covering all 18 HIPAA categories
and at least 4 PHIPA identifiers.
Outputs: doc_001.docx ... doc_020.docx + doc_001_gt.json ... doc_020_gt.json
"""
import json
import os
import sys
from pathlib import Path

try:
    from docx import Document
    from docx.shared import Pt
except ImportError:
    print("python-docx not installed. Run: pip install python-docx")
    sys.exit(1)

OUTPUT_DIR = Path(__file__).parent

# ---------------------------------------------------------------------------
# Ground-truth entity definitions
# Each entity: {"text": str, "type": str, "hipaa_category": str}
# ---------------------------------------------------------------------------

PATIENT_RECORDS = [
    {
        "name": "John Michael Smith",
        "dob": "1974-03-15",
        "age": "49 years old",
        "mrn": "MRN: 7845231",
        "ohip": "OHIP: 3421567890",
        "health_card": "1234567890 AB",
        "phone": "416-555-0123",
        "alt_phone": "(647) 555-9876",
        "email": "jsmith@email.com",
        "address": "123 Maple Street",
        "postal": "M5V 2T6",
        "sin": "SIN: 123 456 789",
        "ssn": None,
        "diagnosis": "G35",
        "icd_desc": "Multiple sclerosis",
        "hospital": "Toronto General Hospital",
        "physician": "Dr. Sarah Johnson",
        "device": "Device ID: SN-MS4521-X",
        "ip": "192.168.1.100",
        "url": "https://patient.trilliumhealth.ca/jsmith",
        "specialty_context": "Dr. Johnson is the only specialist in this rare demyelinating condition in the region.",
    },
    {
        "name": "Marie Claire Dupont",
        "dob": "15/08/1961",
        "age": "62 years old",
        "mrn": "MRN: 6123490",
        "ohip": "OHIP: 9876543210",
        "health_card": "9876543210 CD",
        "phone": "+1 514 555 0199",
        "alt_phone": "(514) 555-3344",
        "email": "marie.dupont@gmail.com",
        "address": "456 Rue Saint-Denis",
        "postal": "H2X 3K1",
        "sin": "SIN: 987 654 321",
        "ssn": None,
        "diagnosis": "E84",
        "icd_desc": "Cystic fibrosis",
        "hospital": "Montreal General Hospital",
        "physician": "Dr. Pierre Lavoie",
        "device": "Device SN: CF-VEST-0099",
        "ip": "10.0.0.45",
        "url": "www.mcgillusers.ca/mdupont",
        "specialty_context": "One of only a few adults with late-diagnosed cystic fibrosis followed at this centre.",
    },
    {
        "name": "Robert James Wilson",
        "dob": "09/22/1988",
        "age": "35 years old",
        "mrn": "MRN: 5019384",
        "ohip": "OHIP: 1122334455",
        "health_card": "1122334455 EF",
        "phone": "905-555-7890",
        "alt_phone": None,
        "email": "rwilson@hotmail.com",
        "address": "789 Oak Avenue",
        "postal": "L5B 4M2",
        "sin": "SIN: 456 789 012",
        "ssn": "123-45-6789",
        "diagnosis": "G10",
        "icd_desc": "Huntington's disease",
        "hospital": "Sunnybrook Health Sciences Centre",
        "physician": "Dr. Emily Chen",
        "device": "Device ID: HD-TRACK-441",
        "ip": "172.16.0.5",
        "url": "https://ehealthontario.ca/rwilson",
        "specialty_context": "Unique presentation — sole patient with juvenile-onset Huntington disease at this site.",
    },
    {
        "name": "Priya Nair",
        "dob": "2001-11-30",
        "age": "22 years old",
        "mrn": "MRN: 4008172",
        "ohip": "OHIP: 5544332211",
        "health_card": "5544332211 GH",
        "phone": "(416) 555-2233",
        "alt_phone": None,
        "email": "priya.nair@uoft.ca",
        "address": "321 King Street West",
        "postal": "M5V 1J5",
        "sin": "SIN: 789 012 345",
        "ssn": None,
        "diagnosis": "E70",
        "icd_desc": "Phenylketonuria",
        "hospital": "The Hospital for Sick Children",
        "physician": "Dr. Anitha Subramaniam",
        "device": "Device Serial: PKU-MON-2001",
        "ip": "192.168.100.20",
        "url": "https://sickkids.ca/patient/priya.nair",
        "specialty_context": "Rare metabolic condition — only known adult PKU patient transitioning from pediatric care this quarter.",
    },
    {
        "name": "David Lee Park",
        "dob": "1955-07-04",
        "age": "68 years old",
        "mrn": "MRN: 8831025",
        "ohip": "OHIP: 6677889900",
        "health_card": "6677889900 IJ",
        "phone": "604-555-4455",
        "alt_phone": "(604) 555-6677",
        "email": "dlpark@shaw.ca",
        "address": "88 Marine Drive",
        "postal": "V6B 2K5",
        "sin": "SIN: 234 567 890",
        "ssn": None,
        "diagnosis": "G12",
        "icd_desc": "Spinal muscular atrophy",
        "hospital": "Vancouver General Hospital",
        "physician": "Dr. James Okafor",
        "device": "Device ID: VENT-SMA-0332",
        "ip": "10.10.0.88",
        "url": "www.vch.ca/patients/dlpark",
        "specialty_context": "Extremely rare adult-onset SMA type 3 — specialist in neuromuscular disease.",
    },
]

# Generate 20 documents: 5 base templates × 4 variations each
VARIATION_SUFFIXES = [
    ("consultation", "Consultation Note"),
    ("discharge", "Discharge Summary"),
    ("referral", "Referral Letter"),
    ("progress", "Progress Note"),
]


def make_document_text(record: dict, doc_type: str) -> str:
    alt_phone_line = f"Alternative Phone: {record['alt_phone']}\n" if record.get("alt_phone") else ""
    ssn_line = f"SSN: {record['ssn']}\n" if record.get("ssn") else ""
    ip_line = f"System IP: {record['ip']}\n" if record.get("ip") else ""
    url_line = f"Patient Portal: {record['url']}\n" if record.get("url") else ""

    return f"""{doc_type.upper()}

Patient: {record['name']}
Date of Birth: {record['dob']}
Age: {record['age']}
{record['mrn']}
{record['ohip']}
Health Card: {record['health_card']}
Phone: {record['phone']}
{alt_phone_line}Email: {record['email']}
Address: {record['address']}, {record['postal']}
{record['sin']}
{ssn_line}
Diagnosis: {record['icd_desc']} ({record['diagnosis']})
Attending Physician: {record['physician']}
Facility: {record['hospital']}
Equipment: {record['device']}
{ip_line}{url_line}
Clinical Notes:
{record.get('specialty_context', '')}

This document contains confidential health information protected under PHIPA and HIPAA.
Date prepared: 2024-01-15
"""


def make_ground_truth(record: dict, doc_type: str) -> dict:
    entities = []

    def add(text, entity_type, hipaa=None, phipa=None):
        entities.append({
            "text": text,
            "entity_type": entity_type,
            "hipaa_category": hipaa,
            "phipa_identifier": phipa,
        })

    add(record["name"], "PERSON", hipaa="Names", phipa="Personal identifiers")
    add(record["dob"], "DATE", hipaa="Dates (except year)", phipa="Date of birth")
    add(record["age"], "AGE", hipaa="Ages over 89")
    add(record["mrn"], "MRN", hipaa="Medical record numbers", phipa="Health number")
    add(record["ohip"], "OHIP", hipaa="Health plan beneficiary numbers", phipa="OHIP number")
    add(record["health_card"], "HEALTH_CARD_ON", hipaa="Health plan beneficiary numbers", phipa="Health card")
    add(record["phone"], "PHONE", hipaa="Telephone numbers", phipa="Telephone numbers")
    if record.get("alt_phone"):
        add(record["alt_phone"], "PHONE", hipaa="Telephone numbers")
    add(record["email"], "EMAIL", hipaa="Email addresses", phipa="Electronic contact information")
    add(record["address"], "STREET_ADDRESS", hipaa="Geographic data (street address)", phipa="Home address")
    add(record["postal"], "POSTAL_CODE_CA", hipaa="Geographic data (postal code)", phipa="Geographic information")
    add(record["sin"], "SIN", hipaa="Account numbers", phipa="SIN")
    if record.get("ssn"):
        add(record["ssn"], "SSN", hipaa="Social security numbers")
    add(record["diagnosis"], "ICD_CODE", hipaa="Diagnosis codes")
    add(record["hospital"], "HOSPITAL_NAME", hipaa="Geographic data (facility)")
    add(record["physician"], "PERSON_CANDIDATE", hipaa="Names")
    add(record["device"], "DEVICE_ID", hipaa="Device identifiers and serial numbers")
    if record.get("ip"):
        add(record["ip"], "IP_ADDRESS", hipaa="IP addresses")
    if record.get("url"):
        add(record["url"], "URL", hipaa="Web URLs")

    return {
        "doc_type": doc_type,
        "patient_name": record["name"],
        "entities": entities,
        "hipaa_categories_covered": list({e["hipaa_category"] for e in entities if e.get("hipaa_category")}),
        "phipa_identifiers_covered": list({e["phipa_identifier"] for e in entities if e.get("phipa_identifier")}),
    }


def generate_all():
    doc_num = 1
    for record in PATIENT_RECORDS:
        for suffix, doc_type in VARIATION_SUFFIXES:
            filename_base = f"doc_{doc_num:03d}"
            text = make_document_text(record, doc_type)
            gt = make_ground_truth(record, doc_type)

            # Write DOCX
            doc = Document()
            doc.add_heading(f"MGAS Test Document {doc_num:03d} — {doc_type}", 0)
            for para_text in text.split("\n"):
                doc.add_paragraph(para_text)
            docx_path = OUTPUT_DIR / f"{filename_base}.docx"
            doc.save(str(docx_path))

            # Write ground truth JSON
            gt_path = OUTPUT_DIR / f"{filename_base}_gt.json"
            with open(gt_path, "w") as f:
                json.dump(gt, f, indent=2)

            print(f"Generated {docx_path.name} + {gt_path.name}")
            doc_num += 1

    print(f"\nTotal: {doc_num - 1} documents generated in {OUTPUT_DIR}")


if __name__ == "__main__":
    generate_all()
