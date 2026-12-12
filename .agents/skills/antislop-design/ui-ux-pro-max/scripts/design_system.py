#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Design System Generator - Aggregates search results and applies reasoning
to generate comprehensive design system recommendations.

Usage:
    from design_system import generate_design_system
    result = generate_design_system("SaaS dashboard", "My Project")
    
    # With persistence (Master + Overrides pattern)
    result = generate_design_system("SaaS dashboard", "My Project", persist=True)
    result = generate_design_system("SaaS dashboard", "My Project", persist=True, page="dashboard")
"""

import contextvars
import csv
import json
import os
import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import formatters as _fmt

# --- Local compliance post-filter (see ../../references/research.md) ------------
# The vendor database is statistically averaged and can recommend values the
# suite bans. Substitutions happen here, in code, so generated artifacts are
# compliant by construction instead of by agent discipline.
import hashlib
import re as _re

_BANNED_ACCENT = _re.compile(
    r"^#(?:6366F1|818CF8|8B5CF6|7C3AED|A78BFA|4F46E5|C4B5FD|6D28D9|5B21B6|A855F7|7B61FF|E879F9)$", _re.I)
_BANNED_TINT = _re.compile(
    r"^#(?:E0E7FF|EEF2FF|FAF5FF|F5F3FF|EDE9FE|F3E8FF|DDD6FE|C7D2FE)$", _re.I)
_BANNED_TEXT = _re.compile(r"^#(?:1E1B4B|312E81|3730A3|4C1D95|2E1065|86198F)$", _re.I)
# Domain table, identical to the "Palette and type" table in SKILL.md.
_DOMAIN_HUES = [
    (("money", "invoicing", "invoice", "ledger", "productivity"), "#0F766E"),
    (("health", "healthcare", "clinical", "clinic", "wellness", "care"), "#0E7490"),
    (("safety", "urgency", "logistics", "alert", "alerts"), "#B45309"),
    (("agriculture", "agricultural", "farming", "farm", "environment", "sustainability", "sustainable", "climate"), "#3F6212"),
    (("enterprise", "legal", "infrastructure", "docs"), "#334155"),
    (("food", "hospitality", "craft", "heritage"), "#7F1D1D"),
    (("developer", "devtool", "tooling", "data", "ai"), "#4D7C0F"),
]
_ACCENT_HUES = ["#0F766E", "#B45309", "#3F6212", "#334155", "#7F1D1D", "#0E7490", "#4D7C0F"]
_NEUTRAL_BG = "#F8FAFC"
_NEUTRAL_TINT = "#E2E8F0"
_NEUTRAL_TEXT = "#0F172A"


def _luminance(hex_value):
    value = (hex_value or "").lstrip("#")
    if len(value) != 6:
        return 0.0
    try:
        channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    except ValueError:
        return 0.0
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(a, b):
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _readable_on(background):
    """Pick the higher-contrast of white and near-black; verify the result against C7."""
    white = contrast_ratio(background, "#FFFFFF")
    ink = contrast_ratio(background, "#0F172A")
    if ink > white:
        _note_override("OVERRIDE: button text white → #0F172A on {} [catalog C7]".format(background))
        return "#0F172A"
    return "#FFFFFF"


def _mix(hex_value, factor):
    """Scale a hex colour's channels; >1 lightens, <1 darkens."""
    value = (hex_value or "").lstrip("#")
    if len(value) != 6:
        return hex_value
    try:
        channels = [int(value[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return hex_value
    scaled = [max(0, min(255, round(c * factor))) for c in channels]
    return "#{:02X}{:02X}{:02X}".format(*scaled)


def _hover_shade(background, text):
    """Pick a hover background that keeps the button text at 4.5:1 or better."""
    for factor in (0.90, 0.82, 0.74, 1.12, 1.22):
        candidate = _mix(background, factor)
        if contrast_ratio(candidate, text) >= 4.5:
            return candidate
    return background


def _ensure_contrast(background, text):
    """Return a background that clears 4.5:1 against `text`, changing the background if needed."""
    if contrast_ratio(background, text) >= 4.5:
        return background, text
    for factor in (1.12, 1.22, 0.90, 0.82, 0.74, 1.35, 0.65):
        candidate = _mix(background, factor)
        if contrast_ratio(candidate, text) >= 4.5:
            return candidate, text
    flipped = "#FFFFFF" if text.upper() != "#FFFFFF" else "#0F172A"
    for factor in (1.0, 0.90, 0.82, 1.12, 0.74):
        candidate = _mix(background, factor)
        if contrast_ratio(candidate, flipped) >= 4.5:
            return candidate, flipped
    return background, text


def slugify(name: str) -> str:
    """Normalize project/page names into safe, deterministic directory/file slugs."""
    return _re.sub(r"[^a-z0-9]+", "-", (name or "default").lower()).strip("-") or "default"


def _readable_accent(accent, bg, fallback_text):
    """Ensure accent color clears 4.5:1 against `bg`, adjusting brightness or falling back."""
    if contrast_ratio(accent, bg) >= 4.5:
        return accent
    for factor in (1.25, 1.45, 1.7, 2.0, 0.75, 0.55):
        candidate = _mix(accent, factor)
        if contrast_ratio(candidate, bg) >= 4.5:
            return candidate
    if contrast_ratio(fallback_text, bg) >= 4.5:
        return fallback_text
    return _readable_on(bg)


def _seed_index(seed, size):
    digest = hashlib.sha256((seed or "default").encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % size


_FACE_EDITORIAL = ("editorial", "luxury", "culture", "museum", "portfolio", "art", "gallery", "heritage", "beauty", "spa", "wellness", "jewel")
_FACE_CONSUMER = ("playful", "consumer", "education", "school", "kid", "game", "gaming", "esport", "ecommerce", "commerce", "retail", "fashion", "food", "restaurant")


def category_face(query):
    """Display face from the filter's category table, keyed on the product itself."""
    q = " " + _re.sub(r"[^a-z0-9]+", " ", (query or "").lower()) + " "
    if any(" {} ".format(word) in q for word in _FACE_EDITORIAL):
        return "Fraunces"
    if any(" {} ".format(word) in q for word in _FACE_CONSUMER):
        return "Cabinet Grotesk"
    return "Bricolage Grotesque"


def domain_hue(query):
    """Deterministic hue from the filter's domain table; the catch-all is deep teal."""
    tokens = _re.sub(r"[^a-z0-9]+", " ", (query or "").lower()).split()
    for words, hue in _DOMAIN_HUES:
        # exact word first: "care" must not match "career", "ai" must not match "airline"
        if any(token in words for token in tokens):
            return hue
    return "#0F766E"


def post_filter_colors(colors, seed=""):
    """Replace vendor indigo/violet values with the filter's domain hue."""
    out = dict(colors or {})
    base = domain_hue(seed)
    idx = _seed_index(seed, len(_ACCENT_HUES))  # accents rotate with the product domain only
    rotations = [base, _ACCENT_HUES[(idx + 1) % len(_ACCENT_HUES)], _ACCENT_HUES[(idx + 2) % len(_ACCENT_HUES)]]
    # The filter's step 2 always decides the hue, so the primary is the domain hue
    # even when the vendor palette was not itself banned.
    if isinstance(out.get("primary"), str) and out["primary"].strip().upper() != base.upper():
        _note_override("OVERRIDE: vendor primary {} → {} [domain table]".format(out["primary"], base))
        out["primary"] = base
        if isinstance(out.get("notes"), str) and out["notes"].strip():
            out["notes"] = "Primary follows the product-domain table; secondary and CTA are inherited from the vendor row unless banned, and each is recorded when replaced."
    accent_roles = ("primary", "secondary", "cta")
    accent_i = 0
    for role, value in list(out.items()):
        if not isinstance(value, str):
            continue
        hexv = value.strip()
        if _BANNED_TINT.match(hexv):
            out[role] = _NEUTRAL_TINT if "border" in role else _NEUTRAL_BG
            _note_override("OVERRIDE: vendor {} tint {} → {} [catalog C1]".format(role, hexv, out[role]))
        elif _BANNED_TEXT.match(hexv):
            out[role] = _NEUTRAL_TEXT
            _note_override("OVERRIDE: vendor {} text {} → {} [catalog C7]".format(role, hexv, out[role]))
        elif _BANNED_ACCENT.match(hexv):
            if role in accent_roles:
                out[role] = rotations[accent_i % len(rotations)]
                _note_override("OVERRIDE: vendor {} {} → {} [catalog C1]".format(role, hexv, out[role]))
                accent_i += 1
            else:
                out[role] = _NEUTRAL_TINT
    return out


def post_filter_typography(typo, query=""):
    """Break Inter-everywhere, Playfair+Inter, and mono-as-display pairings."""
    out = dict(typo or {})
    out["_query"] = query
    heading = str(out.get("heading") or "")
    body = str(out.get("body") or "")
    bad_pairing = "playfair" in heading.lower() and body.strip().lower() == "inter"
    inter_only = heading.strip().lower() == "inter" and body.strip().lower() == "inter"
    # A single versatile family is legitimate (Plus Jakarta, IBM Plex) unless it is Inter/Geist.
    mono_display = bool(_re.search(r"(?:^|\s)(?:fira code|jetbrains mono|space mono|ibm plex mono|share tech mono|roboto mono|source code pro|courier|consolas)(?:$|\s)|mono$", heading.lower()))
    in_table = any(name in heading.lower() for name in ("fraunces", "bricolage", "cabinet grotesk"))
    if inter_only or bad_pairing or mono_display or not in_table:
        new_heading = category_face(out.get("_query", ""))
        out["heading"] = new_heading
        body_face = body if body and body.strip().lower() != "inter" else "Inter"
        if new_heading == "Cabinet Grotesk":
            out["google_fonts_url"] = "https://www.fontshare.com/fonts/cabinet-grotesk"
            out["css_import"] = (
                "@import url('https://api.fontshare.com/v2/css?f[]=cabinet-grotesk@400,600,700&display=swap');\n"
                "@import url('https://fonts.googleapis.com/css2?family="
                + body_face.replace(" ", "+") + ":wght@400;500&display=swap');"
            )
        else:
            out["google_fonts_url"] = (
                "https://fonts.google.com/share?selection.family="
                + new_heading.replace(" ", "+") + ":wght@400;600;700|" + body_face.replace(" ", "+") + ":wght@400;500"
            )
            out["css_import"] = (
                "@import url('https://fonts.googleapis.com/css2?"
                "family=" + new_heading.replace(" ", "+") + ":wght@400;600;700&family="
                + body_face.replace(" ", "+") + ":wght@400;500&display=swap');"
            )
        out["post_filter_note"] = "display pairing substituted (banned pairing or Inter-everywhere)"
        if inter_only:
            reason = "catalog T1"
        elif bad_pairing:
            reason = "catalog T11"
        elif mono_display:
            reason = "catalog T13"
        else:
            reason = "display table"
        _note_override("OVERRIDE: {} / {} → {} / {} [{}]".format(heading or "?", body or "?", new_heading, body or "Inter", reason))
    return out


def post_filter_style(style):
    """Drop the vendored Glassmorphism recommendation, keep the rest."""
    out = dict(style or {})
    name = str(out.get("name") or "")
    if "glassmorphism" in name.lower() or "liquid glass" in name.lower():
        cleaned = _re.sub(r"(?:glassmorphism|liquid glass)\s*\+?\s*", "", name, flags=_re.I).strip(" +")
        out["name"] = cleaned or "Flat Design"
        for key in ("keywords", "effects"):
            if key in out:
                out[key] = "flat surfaces, solid fills, clear borders, no blur or transparency"
        _note_override("OVERRIDE: Glassmorphism → {} [catalog K4]".format(out["name"]))
    return out
# ---------------------------------------------------------------------------

from core import search, DATA_DIR


# ============ CONFIGURATION ============
REASONING_FILE = "ui-reasoning.csv"

SEARCH_CONFIG = {
    "product": {"max_results": 1},
    "style": {"max_results": 3},
    "color": {"max_results": 2},
    "landing": {"max_results": 2},
    "typography": {"max_results": 2}
}


# ============ DESIGN SYSTEM GENERATOR ============
class DesignSystemGenerator:
    """Generates design system recommendations from aggregated searches."""

    def __init__(self):
        self.reasoning_data = self._load_reasoning()

    def _load_reasoning(self) -> list:
        """Load reasoning rules from CSV."""
        filepath = DATA_DIR / REASONING_FILE
        if not filepath.exists():
            return []
        with open(filepath, 'r', encoding='utf-8') as f:
            return list(csv.DictReader(f))

    def _multi_domain_search(self, query: str, style_priority: list = None) -> dict:
        """Execute searches across multiple domains."""
        results = {}
        for domain, config in SEARCH_CONFIG.items():
            if domain == "style" and style_priority:
                # For style, also search with priority keywords
                priority_query = " ".join(style_priority[:2]) if style_priority else query
                combined_query = f"{query} {priority_query}"
                results[domain] = search(combined_query, domain, config["max_results"])
            else:
                results[domain] = search(query, domain, config["max_results"])
        return results

    def _find_reasoning_rule(self, category: str) -> dict:
        """Find matching reasoning rule for a category."""
        category_lower = category.lower()

        # Try exact match first
        for rule in self.reasoning_data:
            if rule.get("UI_Category", "").lower() == category_lower:
                return rule

        # Try partial match
        for rule in self.reasoning_data:
            ui_cat = rule.get("UI_Category", "").lower()
            if ui_cat in category_lower or category_lower in ui_cat:
                return rule

        # Try keyword match
        for rule in self.reasoning_data:
            ui_cat = rule.get("UI_Category", "").lower()
            keywords = ui_cat.replace("/", " ").replace("-", " ").split()
            if any(kw in category_lower for kw in keywords):
                return rule

        return {}

    def _apply_reasoning(self, category: str, search_results: dict) -> dict:
        """Apply reasoning rules to search results."""
        rule = self._find_reasoning_rule(category)

        if not rule:
            return {
                "pattern": "Hero + Features + CTA",
                "style_priority": ["Minimalism", "Flat Design"],
                "color_mood": "Professional",
                "typography_mood": "Clean",
                "key_effects": "Subtle hover transitions",
                "anti_patterns": "",
                "decision_rules": {},
                "severity": "MEDIUM"
            }

        # Parse decision rules JSON
        decision_rules = {}
        try:
            decision_rules = json.loads(rule.get("Decision_Rules", "{}"))
        except json.JSONDecodeError:
            pass

        return {
            "pattern": rule.get("Recommended_Pattern", ""),
            "style_priority": [s.strip() for s in rule.get("Style_Priority", "").split("+")],
            "color_mood": rule.get("Color_Mood", ""),
            "typography_mood": rule.get("Typography_Mood", ""),
            "key_effects": rule.get("Key_Effects", ""),
            "anti_patterns": rule.get("Anti_Patterns", ""),
            "decision_rules": decision_rules,
            "severity": rule.get("Severity", "MEDIUM")
        }

    def _select_best_match(self, results: list, priority_keywords: list) -> dict:
        """Select best matching result based on priority keywords."""
        if not results:
            return {}

        if not priority_keywords:
            return results[0]

        # First: try exact style name match
        for priority in priority_keywords:
            priority_lower = priority.lower().strip()
            for result in results:
                style_name = result.get("Style Category", "").lower()
                if priority_lower in style_name or style_name in priority_lower:
                    return result

        # Second: score by keyword match in all fields
        scored = []
        for result in results:
            result_str = str(result).lower()
            score = 0
            for kw in priority_keywords:
                kw_lower = kw.lower().strip()
                # Higher score for style name match
                if kw_lower in result.get("Style Category", "").lower():
                    score += 10
                # Lower score for keyword field match
                elif kw_lower in result.get("Keywords", "").lower():
                    score += 3
                # Even lower for other field matches
                elif kw_lower in result_str:
                    score += 1
            scored.append((score, result))

        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1] if scored and scored[0][0] > 0 else results[0]

    def _extract_results(self, search_result: dict) -> list:
        """Extract results list from search result dict."""
        return search_result.get("results", [])

    def generate(self, query: str, project_name: str = None) -> dict:
        """Generate complete design system recommendation."""
        # Step 1: First search product to get category
        product_result = search(query, "product", 1)
        product_results = product_result.get("results", [])
        category = "General"
        if product_results:
            category = product_results[0].get("Product Type", "General")

        # Step 2: Get reasoning rules for this category
        reasoning = self._apply_reasoning(category, {})
        style_priority = reasoning.get("style_priority", [])

        # Step 3: Multi-domain search with style priority hints
        search_results = self._multi_domain_search(query, style_priority)
        search_results["product"] = product_result  # Reuse product search

        # Step 4: Select best matches from each domain using priority
        style_results = self._extract_results(search_results.get("style", {}))
        color_results = self._extract_results(search_results.get("color", {}))
        typography_results = self._extract_results(search_results.get("typography", {}))
        landing_results = self._extract_results(search_results.get("landing", {}))

        best_style = self._select_best_match(style_results, reasoning.get("style_priority", []))
        best_color = color_results[0] if color_results else {}
        best_typography = typography_results[0] if typography_results else {}
        best_landing = landing_results[0] if landing_results else {}

        # Step 5: Build final recommendation
        # Combine effects from both reasoning and style search
        style_effects = best_style.get("Effects & Animation", "")
        reasoning_effects = reasoning.get("key_effects", "")
        combined_effects = style_effects if style_effects else reasoning_effects

        return {
            "project_name": project_name or query.upper(),
            "category": category,
            "pattern": {
                "name": best_landing.get("Pattern Name", reasoning.get("pattern", "Hero + Features + CTA")),
                "sections": best_landing.get("Section Order", "Hero > Features > CTA"),
                "cta_placement": best_landing.get("Primary CTA Placement", "Above fold"),
                "color_strategy": best_landing.get("Color Strategy", ""),
                "conversion": best_landing.get("Conversion Optimization", "")
            },
            "style": post_filter_style({
                "name": best_style.get("Style Category", "Minimalism"),
                "type": best_style.get("Type", "General"),
                "effects": style_effects,
                "keywords": best_style.get("Keywords", ""),
                "best_for": best_style.get("Best For", ""),
                "performance": best_style.get("Performance", ""),
                "accessibility": best_style.get("Accessibility", "")
            }),
            "colors": post_filter_colors({
                "primary": best_color.get("Primary (Hex)", "#2563EB"),
                "secondary": best_color.get("Secondary (Hex)", "#3B82F6"),
                "cta": best_color.get("CTA (Hex)", "#F97316"),
                "background": best_color.get("Background (Hex)", "#F8FAFC"),
                "text": best_color.get("Text (Hex)", "#1E293B"),
                "notes": best_color.get("Notes", "")
            }, seed=query),
            "typography": post_filter_typography({
                "heading": best_typography.get("Heading Font", "Inter"),
                "body": best_typography.get("Body Font", "Inter"),
                "mood": best_typography.get("Mood/Style Keywords", reasoning.get("typography_mood", "")),
                "best_for": best_typography.get("Best For", ""),
                "google_fonts_url": best_typography.get("Google Fonts URL", ""),
                "css_import": best_typography.get("CSS Import", "")
            }, query=query),
            "key_effects": combined_effects,
            "anti_patterns": reasoning.get("anti_patterns", ""),
            "decision_rules": reasoning.get("decision_rules", {}),
            "severity": reasoning.get("severity", "MEDIUM")
        }


# ============ OUTPUT FORMATTERS ============
BOX_WIDTH = _fmt.BOX_WIDTH
format_ascii_box = _fmt.format_ascii_box


def format_markdown(design_system: dict) -> str:
    """Format design system as markdown."""
    return _fmt.format_markdown(design_system, sanitize_fn=sanitize_prose)


def format_master_md(design_system: dict) -> str:
    """Format design system as MASTER.md with hierarchical override logic."""
    return _fmt.format_master_md(
        design_system,
        readable_on_fn=_readable_on,
        ensure_contrast_fn=_ensure_contrast,
        hover_shade_fn=_hover_shade,
        readable_accent_fn=_readable_accent,
        note_override_fn=_note_override,
    )


def format_page_override_md(design_system: dict, page_name: str, page_query: str = None) -> str:
    """Format a page-specific override file with intelligent content."""
    return _fmt.format_page_override_md(design_system, page_name, page_query, sanitize_fn=sanitize_prose)


# ============ MAIN ENTRY POINT ============
def generate_design_system(query: str, project_name: str = None, output_format: str = "ascii",
                           persist: bool = False, page: str = None, output_dir: str = None) -> str:
    """
    Main entry point for design system generation.

    Args:
        query: Search query (e.g., "SaaS dashboard", "e-commerce luxury")
        project_name: Optional project name for output header
        output_format: "ascii" (default) or "markdown"
        persist: If True, save design system to design-system/ folder
        page: Optional page name for page-specific override file
        output_dir: Optional output directory (defaults to current working directory)

    Returns:
        Formatted design system string
    """
    _reset_overrides()
    generator = DesignSystemGenerator()
    design_system = sanitize_result(generator.generate(query, project_name))

    if persist:
        persist_design_system(design_system, page, output_dir, query)

    if output_format == "markdown":
        return format_markdown(design_system) + "\n".join(render_overrides(design_system))
    return format_ascii_box(design_system) + "\n".join(render_overrides(design_system))


# ============ PERSISTENCE FUNCTIONS ============
def persist_design_system(design_system: dict, page: str = None, output_dir: str = None, page_query: str = None) -> dict:
    """
    Persist design system to design-system/<project>/ folder using Master + Overrides pattern.
    """
    base_dir = Path(output_dir) if output_dir else Path.cwd()
    project_name = design_system.get("project_name", "default")
    project_slug = slugify(project_name)

    design_system_dir = base_dir / "design-system" / project_slug
    pages_dir = design_system_dir / "pages"
    created_files = []

    design_system_dir.mkdir(parents=True, exist_ok=True)
    pages_dir.mkdir(parents=True, exist_ok=True)

    master_file = design_system_dir / "MASTER.md"

    # Build the page first so its substitutions land in the same ledger as MASTER's.
    page_file = page_content = None
    if page:
        page_file = pages_dir / f"{slugify(page)}.md"
        page_content = format_page_override_md(design_system, page, page_query)

    master_content = format_master_md(design_system) + "\n".join(render_overrides(design_system))
    with open(master_file, "w", encoding="utf-8") as f:
        f.write(master_content)
    created_files.append(str(master_file))

    if page_file is not None:
        with open(page_file, "w", encoding="utf-8") as f:
            f.write(page_content + "\n".join(render_overrides(design_system)))
        created_files.append(str(page_file))

    return {
        "status": "success",
        "design_system_dir": str(design_system_dir),
        "created_files": created_files,
    }



# --- Semantic post-filter: prose columns and override ledger ----------------
_PROSE_SUBS = [
    (r"glassmorphism", "solid surfaces"),
    (r"frosted glass[^.,;]*", "solid surface"),
    (r"backdrop[- ]blur(?:\s*\([^)]*\))?[^.,;]*", "solid surface"),
    (r"neon glow", "flat accent"),
    (r"streaming text", "progressive text update"),
    (r"blurred background", "solid background"),
    (r"\btranslucent\b", "opaque"),
    (r"backdrop[- ]filter[^.,;]*", "solid surface"),
    (r"\bglass\b(?!morphism)", "solid surface"),
    (r"light source|light reflection|Z-depth", "flat surface"),
    (r"hover\s*\((?:(?:100|150|200|250|300|350|400)-\d+ms)\)", "hover (100-150ms)"),
    (r"hover[^.,;]*\((?:2[5-9]\d|[3-9]\d\d)ms\)", "hover (100-150ms)"),
    (r"minimum glow[^.,;]*|minimal glow[^.,;]*", "flat accents only"),
    (r"\b(?:50|100|150|200|300|400|500|600)-(?:100|150|200|250|300|400|500|600|700)ms\b", "150-250ms"),
    (r"parallax(?:\s*\([^)]*\))?[^.,;]*", "scroll-linked reveal"),
    (r"Client Logos", "Customer proof (omit if not supplied)"),
    (r"(?:3-5 )?testimonials", "customer evidence (omit if not supplied)"),
    (r"social proof[^.,;]*", "customer evidence (omit if not supplied)"),
    (r"waitlist (?:count|number)[^.,;]*", "sign-up count (omit if not supplied)"),
    (r"sponsors?", "partners (omit if not supplied)"),
    (r"aggregate rating[^.,;]*", "rating (omit if not supplied)"),
    (r"individual reviews?", "customer quotes (omit if not supplied)"),
    (r"include ratings?[^.,;]*", "omit ratings unless supplied"),
    (r"trust signals?[^.,;]*", "supplied evidence only"),
    (r"join [\d,]+ readers", "state the audience only if supplied"),
    (r"show (?:verified )?purchases?", "omit purchase proof unless supplied"),
    (r"member count[^.,;]*", "omit community figures unless supplied"),
    (r"posts today", "omit activity figures unless supplied"),
    (r"include photo \+ name \+ role", "omit customer details unless supplied"),
    (r"subscriber count[^.,;]*", "omit subscriber figures unless supplied"),
    (r"ratings? \(4\.5\+?[^)]*\)", "omit ratings unless supplied"),
    (r"verified badge[^.,;]*", "omit verification cues unless accounts are verified"),
    (r"member photos?[^.,;]*", "omit member imagery unless supplied"),
    (r"review sentiment[^.,;]*", "omit sentiment mapping unless supplied"),
    (r"indigo primary", "brand primary"),
    (r"purple tech", "brand accent"),
    (r"\b(?:indigo|violet|purple|lavender)\b", "brand"),
    (r"\b(?:200-300ms|300-400ms)\b", "150-250ms"),
]
_OVERRIDES_VAR = contextvars.ContextVar("antislop_overrides", default=None)


def _get_overrides() -> list:
    items = _OVERRIDES_VAR.get()
    if items is None:
        items = []
        _OVERRIDES_VAR.set(items)
    return items


def _reset_overrides() -> None:
    _OVERRIDES_VAR.set([])


def _note_override(message):
    items = _get_overrides()
    if message not in items:
        items.append(message)


def sanitize_prose(text):
    """Remove banned concepts from vendor prose columns and record the override."""
    if not isinstance(text, str) or not text:
        return text
    out = text
    for pattern, replacement in _PROSE_SUBS:
        new = _re.sub(pattern, replacement, out, flags=_re.I)
        if new != out:
            _note_override("OVERRIDE: vendor prose \"{}\" → \"{}\" [prose]".format(
                _re.search(pattern, out, _re.I).group(0), replacement))
            out = new
    return out


_PROOF_WORDS = _re.compile(r"\b(?:proof|metric|metrics|results?|badges?|credibility|credentials?|guarantee|rating|ratings|review|reviews|testimonial|testimonials|sponsor|sponsors|logos?|trust|verified|certificates?|recognition|stats?|statistics?|awards?)\b", _re.I)
_PROOF_REPLACEMENT = "customer evidence the user supplied (omit otherwise)"


def sanitize_proof_items(text):
    """Replace every comma-separated clause that talks about proof."""
    if not isinstance(text, str) or not text:
        return text
    items = [item.strip() for item in text.split(",")]
    changed = False
    for i, item in enumerate(items):
        if _PROOF_WORDS.search(item):
            items[i] = _PROOF_REPLACEMENT
            changed = True
    if not changed:
        return text
    _note_override("OVERRIDE: vendor proof language → {} [prose]".format(_PROOF_REPLACEMENT))
    return ", ".join(dict.fromkeys(items))


def sanitize_result(design_system):
    """Apply the semantic post-filter to every prose-bearing field."""
    for section, keys in (("style", ("effects", "keywords", "best_for")),
                          ("colors", ("notes",)),
                          ("typography", ("mood", "best_for")),
                          ("pattern", ("name", "conversion", "sections", "cta_placement", "color_strategy"))):
        block = design_system.get(section)
        if isinstance(block, dict):
            for key in keys:
                if key in block:
                    block[key] = sanitize_prose(block[key])
    for section, keys in (("pattern", ("conversion", "sections", "color_strategy", "cta_placement")),
                          ("style", ("keywords", "effects", "best_for")),
                          ("typography", ("best_for",))):
        block = design_system.get(section)
        if isinstance(block, dict):
            for key in keys:
                if isinstance(block.get(key), str):
                    block[key] = sanitize_proof_items(block[key])

    pattern_block = design_system.get("pattern")
    if isinstance(pattern_block, dict) and isinstance(pattern_block.get("conversion"), str):
        conversion = pattern_block["conversion"]
        cleaned = _re.sub(r"\b\d+(?:\.\d+)?%|\b\d+(?:\.\d+)?x\b", "a measured result (supply the figure)", conversion)
        if cleaned != conversion:
            _note_override("OVERRIDE: vendor conversion metric → a measured result [prose]")
            pattern_block["conversion"] = cleaned
    for key in ("key_effects",):
        if key in design_system:
            value = design_system.get(key)
            design_system[key] = sanitize_proof_items(sanitize_prose(value) or "") or value
    # anti_patterns is a list of things to AVOID: rewriting it would invert its polarity
    for key in ("keywords", "effects", "accessibility", "performance"):
        block = design_system.get("style")
        if isinstance(block, dict) and key in block:
            block[key] = sanitize_prose(block[key])
    design_system["overrides"] = list(_get_overrides())
    return design_system


def render_overrides(design_system):
    """Lines describing every substitution, so the ledger reaches the artifact."""
    overrides = list(_get_overrides()) or list(design_system.get("overrides") or [])
    if not overrides:
        return []
    return ["", "## Post-filter overrides", ""] + ["- {}".format(o) for o in overrides] + [""]


def post_filter_search_result(result: dict) -> dict:
    """Apply compliance post-filter to raw domain search results."""
    if not isinstance(result, dict) or "error" in result:
        return result
    _reset_overrides()
    domain = result.get("domain")
    query = result.get("query", "")
    rows = result.get("results") or []
    filtered_rows = []
    for row in rows:
        r = dict(row)
        if domain == "color":
            c = post_filter_colors({
                "primary": r.get("Primary (Hex)", ""),
                "secondary": r.get("Secondary (Hex)", ""),
                "cta": r.get("CTA (Hex)", ""),
                "background": r.get("Background (Hex)", ""),
                "text": r.get("Text (Hex)", ""),
                "notes": r.get("Notes", ""),
            }, seed=query)
            r["Primary (Hex)"] = c["primary"]
            r["Secondary (Hex)"] = c["secondary"]
            r["CTA (Hex)"] = c["cta"]
            r["Background (Hex)"] = c["background"]
            r["Text (Hex)"] = c["text"]
            if "Notes" in r:
                r["Notes"] = sanitize_prose(c["notes"])
        elif domain == "style":
            st = post_filter_style({
                "name": r.get("Style Category", ""),
                "keywords": r.get("Keywords", ""),
                "effects": r.get("Effects & Animation", ""),
            })
            r["Style Category"] = st["name"]
            if "Keywords" in r:
                r["Keywords"] = sanitize_prose(st["keywords"])
            if "Effects & Animation" in r:
                r["Effects & Animation"] = sanitize_prose(st["effects"])
            if "Primary Colors" in r:
                hue = domain_hue(query)
                r["Primary Colors"] = _re.sub(
                    r"#(?:6366F1|818CF8|8B5CF6|7C3AED|A78BFA|4F46E5|C4B5FD|6D28D9|5B21B6|A855F7|7B61FF|E879F9)\b",
                    hue,
                    sanitize_prose(r["Primary Colors"]),
                    flags=_re.I,
                )
        elif domain == "typography":
            orig_heading = r.get("Heading Font", "")
            tp = post_filter_typography({
                "heading": orig_heading,
                "body": r.get("Body Font", ""),
                "google_fonts_url": r.get("Google Fonts URL", ""),
                "css_import": r.get("CSS Import", ""),
            }, query=query)
            r["Heading Font"] = tp["heading"]
            r["Body Font"] = tp["body"]
            if "Google Fonts URL" in r:
                r["Google Fonts URL"] = tp["google_fonts_url"]
            if "CSS Import" in r:
                r["CSS Import"] = tp["css_import"]
            if "Tailwind Config" in r and tp["heading"] != orig_heading:
                fallback = "serif" if tp["heading"] == "Fraunces" else "sans-serif"
                r["Tailwind Config"] = f"fontFamily: {{ display: ['{tp['heading']}', '{fallback}'], sans: ['{tp['body']}', 'sans-serif'] }}"
            for col in ("Mood/Style Keywords", "Best For", "Notes"):
                if col in r:
                    r[col] = sanitize_prose(r[col])
        elif domain == "landing":
            for col in ("Pattern Name", "Section Order", "Primary CTA Placement", "Color Strategy", "Conversion Optimization"):
                if isinstance(r.get(col), str):
                    r[col] = sanitize_proof_items(sanitize_prose(r[col]))
            conv = r.get("Conversion Optimization")
            if isinstance(conv, str):
                cleaned = _re.sub(r"\b\d+(?:\.\d+)?%|\b\d+(?:\.\d+)?x\b", "a measured result (supply the figure)", conv)
                if cleaned != conv:
                    _note_override("OVERRIDE: vendor conversion metric → a measured result [prose]")
                    r["Conversion Optimization"] = cleaned
        filtered_rows.append(r)
    out = dict(result)
    out["results"] = filtered_rows
    overrides = list(_get_overrides())
    if overrides:
        out["overrides"] = overrides
    return out
# ---------------------------------------------------------------------------

# ============ CLI SUPPORT ============
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate Design System")
    parser.add_argument("query", help="Search query (e.g., 'SaaS dashboard')")
    parser.add_argument("--project-name", "-p", type=str, default=None, help="Project name")
    parser.add_argument("--format", "-f", choices=["ascii", "markdown"], default="ascii", help="Output format")

    args = parser.parse_args()

    result = generate_design_system(args.query, args.project_name, args.format)
    print(result)
