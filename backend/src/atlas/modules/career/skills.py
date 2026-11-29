"""Skills taxonomy used for deterministic extraction and matching.

Canonical name -> aliases (regex fragments, matched case-insensitively on word
boundaries). Deliberately broad across security, IT and software so both job
ads and resumes map to the same vocabulary.
"""

from __future__ import annotations

import re
from functools import lru_cache

SKILLS: dict[str, dict[str, list[str]]] = {
    "Security operations": {
        "SIEM": [r"siem", r"security information and event management"],
        "Microsoft Sentinel": [r"(?:microsoft |azure )?sentinel"],
        "Splunk": [r"splunk"],
        "QRadar": [r"qradar"],
        "Elastic / ELK": [r"elastic(?:search)?", r"\belk\b", r"kibana"],
        "SOC operations": [r"\bsoc\b", r"security operations cent(?:re|er)", r"security operations"],
        "Incident response": [r"incident response", r"incident handling", r"\bdfir\b"],
        "Threat hunting": [r"threat hunting"],
        "Threat intelligence": [r"threat intel(?:ligence)?", r"\bcti\b"],
        "Log analysis": [r"log analysis", r"log review", r"analy[sz]ing logs"],
        "EDR": [r"\bedr\b", r"endpoint detection"],
        "Microsoft Defender": [r"(?:microsoft )?defender(?: for (?:endpoint|cloud|identity|office))?", r"\bmde\b"],
        "CrowdStrike": [r"crowdstrike", r"falcon"],
        "KQL": [r"\bkql\b", r"kusto"],
        "MITRE ATT&CK": [r"mitre(?: att&?ck)?", r"att&ck"],
        "Digital forensics": [r"forensics?"],
        "Malware analysis": [r"malware analysis", r"reverse engineering"],
        "Phishing analysis": [r"phishing"],
        "Alert triage": [r"triage", r"alert(?:s)? (?:handling|investigation)"],
    },
    "Identity & cloud security": {
        "Microsoft Entra ID": [r"entra(?: id)?", r"azure ad", r"azure active directory", r"\baad\b"],
        "Identity & Access Management": [r"\biam\b", r"identity (?:and|&) access management", r"identity management", r"access management"],
        "Conditional Access": [r"conditional access"],
        "MFA": [r"\bmfa\b", r"multi[- ]factor", r"\b2fa\b"],
        "Privileged Access Management": [r"\bpam\b", r"privileged access", r"cyberark"],
        "Zero Trust": [r"zero[- ]trust"],
        "Microsoft Intune": [r"intune", r"endpoint manager"],
        "Microsoft 365": [r"microsoft 365", r"\bm365\b", r"office 365", r"\bo365\b"],
        "Microsoft Purview": [r"purview", r"data loss prevention", r"\bdlp\b"],
        "Okta": [r"okta"],
        "SSO / SAML / OAuth": [r"\bsso\b", r"single sign[- ]on", r"\bsaml\b", r"oauth", r"openid"],
        "RBAC": [r"\brbac\b", r"role[- ]based access"],
        "Cloud security": [r"cloud security", r"\bcspm\b", r"\bcnapp\b"],
        "Microsoft Azure": [r"\bazure\b"],
        "AWS": [r"\baws\b", r"amazon web services"],
        "GCP": [r"\bgcp\b", r"google cloud"],
        "Active Directory": [r"(?<!azure )active directory", r"\bad ds\b", r"group policy", r"\bgpo\b"],
        "Microsoft Graph": [r"microsoft graph", r"graph api"],
        "Security baselines": [r"security baselines?", r"cis benchmarks?", r"hardening"],
    },
    "Governance, risk & compliance": {
        "Risk assessment": [r"risk assessments?", r"risk management", r"risk analysis"],
        "GRC": [r"\bgrc\b", r"governance,? risk"],
        "ISO 27001": [r"iso ?27001", r"iso/iec 27001"],
        "NIST CSF": [r"\bnist\b", r"nist csf", r"800-53"],
        "Essential Eight": [r"essential (?:eight|8)", r"\be8\b"],
        "ISM / PSPF": [r"\bism\b", r"information security manual", r"\bpspf\b", r"\birap\b"],
        "PCI DSS": [r"pci(?:[- ]dss)?"],
        "SOC 2": [r"soc ?2"],
        "Privacy / data protection": [r"privacy act", r"\bgdpr\b", r"data protection"],
        "Security policies": [r"security polic(?:y|ies)", r"policy development"],
        "Audit": [r"\baudit(?:s|ing)?\b"],
        "Vendor / third-party risk": [r"third[- ]party risk", r"vendor risk", r"supplier risk"],
        "Remediation reporting": [r"remediation"],
        "Security awareness": [r"security awareness", r"awareness training"],
    },
    "Offensive & vulnerability": {
        "Vulnerability management": [r"vulnerability management", r"vulnerabilit(?:y|ies) (?:scanning|assessment)", r"patch(?:ing)? management"],
        "Penetration testing": [r"penetration test(?:ing)?", r"pen[- ]?test(?:ing)?", r"ethical hacking", r"red team"],
        "Nessus / Tenable": [r"nessus", r"tenable"],
        "Qualys": [r"qualys"],
        "Burp Suite": [r"burp(?: suite)?"],
        "Metasploit": [r"metasploit"],
        "Nmap": [r"\bnmap\b"],
        "Wireshark": [r"wireshark", r"packet analysis"],
        "OWASP": [r"owasp"],
        "Application security": [r"application security", r"appsec", r"secure code review", r"\bsast\b", r"\bdast\b"],
    },
    "Networking & infrastructure": {
        "Networking": [r"networking", r"tcp/ip", r"\bdns\b", r"\bdhcp\b", r"routing", r"switching", r"\bvlans?\b", r"osi model"],
        "Firewalls": [r"firewalls?", r"palo alto", r"fortinet", r"fortigate", r"checkpoint"],
        "VPN": [r"\bvpn\b"],
        "Linux": [r"linux", r"\bbash\b", r"\bubuntu\b", r"red ?hat"],
        "Windows Server": [r"windows server", r"windows administration"],
        "Virtualisation": [r"vmware", r"hyper-v", r"virtuali[sz]ation"],
        "Docker": [r"docker", r"containers?"],
        "Kubernetes": [r"kubernetes", r"\bk8s\b"],
        "Terraform": [r"terraform", r"infrastructure as code", r"\biac\b"],
    },
    "Programming & automation": {
        "Python": [r"python"],
        "PowerShell": [r"powershell"],
        "Bash scripting": [r"bash scripting", r"shell scripting"],
        "Scripting / automation": [r"scripting", r"automation", r"\bsoar\b"],
        "JavaScript": [r"javascript", r"\bjs\b"],
        "TypeScript": [r"typescript"],
        "Java": [r"\bjava\b(?!script)"],
        "C / C++": [r"\bc\+\+", r"\bc programming\b"],
        "Go": [r"\bgolang\b"],
        "SQL": [r"\bsql\b", r"mysql", r"postgres(?:ql)?", r"sql server"],
        "MongoDB": [r"mongodb", r"mongo\b"],
        "REST APIs": [r"rest(?:ful)? apis?", r"\bapis?\b"],
        "React": [r"react(?:\.js)?"],
        "Node.js": [r"node(?:\.js)?\b"],
        "Express.js": [r"express(?:\.js)?"],
        "Spring Boot": [r"spring boot"],
        "Git": [r"\bgit\b", r"github", r"gitlab"],
        "CI/CD": [r"ci/cd", r"devops", r"devsecops", r"github actions", r"jenkins"],
        "Pandas / data analysis": [r"pandas", r"data analysis", r"data analytics"],
        "Power BI / Tableau": [r"power ?bi", r"tableau"],
        "Testing": [r"\bjest\b", r"unit test(?:s|ing)?", r"postman"],
        "JSON / HTML parsing": [r"json", r"html parsing"],
    },
    "AI": {
        "LLM / generative AI": [r"\bllms?\b", r"large language models?", r"generative ai", r"\bgenai\b", r"openai", r"langchain", r"prompt engineering", r"ai agents?", r"llm agents?"],
        "Machine learning": [r"machine learning", r"\bml\b"],
    },
    "Professional": {
        "Communication": [r"communication skills", r"written and verbal", r"stakeholder"],
        "Documentation": [r"documentation", r"technical writing", r"report writing"],
        "Agile": [r"agile", r"scrum", r"\bjira\b"],
        "ITIL / service desk": [r"\bitil\b", r"service desk", r"help ?desk", r"servicenow", r"ticketing"],
        "Customer service": [r"customer service"],
    },
    "Certifications": {
        "CompTIA Security+": [r"security\+", r"comptia security"],
        "CompTIA Network+": [r"network\+"],
        "CompTIA CySA+": [r"cysa\+"],
        "CISSP": [r"cissp"],
        "CISM": [r"\bcism\b"],
        "CISA": [r"\bcisa\b"],
        "CEH": [r"\bceh\b", r"certified ethical hacker"],
        "OSCP": [r"oscp"],
        "ISC2 CC": [r"isc2 cc", r"certified in cybersecurity"],
        "SC-200": [r"sc-?200"],
        "SC-300": [r"sc-?300"],
        "SC-900": [r"sc-?900"],
        "AZ-500": [r"az-?500"],
        "AZ-900": [r"az-?900"],
        "AWS Security": [r"aws (?:certified )?security"],
        "Google Cybersecurity Certificate": [r"google cybersecurity"],
        "CCNA": [r"ccna"],
    },
}

GROUP_OF = {skill: group for group, skills in SKILLS.items() for skill in skills}
# Skills so generic in job ads that they carry little signal on their own.
LOW_SIGNAL = {"Communication", "Documentation", "Audit", "REST APIs", "Scripting / automation", "JSON / HTML parsing",
              "Customer service", "Agile", "Testing"}


@lru_cache
def _compiled() -> list[tuple[str, re.Pattern[str]]]:
    out = []
    for group in SKILLS.values():
        for name, aliases in group.items():
            out.append((name, re.compile(r"(?<![\w+])(?:" + "|".join(aliases) + r")(?![\w+])", re.IGNORECASE)))
    return out


def extract(text: str) -> list[str]:
    """Canonical skills mentioned in text, in taxonomy order."""
    if not text:
        return []
    return [name for name, rx in _compiled() if rx.search(text)]
