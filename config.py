# SPDX-License-Identifier: AGPL-3.0-or-later
# config.py — konfiguracja EDABLO v4
# Wersja: 08.05.2026

# ============================================================
# MENU BOCZNE -- legacy fallback. The real menu is each tenant's own sidebar config
# (backend/router_sidebar.py); an installation starts with an empty one.
# ============================================================
MENU = []

# ============================================================
# UPRAWNIENIA SEKCJI
# ============================================================
ROLE_SECTIONS = {"owner": "*"}

ROLE_VISIBILITY = {
    "technician": ["all"],
    "office":     ["all", "office"],
    "manager":    ["all", "office", "manager"],
    "hr":         ["all", "office", "manager", "hr"],
    "owner":      ["all", "office", "manager", "hr", "owner"],
}

ALL_ROLES = ["technician", "office", "manager", "hr", "owner"]

ROLE_LABELS = {
    "technician": "Technician",
    "office":     "Office",
    "manager":    "Manager",
    "hr":         "HR",
    "owner":      "Owner",
}

# ============================================================
# UŻYTKOWNICY
# ============================================================
USERS = {}  # T14 S1: emptied. Auth now flows through the master base panel_users (bcrypt). Legacy plaintext roster removed.

# ============================================================
# POMOCNICZE FUNKCJE UPRAWNIEŃ
# ============================================================

def can_see_section(role, section_id):
    """Czy dana rola może zobaczyć sekcję menu."""
    allowed = ROLE_SECTIONS.get(role, [])
    if allowed == "*":
        return True
    return section_id in allowed

def can_see_field(role, field_tag):
    """Czy dana rola może zobaczyć pole oznaczone tagiem."""
    allowed = ROLE_VISIBILITY.get(role, ["all"])
    return field_tag in allowed

def get_user_initials(name):
    """Inicjały: 'Jan Kowalski' → 'JK'"""
    parts = name.split()
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    return name[0].upper()
