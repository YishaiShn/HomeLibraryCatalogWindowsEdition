"""מודול importers.report – סיכום תוצאות של ייבוא.

כל פונקציית ייבוא מחזירה ImportReport, כדי שה-CLI והממשק יוכלו להציג
סיכום אחיד: כמה רשומות נוצרו, כמה עודכנו, כמה דולגו ולמה.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field


@dataclass
class ImportReport:
    """סיכום ייבוא.

    Attributes:
        source: שם הקובץ או המקור שיובא.
        created: מונה רשומות חדשות לפי סוג ("authors", "translators", "names"...).
        updated: מונה רשומות קיימות שעודכנו.
        skipped: רשימת (מזהה/שורה, סיבה) לרשומות שלא יובאו.
        notes: הערות חופשיות לסיכום.
    """

    source: str
    created: Counter = field(default_factory=Counter)
    updated: Counter = field(default_factory=Counter)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def skip(self, ref: str, reason: str) -> None:
        """רושמת רשומה שדולגה, עם הסיבה."""
        self.skipped.append((ref, reason))

    def summary(self) -> str:
        """מחזירה סיכום קריא בעברית, שורה לכל נושא."""
        lines = [f"ייבוא: {self.source}"]
        for k, v in sorted(self.created.items()):
            lines.append(f"  נוצרו {k}: {v:,}")
        for k, v in sorted(self.updated.items()):
            lines.append(f"  עודכנו {k}: {v:,}")
        if self.skipped:
            reasons = Counter(r for _, r in self.skipped)
            for r, n in reasons.most_common():
                lines.append(f"  דולגו ({r}): {n:,}")
        lines += [f"  {n}" for n in self.notes]
        return "\n".join(lines)
