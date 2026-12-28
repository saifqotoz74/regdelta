"""Paths, source definitions and the compliance taxonomy Regdelta matches against."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("REGDELTA_DATA", ROOT / "data"))
FIXTURES = ROOT / "fixtures"
POLICY_SEED = ROOT / "regdelta" / "seed" / "policies"
WEB_DIR = Path(__file__).resolve().parent / "web"

DB_PATH = Path(os.environ.get("REGDELTA_DB", DATA_DIR / "regdelta.db"))

FR_API = "https://www.federalregister.gov/api/v1/documents.json"

# US banking and consumer-finance regulators we ingest.
AGENCIES = {
    "comptroller-of-the-currency": "OCC",
    "federal-reserve-system": "FRB",
    "federal-deposit-insurance-corporation": "FDIC",
    "consumer-financial-protection-bureau": "CFPB",
    "financial-crimes-enforcement-network": "FinCEN",
    "securities-and-exchange-commission": "SEC",
    "national-credit-union-administration": "NCUA",
    "farm-credit-administration": "FCA",
    "federal-housing-finance-agency": "FHFA",
}

# Compliance areas. Keywords are matched case-insensitively on word boundaries
# where possible; a policy section and a rule both get area tags, and area
# overlap is the strongest signal in impact scoring.
AREAS: dict[str, dict] = {
    "aml": {
        "label": "AML / BSA",
        "keywords": ["money laundering", "suspicious activity", "bank secrecy", "bsa", "aml",
                     "finCEN", "beneficial ownership", "customer due diligence", "sar",
                     "currency transaction", "sanctions", "ofac"],
    },
    "kyc": {
        "label": "Customer identification",
        "keywords": ["customer identification", "identity verification", "cip", "onboarding",
                     "customer information", "identification program", "verify the identity"],
    },
    "consumer_lending": {
        "label": "Consumer lending and mortgage",
        "keywords": ["mortgage", "home equity", "lending", "loan", "credit", "tila",
                     "truth in lending", "regulation z", "hmda", "regulation c", "ecoa",
                     "fair lending", "adverse action", "home mortgage disclosure", "origination",
                     "consumer credit", "asset-size exemption"],
    },
    "deposits": {
        "label": "Deposits and reserves",
        "keywords": ["deposit", "reserve requirement", "regulation d", "interest on deposits",
                     "transaction account", "savings", "demand account", "pass-through"],
    },
    "payments": {
        "label": "Payments and funds transfer",
        "keywords": ["payment", "wire transfer", "ach", "remittance", "funds transfer",
                     "regulation e", "electronic fund", "card", "prepaid", "instant payment"],
    },
    "privacy": {
        "label": "Privacy and data protection",
        "keywords": ["privacy", "glba", "gramm-leach", "data protection", "consumer data",
                     "safeguards rule", "personal information", "nonpublic personal"],
    },
    "infosec": {
        "label": "Information security",
        "keywords": ["information security", "cybersecurity", "cyber", "incident response",
                     "breach", "computer-security incident", "notification of incident"],
    },
    "third_party": {
        "label": "Third-party risk",
        "keywords": ["third party", "third-party", "service provider", "vendor", "outsourcing",
                     "due diligence", "bank service company", "critical activity", "subcontractor"],
    },
    "complaints": {
        "label": "Consumer complaints",
        "keywords": ["complaint", "consumer response", "dispute", "inquiry", "udaap",
                     "unfair or deceptive", "error resolution"],
    },
    "reporting": {
        "label": "Regulatory reporting",
        "keywords": ["report", "reporting", "call report", "disclosure", "notice", "filing",
                     "submission", "data collection", "recordkeeping requirements"],
    },
    "capital": {
        "label": "Capital and liquidity",
        "keywords": ["capital", "leverage ratio", "risk-based", "liquidity", "stress test",
                     "ccar", "basel", "supplementary leverage"],
    },
    "governance": {
        "label": "Governance and oversight",
        "keywords": ["board of directors", "senior management", "policies and procedures",
                     "audit committee", "oversight", "risk committee", "internal audit"],
    },
    "records": {
        "label": "Records retention",
        "keywords": ["recordkeeping", "retention", "retain records", "records", "preserve"],
    },
    "whistleblower": {
        "label": "Whistleblower and retaliation",
        "keywords": ["whistleblower", "retaliation", "confidential", "reward", "tip",
                     "prohibited personnel practice"],
    },
    "models": {
        "label": "Model risk",
        "keywords": ["model risk", "quantitative model", "model validation", "model governance",
                     "algorithmic", "artificial intelligence", "machine learning"],
    },
}

SEVERITY_WEIGHTS = {"critical": 1.0, "high": 0.75, "medium": 0.45, "low": 0.2}

# Areas that nearly every policy carries. Overlap on these alone is weak
# evidence that a rule touches a specific section, so they count for less.
LOW_SPECIFICITY = {"reporting", "records", "governance"}
